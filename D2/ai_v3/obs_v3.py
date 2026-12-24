"""V3.1 明牌 6v6 零泄露观测 + 引擎实时入场保护/专属资源直读 + 8 回合历史 + O(1) 面板反推。"""
from collections import deque
from contextlib import closing
from dataclasses import dataclass, field
import sqlite3

from functools import lru_cache
from affinity import relation as _base_relation
from ai_v2.obs_v2 import (
    ACTION_DIM,
    ACTIONS,
    ENV_VOCAB,
    ENV_VOCAB_SIZE,
    PET_VOCAB,
    PET_VOCAB_SIZE,
    PRIVILEGED_OBS_DIM,
    SKILL_VOCAB,
    SKILL_VOCAB_SIZE,
    STAGE_KEYS,
    STATUSES,
    TYPE_VOCAB,
    TYPE_VOCAB_SIZE,
    WEATHER_VOCAB,
    WEATHER_VOCAB_SIZE,
    _generic_guard_turns,
    _heal_mods_flags,
    _one_hot,
    _skill_blind_norm,
    action_to_idx,
    extract_privileged_obs_v2,
    idx_to_action,
    legal_mask,
)
from ai_v3.panel_infer_v3 import (
    PANEL_INFER_PER_SLOT_DIM,
    PanelInferV3,
    stage_multiplier,
)
from ai_v3.mechanisms99 import extract_b99_mechanisms as _EXTRACT_B99
from ai_v3.skill_meta_v3 import SKILL_SEMANTIC_DIM, get_skill_semantic
import ladder
import pets


def _build_talent_vocab() -> dict[int, int]:
    tids: set[int] = set()
    try:
        uri = ladder.DB.resolve().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True)) as con:
            for (tid,) in con.execute('SELECT DISTINCT talent_id FROM talents WHERE talent_id IS NOT NULL'):
                tids.add(int(tid))
    except Exception:
        pass
    for plugin in pets.REGISTRY.values():
        ov = getattr(plugin, 'talent_override', None)
        if isinstance(ov, (tuple, list)):
            for x in ov:
                if isinstance(x, int) or (isinstance(x, str) and str(x).isdigit()):
                    tids.add(int(x))
    return {tid: idx + 1 for idx, tid in enumerate(sorted(tids))}


TALENT_VOCAB = _build_talent_vocab()
TALENT_VOCAB_SIZE = len(TALENT_VOCAB) + 1

# 维度常量
HISTORY_LEN = 8
# 单回合历史特征 (24 维):
#   [0..1]:   own_switched, opp_switched
#   [2..3]:   own_exiting_hp_delta (原槽位血量变化), opp_exiting_hp_delta (原槽位血量变化)
#   [4..5]:   own_entering_hp_ratio (换入宠当前血比), opp_entering_hp_ratio
#   [6..7]:   own_moved_first, opp_moved_first
#   [8..9]:   own_hit, opp_hit
#   [10..11]: own_crit, opp_crit
#   [12..13]: own_eff, opp_eff
#   [14..15]: own_res, opp_res
#   [16..17]: own_new_status, opp_new_status
#   [18..19]: weather_changed, env_changed
#   [20..21]: own_last_act_was_skill, own_last_act_was_switch
#   [22..23]: opp_last_act_was_skill, opp_last_act_was_switch
HISTORY_STEP_DIM = 24

# global_feats (18 维):
#   turn, own_alive, opp_alive, own_alive_cost/16, opp_alive_cost/16, cost_diff/16,
#   pending, own_confined, own_restricted, opp_confined, opp_restricted,
#   weather_rounds, env_rounds, own_turns_on_field, opp_turns_on_field,
#   own_orig_cost/16, opp_orig_cost/16, is_replacement_phase
GLOBAL_FEAT_DIM_V3 = 18

# slot_feats (80 维):
#   base(6): alive, is_active, hp_ratio, max_hp_norm, cost_div4, shield_norm
#   own_only(5): atk, def, mag, res, spd  (敌方恒为 0，严格禁止读取敌方非 HP 五维!)
#   public_build(6): guardian_avg, guardian_hp, intimacy_norm, gear_hit, gear_dodge, awake
#   statuses(13)
#   stages+crit(8)
#   realtime_mech(14): locked, is_immune_now, entry_protect_uses/4, imm_neg, imm_expel,
#                      extra_pp, flat_down, rate_down, rate_up, heal_block, heal_invert,
#                      guard_turns, dmg_red_or_cap, turns_on_field_norm
#   resources(8): douqi, baiduo, mana, gangqi, melody, gongming, hunt_mark, generic_res
#   skills(4 * 5 = 20): valid, pp_ratio, pp_zero, max_pp_norm, blind_norm
SLOT_SKILL_DYNAMIC_DIM = 5
SLOT_FEAT_DIM_V3 = 6 + 5 + 6 + len(STATUSES) + (len(STAGE_KEYS) + 1) + 14 + 8 + (4 * SLOT_SKILL_DYNAMIC_DIM)  # 80
SLOT_STATUS_START_V3 = 6 + 5 + 6  # 17
SLOT_STATUS_END_V3 = SLOT_STATUS_START_V3 + len(STATUSES)  # 30
SLOT_MECH_START_V3 = SLOT_STATUS_END_V3 + len(STAGE_KEYS) + 1
SLOT_SKILLS_START_V3 = SLOT_FEAT_DIM_V3 - 4 * SLOT_SKILL_DYNAMIC_DIM  # 60

# active_skill_feats (30 维): 12 维动态槽位特征 + 18 维离线技能语义特征
ACTIVE_SKILL_DYNAMIC_DIM_V3 = 12
ACTIVE_SKILL_FEAT_DIM_V3 = ACTIVE_SKILL_DYNAMIC_DIM_V3 + SKILL_SEMANTIC_DIM  # 30

# action_mem (23 维)
ACTION_MEM_DIM_V3 = 23

# matchup_6x6 (6, 6, 5): [own_max_eff, opp_max_eff, cost_diff, both_alive, own_disrupt_cov]
MATCHUP_FEAT_DIM = 5

# 常用保护/减伤/限伤键（严格只读取公开机制状态，绝不读隐藏面板或实际威力）
_ENTRY_PROTECT_KEYS = ('aodou_entry_uses', 'entry_protect_uses')
_DMG_RED_LOCAL_KEYS = ('zhiyao_buff', 'yaojie', 'xuanhua', 'changyu_fixed_red', 'zhengui', 'nahuo', 'tengwu')


@lru_cache(maxsize=8192)
def type_relation(element: str, defender_types: tuple[str, ...]) -> float:
    """Cache only the static chart lookup. PP, form, field and boosts stay live."""
    return float(_base_relation(element, defender_types))


def zero_history() -> list[list[float]]:
    return [[0.0] * HISTORY_STEP_DIM for _ in range(HISTORY_LEN)]


def read_realtime_mechanisms(game, side: int, slot: int, turns_on_field: int = 0, *, version='legacy') -> dict:
    """直读引擎实时公开机制状态：免控、入场保护剩余次数、减伤/限伤与专属资源。"""
    team = game.battle.teams[side]
    subj = team.members[slot]
    pet = game.spec[side][slot]
    mem = game.memory[side][slot]
    loc = mem.get('local', {})
    turn = game.turn
    is_active = (team.active == slot)

    # 1) 实时异常免疫（直接问插件 is_immune + 通用 immune/免控）
    is_imm_now = False
    if is_active:
        is_imm_now = bool(loc.get('immune', -1) >= turn or subj.rates('免控'))
        if not is_imm_now:
            pl = pets.get_plugin(pet.name)
            if pl is not None and hasattr(pl, 'is_immune'):
                try:
                    is_imm_now = bool(pl.is_immune(game, side, pet, mem, '睡眠'))
                except Exception:
                    is_imm_now = False

    # 2) 入场剩余保护次数（重点覆盖砾尊狂狮「鏖斗」aodou_entry_uses == 2）
    entry_uses = 0
    if is_active and pet.awake:
        for ek in _ENTRY_PROTECT_KEYS:
            v = loc.get(ek)
            if isinstance(v, (int, float)) and v > 0:
                entry_uses = max(entry_uses, int(v))
        if entry_uses == 0:
            if loc.get('entry_immune', -1) >= turn or mem.get('gangqi_immune', -1) >= turn:
                entry_uses = 1

    # 3) 实时减伤/限伤/护盾存在标志
    dmg_red = False
    if is_active:
        if subj.shield > 0:
            dmg_red = True
        elif any(isinstance(loc.get(k), int) and loc.get(k, -1) >= turn for k in _DMG_RED_LOCAL_KEYS):
            dmg_red = True
        elif subj.rates('减伤') or subj.rates('限伤'):
            dmg_red = True

    # 4) 常见专属资源（归一化到 [0, 1]）
    douqi = min(1.0, max(0.0, float(mem.get('douqi', 0) or 0)) / 100.0)
    baiduo = min(1.0, max(0.0, float(mem.get('baiduo', 0) or 0)) / 5.0)
    if version not in ('legacy', 'b95', 'b99'):
        raise ValueError(version)
    base_ver = 'b95' if version == 'b99' else version
    mana_cap = 4.0 if base_ver == 'b95' else 10.0
    mana = min(1.0, max(0.0, float(mem.get('mana', 0) or 0)) / mana_cap)
    gangqi = min(1.0, max(0.0, float(mem.get('gangqi', 0) or 0)) / 6.0)
    melody = min(1.0, max(0.0, float(mem.get('melody', 0) or 0)) / 6.0)
    gongming = min(1.0, max(0.0, float(mem.get('gongming', mem.get('resonance', 0)) or 0)) / 4.0)
    hunt_mark = min(1.0, max(0.0, float((loc if base_ver == 'b95' else mem).get('hunt_mark', 0) or 0)) / 8.0)
    generic_res = min(
        1.0,
        max(
            0.0,
            float(
                mem.get('energy', 0)
                or mem.get('gaia_stacks', 0)
                or mem.get('flame_mark', 0)
                or mem.get('fuying_mark', 0)
                or mem.get('hate_mark', 0)
                or 0
            ),
        ) / 8.0,
    )

    return {
        'is_immune_now': is_imm_now,
        'entry_protect_uses': entry_uses,
        'dmg_red_or_cap': dmg_red,
        'turns_on_field': turns_on_field if is_active else 0,
        'resources': [douqi, baiduo, mana, gangqi, melody, gongming, hunt_mark, generic_res],
    }


def _opp_public_specs(game, opp_side: int) -> list[tuple[str, tuple[int, ...]] | None]:
    specs = []
    for slot in range(6):
        if slot < len(game.spec[opp_side]):
            p = game.spec[opp_side][slot]
            g = tuple(int(x) for x in (getattr(p, 'guardian', ()) or (0, 0, 0, 0, 0, 0)))
            specs.append((p.name, g))
        else:
            specs.append(None)
    return specs


def _can_safely_infer_speed(game, slot0: int, slot1: int) -> bool:
    """仅当无法通过血脉/技能/临时修正改写先手档位时，才允许按行动顺序收窄速度区间。"""
    from pets.base import PetPlugin
    base_pb = getattr(PetPlugin, 'priority_bonus', None)
    base_fpb = getattr(PetPlugin, 'foe_priority_adjust', None)
    for s, sl in ((0, slot0), (1, slot1)):
        pet = game.spec[s][sl]
        pl = pets.get_plugin(pet.name)
        if pl is not None:
            if getattr(type(pl), 'priority_bonus', None) is not base_pb:
                return False
            if getattr(type(pl), 'foe_priority_adjust', None) is not base_fpb:
                return False
        subj = game.battle.teams[s].members[sl]
        mods = getattr(subj, 'modifiers', None) or {}
        if mods.get('先手'):
            return False
    return True


@dataclass
class EventTrackerV3:
    """V3.1 公开事件追踪器：维护 8 回合历史（区分换出/换入血量）、在场回合数、动作记忆与双向 O(1) 面板反推。"""

    turns_on_field: list[int] = field(default_factory=lambda: [0, 0])
    same_target_turns: list[int] = field(default_factory=lambda: [0, 0])
    pair_matchup_total: list[dict[tuple[int, int], int]] = field(default_factory=lambda: [{}, {}])
    history: list[deque] = field(default_factory=lambda: [deque(maxlen=HISTORY_LEN), deque(maxlen=HISTORY_LEN)])
    last_own_action: list[int] = field(default_factory=lambda: [-1, -1])
    last_opp_public_action: list[int] = field(default_factory=lambda: [-1, -1])
    consec_skill_key: list[tuple[int, int] | None] = field(default_factory=lambda: [None, None])
    consec_skill_count: list[int] = field(default_factory=lambda: [0, 0])
    last_turn_opp_hp_loss: list[float] = field(default_factory=lambda: [0.0, 0.0])
    last_turn_opp_new_status: list[float] = field(default_factory=lambda: [0.0, 0.0])
    # infer[viewer_side] 维护的是 (1 - viewer_side) 敌方 6 只宠的隐藏面板区间
    infer: list[PanelInferV3] = field(default_factory=lambda: [PanelInferV3(6), PanelInferV3(6)])

    def reset(self, game) -> None:
        self.turns_on_field = [0, 0]
        self.same_target_turns = [0, 0]
        self.pair_matchup_total = [{}, {}]
        self.history = [deque(maxlen=HISTORY_LEN), deque(maxlen=HISTORY_LEN)]
        self.last_own_action = [-1, -1]
        self.last_opp_public_action = [-1, -1]
        self.consec_skill_key = [None, None]
        self.consec_skill_count = [0, 0]
        self.last_turn_opp_hp_loss = [0.0, 0.0]
        self.last_turn_opp_new_status = [0.0, 0.0]
        self.infer = [PanelInferV3(6), PanelInferV3(6)]
        self.infer[0].reset(_opp_public_specs(game, 1))
        self.infer[1].reset(_opp_public_specs(game, 0))

    def get_history_matrix(self, side: int) -> list[list[float]]:
        buf = list(self.history[side])
        pad = HISTORY_LEN - len(buf)
        if pad > 0:
            return [[0.0] * HISTORY_STEP_DIM for _ in range(pad)] + buf
        return buf[-HISTORY_LEN:]

    def update_from_events(
        self,
        game,
        events: list[dict],
        cmds: tuple[str, str],
        active_before: tuple[int, int],
        slot_hp_before: tuple[list[int], list[int]],
        slot_max_hp: tuple[list[int], list[int]],
        shield_before: tuple[int, int],
        ticks_before: tuple[set[str], set[str]],
        *,
        is_replacement: bool = False,
        weather_changed: bool = False,
        env_changed: bool = False,
        own_stages_before: tuple[dict, dict] | None = None,
        own_skills_before: tuple[list, list] | None = None,
    ) -> None:
        active_after = (game.battle.teams[0].active, game.battle.teams[1].active)
        switched = [active_after[0] != active_before[0], active_after[1] != active_before[1]]

        # 显式区分原换出宠的血量变化 vs 新换入宠的血量比例
        exiting_hp_delta = [0.0, 0.0]
        entering_hp_ratio = [0.0, 0.0]
        for s in (0, 1):
            b_slot = active_before[s]
            a_slot = active_after[s]
            b_hp = slot_hp_before[s][b_slot] if b_slot < len(slot_hp_before[s]) else 0
            b_max = max(1, slot_max_hp[s][b_slot] if b_slot < len(slot_max_hp[s]) else 1)
            b_hp_after = game.battle.teams[s].members[b_slot].hp
            exiting_hp_delta[s] = max(-1.0, min(1.0, (b_hp_after - b_hp) / b_max))
            if switched[s]:
                a_hp = game.battle.teams[s].members[a_slot].hp
                a_max = max(1, game.battle.teams[s].members[a_slot].maximum)
                entering_hp_ratio[s] = max(0.0, min(1.0, a_hp / a_max))
                self.turns_on_field[s] = 0
            elif not is_replacement:
                self.turns_on_field[s] += 1

        # 可观察跨回合对位计数（任意一方换宠时重置同目标连续对位计数）
        if switched[0] or switched[1]:
            self.same_target_turns = [0, 0]
        elif not is_replacement:
            self.same_target_turns[0] += 1
            self.same_target_turns[1] += 1
            k01 = (active_before[0], active_before[1])
            k10 = (active_before[1], active_before[0])
            self.pair_matchup_total[0][k01] = self.pair_matchup_total[0].get(k01, 0) + 1
            self.pair_matchup_total[1][k10] = self.pair_matchup_total[1].get(k10, 0) + 1

        # 从公开事件提取先后手、命中、暴击、克制、抵抗、公开动作
        first_side = None
        hit = [0.0, 0.0]
        crit = [0.0, 0.0]
        eff = [0.0, 0.0]
        res = [0.0, 0.0]
        executed_move = [False, False]
        switched_to: list[int | None] = [None, None]
        strike_rows: list[tuple[int, dict]] = []

        for ev in events:
            et = ev.get('event')
            sd = ev.get('side')
            if sd not in (0, 1):
                continue
            if et == '排序' and first_side is None:
                first_side = sd
            elif et in ('出招', '效果', '改向效果'):
                det = ev.get('detail') or {}
                if ev.get('slot', 0) == 0 and not det.get('follow'):
                    executed_move[sd] = True
                if et == '效果' and not det.get('follow') and ev.get('slot', 0) == 0:
                    chk = det.get('check') or {}
                    if chk.get('hit'):
                        hit[sd] = 1.0
                    if det.get('critical'):
                        crit[sd] = 1.0
                    rel = str(det.get('relation', '1'))
                    if rel in ('2', '4'):
                        eff[sd] = 1.0
                    elif rel.startswith('1/'):
                        res[sd] = 1.0
                    strike_rows.append((sd, det))
            elif et in ('主动换宠', '阵亡补位'):
                sl = ev.get('slot')
                if isinstance(sl, int) and 0 <= sl < 6:
                    if switched_to[sd] is None or et == '主动换宠':
                        switched_to[sd] = sl

        ticks_after = (
            set(game.battle.teams[0].front.ticks.keys()),
            set(game.battle.teams[1].front.ticks.keys()),
        )
        new_status = [
            1.0 if (ticks_after[0] - ticks_before[0]) else 0.0,
            1.0 if (ticks_after[1] - ticks_before[1]) else 0.0,
        ]

        # O(1) 轻量面板区间更新（严格只使用 viewer 已知信息 + 公开结果）
        if not is_replacement and own_stages_before is not None and own_skills_before is not None:
            for att in (0, 1):
                dfn = 1 - att
                if switched[att] or switched[dfn]:
                    continue
                cmd_att = cmds[att]
                if not (isinstance(cmd_att, str) and len(cmd_att) == 2 and cmd_att[0] == 'm' and cmd_att[1].isdigit()):
                    continue
                sk_idx = int(cmd_att[1])
                if sk_idx >= len(own_skills_before[att]):
                    continue
                sk = own_skills_before[att][sk_idx]
                if getattr(sk, 'fixed_formula', False) or int(getattr(sk, 'power', 0) or 0) <= 0:
                    continue
                if int(getattr(sk, 'hits', 1) or 1) > 1 or getattr(sk, 'combo', False):
                    continue
                # 仅在无护盾、原槽位未阵亡截断时做可靠反演
                dfn_slot = active_before[dfn]
                dfn_hp_after = game.battle.teams[dfn].members[dfn_slot].hp
                if shield_before[dfn] > 0 or dfn_hp_after <= 0:
                    continue
                # 只采信普通单段效果
                matched = [det for sd, det in strike_rows if sd == att]
                if len(matched) != 1:
                    continue
                det = matched[0]
                if not (det.get('check') or {}).get('hit'):
                    continue
                rel_s = str(det.get('relation', '1'))
                try:
                    if '/' in rel_s:
                        num, den = rel_s.split('/', 1)
                        mult = float(num) / float(den)
                    else:
                        mult = float(rel_s)
                except Exception:
                    continue
                if mult <= 0:
                    continue
                # 仅接受实际扣血值与事件输出一致的干净回合
                dmg = slot_hp_before[dfn][dfn_slot] - dfn_hp_after
                out_val = int(det.get('output', 0) or 0)
                if dmg <= 0 or (out_val > 0 and abs(dmg - out_val) > 0):
                    continue
                is_magic = bool(getattr(sk, 'magic', False))
                is_crit = bool(det.get('critical', False))
                att_pet = game.spec[att][active_before[att]]
                dfn_pet = game.spec[dfn][dfn_slot]
                # viewer = att 时，敌方是 dfn（反推敌方防御）；viewer = dfn 时，敌方是 att（反推敌方攻击）
                att_stage = own_stages_before[att].get('魔攻' if is_magic else '攻击', 0)
                dfn_stage = own_stages_before[dfn].get('魔防' if is_magic else '防御', 0)
                known_atk = float(att_pet.magic if is_magic else att_pet.attack) * stage_multiplier(att_stage)
                known_def = float(dfn_pet.resist if is_magic else dfn_pet.defense) * stage_multiplier(dfn_stage)
                # 跳过明显被减伤/限伤/环境改写的非标准伤害
                field_active = bool(game.fields.weather.active or game.fields.environment.active)
                if field_active:
                    continue
                # 1) att 视角反推敌方 dfn 防御
                self.infer[att].update_from_damage(
                    dfn_slot,
                    is_opp_defending=True,
                    is_magic=is_magic,
                    damage=dmg,
                    power=int(sk.power),
                    known_stat=known_atk,
                    mult=mult,
                    stage_mult=stage_multiplier(dfn_stage),
                    crit=is_crit,
                    reliable=True,
                )
                # 2) dfn 视角反推敌方 att 攻击
                self.infer[dfn].update_from_damage(
                    active_before[att],
                    is_opp_defending=False,
                    is_magic=is_magic,
                    damage=dmg,
                    power=int(sk.power),
                    known_stat=known_def,
                    mult=mult,
                    stage_mult=stage_multiplier(att_stage),
                    crit=is_crit,
                    reliable=True,
                )

            # 同基础先手档无场地干预时，用先后手收窄速度区间
            if first_side in (0, 1) and not switched[0] and not switched[1]:
                c0, c1 = cmds
                if (
                    isinstance(c0, str) and len(c0) == 2 and c0[0] == 'm' and c0[1].isdigit()
                    and isinstance(c1, str) and len(c1) == 2 and c1[0] == 'm' and c1[1].isdigit()
                ):
                    k0, k1 = int(c0[1]), int(c1[1])
                    if k0 < len(own_skills_before[0]) and k1 < len(own_skills_before[1]):
                        p0 = int(getattr(own_skills_before[0][k0], 'priority', 8))
                        p1 = int(getattr(own_skills_before[1][k1], 'priority', 8))
                        if (
                            p0 == p1
                            and not game.fields.weather.active
                            and not game.fields.environment.active
                            and _can_safely_infer_speed(game, active_before[0], active_before[1])
                        ):
                            s0_mult = stage_multiplier(own_stages_before[0].get('速度', 0))
                            s1_mult = stage_multiplier(own_stages_before[1].get('速度', 0))
                            spd0_eff = float(game.spec[0][active_before[0]].speed) * s0_mult
                            spd1_eff = float(game.spec[1][active_before[1]].speed) * s1_mult
                            self.infer[0].update_from_speed_order(
                                active_before[1], opp_moved_first=(first_side == 1),
                                own_eff_spd=spd0_eff, opp_spd_stage_mult=s1_mult, reliable=True,
                            )
                            self.infer[1].update_from_speed_order(
                                active_before[0], opp_moved_first=(first_side == 0),
                                own_eff_spd=spd1_eff, opp_spd_stage_mult=s0_mult, reliable=True,
                            )

        # 更新动作记忆与 8 回合历史记录
        for s in (0, 1):
            opp = 1 - s
            own_cmd = cmds[s]
            own_idx = action_to_idx(own_cmd) if own_cmd in ACTIONS else -1
            self.last_own_action[s] = own_idx if 0 <= own_idx <= 9 else -1
            if 0 <= own_idx <= 3 and not switched[s] and not is_replacement:
                key = (active_before[s], own_idx)
                if self.consec_skill_key[s] == key:
                    self.consec_skill_count[s] += 1
                else:
                    self.consec_skill_key[s] = key
                    self.consec_skill_count[s] = 1
            else:
                self.consec_skill_key[s] = None
                self.consec_skill_count[s] = 0

            if switched_to[opp] is not None and 0 <= switched_to[opp] < 6:
                self.last_opp_public_action[s] = 4 + switched_to[opp]
            elif executed_move[opp] and isinstance(cmds[opp], str) and len(cmds[opp]) == 2 and cmds[opp][0] == 'm' and cmds[opp][1].isdigit():
                self.last_opp_public_action[s] = int(cmds[opp][1])
            else:
                self.last_opp_public_action[s] = -1

            self.last_turn_opp_hp_loss[s] = 1.0 if exiting_hp_delta[opp] < 0 else 0.0
            self.last_turn_opp_new_status[s] = new_status[opp]

            own_was_sk = 1.0 if (0 <= self.last_own_action[s] <= 3) else 0.0
            own_was_sw = 1.0 if (4 <= self.last_own_action[s] <= 9) else 0.0
            opp_was_sk = 1.0 if (0 <= self.last_opp_public_action[s] <= 3) else 0.0
            opp_was_sw = 1.0 if (4 <= self.last_opp_public_action[s] <= 9) else 0.0

            row = [
                1.0 if switched[s] else 0.0,
                1.0 if switched[opp] else 0.0,
                exiting_hp_delta[s],
                exiting_hp_delta[opp],
                entering_hp_ratio[s],
                entering_hp_ratio[opp],
                1.0 if first_side == s else 0.0,
                1.0 if first_side == opp else 0.0,
                hit[s], hit[opp],
                crit[s], crit[opp],
                eff[s], eff[opp],
                res[s], res[opp],
                new_status[s], new_status[opp],
                1.0 if weather_changed else 0.0,
                1.0 if env_changed else 0.0,
                own_was_sk, own_was_sw,
                opp_was_sk, opp_was_sw,
            ]
            self.history[s].append(row)


def _encode_slot_v3(game, viewer_side: int, target_side: int, slot: int, turns_on_field: int, *, version='legacy'):
    is_own = (viewer_side == target_side)
    team = game.battle.teams[target_side]
    subj = team.members[slot]
    pet = game.spec[target_side][slot]
    mem = game.memory[target_side][slot]
    loc = mem.get('local', {})
    turn = game.turn
    is_active = (team.active == slot)

    pet_id = PET_VOCAB.get(pet.name, 0)
    talent_id = TALENT_VOCAB.get(int(getattr(pet, 'talent_id', 0) or 0), 0) if pet.awake else 0
    type_ids = [TYPE_VOCAB.get(t, 0) for t in pet.types[:2]]
    while len(type_ids) < 2:
        type_ids.append(0)

    alive = 1.0 if subj.hp > 0 else 0.0
    hp_ratio = max(0.0, subj.hp) / max(1, subj.maximum)
    max_hp_norm = min(1.5, subj.maximum / 1000.0)
    cost = int(getattr(pet, 'cost', 0) or 0) or 1
    cost_div4 = cost / 4.0
    shield_norm = min(1.0, max(0, subj.shield) / 500.0)

    # 严格零泄露底线：敌方非 HP 五维恒为 0，禁止 Actor 读取敌方真实五维！
    if is_own:
        own_stats = [
            pet.attack / 600.0,
            pet.defense / 600.0,
            pet.magic / 600.0,
            pet.resist / 600.0,
            pet.speed / 600.0,
        ]
    else:
        own_stats = [0.0, 0.0, 0.0, 0.0, 0.0]

    # 公开装备与守护兽摘要（两者在开场均为公开信息；亲密度按零泄露规则仅己方可见，保持维度不变）
    g_vals = tuple(getattr(pet, 'guardian', ()) or ())
    g_avg = (sum(g_vals[:5]) / 250.0) if g_vals else 0.0
    g_hp = (g_vals[0] / 50.0) if g_vals else 0.0
    intimacy_norm = (min(1.0, max(0.0, float(getattr(pet, 'intimacy', 0) or 0)) / 100.0) if is_own else 0.0)
    gear_hit = min(1.0, max(0.0, float(getattr(pet, 'hit', 0) or 0)) / 200.0)
    gear_dodge = min(1.0, max(0.0, float(getattr(pet, 'dodge', 0) or 0)) / 200.0)
    awake_flag = 1.0 if pet.awake else 0.0
    public_build = [g_avg, g_hp, intimacy_norm, gear_hit, gear_dodge, awake_flag]

    status_vec = [1.0 if st in subj.ticks else 0.0 for st in STATUSES]

    mech = read_realtime_mechanisms(game, target_side, slot, turns_on_field=turns_on_field, version=version)
    if is_active:
        stage_vec = [subj.stages.get(k, 0) / 6.0 for k in STAGE_KEYS] + [subj.critical / 2.0]
        locked_flag = 1.0 if subj.locked else 0.0
        imm_now = 1.0 if mech['is_immune_now'] else 0.0
        entry_uses_norm = min(1.0, mech['entry_protect_uses'] / 4.0)
        imm_neg = 1.0 if (loc.get('negative', -1) >= turn or subj.immune_down) else 0.0
        imm_expel = 1.0 if subj.defence.get('self_expel_immune') else 0.0
        extra_pp = 1.0 if loc.get('extra_pp', -1) >= turn else 0.0
        flat_down, rate_down, rate_up, heal_block = _heal_mods_flags(subj)
        heal_invert = 1.0 if loc.get('reverse', -1) >= turn else 0.0
        guard_t = _generic_guard_turns(loc, turn)
        dmg_red = 1.0 if mech['dmg_red_or_cap'] else 0.0
        turns_norm = min(1.0, mech['turns_on_field'] / 10.0)
    else:
        stage_vec = [0.0] * (len(STAGE_KEYS) + 1)
        locked_flag = imm_now = entry_uses_norm = imm_neg = imm_expel = extra_pp = 0.0
        flat_down = rate_down = rate_up = heal_block = heal_invert = guard_t = dmg_red = turns_norm = 0.0

    realtime_vec = [
        locked_flag, imm_now, entry_uses_norm, imm_neg, imm_expel,
        extra_pp, flat_down, rate_down, rate_up, heal_block,
        heal_invert, guard_t, dmg_red, turns_norm,
    ]
    res_vec = mech['resources']

    # 明牌 6v6：双方全部 6 宠 24 技能与当前 PP 全部公开
    pps = game.pp[target_side][slot]
    skill_ids: list[int] = []
    skill_sem: list[list[float]] = []
    skill_dyn: list[float] = []
    for sk_idx in range(4):
        if sk_idx >= len(pet.skills):
            skill_ids.append(0)
            skill_sem.append([0.0] * SKILL_SEMANTIC_DIM)
            skill_dyn.extend([0.0] * SLOT_SKILL_DYNAMIC_DIM)
            continue
        sk = pet.skills[sk_idx]
        cur_pp = pps[sk_idx] if sk_idx < len(pps) else 0
        max_pp = max(1, sk.pp)
        skill_ids.append(SKILL_VOCAB.get(int(sk.sid), 0))
        skill_sem.append(get_skill_semantic(int(sk.sid), sk, version=version))
        skill_dyn.extend([
            1.0,
            max(0.0, cur_pp) / max_pp,
            1.0 if cur_pp <= 0 else 0.0,
            min(1.5, max_pp / 20.0),
            _skill_blind_norm(mem, loc, sk_idx),
        ])

    slot_feats = (
        [alive, 1.0 if is_active else 0.0, hp_ratio, max_hp_norm, cost_div4, shield_norm]
        + own_stats
        + public_build
        + status_vec
        + stage_vec
        + realtime_vec
        + res_vec
        + skill_dyn
    )
    return pet_id, talent_id, type_ids, skill_ids, skill_sem, slot_feats


def _max_skill_eff(attacker_pet, attacker_pps, defender_types: tuple[str, ...]) -> float:
    """仅用公开技能属性/PP 与防守方公开属性计算最大克制倍率（绝不读真实五维）。"""
    if not defender_types:
        return 1.0
    best = 0.0
    for idx, sk in enumerate(attacker_pet.skills[:4]):
        cur_pp = attacker_pps[idx] if idx < len(attacker_pps) else 0
        if cur_pp <= 0 or int(getattr(sk, 'power', 0) or 0) <= 0:
            continue
        if getattr(sk, 'fixed_formula', False):
            rel = 1.0
        else:
            try:
                sk_elem = getattr(sk, 'element', None) or '普通'
                rel = float(type_relation(sk_elem, defender_types))
            except Exception:
                rel = 1.0
        if rel > best:
            best = rel
    return min(4.0, best) / 4.0


def _has_disrupt_cover(pet, pps) -> float:
    """判断己方槽位是否具备有 PP 的清强/删 PP/控场拦截技能。"""
    for idx, sk in enumerate(pet.skills[:4]):
        cur_pp = pps[idx] if idx < len(pps) else 0
        if cur_pp <= 0:
            continue
        sem = get_skill_semantic(int(getattr(sk, 'sid', 0) or 0), sk)
        # sem[12]=has_clear_boost, sem[13]=has_del_pp, sem[14]=has_inflict_status
        if sem[12] > 0.5 or sem[13] > 0.5 or sem[14] > 0.5:
            return 1.0
    return 0.0


def compute_matchup_6x6(game, side: int) -> list[list[list[float]]]:
    """计算客观 6×6 对位矩阵（严格零泄露：不读取敌方除 HP 外的任何真实数值）。"""
    opp = 1 - side
    own_team = game.battle.teams[side]
    opp_team = game.battle.teams[opp]
    mat: list[list[list[float]]] = []
    for i in range(6):
        row: list[list[float]] = []
        has_own = i < len(own_team.members)
        own_alive = has_own and own_team.members[i].hp > 0
        own_pet = game.spec[side][i] if has_own else None
        own_pps = game.pp[side][i] if has_own else ()
        own_types = tuple(own_pet.types[:2]) if (own_pet and own_pet.types) else ()
        own_cost = (int(getattr(own_pet, 'cost', 0) or 0) or 1) if own_pet else 0
        own_disrupt = _has_disrupt_cover(own_pet, own_pps) if (own_pet and own_alive) else 0.0
        for j in range(6):
            has_opp = j < len(opp_team.members)
            if not (has_own and has_opp):
                row.append([0.0] * MATCHUP_FEAT_DIM)
                continue
            opp_alive = opp_team.members[j].hp > 0
            opp_pet = game.spec[opp][j]
            opp_pps = game.pp[opp][j]
            opp_types = tuple(opp_pet.types[:2]) if opp_pet.types else ()
            opp_cost = int(getattr(opp_pet, 'cost', 0) or 0) or 1
            both_alive = 1.0 if (own_alive and opp_alive) else 0.0
            own_eff = _max_skill_eff(own_pet, own_pps, opp_types) if own_alive else 0.0
            opp_eff = _max_skill_eff(opp_pet, opp_pps, own_types) if opp_alive else 0.0
            cost_diff = max(-1.0, min(1.0, (own_cost - opp_cost) / 4.0))
            row.append([own_eff, opp_eff, cost_diff, both_alive, own_disrupt])
        mat.append(row)
    return mat


def extract_public_obs_v3(game, side: int, tracker: EventTrackerV3 | None = None, *, version='legacy') -> dict:
    """提取 V3.1/V4 明牌 6v6 零泄露公开观测（支持 legacy / b95 / b99）。"""
    if version not in ('legacy', 'b95', 'b99'):
        raise ValueError(f'未知观测版本: {version}')
    base_ver = 'b95' if version == 'b99' else version
    opp = 1 - side
    w = game.fields.weather
    e = game.fields.environment
    own_team = game.battle.teams[side]
    opp_team = game.battle.teams[opp]
    pending = 1.0 if (not own_team.front.hp and own_team.bench()) else 0.0

    own_orig_cost = sum((int(getattr(p, 'cost', 0) or 0) or 1) for p in game.spec[side])
    opp_orig_cost = sum((int(getattr(p, 'cost', 0) or 0) or 1) for p in game.spec[opp])
    own_alive_cost = sum(
        (int(getattr(game.spec[side][i], 'cost', 0) or 0) or 1)
        for i, m in enumerate(own_team.members) if m.hp > 0
    )
    opp_alive_cost = sum(
        (int(getattr(game.spec[opp][i], 'cost', 0) or 0) or 1)
        for i, m in enumerate(opp_team.members) if m.hp > 0
    )
    own_turns = tracker.turns_on_field[side] if tracker is not None else 0
    opp_turns = tracker.turns_on_field[opp] if tracker is not None else 0

    global_ids = [
        WEATHER_VOCAB.get(w.active, 0) if w.active else 0,
        ENV_VOCAB.get(e.active, 0) if e.active else 0,
    ]
    global_feats = [
        min(1.0, game.turn / 100.0),
        sum(1 for m in own_team.members if m.hp > 0) / 6.0,
        sum(1 for m in opp_team.members if m.hp > 0) / 6.0,
        min(1.0, own_alive_cost / 16.0),
        min(1.0, opp_alive_cost / 16.0),
        max(-1.0, min(1.0, (own_alive_cost - opp_alive_cost) / 16.0)),
        pending,
        1.0 if game.battle.confined[side] else 0.0,
        1.0 if game.battle.restricted[side] else 0.0,
        1.0 if game.battle.confined[opp] else 0.0,
        1.0 if game.battle.restricted[opp] else 0.0,
        min(1.0, w.rounds / 6.0) if w.active else 0.0,
        min(1.0, e.rounds / 6.0) if e.active else 0.0,
        min(1.0, own_turns / 10.0),
        min(1.0, opp_turns / 10.0),
        min(1.0, own_orig_cost / 16.0),
        min(1.0, opp_orig_cost / 16.0),
        pending,
    ]

    def _pack_side(t_side: int, t_turns: int):
        pids, tids, tyids, sids, sems, sfs = [], [], [], [], [], []
        tm = game.battle.teams[t_side]
        for idx in range(6):
            if idx < len(tm.members):
                p_id, t_id, ty_id, sk_ids, sk_sem, sf = _encode_slot_v3(game, side, t_side, idx, t_turns, version=base_ver)
            else:
                p_id, t_id, ty_id = 0, 0, [0, 0]
                sk_ids = [0, 0, 0, 0]
                sk_sem = [[0.0] * SKILL_SEMANTIC_DIM for _ in range(4)]
                sf = [0.0] * SLOT_FEAT_DIM_V3
            pids.append(p_id)
            tids.append(t_id)
            tyids.append(ty_id)
            sids.append(sk_ids)
            sems.append(sk_sem)
            sfs.append(sf)
        return pids, tids, tyids, sids, sems, sfs

    own_p, own_t, own_ty, own_sk, own_sem, own_sf = _pack_side(side, own_turns)
    opp_p, opp_t, opp_ty, opp_sk, opp_sem, opp_sf = _pack_side(opp, opp_turns)

    # 敌方 6x25 轻量 O(1) 反推隐藏面板区间特征
    opp_infer = tracker.infer[side].export_all() if tracker is not None else [[0.0] * PANEL_INFER_PER_SLOT_DIM for _ in range(6)]

    # 当前己方前排 4 格技能（12 动态 + 18 语义 = 30 维）
    own_act_idx = own_team.active
    own_pet = game.spec[side][own_act_idx]
    own_pps = game.pp[side][own_act_idx]
    opp_front_pet = game.spec[opp][opp_team.active]
    opp_pub_types = tuple(opp_front_pet.types[:2]) if opp_front_pet.types else ()
    own_loc = game.memory[side][own_act_idx].get('local', {})
    own_has_guard = 1.0 if (
        own_sf[own_act_idx][SLOT_MECH_START_V3 + 1]  # immune
        or own_sf[own_act_idx][SLOT_MECH_START_V3 + 2] > 0  # entry uses
        or own_loc.get('negative', -1) >= game.turn
        or own_team.members[own_act_idx].immune_down
    ) else 0.0

    last_own_act = tracker.last_own_action[side] if tracker is not None else -1
    last_opp_act = tracker.last_opp_public_action[side] if tracker is not None else -1
    consec_key = tracker.consec_skill_key[side] if tracker is not None else None
    consec_cnt = tracker.consec_skill_count[side] if tracker is not None else 0
    active_consec = consec_cnt if (consec_key is not None and consec_key[0] == own_act_idx) else 0

    active_skill_ids: list[int] = []
    active_skill_feats: list[list[float]] = []
    for sk_idx in range(4):
        if sk_idx >= len(own_pet.skills):
            active_skill_ids.append(0)
            active_skill_feats.append([0.0] * ACTIVE_SKILL_FEAT_DIM_V3)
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
        if is_status > 0.5 or not opp_pub_types:
            type_mult_norm = 0.25
        else:
            try:
                sk_elem = getattr(sk, 'element', None) or '普通'
                rel = float(type_relation(sk_elem, opp_pub_types))
                type_mult_norm = min(4.0, max(0.0, rel)) / 4.0
            except Exception:
                type_mult_norm = 0.25
        used_last = 1.0 if (last_own_act == sk_idx and consec_key is not None and consec_key[0] == own_act_idx) else 0.0
        repeat_ge2 = 1.0 if (consec_key == (own_act_idx, sk_idx) and consec_cnt >= 2) else 0.0
        sem = get_skill_semantic(int(sk.sid), sk, version=base_ver)
        active_skill_ids.append(SKILL_VOCAB.get(int(sk.sid), 0))
        active_skill_feats.append([
            is_phys, is_mag, is_status, power_norm, pp_ratio, pp_zero,
            prio_norm, type_mult_norm, used_last, repeat_ge2, own_has_guard, 1.0,
        ] + sem)

    action_mem = (
        _one_hot(last_own_act, 10)
        + _one_hot(last_opp_act, 10)
        + [
            min(5, active_consec) / 5.0,
            tracker.last_turn_opp_hp_loss[side] if tracker is not None else 0.0,
            tracker.last_turn_opp_new_status[side] if tracker is not None else 0.0,
        ]
    )

    turn_history = tracker.get_history_matrix(side) if tracker is not None else zero_history()

    out = {
        'global_ids': global_ids,
        'global_feats': global_feats,
        'own_pet_ids': own_p,
        'own_talent_ids': own_t,
        'own_type_ids': own_ty,
        'own_skill_ids': own_sk,
        'own_skill_sem': own_sem,
        'own_slot_feats': own_sf,
        'opp_pet_ids': opp_p,
        'opp_talent_ids': opp_t,
        'opp_type_ids': opp_ty,
        'opp_skill_ids': opp_sk,
        'opp_skill_sem': opp_sem,
        'opp_slot_feats': opp_sf,
        'opp_panel_infer': opp_infer,
        'active_skill_ids': active_skill_ids,
        'active_skill_feats': active_skill_feats,
        'action_mem': action_mem,
        'turn_history': turn_history,
        'matchup_6x6': compute_matchup_6x6(game, side),
    }
    if version == 'b99':
        out.update(_EXTRACT_B99(game, side, tracker))
    return out
