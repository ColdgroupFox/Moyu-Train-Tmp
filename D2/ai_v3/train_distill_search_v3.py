"""Batch 109: V4.2 搜索策略蒸馏训练器（截断 BPTT 连续 GRU、掩码分层 KL、对手头校准、温和 u200 Anchor KL）。"""
import argparse
import copy
import json
import os
from pathlib import Path
import sys
import time
from typing import Any

D2_DIR = Path(__file__).resolve().parent.parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from ai_v3.calibrate_opp_heads_v3 import (
    NON_OBS_KEYS,
    _atomic_write_json,
    _check_contiguous_episodes,
    _roc_auc,
    compute_file_sha256,
    validate_train_val_disjoint,
)
from ai_v3.mechanisms99 import B99_SCHEMA_HASH, MECHANISM_VOCAB_HASH
from ai_v3.model_v3 import compute_anchor_kl_v3, load_actor_bundle_v3

HEAD_PREFIXES = (
    'gate_head.',
    'skill_scorer.',
    'switch_scorer.',
    'opp_switch_head.',
    'opp_action_head.',
)
EXCLUDED_VALUE_PREFIXES = ('value_head.', 'public_value_head.')

SUPERVISION_KEYS = (
    'mask',
    'search_action',
    'search_policy_probs',
    'is_active_switch',
    'is_replacement',
    'can_switch',
    'supervise_mask',
    'opp_action',
    'opp_is_active_switch',
    'opp_is_replacement',
    'opp_can_switch',
    'game_id',
    'episode_id',
    'side',
    'is_val',
)


def _atomic_torch_save_strict(path: Path, payload: dict[str, Any]) -> None:
    """原子保存权重：写入 tmp -> flush+fsync -> r+b fsync 复核 -> os.replace -> os.sync。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + '.tmp')
    try:
        with open(tmp_path, 'wb') as f:
            torch.save(payload, f)
            f.flush()
            os.fsync(f.fileno())
        with open(tmp_path, 'r+b') as f:
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
        if hasattr(os, 'sync'):
            os.sync()
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def load_selfplay_trajectories(data_dir: str | Path) -> dict[str, Any]:
    """读取 Batch 107b 分片目录，严格按 is_val 切分并保持完整连续 (game_id, side) 轨迹。"""
    dd = Path(data_dir)
    manifest_p = dd / 'manifest.json'
    if manifest_p.is_file():
        manifest = json.loads(manifest_p.read_text(encoding='utf-8'))
        if manifest.get('obs_version') != 'b99':
            raise ValueError(f'期望 obs_version=b99，实际为 {manifest.get("obs_version")}')
        if manifest.get('schema_hash') != B99_SCHEMA_HASH:
            raise ValueError(f'schema_hash 不匹配: {manifest.get("schema_hash")} != {B99_SCHEMA_HASH}')

    shards = sorted(dd.glob('shard_*.npz'))
    if not shards:
        raise FileNotFoundError(f'未在 {dd} 找到任何 shard_*.npz')

    obs_keys: list[str] | None = None
    seen_eids: set[int] = set()
    train_eps: list[dict[str, Any]] = []
    val_eps: list[dict[str, Any]] = []
    all_gids: list[np.ndarray] = []
    all_is_val: list[np.ndarray] = []

    for sp in shards:
        with np.load(sp, allow_pickle=False) as z:
            cur_obs_keys = sorted(k for k in z.files if k not in NON_OBS_KEYS)
            if obs_keys is None:
                obs_keys = cur_obs_keys
            elif cur_obs_keys != obs_keys:
                raise ValueError(f'分片 {sp.name} 观测键不一致: {len(cur_obs_keys)} != {len(obs_keys)}')

            missing_sup = [k for k in SUPERVISION_KEYS if k not in z.files]
            if missing_sup:
                raise ValueError(f'分片 {sp.name} 缺少监督键: {missing_sup}')

            ep_ids = np.asarray(z['episode_id'], dtype=np.int64)
            spans = _check_contiguous_episodes(ep_ids, sp.name)
            gids_all = np.asarray(z['game_id'], dtype=np.int64)
            is_val_all = np.asarray(z['is_val'], dtype=bool)
            all_gids.append(gids_all)
            all_is_val.append(is_val_all)

            raw_obs = {k: z[k] for k in obs_keys}
            raw_sup = {k: z[k] for k in SUPERVISION_KEYS}

            for s, e in spans:
                eid = int(ep_ids[s])
                if eid in seen_eids:
                    raise ValueError(f'跨分片重复出现 episode_id={eid} ({sp.name})')
                seen_eids.add(eid)

                ep_gids = gids_all[s:e]
                ep_val = is_val_all[s:e]
                if np.any(ep_gids != ep_gids[0]):
                    raise ValueError(f'episode_id={eid} 内存在多个 game_id ({sp.name})')
                if np.any(ep_val != ep_val[0]):
                    raise ValueError(f'episode_id={eid} 内存在混合 train/val 标记 ({sp.name})')

                ep_obs: dict[str, np.ndarray] = {}
                for k in obs_keys:
                    arr = raw_obs[k][s:e]
                    ep_obs[k] = np.ascontiguousarray(arr)

                ep_dict: dict[str, Any] = {
                    'episode_id': eid,
                    'game_id': int(ep_gids[0]),
                    'side': int(raw_sup['side'][s]),
                    'is_val': bool(ep_val[0]),
                    'length': int(e - s),
                    'obs': ep_obs,
                    'mask': np.ascontiguousarray(raw_sup['mask'][s:e], dtype=bool),
                    'search_action': np.ascontiguousarray(raw_sup['search_action'][s:e], dtype=np.int64),
                    'search_policy_probs': np.ascontiguousarray(raw_sup['search_policy_probs'][s:e], dtype=np.float32),
                    'is_active_switch': np.ascontiguousarray(raw_sup['is_active_switch'][s:e], dtype=bool),
                    'is_replacement': np.ascontiguousarray(raw_sup['is_replacement'][s:e], dtype=bool),
                    'can_switch': np.ascontiguousarray(raw_sup['can_switch'][s:e], dtype=bool),
                    'supervise_mask': np.ascontiguousarray(raw_sup['supervise_mask'][s:e], dtype=bool),
                    'opp_action': np.ascontiguousarray(raw_sup['opp_action'][s:e], dtype=np.int64),
                    'opp_is_active_switch': np.ascontiguousarray(raw_sup['opp_is_active_switch'][s:e], dtype=bool),
                    'opp_is_replacement': np.ascontiguousarray(raw_sup['opp_is_replacement'][s:e], dtype=bool),
                    'opp_can_switch': np.ascontiguousarray(raw_sup['opp_can_switch'][s:e], dtype=bool),
                }
                if ep_dict['is_val']:
                    val_eps.append(ep_dict)
                else:
                    train_eps.append(ep_dict)

    assert obs_keys is not None
    tr_gids, va_gids = validate_train_val_disjoint(
        np.concatenate(all_gids, axis=0),
        np.concatenate(all_is_val, axis=0),
        label='Batch109Distill',
    )
    return {
        'train_episodes': train_eps,
        'val_episodes': val_eps,
        'obs_keys': obs_keys,
        'train_games': len(tr_gids),
        'val_games': len(va_gids),
        'train_steps': int(sum(ep['length'] for ep in train_eps)),
        'val_steps': int(sum(ep['length'] for ep in val_eps)),
    }


def _to_torch_typed(arr: np.ndarray, device: torch.device) -> torch.Tensor:
    if arr.dtype == np.bool_:
        return torch.from_numpy(arr).to(device=device, dtype=torch.bool)
    if np.issubdtype(arr.dtype, np.integer):
        return torch.from_numpy(arr.astype(np.int64, copy=False)).to(device=device, dtype=torch.int64)
    return torch.from_numpy(arr.astype(np.float32, copy=False)).to(device=device, dtype=torch.float32)


def collate_episode_chunk(
    episodes: list[dict[str, Any]],
    obs_keys: list[str],
    t0: int,
    seq_len: int,
    device: torch.device,
) -> tuple[list[int], dict[str, torch.Tensor], dict[str, torch.Tensor], int, int]:
    """将一批仍未结束的轨迹在 [t0, t0+seq_len) 切片并打包为时间优先 (L*B, ...) 张量。"""
    active_indices = [i for i, ep in enumerate(episodes) if ep['length'] > t0]
    if not active_indices:
        return [], {}, {}, 0, 0
    active_eps = [episodes[i] for i in active_indices]
    B = len(active_eps)
    L = min(int(seq_len), max(ep['length'] - t0 for ep in active_eps))

    pad_valid_np = np.zeros((L, B), dtype=bool)
    obs_t: dict[str, torch.Tensor] = {}
    for k in obs_keys:
        sample = active_eps[0]['obs'][k]
        if sample.dtype == np.bool_:
            buf = np.zeros((L, B, *sample.shape[1:]), dtype=bool)
        elif np.issubdtype(sample.dtype, np.integer):
            buf = np.zeros((L, B, *sample.shape[1:]), dtype=np.int64)
        else:
            buf = np.zeros((L, B, *sample.shape[1:]), dtype=np.float32)
        for j, ep in enumerate(active_eps):
            ln = min(L, ep['length'] - t0)
            buf[:ln, j] = ep['obs'][k][t0 : t0 + ln]
            if k == obs_keys[0]:
                pad_valid_np[:ln, j] = True
        obs_t[k] = _to_torch_typed(buf.reshape(L * B, *sample.shape[1:]), device)

    def _pack_field(key: str, dtype: Any, fill_val: Any = 0) -> np.ndarray:
        sample = active_eps[0][key]
        buf = np.full((L, B, *sample.shape[1:]), fill_val, dtype=dtype)
        for j, ep in enumerate(active_eps):
            ln = min(L, ep['length'] - t0)
            buf[:ln, j] = ep[key][t0 : t0 + ln]
        return buf.reshape(L * B, *sample.shape[1:])

    mask_buf = _pack_field('mask', bool, False)
    pad_valid_flat = pad_valid_np.reshape(L * B)
    # 无效填充位强制置 wait 合法，避免 _safe_masked_log_softmax 产生全 False 行 NaN
    mask_buf[~pad_valid_flat, 10] = True

    batch_t: dict[str, torch.Tensor] = {
        'pad_valid': torch.from_numpy(pad_valid_flat).to(device=device, dtype=torch.bool),
        'mask': torch.from_numpy(mask_buf).to(device=device, dtype=torch.bool),
        'search_action': torch.from_numpy(_pack_field('search_action', np.int64, 0)).to(device=device, dtype=torch.int64),
        'search_policy_probs': torch.from_numpy(_pack_field('search_policy_probs', np.float32, 0.0)).to(device=device, dtype=torch.float32),
        'is_active_switch': torch.from_numpy(_pack_field('is_active_switch', bool, False)).to(device=device, dtype=torch.bool),
        'is_replacement': torch.from_numpy(_pack_field('is_replacement', bool, False)).to(device=device, dtype=torch.bool),
        'can_switch': torch.from_numpy(_pack_field('can_switch', bool, False)).to(device=device, dtype=torch.bool),
        'supervise_mask': torch.from_numpy(_pack_field('supervise_mask', bool, False)).to(device=device, dtype=torch.bool),
        'opp_action': torch.from_numpy(_pack_field('opp_action', np.int64, -1)).to(device=device, dtype=torch.int64),
        'opp_is_active_switch': torch.from_numpy(_pack_field('opp_is_active_switch', bool, False)).to(device=device, dtype=torch.bool),
        'opp_is_replacement': torch.from_numpy(_pack_field('opp_is_replacement', bool, False)).to(device=device, dtype=torch.bool),
        'opp_can_switch': torch.from_numpy(_pack_field('opp_can_switch', bool, False)).to(device=device, dtype=torch.bool),
    }
    return active_indices, obs_t, batch_t, L, B


def forward_trajectory_chunk(
    model: nn.Module,
    obs_t: dict[str, torch.Tensor],
    mask_flat: torch.Tensor,
    h_in: torch.Tensor,
    seq_len: int,
    batch_size: int,
) -> dict[str, torch.Tensor]:
    """轨迹内连续 GRU 分块前向，严格透传 V4 mech_ctx 至 _policy_parts。"""
    emb_flat, own_tok_flat = model.encode_public_with_tokens(obs_t)
    mech_ctx_flat = getattr(model, '_last_mech_ctx', None)
    emb_seq = emb_flat.reshape(seq_len, batch_size, model.hidden_dim)
    gru_out, next_h = model.gru(emb_seq, h_in)
    feat_flat = gru_out.reshape(seq_len * batch_size, model.hidden_dim)
    _, _, _, log_probs_legal = model._policy_parts(
        feat_flat,
        own_tok_flat,
        obs_t['active_skill_ids'],
        obs_t['active_skill_feats'],
        mask_flat,
        mech_ctx=mech_ctx_flat,
    )
    opp_sw_logits = model.opp_switch_head(feat_flat)
    opp_act_logits = model.opp_action_head(feat_flat)
    return {
        'log_probs_legal': log_probs_legal,
        'opp_sw_logits': opp_sw_logits,
        'opp_act_logits': opp_act_logits,
        'feat': feat_flat,
        'next_h': next_h,
    }


def compute_policy_kl_per_step(
    log_probs_legal: torch.Tensor,
    target_probs: torch.Tensor,
    mask: torch.Tensor,
) -> tuple[torch.Tensor, torch.Tensor]:
    """严格只在合法动作掩码上计算每步 KL(target_probs || pi_theta)，非法位置零影响。"""
    q_legal = torch.where(mask, target_probs.clamp(min=0.0), torch.zeros_like(target_probs))
    q_sum = q_legal.sum(dim=-1, keepdim=True)
    has_mass = q_sum.squeeze(-1) > 1e-8
    q = q_legal / q_sum.clamp(min=1e-30)
    active = (q > 1e-8) & mask & has_mass.unsqueeze(-1)
    safe_q = torch.where(active, q, torch.ones_like(q))
    safe_lp = torch.where(active, log_probs_legal, torch.zeros_like(log_probs_legal))
    per_kl = torch.where(active, q * (torch.log(safe_q) - safe_lp), torch.zeros_like(q)).sum(dim=-1)
    return per_kl, has_mass


def compute_policy_kl_loss(
    log_probs_legal: torch.Tensor,
    target_probs: torch.Tensor,
    mask: torch.Tensor,
    valid_mask: torch.Tensor,
) -> torch.Tensor:
    per_kl, has_mass = compute_policy_kl_per_step(log_probs_legal, target_probs, mask)
    row_ok = valid_mask & has_mass
    if not row_ok.any():
        return log_probs_legal.sum() * 0.0
    return per_kl[row_ok].mean()


def compute_opp_calibration_losses(
    opp_sw_logits: torch.Tensor,
    opp_act_logits: torch.Tensor,
    batch_t: dict[str, torch.Tensor],
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    """严格复用 Batch 108a 无加权对手头掩码：排除死后强制替换步。"""
    pad_valid = batch_t['pad_valid']
    opp_rep = batch_t['opp_is_replacement']
    opp_can = batch_t['opp_can_switch']
    opp_act = batch_t['opp_action']
    opp_is_sw = batch_t['opp_is_active_switch']

    sw_m = pad_valid & opp_can & (~opp_rep)
    act_m = pad_valid & (~opp_rep) & (opp_act >= 0) & (opp_act < 10)

    if sw_m.any():
        loss_sw = F.cross_entropy(opp_sw_logits[sw_m], opp_is_sw[sw_m].long())
    else:
        loss_sw = opp_sw_logits.sum() * 0.0

    if act_m.any():
        loss_act = F.cross_entropy(opp_act_logits[act_m], opp_act[act_m])
    else:
        loss_act = opp_act_logits.sum() * 0.0
    return loss_sw, loss_act, sw_m, act_m


def build_diff_lr_param_groups(
    model: nn.Module,
    *,
    lr_trunk: float = 5e-5,
    lr_head: float = 2e-4,
    weight_decay: float = 1e-4,
) -> list[dict[str, Any]]:
    """构造差分学习率参数组：主干/GRU/mech_adapter 用 lr_trunk，五头用 lr_head，冻结 value_head。"""
    trunk_params: list[torch.nn.Parameter] = []
    head_params: list[torch.nn.Parameter] = []
    trunk_names: list[str] = []
    head_names: list[str] = []

    for name, param in model.named_parameters():
        if name.startswith(EXCLUDED_VALUE_PREFIXES):
            param.requires_grad_(False)
            continue
        param.requires_grad_(True)
        if name.startswith(HEAD_PREFIXES):
            head_params.append(param)
            head_names.append(name)
        else:
            trunk_params.append(param)
            trunk_names.append(name)

    if not trunk_params or not head_params:
        raise RuntimeError(f'差分学习率参数组为空: trunk={len(trunk_params)}, heads={len(head_params)}')

    return [
        {'name': 'trunk', 'params': trunk_params, 'param_names': trunk_names, 'lr': float(lr_trunk), 'weight_decay': float(weight_decay)},
        {'name': 'heads', 'params': head_params, 'param_names': head_names, 'lr': float(lr_head), 'weight_decay': float(weight_decay)},
    ]


@torch.no_grad()
def evaluate_distill_val(
    model: nn.Module,
    episodes: list[dict[str, Any]],
    obs_keys: list[str],
    device: str | torch.device,
    *,
    seq_len: int = 64,
    batch_episodes: int = 32,
) -> dict[str, Any]:
    """按完整连续轨迹顺序评估验证集全部策略蒸馏与对手头指标。"""
    model.eval()
    dev = torch.device(device)

    kl_all: list[np.ndarray] = []
    kl_nonrep: list[np.ndarray] = []
    kl_rep: list[np.ndarray] = []
    top1_all: list[np.ndarray] = []
    top1_nonrep: list[np.ndarray] = []
    top1_active_sw: list[np.ndarray] = []
    top1_rep: list[np.ndarray] = []
    pred_active_sw_probs: list[np.ndarray] = []
    true_active_sw_flags: list[np.ndarray] = []

    opp_sw_nll_sum = 0.0
    opp_sw_cnt = 0
    opp_sw_probs_all: list[np.ndarray] = []
    opp_sw_y_all: list[np.ndarray] = []

    opp_act_nll_sum = 0.0
    opp_act_top1_sum = 0
    opp_act_cnt = 0

    for bi in range(0, len(episodes), max(1, int(batch_episodes))):
        cur_eps = episodes[bi : bi + max(1, int(batch_episodes))]
        h = model.init_hidden(len(cur_eps), device=dev)
        t0 = 0
        while cur_eps:
            active_idx, obs_t, batch_t, L, B = collate_episode_chunk(cur_eps, obs_keys, t0, seq_len, dev)
            if not active_idx:
                break
            if len(active_idx) != len(cur_eps):
                cur_eps = [cur_eps[i] for i in active_idx]
                h = h[:, active_idx, :]
            out = forward_trajectory_chunk(model, obs_t, batch_t['mask'], h, L, B)
            h = out['next_h']
            t0 += L

            lp = out['log_probs_legal']
            probs = lp.exp()
            mask = batch_t['mask']
            pad_valid = batch_t['pad_valid']
            sup = pad_valid & batch_t['supervise_mask']
            is_rep = batch_t['is_replacement']
            is_act_sw = batch_t['is_active_switch']
            can_sw = batch_t['can_switch']
            tgt_a = batch_t['search_action']

            per_kl, has_mass = compute_policy_kl_per_step(lp, batch_t['search_policy_probs'], mask)
            preds = lp.argmax(dim=-1)
            correct = (preds == tgt_a).float()

            m_all = sup & has_mass
            if m_all.any():
                kl_all.append(per_kl[m_all].cpu().numpy())
            m_nr = sup & (~is_rep) & has_mass
            if m_nr.any():
                kl_nonrep.append(per_kl[m_nr].cpu().numpy())
            m_rp = sup & is_rep & has_mass
            if m_rp.any():
                kl_rep.append(per_kl[m_rp].cpu().numpy())

            if sup.any():
                top1_all.append(correct[sup].cpu().numpy())
            if (sup & (~is_rep)).any():
                top1_nonrep.append(correct[sup & (~is_rep)].cpu().numpy())
            if (sup & is_act_sw).any():
                top1_active_sw.append(correct[sup & is_act_sw].cpu().numpy())
            if (sup & is_rep).any():
                top1_rep.append(correct[sup & is_rep].cpu().numpy())

            free_sw_m = sup & (~is_rep) & can_sw
            if free_sw_m.any():
                p_sw_me = probs[free_sw_m, 4:10].sum(dim=-1)
                pred_active_sw_probs.append(p_sw_me.cpu().numpy())
                true_active_sw_flags.append(is_act_sw[free_sw_m].float().cpu().numpy())

            opp_sw_m = pad_valid & batch_t['opp_can_switch'] & (~batch_t['opp_is_replacement'])
            if opp_sw_m.any():
                logits_sw = out['opp_sw_logits'][opp_sw_m]
                y_sw = batch_t['opp_is_active_switch'][opp_sw_m].long()
                opp_sw_nll_sum += float(F.cross_entropy(logits_sw, y_sw, reduction='sum').item())
                opp_sw_cnt += int(y_sw.numel())
                opp_sw_probs_all.append(F.softmax(logits_sw, dim=-1)[:, 1].cpu().numpy())
                opp_sw_y_all.append(y_sw.cpu().numpy())

            opp_act_m = pad_valid & (~batch_t['opp_is_replacement']) & (batch_t['opp_action'] >= 0) & (batch_t['opp_action'] < 10)
            if opp_act_m.any():
                logits_a = out['opp_act_logits'][opp_act_m]
                y_a = batch_t['opp_action'][opp_act_m]
                opp_act_nll_sum += float(F.cross_entropy(logits_a, y_a, reduction='sum').item())
                opp_act_top1_sum += int((logits_a.argmax(dim=-1) == y_a).sum().item())
                opp_act_cnt += int(y_a.numel())

    def _mean_or_none(chunks: list[np.ndarray]) -> float | None:
        if not chunks:
            return None
        return round(float(np.concatenate(chunks, axis=0).mean()), 6)

    def _cnt(chunks: list[np.ndarray]) -> int:
        return int(sum(len(c) for c in chunks))

    opp_sw_auc = opp_sw_nll = opp_sw_brier = mean_pred_opp_sw = pos_rate_opp_sw = None
    if opp_sw_cnt > 0:
        p_all = np.concatenate(opp_sw_probs_all, axis=0).astype(np.float64)
        y_all = np.concatenate(opp_sw_y_all, axis=0).astype(np.int64)
        opp_sw_nll = round(opp_sw_nll_sum / opp_sw_cnt, 6)
        opp_sw_brier = round(float(np.mean((p_all - y_all) ** 2)), 6)
        auc_v = _roc_auc(y_all, p_all)
        opp_sw_auc = round(auc_v, 6) if auc_v is not None else None
        mean_pred_opp_sw = round(float(p_all.mean()), 6)
        pos_rate_opp_sw = round(float(y_all.mean()), 6)

    return {
        'policy_kl': _mean_or_none(kl_all),
        'policy_kl_non_replacement': _mean_or_none(kl_nonrep),
        'policy_kl_replacement': _mean_or_none(kl_rep),
        'search_top1': _mean_or_none(top1_all),
        'non_replacement_top1': _mean_or_none(top1_nonrep),
        'active_sw_top1': _mean_or_none(top1_active_sw),
        'replacement_top1': _mean_or_none(top1_rep),
        'mean_pred_active_sw_prob': _mean_or_none(pred_active_sw_probs),
        'true_active_sw_rate': _mean_or_none(true_active_sw_flags),
        'opp_sw_auc': opp_sw_auc,
        'opp_sw_nll': opp_sw_nll,
        'opp_sw_brier': opp_sw_brier,
        'mean_pred_opp_sw_prob': mean_pred_opp_sw,
        'pos_rate_opp_sw': pos_rate_opp_sw,
        'opp_act_top1': round(opp_act_top1_sum / opp_act_cnt, 6) if opp_act_cnt > 0 else None,
        'opp_act_nll': round(opp_act_nll_sum / opp_act_cnt, 6) if opp_act_cnt > 0 else None,
        'counts': {
            'policy_kl_steps': _cnt(kl_all),
            'non_replacement_steps': _cnt(top1_nonrep),
            'active_sw_steps': _cnt(top1_active_sw),
            'replacement_steps': _cnt(top1_rep),
            'free_sw_steps': _cnt(pred_active_sw_probs),
            'opp_sw_steps': opp_sw_cnt,
            'opp_act_steps': opp_act_cnt,
        },
    }


@torch.no_grad()
def evaluate_human_val(
    model: nn.Module,
    human_val_npz: str | Path,
    device: str | torch.device,
) -> dict[str, Any]:
    """可选只读真人天梯验证集监控（严格按 val_episode_id 连续运行 GRU，保留 bool 掩码）。"""
    model.eval()
    dev = torch.device(device)
    with np.load(str(human_val_npz), allow_pickle=False) as z:
        non_obs_suffixes = {'mask', 'action', 'opp_action', 'weight', 'episode_id', 'step_idx', 'supervise_mask'}
        obs_t: dict[str, torch.Tensor] = {}
        for k in z.files:
            if not k.startswith('val_'):
                continue
            suffix = k[4:]
            if suffix in non_obs_suffixes:
                continue
            obs_t[suffix] = _to_torch_typed(np.asarray(z[k]), dev)

        mask_t = _to_torch_typed(np.asarray(z['val_mask'], dtype=bool), dev)
        act_t = _to_torch_typed(np.asarray(z['val_action'], dtype=np.int64), dev)
        ep_t = _to_torch_typed(np.asarray(z['val_episode_id'], dtype=np.int64), dev)
        if 'val_supervise_mask' in z.files:
            sup_t = _to_torch_typed(np.asarray(z['val_supervise_mask'], dtype=bool), dev)
        else:
            sup_t = torch.ones_like(act_t, dtype=torch.bool)

    probs, _, _ = model.forward_policy_and_opp_seq(obs_t, mask_t, ep_t)
    preds = probs.argmax(dim=-1)
    has_sk = mask_t[:, :4].any(dim=-1)
    has_sw = mask_t[:, 4:10].any(dim=-1)
    free_sw = sup_t & has_sk & has_sw
    human_sw_pos = free_sw & (act_t >= 4) & (act_t < 10)

    return {
        'human_top1': round(float((preds[sup_t] == act_t[sup_t]).float().mean().item()), 6) if sup_t.any() else None,
        'human_sw_top1': round(float((preds[human_sw_pos] == act_t[human_sw_pos]).float().mean().item()), 6) if human_sw_pos.any() else None,
        'human_mean_pred_sw_prob': round(float(probs[free_sw, 4:10].sum(dim=-1).mean().item()), 6) if free_sw.any() else None,
        'counts': {
            'sup_steps': int(sup_t.sum().item()),
            'free_sw_steps': int(free_sw.sum().item()),
            'human_sw_pos_steps': int(human_sw_pos.sum().item()),
        },
    }


def _fmt_metric(v: float | None, digits: int = 4) -> str:
    return 'None' if v is None else f'{v:.{digits}f}'


def _log_eval_line(tag: str, vm: dict[str, Any], hm: dict[str, Any] | None = None) -> None:
    msg = (
        f'[{tag}] val_kl={_fmt_metric(vm["policy_kl"])} '
        f'(nr={_fmt_metric(vm["policy_kl_non_replacement"])}, rep={_fmt_metric(vm["policy_kl_replacement"])}) '
        f'top1={_fmt_metric(vm["search_top1"])} act_sw_top1={_fmt_metric(vm["active_sw_top1"])} '
        f'rep_top1={_fmt_metric(vm["replacement_top1"])} pred_sw={_fmt_metric(vm["mean_pred_active_sw_prob"])} | '
        f'opp_auc={_fmt_metric(vm["opp_sw_auc"])} opp_nll={_fmt_metric(vm["opp_sw_nll"])} '
        f'pred_opp_sw={_fmt_metric(vm["mean_pred_opp_sw_prob"])} opp_act_top1={_fmt_metric(vm["opp_act_top1"])}'
    )
    if hm is not None:
        msg += (
            f' | human_top1={_fmt_metric(hm["human_top1"])} '
            f'human_sw_top1={_fmt_metric(hm["human_sw_top1"])} '
            f'human_pred_sw={_fmt_metric(hm["human_mean_pred_sw_prob"])}'
        )
    print(msg, flush=True)


def train_distill_search(
    *,
    checkpoint: str | Path,
    data_dir: str | Path,
    output_dir: str | Path,
    human_val_npz: str | Path | None = None,
    epochs: int = 12,
    seq_len: int = 64,
    batch_episodes: int = 16,
    lr_trunk: float = 5e-5,
    lr_head: float = 2e-4,
    weight_decay: float = 1e-4,
    grad_clip: float = 1.0,
    opp_sw_weight: float = 0.5,
    opp_act_weight: float = 0.25,
    anchor_kl_coef: float = 0.02,
    seed: int = 42,
    device: str = 'auto',
) -> dict[str, Any]:
    if device == 'auto':
        dev = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    else:
        dev = torch.device(device)

    torch.manual_seed(seed)
    np.random.seed(seed)
    rng = np.random.default_rng(seed)
    t0 = time.perf_counter()

    ckpt_path = Path(checkpoint)
    ckpt_sha = compute_file_sha256(ckpt_path)
    raw_ckpt = torch.load(str(ckpt_path), map_location='cpu', weights_only=False)

    model = load_actor_bundle_v3(ckpt_path, device=dev)
    ref_model: nn.Module | None = None
    if float(anchor_kl_coef) > 0.0:
        ref_model = load_actor_bundle_v3(ckpt_path, device=dev)
        ref_model.eval()
        for p in ref_model.parameters():
            p.requires_grad_(False)

    ds = load_selfplay_trajectories(data_dir)
    train_eps = ds['train_episodes']
    val_eps = ds['val_episodes']
    obs_keys = ds['obs_keys']
    print(
        f'[Distill] Loaded {data_dir} | train={ds["train_games"]}g/{len(train_eps)}ep/{ds["train_steps"]}s | '
        f'val={ds["val_games"]}g/{len(val_eps)}ep/{ds["val_steps"]}s | obs_keys={len(obs_keys)} | device={dev}',
        flush=True,
    )

    param_groups = build_diff_lr_param_groups(
        model,
        lr_trunk=lr_trunk,
        lr_head=lr_head,
        weight_decay=weight_decay,
    )
    all_trainable = [p for g in param_groups for p in g['params']]
    opt = torch.optim.AdamW([
        {'params': g['params'], 'lr': g['lr'], 'weight_decay': g['weight_decay']}
        for g in param_groups
    ])
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(1, int(epochs)))

    # 训练前先汇报 u200 原始基线
    baseline_val = evaluate_distill_val(
        model, val_eps, obs_keys, dev, seq_len=seq_len, batch_episodes=max(16, int(batch_episodes))
    )
    baseline_human = evaluate_human_val(model, human_val_npz, dev) if human_val_npz else None
    _log_eval_line('Distill BASELINE u200', baseline_val, baseline_human)

    best_kl = float('inf')
    best_epoch = 0
    best_val: dict[str, Any] = baseline_val
    best_human: dict[str, Any] | None = baseline_human
    best_state = {
        k: v.detach().cpu().clone()
        for k, v in model.state_dict().items()
        if not k.startswith(EXCLUDED_VALUE_PREFIXES)
    }

    history: list[dict[str, Any]] = []
    for ep in range(1, int(epochs) + 1):
        model.train()
        ep_order = rng.permutation(len(train_eps))
        sum_tot = sum_pol = sum_opp_sw = sum_opp_act = sum_anc = 0.0
        n_chunks = 0

        for bi in range(0, len(train_eps), max(1, int(batch_episodes))):
            idxs = ep_order[bi : bi + max(1, int(batch_episodes))]
            cur_eps = [train_eps[int(i)] for i in idxs]
            h = model.init_hidden(len(cur_eps), device=dev)
            h_ref = ref_model.init_hidden(len(cur_eps), device=dev) if ref_model is not None else None
            pos = 0

            while cur_eps:
                active_idx, obs_t, batch_t, L, B = collate_episode_chunk(cur_eps, obs_keys, pos, seq_len, dev)
                if not active_idx:
                    break
                if len(active_idx) != len(cur_eps):
                    cur_eps = [cur_eps[i] for i in active_idx]
                    h = h[:, active_idx, :]
                    if h_ref is not None:
                        h_ref = h_ref[:, active_idx, :]

                # 截断 BPTT：仅截断反传图，轨迹内隐状态连续传递
                h = h.detach()
                out = forward_trajectory_chunk(model, obs_t, batch_t['mask'], h, L, B)
                h = out['next_h']

                sup_valid = batch_t['pad_valid'] & batch_t['supervise_mask']
                loss_pol = compute_policy_kl_loss(
                    out['log_probs_legal'], batch_t['search_policy_probs'], batch_t['mask'], sup_valid
                )
                loss_opp_sw, loss_opp_act, opp_sw_m, opp_act_m = compute_opp_calibration_losses(
                    out['opp_sw_logits'], out['opp_act_logits'], batch_t
                )

                if ref_model is not None and h_ref is not None:
                    with torch.no_grad():
                        ref_out = forward_trajectory_chunk(ref_model, obs_t, batch_t['mask'], h_ref, L, B)
                        h_ref = ref_out['next_h']
                        ref_probs = ref_out['log_probs_legal'].exp()
                    if sup_valid.any():
                        loss_anc = compute_anchor_kl_v3(
                            'coupled',
                            out['log_probs_legal'][sup_valid],
                            ref_probs[sup_valid],
                            batch_t['mask'][sup_valid],
                        )
                    else:
                        loss_anc = out['log_probs_legal'].sum() * 0.0
                else:
                    loss_anc = out['log_probs_legal'].sum() * 0.0

                pos += L
                if not (sup_valid.any() or opp_sw_m.any() or opp_act_m.any()):
                    continue

                loss = (
                    loss_pol
                    + float(opp_sw_weight) * loss_opp_sw
                    + float(opp_act_weight) * loss_opp_act
                    + float(anchor_kl_coef) * loss_anc
                )
                opt.zero_grad()
                loss.backward()
                torch.nn.utils.clip_grad_norm_(all_trainable, max_norm=float(grad_clip))
                opt.step()

                sum_tot += float(loss.item())
                sum_pol += float(loss_pol.item())
                sum_opp_sw += float(loss_opp_sw.item())
                sum_opp_act += float(loss_opp_act.item())
                sum_anc += float(loss_anc.item())
                n_chunks += 1

        lr_now_trunk = float(opt.param_groups[0]['lr'])
        lr_now_head = float(opt.param_groups[1]['lr'])
        sched.step()

        val_m = evaluate_distill_val(
            model, val_eps, obs_keys, dev, seq_len=seq_len, batch_episodes=max(16, int(batch_episodes))
        )
        hum_m = evaluate_human_val(model, human_val_npz, dev) if human_val_npz else None
        denom = max(1, n_chunks)
        rec = {
            'epoch': ep,
            'lr_trunk': round(lr_now_trunk, 8),
            'lr_head': round(lr_now_head, 8),
            'train_loss': round(sum_tot / denom, 6),
            'train_policy_kl': round(sum_pol / denom, 6),
            'train_opp_sw_ce': round(sum_opp_sw / denom, 6),
            'train_opp_act_ce': round(sum_opp_act / denom, 6),
            'train_anchor_kl': round(sum_anc / denom, 6),
            'train_chunks': n_chunks,
            'val': val_m,
            'human_val': hum_m,
        }
        history.append(rec)
        _log_eval_line(
            f'Distill Ep {ep:02d}/{epochs:02d} tr={rec["train_loss"]:.4f} '
            f'(pol={rec["train_policy_kl"]:.4f} sw={rec["train_opp_sw_ce"]:.4f} '
            f'act={rec["train_opp_act_ce"]:.4f} anc={rec["train_anchor_kl"]:.4f})',
            val_m,
            hum_m,
        )

        cur_kl = val_m['policy_kl'] if val_m['policy_kl'] is not None else float('inf')
        if cur_kl < best_kl:
            best_kl = float(cur_kl)
            best_epoch = ep
            best_val = copy.deepcopy(val_m)
            best_human = copy.deepcopy(hum_m)
            best_state = {
                k: v.detach().cpu().clone()
                for k, v in model.state_dict().items()
                if not k.startswith(EXCLUDED_VALUE_PREFIXES)
            }

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ckpt_out = out_dir / 'actor_v4_2_distill_best.pt'
    payload = {
        'arch': str(getattr(model, 'arch', raw_ckpt.get('arch', 'v4'))),
        'obs_version': str(getattr(model, 'obs_version', raw_ckpt.get('obs_version', 'b99'))),
        'schema_hash': str(getattr(model, 'schema_hash', B99_SCHEMA_HASH)),
        'mechanism_vocab_hash': str(getattr(model, 'mechanism_vocab_hash', MECHANISM_VOCAB_HASH)),
        'base_checkpoint_sha256': ckpt_sha,
        'actor_state_dict': best_state,
        'config': dict(raw_ckpt.get('config', getattr(model, 'config', {}))),
    }
    _atomic_torch_save_strict(ckpt_out, payload)

    # 重载自检：逐张量严格一致
    reloaded = load_actor_bundle_v3(ckpt_out, device='cpu')
    for k, v_rel in reloaded.state_dict().items():
        if k.startswith(EXCLUDED_VALUE_PREFIXES):
            continue
        if not torch.equal(v_rel.detach().cpu(), best_state[k]):
            raise RuntimeError(f'蒸馏权重重载校验失败: {k}')

    metrics = {
        'checkpoint': str(ckpt_path),
        'checkpoint_sha256': ckpt_sha,
        'output_checkpoint': str(ckpt_out),
        'output_sha256': compute_file_sha256(ckpt_out),
        'data_dir': str(data_dir),
        'human_val_npz': str(human_val_npz) if human_val_npz else None,
        'device': str(dev),
        'hyperparams': {
            'epochs': int(epochs),
            'seq_len': int(seq_len),
            'batch_episodes': int(batch_episodes),
            'lr_trunk': float(lr_trunk),
            'lr_head': float(lr_head),
            'weight_decay': float(weight_decay),
            'grad_clip': float(grad_clip),
            'opp_sw_weight': float(opp_sw_weight),
            'opp_act_weight': float(opp_act_weight),
            'anchor_kl_coef': float(anchor_kl_coef),
            'seed': int(seed),
        },
        'dataset': {
            'train_games': ds['train_games'],
            'val_games': ds['val_games'],
            'train_episodes': len(train_eps),
            'val_episodes': len(val_eps),
            'train_steps': ds['train_steps'],
            'val_steps': ds['val_steps'],
            'obs_keys': len(obs_keys),
        },
        'param_groups': {
            g['name']: {'lr': g['lr'], 'num_tensors': len(g['params']), 'num_params': sum(p.numel() for p in g['params'])}
            for g in param_groups
        },
        'u200_baseline': baseline_val,
        'u200_baseline_human': baseline_human,
        'best_epoch': best_epoch,
        'best_val': best_val,
        'best_human_val': best_human,
        'history': history,
        'elapsed_s': round(time.perf_counter() - t0, 2),
    }
    _atomic_write_json(out_dir / 'metrics_distill.json', metrics)
    print(f'[Distill SAVED] {ckpt_out} (best_epoch={best_epoch}, best_val_kl={best_val["policy_kl"]}, elapsed={metrics["elapsed_s"]}s)', flush=True)
    return metrics


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Batch 109: V4.2 搜索策略蒸馏训练器')
    p.add_argument('--checkpoint', type=str, default=str(D2_DIR / 'checkpoints' / 'v4_b99_u200.pt'))
    p.add_argument('--data-dir', type=str, required=True)
    p.add_argument('--output-dir', type=str, required=True)
    p.add_argument('--human-val-npz', type=str, default=None)
    p.add_argument('--epochs', type=int, default=12)
    p.add_argument('--seq-len', type=int, default=64)
    p.add_argument('--batch-episodes', type=int, default=16)
    p.add_argument('--lr-trunk', type=float, default=5e-5)
    p.add_argument('--lr-head', type=float, default=2e-4)
    p.add_argument('--weight-decay', type=float, default=1e-4)
    p.add_argument('--grad-clip', type=float, default=1.0)
    p.add_argument('--opp-sw-weight', type=float, default=0.5)
    p.add_argument('--opp-act-weight', type=float, default=0.25)
    p.add_argument('--anchor-kl-coef', type=float, default=0.02)
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--device', type=str, default='auto')
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    train_distill_search(
        checkpoint=args.checkpoint,
        data_dir=args.data_dir,
        output_dir=args.output_dir,
        human_val_npz=args.human_val_npz,
        epochs=args.epochs,
        seq_len=args.seq_len,
        batch_episodes=args.batch_episodes,
        lr_trunk=args.lr_trunk,
        lr_head=args.lr_head,
        weight_decay=args.weight_decay,
        grad_clip=args.grad_clip,
        opp_sw_weight=args.opp_sw_weight,
        opp_act_weight=args.opp_act_weight,
        anchor_kl_coef=args.anchor_kl_coef,
        seed=args.seed,
        device=args.device,
    )


if __name__ == '__main__':
    main()
