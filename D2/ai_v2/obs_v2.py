"""零泄露通用多宠观测编码（ID Embedding + 通用特征）+ 独立特权 Critic 编码。"""
from contextlib import closing
from dataclasses import dataclass, field
import sqlite3

from affinity import ELEMENTS, relation as type_relation
import ladder
import pets
from rules28 import ENV, WEATHER

ACTIONS = ('m0', 'm1', 'm2', 'm3', 's0', 's1', 's2', 's3', 's4', 's5', 'wait')
ACTION_DIM = len(ACTIONS)
_ACTION_INDEX = {cmd: idx for idx, cmd in enumerate(ACTIONS)}

STATUSES = (
    '睡眠', '麻醉', '冰冻', '混乱', '恐惧', '迷惑', '束缚',
    '烧伤', '恶梦', '中毒', '剧毒', '寄生', '诅咒',
)
STAGE_KEYS = ('攻击', '防御', '魔攻', '魔防', '速度', '命中', '闪避')

# ---- 稳定词表：索引 0 永久保留给 UNK / 未暴露 / 空 ----

PET_NAMES = tuple(sorted(pets.REGISTRY.keys()))
PET_VOCAB = {name: idx + 1 for idx, name in enumerate(PET_NAMES)}
PET_VOCAB_SIZE = len(PET_NAMES) + 1


def _build_skill_vocab() -> dict[int, int]:
    sids: set[int] = set()
    for plugin in pets.REGISTRY.values():
        for sid in (getattr(plugin, 'default_skills', ()) or ()):
            sids.add(int(sid))
        for sid in (getattr(plugin, 'skill_pool', ()) or ()):
            sids.add(int(sid))
    try:
        uri = ladder.DB.resolve().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True)) as con:
            for (sid,) in con.execute('SELECT DISTINCT skill_id FROM skills WHERE skill_id IS NOT NULL'):
                sids.add(int(sid))
    except Exception:
        pass
    ordered = sorted(sids)
    return {sid: idx + 1 for idx, sid in enumerate(ordered)}


SKILL_VOCAB = _build_skill_vocab()
SKILL_VOCAB_SIZE = len(SKILL_VOCAB) + 1

TYPE_VOCAB = {name: idx + 1 for idx, name in enumerate(ELEMENTS)}
TYPE_VOCAB_SIZE = len(ELEMENTS) + 1

WEATHER_VOCAB = {name: idx + 1 for idx, name in enumerate(WEATHER)}
WEATHER_VOCAB_SIZE = len(WEATHER) + 1

ENV_VOCAB = {name: idx + 1 for idx, name in enumerate(ENV)}
ENV_VOCAB_SIZE = len(ENV) + 1

# 真实有效的通用防护/免控/免负持续态键（移除旧 obs.py 已失效的 zhengui_guard / xilun_guard）
_GUARD_LOCAL_KEYS = (
    'yaojie', 'xuanhua', 'changyu_fixed_red', 'anyue_swap',
    'tengwu', 'park', 'zhengui', 'nahuo',
)

# 维度常量
# global_feats: turn, own_alive, opp_alive, own_alive_cost, opp_revealed_cost,
#               pending, own_confined, own_restricted, opp_confined, opp_restricted,
#               weather_rounds, env_rounds
GLOBAL_FEAT_DIM = 12

# slot_feats:
#   base(5): alive, is_active, hp_ratio, cost_norm, shield_norm
#   own_only(6): max_hp_norm, atk, def, mag, res, spd  (敌方恒为 0)
#   statuses(13)
#   stages+crit(8)
#   flags(11): locked, imm_status, imm_neg, imm_expel, extra_pp,
#              flat_down, rate_down, rate_up, heal_block, heal_invert, guard_turns
#   skills(4 * 5 = 20): observed, pp_ratio, pp_zero, max_pp_norm, blind_norm
SLOT_FEAT_DIM = 5 + 6 + len(STATUSES) + (len(STAGE_KEYS) + 1) + 11 + (4 * 5)  # 63

# delta: own_act(11) + opp_act(11) + [first, hit/crit/eff/res*2, hp_d*2, sh_d*2, w_chg, e_chg](15)
DELTA_DIM = 37

# active_skill_feats: per active own skill slot (4, 12)
#   [is_phys, is_mag, is_status, power_norm, pp_ratio, pp_zero, prio_norm,
#    type_mult_norm, used_last_turn, repeat_ge2, own_has_guard_or_immune, skill_valid]
ACTIVE_SKILL_FEAT_DIM = 12

# action_mem: own_last_act(10) + opp_last_public_act(10) + [consec_norm, last_opp_hp_loss, last_opp_new_status](3)
ACTION_MEM_DIM = 23

# privileged_obs:
#   per team: 6 * (alive, hp_ratio, max_hp_norm, shield_norm, cost_norm, atk, def, mag, res, spd, 4*(pp_ratio, pp_zero)) = 6 * 18 = 108
#   per team active hidden: 22
PRIV_PER_SLOT_DIM = 18
PRIV_ACTIVE_HIDDEN_DIM = 22
PRIV_SIDE_DIM = 6 * PRIV_PER_SLOT_DIM + PRIV_ACTIVE_HIDDEN_DIM  # 130
PRIVILEGED_OBS_DIM = PRIV_SIDE_DIM * 2  # 260


def action_to_idx(cmd: str) -> int:
    return _ACTION_INDEX[cmd]


def idx_to_action(idx: int) -> str:
    return ACTIONS[idx]


def legal_mask(legal_cmds) -> list[bool]:
    """生成与 11 维 ACTIONS 顺序严格对齐的布尔掩码。"""
    allowed = set(legal_cmds)
    return [cmd in allowed for cmd in ACTIONS]


def _one_hot(idx: int, size: int) -> list[float]:
    vec = [0.0] * size
    if 0 <= idx < size:
        vec[idx] = 1.0
    return vec


def zero_delta() -> list[float]:
    return [0.0] * DELTA_DIM


@dataclass
class PublicBattleTracker:
    """严格战争迷雾追踪器：只记录真实亮出过的敌宠槽位、公开暴露的技能槽与公开动作记忆。"""

    revealed_foe_slots: list[set[int]] = field(default_factory=lambda: [set(), set()])
    exposed_foe_skills: list[dict[int, set[int]]] = field(default_factory=lambda: [{}, {}])
    last_own_action: list[int] = field(default_factory=lambda: [-1, -1])
    last_opp_public_action: list[int] = field(default_factory=lambda: [-1, -1])
    consec_skill_key: list[tuple[int, int] | None] = field(default_factory=lambda: [None, None])
    consec_skill_count: list[int] = field(default_factory=lambda: [0, 0])
    last_turn_opp_hp_loss: list[float] = field(default_factory=lambda: [0.0, 0.0])
    last_turn_opp_new_status: list[float] = field(default_factory=lambda: [0.0, 0.0])

    def reset(self, active0: int, active1: int) -> None:
        self.revealed_foe_slots = [{active1}, {active0}]
        self.exposed_foe_skills = [{active1: set()}, {active0: set()}]
        self.last_own_action = [-1, -1]
        self.last_opp_public_action = [-1, -1]
        self.consec_skill_key = [None, None]
        self.consec_skill_count = [0, 0]
        self.last_turn_opp_hp_loss = [0.0, 0.0]
        self.last_turn_opp_new_status = [0.0, 0.0]

    def observe_active(self, active0: int, active1: int) -> None:
        for viewer, opp_active in ((0, active1), (1, active0)):
            self.revealed_foe_slots[viewer].add(opp_active)
            self.exposed_foe_skills[viewer].setdefault(opp_active, set())

    def reveal_skill(self, viewer_side: int, foe_slot: int, skill_idx: int) -> None:
        if 0 <= skill_idx < 4:
            self.revealed_foe_slots[viewer_side].add(foe_slot)
            self.exposed_foe_skills[viewer_side].setdefault(foe_slot, set()).add(skill_idx)

    def update_from_events(
        self,
        events: list[dict],
        cmds: tuple[str, str],
        active_before: tuple[int, int],
        active_after: tuple[int, int],
        *,
        front_hp_before: tuple[int, int] | None = None,
        front_hp_after: tuple[int, int] | None = None,
        ticks_before: tuple[set[str], set[str]] | None = None,
        ticks_after: tuple[set[str], set[str]] | None = None,
    ) -> None:
        """仅当对手确实发动某格技能（未在出招前被吞/取消/换宠）时才标记该技能槽已暴露并更新公开动作记忆。"""
        self.observe_active(active_after[0], active_after[1])
        executed_move = [False, False]
        switched_to: list[int | None] = [None, None]
        for ev in events:
            et = ev.get('event')
            sd = ev.get('side')
            if sd not in (0, 1):
                continue
            if et in ('出招', '效果', '改向效果'):
                det = ev.get('detail') or {}
                if ev.get('slot', 0) == 0 and not det.get('follow'):
                    executed_move[sd] = True
            elif et == '主动换宠':
                slot = ev.get('slot')
                if isinstance(slot, int):
                    self.revealed_foe_slots[1 - sd].add(slot)
                    self.exposed_foe_skills[1 - sd].setdefault(slot, set())
                    switched_to[sd] = slot
            elif et == '阵亡补位':
                slot = ev.get('slot')
                if isinstance(slot, int):
                    self.revealed_foe_slots[1 - sd].add(slot)
                    self.exposed_foe_skills[1 - sd].setdefault(slot, set())
                    if switched_to[sd] is None:
                        switched_to[sd] = slot

        for opp in (0, 1):
            cmd = cmds[opp]
            if executed_move[opp] and isinstance(cmd, str) and len(cmd) == 2 and cmd[0] == 'm' and cmd[1].isdigit():
                self.reveal_skill(1 - opp, active_before[opp], int(cmd[1]))

        # 更新双方动作记忆（敌方动作严格仅来自公开出招/换宠事件）
        for s in (0, 1):
            opp = 1 - s
            own_cmd = cmds[s]
            own_idx = _ACTION_INDEX.get(own_cmd, -1) if isinstance(own_cmd, str) else -1
            if 0 <= own_idx <= 9:
                self.last_own_action[s] = own_idx
            else:
                self.last_own_action[s] = -1

            if 0 <= own_idx <= 3 and active_after[s] == active_before[s]:
                key = (active_before[s], own_idx)
                if self.consec_skill_key[s] == key:
                    self.consec_skill_count[s] += 1
                else:
                    self.consec_skill_key[s] = key
                    self.consec_skill_count[s] = 1
            else:
                self.consec_skill_key[s] = None
                self.consec_skill_count[s] = 0

            # 敌方公开动作：仅当本回合公开换宠或成功发动技能时才记录
            if switched_to[opp] is not None and 0 <= switched_to[opp] < 6:
                self.last_opp_public_action[s] = 4 + switched_to[opp]
            elif executed_move[opp] and isinstance(cmds[opp], str) and len(cmds[opp]) == 2 and cmds[opp][0] == 'm' and cmds[opp][1].isdigit():
                sk_i = int(cmds[opp][1])
                if 0 <= sk_i < 4 and sk_i in self.exposed_foe_skills[s].get(active_before[opp], set()):
                    self.last_opp_public_action[s] = sk_i
                else:
                    self.last_opp_public_action[s] = -1
            else:
                self.last_opp_public_action[s] = -1

            if front_hp_before is not None and front_hp_after is not None:
                self.last_turn_opp_hp_loss[s] = 1.0 if front_hp_after[opp] < front_hp_before[opp] else 0.0
            if ticks_before is not None and ticks_after is not None:
                self.last_turn_opp_new_status[s] = 1.0 if (ticks_after[opp] - ticks_before[opp]) else 0.0


def _skill_blind_norm(mem: dict, loc: dict, sk_idx: int) -> float:
    """统一读取全部三种实际致盲键：blind / blind_turns / kefa_blind_slot。"""
    key = str(sk_idx)
    val = 0
    blind_map = mem.get('blind')
    if isinstance(blind_map, dict):
        val = max(val, int(blind_map.get(key, 0) or 0))
    bt_map = loc.get('blind_turns')
    if isinstance(bt_map, dict):
        val = max(val, int(bt_map.get(key, 0) or 0))
    kefa_slot = loc.get('kefa_blind_slot')
    if kefa_slot is not None and int(kefa_slot) == sk_idx:
        val = max(val, 1)
    return min(3, max(0, val)) / 3.0


def _generic_guard_turns(loc: dict, turn: int) -> float:
    best = 0
    for k in _GUARD_LOCAL_KEYS:
        until = loc.get(k, -1)
        if isinstance(until, int) and until >= turn:
            best = max(best, until - turn + 1)
    return min(6, best) / 6.0


def _heal_mods_flags(subj) -> tuple[float, float, float, float]:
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


def _pet_cost_norm(pet) -> float:
    c = int(getattr(pet, 'cost', 0) or 0)
    return (c if c > 0 else 1) / 5.0


def _encode_slot_public_v2(
    game,
    viewer_side: int,
    target_side: int,
    slot: int,
    revealed: bool,
    exposed_skills: set[int],
):
    is_own = (viewer_side == target_side)
    team = game.battle.teams[target_side]
    subj = team.members[slot]
    pet = game.spec[target_side][slot]
    mem = game.memory[target_side][slot]
    loc = mem.get('local', {})
    turn = game.turn

    if not is_own and not revealed:
        return 0, [0, 0], [0, 0, 0, 0], [0.0] * SLOT_FEAT_DIM

    pet_id = PET_VOCAB.get(pet.name, 0)
    type_ids = [TYPE_VOCAB.get(t, 0) for t in pet.types[:2]]
    while len(type_ids) < 2:
        type_ids.append(0)

    alive = 1.0 if subj.hp > 0 else 0.0
    is_active = 1.0 if team.active == slot else 0.0
    hp_ratio = max(0.0, subj.hp) / max(1, subj.maximum)
    cost_norm = _pet_cost_norm(pet)
    shield_norm = min(1.0, max(0, subj.shield) / 500.0)

    if is_own:
        own_stats = [
            min(1.5, subj.maximum / 1000.0),
            pet.attack / 600.0,
            pet.defense / 600.0,
            pet.magic / 600.0,
            pet.resist / 600.0,
            pet.speed / 600.0,
        ]
    else:
        own_stats = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]

    status_vec = [1.0 if st in subj.ticks else 0.0 for st in STATUSES]

    if is_active:
        stage_vec = [subj.stages.get(k, 0) / 6.0 for k in STAGE_KEYS] + [subj.critical / 2.0]
        locked_flag = 1.0 if subj.locked else 0.0
        imm_status = 1.0 if (loc.get('immune', -1) >= turn or subj.rates('免控')) else 0.0
        imm_neg = 1.0 if (loc.get('negative', -1) >= turn or subj.immune_down) else 0.0
        imm_expel = 1.0 if subj.defence.get('self_expel_immune') else 0.0
        extra_pp = 1.0 if loc.get('extra_pp', -1) >= turn else 0.0
        flat_down, rate_down, rate_up, heal_block = _heal_mods_flags(subj)
        heal_invert = 1.0 if loc.get('reverse', -1) >= turn else 0.0
        guard_t = _generic_guard_turns(loc, turn)
    else:
        stage_vec = [0.0] * (len(STAGE_KEYS) + 1)
        locked_flag = 0.0
        imm_status = 0.0
        imm_neg = 0.0
        imm_expel = 0.0
        extra_pp = 0.0
        flat_down, rate_down, rate_up, heal_block = (0.0, 0.0, 0.0, 0.0)
        heal_invert = 0.0
        guard_t = 0.0

    # 严格战争迷雾：敌方未暴露技能槽禁止读取 skill_id / cur_pp / max_pp / blind
    pps = game.pp[target_side][slot]
    skill_ids = []
    skill_feats = []
    for sk_idx in range(4):
        has_sk = sk_idx < len(pet.skills)
        visible_sk = has_sk and (is_own or sk_idx in exposed_skills)
        if not visible_sk:
            skill_ids.append(0)
            skill_feats.extend([0.0, 0.0, 0.0, 0.0, 0.0])
            continue
        sk = pet.skills[sk_idx]
        cur_pp = pps[sk_idx] if sk_idx < len(pps) else 0
        max_pp = max(1, sk.pp)
        skill_ids.append(SKILL_VOCAB.get(int(sk.sid), 0))
        skill_feats.extend([
            1.0,
            max(0.0, cur_pp) / max_pp,
            1.0 if cur_pp <= 0 else 0.0,
            min(1.5, max_pp / 20.0),
            _skill_blind_norm(mem, loc, sk_idx),
        ])

    slot_feats = (
        [alive, is_active, hp_ratio, cost_norm, shield_norm]
        + own_stats
        + status_vec
        + stage_vec
        + [locked_flag, imm_status, imm_neg, imm_expel, extra_pp, flat_down, rate_down, rate_up, heal_block, heal_invert, guard_t]
        + skill_feats
    )
    return pet_id, type_ids, skill_ids, slot_feats


def summarize_turn_events_v2(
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


def extract_public_obs_v2(
    game,
    side: int,
    turn_delta: list[float] | None = None,
    tracker: PublicBattleTracker | None = None,
) -> dict:
    """提取零泄露通用公开观测（Actor 唯一允许使用的输入）。"""
    opp = 1 - side
    w = game.fields.weather
    e = game.fields.environment
    own_team = game.battle.teams[side]
    opp_team = game.battle.teams[opp]
    pending = 1.0 if (not own_team.front.hp and own_team.bench()) else 0.0

    if tracker is not None:
        rev_opp = tracker.revealed_foe_slots[side]
        exp_opp = tracker.exposed_foe_skills[side]
    else:
        rev_opp = {opp_team.active}
        exp_opp = {}

    own_alive_cost = sum(
        (int(getattr(game.spec[side][idx], 'cost', 0) or 0) or 1)
        for idx, m in enumerate(own_team.members) if m.hp > 0
    )
    opp_rev_cost = sum(
        (int(getattr(game.spec[opp][idx], 'cost', 0) or 0) or 1)
        for idx in range(len(opp_team.members)) if idx in rev_opp
    )

    global_ids = [
        WEATHER_VOCAB.get(w.active, 0) if w.active else 0,
        ENV_VOCAB.get(e.active, 0) if e.active else 0,
    ]
    global_feats = [
        min(1.0, game.turn / 100.0),
        sum(1 for m in own_team.members if m.hp > 0) / 6.0,
        sum(1 for m in opp_team.members if m.hp > 0) / 6.0,
        min(1.0, own_alive_cost / 16.0),
        min(1.0, opp_rev_cost / 16.0),
        pending,
        1.0 if game.battle.confined[side] else 0.0,
        1.0 if game.battle.restricted[side] else 0.0,
        1.0 if game.battle.confined[opp] else 0.0,
        1.0 if game.battle.restricted[opp] else 0.0,
        min(1.0, w.rounds / 6.0) if w.active else 0.0,
        min(1.0, e.rounds / 6.0) if e.active else 0.0,
    ]

    own_pet_ids, own_type_ids, own_skill_ids, own_slot_feats = [], [], [], []
    for idx in range(6):
        if idx < len(own_team.members):
            pid, tids, sids, feats = _encode_slot_public_v2(game, side, side, idx, True, set())
        else:
            pid, tids, sids, feats = 0, [0, 0], [0, 0, 0, 0], [0.0] * SLOT_FEAT_DIM
        own_pet_ids.append(pid)
        own_type_ids.append(tids)
        own_skill_ids.append(sids)
        own_slot_feats.append(feats)

    opp_pet_ids, opp_type_ids, opp_skill_ids, opp_slot_feats = [], [], [], []
    for idx in range(6):
        if idx < len(opp_team.members):
            pid, tids, sids, feats = _encode_slot_public_v2(
                game, side, opp, idx, idx in rev_opp, exp_opp.get(idx, set()),
            )
        else:
            pid, tids, sids, feats = 0, [0, 0], [0, 0, 0, 0], [0.0] * SLOT_FEAT_DIM
        opp_pet_ids.append(pid)
        opp_type_ids.append(tids)
        opp_skill_ids.append(sids)
        opp_slot_feats.append(feats)

    # 当前己方前排 4 格结构化技能特征（严格仅读取己方自身技能 + 敌方前台公开属性）
    own_active_idx = own_team.active
    own_pet = game.spec[side][own_active_idx]
    own_subj = own_team.members[own_active_idx]
    own_loc = game.memory[side][own_active_idx].get('local', {})
    own_pps = game.pp[side][own_active_idx]
    opp_front_pet = game.spec[opp][opp_team.active]
    opp_public_types = tuple(opp_front_pet.types[:2]) if opp_front_pet.types else ()

    own_has_guard = 1.0 if (
        _generic_guard_turns(own_loc, game.turn) > 0.0
        or own_loc.get('immune', -1) >= game.turn
        or own_subj.rates('免控')
        or own_loc.get('negative', -1) >= game.turn
        or own_subj.immune_down
    ) else 0.0

    last_own_act = tracker.last_own_action[side] if tracker is not None else -1
    last_opp_act = tracker.last_opp_public_action[side] if tracker is not None else -1
    consec_key = tracker.consec_skill_key[side] if tracker is not None else None
    consec_cnt = tracker.consec_skill_count[side] if tracker is not None else 0
    active_consec = consec_cnt if (consec_key is not None and consec_key[0] == own_active_idx) else 0

    active_skill_ids: list[int] = []
    active_skill_feats: list[list[float]] = []
    for sk_idx in range(4):
        if sk_idx >= len(own_pet.skills):
            active_skill_ids.append(0)
            active_skill_feats.append([0.0] * ACTIVE_SKILL_FEAT_DIM)
            continue
        sk = own_pet.skills[sk_idx]
        cur_pp = own_pps[sk_idx] if sk_idx < len(own_pps) else 0
        max_pp = max(1, sk.pp)
        cat_name = getattr(sk, 'category', '') or ''
        power = int(getattr(sk, 'power', 0) or 0)
        is_phys = 1.0 if cat_name == '物理' else 0.0
        is_mag = 1.0 if cat_name == '魔法' else 0.0
        is_status = 1.0 if (cat_name == '变化' or power <= 0) else 0.0
        power_norm = min(2.0, max(0, power) / 150.0)
        pp_ratio = max(0.0, cur_pp) / max_pp
        pp_zero = 1.0 if cur_pp <= 0 else 0.0
        prio_norm = max(-1.0, min(1.0, float(getattr(sk, 'priority', 8)) / 15.0))
        if is_status > 0.5 or not opp_public_types:
            type_mult_norm = 0.25
        else:
            try:
                sk_elem = getattr(sk, 'element', None) or '普通'
                rel = float(type_relation(sk_elem, opp_public_types))
                type_mult_norm = min(4.0, max(0.0, rel)) / 4.0
            except Exception:
                type_mult_norm = 0.25
        used_last = 1.0 if (last_own_act == sk_idx and consec_key is not None and consec_key[0] == own_active_idx) else 0.0
        repeat_ge2 = 1.0 if (consec_key == (own_active_idx, sk_idx) and consec_cnt >= 2) else 0.0
        active_skill_ids.append(SKILL_VOCAB.get(int(sk.sid), 0))
        active_skill_feats.append([
            is_phys,
            is_mag,
            is_status,
            power_norm,
            pp_ratio,
            pp_zero,
            prio_norm,
            type_mult_norm,
            used_last,
            repeat_ge2,
            own_has_guard,
            1.0,
        ])

    action_mem = (
        _one_hot(last_own_act, 10)
        + _one_hot(last_opp_act, 10)
        + [
            min(5, active_consec) / 5.0,
            tracker.last_turn_opp_hp_loss[side] if tracker is not None else 0.0,
            tracker.last_turn_opp_new_status[side] if tracker is not None else 0.0,
        ]
    )

    return {
        'global_ids': global_ids,
        'global_feats': global_feats,
        'own_pet_ids': own_pet_ids,
        'own_type_ids': own_type_ids,
        'own_skill_ids': own_skill_ids,
        'own_slot_feats': own_slot_feats,
        'opp_pet_ids': opp_pet_ids,
        'opp_type_ids': opp_type_ids,
        'opp_skill_ids': opp_skill_ids,
        'opp_slot_feats': opp_slot_feats,
        'active_skill_ids': active_skill_ids,
        'active_skill_feats': active_skill_feats,
        'action_mem': action_mem,
        'turn_delta': list(turn_delta) if turn_delta is not None else zero_delta(),
    }


def _encode_side_privileged_v2(game, s: int) -> list[float]:
    team = game.battle.teams[s]
    out: list[float] = []
    for idx in range(6):
        if idx >= len(team.members):
            out.extend([0.0] * PRIV_PER_SLOT_DIM)
            continue
        subj = team.members[idx]
        pet = game.spec[s][idx]
        pps = game.pp[s][idx]
        sk_feats: list[float] = []
        for sk_idx in range(4):
            if sk_idx < len(pet.skills):
                cur_pp = pps[sk_idx] if sk_idx < len(pps) else 0
                max_pp = max(1, pet.skills[sk_idx].pp)
                sk_feats.extend([max(0.0, cur_pp) / max_pp, 1.0 if cur_pp <= 0 else 0.0])
            else:
                sk_feats.extend([0.0, 0.0])
        out.extend([
            1.0 if subj.hp > 0 else 0.0,
            max(0.0, subj.hp) / max(1, subj.maximum),
            min(1.5, subj.maximum / 1000.0),
            min(1.0, max(0, subj.shield) / 500.0),
            _pet_cost_norm(pet),
            pet.attack / 600.0,
            pet.defense / 600.0,
            pet.magic / 600.0,
            pet.resist / 600.0,
            pet.speed / 600.0,
            *sk_feats,
        ])

    slot = team.active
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
    enter_t = loc.get('non_lead_enter')
    pending_rewind = (
        min(5, max(0, turn - enter_t)) / 5.0
        if (enter_t is not None and not loc.get('rewound_this_stay') and mem.get('rewind_left', 0) > 0)
        else 0.0
    )

    out.extend([
        _generic_guard_turns(loc, turn),
        1.0 if loc.get('immune', -1) >= turn else 0.0,
        1.0 if loc.get('negative', -1) >= turn else 0.0,
        1.0 if loc.get('reverse', -1) >= turn else 0.0,
        pw_pct,
        pw_perm,
        1.0 if loc.get('yingkong_next_prio') else 0.0,
        1.0 if loc.get('yaojie_next_nebula') else 0.0,
        1.0 if loc.get('liuyun_resist_next') else 0.0,
        min(3, loc.get('foe_stay_turns', 0)) / 3.0,
        anyue_val,
        1.0 if aura == 'def_down_12' else 0.0,
        1.0 if aura == 'atk_up_12' else 0.0,
        1.0 if mem.get('changyu_used') else 0.0,
        1.0 if loc.get('xiaming_heal', -1) >= turn else 0.0,
        1.0 if mem.get('saved') else 0.0,
        1.0 if mem.get('started') else 0.0,
        min(1.0, loc.get('qianlu_power_up', 0) / 100.0),
        1.0 if loc.get('qianlu_status_del') else 0.0,
        1.0 if loc.get('rewound_this_stay') else 0.0,
        pending_rewind,
        mem.get('rewind_left', 0) / 3.0,
    ])
    return out


def extract_privileged_obs_v2(game, side: int) -> list[float]:
    """提取仅训练期 Critic 使用的完整特权状态（严禁进入 Actor）。"""
    return _encode_side_privileged_v2(game, side) + _encode_side_privileged_v2(game, 1 - side)
