"""通用多宠 Recurrent Slot-Equivariant Policy-Value 网络（共享技能/换宠打分头 + GRU + 非对称 Critic）。"""
from pathlib import Path
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.distributions import Categorical

from ai_v2.obs_v2 import (
    ACTION_DIM,
    ACTION_MEM_DIM,
    ACTIVE_SKILL_FEAT_DIM,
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

# slot_feats 内部切片范围:
#   base(5) + own_only(6) = 11 -> statuses(13) = [11:24]
#   stages+crit(8) = [24:32], flags(11) = [32:43], skills(4*5=20) = [43:63]
_STATUS_START = 11
_STATUS_END = _STATUS_START + len(STATUSES)
_SKILLS_START = _STATUS_END + 8 + 11  # 43
_PER_SLOT_SKILL_DIM = 5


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
        'active_skill_ids': torch.tensor([o['active_skill_ids'] for o in obs_list], dtype=torch.long, device=device),
        'active_skill_feats': torch.tensor([o['active_skill_feats'] for o in obs_list], dtype=torch.float32, device=device),
        'action_mem': torch.tensor([o['action_mem'] for o in obs_list], dtype=torch.float32, device=device),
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
    """Slot-Equivariant Actor（严格技能槽置换等变 + 共享权重技能/换宠打分头）+ 非对称特权 Critic。"""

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
        active_skill_feat_dim: int = ACTIVE_SKILL_FEAT_DIM,
        action_mem_dim: int = ACTION_MEM_DIM,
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
            'active_skill_feat_dim': active_skill_feat_dim,
            'action_mem_dim': action_mem_dim,
            'delta_dim': delta_dim,
            'priv_dim': priv_dim,
            'act_dim': act_dim,
            'hidden_dim': hidden_dim,
            'slot_out_dim': slot_out_dim,
        }
        self.hidden_dim = hidden_dim
        self.act_dim = act_dim
        self.priv_dim = priv_dim
        self.slot_out_dim = slot_out_dim

        self.pet_emb = nn.Embedding(pet_vocab_size, 24, padding_idx=0)
        self.skill_emb = nn.Embedding(skill_vocab_size, 16, padding_idx=0)
        self.type_emb = nn.Embedding(type_vocab_size, 8, padding_idx=0)
        self.weather_emb = nn.Embedding(weather_vocab_size, 8, padding_idx=0)
        self.env_emb = nn.Embedding(env_vocab_size, 8, padding_idx=0)
        # 13 维多异常 one-hot 并行投影（等价于多异常 Embedding 求和）
        self.status_emb = nn.Linear(len(STATUSES), 12, bias=False)
        self.side_emb = nn.Embedding(2, 8)

        # 置换不变技能池化：每格 skill 经同一 MLP 后做 mean + max pooling（保证 m0<->m3 不改变全局表征）
        self.pet_skill_proj = nn.Sequential(
            nn.Linear(16 + _PER_SLOT_SKILL_DIM, 24),
            nn.SiLU(),
        )
        slot_base_dim = slot_feat_dim - 4 * _PER_SLOT_SKILL_DIM  # 43
        slot_in_dim = 24 + 2 * 8 + 2 * 24 + 12 + 8 + slot_base_dim  # 151
        self.slot_encoder = nn.Sequential(
            nn.Linear(slot_in_dim, slot_out_dim),
            nn.LayerNorm(slot_out_dim),
            nn.SiLU(),
        )

        # turn_delta[0:4] 与 action_mem[0:4] 聚合成置换不变标量 own_last_was_skill
        delta_inv_dim = 1 + (delta_dim - 4)  # 34
        amem_inv_dim = 1 + (action_mem_dim - 4)  # 20
        fusion_in_dim = 8 + 8 + global_feat_dim + delta_inv_dim + amem_inv_dim + 12 * slot_out_dim
        self.fusion = nn.Sequential(
            nn.Linear(fusion_in_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.SiLU(),
        )
        self.res_block = _ResBlock(hidden_dim)
        self.gru = nn.GRU(hidden_dim, hidden_dim, batch_first=False)

        # Slot-Equivariant 动作打分头：
        #   - 4 个技能槽共享同一 skill_scorer MLP，彻底消除固定 m3 槽位偏置
        #   - 6 个换宠槽共享同一 switch_scorer MLP
        #   - wait (index 10) 使用独立标量头
        self.skill_scorer = nn.Sequential(
            nn.Linear(hidden_dim + 16 + active_skill_feat_dim, 128),
            nn.LayerNorm(128),
            nn.SiLU(),
            nn.Linear(128, 64),
            nn.SiLU(),
            nn.Linear(64, 1),
        )
        self.switch_scorer = nn.Sequential(
            nn.Linear(hidden_dim + slot_out_dim, 128),
            nn.LayerNorm(128),
            nn.SiLU(),
            nn.Linear(128, 64),
            nn.SiLU(),
            nn.Linear(64, 1),
        )
        self.wait_head = nn.Linear(hidden_dim, 1)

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
        # pet_ids: (N, 6), type_ids: (N, 6, 2), skill_ids: (N, 6, 4), slot_feats: (N, 6, 63)
        N = pet_ids.shape[0]
        p_e = self.pet_emb(pet_ids)
        t_e = self.type_emb(type_ids).reshape(N, 6, -1)

        # 置换不变技能聚合：mean + max pool across 4 skill slots
        sk_emb = self.skill_emb(skill_ids)  # (N, 6, 4, 16)
        sk_feats = slot_feats[:, :, _SKILLS_START:].reshape(N, 6, 4, _PER_SLOT_SKILL_DIM)
        sk_h = self.pet_skill_proj(torch.cat([sk_emb, sk_feats], dim=-1))  # (N, 6, 4, 24)
        sk_mean = sk_h.mean(dim=2)
        sk_max = sk_h.max(dim=2).values
        sk_pool = torch.cat([sk_mean, sk_max], dim=-1)  # (N, 6, 48)

        st_e = self.status_emb(slot_feats[:, :, _STATUS_START:_STATUS_END])
        sd_idx = torch.full((N, 6), side_idx, dtype=torch.long, device=pet_ids.device)
        sd_e = self.side_emb(sd_idx)
        base_feats = slot_feats[:, :, :_SKILLS_START]  # (N, 6, 43)
        x = torch.cat([p_e, t_e, sk_pool, st_e, sd_e, base_feats], dim=-1)
        return self.slot_encoder(x)  # (N, 6, slot_out_dim)

    def encode_public_with_slots(self, obs_dict: dict[str, torch.Tensor]) -> tuple[torch.Tensor, torch.Tensor]:
        """返回 (emb: (N, hidden_dim), own_slots: (N, 6, slot_out_dim))。"""
        g_ids = obs_dict['global_ids']
        w_e = self.weather_emb(g_ids[:, 0])
        e_e = self.env_emb(g_ids[:, 1])
        own_slots = self._encode_side(
            obs_dict['own_pet_ids'],
            obs_dict['own_type_ids'],
            obs_dict['own_skill_ids'],
            obs_dict['own_slot_feats'],
            side_idx=0,
        )
        opp_slots = self._encode_side(
            obs_dict['opp_pet_ids'],
            obs_dict['opp_type_ids'],
            obs_dict['opp_skill_ids'],
            obs_dict['opp_slot_feats'],
            side_idx=1,
        )
        N = g_ids.shape[0]
        td = obs_dict['turn_delta']
        td_inv = torch.cat([td[:, 0:4].sum(dim=-1, keepdim=True), td[:, 4:]], dim=-1)
        am = obs_dict['action_mem']
        am_inv = torch.cat([am[:, 0:4].sum(dim=-1, keepdim=True), am[:, 4:]], dim=-1)
        cat = torch.cat([
            w_e, e_e,
            obs_dict['global_feats'],
            td_inv,
            am_inv,
            own_slots.reshape(N, -1),
            opp_slots.reshape(N, -1),
        ], dim=-1)
        return self.res_block(self.fusion(cat)), own_slots

    def encode_public(self, obs_dict: dict[str, torch.Tensor]) -> torch.Tensor:
        emb, _ = self.encode_public_with_slots(obs_dict)
        return emb

    def _score_actions(
        self,
        feat: torch.Tensor,
        own_slots: torch.Tensor,
        active_skill_ids: torch.Tensor,
        active_skill_feats: torch.Tensor,
    ) -> torch.Tensor:
        """支持任意前导形状 (*lead, hidden_dim) 计算 (..., 11) 置换等变动作 logits。"""
        # 技能打分 (..., 4)
        sk_emb = self.skill_emb(active_skill_ids)  # (..., 4, 16)
        feat_sk = feat.unsqueeze(-2).expand(*feat.shape[:-1], 4, self.hidden_dim)
        sk_in = torch.cat([feat_sk, sk_emb, active_skill_feats], dim=-1)
        skill_logits = self.skill_scorer(sk_in).squeeze(-1)  # (..., 4)

        # 换宠打分 (..., 6)
        feat_sw = feat.unsqueeze(-2).expand(*feat.shape[:-1], 6, self.hidden_dim)
        sw_in = torch.cat([feat_sw, own_slots], dim=-1)
        switch_logits = self.switch_scorer(sw_in).squeeze(-1)  # (..., 6)

        # wait 打分 (..., 1)
        wait_logit = self.wait_head(feat)  # (..., 1)
        return torch.cat([skill_logits, switch_logits, wait_logit], dim=-1)

    def forward_policy_logits(
        self,
        obs_dict: dict[str, torch.Tensor],
        h: torch.Tensor | None = None,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        """单步批量推理（供 BC 预热、验证集 human_top1 与单步分析使用）。"""
        B = obs_dict['global_ids'].shape[0]
        if h is None:
            h = self.init_hidden(B, device=obs_dict['global_ids'].device)
        emb, own_slots = self.encode_public_with_slots(obs_dict)
        gru_out, next_h = self.gru(emb.unsqueeze(0), h)
        feat = gru_out.squeeze(0)
        logits = self._score_actions(
            feat,
            own_slots,
            obs_dict['active_skill_ids'],
            obs_dict['active_skill_feats'],
        )
        return logits, next_h

    def compute_bc_loss(
        self,
        obs_dict: dict[str, torch.Tensor],
        mask: torch.Tensor,
        actions: torch.Tensor,
        weights: torch.Tensor | None = None,
        label_smoothing: float = 0.05,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        """计算带合法动作掩码的加权交叉熵（支持 label smoothing）与 Top-1 准确率。"""
        logits, _ = self.forward_policy_logits(obs_dict, h=None)
        masked_logits = self._mask_logits(logits, mask)
        log_probs = F.log_softmax(masked_logits, dim=-1)

        if label_smoothing > 0.0:
            n_legal = mask.float().sum(dim=-1, keepdim=True).clamp(min=1.0)
            smooth = label_smoothing / n_legal
            targets = torch.where(mask, smooth, torch.zeros_like(log_probs))
            targets.scatter_add_(
                -1,
                actions.unsqueeze(-1),
                torch.full_like(actions.unsqueeze(-1), 1.0 - label_smoothing, dtype=log_probs.dtype),
            )
            per_ex_loss = -(targets * log_probs).sum(dim=-1)
        else:
            per_ex_loss = -log_probs.gather(-1, actions.unsqueeze(-1)).squeeze(-1)

        if weights is not None:
            w = weights.float()
            loss = (per_ex_loss * w).sum() / w.sum().clamp(min=1e-8)
        else:
            loss = per_ex_loss.mean()

        preds = masked_logits.argmax(dim=-1)
        top1_acc = (preds == actions).float().mean()
        return loss, top1_acc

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
        emb, own_slots = self.encode_public_with_slots(obs_dict)
        gru_out, next_h = self.gru(emb.unsqueeze(0), h)
        feat = gru_out.squeeze(0)
        raw_logits = self._score_actions(
            feat,
            own_slots,
            obs_dict['active_skill_ids'],
            obs_dict['active_skill_feats'],
        )
        logits = self._mask_logits(raw_logits, mask)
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
        emb_flat, own_slots_flat = self.encode_public_with_slots(flat_obs)
        emb_seq = emb_flat.reshape(T, B, self.hidden_dim)
        own_slots_seq = own_slots_flat.reshape(T, B, 6, self.slot_out_dim)

        feats = []
        h = h0
        for t in range(T):
            out, h = self.gru(emb_seq[t : t + 1], h)
            feats.append(out.squeeze(0))
            if done_seq[t].any():
                keep = (~done_seq[t]).float().view(1, B, 1)
                h = h * keep

        feat_seq = torch.stack(feats, dim=0)
        raw_logits_seq = self._score_actions(
            feat_seq,
            own_slots_seq,
            obs_seq['active_skill_ids'],
            obs_seq['active_skill_feats'],
        )
        logits_seq = self._mask_logits(raw_logits_seq, mask_seq)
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
