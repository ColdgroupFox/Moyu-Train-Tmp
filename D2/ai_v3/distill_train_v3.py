"""V3.5 序列 GRU 掩码分层蒸馏训练器（严禁把未搜索合法动作当 0 概率负样本）。"""
import argparse
import copy
import json
from pathlib import Path
import random
import sys
import time

D2_DIR = Path(__file__).resolve().parent.parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from ai_v3.distill_schema_v3 import SCHEMA_VERSION_V4, VALID_OBS_VIEWS
from ai_v3.model_v3 import load_actor_bundle_v3
from ai_v3.public_value_v3 import compute_file_sha256
from ai_v3.train_ppo_v3 import (
    _binary_auroc,
    _group_episode_spans,
    _iter_episode_batches,
    _slice_bc_batch,
    evaluate_bc_metrics_v3,
)


def _tensor_dtype_for_obs(key: str):
    if key.endswith('_ids'):
        return torch.long
    if key.endswith('_known') or key.endswith('_applicable'):
        return torch.bool
    return torch.float32


def _load_bc_demos_compat(path: Path, device: torch.device, *, obs_version: str = 'legacy'):
    """本地兼容加载真人 BC .npz，严格恢复 *_known / *_applicable 为 bool dtype（不改 train_ppo_v3.py）。"""
    data = np.load(str(path), allow_pickle=False)
    meta = json.loads(str(data['meta_json'])) if 'meta_json' in data else {}
    file_obs_ver = meta.get('obs_version', 'legacy')
    if file_obs_ver != obs_version:
        raise ValueError(f'human_demos obs_version={file_obs_ver} 与训练 --obs-version={obs_version} 不匹配')

    def _unpack(prefix: str):
        mask_k = f'{prefix}mask'
        if mask_k not in data:
            return None
        reserved = {f'{prefix}{x}' for x in ('mask', 'action', 'opp_action', 'weight', 'episode_id', 'step_idx', 'supervise_mask')}
        obs = {}
        for k in data.files:
            if k.startswith(prefix) and k not in reserved:
                short = k[len(prefix):]
                obs[short] = torch.from_numpy(data[k]).to(device=device, dtype=_tensor_dtype_for_obs(short))
        n = int(data[mask_k].shape[0])
        return {
            'obs': obs,
            'mask': torch.from_numpy(data[mask_k]).to(device=device, dtype=torch.bool),
            'action': torch.from_numpy(data[f'{prefix}action']).to(device=device, dtype=torch.long),
            'opp_action': torch.from_numpy(data[f'{prefix}opp_action']).to(device=device, dtype=torch.long) if f'{prefix}opp_action' in data else torch.full((n,), -1, device=device, dtype=torch.long),
            'weight': torch.from_numpy(data[f'{prefix}weight']).to(device=device, dtype=torch.float32) if f'{prefix}weight' in data else torch.ones((n,), device=device, dtype=torch.float32),
            'episode_id': torch.from_numpy(data[f'{prefix}episode_id']).to(device=device, dtype=torch.long) if f'{prefix}episode_id' in data else torch.arange(n, device=device, dtype=torch.long),
            'supervise_mask': torch.from_numpy(data[f'{prefix}supervise_mask']).to(device=device, dtype=torch.bool) if f'{prefix}supervise_mask' in data else torch.ones((n,), device=device, dtype=torch.bool),
        }

    return _unpack('train_'), _unpack('val_'), meta


def compute_scene_weight(tags: list[str]) -> float:
    """关键场景加权（保持整局连续性，不丢弃普通步）。"""
    tset = set(tags or ())
    if 'double_switch_catch' in tset or 'low_hp_kill' in tset:
        return 3.0
    if 'stay_switch_divergence' in tset or 'core_protect' in tset or 'endgame_pp' in tset:
        return 2.2
    return 1.0


def compute_distill_sample_weight(tags: list[str], *, q_sw: float = 0.0, ev_gap: float = 0.0) -> float:
    """校准版场景加权：避免普通留场步因 stay_switch_divergence 获得 2.2x 失衡权重。"""
    tset = set(tags or ())
    if 'double_switch_catch' in tset or 'low_hp_kill' in tset:
        w = 2.5
    elif 'core_protect' in tset or 'endgame_pp' in tset:
        w = 1.8
    elif 'stay_switch_divergence' in tset and (q_sw >= 0.35 or ev_gap >= 0.03):
        w = 1.8
    else:
        w = 1.0
    if ev_gap >= 0.04:
        w = max(w, 2.0)
    return float(w)


def build_calibrated_distill_targets(
    me_action_ids: list[int],
    opp_action_ids: list[int],
    payoff_matrix: list[list[float]] | np.ndarray,
    search_probs: np.ndarray,
    raw_probs: np.ndarray,
    opp_probs: np.ndarray,
    supervise_search: bool,
    *,
    beta_sk: float = 20.0,
    eps_sk: float = 0.05,
    beta_sw: float = 25.0,
    eps_sw: float = 0.08,
    gate_blend_stay: float = 0.5,
    opp_nash_probs: np.ndarray | None = None,
    ev_source: str = 'prior',
) -> tuple[np.ndarray, float]:
    """KL 正则化分层优势蒸馏目标：
    1) 技能头与换宠头仅在各自已搜索子集上用 raw prior + beta * EV 做 Boltzmann 策略改进；
    2) 门控头在高置信主动换宠 (sp_sw >= 0.35) 时保留教师概率，普通留场步与 raw 混合防压死；
    3) 任何未搜索位概率严格为 0.0。
    ev_source='prior' 使用 opp_probs (M @ p)；ev_source='nash' 严格使用 opp_nash_probs (M @ y)，缺失即报错。
    返回 (target_probs (11,), ev_gap)。
    """
    if ev_source not in ('prior', 'nash'):
        raise ValueError(f'未知 ev_source: {ev_source}')
    sp = np.asarray(search_probs, dtype=np.float64)
    rp = np.asarray(raw_probs, dtype=np.float64)
    act_dim = int(sp.shape[0])
    target = np.zeros((act_dim,), dtype=np.float32)

    if not supervise_search:
        return target, 0.0

    if ev_source == 'nash':
        if opp_nash_probs is None:
            raise ValueError('ev_source=nash 需要显式提供 opp_nash_probs，禁止静默回退到 prior')
        op = np.asarray(opp_nash_probs, dtype=np.float64)
    else:
        op = np.asarray(opp_probs, dtype=np.float64)

    me_ids = [int(a) for a in me_action_ids]
    opp_ids = [int(a) for a in opp_action_ids]
    pm = np.asarray(payoff_matrix, dtype=np.float64)
    if not me_ids or pm.size == 0 or not opp_ids:
        if ev_source == 'nash':
            raise ValueError('ev_source=nash 遇到空收益矩阵或空候选集')
        s = float(sp.sum())
        if s > 1e-12:
            target = (sp / s).astype(np.float32)
        return target, 0.0

    op_vec = np.array([max(0.0, float(op[a])) for a in opp_ids], dtype=np.float64)
    op_sum = float(op_vec.sum())
    if ev_source == 'nash' and op_sum <= 1e-9:
        raise ValueError('ev_source=nash 的 opp_nash_probs 在候选集上全零，禁止回退')
    op_vec = op_vec / op_sum if op_sum > 1e-9 else np.ones(len(opp_ids), dtype=np.float64) / len(opp_ids)
    evs = pm @ op_vec
    ev_map = {a: float(e) for a, e in zip(me_ids, evs)}

    t_top = int(np.argmax(sp))
    r_masked = np.full((act_dim,), -1.0, dtype=np.float64)
    for a in me_ids:
        r_masked[a] = float(rp[a])
    r_top = int(np.argmax(r_masked))
    ev_gap = max(0.0, ev_map.get(t_top, 0.0) - ev_map.get(r_top, 0.0))

    sk_ids = [a for a in me_ids if a < 4]
    sw_ids = [a for a in me_ids if 4 <= a < 10]
    has_wait = 10 in me_ids

    if not sk_ids and not sw_ids:
        if has_wait:
            target[10] = 1.0
        return target, ev_gap

    # 1) 技能头 KL 正则化目标
    t_sk = None
    if sk_ids:
        r_sk = np.array([max(1e-6, float(rp[a])) for a in sk_ids], dtype=np.float64)
        r_sk /= max(1e-12, float(r_sk.sum()))
        if len(sk_ids) >= 2:
            r_sm = (1.0 - eps_sk) * r_sk + eps_sk / len(sk_ids)
            e_sk = np.array([ev_map[a] for a in sk_ids], dtype=np.float64)
            e_sk -= float(e_sk.max())
            lt = np.log(np.maximum(1e-12, r_sm)) + float(beta_sk) * e_sk
            lt -= float(lt.max())
            t_sk = np.exp(lt)
            t_sk /= max(1e-12, float(t_sk.sum()))
        else:
            t_sk = np.array([1.0], dtype=np.float64)

    # 2) 换宠目标头 KL 正则化目标（覆盖主动换与阵亡补位）
    t_sw = None
    if sw_ids:
        r_sw = np.array([max(1e-6, float(rp[a])) for a in sw_ids], dtype=np.float64)
        r_sw /= max(1e-12, float(r_sw.sum()))
        if len(sw_ids) >= 2:
            r_sm = (1.0 - eps_sw) * r_sw + eps_sw / len(sw_ids)
            e_sw = np.array([ev_map[a] for a in sw_ids], dtype=np.float64)
            e_sw -= float(e_sw.max())
            lw = np.log(np.maximum(1e-12, r_sm)) + float(beta_sw) * e_sw
            lw -= float(lw.max())
            t_sw = np.exp(lw)
            t_sw /= max(1e-12, float(t_sw.sum()))
        else:
            t_sw = np.array([1.0], dtype=np.float64)

    # 3) 留换门控目标
    if sk_ids and sw_ids:
        sp_st = float(sum(sp[a] for a in sk_ids))
        sp_sw = float(sum(sp[a] for a in sw_ids))
        sp_tot = sp_st + sp_sw
        if sp_tot > 1e-12:
            sp_g = np.array([sp_st / sp_tot, sp_sw / sp_tot], dtype=np.float64)
        else:
            sp_g = np.array([1.0, 0.0], dtype=np.float64)
        r_st_all = float(rp[:4].sum())
        r_sw_all = float(rp[4:10].sum())
        r_tot_all = r_st_all + r_sw_all
        if r_tot_all > 1e-12:
            raw_g = np.array([r_st_all / r_tot_all, r_sw_all / r_tot_all], dtype=np.float64)
        else:
            raw_g = sp_g.copy()
        if sp_g[1] >= 0.35:
            tgt_g = sp_g
        else:
            b = float(gate_blend_stay)
            tgt_g = (1.0 - b) * sp_g + b * raw_g
            tgt_g /= max(1e-12, float(tgt_g.sum()))
    elif sw_ids:
        tgt_g = np.array([0.0, 1.0], dtype=np.float64)
    else:
        tgt_g = np.array([1.0, 0.0], dtype=np.float64)

    if sk_ids and t_sk is not None:
        for a, p in zip(sk_ids, t_sk):
            target[a] = float(tgt_g[0] * p)
    if sw_ids and t_sw is not None:
        for a, p in zip(sw_ids, t_sw):
            target[a] = float(tgt_g[1] * p)
    ts = float(target.sum())
    if ts > 1e-12:
        target /= ts
    return target, float(ev_gap)


def _safe_masked_log_softmax(logits: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    has_any = mask.any(dim=-1, keepdim=True)
    safe_mask = torch.where(has_any, mask, torch.ones_like(mask))
    masked = logits.masked_fill(~safe_mask, -1e9)
    lp = F.log_softmax(masked, dim=-1)
    return torch.where(mask, lp, torch.zeros_like(lp))


def compute_masked_hierarchical_distill_loss(
    gate_logits: torch.Tensor,
    sk_logits: torch.Tensor,
    sw_logits: torch.Tensor,
    log_probs_legal: torch.Tensor,
    searched_mask: torch.Tensor,
    teacher_probs: torch.Tensor,
    raw_probs: torch.Tensor,
    supervise_search: torch.Tensor,
    sample_weights: torch.Tensor,
    is_pure_natural: torch.Tensor,
    *,
    anchor_kl_coef: float = 0.05,
    eps: float = 1e-8,
    switch_gate_pos_weight: float = 1.0,
    anchor_all_supervised: bool = False,
) -> dict[str, torch.Tensor]:
    """掩码分层蒸馏损失（数学保证任何未搜索合法动作梯度严格为 0.0）：
    1) gate_kl: 留换两类均被搜索时，监督 [stay, switch] 门控逼近教师总概率（正类可加权）；
    2) skill_kl: 教师留场概率 > 0.05 且至少搜索 2 个技能时，仅在已搜索技能上重归一 KL；
    3) switch_kl: 教师换宠概率 > 0.05 且至少搜索 2 个替补时，仅在已搜索替补上重归一 KL；
    4) anchor_kl: 仅在纯自然步（或 anchor_all_supervised=True 时全部监督步）上加 u480 KL 防遗忘锚定。
    """
    zero = gate_logits.sum() * 0.0
    s_sk = searched_mask[:, :4]
    s_sw = searched_mask[:, 4:10]
    w_all = sample_weights.float()

    q_stay = teacher_probs[:, :4].sum(dim=-1)
    q_sw = teacher_probs[:, 4:10].sum(dim=-1)

    # 1) 换宠门控 KL (Stay vs Switch)
    gate_valid = supervise_search & s_sk.any(dim=-1) & s_sw.any(dim=-1)
    if gate_valid.any():
        gl2 = gate_logits[gate_valid, :2]
        lp2 = F.log_softmax(gl2, dim=-1)
        tgt2 = torch.stack([q_stay[gate_valid], q_sw[gate_valid]], dim=-1)
        tgt2 = tgt2 / tgt2.sum(dim=-1, keepdim=True).clamp(min=eps)
        per_gate = (tgt2 * (torch.log(tgt2.clamp(min=eps)) - lp2)).sum(dim=-1)
        wg = w_all[gate_valid]
        if switch_gate_pos_weight != 1.0:
            pos_mul = torch.where(
                tgt2[:, 1] >= 0.5,
                torch.full_like(wg, float(switch_gate_pos_weight)),
                torch.ones_like(wg),
            )
            wg = wg * pos_mul
        loss_gate = (per_gate * wg).sum() / wg.sum().clamp(min=eps)
    else:
        loss_gate = zero

    # 2) 留场技能掩码 KL（严禁惩罚未搜索技能）
    sk_valid = supervise_search & (s_sk.sum(dim=-1) >= 2) & (q_stay > 0.05)
    if sk_valid.any():
        ms = s_sk[sk_valid]
        lp_sk = _safe_masked_log_softmax(sk_logits[sk_valid], ms)
        ts = teacher_probs[sk_valid, :4] * ms.float()
        ts = ts / ts.sum(dim=-1, keepdim=True).clamp(min=eps)
        per_sk = (ts * (torch.where(ms & (ts > eps), torch.log(ts.clamp(min=eps)), torch.zeros_like(ts)) - lp_sk)).sum(dim=-1)
        ws = w_all[sk_valid]
        loss_skill = (per_sk * ws).sum() / ws.sum().clamp(min=eps)
    else:
        loss_skill = zero

    # 3) 换宠目标掩码 KL（严禁惩罚未搜索换宠目标；同样覆盖阵亡补位）
    sw_valid = supervise_search & (s_sw.sum(dim=-1) >= 2) & (q_sw > 0.05)
    if sw_valid.any():
        mw = s_sw[sw_valid]
        lp_sw = _safe_masked_log_softmax(sw_logits[sw_valid], mw)
        tw = teacher_probs[sw_valid, 4:10] * mw.float()
        tw = tw / tw.sum(dim=-1, keepdim=True).clamp(min=eps)
        per_sw = (tw * (torch.where(mw & (tw > eps), torch.log(tw.clamp(min=eps)), torch.zeros_like(tw)) - lp_sw)).sum(dim=-1)
        ww = w_all[sw_valid]
        loss_switch = (per_sw * ww).sum() / ww.sum().clamp(min=eps)
    else:
        loss_switch = zero

    # 4) 防遗忘锚定 KL(raw_probs || student_probs)
    anc_valid = supervise_search if anchor_all_supervised else (supervise_search & is_pure_natural)
    if anchor_kl_coef > 0.0 and anc_valid.any():
        rp = raw_probs[anc_valid]
        lp_leg = torch.where(rp > eps, log_probs_legal[anc_valid], torch.zeros_like(rp))
        log_rp = torch.where(rp > eps, torch.log(rp.clamp(min=eps)), torch.zeros_like(rp))
        per_anc = (rp * (log_rp - lp_leg)).sum(dim=-1)
        loss_anchor = per_anc.mean()
    else:
        loss_anchor = zero

    total = loss_gate + loss_skill + loss_switch + anchor_kl_coef * loss_anchor
    return {
        'total': total,
        'gate_kl': loss_gate,
        'skill_kl': loss_skill,
        'switch_kl': loss_switch,
        'anchor_kl': loss_anchor,
    }


def _load_distill_dir(
    data_dir: Path,
    device: torch.device,
    *,
    obs_version: str = 'legacy',
    beta_sk: float = 20.0,
    eps_sk: float = 0.05,
    beta_sw: float = 25.0,
    eps_sw: float = 0.08,
    gate_blend_stay: float = 0.5,
    scene_tag_mode: str = 'orig',
    ev_source: str = 'prior',
    filter_invalid_supervision: bool = True,
) -> tuple[dict, dict | None]:
    if scene_tag_mode not in ('orig', 'pre'):
        raise ValueError(f'未知 scene_tag_mode: {scene_tag_mode}')
    if ev_source not in ('prior', 'nash'):
        raise ValueError(f'未知 ev_source: {ev_source}')
    if obs_version not in VALID_OBS_VIEWS:
        raise ValueError(f'未知 obs_version: {obs_version}')
    from ai_v3.distill_schema_v3 import recompute_pre_action_scene_tags_from_obs, reconstruct_nash_from_record

    shard_files = sorted(data_dir.glob('shard_*.npz'))
    if not shard_files:
        raise FileNotFoundError(f'目录 {data_dir} 下未找到 shard_*.npz')

    obs_acc: dict[str, list[np.ndarray]] = {}
    ep_acc, group_acc, step_acc, lm_acc, sm_acc, sp_acc, tp_acc, rp_acc, opp_act_acc, sup_acc, w_acc, nat_acc = (
        [], [], [], [], [], [], [], [], [], [], [], []
    )
    orig_tags_all: list[list[str]] = []
    used_tags_all: list[list[str]] = []
    ev_gap_all: list[float] = []
    tot_sup_before = tot_sup_after = tot_to_filtered = tot_err_filtered = tot_mat_filtered = tot_sval_filtered = 0
    max_my_err = 0.0
    ep_offset = 0
    saw_v4 = False
    for sf in shard_files:
        data = np.load(str(sf), allow_pickle=False)
        shard_meta = json.loads(str(data['meta_json'])) if 'meta_json' in data else {}
        is_v4 = (shard_meta.get('schema_version') == SCHEMA_VERSION_V4) or any('__' in k for k in data.files if k.startswith('obs_'))
        if is_v4:
            saw_v4 = True
            # 强锁 v4_b99_1 收益与标签口径
            if scene_tag_mode != 'pre' or ev_source != 'nash':
                raise ValueError(
                    f'v4_b99_1 分片必须强制使用 --scene-tag-mode pre --ev-source nash '
                    f'(当前: scene_tag_mode={scene_tag_mode}, ev_source={ev_source})'
                )
            v_prefix = f'obs_{obs_version}__'
            v_keys = [k for k in data.files if k.startswith(v_prefix)]
            if not v_keys:
                raise ValueError(f'分片 {sf} 不含所需观测视图 {obs_version}')
            for fk in v_keys:
                obs_acc.setdefault(fk[len(v_prefix):], []).append(data[fk])
            own_f_np = data[f'{v_prefix}own_slot_feats']
            opp_f_np = data[f'{v_prefix}opp_slot_feats']
        else:
            for k in data.files:
                if k.startswith('obs_'):
                    obs_acc.setdefault(k[4:], []).append(data[k])
            own_f_np = data['obs_own_slot_feats']
            opp_f_np = data['obs_opp_slot_feats']

        raw_eps = data['episode_id'].astype(np.int64)
        uniq_map = {int(e): i + ep_offset for i, e in enumerate(sorted(set(raw_eps.tolist())))}
        mapped_eps = np.array([uniq_map[int(e)] for e in raw_eps], dtype=np.int64)
        ep_offset += len(uniq_map)

        raw_groups = data['split_group'].astype(np.int64) if 'split_group' in data else mapped_eps

        n = int(raw_eps.shape[0])
        var_rows = json.loads(str(data['var_rows_json']))
        sp_np = data['search_probs'].astype(np.float32)
        rp_np = data['raw_probs'].astype(np.float32)
        op_np = data['opp_probs'].astype(np.float32)
        opp_actual = data['opp_actual_act'] if 'opp_actual_act' in data else np.full((n,), -1, dtype=np.int64)
        sup_raw = (data['supervise_search'] if 'supervise_search' in data else np.ones((n,), dtype=bool)).astype(bool)
        sval_raw = (data['supervision_valid'] if 'supervision_valid' in data else sup_raw).astype(bool)
        timed_out_arr = (data['timed_out'] if 'timed_out' in data else np.zeros((n,), dtype=bool)).astype(bool)
        budget_abort_arr = (data['budget_aborted'] if 'budget_aborted' in data else np.zeros((n,), dtype=bool)).astype(bool)
        inv_cells_arr = (data['invalid_cells'] if 'invalid_cells' in data else np.zeros((n,), dtype=np.int64)).astype(np.int64)
        sim_errs_arr = (data['sim_errs'] if 'sim_errs' in data else np.zeros((n,), dtype=np.int64)).astype(np.int64)
        has_nash_arr = data['has_opp_nash_probs'].astype(bool) if 'has_opp_nash_probs' in data else None
        nash_np = data['opp_nash_probs'].astype(np.float32) if 'opp_nash_probs' in data else None

        tp_np = np.zeros_like(sp_np, dtype=np.float32)
        weights = np.ones((n,), dtype=np.float32)
        eff_sup = np.zeros((n,), dtype=bool)
        pure_nat = np.zeros((n,), dtype=bool)
        for i, vr in enumerate(var_rows):
            orig_t = list(vr.get('orig_scene_tags') or vr['scene_tags'])
            if scene_tag_mode == 'pre':
                if vr.get('scene_tags_pre') is not None:
                    used_t = list(vr['scene_tags_pre'])
                elif vr.get('pre_scene_tags') is not None:
                    used_t = list(vr['pre_scene_tags'])
                elif sup_raw[i]:
                    used_t = recompute_pre_action_scene_tags_from_obs(own_f_np[i], opp_f_np[i], orig_t)
                else:
                    used_t = list(orig_t)
            else:
                used_t = list(orig_t)
            orig_tags_all.append(orig_t)
            used_tags_all.append(used_t)
            pure_nat[i] = set(used_t) <= {'natural'}

            is_sup_i = bool(sup_raw[i])
            if is_sup_i:
                tot_sup_before += 1
            me_ids = vr['me_action_ids']
            opp_ids = vr['opp_action_ids']
            pm = np.asarray(vr['payoff_matrix'], dtype=np.float64)
            valid_mat = (
                pm.ndim == 2 and pm.shape == (len(me_ids), len(opp_ids))
                and len(me_ids) > 0 and len(opp_ids) > 0 and bool(np.isfinite(pm).all())
            )
            if filter_invalid_supervision and is_sup_i:
                if timed_out_arr[i] or budget_abort_arr[i]:
                    tot_to_filtered += 1
                    is_sup_i = False
                elif int(sim_errs_arr[i]) != 0 or int(inv_cells_arr[i]) != 0:
                    tot_err_filtered += 1
                    is_sup_i = False
                elif not valid_mat:
                    tot_mat_filtered += 1
                    is_sup_i = False
                elif is_v4 and not bool(sval_raw[i]):
                    tot_sval_filtered += 1
                    is_sup_i = False
            eff_sup[i] = is_sup_i
            if is_sup_i:
                tot_sup_after += 1

            nash_i = None
            if is_sup_i and ev_source == 'nash':
                if has_nash_arr is not None and nash_np is not None and bool(has_nash_arr[i]):
                    nash_i = nash_np[i]
                else:
                    rebuilt = reconstruct_nash_from_record(me_ids, opp_ids, pm, rp_np[i], op_np[i], sp_np[i])
                    nash_i = rebuilt['opp_nash_probs']
                # 严格校验 M @ y 与已存 me_evs 误差 <= 1e-5
                if is_v4 and vr.get('me_evs') is not None:
                    y_vec = np.array([max(0.0, float(nash_i[a])) for a in opp_ids], dtype=np.float64)
                    ys = float(y_vec.sum())
                    if ys <= 1e-9:
                        raise ValueError('v4_b99_1 opp_nash_probs 在候选集上全零')
                    y_vec /= ys
                    recomp_ev = pm @ y_vec
                    stored_ev = np.asarray(vr['me_evs'], dtype=np.float64)
                    err = float(np.max(np.abs(recomp_ev - stored_ev)))
                    max_my_err = max(max_my_err, err)
                    if err > 1e-5:
                        raise ValueError(f'M @ y 重算误差超限: {err:.3e} > 1e-5')

            tgt_i, ev_gap = build_calibrated_distill_targets(
                me_ids, opp_ids, pm,
                sp_np[i], rp_np[i], op_np[i], is_sup_i,
                beta_sk=beta_sk, eps_sk=eps_sk, beta_sw=beta_sw, eps_sw=eps_sw,
                gate_blend_stay=gate_blend_stay,
                opp_nash_probs=nash_i,
                ev_source=ev_source,
            )
            tp_np[i] = tgt_i
            ev_gap_all.append(float(ev_gap))
            q_sw_orig = float(sp_np[i, 4:10].sum())
            weights[i] = compute_distill_sample_weight(used_t, q_sw=q_sw_orig, ev_gap=ev_gap)

        ep_acc.append(mapped_eps)
        group_acc.append(raw_groups)
        step_acc.append(data['step_idx'].astype(np.int64))
        lm_acc.append(data['legal_mask'].astype(bool))
        sm_acc.append(data['searched_mask'].astype(bool))
        sp_acc.append(sp_np)
        tp_acc.append(tp_np)
        rp_acc.append(rp_np)
        opp_act_acc.append(opp_actual.astype(np.int64))
        sup_acc.append(eff_sup)
        w_acc.append(weights)
        nat_acc.append(pure_nat)

    ep_all = np.concatenate(ep_acc, axis=0)
    group_all = np.concatenate(group_acc, axis=0)
    all_groups = sorted(set(group_all.tolist()))
    rng = random.Random(42)
    rng.shuffle(all_groups)
    n_val = max(1, int(round(len(all_groups) * 0.15))) if len(all_groups) >= 2 else 0
    val_groups = set(all_groups[:n_val])
    train_groups = set(all_groups[n_val:])
    assert train_groups.isdisjoint(val_groups), 'split_group 跨组重叠！'

    def _build_split(keep_val: bool) -> dict | None:
        mask_np = np.array([int(g) in val_groups for g in group_all], dtype=bool) if keep_val else np.array([int(g) not in val_groups for g in group_all], dtype=bool)
        if not mask_np.any():
            return None
        idxs = np.nonzero(mask_np)[0].tolist()
        obs = {
            k: torch.from_numpy(np.concatenate(v, axis=0)[mask_np]).to(
                device=device, dtype=_tensor_dtype_for_obs(k)
            )
            for k, v in obs_acc.items()
        }
        sm_t = torch.from_numpy(np.concatenate(sm_acc, axis=0)[mask_np]).to(device=device, dtype=torch.bool)
        sup_t = torch.from_numpy(np.concatenate(sup_acc, axis=0)[mask_np]).to(device=device, dtype=torch.bool)
        sp_t = torch.from_numpy(np.concatenate(sp_acc, axis=0)[mask_np]).to(device=device, dtype=torch.float32)
        free_t = sup_t & sm_t[:, :4].any(dim=-1) & sm_t[:, 4:10].any(dim=-1)
        hi_free_t = free_t & (sp_t[:, 4:10].sum(dim=-1) >= 0.5)
        split_grps = sorted(set(group_all[mask_np].tolist()))
        return {
            'obs': obs,
            'episode_id': torch.from_numpy(ep_all[mask_np]).to(device=device, dtype=torch.long),
            'split_groups': split_grps,
            'step_idx': torch.from_numpy(np.concatenate(step_acc, axis=0)[mask_np]).to(device=device, dtype=torch.long),
            'legal_mask': torch.from_numpy(np.concatenate(lm_acc, axis=0)[mask_np]).to(device=device, dtype=torch.bool),
            'searched_mask': sm_t,
            'search_probs': sp_t,
            'target_probs': torch.from_numpy(np.concatenate(tp_acc, axis=0)[mask_np]).to(device=device, dtype=torch.float32),
            'raw_probs': torch.from_numpy(np.concatenate(rp_acc, axis=0)[mask_np]).to(device=device, dtype=torch.float32),
            'opp_actual_act': torch.from_numpy(np.concatenate(opp_act_acc, axis=0)[mask_np]).to(device=device, dtype=torch.long),
            'supervise_search': sup_t,
            'weight': torch.from_numpy(np.concatenate(w_acc, axis=0)[mask_np]).to(device=device, dtype=torch.float32),
            'is_pure_natural': torch.from_numpy(np.concatenate(nat_acc, axis=0)[mask_np]).to(device=device, dtype=torch.bool),
            'orig_tags_list': [orig_tags_all[i] for i in idxs],
            'used_tags_list': [used_tags_all[i] for i in idxs],
            'ev_gaps': np.array([ev_gap_all[i] for i in idxs], dtype=np.float32),
            'filter_stats': {
                'is_v4_schema': saw_v4,
                'obs_version': obs_version,
                'scene_tag_mode': scene_tag_mode,
                'ev_source': ev_source,
                'filter_invalid_supervision': filter_invalid_supervision,
                'max_my_recompute_err': max_my_err,
                'total_sup_before': tot_sup_before,
                'total_sup_after': tot_sup_after,
                'timed_out_filtered': tot_to_filtered,
                'sim_err_filtered': tot_err_filtered,
                'invalid_mat_filtered': tot_mat_filtered,
                'supervision_valid_filtered': tot_sval_filtered,
                'num_split_groups': len(split_grps),
                'split_steps': len(idxs),
                'split_sup_steps': int(sup_t.sum().item()),
                'split_free_switch': int(free_t.sum().item()),
                'split_high_conf_free': int(hi_free_t.sum().item()),
            },
        }

    tr = _build_split(False)
    va = _build_split(True)
    if tr is None:
        raise ValueError('训练集为空')
    return tr, va


def _slice_distill(split: dict, idx: torch.Tensor) -> dict:
    return {
        'obs': {k: v[idx] for k, v in split['obs'].items()},
        'episode_id': split['episode_id'][idx],
        'legal_mask': split['legal_mask'][idx],
        'searched_mask': split['searched_mask'][idx],
        'search_probs': split['search_probs'][idx],
        'target_probs': split['target_probs'][idx],
        'raw_probs': split['raw_probs'][idx],
        'opp_actual_act': split['opp_actual_act'][idx],
        'supervise_search': split['supervise_search'][idx],
        'weight': split['weight'][idx],
        'is_pure_natural': split['is_pure_natural'][idx],
    }


@torch.no_grad()
def evaluate_distill_val(
    model,
    val_split: dict | None,
    *,
    batch_size: int = 256,
    anchor_kl_coef: float = 0.05,
    switch_gate_pos_weight: float = 1.0,
    anchor_all_supervised: bool = False,
) -> dict:
    if val_split is None:
        return {}
    was_training = model.training
    model.eval()
    try:
        spans = _group_episode_spans(val_split['episode_id'])
        batches: list[torch.Tensor] = []
        cur: list[int] = []
        for s, e in spans:
            if cur and len(cur) + (e - s) > batch_size:
                batches.append(torch.tensor(cur, dtype=torch.long, device=val_split['episode_id'].device))
                cur = []
            cur.extend(range(s, e))
        if cur:
            batches.append(torch.tensor(cur, dtype=torch.long, device=val_split['episode_id'].device))

        kl_sum = gate_sum = sw_sum = anc_sum = n_sup = 0.0
        hi_sw_total = hi_sw_hit = 0
        free_hi_total = free_hi_hit = 0
        own_sw_probs: list[float] = []
        free_own_sw_probs: list[float] = []
        opp_labels: list[int] = []
        opp_scores: list[float] = []

        for idx in batches:
            b = _slice_distill(val_split, idx)
            out = model.forward_distill_seq(b['obs'], b['legal_mask'], episode_ids=b['episode_id'])
            losses = compute_masked_hierarchical_distill_loss(
                out['gate_logits'], out['sk_logits'], out['sw_logits'], out['log_probs_legal'],
                b['searched_mask'], b['target_probs'], b['raw_probs'],
                b['supervise_search'], b['weight'], b['is_pure_natural'],
                anchor_kl_coef=anchor_kl_coef,
                switch_gate_pos_weight=switch_gate_pos_weight,
                anchor_all_supervised=anchor_all_supervised,
            )
            cnt = float(b['supervise_search'].sum().item())
            if cnt > 0:
                kl_sum += float(losses['total'].item()) * cnt
                gate_sum += float(losses['gate_kl'].item()) * cnt
                sw_sum += float(losses['switch_kl'].item()) * cnt
                anc_sum += float(losses['anchor_kl'].item()) * cnt
                n_sup += cnt
                probs = out['log_probs_legal'].exp()
                s_sw = probs[:, 4:10].sum(dim=-1)
                orig_t_sw = b['search_probs'][:, 4:10].sum(dim=-1)
                sup_m = b['supervise_search']
                own_sw_probs.extend(s_sw[sup_m].cpu().tolist())
                hi_m = sup_m & (orig_t_sw >= 0.5)
                if hi_m.any():
                    hi_sw_total += int(hi_m.sum().item())
                    hi_sw_hit += int((s_sw[hi_m] >= 0.5).sum().item())
                free_m = sup_m & b['searched_mask'][:, :4].any(dim=-1) & b['searched_mask'][:, 4:10].any(dim=-1)
                if free_m.any():
                    free_own_sw_probs.extend(s_sw[free_m].cpu().tolist())
                free_hi_m = free_m & (orig_t_sw >= 0.5)
                if free_hi_m.any():
                    free_hi_total += int(free_hi_m.sum().item())
                    free_hi_hit += int((s_sw[free_hi_m] >= 0.5).sum().item())
            ov = b['opp_actual_act'] >= 0
            if ov.any():
                op = torch.softmax(out['opp_sw_logits'][ov], dim=-1)[:, 1]
                ot = (b['opp_actual_act'][ov] >= 4).long()
                opp_labels.extend(ot.cpu().tolist())
                opp_scores.extend(op.cpu().tolist())

        auroc = _binary_auroc(opp_labels, opp_scores) if opp_labels else None
        return {
            'val_distill_kl': round(kl_sum / max(1.0, n_sup), 4),
            'val_gate_kl': round(gate_sum / max(1.0, n_sup), 4),
            'val_switch_kl': round(sw_sum / max(1.0, n_sup), 4),
            'val_anchor_kl': round(anc_sum / max(1.0, n_sup), 4),
            'teacher_high_switch_recall': round(hi_sw_hit / max(1, hi_sw_total), 4) if hi_sw_total else None,
            'teacher_high_switch_count': hi_sw_total,
            'free_high_switch_recall': round(free_hi_hit / max(1, free_hi_total), 4) if free_hi_total else None,
            'free_high_switch_count': free_hi_total,
            'val_own_switch_prob': round(float(np.mean(own_sw_probs)), 4) if own_sw_probs else None,
            'val_free_own_switch_prob': round(float(np.mean(free_own_sw_probs)), 4) if free_own_sw_probs else None,
            'val_opp_switch_prob': round(float(np.mean(opp_scores)), 4) if opp_scores else None,
            'val_opp_switch_auroc': round(auroc, 4) if auroc is not None else None,
        }
    finally:
        if was_training:
            model.train()


@torch.no_grad()
def evaluate_model_full_offline(
    model,
    val_split_p: dict | None,
    val_split_y: dict | None,
    human_val: dict | None,
    *,
    batch_size: int = 256,
    eps: float = 1e-8,
) -> dict:
    """统一口径离线评估（含明确分子分母、统一冻结教师 KL、区分主动换宠与阵亡补位）。"""
    was_training = model.training
    model.eval()
    try:
        res: dict = {'human_val': {}, 'distill_val': {}}
        # 1) 真人验证集（己方 / 对手 / 换入位 Top-1/2/3 覆盖）
        if human_val is not None and human_val['action'].numel() > 0:
            ep_ids_all = human_val['episode_id']
            spans = _group_episode_spans(ep_ids_all)
            batches = []
            cur: list[int] = []
            for s, e in spans:
                if cur and len(cur) + (e - s) > batch_size:
                    batches.append(torch.tensor(cur, dtype=torch.long, device=ep_ids_all.device))
                    cur = []
                cur.extend(range(s, e))
            if cur:
                batches.append(torch.tensor(cur, dtype=torch.long, device=ep_ids_all.device))

            own_hit = own_tot = own_sw_arg = 0
            own_sw_probs: list[float] = []
            opp_labels: list[int] = []
            opp_scores: list[float] = []
            opp_ge50 = 0
            opp_tgt_tot = opp_top1 = opp_top2 = opp_top3 = 0
            for idx in batches:
                obs_b, mask_b, act_b, opp_b, _, ep_b, sup_b = _slice_bc_batch(human_val, idx)
                probs, sw_probs, act_probs = model.forward_policy_and_opp_seq(obs_b, mask_b, episode_ids=ep_b)
                preds = probs.argmax(dim=-1)
                if sup_b.any():
                    own_tot += int(sup_b.sum().item())
                    own_hit += int((preds[sup_b] == act_b[sup_b]).sum().item())
                    own_sw_arg += int((preds[sup_b] >= 4).sum().item())
                    own_sw_probs.extend(probs[sup_b, 4:10].sum(dim=-1).cpu().tolist())
                opp_v = opp_b >= 0
                if opp_v.any():
                    p_sw = sw_probs[opp_v, 1]
                    y_sw = (opp_b[opp_v] >= 4).long()
                    opp_labels.extend(y_sw.cpu().tolist())
                    opp_scores.extend(p_sw.cpu().tolist())
                    opp_ge50 += int((p_sw >= 0.5).sum().item())
                    # 对手实际换宠时换入位 Top-1/2/3 覆盖（按公开存活非前排槽位筛选）
                    opp_sf = obs_b['opp_slot_feats'][opp_v]
                    ap_v = act_probs[opp_v, 4:10]
                    ob_v = opp_b[opp_v]
                    for j in range(int(ob_v.shape[0])):
                        tgt_a = int(ob_v[j].item())
                        if 4 <= tgt_a < 10:
                            tgt_slot = tgt_a - 4
                            bench_ok = (opp_sf[j, :, 0] > 0.5) & (opp_sf[j, :, 1] < 0.5)
                            bench_ok[tgt_slot] = True
                            cand_slots = torch.nonzero(bench_ok, as_tuple=False).squeeze(-1).tolist()
                            ranked = sorted(cand_slots, key=lambda sl: float(ap_v[j, sl].item()), reverse=True)
                            opp_tgt_tot += 1
                            if tgt_slot in ranked[:1]:
                                opp_top1 += 1
                            if tgt_slot in ranked[:2]:
                                opp_top2 += 1
                            if tgt_slot in ranked[:3]:
                                opp_top3 += 1
            y_arr = np.asarray(opp_labels, dtype=np.float64)
            p_arr = np.asarray(opp_scores, dtype=np.float64)
            auroc = _binary_auroc(opp_labels, opp_scores) if opp_labels else None
            res['human_val'] = {
                'total_steps': int(human_val['action'].numel()),
                'own_top1_hits': own_hit,
                'own_valid': own_tot,
                'human_top1': round(own_hit / max(1, own_tot), 4),
                'own_active_switch_argmax': own_sw_arg,
                'own_switch_prob': round(float(np.mean(own_sw_probs)), 4) if own_sw_probs else None,
                'opp_valid': len(opp_labels),
                'opp_pos_count': int(y_arr.sum()) if len(y_arr) else 0,
                'opp_switch_auroc': round(auroc, 4) if auroc is not None else None,
                'opp_switch_brier': round(float(((p_arr - y_arr) ** 2).mean()), 5) if len(y_arr) else None,
                'opp_switch_prob': round(float(p_arr.mean()), 4) if len(p_arr) else None,
                'opp_switch_ge50': opp_ge50,
                'opp_switch_target_total': opp_tgt_tot,
                'opp_switch_target_top1': opp_top1,
                'opp_switch_target_top2': opp_top2,
                'opp_switch_target_top3': opp_top3,
            }

        # 2) 蒸馏验证集（统一冻结教师分布 KL + 主动换宠 vs 阵亡补位拆开）
        if val_split_p is not None:
            spans = _group_episode_spans(val_split_p['episode_id'])
            batches = []
            cur = []
            for s, e in spans:
                if cur and len(cur) + (e - s) > batch_size:
                    batches.append(torch.tensor(cur, dtype=torch.long, device=val_split_p['episode_id'].device))
                    cur = []
                cur.extend(range(s, e))
            if cur:
                batches.append(torch.tensor(cur, dtype=torch.long, device=val_split_p['episode_id'].device))

            n_sup = 0
            kl_sp = kl_cp = kl_cy = kl_u480 = 0.0
            free_tot = free_hi_tot = free_hi_gate = free_hi_act = 0
            free_sw_probs: list[float] = []
            ko_tot = ko_top1 = ko_top2 = 0
            opp_labels = []
            opp_scores = []
            for idx in batches:
                bp = _slice_distill(val_split_p, idx)
                out = model.forward_distill_seq(bp['obs'], bp['legal_mask'], episode_ids=bp['episode_id'])
                lp = out['log_probs_legal']
                probs = lp.exp()
                sup_m = bp['supervise_search']
                sm = bp['searched_mask']
                sp = bp['search_probs']
                rp = bp['raw_probs']
                tp_p = bp['target_probs']
                tp_y = val_split_y['target_probs'][idx] if val_split_y is not None else tp_p

                if sup_m.any():
                    n_sup += int(sup_m.sum().item())
                    def _sum_kl(tgt: torch.Tensor) -> float:
                        t = tgt[sup_m]
                        l = torch.where(t > eps, lp[sup_m], torch.zeros_like(t))
                        lt = torch.where(t > eps, torch.log(t.clamp(min=eps)), torch.zeros_like(t))
                        return float((t * (lt - l)).sum(dim=-1).sum().item())
                    kl_sp += _sum_kl(sp)
                    kl_cp += _sum_kl(tp_p)
                    kl_cy += _sum_kl(tp_y)
                    kl_u480 += _sum_kl(rp)

                    s_sw = probs[:, 4:10].sum(dim=-1)
                    t_sw = sp[:, 4:10].sum(dim=-1)
                    preds = probs.argmax(dim=-1)
                    free_m = sup_m & sm[:, :4].any(dim=-1) & sm[:, 4:10].any(dim=-1)
                    if free_m.any():
                        free_tot += int(free_m.sum().item())
                        free_sw_probs.extend(s_sw[free_m].cpu().tolist())
                        fhi = free_m & (t_sw >= 0.5)
                        if fhi.any():
                            free_hi_tot += int(fhi.sum().item())
                            free_hi_gate += int((s_sw[fhi] >= 0.5).sum().item())
                            free_hi_act += int((preds[fhi] >= 4).sum().item())
                    ko_m = sup_m & (~sm[:, :4].any(dim=-1)) & sm[:, 4:10].any(dim=-1)
                    if ko_m.any():
                        for j in torch.nonzero(ko_m, as_tuple=False).squeeze(-1).tolist():
                            tgt_slot = int(torch.argmax(sp[j, 4:10]).item())
                            sw_m_j = sm[j, 4:10]
                            cands = [s for s in range(6) if bool(sw_m_j[s].item())]
                            ranked = sorted(cands, key=lambda sl: float(probs[j, 4 + sl].item()), reverse=True)
                            ko_tot += 1
                            if tgt_slot in ranked[:1]:
                                ko_top1 += 1
                            if tgt_slot in ranked[:2]:
                                ko_top2 += 1

                ov = bp['opp_actual_act'] >= 0
                if ov.any():
                    op = torch.softmax(out['opp_sw_logits'][ov], dim=-1)[:, 1]
                    ot = (bp['opp_actual_act'][ov] >= 4).long()
                    opp_labels.extend(ot.cpu().tolist())
                    opp_scores.extend(op.cpu().tolist())

            y_arr = np.asarray(opp_labels, dtype=np.float64)
            p_arr = np.asarray(opp_scores, dtype=np.float64)
            auroc = _binary_auroc(opp_labels, opp_scores) if opp_labels else None
            denom = max(1, n_sup)
            res['distill_val'] = {
                'sup_steps': n_sup,
                'kl_vs_frozen_search_probs': round(kl_sp / denom, 5),
                'kl_vs_cal_prior': round(kl_cp / denom, 5),
                'kl_vs_cal_nash': round(kl_cy / denom, 5),
                'kl_vs_u480_anchor': round(kl_u480 / denom, 5),
                'free_total': free_tot,
                'free_own_switch_prob': round(float(np.mean(free_sw_probs)), 4) if free_sw_probs else None,
                'free_high_switch_total': free_hi_tot,
                'free_high_switch_gate_hits': free_hi_gate,
                'free_high_switch_action_hits': free_hi_act,
                'ko_total': ko_tot,
                'ko_top1_hits': ko_top1,
                'ko_top2_hits': ko_top2,
                'opp_valid': len(opp_labels),
                'opp_pos_count': int(y_arr.sum()) if len(y_arr) else 0,
                'opp_switch_auroc': round(auroc, 4) if auroc is not None else None,
                'opp_switch_brier': round(float(((p_arr - y_arr) ** 2).mean()), 5) if len(y_arr) else None,
                'opp_switch_prob': round(float(p_arr.mean()), 4) if len(p_arr) else None,
            }
        return res
    finally:
        if was_training:
            model.train()


HEAD_PREFIXES = ('gate_head.', 'skill_scorer.', 'switch_scorer.', 'opp_switch_head.', 'opp_action_head.')
GRU_PREFIXES = ('gru.',)
ADAPTER_PREFIXES = ('mech_adapter.',)


def _resolve_stage_groups(model, stage: str, *, adapter_lr: float, head_lr: float, base_lr: float, gru_scale: float, bb_scale: float, epoch: int):
    """按训练阶段 S1/S2/S3/S4 或旧版默认规则设置 requires_grad 与参数组。"""
    adapter_p, head_p, gru_p, bb_p = [], [], [], []
    for name, p in model.named_parameters():
        is_ad = name.startswith(ADAPTER_PREFIXES)
        is_hd = name.startswith(HEAD_PREFIXES)
        is_gr = name.startswith(GRU_PREFIXES)
        train_it = False
        if stage == 'S1':
            train_it = is_hd
        elif stage == 'S2':
            train_it = is_hd or is_gr
        elif stage == 'S3':
            train_it = is_ad if epoch <= 1 else (is_ad or is_hd)
        elif stage == 'S4':
            train_it = is_ad or is_hd or is_gr or (bb_scale > 0.0)
        else:
            train_it = is_hd or (is_gr and gru_scale > 0.0) or ((not is_hd and not is_gr) and bb_scale > 0.0)
        p.requires_grad_(train_it)
        if not train_it:
            continue
        if is_ad:
            adapter_p.append(p)
        elif is_hd:
            head_p.append(p)
        elif is_gr:
            gru_p.append(p)
        else:
            bb_p.append(p)
    groups = []
    if adapter_p:
        groups.append({'params': adapter_p, 'lr': adapter_lr, 'name': 'adapter'})
    if head_p:
        groups.append({'params': head_p, 'lr': (head_lr if stage else base_lr), 'name': 'heads'})
    if gru_p:
        g_lr = (head_lr * (gru_scale if gru_scale > 0 else 0.5)) if stage else (base_lr * gru_scale)
        groups.append({'params': gru_p, 'lr': g_lr, 'name': 'gru'})
    if bb_p:
        b_lr = (head_lr * bb_scale) if stage else (base_lr * bb_scale)
        groups.append({'params': bb_p, 'lr': b_lr, 'name': 'backbone'})
    return groups


def train_distill(args) -> dict:
    device = torch.device('cuda' if (args.device == 'cuda' and torch.cuda.is_available()) else 'cpu')
    torch.manual_seed(args.seed)
    rng = random.Random(args.seed)

    obs_version = getattr(args, 'obs_version', 'legacy')
    arch_arg = getattr(args, 'arch', '')
    train_stage = getattr(args, 'train_stage', '')
    adapter_lr = float(getattr(args, 'adapter_lr', 3e-4))
    head_lr = float(getattr(args, 'head_lr', 1e-4))
    target_arch = 'v4' if arch_arg == 'v4' else ('v3_2' if arch_arg == 'v32' else None)

    base_sha = compute_file_sha256(args.init_checkpoint) if Path(args.init_checkpoint).is_file() else ''
    model = load_actor_bundle_v3(args.init_checkpoint, device=device, target_arch=target_arch)
    model.train()
    filter_inv = not bool(getattr(args, 'no_filter_invalid_supervision', False))
    scene_tag_mode = getattr(args, 'scene_tag_mode', 'pre')
    ev_source = getattr(args, 'ev_source', 'prior')
    train_split, val_split = _load_distill_dir(
        Path(args.data_dir),
        device,
        obs_version=obs_version,
        beta_sk=args.beta_sk,
        eps_sk=args.eps_sk,
        beta_sw=args.beta_sw,
        eps_sw=args.eps_sw,
        gate_blend_stay=args.gate_blend_stay,
        scene_tag_mode=scene_tag_mode,
        ev_source=ev_source,
        filter_invalid_supervision=filter_inv,
    )
    human_tr, human_val = (None, None)
    if args.human_demos and Path(args.human_demos).is_file():
        if args.human_bc_coef > 0.0 or args.human_opp_pred_coef > 0.0 or obs_version == 'legacy':
            try:
                human_tr, human_val, _ = _load_bc_demos_compat(Path(args.human_demos), device, obs_version=obs_version)
            except ValueError:
                if args.human_bc_coef > 0.0 or args.human_opp_pred_coef > 0.0:
                    raise
                human_tr, human_val = None, None

    anchor_all = not bool(args.no_anchor_all_supervised)

    # 记录初始参数快照（用于校验冻结骨干逐字节不变与 S3 首轮 5 头零变动）
    init_param_snap: dict[str, torch.Tensor] = {
        name: p.detach().clone() for name, p in model.named_parameters()
    }
    ever_frozen: set[str] = {
        name for name, p in model.named_parameters()
        if not name.startswith(ADAPTER_PREFIXES) and not name.startswith(HEAD_PREFIXES)
        and (train_stage in ('', 'S1', 'S3'))
    }
    if train_stage in ('', 'S1') and args.gru_lr_scale > 0.0:
        ever_frozen = {n for n in ever_frozen if not n.startswith(GRU_PREFIXES)}
    if args.backbone_lr_scale > 0.0 and train_stage != 'S3':
        ever_frozen = set()

    param_groups = _resolve_stage_groups(
        model, train_stage,
        adapter_lr=adapter_lr, head_lr=head_lr, base_lr=args.lr,
        gru_scale=args.gru_lr_scale, bb_scale=args.backbone_lr_scale, epoch=1,
    )
    n_trainable = sum(p.numel() for g in param_groups for p in g['params'])
    n_total = sum(p.numel() for p in model.parameters())
    print(
        f"[Distill-V3.5] device={device} init={args.init_checkpoint} "
        f"arch={model.arch} obs={obs_version} stage={train_stage or 'legacy'} "
        f"tag_mode={scene_tag_mode} ev_source={ev_source} filter_inv={filter_inv} "
        f"train_steps={int(train_split['episode_id'].shape[0])}(sup={int(train_split['supervise_search'].sum().item())}) "
        f"val_steps={int(val_split['episode_id'].shape[0]) if val_split else 0}"
        f"(sup={int(val_split['supervise_search'].sum().item()) if val_split else 0}) "
        f"trainable={n_trainable}/{n_total} epochs={args.epochs} lr={args.lr} "
        f"bb_scale={args.backbone_lr_scale} gru_scale={args.gru_lr_scale} "
        f"beta=({args.beta_sk},{args.beta_sw}) sw_pos_w={args.switch_gate_pos_weight} "
        f"anc={args.anchor_kl_coef}(all={anchor_all}) h_bc={args.human_bc_coef} h_opp={args.human_opp_pred_coef}",
        flush=True,
    )

    init_dval = evaluate_distill_val(
        model, val_split,
        anchor_kl_coef=args.anchor_kl_coef,
        switch_gate_pos_weight=args.switch_gate_pos_weight,
        anchor_all_supervised=anchor_all,
    )
    init_hval = evaluate_bc_metrics_v3(model, human_val) if human_val is not None else {}
    print('[BEFORE] distill_val:', json.dumps(init_dval, ensure_ascii=False), flush=True)
    if init_hval:
        print('[BEFORE] human_val_seq:', json.dumps({k: round(v, 4) if isinstance(v, float) else v for k, v in init_hval.items()}, ensure_ascii=False), flush=True)

    opt = torch.optim.AdamW(param_groups, weight_decay=args.weight_decay)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(1, args.epochs), eta_min=args.lr * 0.1)
    opp_sw_ce = nn.CrossEntropyLoss(weight=torch.tensor([1.0, float(args.opp_pos_weight)], device=device))

    best_score = -1e9
    best_state = copy.deepcopy(model.state_dict())
    best_dval = dict(init_dval)
    best_hval = dict(init_hval)
    best_epoch = 0
    epoch_history: list[dict] = []
    s3_ep1_heads_unchanged: bool | None = None

    for ep in range(1, args.epochs + 1):
        if train_stage == 'S3' and ep == 2:
            # S3 第 2 epoch 起解冻 5 个轻头，V32 骨干与 GRU 持续冻结
            param_groups = _resolve_stage_groups(
                model, train_stage,
                adapter_lr=adapter_lr, head_lr=head_lr, base_lr=args.lr,
                gru_scale=args.gru_lr_scale, bb_scale=args.backbone_lr_scale, epoch=ep,
            )
            opt = torch.optim.AdamW(param_groups, weight_decay=args.weight_decay)
            sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(1, args.epochs - 1), eta_min=head_lr * 0.1)
        model.train()
        batches = _iter_episode_batches(train_split['episode_id'], max_batch_steps=args.batch_size, rng=rng)
        human_batches = _iter_episode_batches(human_tr['episode_id'], max_batch_steps=args.batch_size, rng=rng) if human_tr is not None else []
        h_ptr = 0
        ep_loss = ep_gate = ep_sk = ep_sw = ep_anc = ep_opp = ep_cnt = 0.0

        for idx in batches:
            b = _slice_distill(train_split, idx)
            out = model.forward_distill_seq(b['obs'], b['legal_mask'], episode_ids=b['episode_id'])
            d_losses = compute_masked_hierarchical_distill_loss(
                out['gate_logits'], out['sk_logits'], out['sw_logits'], out['log_probs_legal'],
                b['searched_mask'], b['target_probs'], b['raw_probs'],
                b['supervise_search'], b['weight'], b['is_pure_natural'],
                anchor_kl_coef=args.anchor_kl_coef,
                switch_gate_pos_weight=args.switch_gate_pos_weight,
                anchor_all_supervised=anchor_all,
            )
            loss = d_losses['total']

            ov = b['opp_actual_act'] >= 0
            opp_loss_val = loss.new_tensor(0.0)
            if ov.any() and args.opp_pred_coef > 0.0:
                ot_sw = (b['opp_actual_act'][ov] >= 4).long()
                opp_loss_val = 0.5 * (
                    opp_sw_ce(out['opp_sw_logits'][ov], ot_sw)
                    + F.cross_entropy(out['opp_act_logits'][ov], b['opp_actual_act'][ov])
                )
                loss = loss + args.opp_pred_coef * opp_loss_val

            if human_batches and (args.human_bc_coef > 0.0 or args.human_opp_pred_coef > 0.0):
                h_idx = human_batches[h_ptr % len(human_batches)]
                h_ptr += 1
                obs_h, mask_h, act_h, opp_h, w_h, ep_h, _ = _slice_bc_batch(human_tr, h_idx)
                h_out = model.forward_distill_seq(obs_h, mask_h, episode_ids=ep_h)
                if args.human_bc_coef > 0.0:
                    lp_h = h_out['log_probs_legal']
                    n_legal = mask_h.float().sum(dim=-1, keepdim=True).clamp(min=1.0)
                    smooth = 0.05 / n_legal
                    targets_h = torch.where(mask_h, smooth, torch.zeros_like(lp_h))
                    targets_h.scatter_add_(
                        -1,
                        act_h.unsqueeze(-1),
                        torch.full_like(act_h.unsqueeze(-1), 0.95, dtype=lp_h.dtype),
                    )
                    per_h = -(targets_h * lp_h).sum(dim=-1)
                    wh = w_h.float()
                    h_bc_loss = (per_h * wh).sum() / wh.sum().clamp(min=1e-8)
                    loss = loss + args.human_bc_coef * h_bc_loss
                if args.human_opp_pred_coef > 0.0:
                    h_opp_loss = model.compute_opp_pred_loss(h_out['feat'], opp_h)
                    loss = loss + args.human_opp_pred_coef * h_opp_loss

            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_([p for g in param_groups for p in g['params']], args.grad_clip)
            opt.step()

            cnt = float(idx.shape[0])
            ep_loss += float(loss.item()) * cnt
            ep_gate += float(d_losses['gate_kl'].item()) * cnt
            ep_sk += float(d_losses['skill_kl'].item()) * cnt
            ep_sw += float(d_losses['switch_kl'].item()) * cnt
            ep_anc += float(d_losses['anchor_kl'].item()) * cnt
            ep_opp += float(opp_loss_val.item()) * cnt
            ep_cnt += cnt

        sched.step()
        if train_stage == 'S3' and ep == 1:
            s3_ep1_heads_unchanged = all(
                torch.equal(p.detach(), init_param_snap[name])
                for name, p in model.named_parameters()
                if name.startswith(HEAD_PREFIXES)
            )
            if not s3_ep1_heads_unchanged:
                raise RuntimeError('S3 第 1 epoch 5 个轻头发生了意外更新！')
        dval = evaluate_distill_val(
            model, val_split,
            anchor_kl_coef=args.anchor_kl_coef,
            switch_gate_pos_weight=args.switch_gate_pos_weight,
            anchor_all_supervised=anchor_all,
        )
        hval = evaluate_bc_metrics_v3(model, human_val) if human_val is not None else {}
        if dval:
            free_recall = dval['free_high_switch_recall'] if dval['free_high_switch_recall'] is not None else 0.0
            auroc = dval['val_opp_switch_auroc'] if dval['val_opp_switch_auroc'] is not None else 0.5
            h_top1 = float(hval.get('human_top1', hval.get('top1_acc', 0.0))) if hval else 0.0
            score = -float(dval['val_distill_kl']) + 0.15 * float(free_recall) + 0.05 * float(auroc) + 0.10 * h_top1
        else:
            h_top1 = float(hval.get('human_top1', hval.get('top1_acc', 0.0))) if hval else 0.0
            score = -ep_loss / max(1.0, ep_cnt)
        if score > best_score:
            best_score = score
            best_epoch = ep
            best_state = copy.deepcopy(model.state_dict())
            best_dval = dict(dval)
            best_hval = dict(hval)

        ep_rec = {
            'epoch': ep,
            'loss': round(ep_loss / max(1, ep_cnt), 5),
            'gate_kl': round(ep_gate / max(1, ep_cnt), 5),
            'skill_kl': round(ep_sk / max(1, ep_cnt), 5),
            'switch_kl': round(ep_sw / max(1, ep_cnt), 5),
            'anchor_kl': round(ep_anc / max(1, ep_cnt), 5),
            'opp_loss': round(ep_opp / max(1, ep_cnt), 5),
            'score': round(float(score), 5),
            'val': dval,
            'human_val': {k: round(v, 4) if isinstance(v, float) else v for k, v in hval.items()},
        }
        epoch_history.append(ep_rec)

        h_txt = ''
        if hval:
            h_au = hval.get('opp_switch_auroc')
            h_au_s = f'{h_au:.4f}' if isinstance(h_au, float) else str(h_au)
            h_txt = f" | h_top1={h_top1:.4f} h_au={h_au_s}"
        print(
            f"[Ep {ep:02d}/{args.epochs:02d}] loss={ep_loss/max(1,ep_cnt):.4f} "
            f"gate={ep_gate/max(1,ep_cnt):.4f} sk={ep_sk/max(1,ep_cnt):.4f} "
            f"sw={ep_sw/max(1,ep_cnt):.4f} anc={ep_anc/max(1,ep_cnt):.4f} "
            f"opp={ep_opp/max(1,ep_cnt):.4f} | val={json.dumps(dval, ensure_ascii=False)}{h_txt}",
            flush=True,
        )

    model.load_state_dict(best_state)
    # 强制校验所有冻结参数逐张量不变
    frozen_changed = []
    for name, p in model.named_parameters():
        if name in ever_frozen and not torch.equal(p.detach(), init_param_snap[name]):
            frozen_changed.append(name)
    if frozen_changed:
        raise RuntimeError(f'冻结参数发生意外变化: {frozen_changed}')

    adapter_changed = any(
        not torch.equal(p.detach(), init_param_snap[name])
        for name, p in model.named_parameters()
        if name.startswith(ADAPTER_PREFIXES)
    )

    for p in model.parameters():
        p.requires_grad_(True)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    model.export_actor_bundle(out_path, obs_version=obs_version, base_checkpoint_sha256=base_sha)
    after_hval = best_hval if best_hval else (evaluate_bc_metrics_v3(model, human_val) if human_val is not None else {})
    result_summary = {
        'config': {k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()},
        'arch': model.arch,
        'obs_version': obs_version,
        'train_stage': train_stage,
        'base_checkpoint_sha256': base_sha,
        'trainable_params': n_trainable,
        'total_params': n_total,
        'frozen_tensors_verified': len(ever_frozen),
        'frozen_tensors_changed': frozen_changed,
        'adapter_changed': adapter_changed,
        's3_ep1_heads_unchanged': s3_ep1_heads_unchanged,
        'train_filter_stats': train_split.get('filter_stats'),
        'val_filter_stats': val_split.get('filter_stats') if val_split is not None else None,
        'best_epoch': best_epoch,
        'best_score': round(float(best_score), 5),
        'before_distill_val': init_dval,
        'after_distill_val': best_dval,
        'before_human_val': init_hval,
        'after_human_val': after_hval,
        'history': epoch_history,
    }
    metrics_out = getattr(args, 'metrics_out', '')
    if metrics_out:
        mp = Path(metrics_out)
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(json.dumps(result_summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'\n[SAVED] best_epoch={best_epoch} frozen_ok={len(ever_frozen)} adapter_changed={adapter_changed} -> {out_path}', flush=True)
    print('[AFTER] distill_val:', json.dumps(best_dval, ensure_ascii=False), flush=True)
    if after_hval:
        print('[AFTER] human_val_seq:', json.dumps({k: round(v, 4) if isinstance(v, float) else v for k, v in after_hval.items()}, ensure_ascii=False), flush=True)
    return result_summary


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Roco AI V3.5 序列 GRU 掩码分层蒸馏训练器')
    p.add_argument('--data-dir', type=str, default=str(Path(__file__).parent / 'distill_data' / 'round1'))
    p.add_argument('--init-checkpoint', type=str, default=str(Path(__file__).parent / 'checkpoints' / 'v3_2_u480.pt'))
    p.add_argument('--human-demos', type=str, default=str(Path(__file__).parent / 'human_demos_v3.npz'))
    p.add_argument('--out', type=str, default=str(Path(__file__).parent / 'checkpoints' / 'v3_5_r1_student.pt'))
    p.add_argument('--metrics-out', type=str, default='')
    p.add_argument('--scene-tag-mode', choices=('orig', 'pre'), default='pre')
    p.add_argument('--ev-source', choices=('prior', 'nash'), default='prior')
    p.add_argument('--obs-version', choices=VALID_OBS_VIEWS, default='legacy')
    p.add_argument('--arch', choices=('', 'v32', 'v4'), default='')
    p.add_argument('--train-stage', choices=('', 'S1', 'S2', 'S3', 'S4'), default='')
    p.add_argument('--adapter-lr', type=float, default=3e-4)
    p.add_argument('--head-lr', type=float, default=1e-4)
    p.add_argument('--no-filter-invalid-supervision', action='store_true')
    p.add_argument('--epochs', type=int, default=12)
    p.add_argument('--batch-size', type=int, default=256)
    p.add_argument('--lr', type=float, default=2e-4)
    p.add_argument('--weight-decay', type=float, default=1e-4)
    p.add_argument('--grad-clip', type=float, default=0.5)
    p.add_argument('--backbone-lr-scale', type=float, default=0.0)
    p.add_argument('--gru-lr-scale', type=float, default=0.0)
    p.add_argument('--beta-sk', type=float, default=20.0)
    p.add_argument('--eps-sk', type=float, default=0.05)
    p.add_argument('--beta-sw', type=float, default=25.0)
    p.add_argument('--eps-sw', type=float, default=0.08)
    p.add_argument('--gate-blend-stay', type=float, default=0.5)
    p.add_argument('--switch-gate-pos-weight', type=float, default=2.0)
    p.add_argument('--anchor-kl-coef', type=float, default=0.35)
    p.add_argument('--no-anchor-all-supervised', action='store_true')
    p.add_argument('--opp-pred-coef', type=float, default=0.30)
    p.add_argument('--opp-pos-weight', type=float, default=2.5)
    p.add_argument('--human-bc-coef', type=float, default=0.0)
    p.add_argument('--human-opp-pred-coef', type=float, default=0.30)
    p.add_argument('--device', type=str, default='cuda')
    p.add_argument('--seed', type=int, default=42)
    return p.parse_args(argv)


if __name__ == '__main__':
    train_distill(parse_args())
