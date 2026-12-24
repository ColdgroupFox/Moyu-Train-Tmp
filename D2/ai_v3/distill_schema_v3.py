"""V3.5/V4 搜索蒸馏数据格式、自动场景打标与无损分片读写工具（纯 NumPy + JSON, allow_pickle=False）。"""
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np

from ai_v2.bots_v2 import HeuristicBotV2
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.mechanisms99 import B99_BOOL_KEYS, B99_FLOAT_KEYS, B99_SCHEMA_HASH, MECHANISM_VOCAB_HASH
from ai_v3.obs_v3 import ACTION_DIM, extract_public_obs_v3
from ai_v3.search_v3 import SearchAgentV3

SCHEMA_VERSION = 'v3_5_distill_1'
SCHEMA_VERSION_V4 = 'v4_b99_1'
VALID_OBS_VIEWS = ('legacy', 'b95', 'b99')
_ROOT_HASH_KEYS = (
    'global_ids', 'global_feats', 'own_pet_ids', 'opp_pet_ids',
    'own_slot_feats', 'opp_slot_feats', 'action_mem', 'turn_history',
)


def compute_public_root_hash(obs_dict: dict) -> str:
    """对同一行动前公开根局面的版本无关核心字段做规范化 SHA-256（16 位 hex）。
    注意：排除 slot_feats[52:60]（resources 段），因 legacy 与 b95/b99 对 mana_cap/hunt_mark 编码口径不同。
    """
    payload = {}
    for k in _ROOT_HASH_KEYS:
        if k not in obs_dict:
            continue
        if k in ('own_slot_feats', 'opp_slot_feats'):
            # 保留 [0:52] (基础/五维/公开装备/异常/强化/实时保护) 与 [60:80] (4×5 技能动态)
            payload[k] = [row[:52] + row[60:] for row in obs_dict[k]]
        else:
            payload[k] = obs_dict[k]
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]


def _obs_field_dtype(obs_key: str):
    if obs_key.endswith('_ids'):
        return np.int64
    if obs_key.endswith('_known') or obs_key.endswith('_applicable'):
        return np.bool_
    return np.float32


def _validate_b99_masks_in_obs(obs_dict: dict, label: str = 'b99') -> None:
    for fk in B99_FLOAT_KEYS:
        if fk not in obs_dict:
            continue
        kk = fk + '_known'
        ak = fk + '_applicable'
        v = np.asarray(obs_dict[fk], dtype=np.float32)
        k = np.asarray(obs_dict[kk], dtype=np.bool_)
        a = np.asarray(obs_dict[ak], dtype=np.bool_)
        if v.shape != k.shape or v.shape != a.shape:
            raise ValueError(f'{label}.{fk} shape 不一致: {v.shape} vs {k.shape} vs {a.shape}')
        if (~a & k).any():
            raise ValueError(f'{label}.{fk} 出现非法 mask (applicable=0, known=1)')
        if (a & ~k).any() and not bool((v[a & ~k] == 0.0).all()):
            raise ValueError(f'{label}.{fk} 在 (applicable=1, known=0) 处存在非零值')
        if (~a).any() and not bool((v[~a] == 0.0).all()):
            raise ValueError(f'{label}.{fk} 在 (applicable=0, known=0) 处存在非零值')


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
    executed_action: int | None = None,
    post_scene_tags: list[str] | None = None,
    orig_scene_tags: list[str] | None = None,
    pre_scene_tags: list[str] | None = None,
    nash_source: str | None = None,
    obs_views: dict[str, dict] | None = None,
    game_id: int | None = None,
    pair_id: int | None = None,
    split_group: int | None = None,
    viewer_side: int = 0,
    public_root_hash: str | None = None,
    terminal_reason: str | None = None,
    opp_legal_mask: list[bool] | None = None,
    opp_searched_mask: list[bool] | None = None,
    supervision_valid: bool | None = None,
    forecast_aborted: bool = False,
    budget_aborted: bool = False,
    wall_over_budget: bool = False,
    invalid_cells: int = 0,
    development_reverted: bool = False,
) -> dict[str, Any]:
    """构建单条严格对齐的 V3.5/V4 搜索蒸馏样本记录（兼容非监督占位步以保持 GRU 时序连续）。"""
    opp_nash_probs: list[float] | None = None
    me_evs: list[float] | None = None
    worlds_done: int | None = None
    world_payoff_matrices = None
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
        if search_info.get('opp_nash_probs') is not None:
            opp_nash_probs = [float(x) for x in search_info['opp_nash_probs']]
            if nash_source is None:
                nash_source = 'search_solver'
        if search_info.get('me_evs') is not None:
            me_evs = [float(x) for x in search_info['me_evs']]
        if search_info.get('worlds_done') is not None:
            worlds_done = int(search_info['worlds_done'])
        if search_info.get('world_payoff_matrices') is not None:
            world_payoff_matrices = search_info['world_payoff_matrices']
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
        if search_info.get('worlds_done') is not None:
            worlds_done = int(search_info['worlds_done'])

    if opp_searched_mask is None:
        osm = [False] * ACTION_DIM
        for oid in opp_ids:
            if 0 <= oid < ACTION_DIM:
                osm[oid] = True
    else:
        osm = [bool(x) for x in opp_searched_mask]

    if opp_legal_mask is None:
        olm = list(osm)
    else:
        olm = [bool(x) for x in opp_legal_mask]

    eff_pre_tags = list(pre_scene_tags) if pre_scene_tags is not None else (list(scene_tags) if scene_tags is not None else ['natural'])
    eff_root_hash = public_root_hash if public_root_hash is not None else compute_public_root_hash(obs)
    eff_sim_errs = int(search_info.get('sim_errs', 0))
    eff_timed_out = bool(search_info.get('timed_out', False))
    eff_budget_aborted = bool(budget_aborted or search_info.get('budget_aborted', False))
    eff_wall_over = bool(wall_over_budget or search_info.get('wall_over_budget', False))
    eff_forecast_aborted = bool(forecast_aborted or search_info.get('forecast_aborted', False))
    eff_invalid_cells = int(invalid_cells or search_info.get('invalid_cells', 0))
    eff_dev_reverted = bool(development_reverted or search_info.get('development_reverted', False))

    if supervision_valid is None:
        eff_sup_valid = bool(
            supervise_search
            and eff_sim_errs == 0
            and eff_invalid_cells == 0
            and not eff_timed_out
            and not eff_budget_aborted
            and (worlds_done is None or worlds_done >= 1)
            and opp_nash_probs is not None
        )
    else:
        eff_sup_valid = bool(supervision_valid)

    rec = {
        'obs': obs,
        'episode_id': int(episode_id),
        'step_idx': int(step_idx),
        'game_id': int(episode_id if game_id is None else game_id),
        'pair_id': int(episode_id if pair_id is None else pair_id),
        'split_group': int(episode_id if split_group is None else split_group),
        'viewer_side': int(viewer_side),
        'public_root_hash': eff_root_hash,
        'terminal_reason': terminal_reason,
        'legal_mask': lm,
        'searched_mask': sm,
        'opp_legal_mask': olm,
        'opp_searched_mask': osm,
        'me_action_ids': me_ids,
        'opp_action_ids': opp_ids,
        'payoff_matrix': pm,
        'search_probs': sp,
        'search_switch_total_prob': float(sum(sp[4:10])),
        'raw_probs': rp,
        'opp_probs': op,
        'opp_prior_probs': list(op),
        'opp_nash_probs': opp_nash_probs,
        'me_evs': me_evs,
        'chosen_action': chosen,
        'executed_action': None if executed_action is None else int(executed_action),
        'opp_actual_act': int(opp_actual_act),
        'supervise_search': bool(supervise_search),
        'supervision_valid': eff_sup_valid,
        'scene_tags': list(scene_tags) if scene_tags is not None else ['natural'],
        'scene_tags_pre': eff_pre_tags,
        'post_scene_tags': None if post_scene_tags is None else list(post_scene_tags),
        'orig_scene_tags': None if orig_scene_tags is None else list(orig_scene_tags),
        'pre_scene_tags': list(eff_pre_tags),
        'nash_source': nash_source,
        'worlds_done': worlds_done,
        'world_payoff_matrices': world_payoff_matrices,
        'final_outcome': None if final_outcome is None else float(final_outcome),
        'sim_errs': eff_sim_errs,
        'timed_out': eff_timed_out,
        'forecast_aborted': eff_forecast_aborted,
        'budget_aborted': eff_budget_aborted,
        'wall_over_budget': eff_wall_over,
        'invalid_cells': eff_invalid_cells,
        'development_reverted': eff_dev_reverted,
        'did_depth2': bool(search_info.get('did_depth2', False)),
    }
    if obs_views is not None:
        rec['obs_views'] = obs_views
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
    if 'opp_legal_mask' in rec and len(rec['opp_legal_mask']) != ACTION_DIM:
        raise ValueError(f'opp_legal_mask 长度必须为 {ACTION_DIM}')
    if 'opp_searched_mask' in rec and len(rec['opp_searched_mask']) != ACTION_DIM:
        raise ValueError(f'opp_searched_mask 长度必须为 {ACTION_DIM}')

    if 'obs_views' in rec and rec['obs_views'] is not None:
        views = rec['obs_views']
        for vn, vobs in views.items():
            if vn not in VALID_OBS_VIEWS:
                raise ValueError(f'未知观测视图名: {vn}')
            if vn == 'b99':
                _validate_b99_masks_in_obs(vobs, label=f'obs_views.{vn}')
    elif 'unit_mechanisms' in rec.get('obs', {}):
        _validate_b99_masks_in_obs(rec['obs'], label='obs')

    if not sup:
        return

    if 'opp_searched_mask' in rec and rec['opp_searched_mask'] is not None:
        expected_osm = [False] * ACTION_DIM
        for oid in opp_ids:
            if not (0 <= oid < ACTION_DIM):
                raise ValueError(f'非法 opp_action_id: {oid}')
            expected_osm[oid] = True
        if rec['opp_searched_mask'] != expected_osm:
            raise ValueError('opp_searched_mask 与 opp_action_ids 不一致')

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


def save_distill_shard(
    path: str | Path,
    records: list[dict[str, Any]],
    meta: dict | None = None,
    *,
    schema_version: str | None = None,
) -> Path:
    """将蒸馏样本保存为纯 NumPy 压缩分片（支持 v3_5_distill_1 与 v4_b99_1 多视图，allow_pickle=False）。"""
    if not records:
        raise ValueError('records 不能为空')
    for rec in records:
        validate_distill_record(rec)

    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    has_views = bool(records[0].get('obs_views'))
    use_ver = schema_version or (SCHEMA_VERSION_V4 if has_views else SCHEMA_VERSION)
    payload: dict[str, np.ndarray] = {}

    views_list: list[str] = []
    if use_ver == SCHEMA_VERSION_V4 and has_views:
        views_list = sorted(records[0]['obs_views'].keys())
        for vn in views_list:
            vkeys = list(records[0]['obs_views'][vn].keys())
            for k in vkeys:
                arr = np.array([r['obs_views'][vn][k] for r in records])
                payload[f'obs_{vn}__{k}'] = arr.astype(_obs_field_dtype(k))
    else:
        obs_keys = list(records[0]['obs'].keys())
        for k in obs_keys:
            arr = np.array([r['obs'][k] for r in records])
            payload[f'obs_{k}'] = arr.astype(_obs_field_dtype(k))

    payload['episode_id'] = np.array([r['episode_id'] for r in records], dtype=np.int64)
    payload['step_idx'] = np.array([r['step_idx'] for r in records], dtype=np.int64)
    payload['legal_mask'] = np.array([r['legal_mask'] for r in records], dtype=bool)
    payload['searched_mask'] = np.array([r['searched_mask'] for r in records], dtype=bool)
    payload['search_probs'] = np.array([r['search_probs'] for r in records], dtype=np.float32)
    payload['raw_probs'] = np.array([r['raw_probs'] for r in records], dtype=np.float32)
    payload['opp_probs'] = np.array([r['opp_probs'] for r in records], dtype=np.float32)
    payload['search_switch_total_prob'] = np.array([r['search_switch_total_prob'] for r in records], dtype=np.float32)
    payload['chosen_action'] = np.array([r['chosen_action'] for r in records], dtype=np.int64)
    payload['executed_action'] = np.array([
        -1 if r.get('executed_action') is None else int(r['executed_action']) for r in records
    ], dtype=np.int64)
    payload['worlds_done'] = np.array([
        -1 if r.get('worlds_done') is None else int(r['worlds_done']) for r in records
    ], dtype=np.int64)
    has_nash = np.array([r.get('opp_nash_probs') is not None for r in records], dtype=bool)
    nash_arr = np.zeros((len(records), ACTION_DIM), dtype=np.float32)
    for i, r in enumerate(records):
        if r.get('opp_nash_probs') is not None:
            nash_arr[i] = np.asarray(r['opp_nash_probs'], dtype=np.float32)
    payload['has_opp_nash_probs'] = has_nash
    payload['opp_nash_probs'] = nash_arr
    payload['opp_actual_act'] = np.array([r.get('opp_actual_act', -1) for r in records], dtype=np.int64)
    payload['supervise_search'] = np.array([r.get('supervise_search', True) for r in records], dtype=bool)
    payload['sim_errs'] = np.array([r['sim_errs'] for r in records], dtype=np.int64)
    payload['timed_out'] = np.array([r['timed_out'] for r in records], dtype=bool)
    payload['did_depth2'] = np.array([r['did_depth2'] for r in records], dtype=bool)

    if use_ver == SCHEMA_VERSION_V4:
        payload['game_id'] = np.array([r.get('game_id', r['episode_id']) for r in records], dtype=np.int64)
        payload['pair_id'] = np.array([r.get('pair_id', r['episode_id']) for r in records], dtype=np.int64)
        payload['split_group'] = np.array([r.get('split_group', r['episode_id']) for r in records], dtype=np.int64)
        payload['viewer_side'] = np.array([r.get('viewer_side', 0) for r in records], dtype=np.int64)
        payload['opp_legal_mask'] = np.array([r.get('opp_legal_mask', [False] * ACTION_DIM) for r in records], dtype=bool)
        payload['opp_searched_mask'] = np.array([r.get('opp_searched_mask', [False] * ACTION_DIM) for r in records], dtype=bool)
        payload['supervision_valid'] = np.array([r.get('supervision_valid', r.get('supervise_search', True)) for r in records], dtype=bool)
        payload['forecast_aborted'] = np.array([r.get('forecast_aborted', False) for r in records], dtype=bool)
        payload['budget_aborted'] = np.array([r.get('budget_aborted', False) for r in records], dtype=bool)
        payload['wall_over_budget'] = np.array([r.get('wall_over_budget', False) for r in records], dtype=bool)
        payload['invalid_cells'] = np.array([r.get('invalid_cells', 0) for r in records], dtype=np.int64)
        payload['development_reverted'] = np.array([r.get('development_reverted', False) for r in records], dtype=bool)

    var_rows = []
    for r in records:
        row = {
            'me_action_ids': r['me_action_ids'],
            'opp_action_ids': r['opp_action_ids'],
            'payoff_matrix': r['payoff_matrix'],
            'scene_tags': r['scene_tags'],
            'final_outcome': r['final_outcome'],
        }
        for opt_k in (
            'me_evs', 'post_scene_tags', 'orig_scene_tags', 'pre_scene_tags',
            'scene_tags_pre', 'nash_source', 'world_payoff_matrices',
            'public_root_hash', 'terminal_reason',
        ):
            if r.get(opt_k) is not None:
                row[opt_k] = r[opt_k]
        var_rows.append(row)
    payload['var_rows_json'] = np.array(json.dumps(var_rows, ensure_ascii=False))
    shard_meta = {'schema_version': use_ver, 'num_records': len(records), **(meta or {})}
    if use_ver == SCHEMA_VERSION_V4:
        shard_meta['views'] = views_list
        shard_meta['b99_schema_hash'] = B99_SCHEMA_HASH
        shard_meta['mechanism_vocab_hash'] = MECHANISM_VOCAB_HASH
    payload['meta_json'] = np.array(json.dumps(shard_meta, ensure_ascii=False))
    np.savez_compressed(str(out_path), **payload)
    return out_path


def load_distill_shard(path: str | Path, *, obs_view: str | None = None) -> tuple[list[dict[str, Any]], dict]:
    """无损回读蒸馏分片（allow_pickle=False，兼容 v3_5_distill_1 与 v4_b99_1）并逐条校验对齐契约。"""
    data = np.load(str(path), allow_pickle=False)
    meta = json.loads(str(data['meta_json']))
    var_rows = json.loads(str(data['var_rows_json']))
    is_v4 = (meta.get('schema_version') == SCHEMA_VERSION_V4) or any('__' in k for k in data.files if k.startswith('obs_'))
    views_map: dict[str, list[str]] = {}
    if is_v4:
        for fk in data.files:
            if fk.startswith('obs_') and '__' in fk:
                vn, key = fk[4:].split('__', 1)
                views_map.setdefault(vn, []).append(key)
        default_view = obs_view or ('b99' if 'b99' in views_map else sorted(views_map.keys())[0])
        if default_view not in views_map:
            raise ValueError(f'分片 {path} 不含观测视图 {default_view}，可选: {sorted(views_map.keys())}')
    else:
        obs_keys = [k[4:] for k in data.files if k.startswith('obs_')]
        default_view = None

    n = int(data['episode_id'].shape[0])
    opp_act_arr = data['opp_actual_act'] if 'opp_actual_act' in data else np.full((n,), -1, dtype=np.int64)
    sup_arr = data['supervise_search'] if 'supervise_search' in data else np.ones((n,), dtype=bool)
    exec_arr = data['executed_action'] if 'executed_action' in data else None
    wdone_arr = data['worlds_done'] if 'worlds_done' in data else None
    has_nash_arr = data['has_opp_nash_probs'] if 'has_opp_nash_probs' in data else None
    nash_arr = data['opp_nash_probs'] if 'opp_nash_probs' in data else None
    game_arr = data['game_id'] if 'game_id' in data else None
    pair_arr = data['pair_id'] if 'pair_id' in data else None
    split_arr = data['split_group'] if 'split_group' in data else None
    vside_arr = data['viewer_side'] if 'viewer_side' in data else None
    olm_arr = data['opp_legal_mask'] if 'opp_legal_mask' in data else None
    osm_arr = data['opp_searched_mask'] if 'opp_searched_mask' in data else None
    sval_arr = data['supervision_valid'] if 'supervision_valid' in data else None
    fab_arr = data['forecast_aborted'] if 'forecast_aborted' in data else None
    bab_arr = data['budget_aborted'] if 'budget_aborted' in data else None
    wob_arr = data['wall_over_budget'] if 'wall_over_budget' in data else None
    inv_arr = data['invalid_cells'] if 'invalid_cells' in data else None
    drv_arr = data['development_reverted'] if 'development_reverted' in data else None

    records: list[dict[str, Any]] = []
    for i in range(n):
        if is_v4:
            obs_views = {
                vn: {k: data[f'obs_{vn}__{k}'][i].tolist() for k in keys}
                for vn, keys in views_map.items()
            }
            obs = obs_views[default_view]
        else:
            obs_views = None
            obs = {k: data[f'obs_{k}'][i].tolist() for k in obs_keys}
        vr = var_rows[i]
        op_list = [float(x) for x in data['opp_probs'][i].tolist()]
        exec_v = None if (exec_arr is None or int(exec_arr[i]) < 0) else int(exec_arr[i])
        wdone_v = None if (wdone_arr is None or int(wdone_arr[i]) < 0) else int(wdone_arr[i])
        nash_v = (
            [float(x) for x in nash_arr[i].tolist()]
            if (has_nash_arr is not None and nash_arr is not None and bool(has_nash_arr[i]))
            else None
        )
        ep_i = int(data['episode_id'][i])
        rec = {
            'obs': obs,
            'episode_id': ep_i,
            'step_idx': int(data['step_idx'][i]),
            'game_id': ep_i if game_arr is None else int(game_arr[i]),
            'pair_id': ep_i if pair_arr is None else int(pair_arr[i]),
            'split_group': ep_i if split_arr is None else int(split_arr[i]),
            'viewer_side': 0 if vside_arr is None else int(vside_arr[i]),
            'public_root_hash': vr.get('public_root_hash'),
            'terminal_reason': vr.get('terminal_reason'),
            'legal_mask': [bool(x) for x in data['legal_mask'][i].tolist()],
            'searched_mask': [bool(x) for x in data['searched_mask'][i].tolist()],
            'me_action_ids': vr['me_action_ids'],
            'opp_action_ids': vr['opp_action_ids'],
            'payoff_matrix': vr['payoff_matrix'],
            'search_probs': [float(x) for x in data['search_probs'][i].tolist()],
            'search_switch_total_prob': float(data['search_switch_total_prob'][i]),
            'raw_probs': [float(x) for x in data['raw_probs'][i].tolist()],
            'opp_probs': op_list,
            'opp_prior_probs': list(op_list),
            'opp_nash_probs': nash_v,
            'me_evs': vr.get('me_evs'),
            'chosen_action': int(data['chosen_action'][i]),
            'executed_action': exec_v,
            'opp_actual_act': int(opp_act_arr[i]),
            'supervise_search': bool(sup_arr[i]),
            'supervision_valid': bool(sup_arr[i]) if sval_arr is None else bool(sval_arr[i]),
            'scene_tags': vr['scene_tags'],
            'scene_tags_pre': vr.get('scene_tags_pre', vr.get('pre_scene_tags', vr['scene_tags'])),
            'post_scene_tags': vr.get('post_scene_tags'),
            'orig_scene_tags': vr.get('orig_scene_tags'),
            'pre_scene_tags': vr.get('pre_scene_tags'),
            'nash_source': vr.get('nash_source'),
            'worlds_done': wdone_v,
            'world_payoff_matrices': vr.get('world_payoff_matrices'),
            'final_outcome': vr['final_outcome'],
            'sim_errs': int(data['sim_errs'][i]),
            'timed_out': bool(data['timed_out'][i]),
            'forecast_aborted': False if fab_arr is None else bool(fab_arr[i]),
            'budget_aborted': False if bab_arr is None else bool(bab_arr[i]),
            'wall_over_budget': False if wob_arr is None else bool(wob_arr[i]),
            'invalid_cells': 0 if inv_arr is None else int(inv_arr[i]),
            'development_reverted': False if drv_arr is None else bool(drv_arr[i]),
            'did_depth2': bool(data['did_depth2'][i]),
        }
        if olm_arr is not None:
            rec['opp_legal_mask'] = [bool(x) for x in olm_arr[i].tolist()]
        if osm_arr is not None:
            rec['opp_searched_mask'] = [bool(x) for x in osm_arr[i].tolist()]
        if obs_views is not None:
            rec['obs_views'] = obs_views
        validate_distill_record(rec)
        records.append(rec)
    return records, meta


def recompute_pre_action_scene_tags_from_obs(
    own_slot_feats: np.ndarray | list,
    opp_slot_feats: np.ndarray | list,
    orig_tags: list[str],
) -> list[str]:
    """从行动前公开观测张量无损还原 3 个可变前态场景标签，其余标签原样保留。"""
    from ai_v3.obs_v3 import SLOT_SKILLS_START_V3, SLOT_SKILL_DYNAMIC_DIM

    own_f = np.asarray(own_slot_feats, dtype=np.float64)
    opp_f = np.asarray(opp_slot_feats, dtype=np.float64)
    own_act = int(np.argmax(own_f[:, 1]))
    opp_act = int(np.argmax(opp_f[:, 1]))
    opp_active_ok = float(opp_f[opp_act, 1]) > 0.5
    own_active_ok = float(own_f[own_act, 1]) > 0.5

    opp_max_hp = max(1, int(round(float(opp_f[opp_act, 3]) * 1000.0)))
    opp_hp = int(round(float(opp_f[opp_act, 2]) * opp_max_hp))
    own_max_hp = max(1, int(round(float(own_f[own_act, 3]) * 1000.0)))
    own_hp = int(round(float(own_f[own_act, 2]) * own_max_hp))
    own_cost = max(1, int(round(float(own_f[own_act, 4]) * 4.0)))
    own_alive_cnt = sum(1 for s in range(6) if float(own_f[s, 0]) > 0.5)
    has_bench = any(s != own_act and float(own_f[s, 0]) > 0.5 for s in range(6))

    sk_f = own_f[own_act, SLOT_SKILLS_START_V3:].reshape(4, SLOT_SKILL_DYNAMIC_DIM)
    has_low_pp = False
    for k in range(4):
        if float(sk_f[k, 0]) > 0.5:
            max_pp = max(1, int(round(float(sk_f[k, 3]) * 20.0)))
            cur_pp = 0 if float(sk_f[k, 2]) > 0.5 else int(round(float(sk_f[k, 1]) * max_pp))
            if cur_pp <= 1:
                has_low_pp = True

    pre_flags = {
        'low_hp_kill': opp_active_ok and (0 < opp_hp <= int(0.25 * opp_max_hp)),
        'core_protect': own_active_ok and (own_cost >= 3 and 0 < own_hp <= int(0.35 * own_max_hp) and has_bench),
        'endgame_pp': own_active_ok and (own_alive_cnt <= 3 and has_low_pp),
    }
    kept = [t for t in orig_tags if t not in ('low_hp_kill', 'core_protect', 'endgame_pp')]
    for t in ('low_hp_kill', 'core_protect', 'endgame_pp'):
        if pre_flags[t]:
            kept.append(t)
    return kept


def reconstruct_nash_from_record(
    me_action_ids: list[int],
    opp_action_ids: list[int],
    payoff_matrix: list[list[float]] | np.ndarray,
    raw_probs: np.ndarray | list[float],
    opp_prior_probs: np.ndarray | list[float],
    search_probs: np.ndarray | list[float] | None = None,
    *,
    solver: str = 'regret',
    iters: int = 25,
    alpha_me: float = 0.05,
    alpha_opp: float = 0.50,
    tol: float = 1e-5,
) -> dict[str, Any]:
    """按原始动作 ID 精确调用 solve_simultaneous_game 重建对手求解策略 y 与收益 M @ y（严禁静默回退到 p）。"""
    from ai_v3.search_v3 import solve_simultaneous_game

    me_ids = [int(a) for a in me_action_ids]
    opp_ids = [int(a) for a in opp_action_ids]
    pm = np.asarray(payoff_matrix, dtype=np.float64)
    if pm.ndim != 2 or pm.shape != (len(me_ids), len(opp_ids)) or not len(me_ids) or not len(opp_ids):
        raise ValueError(f'无效收益矩阵形状: {pm.shape} vs ({len(me_ids)}, {len(opp_ids)})')
    if not np.isfinite(pm).all():
        raise ValueError('收益矩阵包含 NaN/Inf，无法重建求解分布')

    rp = np.asarray(raw_probs, dtype=np.float64)
    op = np.asarray(opp_prior_probs, dtype=np.float64)
    p_me = np.array([max(1e-6, float(rp[a])) for a in me_ids], dtype=np.float64)
    p_me /= max(1e-12, float(p_me.sum()))
    p_opp = np.array([max(0.0, float(op[a])) for a in opp_ids], dtype=np.float64)
    p_opp_sum = float(p_opp.sum())
    p_opp = p_opp / p_opp_sum if p_opp_sum > 1e-12 else (np.ones(len(opp_ids), dtype=np.float64) / len(opp_ids))

    x_s, y_s, ev_y = solve_simultaneous_game(
        pm, p_me, p_opp, solver=solver, iters=iters, alpha_me=alpha_me, alpha_opp=alpha_opp,
    )
    x_full = np.zeros((ACTION_DIM,), dtype=np.float64)
    y_full = np.zeros((ACTION_DIM,), dtype=np.float64)
    for i, a in enumerate(me_ids):
        x_full[a] = float(x_s[i])
    for j, a in enumerate(opp_ids):
        y_full[a] = float(y_s[j])

    max_x_err = None
    if search_probs is not None:
        sp = np.asarray(search_probs, dtype=np.float64)
        max_x_err = float(np.max(np.abs(x_full - sp)))
        if max_x_err > tol:
            raise ValueError(f'重建 x 与已存 search_probs 误差超限: {max_x_err:.3e} > {tol:.3e}')

    return {
        'x_probs': x_full.astype(np.float32),
        'opp_nash_probs': y_full.astype(np.float32),
        'me_evs': [float(v) for v in ev_y],
        'max_x_err': max_x_err,
        'source': f'reconstructed_{solver}{iters}',
    }


def derive_round1_dataset(
    src_dir: str | Path,
    dst_dir: str | Path,
    *,
    beta_sk: float = 20.0,
    eps_sk: float = 0.05,
    beta_sw: float = 25.0,
    eps_sw: float = 0.08,
    gate_blend_stay: float = 0.5,
    tol: float = 1e-5,
) -> dict[str, Any]:
    """只读读取原 Round-1 分片，离线生成含 orig/pre 双标签与 prior/nash 双分布的派生分片及审计统计。"""
    from ai_v3.distill_train_v3 import build_calibrated_distill_targets, compute_distill_sample_weight

    src = Path(src_dir)
    dst = Path(dst_dir)
    if src.resolve() == dst.resolve():
        raise ValueError('dst_dir 不得与 src_dir 相同，严禁覆盖原始蒸馏数据')
    dst.mkdir(parents=True, exist_ok=True)
    shard_files = sorted(src.glob('shard_*.npz'))
    if not shard_files:
        raise FileNotFoundError(f'{src} 下未找到 shard_*.npz')

    tag_keys = ('low_hp_kill', 'core_protect', 'endgame_pp')
    orig_cnt = {k: 0 for k in tag_keys}
    pre_cnt = {k: 0 for k in tag_keys}
    over_cnt = {k: 0 for k in tag_keys}
    miss_cnt = {k: 0 for k in tag_keys}
    any_tag_chg = w_chg = w_up = w_dn = hi_w_chg = 0
    max_x_err = 0.0
    max_ev_chg = tgt_top_chg = sign_chg_free = sign_chg_hi = 0
    total_steps = tot_sup = to_sup = err_sup = invalid_mat_sup = 0
    valid_sup = free_valid = hi_valid = free_all = hi_all = 0
    gaps_p: list[float] = []
    gaps_y: list[float] = []
    best_second_y: list[float] = []
    ep0_step16_check = None
    out_shards: list[str] = []

    for sf in shard_files:
        recs, meta = load_distill_shard(sf)
        new_recs: list[dict[str, Any]] = []
        for r in recs:
            total_steps += 1
            orig_tags = list(r['scene_tags'])
            pre_tags = recompute_pre_action_scene_tags_from_obs(
                r['obs']['own_slot_feats'], r['obs']['opp_slot_feats'], orig_tags,
            ) if r['supervise_search'] else list(orig_tags)
            nr = dict(r)
            nr['orig_scene_tags'] = orig_tags
            nr['pre_scene_tags'] = pre_tags
            nr['scene_tags'] = pre_tags

            if r['supervise_search']:
                tot_sup += 1
                if r['timed_out']:
                    to_sup += 1
                if int(r['sim_errs']) != 0:
                    err_sup += 1
                me_ids = r['me_action_ids']
                opp_ids = r['opp_action_ids']
                pm = np.asarray(r['payoff_matrix'], dtype=np.float64)
                valid_mat = (
                    pm.ndim == 2 and pm.shape == (len(me_ids), len(opp_ids))
                    and len(me_ids) > 0 and len(opp_ids) > 0 and bool(np.isfinite(pm).all())
                )
                if not valid_mat:
                    invalid_mat_sup += 1
                is_clean = (not r['timed_out']) and (int(r['sim_errs']) == 0) and valid_mat
                sm = r['searched_mask']
                has_sk = any(sm[:4])
                has_sw = any(sm[4:10])
                q_sw = float(sum(r['search_probs'][4:10]))
                if has_sk and has_sw:
                    free_all += 1
                    if q_sw >= 0.5:
                        hi_all += 1
                if is_clean:
                    valid_sup += 1
                    if has_sk and has_sw:
                        free_valid += 1
                        if q_sw >= 0.5:
                            hi_valid += 1

                if sf.name == 'shard_000.npz' and int(r['episode_id']) == 0 and int(r['step_idx']) == 16:
                    opp_f = np.asarray(r['obs']['opp_slot_feats'], dtype=np.float64)
                    opp_act = int(np.argmax(opp_f[:, 1]))
                    mhp = max(1, int(round(float(opp_f[opp_act, 3]) * 1000.0)))
                    hp = int(round(float(opp_f[opp_act, 2]) * mhp))
                    ep0_step16_check = {
                        'opp_hp': hp,
                        'opp_max_hp': mhp,
                        'orig_tags': orig_tags,
                        'pre_tags': pre_tags,
                    }

                old_set, new_set = set(orig_tags), set(pre_tags)
                chg = False
                for t in tag_keys:
                    o, nw = (t in old_set), (t in new_set)
                    if o:
                        orig_cnt[t] += 1
                    if nw:
                        pre_cnt[t] += 1
                    if o and not nw:
                        over_cnt[t] += 1
                    if nw and not o:
                        miss_cnt[t] += 1
                    if o != nw:
                        chg = True
                if chg:
                    any_tag_chg += 1

                sp_arr = np.asarray(r['search_probs'], dtype=np.float32)
                rp_arr = np.asarray(r['raw_probs'], dtype=np.float32)
                op_arr = np.asarray(r['opp_probs'], dtype=np.float32)
                tgt_p, gap_p = build_calibrated_distill_targets(
                    me_ids, opp_ids, pm, sp_arr, rp_arr, op_arr, True,
                    beta_sk=beta_sk, eps_sk=eps_sk, beta_sw=beta_sw, eps_sw=eps_sw,
                    gate_blend_stay=gate_blend_stay, ev_source='prior',
                )
                w_old = compute_distill_sample_weight(orig_tags, q_sw=q_sw, ev_gap=gap_p)
                w_new = compute_distill_sample_weight(pre_tags, q_sw=q_sw, ev_gap=gap_p)
                if abs(w_old - w_new) > 1e-9:
                    w_chg += 1
                    if w_new > w_old:
                        w_up += 1
                    else:
                        w_dn += 1
                    if has_sk and has_sw and q_sw >= 0.5:
                        hi_w_chg += 1

                if valid_mat:
                    rebuilt = reconstruct_nash_from_record(
                        me_ids, opp_ids, pm, rp_arr, op_arr, sp_arr, tol=tol,
                    )
                    if rebuilt['max_x_err'] is not None:
                        max_x_err = max(max_x_err, float(rebuilt['max_x_err']))
                    nr['opp_nash_probs'] = rebuilt['opp_nash_probs'].tolist()
                    nr['me_evs'] = rebuilt['me_evs']
                    nr['nash_source'] = rebuilt['source']

                    p_opp_vec = np.array([max(0.0, float(op_arr[a])) for a in opp_ids], dtype=np.float64)
                    ps = float(p_opp_vec.sum())
                    p_opp_vec = p_opp_vec / ps if ps > 1e-12 else (np.ones(len(opp_ids)) / len(opp_ids))
                    ev_p = pm @ p_opp_vec
                    ev_y = np.asarray(rebuilt['me_evs'], dtype=np.float64)
                    if me_ids[int(np.argmax(ev_p))] != me_ids[int(np.argmax(ev_y))]:
                        max_ev_chg += 1
                    tgt_y, gap_y = build_calibrated_distill_targets(
                        me_ids, opp_ids, pm, sp_arr, rp_arr, op_arr, True,
                        beta_sk=beta_sk, eps_sk=eps_sk, beta_sw=beta_sw, eps_sw=eps_sw,
                        gate_blend_stay=gate_blend_stay, opp_nash_probs=rebuilt['opp_nash_probs'],
                        ev_source='nash',
                    )
                    if int(np.argmax(tgt_p)) != int(np.argmax(tgt_y)):
                        tgt_top_chg += 1
                    gaps_p.append(float(gap_p))
                    gaps_y.append(float(gap_y))
                    if len(ev_y) >= 2:
                        s_ev = np.sort(ev_y)
                        best_second_y.append(float(s_ev[-1] - s_ev[-2]))
                    if has_sk and has_sw:
                        sk_idx = [j for j, a in enumerate(me_ids) if a < 4]
                        sw_idx = [j for j, a in enumerate(me_ids) if 4 <= a < 10]
                        dp = float(max(ev_p[j] for j in sw_idx) - max(ev_p[j] for j in sk_idx))
                        dy = float(max(ev_y[j] for j in sw_idx) - max(ev_y[j] for j in sk_idx))
                        if abs(dp) > 1e-8 and abs(dy) > 1e-8 and (dp * dy < 0):
                            sign_chg_free += 1
                            if q_sw >= 0.5:
                                sign_chg_hi += 1

            new_recs.append(nr)

        out_meta = {**meta, 'derived_from': str(src), 'batch': 'batch93_derived'}
        save_distill_shard(dst / sf.name, new_recs, meta=out_meta)
        out_shards.append(sf.name)

    stats = {
        'src_dir': str(src),
        'dst_dir': str(dst),
        'shards': out_shards,
        'total_steps': total_steps,
        'supervised_steps_before_filter': tot_sup,
        'timed_out_supervised': to_sup,
        'sim_err_supervised': err_sup,
        'invalid_matrix_supervised': invalid_mat_sup,
        'supervised_steps_after_filter': valid_sup,
        'free_switch_before_filter': free_all,
        'free_switch_after_filter': free_valid,
        'high_conf_free_before_filter': hi_all,
        'high_conf_free_after_filter': hi_valid,
        'scene_tags': {
            'orig_counts': orig_cnt,
            'pre_counts': pre_cnt,
            'over_marked': over_cnt,
            'under_marked': miss_cnt,
            'any_tag_changed': any_tag_chg,
            'weight_changed': w_chg,
            'weight_up': w_up,
            'weight_down': w_dn,
            'high_conf_free_weight_changed': hi_w_chg,
            'ep0_step16_check': ep0_step16_check,
        },
        'ev_comparison': {
            'max_x_err': max_x_err,
            'max_ev_action_changed': max_ev_chg,
            'target_top1_changed': tgt_top_chg,
            'free_stay_switch_sign_changed': sign_chg_free,
            'high_conf_free_sign_changed': sign_chg_hi,
            'median_ev_gap_prior': float(np.median(gaps_p)) if gaps_p else 0.0,
            'median_ev_gap_nash': float(np.median(gaps_y)) if gaps_y else 0.0,
            'median_best_vs_second_nash': float(np.median(best_second_y)) if best_second_y else 0.0,
        },
    }
    (dst / 'audit_stats.json').write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding='utf-8')
    return stats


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
                ep_recs.append(build_distill_record(
                    pub0, ep_id, step_idx, s_info, final_outcome=None, scene_tags=tags, executed_action=int(a0),
                ))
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
