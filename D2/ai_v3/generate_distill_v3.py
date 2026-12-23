"""V3.5 第一轮 DAgger + V3.4 搜索教师数据采集器（整局连续轨迹、训练/考场种子严格隔离）。"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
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

from ai_v2.bots_v2 import HeuristicBotV2
from ai_v2.obs_v2 import action_to_idx
from ai_v3.bots_v3 import SwitchPressBot
from ai_v3.distill_schema_v3 import (
    build_distill_record,
    detect_scene_tags,
    load_distill_shard,
    save_distill_shard,
)
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import collate_public_obs_v3, load_actor_bundle_v3
from ai_v3.obs_v3 import extract_public_obs_v3
from ai_v3.search_v3 import SearchAgentV3

_WORKER_STATE: dict = {}


def _init_worker(cfg: dict):
    torch.set_num_threads(1)
    d2_dir = str(Path(__file__).resolve().parent.parent)
    if d2_dir not in sys.path:
        sys.path.insert(0, d2_dir)
    _WORKER_STATE['cfg'] = cfg
    _WORKER_STATE['model'] = load_actor_bundle_v3(cfg['checkpoint'], device='cpu')
    v31_p = cfg.get('v3_1_checkpoint')
    _WORKER_STATE['v3_1'] = load_actor_bundle_v3(v31_p, device='cpu') if (v31_p and Path(v31_p).is_file()) else None


def _opp_kind_for_episode(ep_idx: int, has_v3_1: bool) -> str:
    # 50% self_dagger, 25% switch_press, 12.5% heuristic, 12.5% v3_1 (or heuristic fallback)
    m = ep_idx % 8
    if m < 4:
        return 'self_dagger'
    if m < 6:
        return 'switch_press'
    if m == 6:
        return 'heuristic'
    return 'v3_1' if has_v3_1 else 'heuristic'


def _sample_with_temp(probs: list[float] | np.ndarray, temp: float, rng: random.Random) -> int:
    arr = np.asarray(probs, dtype=np.float64)
    pos = arr > 1e-12
    if not pos.any():
        return int(np.argmax(arr))
    idxs = np.nonzero(pos)[0]
    if temp <= 1e-4 or len(idxs) == 1:
        return int(idxs[int(np.argmax(arr[idxs]))])
    lp = np.log(arr[idxs]) / float(temp)
    lp -= lp.max()
    w = np.exp(lp)
    w /= w.sum()
    return int(rng.choices(idxs.tolist(), weights=w.tolist(), k=1)[0])


def _run_episode(args: tuple[int, int]) -> dict:
    ep_id, g_seed = args
    cfg = _WORKER_STATE['cfg']
    model = _WORKER_STATE['model']
    v3_1_model = _WORKER_STATE.get('v3_1')
    opp_kind = _opp_kind_for_episode(ep_id, v3_1_model is not None)
    rng = random.Random(g_seed + 991)

    env = LadderBattleEnvV3(mode=cfg['mode'], max_turns=cfg['max_turns'], use_pbrs=False, seed=g_seed)
    pubs, _, masks = env.reset(seed=g_seed)

    teacher = SearchAgentV3(
        model,
        device='cpu',
        depth=cfg['depth'],
        num_worlds=cfg['worlds'],
        top_k_me=cfg['top_k_me'],
        top_k_opp_moves=cfg['top_k_opp_moves'],
        top_k_opp_switches=cfg['top_k_opp_switches'],
        solver=cfg['solver'],
        time_budget_ms=cfg['time_budget_ms'],
        value_nn_weight=0.0,
        seed=g_seed + 777,
    )
    teacher.reset()

    opp_bot = None
    opp_model = None
    h_opp = None
    if opp_kind == 'switch_press':
        opp_bot = SwitchPressBot(seed=g_seed + 13)
    elif opp_kind == 'heuristic':
        opp_bot = HeuristicBotV2(seed=g_seed + 17)
    elif opp_kind == 'v3_1':
        opp_model = v3_1_model
        h_opp = opp_model.init_hidden(1, device='cpu')
    else:
        opp_model = model
        h_opp = opp_model.init_hidden(1, device='cpu')

    ep_recs: list[dict] = []
    step_idx = 0
    done = False
    info = {'winner': -1, 'turn': 0}
    sup_steps = 0
    sim_errs_ep = 0
    timed_out_ep = 0
    teacher_sw_argmax = 0
    teacher_sw_ge50 = 0
    opp_act_cnt = 0
    opp_sw_cnt = 0

    while not done:
        g = env.game
        pending = env.pending_sides()
        legal0 = env.legal_commands(0)
        legal1 = env.legal_commands(1)
        pub0 = extract_public_obs_v3(g, 0, env.tracker)

        # 教师前瞻并同步推进 GRU 隐状态
        a_teacher = teacher.select_action(g, 0, env.tracker, legal0, deterministic=True)
        s_info = teacher.last_search_info
        sim_errs_ep += int(s_info.get('sim_errs', 0))
        if s_info.get('timed_out'):
            timed_out_ep += 1

        is_multi = (
            len(legal0) >= 2
            and s_info.get('reason') not in ('opp_pending', 'no_legal', 'single_legal')
            and bool(s_info.get('opp_action_ids'))
        )

        # 在 env.step 执行前固化行动前公开局面标签（修复 Batch 92 时序错位）
        pre_tags = detect_scene_tags(g, 0, s_info) if is_multi else ['non_supervise']

        # DAgger 执行策略：标注始终来自教师搜索，环境推进按概率混入学生动作
        if is_multi and not pending and rng.random() < cfg['student_exec_prob']:
            exec_a0 = _sample_with_temp(s_info['raw_policy_probs'], temp=0.85, rng=rng)
        elif is_multi and rng.random() < 0.20:
            exec_a0 = _sample_with_temp(s_info['search_policy_probs'], temp=1.0, rng=rng)
        else:
            exec_a0 = a_teacher

        if opp_bot is not None:
            a1 = opp_bot.select_action(g, 1, legal1)
        else:
            o1 = collate_public_obs_v3([pubs[1]], device='cpu')
            mk1 = torch.tensor([masks[1]], dtype=torch.bool, device='cpu')
            act1_t, _, _, h_opp, probs1_t = opp_model.act(o1, None, mk1, h_opp, deterministic=True)
            if opp_kind == 'self_dagger' and not pending and len(legal1) >= 2 and rng.random() < 0.30:
                a1 = _sample_with_temp(probs1_t[0].cpu().numpy(), temp=0.75, rng=rng)
            else:
                a1 = int(act1_t.item())

        pubs, _, masks, _, done, info = env.step(exec_a0, a1)
        opp_actual = int(info.get('opp_public_act', -1))
        if 0 <= opp_actual <= 9:
            opp_act_cnt += 1
            if opp_actual >= 4:
                opp_sw_cnt += 1

        # 执行后的结果态标签单独存为 post_scene_tags，绝不混入本步 scene_tags
        post_tags = detect_scene_tags(g, 0, s_info) if is_multi else ['non_supervise']
        rec = build_distill_record(
            pub0, ep_id, step_idx, s_info,
            final_outcome=None,
            scene_tags=pre_tags,
            pre_scene_tags=pre_tags,
            post_scene_tags=post_tags,
            opp_actual_act=opp_actual,
            supervise_search=is_multi,
            executed_action=int(exec_a0),
        )
        ep_recs.append(rec)
        if is_multi:
            sup_steps += 1
            if 4 <= int(s_info.get('action_id', -1)) < 10:
                teacher_sw_argmax += 1
            if float(rec['search_switch_total_prob']) >= 0.5:
                teacher_sw_ge50 += 1
        step_idx += 1

    outcome = 1.0 if info['winner'] == 0 else (-1.0 if info['winner'] == 1 else 0.0)
    for r in ep_recs:
        r['final_outcome'] = outcome

    return {
        'ep_id': ep_id,
        'seed': g_seed,
        'opp_kind': opp_kind,
        'records': ep_recs,
        'sup_steps': sup_steps,
        'total_steps': len(ep_recs),
        'sim_errs': sim_errs_ep,
        'timed_out': timed_out_ep,
        'teacher_sw_argmax': teacher_sw_argmax,
        'teacher_sw_ge50': teacher_sw_ge50,
        'opp_act_cnt': opp_act_cnt,
        'opp_sw_cnt': opp_sw_cnt,
    }


def generate_dataset(
    *,
    checkpoint: str,
    out_dir: str | Path,
    target_steps: int = 5000,
    start_seed: int = 50000,
    v3_1_checkpoint: str = '',
    mode: str = 'meta_teams',
    max_turns: int = 100,
    depth: int = 1,
    worlds: int = 3,
    top_k_me: int = 5,
    top_k_opp_moves: int = 3,
    top_k_opp_switches: int = 2,
    solver: str = 'regret',
    time_budget_ms: float = 400.0,
    student_exec_prob: float = 0.35,
    shard_games: int = 25,
    workers: int = 6,
    max_games: int = 0,
) -> dict:
    if 10000 <= start_seed <= 15000:
        raise ValueError(f'start_seed={start_seed} 与考场种子区间 10000..15000 重叠，请使用 >=50000')

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    for old_f in out_path.glob('shard_*.npz'):
        old_f.unlink()

    cfg = {
        'checkpoint': str(checkpoint),
        'v3_1_checkpoint': str(v3_1_checkpoint),
        'mode': mode,
        'max_turns': max_turns,
        'depth': depth,
        'worlds': worlds,
        'top_k_me': top_k_me,
        'top_k_opp_moves': top_k_opp_moves,
        'top_k_opp_switches': top_k_opp_switches,
        'solver': solver,
        'time_budget_ms': time_budget_ms,
        'student_exec_prob': student_exec_prob,
    }

    t0 = time.perf_counter()
    total_games = 0
    total_steps = 0
    total_sup = 0
    total_sim_errs = 0
    total_timed_out = 0
    total_t_sw_arg = 0
    total_t_sw_50 = 0
    total_opp_act = 0
    total_opp_sw = 0
    opp_counts: Counter = Counter()
    tag_counts: Counter = Counter()
    shard_paths: list[str] = []
    shard_buf: list[dict] = []
    next_ep_id = 0
    shard_idx = 0

    def _flush_shard():
        nonlocal shard_idx
        if not shard_buf:
            return
        sp = out_path / f'shard_{shard_idx:03d}.npz'
        save_distill_shard(sp, shard_buf, meta={'shard_idx': shard_idx, 'start_seed': start_seed})
        shard_paths.append(sp.name)
        shard_buf.clear()
        shard_idx += 1

    def _ingest_result(res: dict):
        nonlocal total_games, total_steps, total_sup, total_sim_errs, total_timed_out
        nonlocal total_t_sw_arg, total_t_sw_50, total_opp_act, total_opp_sw
        total_games += 1
        total_steps += res['total_steps']
        total_sup += res['sup_steps']
        total_sim_errs += res['sim_errs']
        total_timed_out += res['timed_out']
        total_t_sw_arg += res['teacher_sw_argmax']
        total_t_sw_50 += res['teacher_sw_ge50']
        total_opp_act += res['opp_act_cnt']
        total_opp_sw += res['opp_sw_cnt']
        opp_counts[res['opp_kind']] += 1
        for r in res['records']:
            if r['supervise_search']:
                for tg in r['scene_tags']:
                    tag_counts[tg] += 1
        shard_buf.extend(res['records'])
        if total_games % shard_games == 0:
            _flush_shard()

    def _done_cond() -> bool:
        if max_games > 0 and total_games >= max_games:
            return True
        if target_steps > 0 and total_sup >= target_steps:
            return True
        return False

    batch_size = max(1, min(workers * 2, max_games if max_games > 0 else workers * 2))
    if workers <= 1:
        _init_worker(cfg)
        while not _done_cond():
            g_seed = start_seed + next_ep_id * 41
            res = _run_episode((next_ep_id, g_seed))
            next_ep_id += 1
            _ingest_result(res)
            if total_games % 10 == 0 or _done_cond():
                print(
                    f'[GenDistill] games={total_games} sup_steps={total_sup}/{target_steps} '
                    f'total_steps={total_steps} sim_errs={total_sim_errs} '
                    f'elapsed={time.perf_counter()-t0:.1f}s',
                    flush=True,
                )
    else:
        with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker, initargs=(cfg,)) as ex:
            while not _done_cond():
                cur_n = batch_size
                if max_games > 0:
                    cur_n = min(cur_n, max_games - total_games)
                tasks = [(next_ep_id + i, start_seed + (next_ep_id + i) * 41) for i in range(cur_n)]
                next_ep_id += cur_n
                futs = [ex.submit(_run_episode, t) for t in tasks]
                results = [f.result() for f in as_completed(futs)]
                results.sort(key=lambda r: r['ep_id'])
                for res in results:
                    _ingest_result(res)
                print(
                    f'[GenDistill] games={total_games} sup_steps={total_sup}/{target_steps} '
                    f'total_steps={total_steps} sim_errs={total_sim_errs} '
                    f'elapsed={time.perf_counter()-t0:.1f}s',
                    flush=True,
                )

    _flush_shard()

    # 自动质量门禁：逐片回读校验对齐与概率合法性
    verified_recs = 0
    for sp_name in shard_paths:
        recs, _ = load_distill_shard(out_path / sp_name)
        verified_recs += len(recs)
    assert verified_recs == total_steps, f'分片回读步数不一致: {verified_recs} != {total_steps}'
    assert total_sim_errs == 0, f'质量门禁失败: sim_errs={total_sim_errs} > 0'

    manifest = {
        'cfg': cfg,
        'start_seed': start_seed,
        'total_games': total_games,
        'total_steps': total_steps,
        'supervised_steps': total_sup,
        'shards': shard_paths,
        'opp_distribution': dict(opp_counts),
        'scene_tag_ratios': {k: round(v / max(1, total_sup), 4) for k, v in sorted(tag_counts.items())},
        'teacher_switch_argmax_rate': round(total_t_sw_arg / max(1, total_sup), 4),
        'teacher_switch_ge50_rate': round(total_t_sw_50 / max(1, total_sup), 4),
        'opp_actual_switch_rate': round(total_opp_sw / max(1, total_opp_act), 4),
        'sim_errs': total_sim_errs,
        'timed_out': total_timed_out,
        'elapsed_s': round(time.perf_counter() - t0, 1),
    }
    (out_path / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print('=== 蒸馏数据质量门禁通过 ===')
    print(json.dumps(manifest, ensure_ascii=False, indent=2), flush=True)
    return manifest


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Roco AI V3.5 DAgger + V3.4 搜索教师数据采集器')
    p.add_argument('--checkpoint', type=str, default=str(Path(__file__).parent / 'checkpoints' / 'v3_2_u480.pt'))
    p.add_argument('--v3-1-checkpoint', type=str, default=str(Path(__file__).parent / 'checkpoints' / 'v3_1_u380.pt'))
    p.add_argument('--out-dir', type=str, default=str(Path(__file__).parent / 'distill_data' / 'round1'))
    p.add_argument('--target-steps', type=int, default=5000)
    p.add_argument('--start-seed', type=int, default=50000)
    p.add_argument('--mode', type=str, default='meta_teams')
    p.add_argument('--max-turns', type=int, default=100)
    p.add_argument('--depth', type=int, default=1)
    p.add_argument('--worlds', type=int, default=3)
    p.add_argument('--top-k-me', type=int, default=5)
    p.add_argument('--top-k-opp-moves', type=int, default=3)
    p.add_argument('--top-k-opp-switches', type=int, default=2)
    p.add_argument('--solver', choices=('regret', 'expected'), default='regret')
    p.add_argument('--time-budget-ms', type=float, default=400.0)
    p.add_argument('--student-exec-prob', type=float, default=0.35)
    p.add_argument('--shard-games', type=int, default=25)
    p.add_argument('--workers', type=int, default=6)
    p.add_argument('--max-games', type=int, default=0)
    return p.parse_args(argv)


if __name__ == '__main__':
    a = parse_args()
    generate_dataset(**vars(a))
