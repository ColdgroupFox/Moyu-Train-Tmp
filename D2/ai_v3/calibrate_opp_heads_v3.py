"""Batch 108a Track A: 冻结主干校准 opp_switch_head 与 opp_action_head（零泄露、逐比特冻结断言、原子写盘）。"""
import argparse
import copy
import hashlib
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

from ai_v3.mechanisms99 import B99_SCHEMA_HASH, MECHANISM_VOCAB_HASH
from ai_v3.model_v3 import load_actor_bundle_v3

TRAINABLE_PREFIXES = ('opp_switch_head.', 'opp_action_head.')
NON_OBS_KEYS = frozenset({
    'meta_json', 'mask', 'search_action', 'search_policy_probs', 'search_root_value',
    'is_active_switch', 'is_replacement', 'can_switch',
    'opp_action', 'opp_is_active_switch', 'opp_is_replacement', 'opp_can_switch',
    'supervise_mask', 'outcome', 'game_id', 'episode_id', 'seed', 'side',
    'turn_idx', 'total_turns', 'is_val',
})


def compute_file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _atomic_torch_save(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + '.tmp')
    try:
        with open(tmp_path, 'wb') as f:
            torch.save(payload, f)
            f.flush()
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


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + '.tmp')
    text = json.dumps(payload, ensure_ascii=False, indent=2) + '\n'
    try:
        with open(tmp_path, 'w', encoding='utf-8') as f:
            f.write(text)
            f.flush()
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


def _roc_auc(y_true: np.ndarray, y_score: np.ndarray) -> float | None:
    yt = np.asarray(y_true, dtype=np.int64)
    ys = np.asarray(y_score, dtype=np.float64)
    n_pos = int((yt == 1).sum())
    n_neg = int((yt == 0).sum())
    if n_pos == 0 or n_neg == 0:
        return None
    order = np.argsort(ys)
    ranks = np.empty_like(order, dtype=np.float64)
    ranks[order] = np.arange(1, len(ys) + 1, dtype=np.float64)
    vals = ys[order]
    i = 0
    while i < len(vals):
        j = i
        while j + 1 < len(vals) and vals[j + 1] == vals[i]:
            j += 1
        if j > i:
            ranks[order[i : j + 1]] = 0.5 * (i + j) + 1.0
        i = j + 1
    pos_rank_sum = float(ranks[yt == 1].sum())
    return float((pos_rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg))


def _check_contiguous_episodes(ep_ids: np.ndarray, shard_name: str) -> list[tuple[int, int]]:
    if len(ep_ids) == 0:
        return []
    spans: list[tuple[int, int]] = []
    seen: set[int] = set()
    start = 0
    cur = int(ep_ids[0])
    for i in range(1, len(ep_ids)):
        eid = int(ep_ids[i])
        if eid != cur:
            if cur in seen:
                raise ValueError(f'{shard_name} 中 episode_id={cur} 发生交错断裂，破坏 GRU 时序连续性')
            seen.add(cur)
            spans.append((start, i))
            start = i
            cur = eid
    if cur in seen:
        raise ValueError(f'{shard_name} 中 episode_id={cur} 发生交错断裂，破坏 GRU 时序连续性')
    spans.append((start, len(ep_ids)))
    return spans


def compute_opp_masks(data: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """返回 (sw_mask, act_mask)：严格排除死后强制替换步。"""
    opp_rep = np.asarray(data['opp_is_replacement'], dtype=bool)
    opp_can = np.asarray(data['opp_can_switch'], dtype=bool)
    opp_act = np.asarray(data['opp_action'], dtype=np.int64)
    sw_mask = opp_can & (~opp_rep)
    act_mask = (~opp_rep) & (opp_act >= 0) & (opp_act < 10)
    return sw_mask, act_mask


def validate_train_val_disjoint(game_ids: np.ndarray, is_val: np.ndarray, *, label: str = 'dataset') -> tuple[set[int], set[int]]:
    gids = np.asarray(game_ids, dtype=np.int64)
    val_m = np.asarray(is_val, dtype=bool)
    tr_gids = set(int(x) for x in gids[~val_m].tolist())
    va_gids = set(int(x) for x in gids[val_m].tolist())
    overlap = tr_gids & va_gids
    if overlap:
        raise ValueError(f'{label}: train/val game_id 存在重叠: {sorted(overlap)[:5]}')
    if not tr_gids or not va_gids:
        raise ValueError(f'{label}: train/val 切分不能为空 (train_games={len(tr_gids)}, val_games={len(va_gids)})')
    return tr_gids, va_gids


@torch.no_grad()
def extract_frozen_selfplay_features(
    data_dir: str | Path,
    model: nn.Module,
    *,
    device: str | torch.device = 'cpu',
    ep_batch_size: int = 32,
) -> dict[str, np.ndarray]:
    """读取 Batch 107b 分片目录，按完整连续 episode_id 块缓存冻结 GRU 输出 feat。"""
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

    model.eval()
    dev = torch.device(device)
    buf: dict[str, list[np.ndarray]] = {
        'feat': [], 'game_id': [], 'episode_id': [], 'side': [], 'is_val': [],
        'turn_idx': [], 'outcome': [], 'search_root_value': [],
        'opp_action': [], 'opp_can_switch': [], 'opp_is_replacement': [], 'opp_is_active_switch': [],
    }
    seen_global_eids: set[int] = set()

    for sp in shards:
        with np.load(sp, allow_pickle=False) as z:
            ep_ids = np.asarray(z['episode_id'], dtype=np.int64)
            spans = _check_contiguous_episodes(ep_ids, sp.name)
            for s, e in spans:
                eid = int(ep_ids[s])
                if eid in seen_global_eids:
                    raise ValueError(f'跨分片重复出现 episode_id={eid} ({sp.name})')
                seen_global_eids.add(eid)

            obs_keys = [k for k in z.files if k not in NON_OBS_KEYS]
            raw_obs = {k: z[k] for k in obs_keys}

            feat_chunks: list[np.ndarray] = []
            for bi in range(0, len(spans), max(1, int(ep_batch_size))):
                sub = spans[bi : bi + max(1, int(ep_batch_size))]
                sl_s = sub[0][0]
                sl_e = sub[-1][1]
                obs_t = {}
                for k, arr in raw_obs.items():
                    sl = arr[sl_s:sl_e]
                    if sl.dtype == np.bool_:
                        obs_t[k] = torch.from_numpy(sl.copy()).to(dev)
                    elif np.issubdtype(sl.dtype, np.integer):
                        obs_t[k] = torch.from_numpy(sl.astype(np.int64, copy=False)).to(dev)
                    else:
                        obs_t[k] = torch.from_numpy(sl.astype(np.float32, copy=False)).to(dev)
                ep_t = torch.from_numpy(ep_ids[sl_s:sl_e].copy()).to(dev)
                emb, _ = model.encode_public_with_tokens(obs_t)
                feat = model._run_gru_by_episodes(emb, ep_t)
                feat_chunks.append(feat.detach().cpu().numpy().astype(np.float32, copy=False))

            buf['feat'].append(np.concatenate(feat_chunks, axis=0))
            for k in (
                'game_id', 'episode_id', 'side', 'is_val', 'turn_idx', 'outcome',
                'search_root_value', 'opp_action', 'opp_can_switch',
                'opp_is_replacement', 'opp_is_active_switch',
            ):
                buf[k].append(np.asarray(z[k]))

    out = {k: np.concatenate(v, axis=0) for k, v in buf.items()}
    validate_train_val_disjoint(out['game_id'], out['is_val'], label='Batch107bShards')
    return out


@torch.no_grad()
def evaluate_opp_heads(
    model: nn.Module,
    feat_t: torch.Tensor,
    sw_mask: np.ndarray,
    sw_target: np.ndarray,
    act_mask: np.ndarray,
    act_target: np.ndarray,
    *,
    temperature: float = 1.0,
) -> dict[str, Any]:
    model.eval()
    res: dict[str, Any] = {'sw_count': int(sw_mask.sum()), 'act_count': int(act_mask.sum()), 'temperature': round(float(temperature), 4)}
    if sw_mask.any():
        idx_sw = torch.from_numpy(np.flatnonzero(sw_mask)).to(feat_t.device)
        yt_sw = torch.from_numpy(sw_target[sw_mask].astype(np.int64)).to(feat_t.device)
        logits_sw = model.opp_switch_head(feat_t[idx_sw]) / float(temperature)
        nll_sw = float(F.cross_entropy(logits_sw, yt_sw).item())
        p_sw = F.softmax(logits_sw, dim=-1)[:, 1].cpu().numpy().astype(np.float64)
        y_np = sw_target[sw_mask].astype(np.int64)
        brier_sw = float(np.mean((p_sw - y_np) ** 2))
        auc_sw = _roc_auc(y_np, p_sw)
        res.update({
            'opp_sw_nll': round(nll_sw, 6),
            'opp_sw_brier': round(brier_sw, 6),
            'opp_sw_auc': round(auc_sw, 6) if auc_sw is not None else None,
            'mean_pred_opp_sw_prob': round(float(p_sw.mean()), 6),
            'pos_rate_opp_sw': round(float(y_np.mean()), 6),
            'opp_sw_pos_count': int(y_np.sum()),
        })
    else:
        res.update({
            'opp_sw_nll': None, 'opp_sw_brier': None, 'opp_sw_auc': None,
            'mean_pred_opp_sw_prob': None, 'pos_rate_opp_sw': None, 'opp_sw_pos_count': 0,
        })

    if act_mask.any():
        idx_a = torch.from_numpy(np.flatnonzero(act_mask)).to(feat_t.device)
        yt_a = torch.from_numpy(act_target[act_mask].astype(np.int64)).to(feat_t.device)
        logits_a = model.opp_action_head(feat_t[idx_a])
        nll_a = float(F.cross_entropy(logits_a, yt_a).item())
        top1_a = float((logits_a.argmax(dim=-1) == yt_a).float().mean().item())
        res.update({
            'opp_act_nll': round(nll_a, 6),
            'opp_act_top1': round(top1_a, 6),
        })
    else:
        res.update({'opp_act_nll': None, 'opp_act_top1': None})
    return res


def fit_opp_switch_temperature(
    model: nn.Module,
    feat_val_t: torch.Tensor,
    sw_mask_val: np.ndarray,
    sw_target_val: np.ndarray,
) -> float:
    """在验证集 opp_switch_head logits 上做一维温度缩放网格 + 细化搜索，最小化 NLL。"""
    if not sw_mask_val.any():
        return 1.0
    model.eval()
    with torch.no_grad():
        idx = torch.from_numpy(np.flatnonzero(sw_mask_val)).to(feat_val_t.device)
        logits = model.opp_switch_head(feat_val_t[idx])
        yt = torch.from_numpy(sw_target_val[sw_mask_val].astype(np.int64)).to(feat_val_t.device)
        best_t = 1.0
        best_nll = float(F.cross_entropy(logits, yt).item())
        for t in np.exp(np.linspace(np.log(0.25), np.log(4.0), 81)):
            nll = float(F.cross_entropy(logits / float(t), yt).item())
            if nll < best_nll:
                best_nll = nll
                best_t = float(t)
    return float(best_t)


def calibrate_opp_heads(
    *,
    checkpoint: str | Path,
    data_dir: str | Path,
    output_dir: str | Path,
    epochs: int = 20,
    batch_size: int = 512,
    lr: float = 1e-3,
    weight_decay: float = 1e-4,
    act_loss_weight: float = 1.0,
    apply_temp_scaling: bool = False,
    seed: int = 42,
    device: str = 'cpu',
) -> dict[str, Any]:
    torch.manual_seed(seed)
    np.random.seed(seed)
    rng = np.random.default_rng(seed)
    dev = torch.device(device)
    t0 = time.perf_counter()

    ckpt_path = Path(checkpoint)
    ckpt_sha = compute_file_sha256(ckpt_path)
    raw_ckpt = torch.load(str(ckpt_path), map_location='cpu', weights_only=False)
    model = load_actor_bundle_v3(ckpt_path, device=dev)
    orig_sd = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    # 严格冻结除 opp_switch_head / opp_action_head 外的全部参数
    trainable_params = []
    trainable_names = []
    for name, param in model.named_parameters():
        if name.startswith(TRAINABLE_PREFIXES):
            param.requires_grad_(True)
            trainable_params.append(param)
            trainable_names.append(name)
        else:
            param.requires_grad_(False)
    assert trainable_names, '未找到任何可训练的对手头参数'
    for name, param in model.named_parameters():
        if not name.startswith(TRAINABLE_PREFIXES) and param.requires_grad:
            raise RuntimeError(f'检测到非对手头参数未冻结: {name}')

    print(f'[OppCal] Extracting frozen GRU features from {data_dir} ...', flush=True)
    cache = extract_frozen_selfplay_features(data_dir, model, device=dev)
    is_val = np.asarray(cache['is_val'], dtype=bool)
    tr_sel = ~is_val
    va_sel = is_val

    tr_data = {k: v[tr_sel] for k, v in cache.items()}
    va_data = {k: v[va_sel] for k, v in cache.items()}
    sw_m_tr, act_m_tr = compute_opp_masks(tr_data)
    sw_m_va, act_m_va = compute_opp_masks(va_data)
    sw_y_tr = tr_data['opp_is_active_switch'].astype(np.int64)
    sw_y_va = va_data['opp_is_active_switch'].astype(np.int64)
    act_y_tr = tr_data['opp_action'].astype(np.int64)
    act_y_va = va_data['opp_action'].astype(np.int64)

    feat_tr = torch.from_numpy(tr_data['feat']).to(dev)
    feat_va = torch.from_numpy(va_data['feat']).to(dev)

    baseline = evaluate_opp_heads(model, feat_va, sw_m_va, sw_y_va, act_m_va, act_y_va)
    print(f'[OppCal BASELINE u200] val={json.dumps(baseline, ensure_ascii=False)}', flush=True)

    opt = torch.optim.AdamW(trainable_params, lr=float(lr), weight_decay=float(weight_decay))
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(1, int(epochs)))

    best_sw_key = (float('inf'), float('-inf'))  # (min nll, max auc)
    best_sw_state = copy.deepcopy(model.opp_switch_head.state_dict())
    best_sw_epoch = 0

    best_act_nll = float('inf')
    best_act_state = copy.deepcopy(model.opp_action_head.state_dict())
    best_act_epoch = 0

    n_tr = len(feat_tr)
    sw_m_tr_t = torch.from_numpy(sw_m_tr).to(dev)
    sw_y_tr_t = torch.from_numpy(sw_y_tr).to(dev)
    act_m_tr_t = torch.from_numpy(act_m_tr).to(dev)
    act_y_tr_t = torch.from_numpy(act_y_tr).to(dev)

    history = []
    for ep in range(1, int(epochs) + 1):
        model.eval()  # 保持冻结主干 eval 确定性
        order = rng.permutation(n_tr)
        ep_sw = ep_act = ep_steps = 0.0
        for st in range(0, n_tr, int(batch_size)):
            idx = torch.from_numpy(order[st : st + int(batch_size)]).to(dev)
            fb = feat_tr[idx]
            sm = sw_m_tr_t[idx]
            am = act_m_tr_t[idx]
            if not (sm.any() or am.any()):
                continue
            loss_sw = F.cross_entropy(model.opp_switch_head(fb[sm]), sw_y_tr_t[idx][sm]) if sm.any() else fb.sum() * 0.0
            loss_act = F.cross_entropy(model.opp_action_head(fb[am]), act_y_tr_t[idx][am]) if am.any() else fb.sum() * 0.0
            loss = loss_sw + float(act_loss_weight) * loss_act
            opt.zero_grad()
            loss.backward()
            opt.step()
            ep_sw += float(loss_sw.item())
            ep_act += float(loss_act.item())
            ep_steps += 1.0
        sched.step()

        m_va = evaluate_opp_heads(model, feat_va, sw_m_va, sw_y_va, act_m_va, act_y_va)
        rec = {
            'epoch': ep,
            'train_sw_nll': round(ep_sw / max(1.0, ep_steps), 6),
            'train_act_nll': round(ep_act / max(1.0, ep_steps), 6),
            'val': m_va,
        }
        history.append(rec)
        print(
            f"[OppCal Ep {ep:02d}/{epochs:02d}] tr_sw={rec['train_sw_nll']:.4f} tr_act={rec['train_act_nll']:.4f} | "
            f"val_sw_nll={m_va['opp_sw_nll']} val_sw_auc={m_va['opp_sw_auc']} val_sw_brier={m_va['opp_sw_brier']} "
            f"pred_sw={m_va['mean_pred_opp_sw_prob']} | val_act_nll={m_va['opp_act_nll']} val_act_top1={m_va['opp_act_top1']}",
            flush=True,
        )

        cur_sw_nll = m_va['opp_sw_nll'] if m_va['opp_sw_nll'] is not None else float('inf')
        cur_sw_auc = m_va['opp_sw_auc'] if m_va['opp_sw_auc'] is not None else float('-inf')
        sw_key = (round(cur_sw_nll, 8), -cur_sw_auc)
        if sw_key < (round(best_sw_key[0], 8), -best_sw_key[1]):
            best_sw_key = (cur_sw_nll, cur_sw_auc)
            best_sw_state = copy.deepcopy(model.opp_switch_head.state_dict())
            best_sw_epoch = ep

        cur_act_nll = m_va['opp_act_nll'] if m_va['opp_act_nll'] is not None else float('inf')
        if cur_act_nll < best_act_nll:
            best_act_nll = cur_act_nll
            best_act_state = copy.deepcopy(model.opp_action_head.state_dict())
            best_act_epoch = ep

    model.opp_switch_head.load_state_dict(best_sw_state)
    model.opp_action_head.load_state_dict(best_act_state)
    best_val_before_ts = evaluate_opp_heads(model, feat_va, sw_m_va, sw_y_va, act_m_va, act_y_va, temperature=1.0)
    temp_t = fit_opp_switch_temperature(model, feat_va, sw_m_va, sw_y_va)
    best_val_after_ts = evaluate_opp_heads(model, feat_va, sw_m_va, sw_y_va, act_m_va, act_y_va, temperature=temp_t)

    if apply_temp_scaling and temp_t > 0.0:
        with torch.no_grad():
            last_lin = model.opp_switch_head[-1]
            if isinstance(last_lin, nn.Linear):
                last_lin.weight.div_(float(temp_t))
                if last_lin.bias is not None:
                    last_lin.bias.div_(float(temp_t))

    # 保存前硬断言：所有被冻结参数与 u200 原始权重 torch.equal 逐比特一致
    cur_sd = {k: v.detach().cpu() for k, v in model.state_dict().items()}
    frozen_checked = 0
    for k, v_cur in cur_sd.items():
        if k.startswith(TRAINABLE_PREFIXES) or k.startswith(('value_head.', 'public_value_head.')):
            continue
        if not torch.equal(v_cur, orig_sd[k]):
            raise RuntimeError(f'冻结参数校验失败（发生漂移）: {k}')
        frozen_checked += 1

    # 保持标准 v4 actor_state_dict 格式（剥离未训练 value_head 与 public_value_head）
    export_sd = {
        k: v.detach().cpu()
        for k, v in model.state_dict().items()
        if not k.startswith(('value_head.', 'public_value_head.'))
    }
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ckpt_out = out_dir / 'actor_opp_cal_best.pt'
    payload = {
        'arch': str(getattr(model, 'arch', raw_ckpt.get('arch', 'v4'))),
        'obs_version': str(getattr(model, 'obs_version', raw_ckpt.get('obs_version', 'b99'))),
        'schema_hash': str(getattr(model, 'schema_hash', B99_SCHEMA_HASH)),
        'mechanism_vocab_hash': str(getattr(model, 'mechanism_vocab_hash', MECHANISM_VOCAB_HASH)),
        'base_checkpoint_sha256': ckpt_sha,
        'actor_state_dict': export_sd,
        'config': dict(raw_ckpt.get('config', getattr(model, 'config', {}))),
    }
    _atomic_torch_save(ckpt_out, payload)

    # 重载自检
    reloaded = load_actor_bundle_v3(ckpt_out, device='cpu')
    for k, v_rel in reloaded.state_dict().items():
        if k.startswith(('value_head.', 'public_value_head.')):
            continue
        if not torch.equal(v_rel.detach().cpu(), export_sd[k]):
            raise RuntimeError(f'重载校验失败: {k}')

    metrics = {
        'checkpoint': str(ckpt_path),
        'checkpoint_sha256': ckpt_sha,
        'output_checkpoint': str(ckpt_out),
        'output_sha256': compute_file_sha256(ckpt_out),
        'data_dir': str(data_dir),
        'trainable_params': trainable_names,
        'frozen_tensors_verified': frozen_checked,
        'train_games': len(set(int(x) for x in tr_data['game_id'].tolist())),
        'val_games': len(set(int(x) for x in va_data['game_id'].tolist())),
        'train_sw_steps': int(sw_m_tr.sum()),
        'val_sw_steps': int(sw_m_va.sum()),
        'train_act_steps': int(act_m_tr.sum()),
        'val_act_steps': int(act_m_va.sum()),
        'u200_baseline': baseline,
        'best_sw_epoch': best_sw_epoch,
        'best_act_epoch': best_act_epoch,
        'best_val': best_val_before_ts,
        'temp_scaling_check': {
            'fitted_temperature': round(temp_t, 5),
            'applied_to_checkpoint': bool(apply_temp_scaling),
            'after_temp_scaling': best_val_after_ts,
        },
        'history': history,
        'elapsed_s': round(time.perf_counter() - t0, 1),
    }
    _atomic_write_json(out_dir / 'metrics_opp_cal.json', metrics)
    print(f'[OppCal SAVED] {ckpt_out} (frozen_ok={frozen_checked}, elapsed={metrics["elapsed_s"]}s)', flush=True)
    return metrics


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Batch 108a Track A: 冻结主干校准对手头')
    p.add_argument('--checkpoint', type=str, default=str(D2_DIR / 'checkpoints' / 'v4_b99_u200.pt'))
    p.add_argument('--data-dir', type=str, required=True)
    p.add_argument('--output-dir', type=str, required=True)
    p.add_argument('--epochs', type=int, default=20)
    p.add_argument('--batch-size', type=int, default=512)
    p.add_argument('--lr', type=float, default=1e-3)
    p.add_argument('--weight-decay', type=float, default=1e-4)
    p.add_argument('--act-loss-weight', type=float, default=1.0)
    p.add_argument('--apply-temp-scaling', action='store_true', default=False)
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--device', type=str, default='cpu')
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    calibrate_opp_heads(
        checkpoint=args.checkpoint,
        data_dir=args.data_dir,
        output_dir=args.output_dir,
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        weight_decay=args.weight_decay,
        act_loss_weight=args.act_loss_weight,
        apply_temp_scaling=args.apply_temp_scaling,
        seed=args.seed,
        device=args.device,
    )


if __name__ == '__main__':
    main()
