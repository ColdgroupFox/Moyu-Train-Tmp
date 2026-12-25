"""Batch 107b: u200 + B98 default 双边镜像搜索自博弈轨迹采集器（零泄露、原子分片、断点续采）。"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import json
import math
import os
from pathlib import Path
import random
import sys
import time
from typing import Any

D2_DIR = Path(__file__).resolve().parent.parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import numpy as np
import torch

from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.mechanisms99 import B99_SCHEMA_HASH, MECHANISM_VOCAB_HASH
from ai_v3.model_v3 import load_actor_bundle_v3
from ai_v3.obs_v3 import ACTION_DIM
from ai_v3.search_v3 import SearchAgentV3, evaluate_state_v3

SELFPLAY_SCHEMA_VERSION = 'v4_selfplay_b99_1'
OBS_VERSION = 'b99'
FORBIDDEN_EVAL_SEED_MIN = 700000

_WORKER_STATE: dict[str, Any] = {}


def obs_field_dtype(key: str):
    if key.endswith('_ids'):
        return np.int64
    if key.endswith('_known') or key.endswith('_applicable'):
        return np.bool_
    return np.float32


def compute_file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def validate_seed_range(seed_start: int, seed_step: int, num_games: int) -> None:
    if num_games <= 0:
        raise ValueError(f'num_games 必须为正整数: {num_games}')
    if seed_step == 0:
        raise ValueError('seed_step 不能为 0')
    seeds = [int(seed_start) + i * int(seed_step) for i in range(int(num_games))]
    bad = [s for s in seeds if s >= FORBIDDEN_EVAL_SEED_MIN]
    if bad:
        raise ValueError(
            f'采集种子禁止进入盲测保留区 (>= {FORBIDDEN_EVAL_SEED_MIN})，检测到非法种子: {bad[:5]}'
        )
    if any(s < 0 for s in seeds):
        raise ValueError('采集种子必须为非负整数')


def build_val_game_ids(num_games: int, val_ratio: float, split_seed: int) -> set[int]:
    if not (0.0 <= float(val_ratio) < 1.0):
        raise ValueError(f'val_ratio 必须位于 [0, 1): {val_ratio}')
    if val_ratio <= 0.0 or num_games < 2:
        return set()
    ids = list(range(int(num_games)))
    random.Random(int(split_seed)).shuffle(ids)
    n_val = max(1, min(num_games - 1, int(round(num_games * float(val_ratio)))))
    return set(ids[:n_val])


def _outcome_for_side(winner: int, side: int) -> float:
    if winner == side:
        return 1.0
    if winner == -1:
        return 0.5
    if winner == (1 - side):
        return 0.0
    raise ValueError(f'非法 winner={winner}')


def _make_b98_default_agent(model, seed: int, time_budget_ms: float) -> SearchAgentV3:
    ag = SearchAgentV3(
        model,
        device='cpu',
        depth=1,
        num_worlds=3,
        top_k_me=5,
        top_k_opp_moves=3,
        top_k_opp_switches=2,
        solver='regret',
        time_budget_ms=float(time_budget_ms),
        value_nn_weight=0.0,
        public_value_weight=0.0,
        cover_moves=True,
        development='routes',
        obs_version=OBS_VERSION,
        policy_prior_weight=0.0,
        smart_switch_candidates=False,
        opp_prior_smooth=False,
        opp_style_adapt=False,
        pp_tactics=False,
        selective_ply2=False,
        seed=int(seed),
    )
    ag.reset()
    return ag


def _normalize_policy_probs(raw_probs, mask_bool: np.ndarray, chosen_action: int) -> np.ndarray:
    probs = np.zeros((ACTION_DIM,), dtype=np.float32)
    if raw_probs is not None and len(raw_probs) == ACTION_DIM:
        arr = np.asarray(raw_probs, dtype=np.float64)
        arr = np.where(np.isfinite(arr) & (arr > 0.0) & mask_bool, arr, 0.0)
        s = float(arr.sum())
        if s > 0.0:
            probs = (arr / s).astype(np.float32)
            # 再归一化一次保证 float32 和接近 1.0
            s32 = float(probs.sum())
            if s32 > 0.0:
                probs /= s32
            return probs
    if 0 <= chosen_action < ACTION_DIM and bool(mask_bool[chosen_action]):
        probs[chosen_action] = 1.0
        return probs
    legal_idxs = np.flatnonzero(mask_bool)
    if len(legal_idxs) == 0:
        raise ValueError('legal mask 全为 False，无法构造合法软分布')
    probs[int(legal_idxs[0])] = 1.0
    return probs


def _policy_entropy(probs: np.ndarray) -> float:
    p = probs[probs > 1e-12]
    if len(p) == 0:
        return 0.0
    return float(-np.sum(p * np.log(p)))


def _atomic_savez(path: Path, arrays: dict[str, np.ndarray]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + '.tmp')
    try:
        with open(tmp_path, 'wb') as f:
            np.savez_compressed(f, **arrays)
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


def collect_one_game(
    model,
    game_id: int,
    g_seed: int,
    *,
    is_val: bool,
    max_turns: int = 100,
    time_budget_ms: float = 1000.0,
) -> dict[str, Any]:
    """执行单局双边镜像 B98 默认搜索自博弈，返回按 (side, step_idx) 连续排列的双视角轨迹。"""
    if int(g_seed) >= FORBIDDEN_EVAL_SEED_MIN:
        raise ValueError(f'禁止使用盲测保留区种子: {g_seed}')
    env = LadderBattleEnvV3(
        mode='meta_teams',
        max_turns=int(max_turns),
        use_pbrs=False,
        record_log=False,
        obs_version=OBS_VERSION,
        seed=int(g_seed),
    )
    pubs, _, masks = env.reset(seed=int(g_seed))
    agents = (
        _make_b98_default_agent(model, int(g_seed) + 777, time_budget_ms),
        _make_b98_default_agent(model, int(g_seed) + 1555, time_budget_ms),
    )
    side_recs: list[list[dict[str, Any]]] = [[], []]
    done = False
    info: dict[str, Any] = {'winner': -1, 'turn': 0}
    step_idx = 0
    sim_errs = 0
    budget_aborts = 0

    while not done:
        g = env.game
        turn_idx = int(g.turn)
        pending = env.pending_sides()
        legal_both = (env.legal_commands(0), env.legal_commands(1))
        has_sk = (
            any(c.startswith('m') for c in legal_both[0]),
            any(c.startswith('m') for c in legal_both[1]),
        )
        has_sw = (
            any(c.startswith('s') for c in legal_both[0]),
            any(c.startswith('s') for c in legal_both[1]),
        )
        acts = [
            agents[0].select_action(g, 0, env.tracker, legal_both[0], deterministic=True),
            agents[1].select_action(g, 1, env.tracker, legal_both[1], deterministic=True),
        ]
        s_infos = (agents[0].last_search_info, agents[1].last_search_info)
        sim_errs += int(s_infos[0].get('sim_errs', 0)) + int(s_infos[1].get('sim_errs', 0))
        budget_aborts += int(bool(s_infos[0].get('budget_aborted', s_infos[0].get('timed_out'))))
        budget_aborts += int(bool(s_infos[1].get('budget_aborted', s_infos[1].get('timed_out'))))

        for side in (0, 1):
            opp = 1 - side
            a_me = int(acts[side])
            a_opp = int(acts[opp])
            si = s_infos[side]
            mk = np.asarray(masks[side], dtype=np.bool_)
            probs = _normalize_policy_probs(si.get('search_policy_probs'), mk, a_me)
            rv_raw = si.get('search_root_value')
            if rv_raw is not None and math.isfinite(float(rv_raw)):
                root_val = float(rv_raw)
            else:
                root_val = float(evaluate_state_v3(g, side))

            is_rep = bool(side in pending)
            is_wait = bool(pending and side not in pending)
            can_sw = bool((not pending) and has_sk[side] and has_sw[side])
            is_act_sw = bool((not pending) and (not is_rep) and (4 <= a_me < 10))

            opp_is_rep = bool(opp in pending)
            opp_can_sw = bool((not pending) and has_sk[opp] and has_sw[opp])
            opp_is_act_sw = bool((not pending) and (not opp_is_rep) and (4 <= a_opp < 10))
            sup = bool((not is_wait) and (int(si.get('sim_errs', 0)) == 0))

            side_recs[side].append({
                'obs': pubs[side],
                'mask': mk,
                'search_action': a_me,
                'search_policy_probs': probs,
                'search_root_value': root_val,
                'is_active_switch': is_act_sw,
                'is_replacement': is_rep,
                'can_switch': can_sw,
                'opp_action': a_opp,
                'opp_is_active_switch': opp_is_act_sw,
                'opp_is_replacement': opp_is_rep,
                'opp_can_switch': opp_can_sw,
                'supervise_mask': sup,
                'turn_idx': turn_idx,
                'step_idx': step_idx,
            })

        pubs, _, masks, _, done, info = env.step(acts[0], acts[1])
        step_idx += 1

    winner = int(info['winner'])
    total_turns = int(info['turn'])
    records: list[dict[str, Any]] = []
    for side in (0, 1):
        out_val = _outcome_for_side(winner, side)
        ep_id = int(game_id) * 2 + side
        for rec in side_recs[side]:
            rec['outcome'] = out_val
            rec['game_id'] = int(game_id)
            rec['episode_id'] = ep_id
            rec['seed'] = int(g_seed)
            rec['side'] = int(side)
            rec['total_turns'] = total_turns
            rec['is_val'] = bool(is_val)
            records.append(rec)

    return {
        'game_id': int(game_id),
        'seed': int(g_seed),
        'is_val': bool(is_val),
        'winner': winner,
        'total_turns': total_turns,
        'sim_errs': int(sim_errs),
        'budget_aborts': int(budget_aborts),
        'records': records,
    }


def _pack_shard_arrays(
    games: list[dict[str, Any]],
    *,
    shard_idx: int,
    checkpoint_path: str,
    checkpoint_sha256: str,
) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    games_sorted = sorted(games, key=lambda g: g['game_id'])
    records = [r for g in games_sorted for r in g['records']]
    if not records:
        raise ValueError(f'shard_{shard_idx:03d} 没有任何有效步')

    obs_keys = sorted(records[0]['obs'].keys())
    arrays: dict[str, np.ndarray] = {}
    for k in obs_keys:
        dt = obs_field_dtype(k)
        arrays[k] = np.stack([np.asarray(r['obs'][k], dtype=dt) for r in records], axis=0).astype(dt, copy=False)

    arrays['mask'] = np.stack([r['mask'] for r in records], axis=0).astype(np.bool_, copy=False)
    arrays['search_action'] = np.asarray([r['search_action'] for r in records], dtype=np.int64)
    arrays['search_policy_probs'] = np.stack([r['search_policy_probs'] for r in records], axis=0).astype(np.float32, copy=False)
    arrays['search_root_value'] = np.asarray([r['search_root_value'] for r in records], dtype=np.float32)
    arrays['is_active_switch'] = np.asarray([r['is_active_switch'] for r in records], dtype=np.bool_)
    arrays['is_replacement'] = np.asarray([r['is_replacement'] for r in records], dtype=np.bool_)
    arrays['can_switch'] = np.asarray([r['can_switch'] for r in records], dtype=np.bool_)
    arrays['opp_action'] = np.asarray([r['opp_action'] for r in records], dtype=np.int64)
    arrays['opp_is_active_switch'] = np.asarray([r['opp_is_active_switch'] for r in records], dtype=np.bool_)
    arrays['opp_is_replacement'] = np.asarray([r['opp_is_replacement'] for r in records], dtype=np.bool_)
    arrays['opp_can_switch'] = np.asarray([r['opp_can_switch'] for r in records], dtype=np.bool_)
    arrays['supervise_mask'] = np.asarray([r['supervise_mask'] for r in records], dtype=np.bool_)
    arrays['outcome'] = np.asarray([r['outcome'] for r in records], dtype=np.float32)
    arrays['game_id'] = np.asarray([r['game_id'] for r in records], dtype=np.int64)
    arrays['episode_id'] = np.asarray([r['episode_id'] for r in records], dtype=np.int64)
    arrays['seed'] = np.asarray([r['seed'] for r in records], dtype=np.int64)
    arrays['side'] = np.asarray([r['side'] for r in records], dtype=np.int8)
    arrays['turn_idx'] = np.asarray([r['turn_idx'] for r in records], dtype=np.int16)
    arrays['total_turns'] = np.asarray([r['total_turns'] for r in records], dtype=np.int16)
    arrays['is_val'] = np.asarray([r['is_val'] for r in records], dtype=np.bool_)

    ent_vals = [_policy_entropy(p) for p, sup in zip(arrays['search_policy_probs'], arrays['supervise_mask']) if sup]
    meta = _compute_shard_meta(
        arrays,
        shard_idx=shard_idx,
        game_ids=[int(g['game_id']) for g in games_sorted],
        seeds=[int(g['seed']) for g in games_sorted],
        turns_sum=int(sum(g['total_turns'] for g in games_sorted)),
        sim_errs=int(sum(g['sim_errs'] for g in games_sorted)),
        budget_aborts=int(sum(g['budget_aborts'] for g in games_sorted)),
        entropy_sum=float(sum(ent_vals)),
        entropy_cnt=len(ent_vals),
        checkpoint_path=checkpoint_path,
        checkpoint_sha256=checkpoint_sha256,
    )
    arrays['meta_json'] = np.array(json.dumps(meta, ensure_ascii=False))
    return arrays, meta


def _compute_shard_meta(
    arrays: dict[str, np.ndarray],
    *,
    shard_idx: int,
    game_ids: list[int],
    seeds: list[int],
    turns_sum: int,
    sim_errs: int,
    budget_aborts: int,
    entropy_sum: float,
    entropy_cnt: int,
    checkpoint_path: str,
    checkpoint_sha256: str,
) -> dict[str, Any]:
    is_val = arrays['is_val']
    can_sw = arrays['can_switch']
    act_sw = arrays['is_active_switch']
    opp_can = arrays['opp_can_switch']
    opp_sw = arrays['opp_is_active_switch']

    def _split_stats(sel: np.ndarray) -> dict[str, Any]:
        gids = sorted(set(int(x) for x in arrays['game_id'][sel].tolist()))
        return {
            'game_ids': gids,
            'games': len(gids),
            'steps': int(sel.sum()),
            'active_switch_num': int((act_sw & sel).sum()),
            'free_switch_den': int((can_sw & sel).sum()),
            'opp_active_switch_num': int((opp_sw & sel).sum()),
            'opp_can_switch_den': int((opp_can & sel).sum()),
        }

    return {
        'schema_version': SELFPLAY_SCHEMA_VERSION,
        'obs_version': OBS_VERSION,
        'schema_hash': B99_SCHEMA_HASH,
        'mechanism_vocab_hash': MECHANISM_VOCAB_HASH,
        'shard_index': int(shard_idx),
        'game_ids': game_ids,
        'seeds': seeds,
        'games': len(game_ids),
        'steps': int(len(arrays['game_id'])),
        'turns_sum': int(turns_sum),
        'active_switch_num': int(act_sw.sum()),
        'free_switch_den': int(can_sw.sum()),
        'opp_active_switch_num': int(opp_sw.sum()),
        'opp_can_switch_den': int(opp_can.sum()),
        'entropy_sum': float(entropy_sum),
        'entropy_cnt': int(entropy_cnt),
        'sim_errs': int(sim_errs),
        'budget_aborts': int(budget_aborts),
        'checkpoint': str(checkpoint_path),
        'checkpoint_sha256': str(checkpoint_sha256),
        'splits': {
            'train': _split_stats(~is_val),
            'val': _split_stats(is_val),
        },
    }


def _validate_existing_shard(
    path: Path,
    expected_shard_idx: int,
    expected_game_ids: list[int],
    expected_ckpt_sha: str,
) -> dict[str, Any] | None:
    if not path.is_file() or path.stat().st_size == 0:
        return None
    try:
        with np.load(path, allow_pickle=False) as z:
            if 'meta_json' not in z.files:
                return None
            meta = json.loads(str(z['meta_json']))
        if meta.get('schema_version') != SELFPLAY_SCHEMA_VERSION:
            return None
        if meta.get('obs_version') != OBS_VERSION:
            return None
        if meta.get('schema_hash') != B99_SCHEMA_HASH:
            return None
        if int(meta.get('shard_index', -1)) != int(expected_shard_idx):
            return None
        if list(meta.get('game_ids', [])) != list(expected_game_ids):
            return None
        if str(meta.get('checkpoint_sha256', '')) != str(expected_ckpt_sha):
            return None
        return meta
    except Exception:
        return None


def _init_worker(ckpt_path: str, max_turns: int, time_budget_ms: float) -> None:
    torch.set_num_threads(1)
    d2 = str(Path(__file__).resolve().parent.parent)
    if d2 not in sys.path:
        sys.path.insert(0, d2)
    _WORKER_STATE['model'] = load_actor_bundle_v3(ckpt_path, device='cpu')
    _WORKER_STATE['max_turns'] = int(max_turns)
    _WORKER_STATE['time_budget_ms'] = float(time_budget_ms)


def _run_game_worker(task: tuple[int, int, bool]) -> dict[str, Any]:
    game_id, g_seed, is_val = task
    return collect_one_game(
        _WORKER_STATE['model'],
        game_id,
        g_seed,
        is_val=is_val,
        max_turns=_WORKER_STATE['max_turns'],
        time_budget_ms=_WORKER_STATE['time_budget_ms'],
    )


def collect_dataset(
    *,
    checkpoint: str | Path,
    output_dir: str | Path,
    num_games: int = 100,
    shard_size: int = 100,
    seed_start: int = 300000,
    seed_step: int = 1,
    max_turns: int = 100,
    time_budget_ms: float = 1000.0,
    workers: int = 4,
    val_ratio: float = 0.10,
    split_seed: int = 42,
    resume: bool = False,
) -> dict[str, Any]:
    validate_seed_range(seed_start, seed_step, num_games)
    if shard_size <= 0:
        raise ValueError(f'shard_size 必须为正整数: {shard_size}')
    ckpt_path = Path(checkpoint)
    if not ckpt_path.is_file():
        raise FileNotFoundError(f'权重文件不存在: {ckpt_path}')
    ckpt_sha = compute_file_sha256(ckpt_path)

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    val_gids = build_val_game_ids(num_games, val_ratio, split_seed)
    all_tasks = [
        (gid, int(seed_start) + gid * int(seed_step), gid in val_gids)
        for gid in range(int(num_games))
    ]
    shard_chunks = [all_tasks[i : i + int(shard_size)] for i in range(0, len(all_tasks), int(shard_size))]

    t0 = time.perf_counter()
    shard_metas: list[dict[str, Any]] = []
    shard_entries: list[dict[str, Any]] = []
    executor = None
    try:
        for shard_idx, chunk in enumerate(shard_chunks):
            shard_path = out_dir / f'shard_{shard_idx:03d}.npz'
            expected_gids = [t[0] for t in chunk]
            if resume:
                existing = _validate_existing_shard(shard_path, shard_idx, expected_gids, ckpt_sha)
                if existing is not None:
                    shard_metas.append(existing)
                    shard_entries.append({
                        'file': shard_path.name,
                        'shard_index': shard_idx,
                        'bytes': int(shard_path.stat().st_size),
                        'games': existing['games'],
                        'steps': existing['steps'],
                        'sim_errs': existing['sim_errs'],
                        'resumed': True,
                    })
                    print(f'[RESUME] skipped {shard_path.name} ({existing["games"]}g, {existing["steps"]} steps)', flush=True)
                    continue

            if int(workers) <= 1 or len(chunk) <= 1:
                if 'model' not in _WORKER_STATE or _WORKER_STATE.get('ckpt_sha') != ckpt_sha:
                    torch.set_num_threads(1)
                    _WORKER_STATE['model'] = load_actor_bundle_v3(str(ckpt_path), device='cpu')
                    _WORKER_STATE['ckpt_sha'] = ckpt_sha
                games = [
                    collect_one_game(
                        _WORKER_STATE['model'], gid, g_seed,
                        is_val=is_v, max_turns=max_turns, time_budget_ms=time_budget_ms,
                    )
                    for gid, g_seed, is_v in chunk
                ]
            else:
                if executor is None:
                    executor = ProcessPoolExecutor(
                        max_workers=int(workers),
                        initializer=_init_worker,
                        initargs=(str(ckpt_path), int(max_turns), float(time_budget_ms)),
                    )
                futs = [executor.submit(_run_game_worker, t) for t in chunk]
                games = [f.result() for f in as_completed(futs)]

            arrays, meta = _pack_shard_arrays(
                games, shard_idx=shard_idx,
                checkpoint_path=str(ckpt_path), checkpoint_sha256=ckpt_sha,
            )
            _atomic_savez(shard_path, arrays)
            size_b = int(shard_path.stat().st_size)
            shard_metas.append(meta)
            shard_entries.append({
                'file': shard_path.name,
                'shard_index': shard_idx,
                'bytes': size_b,
                'games': meta['games'],
                'steps': meta['steps'],
                'sim_errs': meta['sim_errs'],
                'resumed': False,
            })
            print(
                f'[SAVED] {shard_path.name}: games={meta["games"]} steps={meta["steps"]} '
                f'bytes={size_b} sim_errs={meta["sim_errs"]}',
                flush=True,
            )
    finally:
        if executor is not None:
            executor.shutdown(wait=True)

    total_games = sum(m['games'] for m in shard_metas)
    total_steps = sum(m['steps'] for m in shard_metas)
    turns_sum = sum(m['turns_sum'] for m in shard_metas)
    act_sw = sum(m['active_switch_num'] for m in shard_metas)
    free_sw = sum(m['free_switch_den'] for m in shard_metas)
    opp_sw = sum(m['opp_active_switch_num'] for m in shard_metas)
    opp_can = sum(m['opp_can_switch_den'] for m in shard_metas)
    ent_sum = sum(m['entropy_sum'] for m in shard_metas)
    ent_cnt = sum(m['entropy_cnt'] for m in shard_metas)
    sim_errs = sum(m['sim_errs'] for m in shard_metas)
    budget_aborts = sum(m['budget_aborts'] for m in shard_metas)
    total_bytes = sum(e['bytes'] for e in shard_entries)

    tr_gids: set[int] = set()
    va_gids: set[int] = set()
    tr_steps = va_steps = tr_act = tr_free = tr_opp_act = tr_opp_free = 0
    va_act = va_free = va_opp_act = va_opp_free = 0
    for m in shard_metas:
        sp = m['splits']
        tr_gids.update(sp['train']['game_ids'])
        va_gids.update(sp['val']['game_ids'])
        tr_steps += sp['train']['steps']
        tr_act += sp['train']['active_switch_num']
        tr_free += sp['train']['free_switch_den']
        tr_opp_act += sp['train']['opp_active_switch_num']
        tr_opp_free += sp['train']['opp_can_switch_den']
        va_steps += sp['val']['steps']
        va_act += sp['val']['active_switch_num']
        va_free += sp['val']['free_switch_den']
        va_opp_act += sp['val']['opp_active_switch_num']
        va_opp_free += sp['val']['opp_can_switch_den']

    overlap = len(tr_gids & va_gids)
    avg_bytes_per_game = float(total_bytes) / max(1, total_games)
    manifest = {
        'schema_version': SELFPLAY_SCHEMA_VERSION,
        'obs_version': OBS_VERSION,
        'schema_hash': B99_SCHEMA_HASH,
        'mechanism_vocab_hash': MECHANISM_VOCAB_HASH,
        'checkpoint': str(ckpt_path),
        'checkpoint_sha256': ckpt_sha,
        'seed_start': int(seed_start),
        'seed_step': int(seed_step),
        'num_games': int(num_games),
        'shard_size': int(shard_size),
        'max_turns': int(max_turns),
        'time_budget_ms': float(time_budget_ms),
        'val_ratio': float(val_ratio),
        'split_seed': int(split_seed),
        'total_games': int(total_games),
        'total_steps': int(total_steps),
        'avg_turns_per_game': round(float(turns_sum) / max(1, total_games), 2),
        'active_switch_num': int(act_sw),
        'free_switch_den': int(free_sw),
        'active_switch_rate': round(float(act_sw) / max(1, free_sw), 4),
        'opp_active_switch_num': int(opp_sw),
        'opp_can_switch_den': int(opp_can),
        'opp_active_switch_rate': round(float(opp_sw) / max(1, opp_can), 4),
        'avg_policy_entropy': round(float(ent_sum) / max(1, ent_cnt), 4),
        'sim_errs': int(sim_errs),
        'budget_aborts': int(budget_aborts),
        'total_disk_bytes': int(total_bytes),
        'avg_bytes_per_game': round(avg_bytes_per_game, 1),
        'estimated_800g_mib': round(avg_bytes_per_game * 800.0 / (1024.0 * 1024.0), 2),
        'elapsed_s': round(time.perf_counter() - t0, 1),
        'splits': {
            'train': {
                'games': len(tr_gids),
                'steps': int(tr_steps),
                'active_switch_num': int(tr_act),
                'free_switch_den': int(tr_free),
                'active_switch_rate': round(float(tr_act) / max(1, tr_free), 4),
                'opp_active_switch_num': int(tr_opp_act),
                'opp_can_switch_den': int(tr_opp_free),
                'opp_active_switch_rate': round(float(tr_opp_act) / max(1, tr_opp_free), 4),
            },
            'val': {
                'games': len(va_gids),
                'steps': int(va_steps),
                'active_switch_num': int(va_act),
                'free_switch_den': int(va_free),
                'active_switch_rate': round(float(va_act) / max(1, va_free), 4),
                'opp_active_switch_num': int(va_opp_act),
                'opp_can_switch_den': int(va_opp_free),
                'opp_active_switch_rate': round(float(va_opp_act) / max(1, va_opp_free), 4),
            },
            'train_val_game_id_overlap': int(overlap),
        },
        'shards': shard_entries,
    }
    _atomic_write_json(out_dir / 'manifest.json', manifest)
    return manifest


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Batch 107b: u200 + B98 default 双边搜索自博弈轨迹采集器')
    p.add_argument('--checkpoint', type=str, default=str(D2_DIR / 'checkpoints' / 'v4_b99_u200.pt'))
    p.add_argument('--output-dir', type=str, required=True)
    p.add_argument('--num-games', type=int, default=100)
    p.add_argument('--shard-size', type=int, default=100)
    p.add_argument('--seed-start', type=int, default=300000)
    p.add_argument('--seed-step', type=int, default=1)
    p.add_argument('--max-turns', type=int, default=100)
    p.add_argument('--time-budget-ms', type=float, default=1000.0)
    p.add_argument('--workers', type=int, default=4)
    p.add_argument('--val-ratio', type=float, default=0.10)
    p.add_argument('--split-seed', type=int, default=42)
    p.add_argument('--resume', action='store_true', default=False)
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    manifest = collect_dataset(
        checkpoint=args.checkpoint,
        output_dir=args.output_dir,
        num_games=args.num_games,
        shard_size=args.shard_size,
        seed_start=args.seed_start,
        seed_step=args.seed_step,
        max_turns=args.max_turns,
        time_budget_ms=args.time_budget_ms,
        workers=args.workers,
        val_ratio=args.val_ratio,
        split_seed=args.split_seed,
        resume=args.resume,
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
