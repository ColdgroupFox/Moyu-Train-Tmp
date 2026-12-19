"""严格对齐摸鱼微端战斗标记清单的观测编码 + 非对称特权 Critic 编码。"""
from rules28 import ENV, WEATHER
from ai.team_preset import MIRROR_PET_NAMES

ACTIONS = ('m0', 'm1', 'm2', 'm3', 's0', 's1', 's2', 's3', 's4', 's5', 'wait')
ACTION_DIM = len(ACTIONS)
_ACTION_INDEX = {cmd: idx for idx, cmd in enumerate(ACTIONS)}

_PET_INDEX = {name: idx for idx, name in enumerate(MIRROR_PET_NAMES)}
_PET_SLOTS = len(MIRROR_PET_NAMES) + 1  # 6 已知 + 1 未知

_STATUSES = (
    '睡眠', '麻醉', '冰冻', '混乱', '恐惧', '迷惑', '束缚',
    '烧伤', '恶梦', '中毒', '剧毒', '寄生', '诅咒',
)
_STAGE_KEYS = ('攻击', '防御', '魔攻', '魔防', '速度', '命中', '闪避')

_WEATHERS = ('', *WEATHER)
_WEATHER_IDX = {w: i for i, w in enumerate(_WEATHERS)}
_ENVS = ('', *ENV)
_ENV_IDX = {e: i for i, e in enumerate(_ENVS)}

# 摸鱼微端清单中的可见防控技能 ID
_GUARD_SIDS = (3810, 3811, 2647, 2646, 3634, 3910, 3673, 3675, 3438)
_GUARD_LOCAL_KEYS = (
    'yaojie', 'xuanhua', 'changyu_fixed_red', 'anyue_swap',
    'tengwu', 'park', 'zhengui_guard', 'xilun_guard', 'nahuo',
)


def action_to_idx(cmd: str) -> int:
    return _ACTION_INDEX[cmd]


def idx_to_action(idx: int) -> str:
    return ACTIONS[idx]


def legal_mask(legal_cmds) -> list[bool]:
    allowed = set(legal_cmds)
    return [cmd in allowed for cmd in ACTIONS]


def _one_hot(idx: int, size: int) -> list[float]:
    vec = [0.0] * size
    if 0 <= idx < size:
        vec[idx] = 1.0
    return vec


def _guard_turns(loc: dict, turn: int) -> float:
    best = 0
    for k in _GUARD_LOCAL_KEYS:
        until = loc.get(k, -1)
        if isinstance(until, int) and until >= turn:
            best = max(best, until - turn + 1)
    return min(6, best) / 6.0


def _heal_mods_flags(subj) -> tuple[float, float, float, float]:
    """提取定额减疗、百分比减疗、增疗（对齐摸鱼清单通用精力回复标记）。"""
    flat_down = 0.0
    rate_down = 0.0
    rate_up = 0.0
    for mod in getattr(subj, 'modifiers', {}).values():
        if not isinstance(mod, dict):
            continue
        kind = mod.get('kind', '')
        val = float(mod.get('value', 0) or 0)
        if kind == '定额减疗':
            flat_down += abs(val)
        elif kind == '减疗':
            rate_down = max(rate_down, val)
        elif kind == '增疗':
            rate_up = max(rate_up, val)
    return (
        min(1.0, flat_down / 150.0),
        min(1.0, rate_down / 100.0),
        min(1.0, rate_up / 100.0),
        1.0 if subj.rates('禁疗') else 0.0,
    )


def _encode_slot_public(game, viewer_side: int, target_side: int, slot: int, revealed: bool) -> list[float]:
    is_own = (viewer_side == target_side)
    team = game.battle.teams[target_side]
    subj = team.members[slot]
    pet = game.spec[target_side][slot]
    mem = game.memory[target_side][slot]
    loc = mem.get('local', {})
    turn = game.turn

    if not is_own and not revealed:
        # 未暴露敌方槽位：仅保留“未暴露”占位特征，其余全 0
        pet_oh = _one_hot(len(MIRROR_PET_NAMES), _PET_SLOTS)
        # 与已暴露槽位保持完全一致的长度
        return pet_oh + [0.0] * (_SLOT_TAIL_DIM)

    pet_oh = _one_hot(_PET_INDEX.get(pet.name, len(MIRROR_PET_NAMES)), _PET_SLOTS)
    alive = 1.0 if subj.hp > 0 else 0.0
    is_active = 1.0 if team.active == slot else 0.0
    hp_ratio = subj.hp / max(1, subj.maximum)
    max_hp_norm = min(1.5, subj.maximum / 1000.0)
    shield_norm = min(1.0, subj.shield / 500.0)

    # 摸鱼实战中己方可知六维基础面板；敌方未暴露面板未知置 0
    if is_own:
        stats_vec = [
            pet.attack / 600.0,
            pet.defense / 600.0,
            pet.magic / 600.0,
            pet.resist / 600.0,
            pet.speed / 600.0,
        ]
    else:
        stats_vec = [0.0, 0.0, 0.0, 0.0, 0.0]

    # 13 种异常（诅咒换下清、其余按实际 ticks）
    status_vec = [1.0 if st in subj.ticks else 0.0 for st in _STATUSES]
    # 7 项强化 + 暴击等级（在场显示，换下归 0）
    if is_active:
        stage_vec = [subj.stages.get(k, 0) / 6.0 for k in _STAGE_KEYS] + [subj.critical / 2.0]
        locked_flag = 1.0 if subj.locked else 0.0
        imm_status = 1.0 if (loc.get('immune', -1) >= turn or subj.rates('免控')) else 0.0
        imm_neg = 1.0 if (loc.get('negative', -1) >= turn or subj.immune_down) else 0.0
        imm_expel = 1.0 if subj.defence.get('self_expel_immune') else 0.0
        extra_pp = 1.0 if loc.get('extra_pp', -1) >= turn else 0.0
        flat_down, rate_down, rate_up, heal_block = _heal_mods_flags(subj)
        heal_invert = 1.0 if loc.get('reverse', -1) >= turn else 0.0
        guard_t = _guard_turns(loc, turn)
    else:
        stage_vec = [0.0] * 8
        locked_flag = 0.0
        imm_status = 0.0
        imm_neg = 0.0
        imm_expel = 0.0
        extra_pp = 0.0
        flat_down, rate_down, rate_up, heal_block = (0.0, 0.0, 0.0, 0.0)
        heal_invert = 0.0
        guard_t = 0.0

    # 4 技能 PP 比例 + 空 PP + 抓瞎次数（摸鱼双方均可见 PP 与抓瞎）
    blind_map = mem.get('blind', {})
    skills_vec = []
    pps = game.pp[target_side][slot]
    for sk_idx, sk in enumerate(pet.skills[:4]):
        cur_pp = pps[sk_idx] if sk_idx < len(pps) else 0
        max_pp = max(1, sk.pp)
        skills_vec.extend([
            max(0.0, cur_pp) / max_pp,
            1.0 if cur_pp <= 0 else 0.0,
            min(3, int(blind_map.get(str(sk_idx), 0))) / 3.0,
        ])
    while len(skills_vec) < 12:
        skills_vec.extend([0.0, 0.0, 0.0])

    # 摸鱼微端清单中的专属自身标记
    songs = mem.get('songs', 0) / 3.0
    melody = mem.get('melody', 0) / 6.0
    fanshi = min(6, mem.get('fanshi', 0)) / 6.0
    fanshi_backlash = 1.0 if mem.get('fanshi', 0) >= 6 else 0.0
    mana = mem.get('mana', 0) / 4.0
    pandora_shadow = 1.0 if mem.get('shadow') else 0.0
    rewind_left = mem.get('rewind_left', 0) / 3.0
    xielv = mem.get('xielv', 0) / 3.0
    enter_t = loc.get('non_lead_enter')
    pending_rewind = (
        min(5, max(0, turn - enter_t)) / 5.0
        if (is_active and enter_t is not None and not loc.get('rewound_this_stay') and mem.get('rewind_left', 0) > 0)
        else 0.0
    )
    nuhuo = min(1.0, mem.get('nuhuo', 0) / max(1, subj.maximum))
    yanying = mem.get('yanying', 0) / 4.0

    # 摸鱼微端清单中的目标印记（由对方挂在当前槽位上的）
    opp_side = 1 - target_side
    opp_active_slot = game.battle.teams[opp_side].active
    opp_active_mem = game.memory[opp_side][opp_active_slot]
    charmed = 1.0 if slot in opp_active_mem.get('charmed_targets', []) else 0.0
    time_rewound = 1.0 if mem.get('time_rewound') else 0.0
    xilun_shorten = 1.0 if mem.get('xilun_shorten') else 0.0
    zhengui_vuln = min(1.0, mem.get('zhengui_vuln_pct', 0) / 100.0)

    return (
        pet_oh
        + [alive, is_active, hp_ratio, max_hp_norm, shield_norm]
        + stats_vec
        + status_vec
        + stage_vec
        + [locked_flag, imm_status, imm_neg, imm_expel, extra_pp, flat_down, rate_down, rate_up, heal_block, heal_invert, guard_t]
        + skills_vec
        + [songs, melody, fanshi, fanshi_backlash, mana, pandora_shadow, rewind_left, xielv, pending_rewind, nuhuo, yanying]
        + [charmed, time_rewound, xilun_shorten, zhengui_vuln]
    )


# 5 + 5 + 13 + 8 + 11 + 12 + 11 + 4 = 69
_SLOT_TAIL_DIM = 69
_SLOT_DIM = _PET_SLOTS + _SLOT_TAIL_DIM  # 76

# 战报增量 37 = 11 + 11 + 1 + 4 + 4 + 2 + 2 + 2
DELTA_DIM = 37


def zero_delta() -> list[float]:
    return [0.0] * DELTA_DIM


def summarize_turn_events(
    events: list[dict],
    cmds: tuple[str, str],
    hp_before: tuple[int, int],
    max_hp: tuple[int, int],
    hp_after: tuple[int, int],
    shield_before: tuple[int, int],
    shield_after: tuple[int, int],
    weather_changed: bool,
    env_changed: bool,
) -> tuple[list[float], list[float]]:
    """从单步结算事件抽取双方各自的公开战报增量（供 GRU 推导隐藏状态）。"""
    first_side = None
    hit = [0.0, 0.0]
    crit = [0.0, 0.0]
    eff = [0.0, 0.0]
    res = [0.0, 0.0]
    for ev in events:
        etype = ev.get('event')
        side = ev.get('side')
        if etype == '排序' and first_side is None and side in (0, 1):
            first_side = side
        elif etype in ('效果', '改向效果') and side in (0, 1):
            det = ev.get('detail') or {}
            if det.get('follow'):
                continue
            chk = det.get('check') or {}
            if chk.get('hit'):
                hit[side] = 1.0
            if det.get('critical'):
                crit[side] = 1.0
            rel = str(det.get('relation', '1'))
            if rel in ('2', '4'):
                eff[side] = 1.0
            elif rel.startswith('1/'):
                res[side] = 1.0

    deltas = []
    for s in (0, 1):
        opp = 1 - s
        own_act = _one_hot(_ACTION_INDEX.get(cmds[s], 10), ACTION_DIM)
        opp_act = _one_hot(_ACTION_INDEX.get(cmds[opp], 10), ACTION_DIM)
        hp_d_own = max(-1.0, min(1.0, (hp_after[s] - hp_before[s]) / max(1, max_hp[s])))
        hp_d_opp = max(-1.0, min(1.0, (hp_after[opp] - hp_before[opp]) / max(1, max_hp[opp])))
        sh_d_own = max(-1.0, min(1.0, (shield_after[s] - shield_before[s]) / 500.0))
        sh_d_opp = max(-1.0, min(1.0, (shield_after[opp] - shield_before[opp]) / 500.0))
        deltas.append(
            own_act
            + opp_act
            + [
                1.0 if first_side == s else 0.0,
                hit[s], crit[s], eff[s], res[s],
                hit[opp], crit[opp], eff[opp], res[opp],
                hp_d_own, hp_d_opp,
                sh_d_own, sh_d_opp,
                1.0 if weather_changed else 0.0,
                1.0 if env_changed else 0.0,
            ]
        )
    return deltas[0], deltas[1]


def extract_public_obs(
    game,
    side: int,
    turn_delta: list[float] | None = None,
    revealed_foe_slots: set[int] | None = None,
) -> list[float]:
    """提取实战完全可见的公共观测向量（Actor 唯一输入）。"""
    opp = 1 - side
    w = game.fields.weather
    e = game.fields.environment
    w_oh = _one_hot(_WEATHER_IDX.get(w.active, 0), len(_WEATHERS))
    e_oh = _one_hot(_ENV_IDX.get(e.active, 0), len(_ENVS))

    own_team = game.battle.teams[side]
    opp_team = game.battle.teams[opp]
    pending = 1.0 if (not own_team.front.hp and own_team.bench()) else 0.0

    global_vec = (
        [
            min(1.0, game.turn / 100.0),
            sum(1 for m in own_team.members if m.hp > 0) / 6.0,
            sum(1 for m in opp_team.members if m.hp > 0) / 6.0,
            pending,
            1.0 if game.battle.confined[side] else 0.0,
            1.0 if game.battle.restricted[side] else 0.0,
            w.rounds / 6.0 if w.active else 0.0,
            e.rounds / 6.0 if e.active else 0.0,
        ]
        + w_oh
        + e_oh
    )

    own_slots = []
    for idx in range(6):
        if idx < len(own_team.members):
            own_slots.extend(_encode_slot_public(game, side, side, idx, True))
        else:
            own_slots.extend([0.0] * _SLOT_DIM)

    rev = revealed_foe_slots if revealed_foe_slots is not None else {opp_team.active}
    opp_slots = []
    for idx in range(6):
        if idx < len(opp_team.members):
            opp_slots.extend(_encode_slot_public(game, side, opp, idx, idx in rev))
        else:
            opp_slots.extend([0.0] * _SLOT_DIM)

    delta_vec = turn_delta if turn_delta is not None else zero_delta()
    return global_vec + own_slots + opp_slots + delta_vec


def _encode_side_privileged(game, s: int) -> list[float]:
    team = game.battle.teams[s]
    slot = team.active
    pet = game.spec[s][slot]
    mem = game.memory[s][slot]
    loc = mem.get('local', {})
    turn = game.turn

    pw = loc.get('power_weak') or {}
    pw_active = 1.0 if pw.get('until', -1) >= turn or pw.get('perm') else 0.0
    pw_pct = (pw.get('pct', 0) / 100.0) if pw_active else 0.0
    pw_perm = 1.0 if (pw_active and pw.get('perm')) else 0.0

    anyue_mode = loc.get('anyue_mode', '')
    anyue_val = 1.0 if anyue_mode == 'mag_to_phys' else (-1.0 if anyue_mode == 'phys_to_mag' else 0.0)
    aura = mem.get('team_aura', '')
    aura_def = 1.0 if aura == 'def_down_12' else 0.0
    aura_atk = 1.0 if aura == 'atk_up_12' else 0.0

    return [
        # 塞勒姆隐藏窗口
        1.0 if loc.get('yingkong_next_prio') else 0.0,
        1.0 if loc.get('yaojie_next_nebula') else 0.0,
        1.0 if loc.get('liuyun_resist_next') else 0.0,
        min(3, loc.get('foe_stay_turns', 0)) / 3.0,
        # 美狄亚隐藏方向与光环
        anyue_val,
        aura_def,
        aura_atk,
        1.0 if mem.get('changyu_used') else 0.0,
        # 雾影灵仙隐藏窗口
        1.0 if loc.get('xiaming_heal', -1) >= turn else 0.0,
        # 厄影潘多拉隐藏状态
        1.0 if mem.get('saved') else 0.0,
        1.0 if mem.get('started') else 0.0,
        # 艾莉丝贝斯隐藏增幅
        min(1.0, loc.get('qianlu_power_up', 0) / 100.0),
        1.0 if loc.get('qianlu_status_del') else 0.0,
        1.0 if loc.get('rewound_this_stay') else 0.0,
        # 通用隐藏虚弱与面板
        pw_pct,
        pw_perm,
        pet.attack / 600.0,
        pet.defense / 600.0,
        pet.magic / 600.0,
        pet.resist / 600.0,
        pet.speed / 600.0,
    ]


def extract_privileged_obs(game, side: int) -> list[float]:
    """提取仅训练期 Critic 使用的隐藏特权特征（严禁进入 Actor）。"""
    return _encode_side_privileged(game, side) + _encode_side_privileged(game, 1 - side)


# 动态计算精确维度常量
_GLOBAL_DIM = 8 + len(_WEATHERS) + len(_ENVS)
PUBLIC_OBS_DIM = _GLOBAL_DIM + 6 * _SLOT_DIM + 6 * _SLOT_DIM + DELTA_DIM
PRIVILEGED_OBS_DIM = 21 * 2
