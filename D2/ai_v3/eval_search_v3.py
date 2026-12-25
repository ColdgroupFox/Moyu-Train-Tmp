"""V3.4 本地 128 局独立换边考场对比与典型败局定点复盘脚本。"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
from pathlib import Path
import sys
import time

D2_DIR = Path(__file__).resolve().parent.parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import numpy as np
import torch

from ai_v2.bots_v2 import HeuristicBotV2
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import collate_public_obs_v3, load_actor_bundle_v3
from ai_v3.public_value_v3 import compute_file_sha256, load_public_value_head, public_obs_version_for
from ai_v3.search_v3 import SearchAgentV3
from ai_v3.train_ppo_v3 import fixed_eval_seeds

_WORKER_STATE: dict = {}


def _init_worker(cfg: dict):
    torch.set_num_threads(1)
    d2_dir = str(Path(__file__).resolve().parent.parent)
    if d2_dir not in sys.path:
        sys.path.insert(0, d2_dir)
    _WORKER_STATE['cfg'] = cfg
    ckpt_sha = compute_file_sha256(cfg['checkpoint'])
    if cfg.get('expected_sha256') and ckpt_sha != cfg['expected_sha256'].lower():
        raise ValueError(f"被测模型 SHA-256 不匹配: actual={ckpt_sha} expected={cfg['expected_sha256']}")
    _WORKER_STATE['ckpt_sha'] = ckpt_sha
    model = load_actor_bundle_v3(cfg['checkpoint'], device='cpu')
    _WORKER_STATE['model'] = model

    pv_w = float(cfg.get('public_value_weight', 0.0) or 0.0)
    opp_pv_w = float(cfg.get('opp_public_value_weight', 0.0) or 0.0)
    val_nn_w = float(cfg.get('value_nn_weight', 0.0) or 0.0)
    if val_nn_w > 0.0 and (pv_w > 0.0 or opp_pv_w > 0.0):
        raise ValueError('严禁同时启用旧特权 value_nn_weight 与新公开 public_value_weight')

    _WORKER_STATE['pv_head'] = None
    _WORKER_STATE['pv_sha'] = ''
    if pv_w > 0.0:
        pv_path = cfg.get('public_value_checkpoint') or ''
        if not pv_path:
            raise ValueError('public_value_weight > 0 但未提供 --public-value-checkpoint')
        pv_head, _ = load_public_value_head(
            pv_path, expected_actor=model, expected_actor_path=cfg['checkpoint'],
            expected_obs_version=public_obs_version_for(cfg.get('obs_version', 'legacy')),
            device='cpu',
        )
        _WORKER_STATE['pv_head'] = pv_head
        _WORKER_STATE['pv_sha'] = compute_file_sha256(pv_path)

    if cfg.get('v3_1_checkpoint') and Path(cfg['v3_1_checkpoint']).is_file():
        _WORKER_STATE['v3_1'] = load_actor_bundle_v3(cfg['v3_1_checkpoint'], device='cpu')
    else:
        _WORKER_STATE['v3_1'] = None

    _WORKER_STATE['opp_model'] = None
    _WORKER_STATE['opp_ckpt_sha'] = ''
    _WORKER_STATE['opp_pv_head'] = None
    _WORKER_STATE['opp_pv_sha'] = ''
    if cfg.get('opp_checkpoint'):
        opp_p = Path(cfg['opp_checkpoint'])
        if not opp_p.is_file():
            raise FileNotFoundError(f'对手模型文件不存在: {opp_p}')
        opp_sha = compute_file_sha256(opp_p)
        if cfg.get('expected_opp_sha256') and opp_sha != cfg['expected_opp_sha256'].lower():
            raise ValueError(f"对手模型 SHA-256 不匹配: actual={opp_sha} expected={cfg['expected_opp_sha256']}")
        opp_model = load_actor_bundle_v3(opp_p, device='cpu')
        _WORKER_STATE['opp_model'] = opp_model
        _WORKER_STATE['opp_ckpt_sha'] = opp_sha
        if opp_pv_w > 0.0:
            opp_pv_path = cfg.get('opp_public_value_checkpoint') or ''
            if not opp_pv_path:
                raise ValueError('opp_public_value_weight > 0 但未提供 --opp-public-value-checkpoint')
            opp_pv_head, _ = load_public_value_head(
                opp_pv_path, expected_actor=opp_model, expected_actor_path=opp_p,
                expected_obs_version=public_obs_version_for(cfg.get('opp_obs_version', 'legacy')),
                device='cpu',
            )
            _WORKER_STATE['opp_pv_head'] = opp_pv_head
            _WORKER_STATE['opp_pv_sha'] = compute_file_sha256(opp_pv_path)
    elif opp_pv_w > 0.0:
        raise ValueError('opp_public_value_weight > 0 但未提供 --opp-checkpoint')


def _run_one_game(args: tuple[str, int, bool, int]) -> dict:
    opp_kind, g_seed, use_search, subject_side = args
    opp_side = 1 - subject_side
    cfg = _WORKER_STATE['cfg']
    model = _WORKER_STATE['model']
    v3_1_model = _WORKER_STATE.get('v3_1')

    env = LadderBattleEnvV3(
        mode=cfg['mode'],
        max_turns=cfg['max_turns'],
        use_pbrs=False,
        record_log=cfg.get('record_log', False),
        obs_version=cfg.get('obs_version', 'legacy'),
        seed=g_seed,
    )
    pubs, _, masks = env.reset(seed=g_seed)
    opp_obs_ver = cfg.get('opp_obs_version', 'legacy')
    subj_obs_ver = cfg.get('obs_version', 'legacy')
    team0_names = [p.name for p in env.game.spec[0]]
    team1_names = [p.name for p in env.game.spec[1]]

    coupled = bool(cfg.get('coupled_seeds', False))
    subj_seed = (g_seed + 777 - subject_side * 131) if coupled else (g_seed + 777 + subject_side * 101)
    opp_seed = (g_seed + 1555 - opp_side * 131) if coupled else (g_seed + 1555 + opp_side * 103)
    bot_seed = (g_seed + 1) if coupled else (g_seed + 1 + opp_side * 17)

    search_agent = None
    h_subj = None
    if use_search:
        search_agent = SearchAgentV3(
            model,
            device='cpu',
            depth=cfg['depth'],
            num_worlds=cfg['worlds'],
            top_k_me=cfg['top_k_me'],
            top_k_opp_moves=cfg['top_k_opp_moves'],
            top_k_opp_switches=cfg['top_k_opp_switches'],
            solver=cfg['solver'],
            time_budget_ms=cfg['time_budget_ms'],
            value_nn_weight=cfg['value_nn_weight'],
            public_value_weight=float(cfg.get('public_value_weight', 0.0) or 0.0),
            public_value_head=_WORKER_STATE.get('pv_head'),
            public_value_worlds=cfg.get('public_value_worlds', 'all'),
            cover_moves=bool(cfg.get('cover_moves', True)),
            development=cfg.get('development', 'routes'),
            obs_version=cfg.get('obs_version', 'legacy'),
            policy_prior_weight=float(cfg.get('policy_prior_weight', 0.0) or 0.0),
            smart_switch_candidates=bool(cfg.get('smart_switch_candidates', False)),
            opp_prior_smooth=bool(cfg.get('opp_prior_smooth', False)),
            opp_style_adapt=bool(cfg.get('opp_style_adapt', False)),
            pp_tactics=bool(cfg.get('pp_tactics', False)),
            selective_ply2=bool(cfg.get('selective_ply2', False)),
            seed=subj_seed,
        )
        search_agent.reset()
    else:
        h_subj = model.init_hidden(1, device='cpu')

    bot = HeuristicBotV2(seed=bot_seed) if opp_kind == 'heuristic' else None
    opp_search_agent = None
    if opp_kind == 'opp_search':
        opp_base = _WORKER_STATE.get('opp_model')
        if opp_base is None:
            raise ValueError('opp_search 必须显式提供 --opp-checkpoint，严禁回退为被测模型自身')
        opp_search_agent = SearchAgentV3(
            opp_base,
            device='cpu',
            depth=cfg['depth'],
            num_worlds=cfg['worlds'],
            top_k_me=cfg['top_k_me'],
            top_k_opp_moves=cfg['top_k_opp_moves'],
            top_k_opp_switches=cfg['top_k_opp_switches'],
            solver=cfg['solver'],
            time_budget_ms=cfg['time_budget_ms'],
            value_nn_weight=cfg['value_nn_weight'],
            public_value_weight=float(cfg.get('opp_public_value_weight', 0.0) or 0.0),
            public_value_head=_WORKER_STATE.get('opp_pv_head'),
            public_value_worlds=cfg.get('opp_public_value_worlds', 'all'),
            cover_moves=bool(cfg.get('opp_cover_moves', False)),
            development=cfg.get('opp_development', 'off'),
            obs_version=opp_obs_ver,
            policy_prior_weight=float(cfg.get('opp_policy_prior_weight', 0.0) or 0.0),
            smart_switch_candidates=bool(cfg.get('opp_smart_switch_candidates', False)),
            opp_prior_smooth=bool(cfg.get('opp_opp_prior_smooth', False)),
            opp_style_adapt=bool(cfg.get('opp_opp_style_adapt', False)),
            pp_tactics=bool(cfg.get('opp_pp_tactics', False)),
            selective_ply2=bool(cfg.get('opp_selective_ply2', False)),
            seed=opp_seed,
        )
        opp_search_agent.reset()
        opp_model = None
        h_opp = None
    elif opp_kind == 'opp_raw':
        opp_model = _WORKER_STATE.get('opp_model')
        if opp_model is None:
            raise ValueError('opp_raw 必须显式提供 --opp-checkpoint，严禁回退为被测模型自身')
        h_opp = opp_model.init_hidden(1, device='cpu')
    else:
        opp_model = model if opp_kind == 'raw' else (v3_1_model if opp_kind == 'v3_1' else None)
        h_opp = opp_model.init_hidden(1, device='cpu') if opp_model is not None else None

    done = False
    info = {'turn': 0, 'winner': -1, 'alive': (0, 0)}
    free_sw = active_sw = noop_guard = action_steps = 0
    overtook_cnt = changed_cnt = 0
    subj_sim_errs = opp_sim_errs = 0
    subj_invalid_cells = opp_invalid_cells = 0
    subj_budget_aborts = opp_budget_aborts = 0
    subj_wall_over_budget = opp_wall_over_budget = 0
    subj_worlds_done_sum = subj_search_calls = 0
    opp_worlds_done_sum = opp_search_calls = 0
    subj_fused_calls = opp_fused_calls = 0
    subj_sp2_used = subj_sp2_aborted = 0
    subj_nonterm_leaves = subj_terminal_leaves = 0
    subj_val_sources: Counter = Counter()
    opp_val_sources: Counter = Counter()
    subj_unfused_reasons: Counter = Counter()
    subj_worlds_hist: Counter = Counter()
    opp_worlds_hist: Counter = Counter()
    search_ms_list: list[float] = []
    guard_counts = Counter()
    probes = forecast_aborts = 0
    trace_highlights: list[str] = []

    while not done:
        g = env.game
        pending = env.pending_sides()
        legal_subj = env.legal_commands(subject_side)
        legal_opp = env.legal_commands(opp_side)

        has_sk = any(c.startswith('m') for c in legal_subj)
        has_sw = any(c.startswith('s') for c in legal_subj)
        free_sw_opp_now = (not pending) and has_sk and has_sw

        if use_search and search_agent is not None:
            a_subj = search_agent.select_action(g, subject_side, env.tracker, legal_subj, deterministic=True)
            s_info = search_agent.last_search_info
            probes += s_info.get('forecast_probes', 0)
            forecast_aborts += int(s_info.get('forecast_aborted', False))
            subj_sim_errs += int(s_info.get('sim_errs', 0))
            subj_invalid_cells += int(s_info.get('invalid_cells', 0))
            if s_info.get('reason') not in ('opp_pending', 'single_legal', 'no_legal'):
                subj_search_calls += 1
                wd = int(s_info.get('worlds_done', 0))
                subj_worlds_done_sum += wd
                subj_worlds_hist[str(wd)] += 1
                if s_info.get('budget_aborted', s_info.get('timed_out')):
                    subj_budget_aborts += 1
                if s_info.get('wall_over_budget'):
                    subj_wall_over_budget += 1
                subj_fused_calls += int(s_info.get('public_value_fused_calls', 0))
                subj_sp2_used += int(bool(s_info.get('selective_ply2_used', False)))
                subj_sp2_aborted += int(bool(s_info.get('selective_ply2_aborted', False)))
                subj_nonterm_leaves += int(s_info.get('public_value_nonterm_leaves', 0))
                subj_terminal_leaves += int(s_info.get('public_value_terminal_leaves', 0))
                if s_info.get('value_source'):
                    subj_val_sources[str(s_info['value_source'])] += 1
                if s_info.get('public_value_unfused_reason'):
                    subj_unfused_reasons[str(s_info['public_value_unfused_reason'])] += 1
                search_ms_list.append(float(s_info.get('elapsed_ms', 0.0)))
                if s_info.get('active_switch_overtook_stay'):
                    overtook_cnt += 1
                if s_info.get('changed_from_raw'):
                    changed_cnt += 1
                    if cfg.get('record_log') and len(trace_highlights) < 25:
                        c0 = s_info['ranked_candidates'][0]
                        o0 = s_info['ranked_opp_responses'][0]['cmd'] if s_info.get('ranked_opp_responses') else '-'
                        trace_highlights.append(
                            f"R{g.turn + 1}: {s_info.get('raw_top_cmd')}->{s_info.get('cmd')} "
                            f"(ev={c0['ev']:+.3f}, raw_p={c0['raw_prior']:.3f}, w={c0['weight']:.3f}, "
                            f"opp={o0}, {s_info.get('elapsed_ms', 0):.1f}ms"
                            f"{', SW_OVERTAKE' if s_info.get('active_switch_overtook_stay') else ''})"
                        )
        else:
            o_s = collate_public_obs_v3([pubs[subject_side]], device='cpu')
            mk_s = torch.tensor([masks[subject_side]], dtype=torch.bool, device='cpu')
            act_s, _, _, h_subj, _ = model.act(o_s, None, mk_s, h_subj, deterministic=True)
            a_subj = int(act_s.item())

        if bot is not None:
            a_opp = bot.select_action(g, opp_side, legal_opp)
        elif opp_search_agent is not None:
            a_opp = opp_search_agent.select_action(g, opp_side, env.tracker, legal_opp, deterministic=True)
            o_info = opp_search_agent.last_search_info
            opp_sim_errs += int(o_info.get('sim_errs', 0))
            opp_invalid_cells += int(o_info.get('invalid_cells', 0))
            if o_info.get('reason') not in ('opp_pending', 'single_legal', 'no_legal'):
                opp_search_calls += 1
                owd = int(o_info.get('worlds_done', 0))
                opp_worlds_done_sum += owd
                opp_worlds_hist[str(owd)] += 1
                if o_info.get('budget_aborted', o_info.get('timed_out')):
                    opp_budget_aborts += 1
                if o_info.get('wall_over_budget'):
                    opp_wall_over_budget += 1
                opp_fused_calls += int(o_info.get('public_value_fused_calls', 0))
                if o_info.get('value_source'):
                    opp_val_sources[str(o_info['value_source'])] += 1
        else:
            from ai_v3.obs_v3 import extract_public_obs_v3
            o_o_raw = pubs[opp_side] if opp_obs_ver == subj_obs_ver else extract_public_obs_v3(g, opp_side, env.tracker, version=opp_obs_ver)
            o_o = collate_public_obs_v3([o_o_raw], device='cpu')
            mk_o = torch.tensor([masks[opp_side]], dtype=torch.bool, device='cpu')
            act_o, _, _, h_opp, _ = opp_model.act(o_o, None, mk_o, h_opp, deterministic=True)
            a_opp = int(act_o.item())

        cmd_subj = env._cmd_from_action(subject_side, a_subj)
        a0, a1 = (a_subj, a_opp) if subject_side == 0 else (a_opp, a_subj)
        pubs, _, masks, _, done, info = env.step(a0, a1)

        if not pending:
            action_steps += 1
        if free_sw_opp_now:
            free_sw += 1
            if cmd_subj.startswith('s'):
                active_sw += 1
        label = info['guard_diagnostics'][subject_side]
        if label:
            guard_counts[label] += 1
            noop_guard += 1

    raw_winner = int(info['winner'])
    if raw_winner == subject_side:
        subj_result = 1
    elif raw_winner == opp_side:
        subj_result = -1
    else:
        subj_result = 0

    if env.game.outcome in (0, 1):
        term_reason = 'natural_ko'
    elif env.game.outcome == 'draw':
        term_reason = 'natural_draw'
    elif raw_winner in (0, 1):
        term_reason = 'max_turns_adjudication'
    else:
        term_reason = 'max_turns_draw'

    alive_pair = info['alive']
    subj_alive = (alive_pair[subject_side], alive_pair[opp_side])
    sim_errs = subj_sim_errs + opp_sim_errs
    res = {
        'opp': opp_kind,
        'seed': g_seed,
        'subject_side': subject_side,
        'team0_names': team0_names,
        'team1_names': team1_names,
        'team0_sig': '|'.join(team0_names),
        'team1_sig': '|'.join(team1_names),
        'checkpoint_sha256': _WORKER_STATE.get('ckpt_sha', ''),
        'opp_checkpoint_sha256': _WORKER_STATE.get('opp_ckpt_sha', ''),
        'public_value_sha256': _WORKER_STATE.get('pv_sha', ''),
        'public_value_weight': float(cfg.get('public_value_weight', 0.0) or 0.0),
        'public_value_worlds': cfg.get('public_value_worlds', 'all'),
        'opp_public_value_weight': float(cfg.get('opp_public_value_weight', 0.0) or 0.0),
        'opp_public_value_worlds': cfg.get('opp_public_value_worlds', 'all'),
        'coupled_seeds': bool(cfg.get('coupled_seeds', False)),
        'use_search': use_search,
        'result': subj_result,
        'winner': 0 if subj_result == 1 else (1 if subj_result == -1 else -1),
        'term_reason': term_reason,
        'turns': int(info['turn']),
        'alive': subj_alive,
        'free_sw': free_sw,
        'active_sw': active_sw,
        'forecast_probes': probes,
        'forecast_aborts': forecast_aborts,
        'noop_guard': noop_guard,
        'guard_diagnostics': dict(guard_counts),
        'action_steps': action_steps,
        'search_ms_list': search_ms_list,
        'overtook_cnt': overtook_cnt,
        'changed_cnt': changed_cnt,
        'subj_sim_errs': subj_sim_errs,
        'opp_sim_errs': opp_sim_errs,
        'sim_errs': sim_errs,
        'subj_invalid_cells': subj_invalid_cells,
        'opp_invalid_cells': opp_invalid_cells,
        'subj_budget_aborts': subj_budget_aborts,
        'opp_budget_aborts': opp_budget_aborts,
        'subj_timeouts': subj_budget_aborts,
        'opp_timeouts': opp_budget_aborts,
        'subj_wall_over_budget': subj_wall_over_budget,
        'opp_wall_over_budget': opp_wall_over_budget,
        'subj_worlds_done_sum': subj_worlds_done_sum,
        'opp_worlds_done_sum': opp_worlds_done_sum,
        'subj_worlds_done_avg': round(subj_worlds_done_sum / max(1, subj_search_calls), 3) if subj_search_calls else 0.0,
        'opp_worlds_done_avg': round(opp_worlds_done_sum / max(1, opp_search_calls), 3) if opp_search_calls else 0.0,
        'subj_worlds_hist': dict(subj_worlds_hist),
        'opp_worlds_hist': dict(opp_worlds_hist),
        'subj_search_calls': subj_search_calls,
        'opp_search_calls': opp_search_calls,
        'subj_fused_calls': subj_fused_calls,
        'opp_fused_calls': opp_fused_calls,
        'subj_sp2_used': subj_sp2_used,
        'subj_sp2_aborted': subj_sp2_aborted,
        'subj_nonterm_leaves': subj_nonterm_leaves,
        'subj_terminal_leaves': subj_terminal_leaves,
        'subj_value_sources': dict(subj_val_sources),
        'opp_value_sources': dict(opp_val_sources),
        'subj_unfused_reasons': dict(subj_unfused_reasons),
    }
    if cfg.get('record_log'):
        res['report_md'] = env.format_battle_report_md()
        res['highlights'] = trace_highlights
    return res


def compute_paired_seed_comparison(
    rows_a: list[dict],
    rows_b: list[dict],
    *,
    strict_alignment: bool = False,
    n_boot: int = 10000,
    seed: int = 42,
) -> dict:
    """按种子合并两席位得分，计算 B - A 配对得分差及按种子成组 bootstrap 95% 置信区间。"""
    def _validate_and_group(rows: list[dict], label: str) -> tuple[dict[int, float], dict[tuple[int, int], dict]]:
        by_s: dict[int, list[float]] = {}
        by_key: dict[tuple[int, int], dict] = {}
        for r in rows:
            sd = int(r['seed'])
            side = int(r.get('subject_side', -1))
            if strict_alignment:
                key = (sd, side)
                if side not in (0, 1):
                    raise ValueError(f'{label} 存在非法席位: seed={sd}, subject_side={side}')
                if key in by_key:
                    raise ValueError(f'{label} 存在重复席位: seed={sd}, subject_side={side}')
                by_key[key] = r
            res = int(r['result'])
            sc = 1.0 if res == 1 else (0.5 if res == 0 else 0.0)
            by_s.setdefault(sd, []).append(sc)
        if strict_alignment:
            for sd, vs in by_s.items():
                if len(vs) != 2 or (sd, 0) not in by_key or (sd, 1) not in by_key:
                    raise ValueError(f'{label} 种子 {sd} 席位不完整 (count={len(vs)})')
        return {sd: float(np.mean(vs)) for sd, vs in by_s.items()}, by_key

    ga, ka = _validate_and_group(rows_a, 'A')
    gb, kb = _validate_and_group(rows_b, 'B')
    if set(ga.keys()) != set(gb.keys()):
        raise ValueError(f'配对种子集合不一致: len(A)={len(ga)} len(B)={len(gb)}')
    if strict_alignment:
        for key in ka:
            ra, rb = ka[key], kb[key]
            if ra.get('team0_names') != rb.get('team0_names') or ra.get('team1_names') != rb.get('team1_names'):
                raise ValueError(f'阵容不对齐: seed={key[0]}, side={key[1]}')
            if ra.get('checkpoint_sha256') and rb.get('checkpoint_sha256') and ra['checkpoint_sha256'] != rb['checkpoint_sha256']:
                raise ValueError(f'被测模型哈希不对齐: seed={key[0]}, side={key[1]}')
            if ra.get('opp_checkpoint_sha256') and rb.get('opp_checkpoint_sha256') and ra['opp_checkpoint_sha256'] != rb['opp_checkpoint_sha256']:
                raise ValueError(f'对手模型哈希不对齐: seed={key[0]}, side={key[1]}')

    seeds = sorted(ga.keys())
    diffs = np.array([gb[s] - ga[s] for s in seeds], dtype=np.float64)
    n = len(seeds)
    rng = np.random.default_rng(seed)
    boot_idx = rng.integers(0, n, size=(int(n_boot), n))
    boot_means = diffs[boot_idx].mean(axis=1)
    ci_lo, ci_hi = np.percentile(boot_means, [2.5, 97.5])
    return {
        'num_seeds': n,
        'mean_score_a': round(float(np.mean([ga[s] for s in seeds])), 5),
        'mean_score_b': round(float(np.mean([gb[s] for s in seeds])), 5),
        'paired_diff_b_minus_a': round(float(diffs.mean()), 5),
        'ci95_low': round(float(ci_lo), 5),
        'ci95_high': round(float(ci_hi), 5),
        'seeds_b_better': int((diffs > 1e-9).sum()),
        'seeds_tie': int((np.abs(diffs) <= 1e-9).sum()),
        'seeds_a_better': int((diffs < -1e-9).sum()),
        'significant_at_95': bool(ci_lo > 0.0 or ci_hi < 0.0),
    }


def compute_single_tier_vs_half_ci(
    rows: list[dict],
    *,
    n_boot: int = 10000,
    seed: int = 42,
) -> dict:
    """按种子合并两席位得分，计算单档相对 0.50 的 bootstrap 95% 置信区间。"""
    by_s: dict[int, list[float]] = {}
    for r in rows:
        res = int(r['result'])
        sc = 1.0 if res == 1 else (0.5 if res == 0 else 0.0)
        by_s.setdefault(int(r['seed']), []).append(sc)
    seeds = sorted(by_s.keys())
    vals = np.array([float(np.mean(by_s[s])) - 0.5 for s in seeds], dtype=np.float64)
    n = len(seeds)
    rng = np.random.default_rng(seed)
    boot_idx = rng.integers(0, n, size=(int(n_boot), n))
    boot_means = vals[boot_idx].mean(axis=1)
    ci_lo, ci_hi = np.percentile(boot_means, [2.5, 97.5])
    return {
        'num_seeds': n,
        'score_rate': round(float(vals.mean() + 0.5), 5),
        'diff_vs_half': round(float(vals.mean()), 5),
        'ci95_low_score': round(float(ci_lo + 0.5), 5),
        'ci95_high_score': round(float(ci_hi + 0.5), 5),
        'above_half_significant': bool(ci_lo > 0.0),
    }


def _summarize(rows: list[dict]) -> dict:
    n = max(1, len(rows))
    wins = sum(1 for r in rows if r['result'] == 1)
    draws = sum(1 for r in rows if r['result'] == 0)
    losses = sum(1 for r in rows if r['result'] == -1)
    s0_rows = [r for r in rows if r['subject_side'] == 0]
    s1_rows = [r for r in rows if r['subject_side'] == 1]
    s0_wr = round(sum(1 for r in s0_rows if r['result'] == 1) / len(s0_rows), 4) if s0_rows else None
    s1_wr = round(sum(1 for r in s1_rows if r['result'] == 1) / len(s1_rows), 4) if s1_rows else None
    turns = sum(r['turns'] for r in rows) / n
    free_sw = sum(r['free_sw'] for r in rows)
    act_sw = sum(r['active_sw'] for r in rows)
    guard_counts = Counter()
    for row in rows:
        guard_counts.update(row.get('guard_diagnostics', {}))
    noop_g = sum(r['noop_guard'] for r in rows)
    act_steps = sum(r['action_steps'] for r in rows)
    all_ms = [x for r in rows for x in r['search_ms_list']]
    s_cnt = len(all_ms)
    subj_calls = sum(r.get('subj_search_calls', 0) for r in rows)
    opp_calls = sum(r.get('opp_search_calls', 0) for r in rows)
    subj_wd_sum = sum(r.get('subj_worlds_done_sum', 0) for r in rows)
    opp_wd_sum = sum(r.get('opp_worlds_done_sum', 0) for r in rows)
    subj_val_src: Counter = Counter()
    opp_val_src: Counter = Counter()
    subj_unfused: Counter = Counter()
    subj_wh: Counter = Counter()
    opp_wh: Counter = Counter()
    term_cnt: Counter = Counter()
    for r in rows:
        subj_val_src.update(r.get('subj_value_sources', {}))
        opp_val_src.update(r.get('opp_value_sources', {}))
        subj_unfused.update(r.get('subj_unfused_reasons', {}))
        subj_wh.update(r.get('subj_worlds_hist', {}))
        opp_wh.update(r.get('opp_worlds_hist', {}))
        if r.get('term_reason'):
            term_cnt[str(r['term_reason'])] += 1
    return {
        'games': len(rows),
        'wins': wins,
        'draws': draws,
        'losses': losses,
        'win_rate': round(wins / n, 4),
        'score_rate': round((wins + 0.5 * draws) / n, 4),
        'draw_rate': round(draws / n, 4),
        'seat0_wr': s0_wr,
        'seat1_wr': s1_wr,
        'avg_turns': round(turns, 2),
        'term_reasons': dict(term_cnt),
        'active_switch_num': act_sw,
        'active_switch_den': free_sw,
        'active_switch_rate': round(act_sw / max(1, free_sw), 4),
        'guard_diagnostics': dict(guard_counts),
        'forecast_probes': sum(r.get('forecast_probes', 0) for r in rows),
        'forecast_aborts': sum(r.get('forecast_aborts', 0) for r in rows),
        'guard_no_visible_gain_rate': guard_counts['no_visible_gain'] / max(1, act_steps),
        'repeat_noop_guard_rate': round(noop_g / max(1, act_steps), 4),
        'avg_search_ms': round(float(np.mean(all_ms)), 2) if s_cnt else 0.0,
        'median_search_ms': round(float(np.median(all_ms)), 2) if s_cnt else 0.0,
        'p95_search_ms': round(float(np.percentile(all_ms, 95)), 2) if s_cnt else 0.0,
        'subj_sim_errs': sum(r.get('subj_sim_errs', 0) for r in rows),
        'opp_sim_errs': sum(r.get('opp_sim_errs', 0) for r in rows),
        'sim_errs': sum(r['sim_errs'] for r in rows),
        'subj_invalid_cells': sum(r.get('subj_invalid_cells', 0) for r in rows),
        'opp_invalid_cells': sum(r.get('opp_invalid_cells', 0) for r in rows),
        'subj_budget_aborts': sum(r.get('subj_budget_aborts', r.get('subj_timeouts', 0)) for r in rows),
        'opp_budget_aborts': sum(r.get('opp_budget_aborts', r.get('opp_timeouts', 0)) for r in rows),
        'subj_timeouts': sum(r.get('subj_budget_aborts', r.get('subj_timeouts', 0)) for r in rows),
        'opp_timeouts': sum(r.get('opp_budget_aborts', r.get('opp_timeouts', 0)) for r in rows),
        'subj_wall_over_budget': sum(r.get('subj_wall_over_budget', 0) for r in rows),
        'opp_wall_over_budget': sum(r.get('opp_wall_over_budget', 0) for r in rows),
        'subj_search_calls': subj_calls,
        'opp_search_calls': opp_calls,
        'subj_worlds_done_avg': round(subj_wd_sum / max(1, subj_calls), 4) if subj_calls else 0.0,
        'opp_worlds_done_avg': round(opp_wd_sum / max(1, opp_calls), 4) if opp_calls else 0.0,
        'subj_worlds_hist': dict(sorted(subj_wh.items())),
        'opp_worlds_hist': dict(sorted(opp_wh.items())),
        'subj_fused_calls': sum(r.get('subj_fused_calls', 0) for r in rows),
        'opp_fused_calls': sum(r.get('opp_fused_calls', 0) for r in rows),
        'subj_sp2_used': sum(r.get('subj_sp2_used', 0) for r in rows),
        'subj_sp2_aborted': sum(r.get('subj_sp2_aborted', 0) for r in rows),
        'subj_nonterm_leaves': sum(r.get('subj_nonterm_leaves', 0) for r in rows),
        'subj_terminal_leaves': sum(r.get('subj_terminal_leaves', 0) for r in rows),
        'subj_value_sources': dict(subj_val_src),
        'opp_value_sources': dict(opp_val_src),
        'subj_unfused_reasons': dict(subj_unfused),
        'switch_overtake_total': sum(r['overtook_cnt'] for r in rows),
        'changed_from_raw_rate': round(sum(r['changed_cnt'] for r in rows) / max(1, s_cnt), 4) if s_cnt else 0.0,
    }


def _run_batch(cfg: dict, tasks: list[tuple[str, int, bool, int]], workers: int) -> list[dict]:
    if workers <= 1 or len(tasks) <= 1:
        _init_worker(cfg)
        return [_run_one_game(t) for t in tasks]
    out: list[dict] = []
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker, initargs=(cfg,)) as ex:
        futs = [ex.submit(_run_one_game, t) for t in tasks]
        for f in as_completed(futs):
            out.append(f.result())
    out.sort(key=lambda r: (r['opp'], r['seed'], int(r['use_search']), r['subject_side']))
    return out


def _base_cfg(args, *, record_log: bool = False) -> dict:
    no_search = bool(getattr(args, 'no_search', False))
    dev_arg = getattr(args, 'development', None)
    if dev_arg is None:
        if no_search or args.depth != 1 or args.public_value_weight > 0.0 or args.value_nn_weight > 0.0:
            dev_resolved = 'off'
        else:
            dev_resolved = 'routes'
    else:
        dev_resolved = dev_arg
    cover_resolved = False if no_search else bool(getattr(args, 'cover_moves', True))
    return {
        'checkpoint': args.checkpoint,
        'opp_checkpoint': args.opp_checkpoint,
        'expected_sha256': args.expected_sha256,
        'expected_opp_sha256': args.expected_opp_sha256,
        'public_value_checkpoint': args.public_value_checkpoint,
        'public_value_weight': args.public_value_weight,
        'public_value_worlds': getattr(args, 'public_value_worlds', 'all'),
        'opp_public_value_checkpoint': args.opp_public_value_checkpoint,
        'opp_public_value_weight': args.opp_public_value_weight,
        'opp_public_value_worlds': getattr(args, 'opp_public_value_worlds', 'all'),
        'v3_1_checkpoint': args.v3_1_checkpoint,
        'mode': args.mode,
        'max_turns': args.max_turns,
        'depth': args.depth,
        'worlds': args.worlds,
        'development': dev_resolved,
        'cover_moves': cover_resolved,
        'opp_development': getattr(args, 'opp_development', 'off'),
        'opp_cover_moves': bool(getattr(args, 'opp_cover_moves', False)),
        'coupled_seeds': bool(getattr(args, 'coupled_seeds', False)),
        'obs_version': getattr(args, 'obs_version', 'legacy'),
        'opp_obs_version': getattr(args, 'opp_obs_version', 'legacy'),
        'top_k_me': args.top_k_me,
        'top_k_opp_moves': args.top_k_opp_moves,
        'top_k_opp_switches': args.top_k_opp_switches,
        'solver': args.solver,
        'time_budget_ms': args.time_budget_ms,
        'value_nn_weight': args.value_nn_weight,
        'policy_prior_weight': float(getattr(args, 'policy_prior_weight', 0.0) or 0.0),
        'opp_policy_prior_weight': float(getattr(args, 'opp_policy_prior_weight', 0.0) or 0.0),
        'smart_switch_candidates': bool(getattr(args, 'smart_switch_candidates', False)),
        'opp_smart_switch_candidates': bool(getattr(args, 'opp_smart_switch_candidates', False)),
        'opp_prior_smooth': bool(getattr(args, 'opp_prior_smooth', False)),
        'opp_opp_prior_smooth': bool(getattr(args, 'opp_opp_prior_smooth', False)),
        'opp_style_adapt': bool(getattr(args, 'opp_style_adapt', False)),
        'opp_opp_style_adapt': bool(getattr(args, 'opp_opp_style_adapt', False)),
        'pp_tactics': bool(getattr(args, 'pp_tactics', False)),
        'opp_pp_tactics': bool(getattr(args, 'opp_pp_tactics', False)),
        'selective_ply2': bool(getattr(args, 'selective_ply2', False)),
        'opp_selective_ply2': bool(getattr(args, 'opp_selective_ply2', False)),
        'record_log': record_log,
    }


def _ablation_suffix(cfg):
    mode = cfg.get('development', 'off')
    ov = cfg.get('obs_version', 'legacy')
    oov = cfg.get('opp_obs_version', 'legacy')
    ppw = float(cfg.get('policy_prior_weight', 0.0) or 0.0)
    oppw = float(cfg.get('opp_policy_prior_weight', 0.0) or 0.0)
    b102 = (
        (f"_ppw{ppw:g}".replace('.', 'p') if ppw > 0.0 else '')
        + (f"_opp_ppw{oppw:g}".replace('.', 'p') if oppw > 0.0 else '')
        + ('_ssw' if cfg.get('smart_switch_candidates', False) else '')
        + ('_opp_ssw' if cfg.get('opp_smart_switch_candidates', False) else '')
        + ('_ops' if cfg.get('opp_prior_smooth', False) else '')
        + ('_opp_ops' if cfg.get('opp_opp_prior_smooth', False) else '')
        + ('_osa' if cfg.get('opp_style_adapt', False) else '')
        + ('_opp_osa' if cfg.get('opp_opp_style_adapt', False) else '')
        + ('_ppt' if cfg.get('pp_tactics', False) else '')
        + ('_opp_ppt' if cfg.get('opp_pp_tactics', False) else '')
        + ('_sp2' if cfg.get('selective_ply2', False) else '')
        + ('_opp_sp2' if cfg.get('opp_selective_ply2', False) else '')
        + ('_pvmid' if (float(cfg.get('public_value_weight', 0.0) or 0.0) > 0.0 and cfg.get('public_value_worlds', 'all') == 'mid') else '')
        + ('_opp_pvmid' if (float(cfg.get('opp_public_value_weight', 0.0) or 0.0) > 0.0 and cfg.get('opp_public_value_worlds', 'all') == 'mid') else '')
    )
    return (('_allmoves' if cfg['cover_moves'] else '')
            + ('_' + ov if ov != 'legacy' else '')
            + ('_opp_' + oov if oov != 'legacy' else '')
            + ('_' + mode if mode != 'off' else '')
            + ('_coupled' if cfg.get('coupled_seeds', False) else '')
            + b102)


def run_seed_review(args):
    seeds = [int(x.strip()) for x in args.seeds.split(',') if x.strip()]
    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    cfg = _base_cfg(args, record_log=True)
    tasks = []
    for sd in seeds:
        tasks.append(('heuristic', sd, False, 0))
        tasks.append(('heuristic', sd, True, 0))
    rows = _run_batch(cfg, tasks, workers=min(args.workers, len(tasks)))
    by_seed: dict[int, dict[bool, dict]] = {}
    for r in rows:
        by_seed.setdefault(r['seed'], {})[r['use_search']] = r

    print(
        f"=== 定点复盘 (depth={args.depth}, worlds={args.worlds}, "
        f"opp={args.top_k_opp_moves}+{args.top_k_opp_switches}, solver={args.solver}, nn_w={args.value_nn_weight}) ==="
    )
    print('| seed | 模式 | 胜负 | 回合 | 存活 | 主动换宠 | 重复防控旧口径 | 均耗时(ms) | 改招率 | sim_errs |')
    print('|---:|---|---|---:|---|---:|---:|---:|---:|---:|')
    for sd in seeds:
        for flag in (False, True):
            r = by_seed[sd][flag]
            mode_lbl = 'V3.4 Search' if flag else 'V3.2 Raw'
            w_lbl = 'WIN' if r['result'] == 1 else ('LOSS' if r['result'] == -1 else 'DRAW')
            sw_r = r['active_sw'] / max(1, r['free_sw'])
            ng_r = r['noop_guard'] / max(1, r['action_steps'])
            ms_a = float(np.mean(r['search_ms_list'])) if r['search_ms_list'] else 0.0
            ch_r = r['changed_cnt'] / max(1, len(r['search_ms_list'])) if r['search_ms_list'] else 0.0
            print(f"| {sd} | {mode_lbl} | {w_lbl} | {r['turns']} | {r['alive'][0]}:{r['alive'][1]} | {sw_r:.4f} | {ng_r:.4f} | {ms_a:.1f} | {ch_r:.3f} | {r['sim_errs']} |")
            md = r['report_md']
            if flag and r.get('highlights'):
                md += '\n## V3.4 搜索改招关键回合摘要\n' + '\n'.join(f'- {ln}' for ln in r['highlights']) + '\n'
            tag = 'search' if flag else 'raw'
            (report_dir / f'seed_{sd}_{tag}{_ablation_suffix(cfg)}.md').write_text(md, encoding='utf-8')
    print(f'战报已保存至: {report_dir}')


def run_benchmark(args):
    opps = [x.strip() for x in args.opponents.split(',') if x.strip()]
    if 'v3_1' in opps and (not args.v3_1_checkpoint or not Path(args.v3_1_checkpoint).exists()):
        print(f'[Warn] 未找到 v3_1 权重 ({args.v3_1_checkpoint})，跳过 v3_1 对抗')
        opps = [o for o in opps if o != 'v3_1']

    if args.no_search and getattr(args, 'development', None) not in (None, 'off'):
        raise ValueError('development 消融只适用于搜索')
    seeds = fixed_eval_seeds(args.games, args.eval_seed)
    sides = (0, 1) if args.swapped_sides else (0,)
    use_search = not args.no_search
    cfg = _base_cfg(args, record_log=False)
    t0 = time.perf_counter()
    total_games = len(seeds) * len(sides)
    print(
        f"=== V3.4 考场对比: mode={'RAW' if args.no_search else 'SEARCH'}, seeds={len(seeds)}x{len(sides)}={total_games}局, "
        f"eval_seed={args.eval_seed}, depth={args.depth}, worlds={args.worlds}, "
        f"opp={args.top_k_opp_moves}+{args.top_k_opp_switches}, solver={args.solver}, "
        f"nn_w={args.value_nn_weight}, workers={args.workers} ===",
        flush=True,
    )
    print(f'checkpoint={args.checkpoint}', flush=True)
    summary_all: dict[str, dict] = {}
    per_game_all: dict[str, list[dict]] = {}
    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    print('| 对手 | 局数 | 胜/平/负 | 胜率 | 得分率 | S0/S1胜率 | 主动换宠率 | 重复防控旧率 | 无可见收益率 | 回合 | 均/P95(ms) | 改招率 | 换宠反超 | sim_errs |')
    print('|---|---:|---|---:|---:|---|---:|---:|---:|---:|---|---:|---:|---:|')
    suffix = _ablation_suffix(cfg)
    for opp in opps:
        tasks = [(opp, sd, use_search, sd_side) for sd in seeds for sd_side in sides]
        rows = _run_batch(cfg, tasks, workers=args.workers)
        sm = _summarize(rows)
        summary_all[opp] = sm
        compact_rows = []
        for r in rows:
            ms_l = r['search_ms_list']
            cr = {k: v for k, v in r.items() if k not in ('search_ms_list', 'report_md', 'highlights')}
            cr['avg_search_ms'] = round(float(np.mean(ms_l)), 2) if ms_l else 0.0
            cr['p95_search_ms'] = round(float(np.percentile(ms_l, 95)), 2) if ms_l else 0.0
            compact_rows.append(cr)
        per_game_all[opp] = compact_rows
        pg_path = report_dir / f'per_game_{opp}{suffix}.jsonl'
        pg_path.write_text('\n'.join(json.dumps(cr, ensure_ascii=False) for cr in compact_rows) + '\n', encoding='utf-8')
        s1_txt = '-' if sm['seat1_wr'] is None else f"{sm['seat1_wr']:.3f}"
        s0s1 = f"{sm['seat0_wr']:.3f}/{s1_txt}"
        print(
            f"| vs {opp} | {sm['games']} | {sm['wins']}/{sm['draws']}/{sm['losses']} | "
            f"{sm['win_rate']:.4f} | {sm['score_rate']:.4f} | {s0s1} | "
            f"{sm['active_switch_rate']:.4f} | {sm['repeat_noop_guard_rate']:.4f} | {sm['guard_no_visible_gain_rate']:.4f} | {sm['avg_turns']:.1f} | "
            f"{sm['avg_search_ms']:.1f}/{sm['p95_search_ms']:.1f} | {sm['changed_from_raw_rate']:.3f} | "
            f"{sm['switch_overtake_total']} | {sm['sim_errs']} |",
            flush=True,
        )
    elapsed = time.perf_counter() - t0
    tag = 'raw' if args.no_search else f"d{args.depth}_w{args.worlds}_osw{args.top_k_opp_switches}_{args.solver}"
    out_json = report_dir / f'eval_{total_games}g_{tag}{suffix}.json'
    out_json.write_text(json.dumps({
        'cfg': cfg,
        'eval_seed': args.eval_seed,
        'seeds': seeds,
        'swapped_sides': args.swapped_sides,
        'elapsed_s': round(elapsed, 1),
        'results': summary_all,
        'per_game_rows': per_game_all,
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'总耗时: {elapsed:.1f}s，结果已保存: {out_json}', flush=True)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Roco AI V3.4 128 局独立换边考场对比与定点复盘')
    p.add_argument('--checkpoint', type=str, default=str(Path(__file__).parent / 'checkpoints' / 'v3_2_u480.pt'))
    p.add_argument('--opp-checkpoint', type=str, default='')
    p.add_argument('--v3-1-checkpoint', type=str, default=str(Path(__file__).parent / 'checkpoints' / 'v3_1_u380.pt'))
    p.add_argument('--opponents', type=str, default='heuristic,raw,v3_1')
    p.add_argument('--mode', type=str, default='meta_teams')
    p.add_argument('--games', type=int, default=64)
    p.add_argument('--swapped-sides', action='store_true', help='每个种子双方互换先手各打 1 局（64x2=128 局）')
    p.add_argument('--no-search', action='store_true', help='直接评估无搜索 Raw 策略')
    p.add_argument('--eval-seed', type=int, default=10000)
    p.add_argument('--seeds', type=str, default='')
    p.add_argument('--depth', type=int, default=1)
    p.add_argument('--worlds', type=int, default=3)
    p.add_argument('--top-k-me', type=int, default=5)
    p.add_argument('--top-k-opp-moves', type=int, default=3)
    p.add_argument('--top-k-opp-switches', type=int, default=2)
    p.add_argument('--value-nn-weight', type=float, default=0.0)
    p.add_argument('--public-value-checkpoint', type=str, default='')
    p.add_argument('--public-value-weight', type=float, default=0.0)
    p.add_argument('--public-value-worlds', choices=('all', 'mid'), default='all', help='主方公开价值头估值世界范围（all/mid，默认 all）')
    p.add_argument('--opp-public-value-checkpoint', type=str, default='')
    p.add_argument('--opp-public-value-weight', type=float, default=0.0)
    p.add_argument('--opp-public-value-worlds', choices=('all', 'mid'), default='all', help='对手方公开价值头估值世界范围（all/mid，默认 all）')
    p.add_argument('--expected-sha256', type=str, default='')
    p.add_argument('--expected-opp-sha256', type=str, default='')
    p.add_argument('--solver', choices=('regret', 'expected'), default='regret')
    p.add_argument('--development', choices=('off', 'progress', 'forecast', 'routes'), default=None,
                   help='主方发育估值（depth=1 且价值头关闭时默认 routes）')
    p.add_argument('--opp-development', choices=('off', 'progress', 'forecast', 'routes'), default='off',
                   help='对手方发育估值（默认 off，保持历史基准口径）')
    p.add_argument('--cover-moves', dest='cover_moves', action='store_true', default=True,
                   help='主方根搜索追加全部合法技能（默认开启）')
    p.add_argument('--no-cover-moves', dest='cover_moves', action='store_false',
                   help='关闭主方根搜索全技能覆盖，用于复现原版 H 组')
    p.add_argument('--opp-cover-moves', dest='opp_cover_moves', action='store_true', default=False,
                   help='对手方根搜索追加全部合法技能（默认关闭，保持历史基准口径）')
    p.add_argument('--coupled-seeds', action='store_true', default=False,
                   help='同种子 S0/S1 换边局使用镜像耦合的战斗与信念随机流，降低评估方差')
    p.add_argument('--obs-version', choices=('legacy', 'b95', 'b99'), default='legacy', help='主方观测版本')
    p.add_argument('--opp-obs-version', choices=('legacy', 'b95', 'b99'), default='legacy', help='对手观测版本')
    p.add_argument('--policy-prior-weight', type=float, default=0.0, help='主方留场策略先验软偏置权重（默认 0.0）')
    p.add_argument('--opp-policy-prior-weight', type=float, default=0.0, help='对手方留场策略先验软偏置权重（默认 0.0）')
    p.add_argument('--smart-switch-candidates', action='store_true', default=False, help='主方启用功能感知换宠准入（默认关闭）')
    p.add_argument('--opp-smart-switch-candidates', action='store_true', default=False, help='对手方启用功能感知换宠准入（默认关闭）')
    p.add_argument('--opp-prior-smooth', action='store_true', default=False, help='主方启用连续平滑对手换宠先验与补位融合（默认关闭）')
    p.add_argument('--opp-opp-prior-smooth', action='store_true', default=False, help='对手方启用连续平滑对手换宠先验与补位融合（默认关闭）')
    p.add_argument('--opp-style-adapt', action='store_true', default=False, help='主方启用零泄漏局内对手风格自适应（默认关闭）')
    p.add_argument('--opp-opp-style-adapt', action='store_true', default=False, help='对手方启用零泄漏局内对手风格自适应（默认关闭）')
    p.add_argument('--pp-tactics', action='store_true', default=False, help='主方启用 Batch 104 对称 PP 归零封锁价值与前排枯竭滞留惩罚（默认关闭）')
    p.add_argument('--opp-pp-tactics', action='store_true', default=False, help='对手方启用 Batch 104 对称 PP 归零封锁价值与前排枯竭滞留惩罚（默认关闭）')
    p.add_argument('--selective-ply2', action='store_true', default=False, help='主方启用 Batch 105 选择性对称纯引擎 2-ply 续演（默认关闭）')
    p.add_argument('--opp-selective-ply2', action='store_true', default=False, help='对手方启用 Batch 105 选择性对称纯引擎 2-ply 续演（默认关闭）')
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
