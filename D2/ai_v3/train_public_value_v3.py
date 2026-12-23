"""Batch 94: 纯公开胜负价值数据采集（双视角、分片可续跑）、冻结训练、离线校准与同根四档复算。"""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
import copy
import json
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
from ai_v3.model_v3 import collate_public_obs_v3, load_actor_bundle_v3
from ai_v3.obs_v3 import extract_public_obs_v3
from ai_v3.public_value_v3 import (
    PUBLIC_OBS_VERSION,
    PUBLIC_VALUE_LEAF_SCALE,
    PublicValueHeadV3,
    compute_actor_state_sha256,
    compute_file_sha256,
    load_public_value_head,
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
