"""V3.5 搜索蒸馏数据格式、自动场景打标与无损分片读写工具（纯 NumPy + JSON, allow_pickle=False）。"""
import json
from pathlib import Path
from typing import Any

import numpy as np

from ai_v2.bots_v2 import HeuristicBotV2
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.obs_v3 import ACTION_DIM, extract_public_obs_v3
from ai_v3.search_v3 import SearchAgentV3

SCHEMA_VERSION = 'v3_5_distill_1'


def detect_scene_tags(game, side: int, search_info: dict) -> list[str]:
    """根据公开局面与搜索诊断自动打标场景类型。"""
    tags = ['natural']
    opp = 1 - side
    own_team = game.battle.teams[side]
    opp_team = game.battle.teams[opp]
    own_front = own_team.front
    opp_front = opp_team.front

    # 1) 留换收益差明显
    me_ids = search_info.get('me_action_ids') or []
    me_evs = search_info.get('me_evs') or []
    stay_evs = [ev for aid, ev in zip(me_ids, me_evs) if aid < 4]
    sw_evs = [ev for aid, ev in zip(me_ids, me_evs) if 4 <= aid < 10]
    if stay_evs and sw_evs and abs(max(stay_evs) - max(sw_evs)) >= 0.04:
        tags.append('stay_switch_divergence')

    # 2) 残血斩杀
    if 0 < opp_front.hp <= int(0.25 * max(1, opp_front.maximum)):
        tags.append('low_hp_kill')

    # 3) 高费核心保护
    own_pet = game.spec[side][own_team.active]
    own_cost = int(getattr(own_pet, 'cost', 0) or 0) or 1
    if own_cost >= 3 and 0 < own_front.hp <= int(0.35 * max(1, own_front.maximum)) and own_team.bench():
        tags.append('core_protect')

    # 4) 双换反抓
    opp_probs = search_info.get('opp_prior_probs') or []
    opp_sw_prob = sum(opp_probs[4:10]) if len(opp_probs) >= 10 else 0.0
    if search_info.get('active_switch_overtook_stay') and opp_sw_prob >= 0.15:
        tags.append('double_switch_catch')

    # 5) 残局 PP 临界
    pps = game.pp[side][own_team.active]
    if sum(1 for m in own_team.members if m.hp > 0) <= 3 and any(p <= 1 for p in pps):
        tags.append('endgame_pp')

    return tags


def build_distill_record(
    obs: dict,
    episode_id: int,
    step_idx: int,
    search_info: dict,
    *,
    final_outcome: float | None = None,
    scene_tags: list[str] | None = None,
    opp_actual_act: int = -1,
    supervise_search: bool = True,
) -> dict[str, Any]:
    """构建单条严格对齐的 V3.5 搜索蒸馏样本记录（兼容非监督占位步以保持 GRU 时序连续）。"""
    if supervise_search:
        me_ids = [int(x) for x in search_info['me_action_ids']]
        opp_ids = [int(x) for x in search_info['opp_action_ids']]
        lm = [bool(x) for x in search_info['legal_mask']]
        sm = [bool(x) for x in search_info['searched_mask']]
        sp = [float(x) for x in search_info['search_policy_probs']]
        rp = [float(x) for x in search_info['raw_policy_probs']]
        op = [float(x) for x in search_info['opp_prior_probs']]
        pm = [[float(v) for v in row] for row in search_info['payoff_matrix']]
        chosen = int(search_info.get('action_id', me_ids[0] if me_ids else 10))
    else:
        lm = [bool(x) for x in search_info.get('legal_mask', [False] * 10 + [True])]
        sm = [bool(x) for x in search_info.get('searched_mask', [False] * ACTION_DIM)]
        me_ids = [int(x) for x in search_info.get('me_action_ids', [])]
        opp_ids = [int(x) for x in search_info.get('opp_action_ids', [])]
        sp = [float(x) for x in search_info.get('search_policy_probs', [0.0] * ACTION_DIM)]
        rp = [float(x) for x in search_info.get('raw_policy_probs', [0.0] * ACTION_DIM)]
        op = [float(x) for x in search_info.get('opp_prior_probs', [0.0] * ACTION_DIM)]
        pm = [[float(v) for v in row] for row in search_info.get('payoff_matrix', [])]
        chosen = int(search_info.get('action_id', 10))

    rec = {
        'obs': obs,
        'episode_id': int(episode_id),
        'step_idx': int(step_idx),
        'legal_mask': lm,
        'searched_mask': sm,
        'me_action_ids': me_ids,
        'opp_action_ids': opp_ids,
        'payoff_matrix': pm,
        'search_probs': sp,
        'search_switch_total_prob': float(sum(sp[4:10])),
        'raw_probs': rp,
        'opp_probs': op,
        'chosen_action': chosen,
        'opp_actual_act': int(opp_actual_act),
        'supervise_search': bool(supervise_search),
        'scene_tags': list(scene_tags) if scene_tags is not None else ['natural'],
        'final_outcome': None if final_outcome is None else float(final_outcome),
        'sim_errs': int(search_info.get('sim_errs', 0)),
        'timed_out': bool(search_info.get('timed_out', False)),
        'did_depth2': bool(search_info.get('did_depth2', False)),
    }
    validate_distill_record(rec)
    return rec


def validate_distill_record(rec: dict[str, Any], *, tol: float = 1e-4) -> None:
    """严格校验行列对齐、掩码一致性与概率分布合法性（非监督占位步放宽矩阵要求）。"""
    me_ids = rec['me_action_ids']
    opp_ids = rec['opp_action_ids']
    pm = rec['payoff_matrix']
    lm = rec['legal_mask']
    sm = rec['searched_mask']
    sp = rec['search_probs']
    rp = rec['raw_probs']
    op = rec['opp_probs']
    sup = bool(rec.get('supervise_search', True))

    if len(lm) != ACTION_DIM or len(sm) != ACTION_DIM:
        raise ValueError(f'mask 长度必须为 {ACTION_DIM}')
    if len(sp) != ACTION_DIM or len(rp) != ACTION_DIM or len(op) != ACTION_DIM:
        raise ValueError(f'probs 长度必须为 {ACTION_DIM}')

    if not sup:
        return

    # searched_mask 与 me_action_ids 严格一致，且必然是 legal_mask 子集
    expected_sm = [False] * ACTION_DIM
    for aid in me_ids:
        if not (0 <= aid < ACTION_DIM):
            raise ValueError(f'非法 me_action_id: {aid}')
        if not lm[aid]:
            raise ValueError(f'已搜索动作 {aid} 不在 legal_mask 内')
        expected_sm[aid] = True
    if sm != expected_sm:
        raise ValueError('searched_mask 与 me_action_ids 不一致')

    # payoff_matrix 行列与动作 ID 严格 1-to-1 对应
    if len(pm) != len(me_ids):
        raise ValueError(f'payoff_matrix 行数 {len(pm)} != len(me_action_ids) {len(me_ids)}')
    for row in pm:
        if len(row) != len(opp_ids):
            raise ValueError(f'payoff_matrix 列数 {len(row)} != len(opp_action_ids) {len(opp_ids)}')

    # 未搜索位概率必须严格为 0.0
    for k in range(ACTION_DIM):
        if not sm[k] and abs(sp[k]) > 1e-9:
            raise ValueError(f'未搜索动作 {k} 的 search_probs 非零: {sp[k]}')

    sp_sum = sum(sp)
    if abs(sp_sum - 1.0) > tol:
        raise ValueError(f'search_probs 概率和异常: {sp_sum}')
    rp_sum = sum(rp)
    if abs(rp_sum - 1.0) > tol:
        raise ValueError(f'raw_probs 概率和异常: {rp_sum}')
    if opp_ids:
        op_sum = sum(op)
        if abs(op_sum - 1.0) > tol:
            raise ValueError(f'opp_probs 概率和异常: {op_sum}')


def save_distill_shard(path: str | Path, records: list[dict[str, Any]], meta: dict | None = None) -> Path:
    """将蒸馏样本保存为纯 NumPy 压缩分片（变长字段存 JSON，allow_pickle=False）。"""
    if not records:
        raise ValueError('records 不能为空')
    for rec in records:
        validate_distill_record(rec)

    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    obs_keys = list(records[0]['obs'].keys())
    payload: dict[str, np.ndarray] = {}
    for k in obs_keys:
        arr = np.array([r['obs'][k] for r in records])
        payload[f'obs_{k}'] = arr.astype(np.int64 if k.endswith('_ids') else np.float32)

    payload['episode_id'] = np.array([r['episode_id'] for r in records], dtype=np.int64)
    payload['step_idx'] = np.array([r['step_idx'] for r in records], dtype=np.int64)
    payload['legal_mask'] = np.array([r['legal_mask'] for r in records], dtype=bool)
    payload['searched_mask'] = np.array([r['searched_mask'] for r in records], dtype=bool)
    payload['search_probs'] = np.array([r['search_probs'] for r in records], dtype=np.float32)
    payload['raw_probs'] = np.array([r['raw_probs'] for r in records], dtype=np.float32)
    payload['opp_probs'] = np.array([r['opp_probs'] for r in records], dtype=np.float32)
    payload['search_switch_total_prob'] = np.array([r['search_switch_total_prob'] for r in records], dtype=np.float32)
    payload['chosen_action'] = np.array([r['chosen_action'] for r in records], dtype=np.int64)
    payload['opp_actual_act'] = np.array([r.get('opp_actual_act', -1) for r in records], dtype=np.int64)
    payload['supervise_search'] = np.array([r.get('supervise_search', True) for r in records], dtype=bool)
    payload['sim_errs'] = np.array([r['sim_errs'] for r in records], dtype=np.int64)
    payload['timed_out'] = np.array([r['timed_out'] for r in records], dtype=bool)
    payload['did_depth2'] = np.array([r['did_depth2'] for r in records], dtype=bool)

    var_rows = [
        {
            'me_action_ids': r['me_action_ids'],
            'opp_action_ids': r['opp_action_ids'],
            'payoff_matrix': r['payoff_matrix'],
            'scene_tags': r['scene_tags'],
            'final_outcome': r['final_outcome'],
        }
        for r in records
    ]
    payload['var_rows_json'] = np.array(json.dumps(var_rows, ensure_ascii=False))
    shard_meta = {'schema_version': SCHEMA_VERSION, 'num_records': len(records), **(meta or {})}
    payload['meta_json'] = np.array(json.dumps(shard_meta, ensure_ascii=False))
    np.savez_compressed(str(out_path), **payload)
    return out_path


def load_distill_shard(path: str | Path) -> tuple[list[dict[str, Any]], dict]:
    """无损回读蒸馏分片（allow_pickle=False）并逐条校验对齐契约。"""
    data = np.load(str(path), allow_pickle=False)
    meta = json.loads(str(data['meta_json']))
    var_rows = json.loads(str(data['var_rows_json']))
    obs_keys = [k[4:] for k in data.files if k.startswith('obs_')]
    n = int(data['episode_id'].shape[0])
    opp_act_arr = data['opp_actual_act'] if 'opp_actual_act' in data else np.full((n,), -1, dtype=np.int64)
    sup_arr = data['supervise_search'] if 'supervise_search' in data else np.ones((n,), dtype=bool)
    records: list[dict[str, Any]] = []
    for i in range(n):
        obs = {k: data[f'obs_{k}'][i].tolist() for k in obs_keys}
        vr = var_rows[i]
        rec = {
            'obs': obs,
            'episode_id': int(data['episode_id'][i]),
            'step_idx': int(data['step_idx'][i]),
            'legal_mask': [bool(x) for x in data['legal_mask'][i].tolist()],
            'searched_mask': [bool(x) for x in data['searched_mask'][i].tolist()],
            'me_action_ids': vr['me_action_ids'],
            'opp_action_ids': vr['opp_action_ids'],
            'payoff_matrix': vr['payoff_matrix'],
            'search_probs': [float(x) for x in data['search_probs'][i].tolist()],
            'search_switch_total_prob': float(data['search_switch_total_prob'][i]),
            'raw_probs': [float(x) for x in data['raw_probs'][i].tolist()],
            'opp_probs': [float(x) for x in data['opp_probs'][i].tolist()],
            'chosen_action': int(data['chosen_action'][i]),
            'opp_actual_act': int(opp_act_arr[i]),
            'supervise_search': bool(sup_arr[i]),
            'scene_tags': vr['scene_tags'],
            'final_outcome': vr['final_outcome'],
            'sim_errs': int(data['sim_errs'][i]),
            'timed_out': bool(data['timed_out'][i]),
            'did_depth2': bool(data['did_depth2'][i]),
        }
        validate_distill_record(rec)
        records.append(rec)
    return records, meta


def generate_distill_smoke(
    model,
    *,
    num_games: int = 1,
    max_steps_per_game: int = 6,
    out_path: str | Path | None = None,
    seed: int = 10000,
) -> tuple[list[dict[str, Any]], dict]:
    """极轻量冒烟：生成 1–2 局样本并可选落盘回读校验（不跑大规模数据生成）。"""
    env = LadderBattleEnvV3(mode='meta_teams', max_turns=100, use_pbrs=False, seed=seed)
    agent = SearchAgentV3(model, depth=1, num_worlds=2, top_k_opp_moves=3, top_k_opp_switches=2, seed=seed + 11)
    records: list[dict[str, Any]] = []
    for ep_id in range(num_games):
        g_seed = seed + ep_id * 37
        env.reset(seed=g_seed)
        agent.reset()
        bot = HeuristicBotV2(seed=g_seed + 1)
        ep_recs: list[dict[str, Any]] = []
        step_idx = 0
        done = False
        info = {'winner': -1}
        while not done and step_idx < max_steps_per_game:
            legal0 = env.legal_commands(0)
            pub0 = extract_public_obs_v3(env.game, 0, env.tracker)
            a0 = agent.select_action(env.game, 0, env.tracker, legal0, deterministic=True)
            s_info = agent.last_search_info
            if s_info.get('reason') not in ('opp_pending', 'no_legal', 'single_legal') and s_info.get('opp_action_ids'):
                tags = detect_scene_tags(env.game, 0, s_info)
                ep_recs.append(build_distill_record(pub0, ep_id, step_idx, s_info, final_outcome=None, scene_tags=tags))
            a1 = bot.select_action(env.game, 1, env.legal_commands(1))
            _, _, _, _, done, info = env.step(a0, a1)
            step_idx += 1
        outcome = 1.0 if info['winner'] == 0 else (-1.0 if info['winner'] == 1 else 0.0) if done else None
        for r in ep_recs:
            r['final_outcome'] = outcome
        records.extend(ep_recs)

    meta = {'num_games': num_games, 'num_records': len(records), 'seed': seed}
    if out_path is not None and records:
        p = save_distill_shard(out_path, records, meta=meta)
        loaded, loaded_meta = load_distill_shard(p)
        return loaded, loaded_meta
    return records, meta
