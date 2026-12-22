"""通用多宠 Recurrent Policy-Value 网络（Embedding 融合 + 残差 + GRU + 非对称 Critic）。"""
from pathlib import Path
import torch
import torch.nn as nn
from torch.distributions import Categorical

from ai_v2.obs_v2 import (
    ACTION_DIM,
    DELTA_DIM,
    ENV_VOCAB_SIZE,
    GLOBAL_FEAT_DIM,
    PET_VOCAB_SIZE,
    PRIVILEGED_OBS_DIM,
    SKILL_VOCAB_SIZE,
    SLOT_FEAT_DIM,
    STATUSES,
    TYPE_VOCAB_SIZE,
    WEATHER_VOCAB_SIZE,
)

# slot_feats 内部异常状态 one-hot 切片范围: base(5) + own_only(6) = 11 -> [11 : 11 + len(STATUSES)]
_STATUS_START = 11
_STATUS_END = _STATUS_START + len(STATUSES)


def collate_public_obs(obs_list: list[dict], device=None) -> dict[str, torch.Tensor]:
    """将 B 个 obs_v2 dict 打包成张量字典（批维度在 dim=0）。"""
    return {
        'global_ids': torch.tensor([o['global_ids'] for o in obs_list], dtype=torch.long, device=device),
        'global_feats': torch.tensor([o['global_feats'] for o in obs_list], dtype=torch.float32, device=device),
        'own_pet_ids': torch.tensor([o['own_pet_ids'] for o in obs_list], dtype=torch.long, device=device),
        'own_type_ids': torch.tensor([o['own_type_ids'] for o in obs_list], dtype=torch.long, device=device),
        'own_skill_ids': torch.tensor([o['own_skill_ids'] for o in obs_list], dtype=torch.long, device=device),
        'own_slot_feats': torch.tensor([o['own_slot_feats'] for o in obs_list], dtype=torch.float32, device=device),
        'opp_pet_ids': torch.tensor([o['opp_pet_ids'] for o in obs_list], dtype=torch.long, device=device),
        'opp_type_ids': torch.tensor([o['opp_type_ids'] for o in obs_list], dtype=torch.long, device=device),
        'opp_skill_ids': torch.tensor([o['opp_skill_ids'] for o in obs_list], dtype=torch.long, device=device),
        'opp_slot_feats': torch.tensor([o['opp_slot_feats'] for o in obs_list], dtype=torch.float32, device=device),
        'turn_delta': torch.tensor([o['turn_delta'] for o in obs_list], dtype=torch.float32, device=device),
    }


def stack_public_obs_seq(seq_list: list[dict[str, torch.Tensor]]) -> dict[str, torch.Tensor]:
    """将长度 T 的批次张量沿 dim=0 拼接成 (T, B, ...)。"""
    keys = seq_list[0].keys()
    return {k: torch.stack([step[k] for step in seq_list], dim=0) for k in keys}


def slice_public_obs(obs_seq: dict[str, torch.Tensor], idx: torch.Tensor) -> dict[str, torch.Tensor]:
    """按环境维度 (dim=1) 切分 minibatch。"""
    return {k: v[:, idx] for k, v in obs_seq.items()}


class _ResBlock(nn.Module):
    def __init__(self, dim: int):
        super().__init__()
        self.net = nn.Sequential(
            nn.LayerNorm(dim),
            nn.SiLU(),
            nn.Linear(dim, dim),
            nn.LayerNorm(dim),
            nn.SiLU(),
            nn.Linear(dim, dim),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x + self.net(x)


class UniversalBattleAC(nn.Module):
    """Actor 仅看零泄露公开观测 + Embedding + GRU；Critic 额外融合特权状态。"""

    def __init__(
        self,
        *,
        pet_vocab_size: int = PET_VOCAB_SIZE,
        skill_vocab_size: int = SKILL_VOCAB_SIZE,
        type_vocab_size: int = TYPE_VOCAB_SIZE,
        weather_vocab_size: int = WEATHER_VOCAB_SIZE,
        env_vocab_size: int = ENV_VOCAB_SIZE,
        global_feat_dim: int = GLOBAL_FEAT_DIM,
        slot_feat_dim: int = SLOT_FEAT_DIM,
        delta_dim: int = DELTA_DIM,
        priv_dim: int = PRIVILEGED_OBS_DIM,
        act_dim: int = ACTION_DIM,
        hidden_dim: int = 256,
        slot_out_dim: int = 64,
    ):
        super().__init__()
        self.config = {
            'pet_vocab_size': pet_vocab_size,
            'skill_vocab_size': skill_vocab_size,
            'type_vocab_size': type_vocab_size,
            'weather_vocab_size': weather_vocab_size,
            'env_vocab_size': env_vocab_size,
            'global_feat_dim': global_feat_dim,
            'slot_feat_dim': slot_feat_dim,
            'delta_dim': delta_dim,
            'priv_dim': priv_dim,
            'act_dim': act_dim,
            'hidden_dim': hidden_dim,
            'slot_out_dim': slot_out_dim,
        }
        self.hidden_dim = hidden_dim
        self.act_dim = act_dim
        self.priv_dim = priv_dim

        self.pet_emb = nn.Embedding(pet_vocab_size, 24, padding_idx=0)
        self.skill_emb = nn.Embedding(skill_vocab_size, 16, padding_idx=0)
        self.type_emb = nn.Embedding(type_vocab_size, 8, padding_idx=0)
        self.weather_emb = nn.Embedding(weather_vocab_size, 8, padding_idx=0)
        self.env_emb = nn.Embedding(env_vocab_size, 8, padding_idx=0)
        # 13 维多异常 one-hot 并行投影（等价于多异常 Embedding 求和）
        self.status_emb = nn.Linear(len(STATUSES), 12, bias=False)
        self.side_emb = nn.Embedding(2, 8)

        slot_in_dim = 24 + 2 * 8 + 4 * 16 + 12 + 8 + slot_feat_dim  # 187
        self.slot_encoder = nn.Sequential(
            nn.Linear(slot_in_dim, slot_out_dim),
            nn.LayerNorm(slot_out_dim),
            nn.SiLU(),
        )

        fusion_in_dim = 8 + 8 + global_feat_dim + delta_dim + 12 * slot_out_dim
        self.fusion = nn.Sequential(
            nn.Linear(fusion_in_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.SiLU(),
        )
        self.res_block = _ResBlock(hidden_dim)
        self.gru = nn.GRU(hidden_dim, hidden_dim, batch_first=False)

        self.policy_head = nn.Sequential(
            nn.Linear(hidden_dim, 128),
            nn.SiLU(),
            nn.Linear(128, act_dim),
        )
        self.value_head = nn.Sequential(
            nn.Linear(hidden_dim + priv_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.SiLU(),
            nn.Linear(hidden_dim, 128),
            nn.SiLU(),
            nn.Linear(128, 1),
        )

    def init_hidden(self, batch_size: int, device=None) -> torch.Tensor:
        return torch.zeros(1, batch_size, self.hidden_dim, device=device)

    @staticmethod
    def _mask_logits(logits: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        return logits.masked_fill(~mask, -1e9)

    def _encode_side(
        self,
        pet_ids: torch.Tensor,
        type_ids: torch.Tensor,
        skill_ids: torch.Tensor,
        slot_feats: torch.Tensor,
        side_idx: int,
    ) -> torch.Tensor:
        # pet_ids: (N, 6), type_ids: (N, 6, 2), skill_ids: (N, 6, 4), slot_feats: (N, 6, F)
        N = pet_ids.shape[0]
        p_e = self.pet_emb(pet_ids)
        t_e = self.type_emb(type_ids).reshape(N, 6, -1)
        s_e = self.skill_emb(skill_ids).reshape(N, 6, -1)
        st_e = self.status_emb(slot_feats[:, :, _STATUS_START:_STATUS_END])
        sd_idx = torch.full((N, 6), side_idx, dtype=torch.long, device=pet_ids.device)
        sd_e = self.side_emb(sd_idx)
        x = torch.cat([p_e, t_e, s_e, st_e, sd_e, slot_feats], dim=-1)
        return self.slot_encoder(x).reshape(N, -1)

    def encode_public(self, obs_dict: dict[str, torch.Tensor]) -> torch.Tensor:
        """编码任意批维度 (N, ...) 的公开观测为 (N, hidden_dim)。"""
        g_ids = obs_dict['global_ids']
        w_e = self.weather_emb(g_ids[:, 0])
        e_e = self.env_emb(g_ids[:, 1])
        own_vec = self._encode_side(
            obs_dict['own_pet_ids'],
            obs_dict['own_type_ids'],
            obs_dict['own_skill_ids'],
            obs_dict['own_slot_feats'],
            side_idx=0,
        )
        opp_vec = self._encode_side(
            obs_dict['opp_pet_ids'],
            obs_dict['opp_type_ids'],
            obs_dict['opp_skill_ids'],
            obs_dict['opp_slot_feats'],
            side_idx=1,
        )
        cat = torch.cat([w_e, e_e, obs_dict['global_feats'], obs_dict['turn_delta'], own_vec, opp_vec], dim=-1)
        return self.res_block(self.fusion(cat))

    @torch.no_grad()
    def act(
        self,
        obs_dict: dict[str, torch.Tensor],
        priv: torch.Tensor | None,
        mask: torch.Tensor,
        h: torch.Tensor,
        *,
        deterministic: bool = False,
    ):
        emb = self.encode_public(obs_dict).unsqueeze(0)
        gru_out, next_h = self.gru(emb, h)
        feat = gru_out.squeeze(0)
        logits = self._mask_logits(self.policy_head(feat), mask)
        dist = Categorical(logits=logits)
        action = logits.argmax(dim=-1) if deterministic else dist.sample()
        log_prob = dist.log_prob(action)
        value = self.value_head(torch.cat([feat, priv], dim=-1)).squeeze(-1) if priv is not None else None
        return action, log_prob, value, next_h, dist.probs

    def evaluate_sequences(
        self,
        obs_seq: dict[str, torch.Tensor],
        priv_seq: torch.Tensor,
        mask_seq: torch.Tensor,
        act_seq: torch.Tensor,
        done_seq: torch.Tensor,
        h0: torch.Tensor,
    ):
        """Chunked BPTT：(T, B, ...)，按 done_seq 逐时间步清零结束环境的 GRU 隐状态。"""
        T, B = act_seq.shape
        flat_obs = {k: v.reshape(T * B, *v.shape[2:]) for k, v in obs_seq.items()}
        emb_seq = self.encode_public(flat_obs).reshape(T, B, self.hidden_dim)

        feats = []
        h = h0
        for t in range(T):
            out, h = self.gru(emb_seq[t : t + 1], h)
            feats.append(out.squeeze(0))
            if done_seq[t].any():
                keep = (~done_seq[t]).float().view(1, B, 1)
                h = h * keep

        feat_seq = torch.stack(feats, dim=0)
        logits_seq = self._mask_logits(self.policy_head(feat_seq), mask_seq)
        dist = Categorical(logits=logits_seq)
        log_probs = dist.log_prob(act_seq)
        entropy = dist.entropy()
        values = self.value_head(torch.cat([feat_seq, priv_seq], dim=-1)).squeeze(-1)
        return log_probs, entropy, values

    def export_actor_bundle(self, path: str | Path) -> None:
        """导出仅含 Actor 推理权重的轻量 checkpoint（供后续推理与浅层搜索接入）。"""
        state = {
            k: v.detach().cpu()
            for k, v in self.state_dict().items()
            if not k.startswith('value_head.')
        }
        torch.save({'actor_state_dict': state, 'config': dict(self.config)}, str(path))


def load_actor_bundle(path: str | Path, device: str | torch.device = 'cpu') -> UniversalBattleAC:
    ckpt = torch.load(str(path), map_location=device, weights_only=False)
    model = UniversalBattleAC(**ckpt['config']).to(device)
    model.load_state_dict(ckpt['actor_state_dict'], strict=False)
    model.eval()
    return model
