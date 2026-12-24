"""V3.5/V4 DAgger + 搜索教师数据采集器（支持同根三观测 v4_b99_1、独立对手搜索、整局连续轨迹、训练/考场种子严格隔离）。"""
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
from ai_v2.obs_v2 import legal_mask
from ai_v3.bots_v3 import SwitchPressBot
from ai_v3.distill_schema_v3 import (
    SCHEMA_VERSION,
    SCHEMA_VERSION_V4,
    VALID_OBS_VIEWS,
    build_distill_record,
    compute_public_root_hash,
    detect_scene_tags,
    load_distill_shard,
    save_distill_shard,
)
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import collate_public_obs_v3, load_actor_bundle_v3
from ai_v3.obs_v3 import extract_public_obs_v3
from ai_v3.search_v3 import SearchAgentV3

_WORKER_STATE: dict = {}


def _parse_views(spec: str) -> list[str]:
    if not spec or not spec.strip():
        return []
    views = [v.strip() for v in spec.split(',') if v.strip()]
    for v in views:
        if v not in VALID_OBS_VIEWS:
            raise ValueError(f'未知观测视图: {v}（可选: {VALID_OBS_VIEWS}）')
    return list(dict.fromkeys(views))


def _init_worker(cfg: dict):
    torch.set_num_threads(1)
    d2_dir = str(Path(__file__).resolve().parent.parent)
    if d2_dir not in sys.path:
        sys.path.insert(0, d2_dir)
    _WORKER_STATE['cfg'] = cfg
    _WORKER_STATE['model'] = load_actor_bundle_v3(cfg['checkpoint'], device='cpu')
    opp_ckpt = cfg.get('opp_checkpoint') or ''
    if opp_ckpt and Path(opp_ckpt).is_file():
        _WORKER_STATE['opp_model'] = load_actor_bundle_v3(opp_ckpt, device='cpu')
    else:
        _WORKER_STATE['opp_model'] = _WORKER_STATE['model']
    v31_p = cfg.get('v3_1_checkpoint') or ''
    _WORKER_STATE['v3_1'] = load_actor_bundle_v3(v31_p, device='cpu') if (v31_p and Path(v31_p).is_file()) else None


def _opp_kind_for_episode(ep_idx: int, has_v3_1: bool, cfg: dict) -> str:
    forced = cfg.get('opp_type', 'mix')
    if forced and forced != 'mix':
        return forced
    mix = cfg.get('mix_schedule')
    if mix:
        return mix[ep_idx % len(mix)]
    # 默认混合：兼容历史 50% self_dagger, 25% switch_press, 12.5% heuristic, 12.5% v3_1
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


def _make_search_teacher(model, cfg: dict, seed: int) -> SearchAgentV3:
    t_ver = cfg.get('teacher_obs_version', 'legacy')
    cover = bool(cfg.get('cover_moves', True))
    dev_arg = cfg.get('development', 'routes')
    if int(cfg['depth']) != 1:
        dev_arg = 'off'
    ag = SearchAgentV3(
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
        cover_moves=cover,
        development=dev_arg,
        obs_version=t_ver,
        seed=seed,
    )
    ag.reset()
    return ag


def _make_opp_actor(opp_kind: str, cfg: dict, seed: int):
    model = _WORKER_STATE['model']
    opp_model = _WORKER_STATE.get('opp_model', model)
    v3_1_model = _WORKER_STATE.get('v3_1')
    if opp_kind == 'switch_press':
        return ('bot', SwitchPressBot(seed=seed + 13), None)
    if opp_kind == 'heuristic':
        return ('bot', HeuristicBotV2(seed=seed + 17), None)
    if opp_kind == 'b98_search':
        ag = SearchAgentV3(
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
            cover_moves=True,
            development=('routes' if int(cfg['depth']) == 1 else 'off'),
            obs_version='legacy',
            seed=seed + 1555,
        )
        ag.reset()
        return ('search', ag, None)
    if opp_kind == 'u480_search':
        ag = SearchAgentV3(
            opp_model,
            device='cpu',
            depth=cfg['depth'],
            num_worlds=cfg['worlds'],
            top_k_me=cfg['top_k_me'],
            top_k_opp_moves=cfg['top_k_opp_moves'],
            top_k_opp_switches=cfg['top_k_opp_switches'],
            solver=cfg['solver'],
            time_budget_ms=cfg['time_budget_ms'],
            value_nn_weight=0.0,
            cover_moves=False,
            development='off',
            obs_version='legacy',
            seed=seed + 1555,
        )
        ag.reset()
        return ('search', ag, None)
    if opp_kind == 'v3_1' and v3_1_model is not None:
        return ('model', v3_1_model, v3_1_model.init_hidden(1, device='cpu'))
    return ('model', model, model.init_hidden(1, device='cpu'))


def _term_reason(env: LadderBattleEnvV3, info: dict) -> str:
    if env.game.outcome in (0, 1):
        return 'natural_ko'
    if env.game.outcome == 'draw':
        return 'natural_draw'
    if int(info.get('winner', -1)) in (0, 1):
        return 'max_turns_adjudication'
    return 'max_turns_draw'


def _run_episode(args: tuple[int, int]) -> dict:
    ep_id, g_seed = args
    cfg = _WORKER_STATE['cfg']
    model = _WORKER_STATE['model']
    v3_1_model = _WORKER_STATE.get('v3_1')
    record_views: list[str] = list(cfg.get('record_views') or [])
    t_ver = cfg.get('teacher_obs_version', 'legacy')
    s_ver = cfg.get('student_obs_version', t_ver)
    teacher_side_mode = cfg.get('teacher_side', '0')
    exec_mode = cfg.get('exec_mode', 'dagger')

    if teacher_side_mode == 'balanced':
        pair_id = ep_id // 2
        split_group = pair_id
        viewer_sides = [ep_id % 2]
        actual_seed = cfg['start_seed'] + pair_id * 41
    elif teacher_side_mode == 'both':
        pair_id = ep_id
        split_group = ep_id
        viewer_sides = [0, 1]
        actual_seed = g_seed
    elif teacher_side_mode == '1':
        pair_id = ep_id
        split_group = ep_id
        viewer_sides = [1]
        actual_seed = g_seed
    else:
        pair_id = ep_id
        split_group = ep_id
        viewer_sides = [0]
        actual_seed = g_seed

    opp_kind = _opp_kind_for_episode(ep_id, v3_1_model is not None, cfg)
    rng = random.Random(actual_seed + 991 + ep_id * 17)

    env = LadderBattleEnvV3(
        mode=cfg['mode'],
        max_turns=cfg['max_turns'],
        use_pbrs=False,
        obs_version=t_ver,
        seed=actual_seed,
    )
    pubs, _, masks = env.reset(seed=actual_seed)

    teachers: dict[int, SearchAgentV3] = {
        vs: _make_search_teacher(model, cfg, actual_seed + 777 - vs * 131)
        for vs in viewer_sides
    }
    ep_recs_by_side: dict[int, list[dict]] = {vs: [] for vs in viewer_sides}

    opp_mode = opp_actor = opp_h = None
    if len(viewer_sides) == 1:
        opp_mode, opp_actor, opp_h = _make_opp_actor(opp_kind, cfg, actual_seed)

    step_idx = 0
    done = False
    info = {'winner': -1, 'turn': 0}
    sup_steps = 0
    sup_valid_steps = 0
    sim_errs_ep = 0
    timed_out_ep = 0
    budget_aborted_ep = 0
    wall_over_ep = 0
    invalid_cells_ep = 0
    worlds_done_sum = 0
    worlds_done_cnt = 0
    teacher_sw_argmax = 0
    teacher_sw_ge50 = 0
    opp_act_cnt = 0
    opp_sw_cnt = 0
    min_worlds_req = min(3, int(cfg['worlds']))

    while not done:
        g = env.game
        pending = env.pending_sides()
        legal_both = [env.legal_commands(0), env.legal_commands(1)]
        actions_to_exec: list[int] = [0, 0]
        step_cache: dict[int, dict] = {}

        for vs in viewer_sides:
            legal_v = legal_both[vs]
            opp_s = 1 - vs
            opp_lm = legal_mask(legal_both[opp_s] or ['wait'])
            pub_t = extract_public_obs_v3(g, vs, env.tracker, version=t_ver)
            obs_views = None
            if record_views:
                obs_views = {}
                for vn in record_views:
                    if vn == t_ver:
                        obs_views[vn] = pub_t
                    else:
                        obs_views[vn] = extract_public_obs_v3(g, vs, env.tracker, version=vn)
                pub_rec = obs_views.get(s_ver, pub_t)
            else:
                pub_rec = pub_t
            root_hash = compute_public_root_hash(pub_t)

            a_teacher = teachers[vs].select_action(g, vs, env.tracker, legal_v, deterministic=True)
            s_info = teachers[vs].last_search_info
            s_err = int(s_info.get('sim_errs', 0))
            inv_c = int(s_info.get('invalid_cells', 0))
            b_abort = bool(s_info.get('budget_aborted', s_info.get('timed_out', False)))
            w_over = bool(s_info.get('wall_over_budget', False))
            t_out = bool(s_info.get('timed_out', False))
            f_abort = bool(s_info.get('forecast_aborted', False))
            dev_rev = bool(s_info.get('development_reverted', False))
            wd = s_info.get('worlds_done')
            sim_errs_ep += s_err
            invalid_cells_ep += inv_c
            if t_out:
                timed_out_ep += 1
            if b_abort:
                budget_aborted_ep += 1
            if w_over:
                wall_over_ep += 1

            is_multi = (
                len(legal_v) >= 2
                and s_info.get('reason') not in ('opp_pending', 'no_legal', 'single_legal')
                and bool(s_info.get('opp_action_ids'))
            )
            if is_multi and wd is not None:
                worlds_done_sum += int(wd)
                worlds_done_cnt += 1

            sup_valid = bool(
                is_multi
                and s_err == 0
                and inv_c == 0
                and (wd is not None and int(wd) >= min_worlds_req)
                and not b_abort
                and not t_out
                and s_info.get('opp_nash_probs') is not None
            )

            pre_tags = detect_scene_tags(g, vs, s_info) if is_multi else ['non_supervise']

            # 修复隐性 20% 抽样：teacher_argmax 严格执行 a_teacher
            if exec_mode == 'teacher_argmax':
                exec_a = int(a_teacher)
            elif is_multi and not pending and rng.random() < cfg['student_exec_prob']:
                exec_a = _sample_with_temp(s_info['raw_policy_probs'], temp=0.85, rng=rng)
            elif is_multi and rng.random() < 0.20:
                exec_a = _sample_with_temp(s_info['search_policy_probs'], temp=1.0, rng=rng)
            else:
                exec_a = int(a_teacher)

            actions_to_exec[vs] = exec_a
            step_cache[vs] = {
                'pub_rec': pub_rec,
                'obs_views': obs_views,
                'root_hash': root_hash,
                's_info': s_info,
                'is_multi': is_multi,
                'sup_valid': sup_valid,
                'pre_tags': pre_tags,
                'exec_a': exec_a,
                'opp_lm': opp_lm,
                'f_abort': f_abort,
                'b_abort': b_abort,
                'w_over': w_over,
                'inv_c': inv_c,
                'dev_rev': dev_rev,
            }

        if len(viewer_sides) == 1:
            vs0 = viewer_sides[0]
            opp_s = 1 - vs0
            legal_opp = legal_both[opp_s]
            if opp_mode == 'bot':
                a_opp = opp_actor.select_action(g, opp_s, legal_opp)
            elif opp_mode == 'search':
                a_opp = opp_actor.select_action(g, opp_s, env.tracker, legal_opp, deterministic=True)
            else:
                o_o = collate_public_obs_v3([pubs[opp_s]], device='cpu')
                mk_o = torch.tensor([masks[opp_s]], dtype=torch.bool, device='cpu')
                act_o_t, _, _, opp_h, probs_o_t = opp_actor.act(o_o, None, mk_o, opp_h, deterministic=True)
                if opp_kind == 'self_dagger' and not pending and len(legal_opp) >= 2 and rng.random() < 0.30:
                    a_opp = _sample_with_temp(probs_o_t[0].cpu().numpy(), temp=0.75, rng=rng)
                else:
                    a_opp = int(act_o_t.item())
            actions_to_exec[opp_s] = int(a_opp)

        pubs, _, masks, _, done, info = env.step(actions_to_exec[0], actions_to_exec[1])
        opp_actual_side0 = int(info.get('opp_public_act', -1))
        opp_actual_by_side = {
            0: opp_actual_side0,
            1: int(env.tracker.last_opp_public_action[1]) if not pending else -1,
        }

        for vs in viewer_sides:
            sc = step_cache[vs]
            opp_actual = opp_actual_by_side[vs]
            if 0 <= opp_actual <= 9:
                opp_act_cnt += 1
                if opp_actual >= 4:
                    opp_sw_cnt += 1
            post_tags = detect_scene_tags(g, vs, sc['s_info']) if sc['is_multi'] else ['non_supervise']
            ep_idx_out = (ep_id * 2 + vs) if teacher_side_mode == 'both' else ep_id
            rec = build_distill_record(
                sc['pub_rec'],
                ep_idx_out,
                step_idx,
                sc['s_info'],
                final_outcome=None,
                scene_tags=sc['pre_tags'],
                pre_scene_tags=sc['pre_tags'],
                post_scene_tags=post_tags,
                opp_actual_act=opp_actual,
                supervise_search=sc['is_multi'],
                executed_action=sc['exec_a'],
                obs_views=sc['obs_views'],
                game_id=ep_id,
                pair_id=pair_id,
                split_group=split_group,
                viewer_side=vs,
                public_root_hash=sc['root_hash'],
                opp_legal_mask=sc['opp_lm'],
                supervision_valid=sc['sup_valid'],
                forecast_aborted=sc['f_abort'],
                budget_aborted=sc['b_abort'],
                wall_over_budget=sc['w_over'],
                invalid_cells=sc['inv_c'],
                development_reverted=sc['dev_rev'],
            )
            ep_recs_by_side[vs].append(rec)
            if sc['is_multi']:
                sup_steps += 1
                if sc['sup_valid']:
                    sup_valid_steps += 1
                if 4 <= int(sc['s_info'].get('action_id', -1)) < 10:
                    teacher_sw_argmax += 1
                if float(rec['search_switch_total_prob']) >= 0.5:
                    teacher_sw_ge50 += 1
        step_idx += 1

    trsn = _term_reason(env, info)
    all_recs: list[dict] = []
    for vs in viewer_sides:
        outcome = 1.0 if info['winner'] == vs else (-1.0 if info['winner'] == (1 - vs) else 0.0)
        for r in ep_recs_by_side[vs]:
            r['final_outcome'] = outcome
            r['terminal_reason'] = trsn
        all_recs.extend(ep_recs_by_side[vs])

    return {
        'ep_id': ep_id,
        'seed': actual_seed,
        'opp_kind': opp_kind if len(viewer_sides) == 1 else 'both_search',
        'records': all_recs,
        'sup_steps': sup_steps,
        'sup_valid_steps': sup_valid_steps,
        'total_steps': len(all_recs),
        'sim_errs': sim_errs_ep,
        'timed_out': timed_out_ep,
        'budget_aborted': budget_aborted_ep,
        'wall_over_budget': wall_over_ep,
        'invalid_cells': invalid_cells_ep,
        'worlds_done_sum': worlds_done_sum,
        'worlds_done_cnt': worlds_done_cnt,
        'teacher_sw_argmax': teacher_sw_argmax,
        'teacher_sw_ge50': teacher_sw_ge50,
        'opp_act_cnt': opp_act_cnt,
        'opp_sw_cnt': opp_sw_cnt,
    }


def _load_mix_manifest(path: str) -> list[str]:
    if not path:
        return []
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f'mix_manifest 不存在: {p}')
    data = json.loads(p.read_text(encoding='utf-8'))
    if isinstance(data, dict) and isinstance(data.get('opponents'), dict):
        sched: list[str] = []
        for k, cnt in data['opponents'].items():
            sched.extend([str(k)] * int(cnt))
        return sched
    if isinstance(data, list):
        return [str(x) for x in data]
    raise ValueError(f'无效 mix_manifest 格式: {p}')


def generate_dataset(
    *,
    checkpoint: str,
    out_dir: str | Path,
    target_steps: int = 5000,
    start_seed: int = 50000,
    v3_1_checkpoint: str = '',
    opp_checkpoint: str = '',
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
    teacher_obs_version: str = 'legacy',
    student_obs_version: str = 'legacy',
    record_views: str | list[str] = '',
    teacher_side: str = '0',
    exec_mode: str = 'dagger',
    opp_type: str = 'mix',
    mix_manifest: str = '',
    cover_moves: bool = True,
    development: str = 'routes',
) -> dict:
    if 10000 <= start_seed <= 15000:
        raise ValueError(f'start_seed={start_seed} 与考场种子区间 10000..15000 重叠，请使用 >=50000')
    if target_steps <= 0 and max_games <= 0:
        raise ValueError('target_steps 与 max_games 不能同时为 0')
    parsed_views = _parse_views(record_views) if isinstance(record_views, str) else list(record_views)
    if teacher_obs_version not in VALID_OBS_VIEWS or student_obs_version not in VALID_OBS_VIEWS:
        raise ValueError('非法 teacher/student_obs_version')
    if parsed_views and (teacher_obs_version not in parsed_views or student_obs_version not in parsed_views):
        raise ValueError('record_views 必须同时包含 teacher_obs_version 与 student_obs_version')
    if teacher_side not in ('0', '1', 'balanced', 'both'):
        raise ValueError(f'非法 teacher_side: {teacher_side}')
    if exec_mode not in ('dagger', 'teacher_argmax'):
        raise ValueError(f'非法 exec_mode: {exec_mode}')

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    for old_f in out_path.glob('shard_*.npz'):
        old_f.unlink()

    mix_schedule = _load_mix_manifest(mix_manifest)
    cfg = {
        'checkpoint': str(checkpoint),
        'opp_checkpoint': str(opp_checkpoint),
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
        'start_seed': start_seed,
        'teacher_obs_version': teacher_obs_version,
        'student_obs_version': student_obs_version,
        'record_views': parsed_views,
        'teacher_side': teacher_side,
        'exec_mode': exec_mode,
        'opp_type': opp_type,
        'mix_schedule': mix_schedule,
        'cover_moves': cover_moves,
        'development': development,
    }

    use_schema = SCHEMA_VERSION_V4 if parsed_views else SCHEMA_VERSION
    t0 = time.perf_counter()
    total_games = total_steps = total_sup = total_sup_valid = 0
    total_sim_errs = total_timed_out = total_budget_aborted = total_wall_over = total_invalid_cells = 0
    total_wd_sum = total_wd_cnt = 0
    total_t_sw_arg = total_t_sw_50 = total_opp_act = total_opp_sw = 0
    opp_counts: Counter = Counter()
    tag_counts: Counter = Counter()
    shard_paths: list[str] = []
    shard_buf: list[dict] = []
    next_ep_id = shard_idx = 0

    def _flush_shard():
        nonlocal shard_idx
        if not shard_buf:
            return
        sp = out_path / f'shard_{shard_idx:03d}.npz'
        save_distill_shard(
            sp, shard_buf,
            meta={'shard_idx': shard_idx, 'start_seed': start_seed},
            schema_version=use_schema,
        )
        shard_paths.append(sp.name)
        shard_buf.clear()
        shard_idx += 1

    def _ingest_result(res: dict):
        nonlocal total_games, total_steps, total_sup, total_sup_valid
        nonlocal total_sim_errs, total_timed_out, total_budget_aborted, total_wall_over, total_invalid_cells
        nonlocal total_wd_sum, total_wd_cnt, total_t_sw_arg, total_t_sw_50, total_opp_act, total_opp_sw
        total_games += 1
        total_steps += res['total_steps']
        total_sup += res['sup_steps']
        total_sup_valid += res['sup_valid_steps']
        total_sim_errs += res['sim_errs']
        total_timed_out += res['timed_out']
        total_budget_aborted += res['budget_aborted']
        total_wall_over += res['wall_over_budget']
        total_invalid_cells += res['invalid_cells']
        total_wd_sum += res['worlds_done_sum']
        total_wd_cnt += res['worlds_done_cnt']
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
                    f'[GenDistill] games={total_games} sup={total_sup_valid}/{total_sup} '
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
                    f'[GenDistill] games={total_games} sup={total_sup_valid}/{total_sup} '
                    f'total_steps={total_steps} sim_errs={total_sim_errs} '
                    f'elapsed={time.perf_counter()-t0:.1f}s',
                    flush=True,
                )

    _flush_shard()
    elapsed_s = time.perf_counter() - t0

    verified_recs = 0
    disk_bytes = 0
    for sp_name in shard_paths:
        sp = out_path / sp_name
        disk_bytes += sp.stat().st_size
        recs, _ = load_distill_shard(sp)
        verified_recs += len(recs)
    assert verified_recs == total_steps, f'分片回读步数不一致: {verified_recs} != {total_steps}'
    assert total_sim_errs == 0, f'质量门禁失败: sim_errs={total_sim_errs} > 0'

    manifest = {
        'schema_version': use_schema,
        'cfg': cfg,
        'start_seed': start_seed,
        'total_games': total_games,
        'total_steps': total_steps,
        'supervised_steps': total_sup,
        'supervision_valid_steps': total_sup_valid,
        'shards': shard_paths,
        'opp_distribution': dict(opp_counts),
        'scene_tag_ratios': {k: round(v / max(1, total_sup), 4) for k, v in sorted(tag_counts.items())},
        'teacher_switch_argmax_rate': round(total_t_sw_arg / max(1, total_sup), 4),
        'teacher_switch_ge50_rate': round(total_t_sw_50 / max(1, total_sup), 4),
        'opp_actual_switch_rate': round(total_opp_sw / max(1, total_opp_act), 4),
        'worlds_done_avg': round(total_wd_sum / max(1, total_wd_cnt), 4) if total_wd_cnt else 0.0,
        'sim_errs': total_sim_errs,
        'timed_out': total_timed_out,
        'budget_aborted': total_budget_aborted,
        'wall_over_budget': total_wall_over,
        'invalid_cells': total_invalid_cells,
        'elapsed_s': round(elapsed_s, 1),
        'avg_sec_per_game': round(elapsed_s / max(1, total_games), 2),
        'avg_free_valid_steps_per_game': round(total_sup_valid / max(1, total_games), 2),
        'disk_bytes': disk_bytes,
        'mib_per_10k_steps': round((disk_bytes / (1024 * 1024)) * (10000.0 / max(1, total_steps)), 2),
    }
    (out_path / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print('=== 蒸馏数据质量门禁通过 ===')
    print(json.dumps(manifest, ensure_ascii=False, indent=2), flush=True)
    return manifest


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Roco AI V3.5/V4 DAgger + 搜索教师数据采集器')
    p.add_argument('--checkpoint', type=str, default=str(Path(__file__).parent / 'checkpoints' / 'v3_2_u480.pt'))
    p.add_argument('--opp-checkpoint', type=str, default='')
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
    p.add_argument('--teacher-obs-version', choices=VALID_OBS_VIEWS, default='legacy')
    p.add_argument('--student-obs-version', choices=VALID_OBS_VIEWS, default='legacy')
    p.add_argument('--record-views', type=str, default='', help='逗号分隔多视图，如 legacy,b95,b99')
    p.add_argument('--teacher-side', choices=('0', '1', 'balanced', 'both'), default='0')
    p.add_argument('--exec-mode', choices=('dagger', 'teacher_argmax'), default='dagger')
    p.add_argument('--opp-type', choices=('mix', 'b98_search', 'u480_search', 'raw', 'switch_press', 'heuristic', 'v3_1'), default='mix')
    p.add_argument('--mix-manifest', type=str, default='')
    p.add_argument('--cover-moves', dest='cover_moves', action='store_true', default=True)
    p.add_argument('--no-cover-moves', dest='cover_moves', action='store_false')
    p.add_argument('--development', choices=('off', 'progress', 'forecast', 'routes'), default='routes')
    return p.parse_args(argv)


if __name__ == '__main__':
    a = parse_args()
    generate_dataset(**vars(a))
