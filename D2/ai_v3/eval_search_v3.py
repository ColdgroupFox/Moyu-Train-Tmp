"""V3.3 本地 64 局固定种子考场对比与典型败局定点复盘脚本。"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
from pathlib import Path
import sys
import time

D2_DIR = Path(__file__).resolve().parent.parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import torch

from ai_v2.bots_v2 import HeuristicBotV2
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import collate_public_obs_v3, load_actor_bundle_v3
from ai_v3.search_v3 import SearchAgentV3
from ai_v3.train_ppo_v3 import fixed_eval_seeds

_WORKER_STATE: dict = {}


def _init_worker(cfg: dict):
    torch.set_num_threads(1)
    d2_dir = str(Path(__file__).resolve().parent.parent)
    if d2_dir not in sys.path:
        sys.path.insert(0, d2_dir)
    _WORKER_STATE['cfg'] = cfg
    _WORKER_STATE['model'] = load_actor_bundle_v3(cfg['checkpoint'], device='cpu')
    if cfg.get('v3_1_checkpoint'):
        _WORKER_STATE['v3_1'] = load_actor_bundle_v3(cfg['v3_1_checkpoint'], device='cpu')
    else:
        _WORKER_STATE['v3_1'] = None


def _run_one_game(args: tuple[str, int, bool]) -> dict:
    opp_kind, g_seed, use_search = args
    cfg = _WORKER_STATE['cfg']
    model = _WORKER_STATE['model']
    v3_1_model = _WORKER_STATE.get('v3_1')

    env = LadderBattleEnvV3(mode=cfg['mode'], max_turns=cfg['max_turns'], use_pbrs=False, record_log=cfg.get('record_log', False), seed=g_seed)
    (pub0, pub1), _, (m0, m1) = env.reset(seed=g_seed)

    search_agent = None
    h0 = None
    if use_search:
        search_agent = SearchAgentV3(
            model,
            device='cpu',
            depth=cfg['depth'],
            num_worlds=cfg['worlds'],
            top_k_me=cfg['top_k_me'],
            top_k_opp=cfg['top_k_opp'],
            solver=cfg['solver'],
            time_budget_ms=cfg['time_budget_ms'],
            seed=g_seed + 777,
        )
        search_agent.reset()
    else:
        h0 = model.init_hidden(1, device='cpu')

    bot = HeuristicBotV2(seed=g_seed + 1) if opp_kind == 'heuristic' else None
    opp_model = model if opp_kind == 'raw' else (v3_1_model if opp_kind == 'v3_1' else None)
    h1 = opp_model.init_hidden(1, device='cpu') if opp_model is not None else None

    done = False
    info = {'turn': 0, 'winner': -1, 'alive': (0, 0)}
    free_sw = active_sw = noop_guard = action_steps = 0
    search_ms_sum = search_cnt = overtook_cnt = changed_cnt = 0
    trace_highlights: list[str] = []

    while not done:
        if use_search and search_agent is not None:
            a0 = search_agent.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
            s_info = search_agent.last_search_info
            if s_info.get('reason') not in ('opp_pending', 'single_legal', 'no_legal'):
                search_ms_sum += float(s_info.get('elapsed_ms', 0.0))
                search_cnt += 1
                if s_info.get('active_switch_overtook_stay'):
                    overtook_cnt += 1
                if s_info.get('changed_from_raw'):
                    changed_cnt += 1
                    if cfg.get('record_log') and len(trace_highlights) < 25:
                        c0 = s_info['candidates'][0]
                        o0 = s_info['opp_responses'][0]['cmd'] if s_info.get('opp_responses') else '-'
                        trace_highlights.append(
                            f"R{env.game.turn + 1}: {s_info.get('raw_top_cmd')}->{s_info.get('cmd')} "
                            f"(ev={c0['ev']:+.3f}, raw_p={c0['raw_prior']:.3f}, w={c0['weight']:.3f}, "
                            f"opp={o0}, {s_info.get('elapsed_ms', 0):.1f}ms"
                            f"{', SW_OVERTAKE' if s_info.get('active_switch_overtook_stay') else ''})"
                        )
        else:
            o0 = collate_public_obs_v3([pub0], device='cpu')
            mk0 = torch.tensor([m0], dtype=torch.bool, device='cpu')
            act0, _, _, h0, _ = model.act(o0, None, mk0, h0, deterministic=True)
            a0 = int(act0.item())

        if bot is not None:
            a1 = bot.select_action(env.game, 1, env.legal_commands(1))
        else:
            o1 = collate_public_obs_v3([pub1], device='cpu')
            mk1 = torch.tensor([m1], dtype=torch.bool, device='cpu')
            act1, _, _, h1, _ = opp_model.act(o1, None, mk1, h1, deterministic=True)
            a1 = int(act1.item())

        (pub0, pub1), _, (m0, m1), _, done, info = env.step(a0, a1)
        if info.get('phase') == '行动':
            action_steps += 1
        if info.get('free_switch_opportunity'):
            free_sw += 1
            if info.get('active_switch'):
                active_sw += 1
        if info.get('repeat_noop_guard'):
            noop_guard += 1

    res = {
        'opp': opp_kind,
        'seed': g_seed,
        'use_search': use_search,
        'winner': int(info['winner']),
        'turns': int(info['turn']),
        'alive': info['alive'],
        'free_sw': free_sw,
        'active_sw': active_sw,
        'noop_guard': noop_guard,
        'action_steps': action_steps,
        'search_ms_sum': search_ms_sum,
        'search_cnt': search_cnt,
        'overtook_cnt': overtook_cnt,
        'changed_cnt': changed_cnt,
    }
    if cfg.get('record_log'):
        res['report_md'] = env.format_battle_report_md()
        res['highlights'] = trace_highlights
    return res


def _summarize(rows: list[dict]) -> dict:
    n = max(1, len(rows))
    wins = sum(1 for r in rows if r['winner'] == 0)
    draws = sum(1 for r in rows if r['winner'] == -1)
    losses = sum(1 for r in rows if r['winner'] == 1)
    turns = sum(r['turns'] for r in rows) / n
    free_sw = sum(r['free_sw'] for r in rows)
    act_sw = sum(r['active_sw'] for r in rows)
    noop_g = sum(r['noop_guard'] for r in rows)
    act_steps = sum(r['action_steps'] for r in rows)
    s_cnt = sum(r['search_cnt'] for r in rows)
    s_ms = sum(r['search_ms_sum'] for r in rows)
    return {
        'games': len(rows),
        'wins': wins,
        'draws': draws,
        'losses': losses,
        'win_rate': round(wins / n, 4),
        'draw_rate': round(draws / n, 4),
        'avg_turns': round(turns, 2),
        'active_switch_rate': round(act_sw / max(1, free_sw), 4),
        'repeat_noop_guard_rate': round(noop_g / max(1, act_steps), 4),
        'avg_search_ms': round(s_ms / max(1, s_cnt), 2) if s_cnt else 0.0,
        'switch_overtake_total': sum(r['overtook_cnt'] for r in rows),
        'changed_from_raw_rate': round(sum(r['changed_cnt'] for r in rows) / max(1, s_cnt), 4) if s_cnt else 0.0,
    }


def _run_batch(cfg: dict, tasks: list[tuple[str, int, bool]], workers: int) -> list[dict]:
    if workers <= 1 or len(tasks) <= 1:
        _init_worker(cfg)
        return [_run_one_game(t) for t in tasks]
    out: list[dict] = []
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker, initargs=(cfg,)) as ex:
        futs = [ex.submit(_run_one_game, t) for t in tasks]
        for f in as_completed(futs):
            out.append(f.result())
    out.sort(key=lambda r: (r['opp'], r['seed'], int(r['use_search'])))
    return out


def run_seed_review(args):
    seeds = [int(x.strip()) for x in args.seeds.split(',') if x.strip()]
    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    cfg = {
        'checkpoint': args.checkpoint,
        'v3_1_checkpoint': args.v3_1_checkpoint,
        'mode': args.mode,
        'max_turns': args.max_turns,
        'depth': args.depth,
        'worlds': args.worlds,
        'top_k_me': args.top_k_me,
        'top_k_opp': args.top_k_opp,
        'solver': args.solver,
        'time_budget_ms': args.time_budget_ms,
        'record_log': True,
    }
    tasks = []
    for sd in seeds:
        tasks.append(('heuristic', sd, False))
        tasks.append(('heuristic', sd, True))
    rows = _run_batch(cfg, tasks, workers=min(args.workers, len(tasks)))
    by_seed: dict[int, dict[bool, dict]] = {}
    for r in rows:
        by_seed.setdefault(r['seed'], {})[r['use_search']] = r

    print(f'=== 定点复盘 (depth={args.depth}, worlds={args.worlds}, solver={args.solver}) ===')
    print('| seed | 模式 | 胜负 | 回合 | 存活 | 主动换宠 | 无效防控 | 均耗时(ms) | 改招率 |')
    print('|---:|---|---|---:|---|---:|---:|---:|---:|')
    for sd in seeds:
        for flag in (False, True):
            r = by_seed[sd][flag]
            mode_lbl = 'V3.3 Search' if flag else 'V3.2 Raw'
            w_lbl = 'WIN' if r['winner'] == 0 else ('LOSS' if r['winner'] == 1 else 'DRAW')
            sw_r = r['active_sw'] / max(1, r['free_sw'])
            ng_r = r['noop_guard'] / max(1, r['action_steps'])
            ms_a = r['search_ms_sum'] / max(1, r['search_cnt']) if r['search_cnt'] else 0.0
            ch_r = r['changed_cnt'] / max(1, r['search_cnt']) if r['search_cnt'] else 0.0
            print(f"| {sd} | {mode_lbl} | {w_lbl} | {r['turns']} | {r['alive'][0]}:{r['alive'][1]} | {sw_r:.4f} | {ng_r:.4f} | {ms_a:.1f} | {ch_r:.3f} |")

            md = r['report_md']
            if flag and r.get('highlights'):
                md += '\n## V3.3 搜索改招关键回合摘要\n' + '\n'.join(f'- {ln}' for ln in r['highlights']) + '\n'
            tag = 'search' if flag else 'raw'
            (report_dir / f'seed_{sd}_{tag}.md').write_text(md, encoding='utf-8')
    print(f'战报已保存至: {report_dir}')


def run_benchmark(args):
    opps = [x.strip() for x in args.opponents.split(',') if x.strip()]
    if 'v3_1' in opps and (not args.v3_1_checkpoint or not Path(args.v3_1_checkpoint).exists()):
        print(f'[Warn] 未找到 v3_1 权重 ({args.v3_1_checkpoint})，跳过 v3_1 对抗')
        opps = [o for o in opps if o != 'v3_1']

    seeds = fixed_eval_seeds(args.games, args.eval_seed)
    cfg = {
        'checkpoint': args.checkpoint,
        'v3_1_checkpoint': args.v3_1_checkpoint,
        'mode': args.mode,
        'max_turns': args.max_turns,
        'depth': args.depth,
        'worlds': args.worlds,
        'top_k_me': args.top_k_me,
        'top_k_opp': args.top_k_opp,
        'solver': args.solver,
        'time_budget_ms': args.time_budget_ms,
        'record_log': False,
    }
    t0 = time.perf_counter()
    print(
        f'=== V3.3 考场对比: games={args.games}, eval_seed={args.eval_seed}, '
        f'depth={args.depth}, worlds={args.worlds}, solver={args.solver}, workers={args.workers} ===',
        flush=True,
    )
    print(f'checkpoint={args.checkpoint}', flush=True)
    summary_all: dict[str, dict] = {}
    print('| 对手 | 局数 | 胜/平/负 | 胜率 | 主动换宠率 | 无效防控率 | 平均回合 | 单回合搜索(ms) | 改招率 | 换宠反超 |')
    print('|---|---:|---|---:|---:|---:|---:|---:|---:|---:|')
    for opp in opps:
        tasks = [(opp, sd, True) for sd in seeds]
        rows = _run_batch(cfg, tasks, workers=args.workers)
        sm = _summarize(rows)
        summary_all[opp] = sm
        print(
            f"| vs {opp} | {sm['games']} | {sm['wins']}/{sm['draws']}/{sm['losses']} | "
            f"{sm['win_rate']:.4f} | {sm['active_switch_rate']:.4f} | {sm['repeat_noop_guard_rate']:.4f} | "
            f"{sm['avg_turns']:.1f} | {sm['avg_search_ms']:.1f} | {sm['changed_from_raw_rate']:.3f} | "
            f"{sm['switch_overtake_total']} |",
            flush=True,
        )
    elapsed = time.perf_counter() - t0
    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    out_json = report_dir / f'eval_{args.games}g_d{args.depth}_w{args.worlds}_{args.solver}.json'
    out_json.write_text(json.dumps({'cfg': cfg, 'elapsed_s': round(elapsed, 1), 'results': summary_all}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'总耗时: {elapsed:.1f}s，结果已保存: {out_json}', flush=True)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Roco AI V3.3 64 局固定种子考场对比与定点复盘')
    p.add_argument('--checkpoint', type=str, default=str(Path(__file__).parent / 'checkpoints' / 'v3_2_u480.pt'))
    p.add_argument('--v3-1-checkpoint', type=str, default=str(Path(__file__).parent / 'checkpoints' / 'v3_1_u380.pt'))
    p.add_argument('--opponents', type=str, default='heuristic,raw,v3_1')
    p.add_argument('--mode', type=str, default='meta_teams')
    p.add_argument('--games', type=int, default=64)
    p.add_argument('--eval-seed', type=int, default=10000)
    p.add_argument('--seeds', type=str, default='')
    p.add_argument('--depth', type=int, default=1)
    p.add_argument('--worlds', type=int, default=3)
    p.add_argument('--top-k-me', type=int, default=5)
    p.add_argument('--top-k-opp', type=int, default=4)
    p.add_argument('--solver', choices=('regret', 'expected'), default='regret')
    p.add_argument('--time-budget-ms', type=float, default=250.0)
    p.add_argument('--workers', type=int, default=6)
    p.add_argument('--max-turns', type=int, default=100)
    p.add_argument('--report-dir', type=str, default=str(Path(__file__).parent / 'search_reports'))
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.seeds.strip():
        run_seed_review(args)
    else:
        run_benchmark(args)


if __name__ == '__main__':
    main()
