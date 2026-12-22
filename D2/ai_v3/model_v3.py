"""V3.1 控制变量主干网络：明牌 12 宠 + 血脉/技能语义 + 面板反推 + 8 回合历史 + Slot-Equivariant GRU。"""
from pathlib import Path
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.distributions import Categorical

from ai_v3.obs_v3 import (
    ACTION_DIM,
    ACTION_MEM_DIM_V3,
    ACTIVE_SKILL_FEAT_DIM_V3,
    ENV_VOCAB_SIZE,
    GLOBAL_FEAT_DIM_V3,
    HISTORY_LEN,
    HISTORY_STEP_DIM,
    PANEL_INFER_PER_SLOT_DIM,
    PET_VOCAB_SIZE,
    PRIVILEGED_OBS_DIM,
    SKILL_SEMANTIC_DIM,
    SKILL_VOCAB_SIZE,
    SLOT_FEAT_DIM_V3,
    SLOT_SKILL_DYNAMIC_DIM,
    SLOT_SKILLS_START_V3,
    SLOT_STATUS_END_V3,
    SLOT_STATUS_START_V3,
    STATUSES,
    TALENT_VOCAB_SIZE,
    TYPE_VOCAB_SIZE,
    WEATHER_VOCAB_SIZE,
)


def collate_public_obs_v3(obs_list: list[dict], device=None) -> dict[str, torch.Tensor]:
    """将 B 个 obs_v3 dict 打包为张量字典（批维度 dim=0）。"""
    return {
        'global_ids': torch.tensor([o['global_ids'] for o in obs_list], dtype=torch.long, device=device),
        'global_feats': torch.tensor([o['global_feats'] for o in obs_list], dtype=torch.float32, device=device),
        'own_pet_ids': torch.tensor([o['own_pet_ids'] for o in obs_list], dtype=torch.long, device=device),
        'own_talent_ids': torch.tensor([o['own_talent_ids'] for o in obs_list], dtype=torch.long, device=device),
        'own_type_ids': torch.tensor([o['own_type_ids'] for o in obs_list], dtype=torch.long, device=device),
        'own_skill_ids': torch.tensor([o['own_skill_ids'] for o in obs_list], dtype=torch.long, device=device),
        'own_skill_sem': torch.tensor([o['own_skill_sem'] for o in obs_list], dtype=torch.float32, device=device),
        'own_slot_feats': torch.tensor([o['own_slot_feats'] for o in obs_list], dtype=torch.float32, device=device),
        'opp_pet_ids': torch.tensor([o['opp_pet_ids'] for o in obs_list], dtype=torch.long, device=device),
        'opp_talent_ids': torch.tensor([o['opp_talent_ids'] for o in obs_list], dtype=torch.long, device=device),
        'opp_type_ids': torch.tensor([o['opp_type_ids'] for o in obs_list], dtype=torch.long, device=device),
        'opp_skill_ids': torch.tensor([o['opp_skill_ids'] for o in obs_list], dtype=torch.long, device=device),
        'opp_skill_sem': torch.tensor([o['opp_skill_sem'] for o in obs_list], dtype=torch.float32, device=device),
        'opp_slot_feats': torch.tensor([o['opp_slot_feats'] for o in obs_list], dtype=torch.float32, device=device),
        'opp_panel_infer': torch.tensor([o['opp_panel_infer'] for o in obs_list], dtype=torch.float32, device=device),
        'active_skill_ids': torch.tensor([o['active_skill_ids'] for o in obs_list], dtype=torch.long, device=device),
        'active_skill_feats': torch.tensor([o['active_skill_feats'] for o in obs_list], dtype=torch.float32, device=device),
        'action_mem': torch.tensor([o['action_mem'] for o in obs_list], dtype=torch.float32, device=device),
        'turn_history': torch.tensor([o['turn_history'] for o in obs_list], dtype=torch.float32, device=device),
    }


def stack_public_obs_seq_v3(seq_list: list[dict[str, torch.Tensor]]) -> dict[str, torch.Tensor]:
    keys = seq_list[0].keys()
    return {k: torch.stack([step[k] for step in seq_list], dim=0) for k in keys}


def slice_public_obs_v3(obs_seq: dict[str, torch.Tensor], idx: torch.Tensor) -> dict[str, torch.Tensor]:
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


class UniversalBattleACV3(nn.Module):
    """V3.1 控制变量主干：保留 V2 Slot-Equivariant 共享打分头与 GRU，接入明牌 12 宠/语义/反推/8 回合历史。"""

    def __init__(
        self,
        *,
        pet_vocab_size: int = PET_VOCAB_SIZE,
        talent_vocab_size: int = TALENT_VOCAB_SIZE,
        skill_vocab_size: int = SKILL_VOCAB_SIZE,
        type_vocab_size: int = TYPE_VOCAB_SIZE,
        weather_vocab_size: int = WEATHER_VOCAB_SIZE,
        env_vocab_size: int = ENV_VOCAB_SIZE,
        global_feat_dim: int = GLOBAL_FEAT_DIM_V3,
        slot_feat_dim: int = SLOT_FEAT_DIM_V3,
        skill_sem_dim: int = SKILL_SEMANTIC_DIM,
        panel_infer_dim: int = PANEL_INFER_PER_SLOT_DIM,
        active_skill_feat_dim: int = ACTIVE_SKILL_FEAT_DIM_V3,
        action_mem_dim: int = ACTION_MEM_DIM_V3,
        history_len: int = HISTORY_LEN,
        history_step_dim: int = HISTORY_STEP_DIM,
        priv_dim: int = PRIVILEGED_OBS_DIM,
        act_dim: int = ACTION_DIM,
        hidden_dim: int = 256,
        slot_out_dim: int = 64,
    ):
        super().__init__()
        self.config = {
            'pet_vocab_size': pet_vocab_size,
            'talent_vocab_size': talent_vocab_size,
            'skill_vocab_size': skill_vocab_size,
            'type_vocab_size': type_vocab_size,
            'weather_vocab_size': weather_vocab_size,
            'env_vocab_size': env_vocab_size,
            'global_feat_dim': global_feat_dim,
            'slot_feat_dim': slot_feat_dim,
            'skill_sem_dim': skill_sem_dim,
            'panel_infer_dim': panel_infer_dim,
            'active_skill_feat_dim': active_skill_feat_dim,
            'action_mem_dim': action_mem_dim,
            'history_len': history_len,
            'history_step_dim': history_step_dim,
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
        self.talent_emb = nn.Embedding(talent_vocab_size, 8, padding_idx=0)
        self.skill_emb = nn.Embedding(skill_vocab_size, 16, padding_idx=0)
        self.type_emb = nn.Embedding(type_vocab_size, 8, padding_idx=0)
        self.weather_emb = nn.Embedding(weather_vocab_size, 8, padding_idx=0)
        self.env_emb = nn.Embedding(env_vocab_size, 8, padding_idx=0)
        self.status_emb = nn.Linear(len(STATUSES), 12, bias=False)
        self.side_emb = nn.Embedding(2, 8)

        # 置换不变技能池化（技能 ID emb + 5 动态 + 18 语义）
        self.pet_skill_proj = nn.Sequential(
            nn.Linear(16 + SLOT_SKILL_DYNAMIC_DIM + skill_sem_dim, 32),
            nn.SiLU(),
        )
        slot_base_dim = SLOT_SKILLS_START_V3  # 60
        # 敌我共享槽位编码器（己方 panel_infer_dim 恒为 0，敌方为 O(1) 反推区间特征）
        slot_in_dim = 24 + 8 + 2 * 8 + 2 * 32 + 12 + 8 + slot_base_dim + panel_infer_dim
        self.slot_encoder = nn.Sequential(
            nn.Linear(slot_in_dim, slot_out_dim),
            nn.LayerNorm(slot_out_dim),
            nn.SiLU(),
        )

        # 8 回合历史编码器（逐回合共享投影后展平压缩至 64 维）
        self.hist_step_proj = nn.Sequential(
            nn.Linear(history_step_dim, 16),
            nn.SiLU(),
        )
        self.hist_proj = nn.Sequential(
            nn.Linear(history_len * 16, 64),
            nn.LayerNorm(64),
            nn.SiLU(),
        )

        # action_mem[0:4] 聚合成置换不变标量 own_last_was_skill
        amem_inv_dim = 1 + (action_mem_dim - 4)  # 20
        fusion_in_dim = 8 + 8 + global_feat_dim + amem_inv_dim + 64 + 12 * slot_out_dim
        self.fusion = nn.Sequential(
            nn.Linear(fusion_in_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.SiLU(),
        )
        self.res_block = _ResBlock(hidden_dim)
        self.gru = nn.GRU(hidden_dim, hidden_dim, batch_first=False)

        # 与 V2 完全一致的 Slot-Equivariant 共享打分头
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
        talent_ids: torch.Tensor,
        type_ids: torch.Tensor,
        skill_ids: torch.Tensor,
        skill_sem: torch.Tensor,
        slot_feats: torch.Tensor,
        panel_infer: torch.Tensor,
        side_idx: int,
    ) -> torch.Tensor:
        N = pet_ids.shape[0]
        p_e = self.pet_emb(pet_ids)
        tl_e = self.talent_emb(talent_ids)
        t_e = self.type_emb(type_ids).reshape(N, 6, -1)

        sk_emb = self.skill_emb(skill_ids)  # (N, 6, 4, 16)
        sk_dyn = slot_feats[:, :, SLOT_SKILLS_START_V3:].reshape(N, 6, 4, SLOT_SKILL_DYNAMIC_DIM)
        sk_h = self.pet_skill_proj(torch.cat([sk_emb, sk_dyn, skill_sem], dim=-1))
        sk_pool = torch.cat([sk_h.mean(dim=2), sk_h.max(dim=2).values], dim=-1)  # (N, 6, 64)

        st_e = self.status_emb(slot_feats[:, :, SLOT_STATUS_START_V3:SLOT_STATUS_END_V3])
        sd_idx = torch.full((N, 6), side_idx, dtype=torch.long, device=pet_ids.device)
        sd_e = self.side_emb(sd_idx)
        base_feats = slot_feats[:, :, :SLOT_SKILLS_START_V3]
        x = torch.cat([p_e, tl_e, t_e, sk_pool, st_e, sd_e, base_feats, panel_infer], dim=-1)
        return self.slot_encoder(x)

    def encode_public_with_slots(self, obs_dict: dict[str, torch.Tensor]) -> tuple[torch.Tensor, torch.Tensor]:
        g_ids = obs_dict['global_ids']
        N = g_ids.shape[0]
        w_e = self.weather_emb(g_ids[:, 0])
        e_e = self.env_emb(g_ids[:, 1])

        zero_infer = torch.zeros(
            (N, 6, PANEL_INFER_PER_SLOT_DIM),
            dtype=obs_dict['own_slot_feats'].dtype,
            device=g_ids.device,
        )
        own_slots = self._encode_side(
            obs_dict['own_pet_ids'],
            obs_dict['own_talent_ids'],
            obs_dict['own_type_ids'],
            obs_dict['own_skill_ids'],
            obs_dict['own_skill_sem'],
            obs_dict['own_slot_feats'],
            zero_infer,
            side_idx=0,
        )
        opp_slots = self._encode_side(
            obs_dict['opp_pet_ids'],
            obs_dict['opp_talent_ids'],
            obs_dict['opp_type_ids'],
            obs_dict['opp_skill_ids'],
            obs_dict['opp_skill_sem'],
            obs_dict['opp_slot_feats'],
            obs_dict['opp_panel_infer'],
            side_idx=1,
        )

        hist_h = self.hist_proj(self.hist_step_proj(obs_dict['turn_history']).reshape(N, -1))
        am = obs_dict['action_mem']
        am_inv = torch.cat([am[:, 0:4].sum(dim=-1, keepdim=True), am[:, 4:]], dim=-1)
        cat = torch.cat([
            w_e, e_e,
            obs_dict['global_feats'],
            am_inv,
            hist_h,
            own_slots.reshape(N, -1),
            opp_slots.reshape(N, -1),
        ], dim=-1)
        return self.res_block(self.fusion(cat)), own_slots

    def _score_actions(
        self,
        feat: torch.Tensor,
        own_slots: torch.Tensor,
        active_skill_ids: torch.Tensor,
        active_skill_feats: torch.Tensor,
    ) -> torch.Tensor:
        sk_emb = self.skill_emb(active_skill_ids)
        feat_sk = feat.unsqueeze(-2).expand(*feat.shape[:-1], 4, self.hidden_dim)
        skill_logits = self.skill_scorer(torch.cat([feat_sk, sk_emb, active_skill_feats], dim=-1)).squeeze(-1)

        feat_sw = feat.unsqueeze(-2).expand(*feat.shape[:-1], 6, self.hidden_dim)
        switch_logits = self.switch_scorer(torch.cat([feat_sw, own_slots], dim=-1)).squeeze(-1)

        wait_logit = self.wait_head(feat)
        return torch.cat([skill_logits, switch_logits, wait_logit], dim=-1)

    def forward_policy_logits(
        self,
        obs_dict: dict[str, torch.Tensor],
        h: torch.Tensor | None = None,
    ) -> tuple[torch.Tensor, torch.Tensor]:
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
        state = {
            k: v.detach().cpu()
            for k, v in self.state_dict().items()
            if not k.startswith('value_head.')
        }
        torch.save({'actor_state_dict': state, 'config': dict(self.config)}, str(path))


def load_actor_bundle_v3(path: str | Path, device: str | torch.device = 'cpu') -> UniversalBattleACV3:
    ckpt = torch.load(str(path), map_location=device, weights_only=False)
    model = UniversalBattleACV3(**ckpt['config']).to(device)
    model.load_state_dict(ckpt['actor_state_dict'], strict=False)
    model.eval()
    return model
