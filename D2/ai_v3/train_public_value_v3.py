"""Batch 94: 纯公开胜负价值数据采集（双视角、分片可续跑）、冻结训练、离线校准与同根四档复算。"""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
import copy
import json
import math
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
import torch.nn as nn

from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import build_model_v3, collate_public_obs_v3, load_actor_bundle_v3
from ai_v3.obs_v3 import extract_public_obs_v3
from ai_v3.public_value_v3 import (
    PUBLIC_OBS_VERSION,
    PUBLIC_VALUE_LEAF_SCALE,
    PublicValueHeadV3,
    compute_actor_state_sha256,
    compute_file_sha256,
    load_public_value_head,
    public_obs_version_for,
    save_public_value_head,
)
from ai_v3.search_v3 import SearchAgentV3, evaluate_state_v3, solve_simultaneous_game

EXPECTED_RUN_G_SHA256 = 'a9f8ac90301e0bc597355e133ee37f674134acecd17c8611f1705ca04a1fe92a'
EXPECTED_U480_SHA256 = '6e618ef5c20bd3229317f46865b4f2699a50af491b2e6781a2ec21ba01d4145e'

_COLLECT_STATE: dict = {}


def build_batch94_seed_plan(
    *,
    raw_seed_groups: int = 192,
    raw_train: int = 144,
    raw_val: int = 24,
    raw_holdout: int = 24,
    search_seed_groups: int = 48,
    search_train: int = 32,
    search_val: int = 8,
    search_holdout: int = 8,
    eval_seed_groups: int = 64,
    speed_seed_groups: int = 8,
    split_seed: int = 42,
) -> dict[str, Any]:
    """生成并校验与已知旧训练/考场严格零交集的 Batch 94 种子分组方案。"""
    assert raw_train + raw_val + raw_holdout == raw_seed_groups
    assert search_train + search_val + search_holdout == search_seed_groups

    raw_seeds = [400000 + i * 37 for i in range(raw_seed_groups)]
    search_seeds = [500000 + i * 37 for i in range(search_seed_groups)]
    eval_seeds = [300000 + i * 37 for i in range(eval_seed_groups)]
    speed_seeds = [600000 + i * 37 for i in range(speed_seed_groups)]

    # 已知旧种子集合（Batch 91/92/93 训练与考场）
    old_eval_1 = {10000 + i * 37 for i in range(128)}
    old_eval_2 = {200000 + i * 37 for i in range(128)}
    old_gen_r1 = {50000 + i * 41 for i in range(200)}
    old_all = old_eval_1 | old_eval_2 | old_gen_r1

    sets = {
        'raw': set(raw_seeds),
        'search': set(search_seeds),
        'eval': set(eval_seeds),
        'speed': set(speed_seeds),
        'old': old_all,
    }
    names = list(sets.keys())
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            inter = sets[names[i]] & sets[names[j]]
            if inter:
                raise ValueError(f'种子集合重叠 {names[i]} & {names[j]}: {sorted(inter)[:5]}')

    rng = random.Random(split_seed)
    raw_shuf = list(raw_seeds)
    rng.shuffle(raw_shuf)
    srch_shuf = list(search_seeds)
    rng.shuffle(srch_shuf)

    seed_to_split: dict[str, str] = {}
    for s in raw_shuf[:raw_train]:
        seed_to_split[str(s)] = 'train'
    for s in raw_shuf[raw_train : raw_train + raw_val]:
        seed_to_split[str(s)] = 'val'
    for s in raw_shuf[raw_train + raw_val :]:
        seed_to_split[str(s)] = 'holdout'

    for s in srch_shuf[:search_train]:
        seed_to_split[str(s)] = 'train'
    for s in srch_shuf[search_train : search_train + search_val]:
        seed_to_split[str(s)] = 'val'
    for s in srch_shuf[search_train + search_val :]:
        seed_to_split[str(s)] = 'holdout'

    return {
        'split_seed': split_seed,
        'raw_seeds': raw_seeds,
        'search_seeds': search_seeds,
        'eval_seeds': eval_seeds,
        'speed_seeds': speed_seeds,
        'seed_to_split': seed_to_split,
        'counts': {
            'raw_seed_groups': raw_seed_groups,
            'raw_splits': {'train': raw_train, 'val': raw_val, 'holdout': raw_holdout},
            'search_seed_groups': search_seed_groups,
            'search_splits': {'train': search_train, 'val': search_val, 'holdout': search_holdout},
            'total_value_seed_groups': raw_seed_groups + search_seed_groups,
            'total_value_games': 2 * (raw_seed_groups + search_seed_groups),
            'eval_seed_groups': eval_seed_groups,
            'eval_games_per_tier': 2 * eval_seed_groups,
            'speed_seed_groups': speed_seed_groups,
            'zero_overlap_verified': True,
        },
    }


def compute_view_step_weights(n_steps: int, view_weight: float = 0.5) -> np.ndarray:
    """每个实际对局总权重为 1.0，双视角各占 0.5，视角内按有效步均分。"""
    if n_steps <= 0:
        raise ValueError(f'n_steps 必须为正整数: {n_steps}')
    return np.full((n_steps,), float(view_weight) / float(n_steps), dtype=np.float32)


def _label_for_viewer(winner: int, viewer_side: int) -> float:
    if winner == viewer_side:
        return 1.0
    if winner == -1:
        return 0.5
    if winner == (1 - viewer_side):
        return 0.0
    raise ValueError(f'非法 winner={winner}')


def _term_reason_from_game(game, winner: int) -> str:
    if game.outcome in (0, 1):
        return 'natural_ko'
    if game.outcome == 'draw':
        return 'natural_draw'
    if winner in (0, 1):
        return 'max_turns_adjudication'
    return 'max_turns_draw'


def _init_collect_worker(cfg: dict):
    torch.set_num_threads(1)
    d2_dir = str(Path(__file__).resolve().parent.parent)
    if d2_dir not in sys.path:
        sys.path.insert(0, d2_dir)
    _COLLECT_STATE['cfg'] = cfg
    _COLLECT_STATE['run_g'] = load_actor_bundle_v3(cfg['run_g_path'], device='cpu')
    _COLLECT_STATE['u480'] = load_actor_bundle_v3(cfg['u480_path'], device='cpu')


@torch.no_grad()
def _collect_one_game(task: tuple[str, int, int, str]) -> dict[str, Any]:
    """运行单局并独立提取双视角公开 GRU 特征（绝对丢弃 priv，绝不翻面构造）。"""
    source, g_seed, run_g_side, split_name = task
    u480_side = 1 - run_g_side
    cfg = _COLLECT_STATE['cfg']
    run_g = _COLLECT_STATE['run_g']
    u480 = _COLLECT_STATE['u480']

    env = LadderBattleEnvV3(mode='meta_teams', max_turns=cfg['max_turns'], use_pbrs=False, seed=g_seed)
    # 边界立刻丢弃 priv，绝不缓存、绝不传入新头
    env.reset(seed=g_seed)
    team0_sig = '|'.join(p.name for p in env.game.spec[0])
    team1_sig = '|'.join(p.name for p in env.game.spec[1])

    # 各自策略控制
    if source == 'search':
        ag_g = SearchAgentV3(
            run_g, device='cpu', depth=1, num_worlds=3,
            top_k_me=5, top_k_opp_moves=3, top_k_opp_switches=2,
            solver='regret', time_budget_ms=1000.0, value_nn_weight=0.0,
            public_value_weight=0.0, seed=g_seed + 777 + run_g_side * 101,
        )
        ag_u = SearchAgentV3(
            u480, device='cpu', depth=1, num_worlds=3,
            top_k_me=5, top_k_opp_moves=3, top_k_opp_switches=2,
            solver='regret', time_budget_ms=1000.0, value_nn_weight=0.0,
            public_value_weight=0.0, seed=g_seed + 1555 + u480_side * 103,
        )
        ag_g.reset()
        ag_u.reset()
    else:
        ag_g = ag_u = None
        h_pol_g = run_g.init_hidden(1, device='cpu')
        h_pol_u = u480.init_hidden(1, device='cpu')

    # 双视角独立冻结 Run G 特征提取器（确保无论哪个来源、哪方视角都严格推进一次 GRU）
    h_feat = [run_g.init_hidden(1, device='cpu'), run_g.init_hidden(1, device='cpu')]

    feats_buf: list[list[np.ndarray]] = [[], []]
    meta_buf: list[list[dict]] = [[], []]
    done = False
    info: dict[str, Any] = {'winner': -1, 'turn': 0}
    step_idx = 0
    sim_errs = 0
    search_timeouts = 0

    while not done:
        g = env.game
        pending = env.pending_sides()
        legal_cmds = (env.legal_commands(0), env.legal_commands(1))
        masks = (
            [c in set(legal_cmds[0]) for c in ('m0', 'm1', 'm2', 'm3', 's0', 's1', 's2', 's3', 's4', 's5', 'wait')],
            [c in set(legal_cmds[1]) for c in ('m0', 'm1', 'm2', 'm3', 's0', 's1', 's2', 's3', 's4', 's5', 'wait')],
        )
        # 在决策执行前，双视角分别独立提取公开观测并推进各自 Run G GRU 特征
        for viewer in (0, 1):
            pub_v = extract_public_obs_v3(g, viewer, env.tracker)
            obs_t = collate_public_obs_v3([pub_v], device='cpu')
            _, next_h, feat_t, _ = run_g.evaluate_leaves_batch(obs_t, None, h_feat[viewer])
            h_feat[viewer] = next_h
            feat_np = feat_t[0].cpu().numpy().astype(np.float32)
            own_alive = sum(1 for m in g.battle.teams[viewer].members if m.hp > 0)
            tac_v = float(evaluate_state_v3(g, viewer))
            feats_buf[viewer].append(feat_np)
            meta_buf[viewer].append({
                'step_idx': step_idx,
                'turn': int(g.turn),
                'own_alive': int(own_alive),
                'is_pending': int(bool(pending)),
                'tac_score': tac_v,
            })

        # 双方选择动作
        if source == 'search':
            a_g = ag_g.select_action(g, run_g_side, env.tracker, legal_cmds[run_g_side], deterministic=True)
            a_u = ag_u.select_action(g, u480_side, env.tracker, legal_cmds[u480_side], deterministic=True)
            sim_errs += int(ag_g.last_search_info.get('sim_errs', 0)) + int(ag_u.last_search_info.get('sim_errs', 0))
            if ag_g.last_search_info.get('timed_out'):
                search_timeouts += 1
            if ag_u.last_search_info.get('timed_out'):
                search_timeouts += 1
        else:
            pub_g = extract_public_obs_v3(g, run_g_side, env.tracker)
            o_g = collate_public_obs_v3([pub_g], device='cpu')
            mk_g = torch.tensor([masks[run_g_side]], dtype=torch.bool, device='cpu')
            act_g, _, _, h_pol_g, _ = run_g.act(o_g, None, mk_g, h_pol_g, deterministic=True)
            a_g = int(act_g.item())

            pub_u = extract_public_obs_v3(g, u480_side, env.tracker)
            o_u = collate_public_obs_v3([pub_u], device='cpu')
            mk_u = torch.tensor([masks[u480_side]], dtype=torch.bool, device='cpu')
            act_u, _, _, h_pol_u, _ = u480.act(o_u, None, mk_u, h_pol_u, deterministic=True)
            a_u = int(act_u.item())

        a0, a1 = (a_g, a_u) if run_g_side == 0 else (a_u, a_g)
        _, _, _, _, done, info = env.step(a0, a1)
        step_idx += 1

    if not done:
        raise RuntimeError(f'对局未正常完局: source={source} seed={g_seed} side={run_g_side}')
    winner = int(info['winner'])
    if winner not in (-1, 0, 1):
        raise RuntimeError(f'非法终局 winner={winner}')
    term_reason = _term_reason_from_game(env.game, winner)
    game_id = f'{source}_{g_seed}_s{run_g_side}'

    # 双视角互补标签 + 每局总权重 1.0（各视角 0.5）
    all_feats = []
    all_labels = []
    all_weights = []
    all_turns = []
    all_steps = []
    all_alive = []
    all_pending = []
    all_tac = []
    all_side = []
    for viewer in (0, 1):
        lbl = _label_for_viewer(winner, viewer)
        w_arr = compute_view_step_weights(len(feats_buf[viewer]), view_weight=0.5)
        all_feats.extend(feats_buf[viewer])
        all_labels.extend([lbl] * len(feats_buf[viewer]))
        all_weights.extend(w_arr.tolist())
        all_side.extend([viewer] * len(feats_buf[viewer]))
        for m in meta_buf[viewer]:
            all_turns.append(m['turn'])
            all_steps.append(m['step_idx'])
            all_alive.append(m['own_alive'])
            all_pending.append(m['is_pending'])
            all_tac.append(m['tac_score'])

    return {
        'game_id': game_id,
        'source': source,
        'seed': int(g_seed),
        'run_g_side': int(run_g_side),
        'split': split_name,
        'team0_sig': team0_sig,
        'team1_sig': team1_sig,
        'winner': winner,
        'term_reason': term_reason,
        'turns': int(info['turn']),
        'sim_errs': int(sim_errs),
        'search_timeouts': int(search_timeouts),
        'feats': np.stack(all_feats, axis=0).astype(np.float32),
        'labels': np.asarray(all_labels, dtype=np.float32),
        'weights': np.asarray(all_weights, dtype=np.float32),
        'turns_arr': np.asarray(all_turns, dtype=np.int16),
        'steps_arr': np.asarray(all_steps, dtype=np.int16),
        'alive_arr': np.asarray(all_alive, dtype=np.int8),
        'pending_arr': np.asarray(all_pending, dtype=np.int8),
        'tac_arr': np.asarray(all_tac, dtype=np.float32),
        'side_arr': np.asarray(all_side, dtype=np.int8),
    }


def collect_value_dataset(
    *,
    run_dir: str | Path,
    run_g_path: str | Path,
    u480_path: str | Path,
    seed_plan: dict[str, Any],
    max_turns: int = 100,
    workers: int = 6,
    batch_seeds: int = 16,
) -> dict[str, Any]:
    out_dir = Path(run_dir) / 'value_data'
    out_dir.mkdir(parents=True, exist_ok=True)
    run_g_sha = compute_file_sha256(run_g_path)
    u480_sha = compute_file_sha256(u480_path)
    cfg = {
        'run_g_path': str(run_g_path),
        'u480_path': str(u480_path),
        'run_g_sha256': run_g_sha,
        'u480_sha256': u480_sha,
        'max_turns': int(max_turns),
        'public_obs_version': PUBLIC_OBS_VERSION,
    }

    t0 = time.perf_counter()
    shard_metas: list[dict] = []
    team_pair_counter: Counter = Counter()
    total_sim_errs = 0
    total_timeouts = 0
    total_games = 0
    total_steps = 0
    term_counts: Counter = Counter()
    win_counts_g: Counter = Counter()

    def _process_source(source: str, seeds: list[int]):
        nonlocal total_sim_errs, total_timeouts, total_games, total_steps
        for b_start in range(0, len(seeds), batch_seeds):
            b_seeds = seeds[b_start : b_start + batch_seeds]
            shard_p = out_dir / f'{source}_b{b_start // batch_seeds:02d}.npz'
            meta_p = out_dir / f'{source}_b{b_start // batch_seeds:02d}.json'
            if shard_p.is_file() and meta_p.is_file():
                m = json.loads(meta_p.read_text(encoding='utf-8'))
                if (
                    m.get('run_g_sha256') == run_g_sha
                    and m.get('u480_sha256') == u480_sha
                    and m.get('public_obs_version') == PUBLIC_OBS_VERSION
                    and m.get('seeds') == b_seeds
                ):
                    shard_metas.append(m)
                    total_sim_errs += int(m['sim_errs'])
                    total_timeouts += int(m['search_timeouts'])
                    total_games += int(m['num_games'])
                    total_steps += int(m['num_steps'])
                    term_counts.update(m['term_reasons'])
                    win_counts_g.update(m['run_g_outcomes'])
                    for k_tp, v_tp in m.get('team_pairs', {}).items():
                        team_pair_counter[k_tp] += v_tp
                    print(f'[CollectResume] skip {shard_p.name} ({m["num_games"]} games)', flush=True)
                    continue

            tasks = [
                (source, sd, sd_side, seed_plan['seed_to_split'][str(sd)])
                for sd in b_seeds
                for sd_side in (0, 1)
            ]
            if workers <= 1:
                _init_collect_worker(cfg)
                results = [_collect_one_game(t) for t in tasks]
            else:
                results = []
                with ProcessPoolExecutor(max_workers=workers, initializer=_init_collect_worker, initargs=(cfg,)) as ex:
                    futs = [ex.submit(_collect_one_game, t) for t in tasks]
                    for f in as_completed(futs):
                        results.append(f.result())
            results.sort(key=lambda r: (r['seed'], r['run_g_side']))

            feats_all = np.concatenate([r['feats'] for r in results], axis=0)
            labels_all = np.concatenate([r['labels'] for r in results], axis=0)
            weights_all = np.concatenate([r['weights'] for r in results], axis=0)
            turns_all = np.concatenate([r['turns_arr'] for r in results], axis=0)
            steps_all = np.concatenate([r['steps_arr'] for r in results], axis=0)
            alive_all = np.concatenate([r['alive_arr'] for r in results], axis=0)
            pending_all = np.concatenate([r['pending_arr'] for r in results], axis=0)
            tac_all = np.concatenate([r['tac_arr'] for r in results], axis=0)
            side_all = np.concatenate([r['side_arr'] for r in results], axis=0)

            g_idx_list = []
            game_rows = []
            b_terms: Counter = Counter()
            b_g_out: Counter = Counter()
            b_pairs: Counter = Counter()
            for gi, r in enumerate(results):
                n_r = int(r['feats'].shape[0])
                g_idx_list.append(np.full((n_r,), gi, dtype=np.int16))
                b_terms[r['term_reason']] += 1
                g_res = 'win' if r['winner'] == r['run_g_side'] else ('draw' if r['winner'] == -1 else 'loss')
                b_g_out[g_res] += 1
                pair_sig = f"{r['team0_sig']}||VS||{r['team1_sig']}"
                b_pairs[pair_sig] += 1
                game_rows.append({
                    'game_id': r['game_id'],
                    'source': r['source'],
                    'seed': r['seed'],
                    'run_g_side': r['run_g_side'],
                    'split': r['split'],
                    'winner': r['winner'],
                    'term_reason': r['term_reason'],
                    'turns': r['turns'],
                    'sim_errs': r['sim_errs'],
                    'search_timeouts': r['search_timeouts'],
                    'num_view_steps': n_r,
                    'team0_sig': r['team0_sig'],
                    'team1_sig': r['team1_sig'],
                })
            g_idx_all = np.concatenate(g_idx_list, axis=0)

            np.savez_compressed(
                str(shard_p),
                feats=feats_all,
                labels=labels_all,
                weights=weights_all,
                turns=turns_all,
                steps=steps_all,
                alive=alive_all,
                pending=pending_all,
                tac=tac_all,
                side=side_all,
                game_idx=g_idx_all,
                game_rows_json=np.array(json.dumps(game_rows, ensure_ascii=False)),
            )
            b_errs = sum(r['sim_errs'] for r in results)
            b_to = sum(r['search_timeouts'] for r in results)
            m = {
                'shard': shard_p.name,
                'source': source,
                'seeds': b_seeds,
                'num_games': len(results),
                'num_steps': int(feats_all.shape[0]),
                'sim_errs': int(b_errs),
                'search_timeouts': int(b_to),
                'term_reasons': dict(b_terms),
                'run_g_outcomes': dict(b_g_out),
                'team_pairs': dict(b_pairs),
                'run_g_sha256': run_g_sha,
                'u480_sha256': u480_sha,
                'public_obs_version': PUBLIC_OBS_VERSION,
            }
            meta_p.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding='utf-8')
            shard_metas.append(m)
            total_sim_errs += int(b_errs)
            total_timeouts += int(b_to)
            total_games += len(results)
            total_steps += int(feats_all.shape[0])
            term_counts.update(b_terms)
            win_counts_g.update(b_g_out)
            team_pair_counter.update(b_pairs)
            print(
                f'[Collect] {shard_p.name} games={len(results)} steps={feats_all.shape[0]} '
                f'sim_errs={b_errs} timeouts={b_to} elapsed={time.perf_counter()-t0:.1f}s',
                flush=True,
            )

    _process_source('raw', seed_plan['raw_seeds'])
    _process_source('search', seed_plan['search_seeds'])

    dup_pairs = sum(v - 2 for v in team_pair_counter.values() if v > 2)
    summary = {
        'run_g_sha256': run_g_sha,
        'u480_sha256': u480_sha,
        'public_obs_version': PUBLIC_OBS_VERSION,
        'total_games': total_games,
        'total_views': 2 * total_games,
        'total_steps': total_steps,
        'sim_errs': total_sim_errs,
        'search_timeouts': total_timeouts,
        'term_reasons': dict(term_counts),
        'run_g_outcomes': dict(win_counts_g),
        'unique_ordered_team_pairs': len(team_pair_counter),
        'excess_dup_pair_games': dup_pairs,
        'elapsed_s': round(time.perf_counter() - t0, 1),
        'shards': [m['shard'] for m in shard_metas],
    }
    (out_dir / 'manifest.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    return summary


def load_value_splits(value_data_dir: str | Path) -> dict[str, dict[str, np.ndarray]]:
    vd = Path(value_data_dir)
    shards = sorted(vd.glob('*.npz'))
    if not shards:
        raise FileNotFoundError(f'{vd} 下未找到价值数据分片')
    buckets: dict[str, dict[str, list]] = {
        sp: {
            'feats': [], 'labels': [], 'weights': [], 'turns': [],
            'alive': [], 'pending': [], 'tac': [], 'is_search': [],
            'term_nat': [], 'term_cap': [], 'game_ids': [],
        }
        for sp in ('train', 'val', 'holdout')
    }
    for sf in shards:
        d = np.load(str(sf), allow_pickle=False)
        game_rows = json.loads(str(d['game_rows_json']))
        g_idx = d['game_idx']
        feats = d['feats']
        labels = d['labels']
        weights = d['weights']
        turns = d['turns']
        alive = d['alive']
        pending = d['pending']
        tac = d['tac']
        for gi, gr in enumerate(game_rows):
            sp = gr['split']
            if sp not in buckets:
                continue
            m = (g_idx == gi)
            n_m = int(m.sum())
            b = buckets[sp]
            b['feats'].append(feats[m])
            b['labels'].append(labels[m])
            b['weights'].append(weights[m])
            b['turns'].append(turns[m])
            b['alive'].append(alive[m])
            b['pending'].append(pending[m])
            b['tac'].append(tac[m])
            b['is_search'].append(np.full((n_m,), 1 if gr['source'] == 'search' else 0, dtype=np.int8))
            b['term_nat'].append(np.full((n_m,), 1 if gr['term_reason'] in ('natural_ko', 'natural_draw') else 0, dtype=np.int8))
            b['term_cap'].append(np.full((n_m,), 1 if gr['term_reason'] in ('max_turns_adjudication', 'max_turns_draw') else 0, dtype=np.int8))
            b['game_ids'].append(np.full((n_m,), gr['game_id'], dtype=object))

    out: dict[str, dict[str, np.ndarray]] = {}
    for sp, b in buckets.items():
        if not b['feats']:
            continue
        out[sp] = {
            k: (np.concatenate(v, axis=0) if k != 'game_ids' else np.concatenate(v, axis=0))
            for k, v in b.items()
        }
    return out


def _weighted_calibration_metrics(probs: np.ndarray, labels: np.ndarray, weights: np.ndarray, eps: float = 1e-7) -> dict[str, Any]:
    w = weights.astype(np.float64)
    w_sum = max(1e-12, float(w.sum()))
    p = np.clip(probs.astype(np.float64), eps, 1.0 - eps)
    y = labels.astype(np.float64)
    brier = float((w * (p - y) ** 2).sum() / w_sum)
    bce = float(-(w * (y * np.log(p) + (1.0 - y) * np.log(1.0 - p))).sum() / w_sum)
    mean_p = float((w * p).sum() / w_sum)
    mean_y = float((w * y).sum() / w_sum)

    bins = []
    ece = 0.0
    for bi in range(10):
        lo = bi * 0.1
        hi = (bi + 1) * 0.1
        if bi == 9:
            mask = (p >= lo) & (p <= hi)
        else:
            mask = (p >= lo) & (p < hi)
        cnt = int(mask.sum())
        bw = float(w[mask].sum()) if cnt else 0.0
        if bw > 1e-12:
            bp = float((w[mask] * p[mask]).sum() / bw)
            by = float((w[mask] * y[mask]).sum() / bw)
            ece += (bw / w_sum) * abs(bp - by)
        else:
            bp = by = None
        bins.append({
            'bin': f'{lo:.1f}-{hi:.1f}',
            'steps': cnt,
            'weight': round(bw, 4),
            'mean_pred': round(bp, 4) if bp is not None else None,
            'mean_label': round(by, 4) if by is not None else None,
        })
    return {
        'effective_game_weight': round(w_sum, 3),
        'steps': int(len(p)),
        'brier': round(brier, 5),
        'bce': round(bce, 5),
        'ece_10bin': round(float(ece), 5),
        'mean_pred': round(mean_p, 4),
        'mean_label': round(mean_y, 4),
        'bins': bins,
    }


def _evaluate_split_slices(split: dict[str, np.ndarray], probs: np.ndarray, train_mean: float) -> dict[str, Any]:
    y = split['labels']
    w = split['weights']
    turns = split['turns']
    alive = split['alive']
    is_srch = split['is_search']
    t_nat = split['term_nat']
    t_cap = split['term_cap']
    tac_p = np.clip(0.5 * (split['tac'].astype(np.float64) + 1.0), 0.0, 1.0)
    v_leaf = PUBLIC_VALUE_LEAF_SCALE * (2.0 * probs - 1.0)

    def _slice_res(mask: np.ndarray) -> dict[str, Any] | None:
        if not mask.any():
            return None
        return _weighted_calibration_metrics(probs[mask], y[mask], w[mask])

    all_m = _weighted_calibration_metrics(probs, y, w)
    ref_half = _weighted_calibration_metrics(np.full_like(probs, 0.5), y, w)
    ref_mean = _weighted_calibration_metrics(np.full_like(probs, train_mean), y, w)
    ref_tac = _weighted_calibration_metrics(tac_p, y, w)

    return {
        'overall': all_m,
        'baselines': {
            'const_0.5': {'brier': ref_half['brier'], 'bce': ref_half['bce']},
            'train_mean': {'value': round(train_mean, 4), 'brier': ref_mean['brier'], 'bce': ref_mean['bce']},
            'tac_linear_map': {'brier': ref_tac['brier'], 'bce': ref_tac['bce'], 'ece_10bin': ref_tac['ece_10bin']},
        },
        'quantiles': {
            'T_tac': [round(float(x), 4) for x in np.percentile(split['tac'], [5, 25, 50, 75, 95])],
            'V_leaf': [round(float(x), 4) for x in np.percentile(v_leaf, [5, 25, 50, 75, 95])],
        },
        'slices': {
            'natural_ko_or_draw': _slice_res(t_nat == 1),
            'max_turns_adjudication': _slice_res(t_cap == 1),
            'raw': _slice_res(is_srch == 0),
            'search': _slice_res(is_srch == 1),
            'turn_1_10': _slice_res((turns >= 0) & (turns <= 10)),
            'turn_11_30': _slice_res((turns >= 11) & (turns <= 30)),
            'turn_31_plus': _slice_res(turns >= 31),
            'own_alive_le_3': _slice_res(alive <= 3),
        },
    }


def train_public_value_head(
    *,
    run_dir: str | Path,
    run_g_path: str | Path,
    seed: int = 42,
    lr: float = 1e-3,
    weight_decay: float = 1e-4,
    batch_size: int = 512,
    max_epochs: int = 20,
    patience: int = 4,
    hidden_dim: int = 128,
) -> dict[str, Any]:
    torch.manual_seed(seed)
    np.random.seed(seed)
    rng = np.random.default_rng(seed)

    rd = Path(run_dir)
    splits = load_value_splits(rd / 'value_data')
    tr, va, ho = splits['train'], splits['val'], splits['holdout']

    actor = load_actor_bundle_v3(run_g_path, device='cpu')
    actor.eval()
    for p in actor.parameters():
        p.requires_grad_(False)
    actor_state_sha = compute_actor_state_sha256(actor)
    actor_file_sha = compute_file_sha256(run_g_path)
    actor_before = {k: v.detach().clone() for k, v in actor.state_dict().items()}

    in_dim = int(tr['feats'].shape[1])
    assert in_dim == int(actor.hidden_dim), f'特征维度 {in_dim} != actor.hidden_dim {actor.hidden_dim}'
    head = PublicValueHeadV3(in_dim=in_dim, hidden_dim=hidden_dim)
    opt = torch.optim.AdamW(head.parameters(), lr=lr, weight_decay=weight_decay)
    criterion = nn.BCEWithLogitsLoss(reduction='none')

    x_tr = torch.from_numpy(tr['feats'])
    y_tr = torch.from_numpy(tr['labels'])
    w_tr = torch.from_numpy(tr['weights'])
    x_va = torch.from_numpy(va['feats'])
    train_mean = float((tr['weights'].astype(np.float64) * tr['labels'].astype(np.float64)).sum() / max(1e-12, float(tr['weights'].sum())))

    best_brier = 1e9
    best_epoch = 0
    best_state = copy.deepcopy(head.state_dict())
    no_imp = 0
    history = []

    for ep in range(1, max_epochs + 1):
        head.train()
        order = rng.permutation(len(x_tr))
        ep_loss = ep_w = 0.0
        for st in range(0, len(order), batch_size):
            idx = torch.from_numpy(order[st : st + batch_size])
            xb, yb, wb = x_tr[idx], y_tr[idx], w_tr[idx]
            logits = head(xb)
            per = criterion(logits, yb)
            loss = (per * wb).sum() / wb.sum().clamp(min=1e-12)
            opt.zero_grad()
            loss.backward()
            opt.step()
            bw = float(wb.sum().item())
            ep_loss += float(loss.item()) * bw
            ep_w += bw

        head.eval()
        with torch.no_grad():
            p_va = torch.sigmoid(head(x_va)).cpu().numpy()
        m_va = _weighted_calibration_metrics(p_va, va['labels'], va['weights'])
        cur_brier = float(m_va['brier'])
        history.append({'epoch': ep, 'train_bce': round(ep_loss / max(1e-12, ep_w), 5), 'val_brier': cur_brier, 'val_bce': m_va['bce'], 'val_ece': m_va['ece_10bin']})
        print(f"[PubVal Ep {ep:02d}/{max_epochs:02d}] train_bce={ep_loss/max(1e-12,ep_w):.5f} val_brier={cur_brier:.5f} val_bce={m_va['bce']:.5f} val_ece={m_va['ece_10bin']:.5f}", flush=True)
        if cur_brier < best_brier:
            best_brier = cur_brier
            best_epoch = ep
            best_state = copy.deepcopy(head.state_dict())
            no_imp = 0
        else:
            no_imp += 1
            if no_imp >= patience:
                print(f'[PubVal] Early stop at epoch {ep}, best_epoch={best_epoch}', flush=True)
                break

    head.load_state_dict(best_state)
    head.eval()

    # 校验 Actor 全参数逐张量未变
    for k, v in actor.state_dict().items():
        if not torch.equal(v, actor_before[k]):
            raise RuntimeError(f'冻结 Actor 参数意外改变: {k}')
    assert compute_actor_state_sha256(actor) == actor_state_sha

    with torch.no_grad():
        p_tr = torch.sigmoid(head(x_tr)).cpu().numpy()
        p_va = torch.sigmoid(head(x_va)).cpu().numpy()
        p_ho = torch.sigmoid(head(torch.from_numpy(ho['feats']))).cpu().numpy()

    offline = {
        'best_epoch': best_epoch,
        'best_val_brier': best_brier,
        'actor_file_sha256': actor_file_sha,
        'actor_state_sha256': actor_state_sha,
        'public_obs_version': PUBLIC_OBS_VERSION,
        'train_mean_label': round(train_mean, 4),
        'train_overall': _weighted_calibration_metrics(p_tr, tr['labels'], tr['weights']),
        'val': _evaluate_split_slices(va, p_va, train_mean),
        'holdout': _evaluate_split_slices(ho, p_ho, train_mean),
        'history': history,
    }

    head_path = rd / 'public_value_head.pt'
    save_public_value_head(
        head_path,
        head,
        meta={
            'actor_arch': actor.arch,
            'actor_file_sha256': actor_file_sha,
            'actor_state_sha256': actor_state_sha,
            'public_obs_version': PUBLIC_OBS_VERSION,
            'split_summary': {
                sp: {'steps': int(len(splits[sp]['labels'])), 'effective_games': round(float(splits[sp]['weights'].sum()), 2)}
                for sp in ('train', 'val', 'holdout')
            },
            'train_config': {
                'seed': seed, 'lr': lr, 'weight_decay': weight_decay,
                'batch_size': batch_size, 'max_epochs': max_epochs,
                'patience': patience, 'hidden_dim': hidden_dim,
            },
            'metrics': {'best_epoch': best_epoch, 'val_brier': best_brier, 'holdout_brier': offline['holdout']['overall']['brier']},
        },
    )

    # 重载校验数值逐位一致
    reloaded, _ = load_public_value_head(
        head_path, expected_actor=actor, expected_actor_path=run_g_path, device='cpu',
    )
    with torch.no_grad():
        sample_x = torch.from_numpy(ho['feats'][:32])
        diff = float((head(sample_x) - reloaded(sample_x)).abs().max().item())
    if diff > 1e-6:
        raise RuntimeError(f'公开价值头重载复现误差超限: {diff}')
    offline['reload_max_abs_diff'] = diff
    offline['public_value_head_sha256'] = compute_file_sha256(head_path)

    (rd / '价值头离线指标.json').write_text(json.dumps(offline, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"[PubVal SAVED] best_ep={best_epoch} val_brier={best_brier:.5f} holdout_brier={offline['holdout']['overall']['brier']:.5f} -> {head_path}", flush=True)
    return offline


def run_same_root_comparison(
    *,
    run_dir: str | Path,
    run_g_path: str | Path,
    seed_plan: dict[str, Any],
    max_samples: int = 12,
) -> dict[str, Any]:
    """用独立验证/开发局面执行固定同根四档 (0%/15%/30%/50%) 复算并核对与在线 SearchAgentV3 完全一致。"""
    rd = Path(run_dir)
    head_path = rd / 'public_value_head.pt'
    actor = load_actor_bundle_v3(run_g_path, device='cpu')
    pv_head, _ = load_public_value_head(head_path, expected_actor=actor, expected_actor_path=run_g_path, device='cpu')
    val_seeds = [int(s) for s, sp in seed_plan['seed_to_split'].items() if sp == 'val' and int(s) >= 500000][:4]
    if not val_seeds:
        val_seeds = [int(s) for s, sp in seed_plan['seed_to_split'].items() if sp == 'val'][:4]

    samples = []
    weights = (0.0, 0.15, 0.30, 0.50)
    t_spreads = []
    v_spreads = []
    diff_cases = []

    for sd in val_seeds:
        env = LadderBattleEnvV3(mode='meta_teams', max_turns=100, use_pbrs=False, seed=sd)
        env.reset(seed=sd)
        # 推进至开局/中盘/残局采样多个独立局面
        h_adv = actor.init_hidden(1, device='cpu')
        captured_turns = set()
        for step in range(45):
            if env.done:
                break
            g = env.game
            if step in (0, 6, 14, 24, 34) and step not in captured_turns and not env.pending_sides():
                captured_turns.add(step)
                legal0 = env.legal_commands(0)
                if len(legal0) >= 2:
                    # 使用深拷贝隔离测试，绝不污染真实推进
                    import pickle
                    snap_g = copy.deepcopy(g)
                    snap_tr = copy.deepcopy(env.tracker)
                    snap_h = h_adv.clone()

                    # 用 w=0.30 开启 store_leaf_components 抓出同一批 T 与 V_leaf 世界矩阵
                    ag_ref = SearchAgentV3(
                        actor, device='cpu', depth=1, num_worlds=3,
                        top_k_me=5, top_k_opp_moves=3, top_k_opp_switches=2,
                        solver='regret', time_budget_ms=10000.0,
                        public_value_weight=0.30, public_value_head=pv_head,
                        store_leaf_components=True, seed=sd + 777,
                    )
                    ag_ref.h = snap_h.clone()
                    ag_ref.select_action(snap_g, 0, snap_tr, legal0, deterministic=True)
                    si = ag_ref.last_search_info
                    t_wm = np.asarray([[np.nan if x is None else float(x) for x in row] for wm in si['t_world_matrices'] for row in wm]).reshape(si['worlds_done'], len(si['me_action_ids']), len(si['opp_action_ids']))
                    v_wm = np.asarray([[np.nan if x is None else float(x) for x in row] for wm in si['v_leaf_world_matrices'] for row in wm]).reshape(si['worlds_done'], len(si['me_action_ids']), len(si['opp_action_ids']))

                    t_mean = np.nanmean(t_wm, axis=0)
                    v_mean = np.nanmean(v_wm, axis=0)
                    t_spread = float(np.nanmax(t_mean) - np.nanmin(t_mean))
                    v_valid = v_mean[np.isfinite(v_mean)]
                    v_spread = float(v_valid.max() - v_valid.min()) if v_valid.size >= 2 else 0.0
                    t_spreads.append(t_spread)
                    v_spreads.append(v_spread)

                    tier_results = {}
                    for w in weights:
                        ag_w = SearchAgentV3(
                            actor, device='cpu', depth=1, num_worlds=3,
                            top_k_me=5, top_k_opp_moves=3, top_k_opp_switches=2,
                            solver='regret', time_budget_ms=10000.0,
                            public_value_weight=w, public_value_head=(pv_head if w > 0.0 else None),
                            seed=sd + 777,
                        )
                        ag_w.h = snap_h.clone()
                        a_w = ag_w.select_action(snap_g, 0, snap_tr, legal0, deterministic=True)
                        si_w = ag_w.last_search_info
                        # 离线复算验证: S = (1-w)*T + w*V_leaf (终局 V_leaf 为 NaN，直接保留 T)
                        blend_w = np.where(np.isfinite(v_wm), (1.0 - w) * t_wm + w * v_wm, t_wm)
                        mat_off = np.nanmean(blend_w, axis=0)
                        mat_on = np.asarray(si_w['payoff_matrix'], dtype=np.float64)
                        max_mat_err = float(np.max(np.abs(mat_off - mat_on)))
                        if max_mat_err > 1e-5:
                            raise RuntimeError(f'同根复算矩阵不一致: seed={sd} step={step} w={w} err={max_mat_err}')
                        tier_results[f'w_{int(w*100)}'] = {
                            'cmd': si_w['cmd'],
                            'action_id': int(a_w),
                            'max_mat_err': round(max_mat_err, 8),
                            'value_source': si_w['value_source'],
                            'fused_calls': si_w['public_value_fused_calls'],
                        }
                    opp_hp_r = g.battle.teams[1].front.hp / max(1, g.battle.teams[1].front.maximum)
                    own_hp_r = g.battle.teams[0].front.hp / max(1, g.battle.teams[0].front.maximum)
                    own_cost = int(getattr(g.spec[0][g.battle.teams[0].active], 'cost', 1) or 1)
                    min_pp = min(g.pp[0][g.battle.teams[0].active]) if g.pp[0][g.battle.teams[0].active] else 99
                    tags = []
                    if opp_hp_r <= 0.30:
                        tags.append('low_hp_kill')
                    if own_cost >= 3 and own_hp_r <= 0.40:
                        tags.append('core_protect')
                    if min_pp <= 1:
                        tags.append('endgame_pp')
                    cmds_set = {tier_results[k]['cmd'] for k in tier_results}
                    rec = {
                        'seed': sd, 'turn': int(g.turn), 'step': step,
                        'own_front': g.spec[0][g.battle.teams[0].active].name,
                        'opp_front': g.spec[1][g.battle.teams[1].active].name,
                        'tags': tags,
                        't_spread': round(t_spread, 4),
                        'v_spread': round(v_spread, 4),
                        'changed_across_tiers': len(cmds_set) > 1,
                        'tiers': tier_results,
                    }
                    samples.append(rec)
                    if len(cmds_set) > 1:
                        diff_cases.append(rec)
                    if len(samples) >= max_samples:
                        break
            # 用 run_g vs u480 粗略推进
            pub0 = extract_public_obs_v3(g, 0, env.tracker)
            o0 = collate_public_obs_v3([pub0], device='cpu')
            mk0 = torch.tensor([[c in set(env.legal_commands(0)) for c in ('m0','m1','m2','m3','s0','s1','s2','s3','s4','s5','wait')]], dtype=torch.bool)
            a0_t, _, _, h_adv, _ = actor.act(o0, None, mk0, h_adv, deterministic=True)
            l1 = env.legal_commands(1)
            a1_cmd = l1[0] if l1 else 'wait'
            a1 = ('m0','m1','m2','m3','s0','s1','s2','s3','s4','s5','wait').index(a1_cmd)
            env.step(int(a0_t.item()), a1)
        if len(samples) >= max_samples:
            break

    out = {
        'num_samples': len(samples),
        'num_changed_across_tiers': len(diff_cases),
        't_spread_median': round(float(np.median(t_spreads)), 4) if t_spreads else 0.0,
        'v_spread_median': round(float(np.median(v_spreads)), 4) if v_spreads else 0.0,
        'samples': samples,
    }
    (rd / '同根对照.json').write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    return out


# =====================================================================
# Batch 103: 通用 V4 b99 公开价值头采集、单调 Platt 校准、混合训练与 CLI
# =====================================================================

_GENERIC_STATE: dict = {}


def _load_full_critic_model(path: str | Path, device: str = 'cpu') -> nn.Module:
    """加载完整 PPO 检查点（含 value_head.*），仅限训练数据采集期记录 v_priv 软标签。"""
    ckpt = torch.load(str(path), map_location=device, weights_only=False)
    sd = ckpt.get('model') or ckpt.get('state_dict') or ckpt.get('actor_state_dict')
    if not isinstance(sd, dict):
        raise ValueError(f'无法从 {path} 解析完整模型 state_dict')
    if not any(k.startswith('value_head.') for k in sd):
        raise ValueError(f'critic checkpoint 不含 value_head.* 参数: {path}')
    cfg = dict(ckpt.get('config') or {})
    arch = ckpt.get('arch') or (
        'v4' if any(k.startswith('mech_adapter.') for k in sd)
        else ('v3_2' if ('d_model' in cfg or any('team_transformer' in k for k in sd)) else 'v3_1')
    )
    model = build_model_v3(arch, **cfg).to(device)
    model.load_state_dict(sd, strict=False)
    model.has_trained_value = True
    model.eval()
    for p in model.parameters():
        p.requires_grad_(False)
    return model


def build_v4_seed_plan(
    *,
    raw_seed_groups: int = 240,
    search_seed_groups: int = 48,
    base_seed: int = 900000,
    split_seed: int = 42,
) -> dict[str, Any]:
    """生成与全部历史训练/考场种子严格零交集的 V4 种子分组计划。"""
    raw_seeds = [base_seed + i * 37 for i in range(int(raw_seed_groups))]
    srch_base = base_seed + max(10000, int(raw_seed_groups) * 40 + 1000)
    search_seeds = [srch_base + i * 37 for i in range(int(search_seed_groups))]

    old_all = (
        {10000 + i * 37 for i in range(128)}
        | {50000 + i * 41 for i in range(200)}
        | {200000 + i * 37 for i in range(128)}
        | {300000 + i * 37 for i in range(128)}
        | {400000 + i * 37 for i in range(256)}
        | {500000 + i * 37 for i in range(128)}
        | {600000 + i * 37 for i in range(64)}
        | {700000 + i * 37 for i in range(128)}
        | {800000 + i * 37 for i in range(128)}
    )
    cur_set = set(raw_seeds) | set(search_seeds)
    if set(raw_seeds) & set(search_seeds):
        raise ValueError('raw_seeds 与 search_seeds 存在重叠')
    inter = cur_set & old_all
    if inter:
        raise ValueError(f'V4 种子与历史种子重叠: {sorted(inter)[:5]}')

    def _assign(seeds: list[int], rng: random.Random) -> dict[str, str]:
        shuf = list(seeds)
        rng.shuffle(shuf)
        n = len(shuf)
        out: dict[str, str] = {}
        if n == 0:
            return out
        if n == 1:
            out[str(shuf[0])] = 'train'
            return out
        if n == 2:
            out[str(shuf[0])] = 'train'
            out[str(shuf[1])] = 'val'
            return out
        n_val = max(1, round(n * 0.125))
        n_ho = max(1, round(n * 0.125))
        n_tr = max(1, n - n_val - n_ho)
        for s in shuf[:n_tr]:
            out[str(s)] = 'train'
        for s in shuf[n_tr:n_tr + n_val]:
            out[str(s)] = 'val'
        for s in shuf[n_tr + n_val:]:
            out[str(s)] = 'holdout'
        return out

    rng = random.Random(split_seed)
    seed_to_split = {}
    seed_to_split.update(_assign(raw_seeds, rng))
    seed_to_split.update(_assign(search_seeds, rng))
    return {
        'base_seed': base_seed,
        'split_seed': split_seed,
        'raw_seeds': raw_seeds,
        'search_seeds': search_seeds,
        'seed_to_split': seed_to_split,
        'counts': {
            'raw_seed_groups': len(raw_seeds),
            'search_seed_groups': len(search_seeds),
            'total_games': 2 * (len(raw_seeds) + len(search_seeds)),
            'zero_overlap_verified': True,
        },
    }


def _init_generic_worker(cfg: dict) -> None:
    torch.set_num_threads(1)
    d2_dir = str(Path(__file__).resolve().parent.parent)
    if d2_dir not in sys.path:
        sys.path.insert(0, d2_dir)
    _GENERIC_STATE['cfg'] = cfg
    _GENERIC_STATE['actor'] = load_actor_bundle_v3(cfg['actor_path'], device='cpu')
    _GENERIC_STATE['opp'] = load_actor_bundle_v3(cfg['opp_path'], device='cpu')
    if cfg.get('critic_path'):
        _GENERIC_STATE['critic'] = _load_full_critic_model(cfg['critic_path'], device='cpu')
    else:
        _GENERIC_STATE['critic'] = None


@torch.no_grad()
def _collect_one_game_generic(task: tuple[str, int, int, str]) -> dict[str, Any]:
    """双视角独立冻结 Actor GRU 采集；可选采集端特权 Critic 记录 v_priv（绝不流入公开特征）。"""
    from ai_v2.obs_v2 import extract_privileged_obs_v2
    source, g_seed, actor_side, split_name = task
    opp_side = 1 - actor_side
    cfg = _GENERIC_STATE['cfg']
    actor = _GENERIC_STATE['actor']
    opp = _GENERIC_STATE['opp']
    critic = _GENERIC_STATE.get('critic')
    obs_ver = cfg['obs_version']
    opp_obs_ver = cfg['opp_obs_version']
    actions = ('m0', 'm1', 'm2', 'm3', 's0', 's1', 's2', 's3', 's4', 's5', 'wait')

    env = LadderBattleEnvV3(
        mode='meta_teams', max_turns=cfg['max_turns'], use_pbrs=False, obs_version=obs_ver, seed=g_seed,
    )
    env.reset(seed=g_seed)

    if source == 'search':
        ag_a = SearchAgentV3(
            actor, device='cpu', depth=1, num_worlds=3,
            top_k_me=5, top_k_opp_moves=3, top_k_opp_switches=2,
            solver='regret', time_budget_ms=1000.0, value_nn_weight=0.0,
            public_value_weight=0.0, cover_moves=True, development='routes',
            obs_version=obs_ver, seed=g_seed + 777 - actor_side * 131,
        )
        ag_o = SearchAgentV3(
            opp, device='cpu', depth=1, num_worlds=3,
            top_k_me=5, top_k_opp_moves=3, top_k_opp_switches=2,
            solver='regret', time_budget_ms=1000.0, value_nn_weight=0.0,
            public_value_weight=0.0, cover_moves=True, development='routes',
            obs_version=opp_obs_ver, seed=g_seed + 1555 - opp_side * 131,
        )
        ag_a.reset()
        ag_o.reset()
    else:
        ag_a = ag_o = None
        h_pol_a = actor.init_hidden(1, device='cpu')
        h_pol_o = opp.init_hidden(1, device='cpu')

    h_feat = [actor.init_hidden(1, device='cpu'), actor.init_hidden(1, device='cpu')]
    h_crit = [critic.init_hidden(1, device='cpu'), critic.init_hidden(1, device='cpu')] if critic is not None else None

    feats_buf: list[list[np.ndarray]] = [[], []]
    vpriv_buf: list[list[float]] = [[], []]
    meta_buf: list[list[dict]] = [[], []]
    done = False
    info: dict[str, Any] = {'winner': -1, 'turn': 0}
    step_idx = 0
    sim_errs = 0

    while not done:
        g = env.game
        pending = env.pending_sides()
        legal_cmds = (env.legal_commands(0), env.legal_commands(1))
        masks = (
            [c in set(legal_cmds[0]) for c in actions],
            [c in set(legal_cmds[1]) for c in actions],
        )
        for viewer in (0, 1):
            pub_v = extract_public_obs_v3(g, viewer, env.tracker, version=obs_ver)
            obs_t = collate_public_obs_v3([pub_v], device='cpu')
            _, next_h, feat_t, _ = actor.evaluate_leaves_batch(obs_t, None, h_feat[viewer])
            h_feat[viewer] = next_h
            feats_buf[viewer].append(feat_t[0].cpu().numpy().astype(np.float32))
            if critic is not None and h_crit is not None:
                priv_v = torch.tensor([extract_privileged_obs_v2(g, viewer)], dtype=torch.float32, device='cpu')
                vt, next_hc, _, _ = critic.evaluate_leaves_batch(obs_t, priv_v, h_crit[viewer])
                h_crit[viewer] = next_hc
                vpriv_buf[viewer].append(float(vt[0].item()) if vt is not None else float('nan'))
            else:
                vpriv_buf[viewer].append(float('nan'))
            meta_buf[viewer].append({
                'step_idx': step_idx,
                'turn': int(g.turn),
                'own_alive': int(sum(1 for m in g.battle.teams[viewer].members if m.hp > 0)),
                'is_pending': int(bool(pending)),
                'tac_score': float(evaluate_state_v3(g, viewer)),
            })

        if source == 'search':
            a_a = ag_a.select_action(g, actor_side, env.tracker, legal_cmds[actor_side], deterministic=True)
            a_o = ag_o.select_action(g, opp_side, env.tracker, legal_cmds[opp_side], deterministic=True)
            sim_errs += int(ag_a.last_search_info.get('sim_errs', 0)) + int(ag_o.last_search_info.get('sim_errs', 0))
        else:
            pub_a = extract_public_obs_v3(g, actor_side, env.tracker, version=obs_ver)
            o_a = collate_public_obs_v3([pub_a], device='cpu')
            mk_a = torch.tensor([masks[actor_side]], dtype=torch.bool, device='cpu')
            act_a, _, _, h_pol_a, _ = actor.act(o_a, None, mk_a, h_pol_a, deterministic=True)
            a_a = int(act_a.item())

            pub_o = extract_public_obs_v3(g, opp_side, env.tracker, version=opp_obs_ver)
            o_o = collate_public_obs_v3([pub_o], device='cpu')
            mk_o = torch.tensor([masks[opp_side]], dtype=torch.bool, device='cpu')
            act_o, _, _, h_pol_o, _ = opp.act(o_o, None, mk_o, h_pol_o, deterministic=True)
            a_o = int(act_o.item())

        a0, a1 = (a_a, a_o) if actor_side == 0 else (a_o, a_a)
        _, _, _, _, done, info = env.step(a0, a1)
        step_idx += 1

    winner = int(info['winner'])
    term_reason = _term_reason_from_game(env.game, winner)
    all_feats, all_labels, all_vpriv, all_weights = [], [], [], []
    all_turns, all_steps, all_alive, all_pending, all_tac, all_side = [], [], [], [], [], []
    for viewer in (0, 1):
        lbl = _label_for_viewer(winner, viewer)
        w_arr = compute_view_step_weights(len(feats_buf[viewer]), view_weight=0.5)
        all_feats.extend(feats_buf[viewer])
        all_labels.extend([lbl] * len(feats_buf[viewer]))
        all_vpriv.extend(vpriv_buf[viewer])
        all_weights.extend(w_arr.tolist())
        all_side.extend([viewer] * len(feats_buf[viewer]))
        for m in meta_buf[viewer]:
            all_turns.append(m['turn'])
            all_steps.append(m['step_idx'])
            all_alive.append(m['own_alive'])
            all_pending.append(m['is_pending'])
            all_tac.append(m['tac_score'])

    return {
        'game_id': f'{source}_{g_seed}_s{actor_side}',
        'source': source,
        'seed': int(g_seed),
        'actor_side': int(actor_side),
        'split': split_name,
        'winner': winner,
        'term_reason': term_reason,
        'turns': int(info['turn']),
        'sim_errs': int(sim_errs),
        'feats': np.stack(all_feats, axis=0).astype(np.float32),
        'labels': np.asarray(all_labels, dtype=np.float32),
        'v_priv': np.asarray(all_vpriv, dtype=np.float32),
        'weights': np.asarray(all_weights, dtype=np.float32),
        'turns_arr': np.asarray(all_turns, dtype=np.int16),
        'steps_arr': np.asarray(all_steps, dtype=np.int16),
        'alive_arr': np.asarray(all_alive, dtype=np.int8),
        'pending_arr': np.asarray(all_pending, dtype=np.int8),
        'tac_arr': np.asarray(all_tac, dtype=np.float32),
        'side_arr': np.asarray(all_side, dtype=np.int8),
    }


def collect_public_value_dataset_generic(
    *,
    run_dir: str | Path,
    actor_path: str | Path,
    opp_path: str | Path,
    critic_path: str | Path | None = None,
    obs_version: str = 'b99',
    opp_obs_version: str = 'legacy',
    seed_plan: dict[str, Any],
    max_turns: int = 100,
    workers: int = 4,
    batch_seeds: int = 16,
) -> dict[str, Any]:
    out_dir = Path(run_dir) / 'value_data'
    out_dir.mkdir(parents=True, exist_ok=True)
    pub_obs_ver = public_obs_version_for(obs_version)
    actor_sha = compute_file_sha256(actor_path)
    opp_sha = compute_file_sha256(opp_path)
    critic_sha = compute_file_sha256(critic_path) if critic_path else ''
    cfg = {
        'actor_path': str(actor_path),
        'opp_path': str(opp_path),
        'critic_path': str(critic_path) if critic_path else '',
        'obs_version': obs_version,
        'opp_obs_version': opp_obs_version,
        'public_obs_version': pub_obs_ver,
        'max_turns': int(max_turns),
    }
    t0 = time.perf_counter()
    total_games = total_steps = total_errs = 0
    shards = []
    for source, seeds in (('raw', seed_plan['raw_seeds']), ('search', seed_plan['search_seeds'])):
        if not seeds:
            continue
        for b_start in range(0, len(seeds), batch_seeds):
            b_seeds = seeds[b_start:b_start + batch_seeds]
            shard_p = out_dir / f'{source}_b{b_start // batch_seeds:02d}.npz'
            meta_p = out_dir / f'{source}_b{b_start // batch_seeds:02d}.json'
            if shard_p.is_file() and meta_p.is_file():
                m = json.loads(meta_p.read_text(encoding='utf-8'))
                if (
                    m.get('actor_sha256') == actor_sha
                    and m.get('opp_sha256') == opp_sha
                    and m.get('critic_sha256', '') == critic_sha
                    and m.get('public_obs_version') == pub_obs_ver
                    and m.get('seeds') == b_seeds
                ):
                    total_games += int(m['num_games'])
                    total_steps += int(m['num_steps'])
                    total_errs += int(m['sim_errs'])
                    shards.append(shard_p.name)
                    continue
            tasks = [(source, sd, sd_side, seed_plan['seed_to_split'][str(sd)]) for sd in b_seeds for sd_side in (0, 1)]
            if workers <= 1 or len(tasks) <= 1:
                _init_generic_worker(cfg)
                results = [_collect_one_game_generic(t) for t in tasks]
            else:
                results = []
                with ProcessPoolExecutor(max_workers=workers, initializer=_init_generic_worker, initargs=(cfg,)) as ex:
                    futs = [ex.submit(_collect_one_game_generic, t) for t in tasks]
                    for f in as_completed(futs):
                        results.append(f.result())
            results.sort(key=lambda r: (r['seed'], r['actor_side']))
            g_idx_list = []
            game_rows = []
            for gi, r in enumerate(results):
                n_r = int(r['feats'].shape[0])
                g_idx_list.append(np.full((n_r,), gi, dtype=np.int16))
                game_rows.append({
                    'game_id': r['game_id'], 'source': r['source'], 'seed': r['seed'],
                    'actor_side': r['actor_side'], 'split': r['split'],
                    'winner': r['winner'], 'term_reason': r['term_reason'],
                    'turns': r['turns'], 'sim_errs': r['sim_errs'], 'num_view_steps': n_r,
                })
            np.savez_compressed(
                str(shard_p),
                feats=np.concatenate([r['feats'] for r in results], axis=0),
                labels=np.concatenate([r['labels'] for r in results], axis=0),
                v_priv=np.concatenate([r['v_priv'] for r in results], axis=0),
                weights=np.concatenate([r['weights'] for r in results], axis=0),
                turns=np.concatenate([r['turns_arr'] for r in results], axis=0),
                steps=np.concatenate([r['steps_arr'] for r in results], axis=0),
                alive=np.concatenate([r['alive_arr'] for r in results], axis=0),
                pending=np.concatenate([r['pending_arr'] for r in results], axis=0),
                tac=np.concatenate([r['tac_arr'] for r in results], axis=0),
                side=np.concatenate([r['side_arr'] for r in results], axis=0),
                game_idx=np.concatenate(g_idx_list, axis=0),
                game_rows_json=np.array(json.dumps(game_rows, ensure_ascii=False)),
            )
            b_steps = sum(int(r['feats'].shape[0]) for r in results)
            b_errs = sum(int(r['sim_errs']) for r in results)
            meta = {
                'shard': shard_p.name, 'source': source, 'seeds': b_seeds,
                'num_games': len(results), 'num_steps': b_steps, 'sim_errs': b_errs,
                'actor_sha256': actor_sha, 'opp_sha256': opp_sha, 'critic_sha256': critic_sha,
                'obs_version': obs_version, 'public_obs_version': pub_obs_ver,
            }
            meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
            total_games += len(results)
            total_steps += b_steps
            total_errs += b_errs
            shards.append(shard_p.name)
            print(f'[CollectV4] {shard_p.name} games={len(results)} steps={b_steps} sim_errs={b_errs} elapsed={time.perf_counter()-t0:.1f}s', flush=True)
    manifest = {
        'obs_version': obs_version, 'public_obs_version': pub_obs_ver,
        'actor_sha256': actor_sha, 'opp_sha256': opp_sha, 'critic_sha256': critic_sha,
        'total_games': total_games, 'total_steps': total_steps, 'sim_errs': total_errs,
        'shards': shards, 'elapsed_s': round(time.perf_counter() - t0, 1),
    }
    (out_dir / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return manifest


def fit_monotonic_platt(v_priv: np.ndarray, y_true: np.ndarray, weights: np.ndarray, *, steps: int = 300, lr: float = 0.05) -> dict[str, float]:
    """在有限 v_priv 上拟合严格单调递增 Platt 校准: p = sigmoid(softplus(raw_a) * v_priv + b)。"""
    mask = np.isfinite(v_priv) & np.isfinite(y_true) & (weights > 0)
    if int(mask.sum()) < 8:
        return {'a': 1.0, 'b': 0.0, 'valid_steps': int(mask.sum()), 'fitted': False}
    vx = torch.tensor(v_priv[mask], dtype=torch.float64)
    yt = torch.tensor(y_true[mask], dtype=torch.float64)
    wt = torch.tensor(weights[mask], dtype=torch.float64)
    wt = wt / wt.sum().clamp(min=1e-12)
    raw_a = torch.tensor(0.54, dtype=torch.float64, requires_grad=True)  # softplus(0.54) ~= 1.0
    b = torch.tensor(0.0, dtype=torch.float64, requires_grad=True)
    opt = torch.optim.Adam([raw_a, b], lr=lr)
    for _ in range(steps):
        a = torch.nn.functional.softplus(raw_a) + 1e-4
        logits = a * vx + b
        loss = (torch.nn.functional.binary_cross_entropy_with_logits(logits, yt, reduction='none') * wt).sum()
        opt.zero_grad()
        loss.backward()
        opt.step()
    with torch.no_grad():
        a_val = float((torch.nn.functional.softplus(raw_a) + 1e-4).item())
        b_val = float(b.item())
    return {'a': round(a_val, 6), 'b': round(b_val, 6), 'valid_steps': int(mask.sum()), 'fitted': True}


def apply_platt(v_priv: np.ndarray, cal: dict[str, Any]) -> np.ndarray:
    a = float(cal.get('a', 1.0))
    b = float(cal.get('b', 0.0))
    out = np.full(v_priv.shape, np.nan, dtype=np.float32)
    m = np.isfinite(v_priv)
    if m.any():
        z = np.clip(a * v_priv[m].astype(np.float64) + b, -20.0, 20.0)
        out[m] = (1.0 / (1.0 + np.exp(-z))).astype(np.float32)
    return out


@torch.no_grad()
def load_extra_distill_b99_as_value_samples(
    distill_dir: str | Path,
    actor: nn.Module,
    *,
    obs_version: str = 'b99',
    device: str = 'cpu',
    split_seed: int = 42,
) -> dict[str, dict[str, np.ndarray]]:
    """兼容读取 v4_b99_1 蒸馏分片（如 data_320g），用冻结 Actor 按局推进抽取公开 GRU 特征。"""
    from ai_v3.distill_schema_v3 import load_distill_shard
    dd = Path(distill_dir)
    shards = sorted(dd.glob('shard_*.npz'))
    if not shards:
        raise FileNotFoundError(f'{dd} 下未找到 shard_*.npz')
    ep_groups: dict[Any, list[dict]] = {}
    for sf in shards:
        recs, _ = load_distill_shard(sf)
        for r in recs:
            fo = r.get('final_outcome')
            if fo is None or not math.isfinite(float(fo)):
                continue
            ep_id = int(r.get('episode_id', -1))
            ep_groups.setdefault(ep_id, []).append(r)
    ep_ids = sorted(ep_groups.keys())
    rng = random.Random(split_seed)
    rng.shuffle(ep_ids)
    n = len(ep_ids)
    n_val = max(1, round(n * 0.125)) if n >= 3 else (1 if n == 2 else 0)
    n_ho = max(1, round(n * 0.125)) if n >= 3 else 0
    ep_split: dict[int, str] = {}
    for eid in ep_ids[:max(1, n - n_val - n_ho)]:
        ep_split[eid] = 'train'
    for eid in ep_ids[max(1, n - n_val - n_ho):max(1, n - n_val - n_ho) + n_val]:
        ep_split[eid] = 'val'
    for eid in ep_ids[max(1, n - n_val - n_ho) + n_val:]:
        ep_split[eid] = 'holdout'

    buckets: dict[str, dict[str, list]] = {
        sp: {'feats': [], 'labels': [], 'v_priv': [], 'weights': [], 'turns': [], 'alive': [], 'pending': [], 'tac': [], 'is_search': [], 'term_nat': [], 'term_cap': [], 'game_ids': []}
        for sp in ('train', 'val', 'holdout')
    }
    for eid in sorted(ep_groups.keys()):
        rows = sorted(ep_groups[eid], key=lambda x: int(x.get('step_idx', 0)))
        obs_list = [(r.get('obs_views') or {}).get(obs_version, r['obs']) for r in rows]
        obs_b = collate_public_obs_v3(obs_list, device=device)
        emb, _ = actor.encode_public_with_tokens(obs_b)
        feat_seq = actor._run_gru_by_episodes(emb, torch.zeros(len(rows), dtype=torch.long, device=device))
        feat_np = feat_seq.cpu().numpy().astype(np.float32)
        lbl = float(np.clip(0.5 * (float(rows[0]['final_outcome']) + 1.0), 0.0, 1.0))
        trsn = str(rows[0].get('terminal_reason') or '')
        b = buckets[ep_split[eid]]
        n_r = len(rows)
        b['feats'].append(feat_np)
        b['labels'].append(np.full((n_r,), lbl, dtype=np.float32))
        b['v_priv'].append(np.full((n_r,), np.nan, dtype=np.float32))
        b['weights'].append(compute_view_step_weights(n_r, view_weight=1.0))
        b['turns'].append(np.asarray([int(r.get('step_idx', i)) for i, r in enumerate(rows)], dtype=np.int16))
        b['alive'].append(np.full((n_r,), 6, dtype=np.int8))
        b['pending'].append(np.zeros((n_r,), dtype=np.int8))
        b['tac'].append(np.zeros((n_r,), dtype=np.float32))
        b['is_search'].append(np.ones((n_r,), dtype=np.int8))
        b['term_nat'].append(np.full((n_r,), 1 if trsn in ('natural_ko', 'natural_draw') else 0, dtype=np.int8))
        b['term_cap'].append(np.full((n_r,), 1 if trsn in ('max_turns_adjudication', 'max_turns_draw') else 0, dtype=np.int8))
        b['game_ids'].append(np.full((n_r,), f'distill_{eid}', dtype=object))

    out: dict[str, dict[str, np.ndarray]] = {}
    for sp, b in buckets.items():
        if b['feats']:
            out[sp] = {k: np.concatenate(v, axis=0) for k, v in b.items()}
    return out


def _load_value_splits_generic(value_data_dir: str | Path) -> dict[str, dict[str, np.ndarray]]:
    vd = Path(value_data_dir)
    shards = sorted(vd.glob('*.npz'))
    if not shards:
        raise FileNotFoundError(f'{vd} 下未找到价值数据分片')
    buckets: dict[str, dict[str, list]] = {
        sp: {'feats': [], 'labels': [], 'v_priv': [], 'weights': [], 'turns': [], 'alive': [], 'pending': [], 'tac': [], 'is_search': [], 'term_nat': [], 'term_cap': [], 'game_ids': []}
        for sp in ('train', 'val', 'holdout')
    }
    for sf in shards:
        d = np.load(str(sf), allow_pickle=False)
        game_rows = json.loads(str(d['game_rows_json']))
        g_idx = d['game_idx']
        has_vp = 'v_priv' in d.files
        for gi, gr in enumerate(game_rows):
            sp = gr['split']
            if sp not in buckets:
                continue
            m = (g_idx == gi)
            n_m = int(m.sum())
            b = buckets[sp]
            b['feats'].append(d['feats'][m])
            b['labels'].append(d['labels'][m])
            b['v_priv'].append(d['v_priv'][m] if has_vp else np.full((n_m,), np.nan, dtype=np.float32))
            b['weights'].append(d['weights'][m])
            b['turns'].append(d['turns'][m])
            b['alive'].append(d['alive'][m])
            b['pending'].append(d['pending'][m])
            b['tac'].append(d['tac'][m])
            b['is_search'].append(np.full((n_m,), 1 if gr['source'] == 'search' else 0, dtype=np.int8))
            b['term_nat'].append(np.full((n_m,), 1 if gr['term_reason'] in ('natural_ko', 'natural_draw') else 0, dtype=np.int8))
            b['term_cap'].append(np.full((n_m,), 1 if gr['term_reason'] in ('max_turns_adjudication', 'max_turns_draw') else 0, dtype=np.int8))
            b['game_ids'].append(np.full((n_m,), gr['game_id'], dtype=object))
    return {sp: {k: np.concatenate(v, axis=0) for k, v in b.items()} for sp, b in buckets.items() if b['feats']}


def train_public_value_head_generic(
    *,
    run_dir: str | Path,
    actor_path: str | Path,
    obs_version: str = 'b99',
    outcome_mix_lambda: float = 1.0,
    extra_distill_dir: str | Path | None = None,
    seed: int = 42,
    lr: float = 1e-3,
    weight_decay: float = 1e-4,
    batch_size: int = 512,
    max_epochs: int = 20,
    patience: int = 4,
    hidden_dim: int = 128,
    device: str = 'cpu',
) -> dict[str, Any]:
    torch.manual_seed(seed)
    np.random.seed(seed)
    rng = np.random.default_rng(seed)
    lam = float(outcome_mix_lambda)
    if not (0.0 <= lam <= 1.0):
        raise ValueError(f'outcome_mix_lambda 必须在 [0, 1]: {lam}')

    rd = Path(run_dir)
    pub_obs_ver = public_obs_version_for(obs_version)
    actor = load_actor_bundle_v3(actor_path, device=device)
    actor.eval()
    for p in actor.parameters():
        p.requires_grad_(False)
    actor_state_sha = compute_actor_state_sha256(actor)
    actor_file_sha = compute_file_sha256(actor_path)
    actor_before = {k: v.detach().clone() for k, v in actor.state_dict().items()}

    splits = _load_value_splits_generic(rd / 'value_data')
    if extra_distill_dir:
        extra = load_extra_distill_b99_as_value_samples(extra_distill_dir, actor, obs_version=obs_version, device=device, split_seed=seed)
        for sp, ed in extra.items():
            if sp in splits:
                splits[sp] = {k: np.concatenate([splits[sp][k], ed[k]], axis=0) for k in splits[sp]}
            else:
                splits[sp] = ed

    tr = splits['train']
    va = splits.get('val', tr)
    ho = splits.get('holdout', va)

    # 仅在 train 集有限 v_priv 上拟合单调 Platt 校准
    platt_cal = fit_monotonic_platt(tr['v_priv'], tr['labels'], tr['weights'])
    p_priv_tr = apply_platt(tr['v_priv'], platt_cal)
    use_mix = (lam < 1.0) and np.isfinite(p_priv_tr).any()
    if use_mix:
        y_target_tr = np.where(np.isfinite(p_priv_tr), lam * tr['labels'] + (1.0 - lam) * p_priv_tr, tr['labels']).astype(np.float32)
    else:
        y_target_tr = tr['labels'].astype(np.float32)

    val_priv_metrics = None
    if np.isfinite(va['v_priv']).any():
        p_priv_va = apply_platt(va['v_priv'], platt_cal)
        m_vp = np.isfinite(p_priv_va)
        val_priv_metrics = _weighted_calibration_metrics(p_priv_va[m_vp], va['labels'][m_vp], va['weights'][m_vp])

    in_dim = int(tr['feats'].shape[1])
    assert in_dim == int(actor.hidden_dim), f'特征维度 {in_dim} != actor.hidden_dim {actor.hidden_dim}'
    head = PublicValueHeadV3(in_dim=in_dim, hidden_dim=hidden_dim, obs_version=obs_version).to(device)
    opt = torch.optim.AdamW(head.parameters(), lr=lr, weight_decay=weight_decay)
    criterion = nn.BCEWithLogitsLoss(reduction='none')

    x_tr = torch.from_numpy(tr['feats']).to(device)
    y_tr = torch.from_numpy(y_target_tr).to(device)
    w_tr = torch.from_numpy(tr['weights']).to(device)
    x_va = torch.from_numpy(va['feats']).to(device)
    train_mean = float((tr['weights'].astype(np.float64) * tr['labels'].astype(np.float64)).sum() / max(1e-12, float(tr['weights'].sum())))

    best_brier = 1e9
    best_epoch = 0
    best_state = copy.deepcopy(head.state_dict())
    no_imp = 0
    history = []
    for ep in range(1, max_epochs + 1):
        head.train()
        order = rng.permutation(len(x_tr))
        ep_loss = ep_w = 0.0
        for st in range(0, len(order), batch_size):
            idx = torch.from_numpy(order[st:st + batch_size]).to(device)
            xb, yb, wb = x_tr[idx], y_tr[idx], w_tr[idx]
            logits = head(xb)
            loss = (criterion(logits, yb) * wb).sum() / wb.sum().clamp(min=1e-12)
            opt.zero_grad()
            loss.backward()
            opt.step()
            bw = float(wb.sum().item())
            ep_loss += float(loss.item()) * bw
            ep_w += bw
        head.eval()
        with torch.no_grad():
            p_va = torch.sigmoid(head(x_va)).cpu().numpy()
        m_va = _weighted_calibration_metrics(p_va, va['labels'], va['weights'])
        cur_brier = float(m_va['brier'])
        history.append({'epoch': ep, 'train_bce': round(ep_loss / max(1e-12, ep_w), 5), 'val_brier': cur_brier, 'val_bce': m_va['bce'], 'val_ece': m_va['ece_10bin']})
        print(f"[PubValV4 Ep {ep:02d}/{max_epochs:02d}] train_bce={ep_loss/max(1e-12,ep_w):.5f} val_brier={cur_brier:.5f} val_bce={m_va['bce']:.5f} val_ece={m_va['ece_10bin']:.5f}", flush=True)
        if cur_brier < best_brier:
            best_brier = cur_brier
            best_epoch = ep
            best_state = copy.deepcopy(head.state_dict())
            no_imp = 0
        else:
            no_imp += 1
            if no_imp >= patience:
                break

    head.load_state_dict(best_state)
    head.eval()
    for k, v in actor.state_dict().items():
        if not torch.equal(v, actor_before[k]):
            raise RuntimeError(f'冻结 Actor 参数意外改变: {k}')
    assert compute_actor_state_sha256(actor) == actor_state_sha

    with torch.no_grad():
        p_tr = torch.sigmoid(head(x_tr)).cpu().numpy()
        p_va = torch.sigmoid(head(x_va)).cpu().numpy()
        p_ho = torch.sigmoid(head(torch.from_numpy(ho['feats']).to(device))).cpu().numpy()

    offline = {
        'best_epoch': best_epoch,
        'best_val_brier': best_brier,
        'obs_version': obs_version,
        'public_obs_version': pub_obs_ver,
        'outcome_mix_lambda': lam,
        'platt_calibrator': platt_cal,
        'val_calibrated_v_priv': val_priv_metrics,
        'actor_file_sha256': actor_file_sha,
        'actor_state_sha256': actor_state_sha,
        'train_mean_label': round(train_mean, 4),
        'train_overall': _weighted_calibration_metrics(p_tr, tr['labels'], tr['weights']),
        'val': _evaluate_split_slices(va, p_va, train_mean),
        'holdout': _evaluate_split_slices(ho, p_ho, train_mean),
        'history': history,
    }
    head_path = rd / 'public_value_head.pt'
    save_public_value_head(
        head_path, head,
        meta={
            'actor_arch': actor.arch,
            'actor_file_sha256': actor_file_sha,
            'actor_state_sha256': actor_state_sha,
            'obs_version': obs_version,
            'public_obs_version': pub_obs_ver,
            'platt_calibrator': platt_cal,
            'outcome_mix_lambda': lam,
            'split_summary': {sp: {'steps': int(len(splits[sp]['labels'])), 'effective_games': round(float(splits[sp]['weights'].sum()), 2)} for sp in splits},
            'train_config': {'seed': seed, 'lr': lr, 'weight_decay': weight_decay, 'batch_size': batch_size, 'max_epochs': max_epochs, 'patience': patience, 'hidden_dim': hidden_dim},
            'metrics': {'best_epoch': best_epoch, 'val_brier': best_brier, 'holdout_brier': offline['holdout']['overall']['brier']},
        },
    )
    reloaded, _ = load_public_value_head(
        head_path, expected_actor=actor, expected_actor_path=actor_path,
        expected_obs_version=pub_obs_ver, device=device,
    )
    with torch.no_grad():
        sx = torch.from_numpy(ho['feats'][:min(32, len(ho['feats']))]).to(device)
        diff = float((head(sx) - reloaded(sx)).abs().max().item())
    if diff > 1e-6:
        raise RuntimeError(f'公开价值头重载复现误差超限: {diff}')
    offline['reload_max_abs_diff'] = diff
    offline['public_value_head_sha256'] = compute_file_sha256(head_path)
    (rd / '价值头离线指标.json').write_text(json.dumps(offline, ensure_ascii=False, indent=2), encoding='utf-8')
    return offline


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    import os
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


def _atomic_save_public_value_head(path: Path, head: PublicValueHeadV3, *, meta: dict[str, Any]) -> Path:
    import os
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + '.tmp')
    try:
        save_public_value_head(tmp_path, head, meta=meta)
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
    return path


def _roc_auc_binary(labels: np.ndarray, probs: np.ndarray) -> float | None:
    """在决胜负样本（label != 0.5）上计算精确秩检验 AUROC。"""
    y = np.asarray(labels, dtype=np.float64)
    p = np.asarray(probs, dtype=np.float64)
    decisive = (y == 0.0) | (y == 1.0)
    if not decisive.any():
        return None
    yt = (y[decisive] > 0.5).astype(np.int64)
    ys = p[decisive]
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
    return float((float(ranks[yt == 1].sum()) - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg))


def _evaluate_selfplay_pv_split(
    probs: np.ndarray,
    labels: np.ndarray,
    weights: np.ndarray,
    turn_idx: np.ndarray,
) -> dict[str, Any]:
    def _one(mask: np.ndarray) -> dict[str, Any] | None:
        if not mask.any():
            return None
        m = _weighted_calibration_metrics(probs[mask], labels[mask], weights[mask])
        auc = _roc_auc_binary(labels[mask], probs[mask])
        m['auroc'] = round(auc, 5) if auc is not None else None
        return m

    t1 = np.asarray(turn_idx, dtype=np.int64) + 1  # turn_idx 为 0-based -> 1-based 回合号
    return {
        'overall': _one(np.ones(len(probs), dtype=bool)),
        'turn_1_15': _one((t1 >= 1) & (t1 <= 15)),
        'turn_16_35': _one((t1 >= 16) & (t1 <= 35)),
        'turn_36_plus': _one(t1 >= 36),
    }


def train_public_value_from_selfplay_shards(
    *,
    run_dir: str | Path,
    actor_path: str | Path,
    data_dir: str | Path,
    obs_version: str = 'b99',
    root_value_aux_weight: float = 0.0,
    seed: int = 42,
    lr: float = 1e-3,
    weight_decay: float = 1e-4,
    batch_size: int = 512,
    max_epochs: int = 20,
    patience: int = 5,
    hidden_dim: int = 128,
    device: str = 'cpu',
) -> dict[str, Any]:
    """Batch 108a Track B: 直接从 Batch 107b 分片目录训练冻结 Actor 上的 PublicValueHeadV3。"""
    from ai_v3.calibrate_opp_heads_v3 import extract_frozen_selfplay_features, validate_train_val_disjoint

    torch.manual_seed(seed)
    np.random.seed(seed)
    rng = np.random.default_rng(seed)
    aux_w = float(root_value_aux_weight)
    if aux_w < 0.0:
        raise ValueError(f'root_value_aux_weight 必须 >= 0: {aux_w}')

    rd = Path(run_dir)
    rd.mkdir(parents=True, exist_ok=True)
    pub_obs_ver = public_obs_version_for(obs_version)
    actor = load_actor_bundle_v3(actor_path, device=device)
    actor.eval()
    for p in actor.parameters():
        p.requires_grad_(False)
    actor_state_sha = compute_actor_state_sha256(actor)
    actor_file_sha = compute_file_sha256(actor_path)
    actor_before = {k: v.detach().cpu().clone() for k, v in actor.state_dict().items()}

    print(f'[PubVal-B108a] Extracting frozen GRU features from {data_dir} ...', flush=True)
    cache = extract_frozen_selfplay_features(data_dir, actor, device=device)
    validate_train_val_disjoint(cache['game_id'], cache['is_val'], label='PubValSelfplayShards')

    # 按每条 (game_id, side) 轨迹等权分配 0.5（每局双视角合计权重 1.0）
    weights_all = np.zeros((len(cache['episode_id']),), dtype=np.float32)
    ep_ids = cache['episode_id']
    uniq_eps = np.unique(ep_ids)
    for eid in uniq_eps:
        m = ep_ids == eid
        weights_all[m] = compute_view_step_weights(int(m.sum()), view_weight=0.5)

    is_val = np.asarray(cache['is_val'], dtype=bool)
    tr_m = ~is_val
    va_m = is_val

    in_dim = int(cache['feat'].shape[1])
    assert in_dim == int(actor.hidden_dim), f'特征维度 {in_dim} != actor.hidden_dim {actor.hidden_dim}'
    head = PublicValueHeadV3(in_dim=in_dim, hidden_dim=hidden_dim, obs_version=obs_version).to(device)
    opt = torch.optim.AdamW(head.parameters(), lr=lr, weight_decay=weight_decay)
    bce_fn = nn.BCEWithLogitsLoss(reduction='none')

    x_tr = torch.from_numpy(cache['feat'][tr_m]).to(device)
    y_tr = torch.from_numpy(cache['outcome'][tr_m].astype(np.float32)).to(device)
    w_tr = torch.from_numpy(weights_all[tr_m]).to(device)
    rv_tr = torch.from_numpy(np.clip(cache['search_root_value'][tr_m].astype(np.float32), -PUBLIC_VALUE_LEAF_SCALE, PUBLIC_VALUE_LEAF_SCALE)).to(device)

    x_va = torch.from_numpy(cache['feat'][va_m]).to(device)
    y_va_np = cache['outcome'][va_m].astype(np.float32)
    w_va_np = weights_all[va_m]
    t_va_np = cache['turn_idx'][va_m]

    best_brier = 1e9
    best_epoch = 0
    best_state = copy.deepcopy(head.state_dict())
    no_imp = 0
    history = []

    for ep in range(1, max_epochs + 1):
        head.train()
        order = rng.permutation(len(x_tr))
        ep_loss = ep_w = 0.0
        for st in range(0, len(order), batch_size):
            idx = torch.from_numpy(order[st : st + batch_size]).to(device)
            xb, yb, wb = x_tr[idx], y_tr[idx], w_tr[idx]
            logits = head(xb)
            w_sum = wb.sum().clamp(min=1e-12)
            loss = (bce_fn(logits, yb) * wb).sum() / w_sum
            if aux_w > 0.0:
                v_leaf = PUBLIC_VALUE_LEAF_SCALE * (2.0 * torch.sigmoid(logits) - 1.0)
                loss = loss + aux_w * ((v_leaf - rv_tr[idx]) ** 2 * wb).sum() / w_sum
            opt.zero_grad()
            loss.backward()
            opt.step()
            bw = float(wb.sum().item())
            ep_loss += float(loss.item()) * bw
            ep_w += bw

        head.eval()
        with torch.no_grad():
            p_va = torch.sigmoid(head(x_va)).cpu().numpy()
        m_va = _weighted_calibration_metrics(p_va, y_va_np, w_va_np)
        auc_va = _roc_auc_binary(y_va_np, p_va)
        cur_brier = float(m_va['brier'])
        rec = {
            'epoch': ep,
            'train_loss': round(ep_loss / max(1e-12, ep_w), 5),
            'val_brier': cur_brier,
            'val_bce': m_va['bce'],
            'val_ece': m_va['ece_10bin'],
            'val_auroc': round(auc_va, 5) if auc_va is not None else None,
            'val_mean_pred': m_va['mean_pred'],
        }
        history.append(rec)
        print(
            f"[PubVal-B108a Ep {ep:02d}/{max_epochs:02d}] train_loss={rec['train_loss']:.5f} "
            f"val_brier={cur_brier:.5f} val_bce={m_va['bce']:.5f} val_auroc={rec['val_auroc']} val_mean_pred={m_va['mean_pred']:.4f}",
            flush=True,
        )
        if cur_brier < best_brier:
            best_brier = cur_brier
            best_epoch = ep
            best_state = copy.deepcopy(head.state_dict())
            no_imp = 0
        else:
            no_imp += 1
            if no_imp >= patience:
                break

    head.load_state_dict(best_state)
    head.eval()
    for k, v in actor.state_dict().items():
        if not torch.equal(v.detach().cpu(), actor_before[k]):
            raise RuntimeError(f'冻结 Actor 参数意外改变: {k}')
    assert compute_actor_state_sha256(actor) == actor_state_sha

    with torch.no_grad():
        p_tr = torch.sigmoid(head(x_tr)).cpu().numpy()
        p_va = torch.sigmoid(head(x_va)).cpu().numpy()

    tr_slices = _evaluate_selfplay_pv_split(p_tr, cache['outcome'][tr_m], weights_all[tr_m], cache['turn_idx'][tr_m])
    va_slices = _evaluate_selfplay_pv_split(p_va, y_va_np, w_va_np, t_va_np)

    head_path = rd / 'best_pv_b108a.pt'
    _atomic_save_public_value_head(
        head_path, head,
        meta={
            'actor_arch': actor.arch,
            'actor_file_sha256': actor_file_sha,
            'actor_state_sha256': actor_state_sha,
            'obs_version': obs_version,
            'public_obs_version': pub_obs_ver,
            'outcome_mix_lambda': 1.0,
            'split_summary': {
                'train': {'games': len(set(int(x) for x in cache['game_id'][tr_m].tolist())), 'steps': int(tr_m.sum())},
                'val': {'games': len(set(int(x) for x in cache['game_id'][va_m].tolist())), 'steps': int(va_m.sum())},
            },
            'train_config': {
                'data_dir': str(data_dir), 'seed': seed, 'lr': lr, 'weight_decay': weight_decay,
                'batch_size': batch_size, 'max_epochs': max_epochs, 'patience': patience,
                'hidden_dim': hidden_dim, 'root_value_aux_weight': aux_w,
            },
            'metrics': {'best_epoch': best_epoch, 'val_brier': best_brier, 'val_auroc': va_slices['overall']['auroc']},
        },
    )
    reloaded, _ = load_public_value_head(
        head_path, expected_actor=actor, expected_actor_path=actor_path,
        expected_obs_version=pub_obs_ver, device=device,
    )
    with torch.no_grad():
        sx = x_va[:min(32, len(x_va))]
        diff = float((head(sx) - reloaded(sx)).abs().max().item())
    if diff > 1e-6:
        raise RuntimeError(f'公开价值头重载复现误差超限: {diff}')

    metrics = {
        'best_epoch': best_epoch,
        'best_val_brier': best_brier,
        'obs_version': obs_version,
        'public_obs_version': pub_obs_ver,
        'root_value_aux_weight': aux_w,
        'actor_file_sha256': actor_file_sha,
        'actor_state_sha256': actor_state_sha,
        'head_path': str(head_path),
        'head_sha256': compute_file_sha256(head_path),
        'reload_max_abs_diff': diff,
        'train': tr_slices,
        'val': va_slices,
        'history': history,
    }
    _atomic_write_json(rd / 'metrics_pv.json', metrics)
    return metrics


def main(argv=None) -> None:
    import argparse
    p = argparse.ArgumentParser(description='Batch 103/108a 通用 V4 b99 公开价值头采集与训练 CLI')
    p.add_argument('--run-dir', required=True, type=str)
    p.add_argument('--actor-checkpoint', required=True, type=str)
    p.add_argument('--data-dir', type=str, default='')
    p.add_argument('--root-value-aux-weight', type=float, default=0.0)
    p.add_argument('--opp-checkpoint', type=str, default='')
    p.add_argument('--critic-checkpoint', type=str, default='')
    p.add_argument('--obs-version', choices=('legacy', 'b95', 'b99'), default='b99')
    p.add_argument('--opp-obs-version', choices=('legacy', 'b95', 'b99'), default='legacy')
    p.add_argument('--extra-distill-dir', type=str, default='')
    p.add_argument('--outcome-mix-lambda', type=float, default=1.0)
    p.add_argument('--raw-seed-groups', type=int, default=240)
    p.add_argument('--search-seed-groups', type=int, default=48)
    p.add_argument('--base-seed', type=int, default=900000)
    p.add_argument('--max-turns', type=int, default=100)
    p.add_argument('--workers', type=int, default=6)
    p.add_argument('--epochs', type=int, default=20)
    p.add_argument('--batch-size', type=int, default=512)
    p.add_argument('--lr', type=float, default=1e-3)
    p.add_argument('--hidden-dim', type=int, default=128)
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--device', type=str, default='cpu')
    p.add_argument('--skip-collect', action='store_true', default=False)
    args = p.parse_args(argv)

    if args.data_dir:
        train_public_value_from_selfplay_shards(
            run_dir=args.run_dir,
            actor_path=args.actor_checkpoint,
            data_dir=args.data_dir,
            obs_version=args.obs_version,
            root_value_aux_weight=args.root_value_aux_weight,
            seed=args.seed,
            lr=args.lr,
            batch_size=args.batch_size,
            max_epochs=args.epochs,
            hidden_dim=args.hidden_dim,
            device=args.device,
        )
        return

    opp_ckpt = args.opp_checkpoint or args.actor_checkpoint
    rd = Path(args.run_dir)
    rd.mkdir(parents=True, exist_ok=True)
    if not args.skip_collect:
        plan = build_v4_seed_plan(
            raw_seed_groups=args.raw_seed_groups,
            search_seed_groups=args.search_seed_groups,
            base_seed=args.base_seed,
            split_seed=args.seed,
        )
        (rd / 'seed_plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
        collect_public_value_dataset_generic(
            run_dir=rd,
            actor_path=args.actor_checkpoint,
            opp_path=opp_ckpt,
            critic_path=(args.critic_checkpoint or None),
            obs_version=args.obs_version,
            opp_obs_version=args.opp_obs_version,
            seed_plan=plan,
            max_turns=args.max_turns,
            workers=args.workers,
        )
    train_public_value_head_generic(
        run_dir=rd,
        actor_path=args.actor_checkpoint,
        obs_version=args.obs_version,
        outcome_mix_lambda=args.outcome_mix_lambda,
        extra_distill_dir=(args.extra_distill_dir or None),
        seed=args.seed,
        lr=args.lr,
        batch_size=args.batch_size,
        max_epochs=args.epochs,
        hidden_dim=args.hidden_dim,
        device=args.device,
    )


if __name__ == '__main__':
    main()
