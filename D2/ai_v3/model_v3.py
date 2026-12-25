"""V3.1 控制变量主干网络：明牌 12 宠 + 血脉/技能语义 + 面板反推 + 8 回合历史 + Slot-Equivariant GRU。"""
from pathlib import Path
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.distributions import Categorical

from ai_v3.mechanisms99 import (
    ACTION_COND_DIM,
    B99_BOOL_KEYS,
    B99_FLOAT_KEYS,
    B99_SCHEMA_HASH,
    MECHANISM_VOCAB_HASH,
    RESOURCE_VOCAB_SIZE,
    TARGET_REL_DIM,
    UNIT_MECH_DIM,
)
from ai_v3.obs_v3 import (
    ACTION_DIM,
    ACTION_MEM_DIM_V3,
    ACTIVE_SKILL_FEAT_DIM_V3,
    ENV_VOCAB_SIZE,
    GLOBAL_FEAT_DIM_V3,
    HISTORY_LEN,
    HISTORY_STEP_DIM,
    MATCHUP_FEAT_DIM,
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
    """将 B 个 obs_v3/b99 dict 打包为张量字典（批维度 dim=0，兼容缺失 matchup_6x6 的旧数据）。"""
    zero_mat = [[[0.0] * MATCHUP_FEAT_DIM for _ in range(6)] for _ in range(6)]
    out = {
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
        'matchup_6x6': torch.tensor([o.get('matchup_6x6', zero_mat) for o in obs_list], dtype=torch.float32, device=device),
    }
    if any(k in obs_list[0] for k in B99_FLOAT_KEYS):
        for fk in B99_FLOAT_KEYS:
            out[fk] = torch.tensor([o[fk] for o in obs_list], dtype=torch.float32, device=device)
        for bk in B99_BOOL_KEYS:
            out[bk] = torch.tensor([o[bk] for o in obs_list], dtype=torch.bool, device=device)
    return out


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

    arch = 'v3_1'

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
        self.has_trained_value = True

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
        self.public_value_head = None
        self.has_public_value = False

    def attach_public_value_head(self, head: nn.Module) -> None:
        in_dim = int(getattr(head, 'in_dim', self.hidden_dim))
        if in_dim != self.hidden_dim:
            raise ValueError(f'公开价值头维度不匹配: head={in_dim} actor={self.hidden_dim}')
        head.eval()
        for p in head.parameters():
            p.requires_grad_(False)
        self.public_value_head = head
        self.has_public_value = True

    def predict_public_value_from_feat(self, feat: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        if not self.has_public_value or self.public_value_head is None:
            raise RuntimeError('未挂载有效的 public_value_head')
        logits = self.public_value_head(feat)
        probs = torch.sigmoid(logits)
        v_leaf = 0.92 * (2.0 * probs - 1.0)
        return logits, probs, v_leaf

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

    def _run_gru_by_episodes(self, emb: torch.Tensor, episode_ids: torch.Tensor | None) -> torch.Tensor:
        """按连续 episode_id 分段运行 GRU：仅在新对局起点清零隐状态，局内严格连续传递并保留 BPTT。"""
        N = emb.shape[0]
        if N == 0:
            return emb
        if episode_ids is None:
            h = self.init_hidden(N, device=emb.device)
            gru_out, _ = self.gru(emb.unsqueeze(0), h)
            return gru_out.squeeze(0)
        ep_list = episode_ids.detach().cpu().tolist()
        spans: list[tuple[int, int]] = []
        start = 0
        for i in range(1, N):
            if ep_list[i] != ep_list[start]:
                spans.append((start, i))
                start = i
        spans.append((start, N))
        if len(spans) == N:
            h = self.init_hidden(N, device=emb.device)
            gru_out, _ = self.gru(emb.unsqueeze(0), h)
            return gru_out.squeeze(0)
        max_len = max(e - s for s, e in spans)
        k = len(spans)
        padded = emb.new_zeros((max_len, k, self.hidden_dim))
        for j, (s, e) in enumerate(spans):
            padded[: e - s, j] = emb[s:e]
        h0 = self.init_hidden(k, device=emb.device)
        out_pad, _ = self.gru(padded, h0)
        out = emb.new_empty((N, self.hidden_dim))
        for j, (s, e) in enumerate(spans):
            out[s:e] = out_pad[: e - s, j]
        return out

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

    def forward_distill_seq(
        self,
        obs_dict: dict[str, torch.Tensor],
        mask: torch.Tensor,
        episode_ids: torch.Tensor | None = None,
    ) -> dict[str, torch.Tensor]:
        """带梯度的按局连续 GRU 前向（供 V3.5 掩码分层蒸馏直接取各头原始 logits）。"""
        emb, own_tok = self.encode_public_with_tokens(obs_dict)
        feat = self._run_gru_by_episodes(emb, episode_ids)

        gate_logits = self.gate_head(feat)
        sk_emb = self.skill_emb(obs_dict['active_skill_ids'])
        feat_sk = feat.unsqueeze(-2).expand(*feat.shape[:-1], 4, self.hidden_dim)
        sk_logits = self.skill_scorer(torch.cat([feat_sk, sk_emb, obs_dict['active_skill_feats']], dim=-1)).squeeze(-1)

        feat_sw = feat.unsqueeze(-2).expand(*feat.shape[:-1], 6, self.hidden_dim)
        sw_logits = self.switch_scorer(torch.cat([feat_sw, own_tok], dim=-1)).squeeze(-1)

        sk_mask = mask[..., :4]
        sw_mask = mask[..., 4:10]
        wt_mask = mask[..., 10:11]
        cat_mask = torch.cat([
            sk_mask.any(dim=-1, keepdim=True),
            sw_mask.any(dim=-1, keepdim=True),
            wt_mask,
        ], dim=-1)
        gate_lp = self._safe_masked_log_softmax(gate_logits, cat_mask)
        sk_lp = self._safe_masked_log_softmax(sk_logits, sk_mask)
        sw_lp = self._safe_masked_log_softmax(sw_logits, sw_mask)
        joint_sk = torch.where(sk_mask, gate_lp[..., 0:1] + sk_lp, torch.full_like(sk_lp, -1e9))
        joint_sw = torch.where(sw_mask, gate_lp[..., 1:2] + sw_lp, torch.full_like(sw_lp, -1e9))
        joint_wt = torch.where(wt_mask, gate_lp[..., 2:3], torch.full_like(wt_mask, -1e9, dtype=gate_lp.dtype))
        log_probs_legal = torch.cat([joint_sk, joint_sw, joint_wt], dim=-1)

        return {
            'gate_logits': gate_logits,
            'sk_logits': sk_logits,
            'sw_logits': sw_logits,
            'log_probs_legal': log_probs_legal,
            'opp_sw_logits': self.opp_switch_head(feat),
            'opp_act_logits': self.opp_action_head(feat),
            'feat': feat,
        }

    @torch.no_grad()
    def forward_policy_and_opp_seq(
        self,
        obs_dict: dict[str, torch.Tensor],
        mask: torch.Tensor,
        episode_ids: torch.Tensor | None = None,
    ) -> tuple[torch.Tensor, torch.Tensor | None, torch.Tensor | None]:
        """按对局连续传递 GRU 隐状态，返回 (policy_probs, opp_sw_probs, opp_act_probs)。"""
        emb, own_slots = self.encode_public_with_slots(obs_dict)
        feat = self._run_gru_by_episodes(emb, episode_ids)
        raw_logits = self._score_actions(
            feat,
            own_slots,
            obs_dict['active_skill_ids'],
            obs_dict['active_skill_feats'],
        )
        probs = F.softmax(self._mask_logits(raw_logits, mask), dim=-1)
        return probs, None, None

    def compute_bc_loss(
        self,
        obs_dict: dict[str, torch.Tensor],
        mask: torch.Tensor,
        actions: torch.Tensor,
        weights: torch.Tensor | None = None,
        label_smoothing: float = 0.05,
        episode_ids: torch.Tensor | None = None,
        gate_pos_weight: float = 1.0,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        emb, own_slots = self.encode_public_with_slots(obs_dict)
        feat = self._run_gru_by_episodes(emb, episode_ids)
        logits = self._score_actions(
            feat,
            own_slots,
            obs_dict['active_skill_ids'],
            obs_dict['active_skill_feats'],
        )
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
        else:
            w = torch.ones_like(per_ex_loss, dtype=torch.float32)
        if float(gate_pos_weight) != 1.0:
            is_free_sw_pos = (
                mask[..., :4].any(dim=-1)
                & mask[..., 4:10].any(dim=-1)
                & (actions >= 4)
                & (actions < 10)
            )
            w = torch.where(is_free_sw_pos, w * float(gate_pos_weight), w)
        if weights is not None or float(gate_pos_weight) != 1.0:
            loss = (per_ex_loss * w).sum() / w.sum().clamp(min=1e-8)
            valid = w > 0.0
        else:
            loss = per_ex_loss.mean()
            valid = torch.ones_like(actions, dtype=torch.bool)
        preds = masked_logits.argmax(dim=-1)
        if valid.any():
            top1_acc = (preds[valid] == actions[valid]).float().mean()
        else:
            top1_acc = per_ex_loss.new_tensor(0.0)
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

    @torch.no_grad()
    def evaluate_leaves_batch(
        self,
        obs_dict: dict[str, torch.Tensor],
        priv: torch.Tensor | None,
        h: torch.Tensor | None = None,
    ):
        """批量前向推理（供 V3.3 搜索叶子估值与 2-ply 选择性展开复用）。"""
        B = obs_dict['global_ids'].shape[0]
        if h is None:
            h = self.init_hidden(B, device=obs_dict['global_ids'].device)
        emb, own_slots = self.encode_public_with_slots(obs_dict)
        gru_out, next_h = self.gru(emb.unsqueeze(0), h)
        feat = gru_out.squeeze(0)
        values = (
            self.value_head(torch.cat([feat, priv], dim=-1)).squeeze(-1)
            if priv is not None and getattr(self, 'has_trained_value', True)
            else None
        )
        return values, next_h, feat, own_slots

    def export_actor_bundle(self, path: str | Path) -> None:
        state = {
            k: v.detach().cpu()
            for k, v in self.state_dict().items()
            if not k.startswith('value_head.')
        }
        torch.save({'arch': self.arch, 'actor_state_dict': state, 'config': dict(self.config)}, str(path))


class UniversalBattleACV32(nn.Module):
    """V3.2 主干：12 宠 Team Transformer + 客观 6×6 对位汇总 + GRU(256) + 分层留场/换宠头 + 对手动作预测头。"""

    arch = 'v3_2'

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
        matchup_feat_dim: int = MATCHUP_FEAT_DIM,
        history_len: int = HISTORY_LEN,
        history_step_dim: int = HISTORY_STEP_DIM,
        priv_dim: int = PRIVILEGED_OBS_DIM,
        act_dim: int = ACTION_DIM,
        d_model: int = 160,
        nhead: int = 4,
        num_layers: int = 3,
        dim_feedforward: int = 320,
        hidden_dim: int = 256,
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
            'matchup_feat_dim': matchup_feat_dim,
            'history_len': history_len,
            'history_step_dim': history_step_dim,
            'priv_dim': priv_dim,
            'act_dim': act_dim,
            'd_model': d_model,
            'nhead': nhead,
            'num_layers': num_layers,
            'dim_feedforward': dim_feedforward,
            'hidden_dim': hidden_dim,
        }
        self.d_model = d_model
        self.hidden_dim = hidden_dim
        self.act_dim = act_dim
        self.priv_dim = priv_dim
        self.matchup_feat_dim = matchup_feat_dim
        self.has_trained_value = True

        self.pet_emb = nn.Embedding(pet_vocab_size, 24, padding_idx=0)
        self.talent_emb = nn.Embedding(talent_vocab_size, 8, padding_idx=0)
        self.skill_emb = nn.Embedding(skill_vocab_size, 16, padding_idx=0)
        self.type_emb = nn.Embedding(type_vocab_size, 8, padding_idx=0)
        self.weather_emb = nn.Embedding(weather_vocab_size, 8, padding_idx=0)
        self.env_emb = nn.Embedding(env_vocab_size, 8, padding_idx=0)
        self.status_emb = nn.Linear(len(STATUSES), 12, bias=False)
        self.side_emb = nn.Embedding(2, 8)
        self.pos_emb = nn.Embedding(6, 8)

        # 置换不变技能池化（保证 m0 <-> m3 不扰动节点表征与全局表征）
        self.pet_skill_proj = nn.Sequential(
            nn.Linear(16 + SLOT_SKILL_DYNAMIC_DIM + skill_sem_dim, 32),
            nn.SiLU(),
        )
        slot_base_dim = SLOT_SKILLS_START_V3  # 60
        # 融合 matchup_6x6 行/列 mean+max 汇总 (2 * matchup_feat_dim = 10)
        slot_in_dim = 24 + 8 + 2 * 8 + 2 * 32 + 12 + 8 + 8 + slot_base_dim + panel_infer_dim + 2 * matchup_feat_dim
        self.slot_to_token = nn.Sequential(
            nn.Linear(slot_in_dim, d_model),
            nn.LayerNorm(d_model),
            nn.SiLU(),
        )

        # 12 宠 Team Transformer (3 层, 4 头, d_model=160, ff=320, Pre-LN)
        enc_layer = nn.TransformerEncoderLayer(
            d_model=d_model,
            nhead=nhead,
            dim_feedforward=dim_feedforward,
            dropout=0.0,
            activation='gelu',
            batch_first=True,
            norm_first=True,
        )
        self.team_transformer = nn.TransformerEncoder(enc_layer, num_layers=num_layers, enable_nested_tensor=False)
        self.token_norm = nn.LayerNorm(d_model)

        # 团队池化 + 展平压缩
        self.team_flat_proj = nn.Sequential(
            nn.Linear(12 * d_model, 256),
            nn.LayerNorm(256),
            nn.SiLU(),
        )

        # 8 回合历史编码器
        self.hist_step_proj = nn.Sequential(
            nn.Linear(history_step_dim, 16),
            nn.SiLU(),
        )
        self.hist_proj = nn.Sequential(
            nn.Linear(history_len * 16, 64),
            nn.LayerNorm(64),
            nn.SiLU(),
        )

        # 全局融合 -> GRU(256)
        amem_inv_dim = 1 + (action_mem_dim - 4)
        fusion_in_dim = 8 + 8 + global_feat_dim + amem_inv_dim + 64 + 256 + 4 * d_model
        self.fusion = nn.Sequential(
            nn.Linear(fusion_in_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.SiLU(),
        )
        self.res_block = _ResBlock(hidden_dim)
        self.gru = nn.GRU(hidden_dim, hidden_dim, batch_first=False)

        # 分层动作门控头: [stay(skills), switch, wait]
        self.gate_head = nn.Sequential(
            nn.Linear(hidden_dim, 128),
            nn.SiLU(),
            nn.Linear(128, 3),
        )
        # 留场技能共享打分头（严格置换等变）
        self.skill_scorer = nn.Sequential(
            nn.Linear(hidden_dim + 16 + active_skill_feat_dim, 128),
            nn.LayerNorm(128),
            nn.SiLU(),
            nn.Linear(128, 64),
            nn.SiLU(),
            nn.Linear(64, 1),
        )
        # 换宠替补共享打分头（读取 Transformer 输出节点表征）
        self.switch_scorer = nn.Sequential(
            nn.Linear(hidden_dim + d_model, 128),
            nn.LayerNorm(128),
            nn.SiLU(),
            nn.Linear(128, 64),
            nn.SiLU(),
            nn.Linear(64, 1),
        )

        # 对手动作预测辅助头（仅看决策前 feat，绝不泄露未来信息）
        self.opp_switch_head = nn.Sequential(
            nn.Linear(hidden_dim, 128),
            nn.SiLU(),
            nn.Linear(128, 2),
        )
        self.opp_action_head = nn.Sequential(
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
        self.public_value_head = None
        self.has_public_value = False

    def attach_public_value_head(self, head: nn.Module) -> None:
        in_dim = int(getattr(head, 'in_dim', self.hidden_dim))
        if in_dim != self.hidden_dim:
            raise ValueError(f'公开价值头维度不匹配: head={in_dim} actor={self.hidden_dim}')
        head.eval()
        for p in head.parameters():
            p.requires_grad_(False)
        self.public_value_head = head
        self.has_public_value = True

    def predict_public_value_from_feat(self, feat: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        if not self.has_public_value or self.public_value_head is None:
            raise RuntimeError('未挂载有效的 public_value_head')
        logits = self.public_value_head(feat)
        probs = torch.sigmoid(logits)
        v_leaf = 0.92 * (2.0 * probs - 1.0)
        return logits, probs, v_leaf

    def init_hidden(self, batch_size: int, device=None) -> torch.Tensor:
        return torch.zeros(1, batch_size, self.hidden_dim, device=device)

    @staticmethod
    def _safe_masked_log_softmax(logits: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        """安全掩码 log_softmax：即使某行全 False 也不产生 NaN 梯度。"""
        has_any = mask.any(dim=-1, keepdim=True)
        safe_mask = torch.where(has_any, mask, torch.ones_like(mask))
        masked = logits.masked_fill(~safe_mask, -1e9)
        lp = F.log_softmax(masked, dim=-1)
        return torch.where(mask, lp, torch.full_like(lp, -1e9))

    def _build_side_tokens(
        self,
        pet_ids: torch.Tensor,
        talent_ids: torch.Tensor,
        type_ids: torch.Tensor,
        skill_ids: torch.Tensor,
        skill_sem: torch.Tensor,
        slot_feats: torch.Tensor,
        panel_infer: torch.Tensor,
        matchup_summary: torch.Tensor,
        side_idx: int,
    ) -> torch.Tensor:
        N = pet_ids.shape[0]
        dev = pet_ids.device
        p_e = self.pet_emb(pet_ids)
        tl_e = self.talent_emb(talent_ids)
        t_e = self.type_emb(type_ids).reshape(N, 6, -1)

        sk_emb = self.skill_emb(skill_ids)
        sk_dyn = slot_feats[:, :, SLOT_SKILLS_START_V3:].reshape(N, 6, 4, SLOT_SKILL_DYNAMIC_DIM)
        sk_h = self.pet_skill_proj(torch.cat([sk_emb, sk_dyn, skill_sem], dim=-1))
        sk_pool = torch.cat([sk_h.mean(dim=2), sk_h.max(dim=2).values], dim=-1)

        st_e = self.status_emb(slot_feats[:, :, SLOT_STATUS_START_V3:SLOT_STATUS_END_V3])
        sd_e = self.side_emb(torch.full((N, 6), side_idx, dtype=torch.long, device=dev))
        pos_idx = torch.arange(6, dtype=torch.long, device=dev).unsqueeze(0).expand(N, 6)
        pos_e = self.pos_emb(pos_idx)
        base_feats = slot_feats[:, :, :SLOT_SKILLS_START_V3]

        x = torch.cat([p_e, tl_e, t_e, sk_pool, st_e, sd_e, pos_e, base_feats, panel_infer, matchup_summary], dim=-1)
        return self.slot_to_token(x)

    def encode_public_with_tokens(self, obs_dict: dict[str, torch.Tensor]) -> tuple[torch.Tensor, torch.Tensor]:
        g_ids = obs_dict['global_ids']
        N = g_ids.shape[0]
        dev = g_ids.device
        w_e = self.weather_emb(g_ids[:, 0])
        e_e = self.env_emb(g_ids[:, 1])

        mat = obs_dict.get('matchup_6x6')
        if mat is None:
            mat = torch.zeros((N, 6, 6, self.matchup_feat_dim), dtype=obs_dict['own_slot_feats'].dtype, device=dev)
        # 己方槽位汇总 (dim=2: over opp 6), 敌方槽位汇总 (dim=1: over own 6)
        own_mat_sum = torch.cat([mat.mean(dim=2), mat.max(dim=2).values], dim=-1)  # (N, 6, 10)
        opp_mat_sum = torch.cat([mat.mean(dim=1), mat.max(dim=1).values], dim=-1)  # (N, 6, 10)

        zero_infer = torch.zeros((N, 6, PANEL_INFER_PER_SLOT_DIM), dtype=obs_dict['own_slot_feats'].dtype, device=dev)
        own_in = self._build_side_tokens(
            obs_dict['own_pet_ids'], obs_dict['own_talent_ids'], obs_dict['own_type_ids'],
            obs_dict['own_skill_ids'], obs_dict['own_skill_sem'], obs_dict['own_slot_feats'],
            zero_infer, own_mat_sum, side_idx=0,
        )
        opp_in = self._build_side_tokens(
            obs_dict['opp_pet_ids'], obs_dict['opp_talent_ids'], obs_dict['opp_type_ids'],
            obs_dict['opp_skill_ids'], obs_dict['opp_skill_sem'], obs_dict['opp_slot_feats'],
            obs_dict['opp_panel_infer'], opp_mat_sum, side_idx=1,
        )

        tokens = self.token_norm(self.team_transformer(torch.cat([own_in, opp_in], dim=1)))  # (N, 12, d_model)
        own_tok = tokens[:, :6, :]
        opp_tok = tokens[:, 6:, :]
        flat_h = self.team_flat_proj(tokens.reshape(N, -1))
        pool_h = torch.cat([
            own_tok.mean(dim=1), own_tok.max(dim=1).values,
            opp_tok.mean(dim=1), opp_tok.max(dim=1).values,
        ], dim=-1)

        hist_h = self.hist_proj(self.hist_step_proj(obs_dict['turn_history']).reshape(N, -1))
        am = obs_dict['action_mem']
        am_inv = torch.cat([am[:, 0:4].sum(dim=-1, keepdim=True), am[:, 4:]], dim=-1)
        cat = torch.cat([w_e, e_e, obs_dict['global_feats'], am_inv, hist_h, flat_h, pool_h], dim=-1)
        return self.res_block(self.fusion(cat)), own_tok

    def _policy_parts(
        self,
        feat: torch.Tensor,
        own_tok: torch.Tensor,
        active_skill_ids: torch.Tensor,
        active_skill_feats: torch.Tensor,
        mask: torch.Tensor,
        *,
        mech_ctx=None,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        """共享分层策略头：返回 (gate_logits, sk_logits, sw_logits, log_probs_legal)。
        支持 V4 在 masked softmax 之前注入零初始化机制残差 delta。
        """
        gate_logits = self.gate_head(feat)

        sk_emb = self.skill_emb(active_skill_ids)
        feat_sk = feat.unsqueeze(-2).expand(*feat.shape[:-1], 4, self.hidden_dim)
        sk_logits = self.skill_scorer(torch.cat([feat_sk, sk_emb, active_skill_feats], dim=-1)).squeeze(-1)

        feat_sw = feat.unsqueeze(-2).expand(*feat.shape[:-1], 6, self.hidden_dim)
        sw_logits = self.switch_scorer(torch.cat([feat_sw, own_tok], dim=-1)).squeeze(-1)

        if mech_ctx is not None and hasattr(self, 'mech_adapter'):
            unit_h_own, act_h = mech_ctx
            g_d, sk_d, sw_d = self.mech_adapter.policy_deltas(unit_h_own, act_h)
            gate_logits = gate_logits + g_d
            sk_logits = sk_logits + sk_d
            sw_logits = sw_logits + sw_d

        sk_mask = mask[..., :4]
        sw_mask = mask[..., 4:10]
        wt_mask = mask[..., 10:11]
        cat_mask = torch.cat([
            sk_mask.any(dim=-1, keepdim=True),
            sw_mask.any(dim=-1, keepdim=True),
            wt_mask,
        ], dim=-1)  # (..., 3)

        gate_lp = self._safe_masked_log_softmax(gate_logits, cat_mask)
        sk_lp = self._safe_masked_log_softmax(sk_logits, sk_mask)
        sw_lp = self._safe_masked_log_softmax(sw_logits, sw_mask)

        joint_sk = torch.where(sk_mask, gate_lp[..., 0:1] + sk_lp, torch.full_like(sk_lp, -1e9))
        joint_sw = torch.where(sw_mask, gate_lp[..., 1:2] + sw_lp, torch.full_like(sw_lp, -1e9))
        joint_wt = torch.where(wt_mask, gate_lp[..., 2:3], torch.full_like(wt_mask, -1e9, dtype=gate_lp.dtype))
        return gate_logits, sk_logits, sw_logits, torch.cat([joint_sk, joint_sw, joint_wt], dim=-1)

    def _hierarchical_log_probs(
        self,
        feat: torch.Tensor,
        own_tok: torch.Tensor,
        active_skill_ids: torch.Tensor,
        active_skill_feats: torch.Tensor,
        mask: torch.Tensor,
        *,
        mech_ctx=None,
    ) -> torch.Tensor:
        """分层门控：log P(a) = log P(cat(a)) + log P(a | cat(a))，严格保证非法概率为 0、合法和为 1。"""
        _, _, _, log_probs = self._policy_parts(
            feat, own_tok, active_skill_ids, active_skill_feats, mask, mech_ctx=mech_ctx,
        )
        return log_probs

    def forward_policy_logits(
        self,
        obs_dict: dict[str, torch.Tensor],
        h: torch.Tensor | None = None,
        mask: torch.Tensor | None = None,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        B = obs_dict['global_ids'].shape[0]
        if h is None:
            h = self.init_hidden(B, device=obs_dict['global_ids'].device)
        if mask is None:
            mask = torch.ones((B, self.act_dim), dtype=torch.bool, device=obs_dict['global_ids'].device)
        emb, own_tok = self.encode_public_with_tokens(obs_dict)
        gru_out, next_h = self.gru(emb.unsqueeze(0), h)
        feat = gru_out.squeeze(0)
        log_probs = self._hierarchical_log_probs(
            feat, own_tok, obs_dict['active_skill_ids'], obs_dict['active_skill_feats'], mask,
            mech_ctx=getattr(self, '_last_mech_ctx', None),
        )
        return log_probs, next_h

    @torch.no_grad()
    def act_with_opp_preds(
        self,
        obs_dict: dict[str, torch.Tensor],
        mask: torch.Tensor,
        h: torch.Tensor,
        *,
        deterministic: bool = True,
    ):
        """单次前向同时输出己方动作分布与对手动作/换宠预测分布（供 V3.3 搜索根节点复用）。"""
        emb, own_tok = self.encode_public_with_tokens(obs_dict)
        gru_out, next_h = self.gru(emb.unsqueeze(0), h)
        feat = gru_out.squeeze(0)
        log_probs_all = self._hierarchical_log_probs(
            feat, own_tok, obs_dict['active_skill_ids'], obs_dict['active_skill_feats'], mask,
            mech_ctx=getattr(self, '_last_mech_ctx', None),
        )
        dist = Categorical(logits=log_probs_all)
        action = log_probs_all.argmax(dim=-1) if deterministic else dist.sample()
        sw_probs = F.softmax(self.opp_switch_head(feat), dim=-1)
        act_probs = F.softmax(self.opp_action_head(feat), dim=-1)
        return action, dist.probs, sw_probs, act_probs, next_h

    @torch.no_grad()
    def evaluate_leaves_batch(
        self,
        obs_dict: dict[str, torch.Tensor],
        priv: torch.Tensor | None,
        h: torch.Tensor | None = None,
    ):
        """批量前向推理（供 V3.3 搜索叶子估值与 2-ply 选择性展开复用）。"""
        B = obs_dict['global_ids'].shape[0]
        if h is None:
            h = self.init_hidden(B, device=obs_dict['global_ids'].device)
        emb, own_tok = self.encode_public_with_tokens(obs_dict)
        gru_out, next_h = self.gru(emb.unsqueeze(0), h)
        feat = gru_out.squeeze(0)
        values = (
            self.value_head(torch.cat([feat, priv], dim=-1)).squeeze(-1)
            if priv is not None and getattr(self, 'has_trained_value', True)
            else None
        )
        return values, next_h, feat, own_tok

    def predict_opponent_probs(
        self,
        obs_dict: dict[str, torch.Tensor],
        h: torch.Tensor | None = None,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        """推理期接口（供 V3.3 搜索复用）：返回 (opp_switch_probs: (B,2), opp_action_probs: (B,11))。"""
        B = obs_dict['global_ids'].shape[0]
        if h is None:
            h = self.init_hidden(B, device=obs_dict['global_ids'].device)
        emb, _ = self.encode_public_with_tokens(obs_dict)
        gru_out, _ = self.gru(emb.unsqueeze(0), h)
        feat = gru_out.squeeze(0)
        sw_probs = F.softmax(self.opp_switch_head(feat), dim=-1)
        act_probs = F.softmax(self.opp_action_head(feat), dim=-1)
        return sw_probs, act_probs

    def compute_opp_pred_loss(self, feat: torch.Tensor, opp_actions: torch.Tensor) -> torch.Tensor:
        """基于决策前 feat 对公开已发生的对手动作计算交叉熵辅助损失。"""
        valid = opp_actions >= 0
        if not valid.any():
            return feat.sum() * 0.0
        f_v = feat[valid]
        a_v = opp_actions[valid]
        sw_t = (a_v >= 4).long()
        sw_loss = F.cross_entropy(self.opp_switch_head(f_v), sw_t)
        act_loss = F.cross_entropy(self.opp_action_head(f_v), a_v)
        return 0.5 * (sw_loss + act_loss)

    def _run_gru_by_episodes(self, emb: torch.Tensor, episode_ids: torch.Tensor | None) -> torch.Tensor:
        """按连续 episode_id 分段运行 GRU：仅在新对局起点清零隐状态，局内严格连续传递并保留 BPTT。"""
        N = emb.shape[0]
        if N == 0:
            return emb
        if episode_ids is None:
            h = self.init_hidden(N, device=emb.device)
            gru_out, _ = self.gru(emb.unsqueeze(0), h)
            return gru_out.squeeze(0)
        ep_list = episode_ids.detach().cpu().tolist()
        spans: list[tuple[int, int]] = []
        start = 0
        for i in range(1, N):
            if ep_list[i] != ep_list[start]:
                spans.append((start, i))
                start = i
        spans.append((start, N))
        if len(spans) == N:
            h = self.init_hidden(N, device=emb.device)
            gru_out, _ = self.gru(emb.unsqueeze(0), h)
            return gru_out.squeeze(0)
        max_len = max(e - s for s, e in spans)
        k = len(spans)
        padded = emb.new_zeros((max_len, k, self.hidden_dim))
        for j, (s, e) in enumerate(spans):
            padded[: e - s, j] = emb[s:e]
        h0 = self.init_hidden(k, device=emb.device)
        out_pad, _ = self.gru(padded, h0)
        out = emb.new_empty((N, self.hidden_dim))
        for j, (s, e) in enumerate(spans):
            out[s:e] = out_pad[: e - s, j]
        return out

    def forward_distill_seq(
        self,
        obs_dict: dict[str, torch.Tensor],
        mask: torch.Tensor,
        episode_ids: torch.Tensor | None = None,
    ) -> dict[str, torch.Tensor]:
        """带梯度的按局连续 GRU 前向（供 V3.5 掩码分层蒸馏直接取各头原始 logits）。"""
        emb, own_tok = self.encode_public_with_tokens(obs_dict)
        mech_ctx = getattr(self, '_last_mech_ctx', None)
        feat = self._run_gru_by_episodes(emb, episode_ids)
        gate_logits, sk_logits, sw_logits, log_probs_legal = self._policy_parts(
            feat, own_tok, obs_dict['active_skill_ids'], obs_dict['active_skill_feats'], mask,
            mech_ctx=mech_ctx,
        )
        return {
            'gate_logits': gate_logits,
            'sk_logits': sk_logits,
            'sw_logits': sw_logits,
            'log_probs_legal': log_probs_legal,
            'opp_sw_logits': self.opp_switch_head(feat),
            'opp_act_logits': self.opp_action_head(feat),
            'feat': feat,
        }

    @torch.no_grad()
    def forward_policy_and_opp_seq(
        self,
        obs_dict: dict[str, torch.Tensor],
        mask: torch.Tensor,
        episode_ids: torch.Tensor | None = None,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """按对局连续传递 GRU 隐状态，返回 (policy_probs, opp_sw_probs, opp_act_probs)。"""
        emb, own_tok = self.encode_public_with_tokens(obs_dict)
        mech_ctx = getattr(self, '_last_mech_ctx', None)
        feat = self._run_gru_by_episodes(emb, episode_ids)
        log_probs = self._hierarchical_log_probs(
            feat, own_tok, obs_dict['active_skill_ids'], obs_dict['active_skill_feats'], mask,
            mech_ctx=mech_ctx,
        )
        probs = log_probs.exp()
        sw_probs = F.softmax(self.opp_switch_head(feat), dim=-1)
        act_probs = F.softmax(self.opp_action_head(feat), dim=-1)
        return probs, sw_probs, act_probs

    def compute_bc_loss(
        self,
        obs_dict: dict[str, torch.Tensor],
        mask: torch.Tensor,
        actions: torch.Tensor,
        weights: torch.Tensor | None = None,
        label_smoothing: float = 0.05,
        opp_actions: torch.Tensor | None = None,
        opp_pred_coef: float = 0.0,
        episode_ids: torch.Tensor | None = None,
        gate_pos_weight: float = 1.0,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        emb, own_tok = self.encode_public_with_tokens(obs_dict)
        mech_ctx = getattr(self, '_last_mech_ctx', None)
        feat = self._run_gru_by_episodes(emb, episode_ids)
        log_probs = self._hierarchical_log_probs(
            feat, own_tok, obs_dict['active_skill_ids'], obs_dict['active_skill_feats'], mask,
            mech_ctx=mech_ctx,
        )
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
        else:
            w = torch.ones_like(per_ex_loss, dtype=torch.float32)
        if float(gate_pos_weight) != 1.0:
            is_free_sw_pos = (
                mask[..., :4].any(dim=-1)
                & mask[..., 4:10].any(dim=-1)
                & (actions >= 4)
                & (actions < 10)
            )
            w = torch.where(is_free_sw_pos, w * float(gate_pos_weight), w)
        if weights is not None or float(gate_pos_weight) != 1.0:
            loss = (per_ex_loss * w).sum() / w.sum().clamp(min=1e-8)
            valid = w > 0.0
        else:
            loss = per_ex_loss.mean()
            valid = torch.ones_like(actions, dtype=torch.bool)

        if opp_actions is not None and opp_pred_coef > 0.0:
            loss = loss + opp_pred_coef * self.compute_opp_pred_loss(feat, opp_actions)

        preds = log_probs.argmax(dim=-1)
        if valid.any():
            top1_acc = (preds[valid] == actions[valid]).float().mean()
        else:
            top1_acc = per_ex_loss.new_tensor(0.0)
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
        emb, own_tok = self.encode_public_with_tokens(obs_dict)
        mech_ctx = getattr(self, '_last_mech_ctx', None)
        gru_out, next_h = self.gru(emb.unsqueeze(0), h)
        feat = gru_out.squeeze(0)
        log_probs_all = self._hierarchical_log_probs(
            feat, own_tok, obs_dict['active_skill_ids'], obs_dict['active_skill_feats'], mask,
            mech_ctx=mech_ctx,
        )
        dist = Categorical(logits=log_probs_all)
        action = log_probs_all.argmax(dim=-1) if deterministic else dist.sample()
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
        *,
        return_opp_preds: bool = False,
    ):
        T, B = act_seq.shape
        flat_obs = {k: v.reshape(T * B, *v.shape[2:]) for k, v in obs_seq.items()}
        emb_flat, own_tok_flat = self.encode_public_with_tokens(flat_obs)
        mech_ctx_flat = getattr(self, '_last_mech_ctx', None)
        mech_ctx_seq = None
        if mech_ctx_flat is not None:
            uh, ah = mech_ctx_flat
            mech_ctx_seq = (
                uh.reshape(T, B, *uh.shape[1:]),
                ah.reshape(T, B, *ah.shape[1:]),
            )
        emb_seq = emb_flat.reshape(T, B, self.hidden_dim)
        own_tok_seq = own_tok_flat.reshape(T, B, 6, self.d_model)

        feats = []
        h = h0
        for t in range(T):
            out, h = self.gru(emb_seq[t : t + 1], h)
            feats.append(out.squeeze(0))
            if done_seq[t].any():
                keep = (~done_seq[t]).float().view(1, B, 1)
                h = h * keep

        feat_seq = torch.stack(feats, dim=0)
        log_probs_all = self._hierarchical_log_probs(
            feat_seq, own_tok_seq, obs_seq['active_skill_ids'], obs_seq['active_skill_feats'], mask_seq,
            mech_ctx=mech_ctx_seq,
        )
        dist = Categorical(logits=log_probs_all)
        log_probs = dist.log_prob(act_seq)
        entropy = dist.entropy()
        values = self.value_head(torch.cat([feat_seq, priv_seq], dim=-1)).squeeze(-1)
        if return_opp_preds:
            return log_probs, entropy, values, feat_seq
        return log_probs, entropy, values

    def export_actor_bundle(
        self,
        path: str | Path,
        *,
        obs_version: str | None = None,
        base_checkpoint_sha256: str = '',
    ) -> None:
        state = {
            k: v.detach().cpu()
            for k, v in self.state_dict().items()
            if not k.startswith('value_head.') and not k.startswith('public_value_head.')
        }
        use_obs_ver = obs_version or getattr(self, 'obs_version', ('b99' if self.arch == 'v4' else 'legacy'))
        payload = {
            'arch': self.arch,
            'obs_version': use_obs_ver,
            'schema_hash': B99_SCHEMA_HASH if use_obs_ver == 'b99' else getattr(self, 'schema_hash', ''),
            'mechanism_vocab_hash': MECHANISM_VOCAB_HASH if self.arch == 'v4' else getattr(self, 'mechanism_vocab_hash', ''),
            'base_checkpoint_sha256': base_checkpoint_sha256 or getattr(self, 'base_checkpoint_sha256', ''),
            'actor_state_dict': state,
            'config': dict(self.config),
        }
        torch.save(payload, str(path))


class MechanismResidualAdapter(nn.Module):
    """V4 零初始化机制残差适配器（内部宽 64，无额外零初始化乘法门控）。"""

    def __init__(self, d_model: int = 160, width: int = 64, vocab_size: int = RESOURCE_VOCAB_SIZE):
        super().__init__()
        self.resource_emb = nn.Embedding(vocab_size, 8, padding_idx=0)
        self.vocab_max_id = max(1, vocab_size - 1)

        # unit: 24*3 + 8*2 (主/次资源类型 embedding) = 88
        self.unit_encoder = nn.Sequential(
            nn.Linear(UNIT_MECH_DIM * 3 + 16, width),
            nn.LayerNorm(width),
            nn.SiLU(),
            nn.Linear(width, width),
            nn.LayerNorm(width),
            nn.SiLU(),
        )
        # relation: 8*3 + 8 (目标标记类型 embedding) = 32
        self.relation_encoder = nn.Sequential(
            nn.Linear(TARGET_REL_DIM * 3 + 8, width),
            nn.LayerNorm(width),
            nn.SiLU(),
            nn.Linear(width, width),
            nn.LayerNorm(width),
            nn.SiLU(),
        )
        # action: 16*3 = 48
        self.action_encoder = nn.Sequential(
            nn.Linear(ACTION_COND_DIM * 3, width),
            nn.LayerNorm(width),
            nn.SiLU(),
            nn.Linear(width, width),
            nn.LayerNorm(width),
            nn.SiLU(),
        )

        # 仅 5 个最终 Linear 输出层权重与偏置全零初始化，内层编码器保持正常初始化
        self.unit_out = nn.Linear(width, d_model)
        self.relation_out = nn.Linear(width, d_model)
        self.skill_delta = nn.Linear(width, 1)
        self.gate_delta = nn.Linear(width * 2, 3)
        self.switch_delta = nn.Linear(width, 1)
        for layer in (self.unit_out, self.relation_out, self.skill_delta, self.gate_delta, self.switch_delta):
            nn.init.zeros_(layer.weight)
            nn.init.zeros_(layer.bias)

    def _to_res_id(self, norm_val: torch.Tensor, known: torch.Tensor) -> torch.Tensor:
        raw = torch.round(norm_val * self.vocab_max_id).clamp(0, self.vocab_max_id).long()
        return torch.where(known, raw, torch.zeros_like(raw))

    def encode(
        self,
        obs_dict: dict[str, torch.Tensor],
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        u_v = obs_dict['unit_mechanisms']
        u_k = obs_dict['unit_mechanisms_known']
        u_a = obs_dict['unit_mechanisms_applicable']
        r_v = obs_dict['target_relations']
        r_k = obs_dict['target_relations_known']
        r_a = obs_dict['target_relations_applicable']
        a_v = obs_dict['action_conditions']
        a_k = obs_dict['action_conditions_known']
        a_a = obs_dict['action_conditions_applicable']

        p_id = self._to_res_id(u_v[..., 0], u_k[..., 0])
        s_id = self._to_res_id(u_v[..., 6], u_k[..., 6])
        u_in = torch.cat([
            u_v, u_k.to(u_v.dtype), u_a.to(u_v.dtype),
            self.resource_emb(p_id), self.resource_emb(s_id),
        ], dim=-1)
        unit_h = self.unit_encoder(u_in)  # (N, 12, width)
        unit_delta = self.unit_out(unit_h)  # (N, 12, d_model)

        m_id = self._to_res_id(r_v[..., 2], r_k[..., 2])
        r_in = torch.cat([
            r_v, r_k.to(r_v.dtype), r_a.to(r_v.dtype),
            self.resource_emb(m_id),
        ], dim=-1)
        rel_h = self.relation_encoder(r_in)  # (N, 2, 6, width)
        rel_delta = self.relation_out(rel_h)  # (N, 2, 6, d_model)

        a_in = torch.cat([a_v, a_k.to(a_v.dtype), a_a.to(a_v.dtype)], dim=-1)
        act_h = self.action_encoder(a_in)  # (N, 4, width)

        return (
            unit_delta[:, :6, :],
            unit_delta[:, 6:, :],
            rel_delta[:, 0, :, :],  # 己方前排 → 敌方 6 槽
            rel_delta[:, 1, :, :],  # 敌方前排 → 己方 6 槽
            unit_h[:, :6, :],
            act_h,
        )

    def policy_deltas(
        self,
        unit_h_own: torch.Tensor,
        act_h: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        g_in = torch.cat([act_h.mean(dim=-2), unit_h_own.mean(dim=-2)], dim=-1)
        return (
            self.gate_delta(g_in),
            self.skill_delta(act_h).squeeze(-1),
            self.switch_delta(unit_h_own).squeeze(-1),
        )


class UniversalBattleACV4(UniversalBattleACV32):
    """V4 架构：在 V3.2 骨干上挂接零初始化 MechanismResidualAdapter（保持 V3.2 原特征维度不变）。"""

    arch = 'v4'

    def __init__(self, *, mech_width: int = 64, resource_vocab_size: int = RESOURCE_VOCAB_SIZE, **kwargs):
        super().__init__(**kwargs)
        self.mech_adapter = MechanismResidualAdapter(
            d_model=self.d_model, width=mech_width, vocab_size=resource_vocab_size,
        )
        self.config['mech_width'] = mech_width
        self.config['resource_vocab_size'] = resource_vocab_size
        self.obs_version = 'b99'
        self.schema_hash = B99_SCHEMA_HASH
        self.mechanism_vocab_hash = MECHANISM_VOCAB_HASH
        self.base_checkpoint_sha256 = ''
        self._last_mech_ctx = None

    def encode_public_with_tokens(self, obs_dict: dict[str, torch.Tensor]) -> tuple[torch.Tensor, torch.Tensor]:
        g_ids = obs_dict['global_ids']
        N = g_ids.shape[0]
        dev = g_ids.device
        w_e = self.weather_emb(g_ids[:, 0])
        e_e = self.env_emb(g_ids[:, 1])

        mat = obs_dict.get('matchup_6x6')
        if mat is None:
            mat = torch.zeros((N, 6, 6, self.matchup_feat_dim), dtype=obs_dict['own_slot_feats'].dtype, device=dev)
        own_mat_sum = torch.cat([mat.mean(dim=2), mat.max(dim=2).values], dim=-1)
        opp_mat_sum = torch.cat([mat.mean(dim=1), mat.max(dim=1).values], dim=-1)

        zero_infer = torch.zeros((N, 6, PANEL_INFER_PER_SLOT_DIM), dtype=obs_dict['own_slot_feats'].dtype, device=dev)
        own_in = self._build_side_tokens(
            obs_dict['own_pet_ids'], obs_dict['own_talent_ids'], obs_dict['own_type_ids'],
            obs_dict['own_skill_ids'], obs_dict['own_skill_sem'], obs_dict['own_slot_feats'],
            zero_infer, own_mat_sum, side_idx=0,
        )
        opp_in = self._build_side_tokens(
            obs_dict['opp_pet_ids'], obs_dict['opp_talent_ids'], obs_dict['opp_type_ids'],
            obs_dict['opp_skill_ids'], obs_dict['opp_skill_sem'], obs_dict['opp_slot_feats'],
            obs_dict['opp_panel_infer'], opp_mat_sum, side_idx=1,
        )

        # 进入 Transformer 前注入零初始化机制残差
        if 'unit_mechanisms' in obs_dict:
            u_own_d, u_opp_d, rel_to_opp, rel_to_own, unit_h_own, act_h = self.mech_adapter.encode(obs_dict)
            own_in = own_in + u_own_d + rel_to_own
            opp_in = opp_in + u_opp_d + rel_to_opp
            self._last_mech_ctx = (unit_h_own, act_h)
        else:
            self._last_mech_ctx = None

        tokens = self.token_norm(self.team_transformer(torch.cat([own_in, opp_in], dim=1)))
        own_tok = tokens[:, :6, :]
        opp_tok = tokens[:, 6:, :]
        flat_h = self.team_flat_proj(tokens.reshape(N, -1))
        pool_h = torch.cat([
            own_tok.mean(dim=1), own_tok.max(dim=1).values,
            opp_tok.mean(dim=1), opp_tok.max(dim=1).values,
        ], dim=-1)

        hist_h = self.hist_proj(self.hist_step_proj(obs_dict['turn_history']).reshape(N, -1))
        am = obs_dict['action_mem']
        am_inv = torch.cat([am[:, 0:4].sum(dim=-1, keepdim=True), am[:, 4:]], dim=-1)
        cat = torch.cat([w_e, e_e, obs_dict['global_feats'], am_inv, hist_h, flat_h, pool_h], dim=-1)
        return self.res_block(self.fusion(cat)), own_tok


def compute_anchor_kl_v3(
    mode: str,
    log_probs_all: torch.Tensor,
    ref_probs: torch.Tensor,
    mask: torch.Tensor,
    *,
    sk_logits: torch.Tensor | None = None,
    sw_logits: torch.Tensor | None = None,
) -> torch.Tensor:
    """计算 Anchor KL 惩罚：
    - coupled（默认）：对完整联合分布 P(a) 计算 KL(ref || cur)，与历史口径逐位一致；
    - decoupled：仅对条件技能分布 P(skill|stay) 与条件换宠分布 P(slot|switch) 施加 KL，
      数学上完全脱离 gate_head / mech_adapter.gate_delta 的梯度路径。
    """
    if mode == 'coupled':
        valid_rp = (ref_probs > 1e-8) & mask
        safe_rp = torch.where(valid_rp, ref_probs, torch.ones_like(ref_probs))
        safe_lp = torch.where(valid_rp, log_probs_all, torch.zeros_like(log_probs_all))
        per_kl = torch.where(valid_rp, ref_probs * (torch.log(safe_rp) - safe_lp), torch.zeros_like(ref_probs)).sum(dim=-1)
        return per_kl.mean()
    if mode != 'decoupled':
        raise ValueError(f'未知 anchor_kl_mode: {mode!r}，允许 ("coupled", "decoupled")')
    if sk_logits is None or sw_logits is None:
        raise ValueError('decoupled Anchor KL 需要提供 sk_logits 与 sw_logits')

    sk_mask = mask[..., :4]
    sw_mask = mask[..., 4:10]
    sk_lp = UniversalBattleACV32._safe_masked_log_softmax(sk_logits, sk_mask)
    sw_lp = UniversalBattleACV32._safe_masked_log_softmax(sw_logits, sw_mask)

    def _cond_kl(r_slice: torch.Tensor, c_lp: torch.Tensor, c_mask: torch.Tensor, min_sum: float) -> torch.Tensor:
        r_masked = torch.where(c_mask, r_slice.clamp(min=0.0), torch.zeros_like(r_slice))
        r_sum = r_masked.sum(dim=-1, keepdim=True)
        row_ok = (r_sum.squeeze(-1) > min_sum) & (c_mask.sum(dim=-1) >= 2)
        r_norm = r_masked / r_sum.clamp(min=1e-30)
        v = (r_norm > 1e-8) & c_mask & row_ok.unsqueeze(-1)
        safe_r = torch.where(v, r_norm, torch.ones_like(r_norm))
        safe_l = torch.where(v, c_lp, torch.zeros_like(c_lp))
        return torch.where(v, r_norm * (torch.log(safe_r) - safe_l), torch.zeros_like(r_norm)).sum(dim=-1)

    kl_sk = _cond_kl(ref_probs[..., :4], sk_lp, sk_mask, 1e-8)
    kl_sw = _cond_kl(ref_probs[..., 4:10], sw_lp, sw_mask, 1e-18)
    return (kl_sk + kl_sw).mean()


def build_model_v3(arch: str = 'v3_2', **kwargs) -> nn.Module:
    if arch == 'v3_1':
        return UniversalBattleACV3(**kwargs)
    if arch == 'v3_2':
        return UniversalBattleACV32(**kwargs)
    if arch == 'v4':
        return UniversalBattleACV4(**kwargs)
    raise ValueError(f'未知 V3/V4 模型架构: {arch}')


def load_actor_bundle_v3(
    path: str | Path,
    device: str | torch.device = 'cpu',
    *,
    target_arch: str | None = None,
):
    ckpt = torch.load(str(path), map_location=device, weights_only=False)
    cfg = dict(ckpt.get('config', {}))
    sd = ckpt.get('actor_state_dict')
    if sd is None:
        sd = ckpt.get('model', ckpt)
    src_arch = ckpt.get('arch') or (
        'v4' if any(k.startswith('mech_adapter.') for k in sd)
        else ('v3_2' if ('d_model' in cfg or any('team_transformer' in k for k in sd)) else 'v3_1')
    )
    arch = target_arch or src_arch
    model = build_model_v3(arch, **cfg).to(device)
    res = model.load_state_dict(sd, strict=False)

    # 显式 missing / unexpected key 白名单校验（禁止盲目 strict=False 掩盖结构错误）
    allow_missing_prefixes = ('value_head.', 'public_value_head.')
    if src_arch == 'v3_2' and arch == 'v4':
        allow_missing_prefixes = allow_missing_prefixes + ('mech_adapter.',)
    bad_missing = [k for k in res.missing_keys if not k.startswith(allow_missing_prefixes)]
    bad_unexpected = [k for k in res.unexpected_keys if not k.startswith(('public_value_head.',))]
    if bad_missing or bad_unexpected:
        raise RuntimeError(
            f'权重加载白名单校验失败 (src={src_arch}, dst={arch}): '
            f'bad_missing={bad_missing[:10]}, bad_unexpected={bad_unexpected[:10]}'
        )

    model.has_trained_value = any(k.startswith('value_head.') for k in sd)
    model.public_value_head = None
    model.has_public_value = False
    model.obs_version = ckpt.get('obs_version', 'b99' if arch == 'v4' else 'legacy')
    model.schema_hash = ckpt.get('schema_hash', B99_SCHEMA_HASH if arch == 'v4' else '')
    model.mechanism_vocab_hash = ckpt.get('mechanism_vocab_hash', MECHANISM_VOCAB_HASH if arch == 'v4' else '')
    model.base_checkpoint_sha256 = ckpt.get('base_checkpoint_sha256', '')
    model.eval()
    return model
