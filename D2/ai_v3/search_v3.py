"""V3.3 零泄露同时行动博弈搜索器（1–2 步前瞻 + 信念采样 + 先验正则化后悔匹配）。"""
from collections import deque
from copy import deepcopy
from dataclasses import replace
import math
import random
import time

import numpy as np
import torch

from ai_v3.obs_v3 import type_relation
from ai_v3 import development96 as dev96
from ai_v2.obs_v2 import ACTION_DIM, ACTIONS, action_to_idx, extract_privileged_obs_v2, legal_mask
from ai_v3.bots_v3 import SwitchPressBot
from ai_v3.env_v3 import compute_team_resource_value
from ai_v3.model_v3 import collate_public_obs_v3
from ai_v3.obs_v3 import (
    HISTORY_LEN,
    EventTrackerV3,
    _max_skill_eff,
    extract_public_obs_v3,
    read_realtime_mechanisms,
)
from ai_v3.panel_infer_v3 import PanelInferV3, _StatInterval
from ai_v3.opp_style_v3 import OpponentStyleTracker
from ai_v3.public_value_v3 import PUBLIC_VALUE_LEAF_SCALE
from ai_v3.skill_meta_v3 import get_skill_semantic, is_clear_boost_skill, is_guard_skill, is_offense_skill
from audit import Subject
from lifecycle import Battle, Mark, Team
from replay import Entry
import turn_core

_WORLD_PROFILES = {
    'low': 0.20,
    'mid': 0.50,
    'high': 0.80,
}
_HARD_CC_STATUSES = ('睡眠', '冰冻', '恐惧', '麻醉', '迷惑', '混乱')
_DOT_STATUSES = ('中毒', '剧毒', '烧伤', '寄生', '诅咒', '束缚')
_SKIP_GAME_KEYS = frozenset({'history', 'spec', 'rng', 'pp_book', 'last_pp'})
_HELPER_BOT = SwitchPressBot(seed=0)


def _sample_panel_from_infer(
    tracker: EventTrackerV3 | None,
    viewer_side: int,
    slot: int,
    base_pet,
    q: float,
) -> tuple[int, int, int, int, int]:
    """严格从 tracker.infer[viewer_side] 区间按分位数 q ∈ [0, 1] 采样敌方五维（绝不读真值）。"""
    if tracker is None or not hasattr(tracker, 'infer'):
        return (100, 100, 100, 100, 100)
    infer = tracker.infer[viewer_side]
    vals = []
    for stat_name in ('atk', 'def', 'matk', 'mdef', 'spd'):
        lo, hi, _, _ = infer.get_interval(slot, stat_name)
        if hi <= 0.0:
            vals.append(100)
        else:
            v = lo + q * max(0.0, hi - lo)
            vals.append(max(1, int(round(v))))
    return tuple(vals)  # type: ignore[return-value]


def _world_quantile(world_profile: str | float, sim_seed: int, stat_offset: int = 0) -> float:
    if isinstance(world_profile, (int, float)):
        return max(0.0, min(1.0, float(world_profile)))
    if world_profile in _WORLD_PROFILES:
        return _WORLD_PROFILES[world_profile]
    r = random.Random(int(sim_seed) + 1009 * (stat_offset + 1))
    return r.random()


def _clone_memory(mem):
    """快速拷贝 memory[side][slot] 嵌套字典/列表结构（避免 deepcopy 通用分发开销）。"""
    out = []
    for side_mem in mem:
        side_out = []
        for slot_mem in side_mem:
            side_out.append(_fast_copy_obj(slot_mem))
        out.append(side_out)
    return out


def _fast_copy_obj(obj):
    t = type(obj)
    if t is int or t is float or t is str or t is bool or obj is None or t is tuple:
        if t is tuple:
            return tuple(_fast_copy_obj(x) for x in obj) if obj and not all(
                type(x) in (int, float, str, bool, type(None)) for x in obj
            ) else obj
        return obj
    if t is list:
        if not obj:
            return []
        if all(type(x) in (int, float, str, bool, type(None)) for x in obj):
            return obj.copy()
        return [_fast_copy_obj(x) for x in obj]
    if t is dict:
        if not obj:
            return {}
        return {k: _fast_copy_obj(v) for k, v in obj.items()}
    if t is set:
        return obj.copy()
    return deepcopy(obj)


def _clone_subject(s):
    c = object.__new__(Subject)
    sd = s.__dict__
    cd = c.__dict__
    cd['maximum'] = sd['maximum']
    cd['hp'] = sd['hp']
    cd['types'] = sd['types']
    cd['shield'] = sd['shield']
    cd['locked'] = sd['locked']
    cd['immune_down'] = sd['immune_down']
    cd['stages'] = sd['stages'].copy() if sd['stages'] else {}
    cd['ticks'] = sd['ticks'].copy() if sd['ticks'] else {}
    cd['critical'] = sd['critical']
    cd['critical_source'] = sd['critical_source']
    cd['deep_sleep'] = sd['deep_sleep']
    cd['blocked_status'] = sd['blocked_status']
    cd['immunity'] = _fast_copy_obj(sd['immunity']) if sd['immunity'] else []
    cd['locks'] = sd['locks'].copy() if sd['locks'] else []
    cd['defence'] = _fast_copy_obj(sd['defence']) if sd['defence'] else {}
    cd['pending'] = _fast_copy_obj(sd['pending']) if sd['pending'] else []
    cd['pid'] = sd['pid']
    cd['pool'] = _fast_copy_obj(sd['pool']) if sd['pool'] is not None else None
    cd['reversal_ko'] = sd['reversal_ko']
    cd['holy_locks'] = sd['holy_locks'].copy() if sd['holy_locks'] else []
    cd['buffs'] = _fast_copy_obj(sd['buffs']) if sd['buffs'] else {}
    cd['modifiers'] = {k: v.copy() for k, v in sd['modifiers'].items()} if sd['modifiers'] else {}
    return c


def _clone_entry(e):
    c = object.__new__(Entry)
    c.__dict__.update(e.__dict__)
    return c


def _clone_team(t):
    c = object.__new__(Team)
    td = t.__dict__
    cd = c.__dict__
    cd['members'] = [_clone_subject(m) for m in td['members']]
    cd['active'] = td['active']
    cd['immune'] = td['immune']
    cd['entry'] = _clone_entry(td['entry'])
    cd['free_switch'] = td['free_switch']
    cd['next_status'] = td['next_status']
    cd['expelled_ko'] = td['expelled_ko']
    cd['forced_slot'] = td['forced_slot']
    cd['immune_left'] = td['immune_left']
    cd['immune_source'] = td['immune_source']
    cd['shared'] = _fast_copy_obj(td['shared']) if td['shared'] else {}
    cd['shared_immunity'] = _fast_copy_obj(td['shared_immunity']) if td['shared_immunity'] else {}
    cd['stage_locks'] = _fast_copy_obj(td['stage_locks']) if td['stage_locks'] else {}
    return c


def _clone_mark(m):
    c = object.__new__(Mark)
    c.__dict__.update(m.__dict__)
    return c


def _clone_battle(b):
    c = object.__new__(Battle)
    bd = b.__dict__
    cd = c.__dict__
    cd['teams'] = (_clone_team(bd['teams'][0]), _clone_team(bd['teams'][1]))
    cd['marks'] = [_clone_mark(m) for m in bd['marks']] if bd['marks'] else []
    cd['confined'] = bd['confined'].copy()
    cd['restricted'] = bd['restricted'].copy()
    cd['healing'] = bd['healing'].copy()  # Healing is frozen dataclass
    cd['expelled'] = bd['expelled'].copy() if bd['expelled'] else set()
    cd['suppressed'] = bd['suppressed']
    cd['expel_targets'] = _fast_copy_obj(bd['expel_targets']) if bd['expel_targets'] else {}
    return c


def _fast_copy_game_shell(game):
    """轻量复制战斗引擎可变状态，预填只读 spec/Fighter/Technique 对象到 memo，绝不复制 rng/seed/history。"""
    trial = type(game).__new__(type(game))
    g_dict = vars(game)
    t_dict = trial.__dict__
    for k, v in g_dict.items():
        if k in _SKIP_GAME_KEYS or k == 'seed':
            continue
        if k == 'battle':
            t_dict[k] = _clone_battle(v)
        elif k == 'memory':
            t_dict[k] = _clone_memory(v)
        elif k == 'pp':
            t_dict[k] = [[row.copy() for row in side_pp] for side_pp in v]
        elif k in ('alive_before', 'hurt', 'hurt_power', 'hurt_fixed', 'last_hurt',
                   'enhanced_fields', 'team_no_crit', 'induced', 'before', 'selected',
                   'dragon_hit_turn', 'recoveries', 'team_auras', 'aura_sources',
                   'inventory', 'pending_exits', 'rules'):
            t_dict[k] = _fast_copy_obj(v)
        elif k == 'fresh_restrictions':
            t_dict[k] = v.copy() if isinstance(v, set) else _fast_copy_obj(v)
        else:
            t_dict[k] = deepcopy(v)

    t_dict['spec'] = game.spec
    t_dict['history'] = []
    t_dict['last_pp'] = []
    t_dict['pp_book'] = None
    return trial


def _clone_panel_infer(infer: PanelInferV3) -> PanelInferV3:
    out = object.__new__(PanelInferV3)
    out.team_size = infer.team_size
    new_slots = []
    for arr in infer.slots:
        if arr is None:
            new_slots.append(None)
        else:
            new_slots.append([
                _StatInterval(iv.init_lo, iv.init_hi, iv.lo, iv.hi, iv.obs_count)
                for iv in arr
            ])
    out.slots = new_slots
    return out


def _clone_tracker(tracker: EventTrackerV3 | None) -> EventTrackerV3 | None:
    if tracker is None:
        return None
    out = object.__new__(EventTrackerV3)
    out.turns_on_field = tracker.turns_on_field.copy()
    out.same_target_turns = getattr(tracker, 'same_target_turns', [0, 0]).copy()
    pmt = getattr(tracker, 'pair_matchup_total', ({}, {}))
    out.pair_matchup_total = [dict(pmt[0]), dict(pmt[1])]
    out.history = [deque((row.copy() for row in buf), maxlen=HISTORY_LEN) for buf in tracker.history]
    out.last_own_action = tracker.last_own_action.copy()
    out.last_opp_public_action = tracker.last_opp_public_action.copy()
    out.consec_skill_key = tracker.consec_skill_key.copy()
    out.consec_skill_count = tracker.consec_skill_count.copy()
    out.last_turn_opp_hp_loss = tracker.last_turn_opp_hp_loss.copy()
    out.last_turn_opp_new_status = tracker.last_turn_opp_new_status.copy()
    out.infer = [_clone_panel_infer(tracker.infer[0]), _clone_panel_infer(tracker.infer[1])]
    return out


def _step_sim_with_tracker(sim_g, sim_tracker: EventTrackerV3 | None, cmd0: str, cmd1: str):
    """在克隆信念世界上推进 1 步，并同步推进克隆 EventTrackerV3（供 2-ply 使用）。"""
    if sim_tracker is None:
        return _step_sim(sim_g, cmd0, cmd1)
    pending = _pending_sides(sim_g)
    active_before = (sim_g.battle.teams[0].active, sim_g.battle.teams[1].active)
    slot_hp_before = ([m.hp for m in sim_g.battle.teams[0].members], [m.hp for m in sim_g.battle.teams[1].members])
    slot_max_hp = ([m.maximum for m in sim_g.battle.teams[0].members], [m.maximum for m in sim_g.battle.teams[1].members])
    sh_before = (sim_g.battle.teams[0].front.shield, sim_g.battle.teams[1].front.shield)
    ticks_before = (set(sim_g.battle.teams[0].front.ticks.keys()), set(sim_g.battle.teams[1].front.ticks.keys()))
    stages_before = (dict(sim_g.battle.teams[0].front.stages), dict(sim_g.battle.teams[1].front.stages))
    skills_before = (list(sim_g.spec[0][active_before[0]].skills), list(sim_g.spec[1][active_before[1]].skills))
    w_before = sim_g.fields.weather.active
    e_before = sim_g.fields.environment.active

    events = _step_sim(sim_g, cmd0, cmd1)
    sim_tracker.update_from_events(
        sim_g,
        events,
        (cmd0, cmd1),
        active_before,
        slot_hp_before,
        slot_max_hp,
        sh_before,
        ticks_before,
        is_replacement=bool(pending),
        weather_changed=(sim_g.fields.weather.active != w_before),
        env_changed=(sim_g.fields.environment.active != e_before),
        own_stages_before=stages_before,
        own_skills_before=skills_before,
    )
    return events


def build_belief_state(
    game,
    side: int,
    tracker: EventTrackerV3 | None = None,
    *,
    world_profile: str | float = 'mid',
    sim_seed: int = 0,
):
    """构造零泄露信念克隆：
    - 绝不拷贝 game.rng 或 game.seed，使用独立 random.Random(sim_seed)；
    - 己方 6 宠保持真实 spec；
    - 敌方 6 宠仅保留公开物种/血脉/技能/装备/守护兽，五维从 panel_infer_v3 区间按 world_profile 采样，
      且同步清空隐藏 EV 与 intimacy。
    """
    opp = 1 - side
    trial = _fast_copy_game_shell(game)
    trial.seed = int(sim_seed)
    trial.rng = random.Random(int(sim_seed))

    new_opp_spec = []
    for slot, pet in enumerate(game.spec[opp]):
        if isinstance(world_profile, str) and world_profile in _WORLD_PROFILES:
            q = _WORLD_PROFILES[world_profile]
            atk, df, ma, md, spd = _sample_panel_from_infer(tracker, side, slot, pet, q)
        else:
            vals = []
            for k_idx, stat_name in enumerate(('atk', 'def', 'matk', 'mdef', 'spd')):
                q = _world_quantile(world_profile, sim_seed + slot * 31, stat_offset=k_idx)
                infer = tracker.infer[side] if (tracker is not None and hasattr(tracker, 'infer')) else None
                if infer is None:
                    vals.append(100)
                else:
                    lo, hi, _, _ = infer.get_interval(slot, stat_name)
                    vals.append(max(1, int(round(lo + q * max(0.0, hi - lo)))) if hi > 0 else 100)
            atk, df, ma, md, spd = vals
        # 仅保留公开信息（HP 最大值仍从 battle.teams[opp].members[slot].maximum 保留），清空隐藏 EV 与亲密度
        new_opp_spec.append(replace(
            pet,
            attack=atk,
            defense=df,
            magic=ma,
            resist=md,
            speed=spd,
            ev=(0, 0, 0, 0, 0, 0),
            intimacy=0,
        ))

    if side == 0:
        trial.spec = (game.spec[0], tuple(new_opp_spec))
    else:
        trial.spec = (tuple(new_opp_spec), game.spec[1])

    # 防泄露收紧：清理未公开瞬态选择与敌侧私有缓存键
    if hasattr(trial, 'selected'):
        trial.selected = [None, None]
    if hasattr(trial, 'before'):
        trial.before = [trial.battle.teams[0].active, trial.battle.teams[1].active]
    for slot_mem in trial.memory[opp]:
        if isinstance(slot_mem, dict):
            for pk in [k for k in slot_mem if isinstance(k, str) and (
                k in ('selected', 'selected_priority', 'cast_priority', 'previous_cast_priority')
                or k.startswith(('private_', 'hidden_', 'secret_'))
            )]:
                slot_mem.pop(pk, None)
            loc = slot_mem.get('local')
            if isinstance(loc, dict):
                for pk in [k for k in loc if isinstance(k, str) and (
                    k in ('selected', 'selected_priority', 'cast_priority', 'previous_cast_priority')
                    or k.startswith(('private_', 'hidden_', 'secret_'))
                )]:
                    loc.pop(pk, None)

    return trial


def _pending_sides(game) -> list[int]:
    if game.outcome is not None:
        return []
    return [
        i for i in (0, 1)
        if not game.battle.teams[i].front.hp and game.battle.teams[i].bench()
    ]


def _legal_cmds_for(game, side: int) -> list[str]:
    if game.outcome is not None:
        return []
    pending = _pending_sides(game)
    if pending:
        return turn_core.replacement_options(
            game.battle.teams[side],
            side,
            pending,
            game.battle.restricted[side],
        )
    return game.legal(side)


def _step_sim(game, cmd0: str, cmd1: str):
    """在克隆信念世界上推进 1 步（支持常规行动阶段与阵亡补位阶段）。

    注意：phases.legal() 内部会调用 selection_plan(rng) 掷控制判定，
    因此仅用当前信念世界自身的 game.rng 固定本次判定结果并把动作安全回退到合法集合
    （例如被判定受控时自动转为 'wait'），既保留随机控制语义又避免虚假非法异常。
    """
    pending = _pending_sides(game)
    if pending:
        cmds = (cmd0, cmd1)
        for i in pending:
            t = game.battle.teams[i]
            old = t.active
            choice = None if cmds[i] == 'wait' else int(cmds[i][1:])
            if t.front.hp or (choice is not None and choice not in t.bench()):
                continue
            game.battle.switch(i, choice, rng=game.rng, engine=game)
            game.enter(i, old, game.turn + 1)
            game.outcome = turn_core.elimination(game.battle.teams)
            if game.outcome is not None:
                break
        return []
    rng_state = game.rng.getstate()
    l0 = game.legal(0)
    l1 = game.legal(1)
    eff0 = cmd0 if (not l0 or cmd0 in l0) else ('wait' if 'wait' in l0 else l0[0])
    eff1 = cmd1 if (not l1 or cmd1 in l1) else ('wait' if 'wait' in l1 else l1[0])
    game.rng.setstate(rng_state)
    return game.step_fast(eff0, eff1)


def _boost_threat(stages: dict, hp_ratio: float) -> float:
    """对存活前排正物攻/魔攻强化施加凸威胁惩罚（+3..+6 推队核权重陡升）。"""
    if hp_ratio <= 0.0:
        return 0.0
    atk_s = max(0, int(stages.get('攻击', 0) or 0))
    mag_s = max(0, int(stages.get('魔攻', 0) or 0))
    spd_s = max(0, int(stages.get('速度', 0) or 0))
    top_off = max(atk_s, mag_s)
    # 凸曲线: +1->0.015, +2->0.045, +3->0.105, +4->0.18, +5->0.26, +6->0.34
    off_threat = 0.015 * top_off + 0.015 * max(0, top_off - 1) ** 2
    off_threat = min(0.36, off_threat)
    spd_threat = 0.010 * spd_s
    return (off_threat + spd_threat) * (0.45 + 0.55 * hp_ratio)


def _status_penalty(subj) -> float:
    """前排异常状态威胁权重（硬控 > 掉血/干扰异常）。"""
    if subj.hp <= 0 or not subj.ticks:
        return 0.0
    pen = 0.0
    for st in _HARD_CC_STATUSES:
        if st in subj.ticks:
            pen += 0.085
    for st in _DOT_STATUSES:
        if st in subj.ticks:
            pen += 0.032
    return min(0.18, pen)


def _core_danger_penalty(game, side: int) -> float:
    """高费核心残血暴露在场且有健康后排时给予保核风险扣分。"""
    team = game.battle.teams[side]
    front = team.front
    if front.hp <= 0:
        return 0.0
    pet = game.spec[side][team.active]
    cost = int(getattr(pet, 'cost', 0) or 0) or 1
    hp_r = front.hp / max(1, front.maximum)
    if cost >= 3 and hp_r < 0.30 and team.bench():
        best_bench = max(team.members[s].hp / max(1, team.members[s].maximum) for s in team.bench())
        if best_bench >= 0.45:
            return 0.045 * (1.0 - hp_r / 0.30) * (cost / 4.0)
    return 0.0


_USABLE_SKILL_CURVE = (0.00, 0.28, 0.58, 0.80, 1.00)


def _skill_public_importance(sk, *, is_sole_offense: bool = False) -> float:
    """仅基于公开威力与 skill_meta_v3 静态语义的技能重要度权重。"""
    sid = int(getattr(sk, 'sid', 0) or 0)
    pw = int(getattr(sk, 'power', 0) or 0)
    vec = get_skill_semantic(sid, sk)
    imp = 1.0
    if pw >= 90 or (len(vec) > 5 and vec[5] > 0.5):
        imp += 0.35
    if is_sole_offense:
        imp += 0.25
    func_bonus = 0.0
    if is_guard_skill(sid):
        func_bonus += 0.20
    if is_clear_boost_skill(sid):
        func_bonus += 0.20
    if len(vec) > 16 and vec[16] > 0.5:
        func_bonus += 0.20
    if len(vec) > 11 and vec[11] > 0.5:
        func_bonus += 0.20
    imp += min(0.45, func_bonus)
    return imp


def _pp_lock_value(game, side: int) -> float:
    """纯通用、零泄漏、镜像对称的非线性 PP 归零封锁健全度估值（缺口惩罚形式）。

    核心特征：
    - 缺口形式：-(1.0 - pp_health) * hp_gate，满 PP 时恒为 0.0，绝不对血量伤害重复计分；
    - 归零断崖：0 PP -> 0.00；1 PP -> 0.45~0.60；2 PP -> 0.74~0.86；>=3 PP -> 0.92~1.00（高位斜率平缓）；
    - 可用技能数凸封锁：4->3->2->1->0 边际损失递增 (0.20 / 0.22 / 0.30 / 0.28)；
    - 前排权重 0.050、后排按固定分母 (len(members)-1) 权重 0.018，均按 hp_gate 门控。
    """
    team = game.battle.teams[side]
    specs = game.spec[side]
    active = team.active
    front_def = 0.0
    bench_def_sum = 0.0

    for slot, unit in enumerate(team.members):
        if unit.hp <= 0:
            continue
        pet = specs[slot]
        skills = pet.skills[:4]
        if not skills:
            continue
        pps = game.pp[side][slot]
        off_count = sum(1 for sk in skills if is_offense_skill(int(getattr(sk, 'sid', 0) or 0), sk))
        wf_sum = 0.0
        w_sum = 0.0
        usable = 0
        for k, sk in enumerate(skills):
            cur_pp = max(0, int(pps[k])) if k < len(pps) else 0
            max_pp = max(1, int(getattr(sk, 'pp', 1) or 1))
            r = min(1.0, cur_pp / max_pp)
            if cur_pp <= 0:
                f = 0.0
            elif cur_pp == 1:
                f = 0.45 + 0.15 * r
            elif cur_pp == 2:
                f = 0.74 + 0.12 * r
            else:
                f = 0.92 + 0.08 * r
            if cur_pp > 0:
                usable += 1
            sid = int(getattr(sk, 'sid', 0) or 0)
            imp = _skill_public_importance(sk, is_sole_offense=(off_count == 1 and is_offense_skill(sid, sk)))
            wf_sum += imp * f
            w_sum += imp
        g = _USABLE_SKILL_CURVE[min(4, usable)]
        pp_health = 0.65 * (wf_sum / max(1e-6, w_sum)) + 0.35 * g
        hp_r = max(0.0, min(1.0, unit.hp / max(1, unit.maximum)))
        hp_gate = 0.35 + 0.65 * hp_r
        u_deficit = (1.0 - pp_health) * hp_gate
        if slot == active:
            front_def = u_deficit
        else:
            bench_def_sum += u_deficit

    bench_denom = max(1, len(team.members) - 1)
    bench_def_mean = bench_def_sum / bench_denom
    return -(0.050 * front_def + 0.018 * bench_def_mean)


def _front_pp_depletion_penalty(game, side: int) -> float:
    """己/敌前排 PP 枯竭滞留惩罚（仅在存在健康且有 PP 的存活替补时生效，末宠自动失效）。"""
    team = game.battle.teams[side]
    front = team.front
    if front.hp <= 0:
        return 0.0

    # 检查是否存在健康且有 PP 的存活替补（末宠或全队枯竭返回 0.0）
    bench_ready = 0.0
    for b_slot in team.bench():
        bm = team.members[b_slot]
        if bm.hp <= 0:
            continue
        bp = game.spec[side][b_slot]
        b_skills = bp.skills[:4]
        b_pps = game.pp[side][b_slot]
        b_sum = 0
        b_usable = 0
        b_has_off = False
        for k, sk in enumerate(b_skills):
            cp = max(0, int(b_pps[k])) if k < len(b_pps) else 0
            b_sum += cp
            if cp > 0:
                b_usable += 1
                if is_offense_skill(int(getattr(sk, 'sid', 0) or 0), sk):
                    b_has_off = True
        if b_usable >= 2 or b_has_off:
            hp_r = max(0.0, min(1.0, bm.hp / max(1, bm.maximum)))
            cand = hp_r * min(1.0, b_sum / 6.0)
            if cand > bench_ready:
                bench_ready = cand

    if bench_ready < 0.35:
        return 0.0

    f_pet = game.spec[side][team.active]
    f_skills = f_pet.skills[:4]
    f_pps = game.pp[side][team.active]
    total_pp = 0
    usable = 0
    had_off_in_kit = False
    usable_off = 0
    for k, sk in enumerate(f_skills):
        is_off = is_offense_skill(int(getattr(sk, 'sid', 0) or 0), sk)
        if is_off:
            had_off_in_kit = True
        cp = max(0, int(f_pps[k])) if k < len(f_pps) else 0
        total_pp += cp
        if cp > 0:
            usable += 1
            if is_off:
                usable_off += 1

    scale = min(1.0, bench_ready / 0.60)
    if total_pp <= 0 or usable == 0:
        return 0.090 * scale
    if had_off_in_kit and usable_off == 0 and total_pp <= 6:
        return (0.032 + 0.023 * (1.0 - min(1.0, total_pp / 6.0))) * scale
    if usable == 1 and total_pp <= 2:
        return 0.025 * scale
    return 0.0


def evaluate_state_v3(sim_game, side: int, *, pp_tactics: bool = False) -> float:
    """评估信念世界状态（严格零泄露）：
    - 终局返回精确胜负（附微小回合偏好，让快斩杀优于慢斩杀）；
    - 非终局返回 [-0.92, +0.92] 的综合战术势能值；
    - pp_tactics=True 时启用对称非线性 PP 归零封锁价值与前排枯竭滞留惩罚。
    """
    opp = 1 - side
    if sim_game.outcome in (0, 1):
        bonus = 0.001 * min(100, sim_game.turn)
        return (1.0 - bonus) if sim_game.outcome == side else (-1.0 + bonus)
    if sim_game.outcome == 'draw':
        return 0.0

    t_own = sim_game.battle.teams[side]
    t_opp = sim_game.battle.teams[opp]
    own_alive = sum(1 for m in t_own.members if m.hp > 0)
    opp_alive = sum(1 for m in t_opp.members if m.hp > 0)
    if own_alive == 0 and opp_alive == 0:
        return 0.0
    if opp_alive == 0:
        return 1.0 - 0.001 * min(100, sim_game.turn)
    if own_alive == 0:
        return -1.0 + 0.001 * min(100, sim_game.turn)

    # 1) 队伍综合资源差 (存活费用 + 加权 HP + 功能覆盖)
    r_own = compute_team_resource_value(sim_game, side)
    r_opp = compute_team_resource_value(sim_game, opp)
    score = 0.50 * (r_own - r_opp)

    # 2) 离散存活只数差（确保收割残血 31 HP 带来显著跃升）
    score += 0.24 * ((own_alive - opp_alive) / 6.0)

    # 3) 前排强化/推队核威胁差
    f_own = t_own.front
    f_opp = t_opp.front
    own_hp_r = max(0.0, f_own.hp) / max(1, f_own.maximum)
    opp_hp_r = max(0.0, f_opp.hp) / max(1, f_opp.maximum)
    own_front_eff = 1.0
    opp_front_eff = 1.0
    if pp_tactics:
        if f_own.hp > 0 and sum(max(0, int(x)) for x in sim_game.pp[side][t_own.active][:4]) <= 0:
            own_front_eff = 0.15
        if f_opp.hp > 0 and sum(max(0, int(x)) for x in sim_game.pp[opp][t_opp.active][:4]) <= 0:
            opp_front_eff = 0.15
    score += (
        own_front_eff * _boost_threat(f_own.stages, own_hp_r)
        - opp_front_eff * _boost_threat(f_opp.stages, opp_hp_r)
    )

    # 4) 前排异常控场差
    score += _status_penalty(f_opp) - _status_penalty(f_own)

    # 5) 护盾与静态免控/保护收益（不奖励重复刷已有免控）
    sh_own = own_front_eff * max(0, f_own.shield)
    sh_opp = opp_front_eff * max(0, f_opp.shield)
    sh_diff = (sh_own - sh_opp) / 1000.0
    score += max(-0.04, min(0.04, 0.04 * sh_diff))
    m_own = read_realtime_mechanisms(sim_game, side, t_own.active, 0)
    m_opp = read_realtime_mechanisms(sim_game, opp, t_opp.active, 0)
    score += 0.018 * (
        own_front_eff * float(m_own['is_immune_now'])
        - opp_front_eff * float(m_opp['is_immune_now'])
    )

    # 6) 公开克制对位差
    p_own = sim_game.spec[side][t_own.active]
    p_opp = sim_game.spec[opp][t_opp.active]
    own_types = tuple(p_own.types[:2]) if p_own.types else ()
    opp_types = tuple(p_opp.types[:2]) if p_opp.types else ()
    own_eff = _max_skill_eff(p_own, sim_game.pp[side][t_own.active], opp_types) * 4.0
    opp_eff = _max_skill_eff(p_opp, sim_game.pp[opp][t_opp.active], own_types) * 4.0
    score += 0.025 * max(-2.0, min(2.0, (own_eff - opp_eff) * 0.5))

    # 7) 高费残血核心风险惩罚
    score += _core_danger_penalty(sim_game, opp) - _core_danger_penalty(sim_game, side)

    # 8) 可选 Batch 104 镜像对称 PP 归零封锁价值 & 前排 PP 枯竭滞留惩罚
    if pp_tactics:
        pp_diff = _pp_lock_value(sim_game, side) - _pp_lock_value(sim_game, opp)
        score += max(-0.075, min(0.075, pp_diff))
        score += _front_pp_depletion_penalty(sim_game, opp) - _front_pp_depletion_penalty(sim_game, side)

    # 若己方前排已阵亡等待补位，扣轻微先手丢失分
    if f_own.hp <= 0:
        score -= 0.03
    if f_opp.hp <= 0:
        score += 0.03

    return float(max(-0.92, min(0.92, score)))


def _heuristic_opp_action_probs(game, opp_side: int, opp_legal: list[str]) -> np.ndarray:
    """零泄露启发式对手先验（供 V3.1 权重或无对手预测头时回退使用）。"""
    probs = np.zeros(len(ACTIONS), dtype=np.float64)
    if not opp_legal:
        return probs
    me_side = 1 - opp_side
    opp_team = game.battle.teams[opp_side]
    me_team = game.battle.teams[me_side]
    opp_pet = game.spec[opp_side][opp_team.active]
    me_pet = game.spec[me_side][me_team.active]
    me_pps = game.pp[me_side][me_team.active]
    me_types = tuple(me_pet.types[:2]) if me_pet.types else ()
    me_pos_max = max((v for v in me_team.front.stages.values() if v > 0), default=0)

    logits = []
    idxs = []
    for c in opp_legal:
        idx = action_to_idx(c)
        idxs.append(idx)
        score = 0.0
        if c.startswith('m') and len(c) == 2 and c[1].isdigit():
            k = int(c[1])
            if k < len(opp_pet.skills):
                sk = opp_pet.skills[k]
                pw = int(getattr(sk, 'power', 0) or 0)
                if pw > 0:
                    if getattr(sk, 'fixed_formula', False):
                        rel = 1.0
                    else:
                        try:
                            rel = float(type_relation(getattr(sk, 'element', None) or '普通', me_types))
                        except Exception:
                            rel = 1.0
                    score = 1.0 + (pw / 100.0) * rel * 1.4 + (0.25 if getattr(sk, 'priority', 8) >= 11 else 0.0)
                elif me_pos_max >= 3 and is_clear_boost_skill(int(sk.sid)):
                    score = 2.6
                else:
                    score = 0.85
        elif c.startswith('s') and len(c) == 2 and c[1].isdigit():
            slot = int(c[1])
            score = -0.35 + 0.35 * _HELPER_BOT._switch_score(game, opp_side, slot, me_pet, me_pps, me_types)
        else:
            score = -0.5
        logits.append(score)

    arr = np.array(logits, dtype=np.float64)
    arr = arr - arr.max()
    ex = np.exp(arr)
    ex /= max(1e-12, ex.sum())
    for idx, p in zip(idxs, ex):
        probs[idx] = p
    return probs


def _is_critical_endgame(game, full_cover_threshold: int = 6) -> bool:
    a0 = sum(1 for m in game.battle.teams[0].members if m.hp > 0)
    a1 = sum(1 for m in game.battle.teams[1].members if m.hp > 0)
    return min(a0, a1) <= 2


def _compute_stay_prior_bonus(
    a_me: list[str],
    own_probs: np.ndarray,
    weight: float,
    *,
    max_abs: float = 0.045,
) -> np.ndarray | None:
    """解耦留场策略先验软偏置：仅对 m* 技能组内归一化计算中心化截断偏置，s* 换宠固定为 0.0。"""
    w = float(weight)
    if w <= 0.0:
        return None
    bonus = np.zeros(len(a_me), dtype=np.float64)
    stay_idxs = [i for i, c in enumerate(a_me) if c.startswith('m')]
    if len(stay_idxs) < 2:
        return bonus
    raw = np.array([max(0.0, float(own_probs[action_to_idx(a_me[i])])) for i in stay_idxs], dtype=np.float64)
    raw_sum = float(raw.sum())
    if raw_sum <= 1e-12:
        p_stay = np.ones(len(stay_idxs), dtype=np.float64) / len(stay_idxs)
    else:
        p_stay = raw / raw_sum
    lp = np.log(p_stay + 1e-4)
    centered = lp - float(lp.mean())
    b_stay = np.clip(w * np.clip(centered, -1.5, 1.5), -max_abs, max_abs)
    for local_i, g_i in enumerate(stay_idxs):
        bonus[g_i] = float(b_stay[local_i])
    return bonus


def _smart_switch_score(
    game,
    side: int,
    slot: int,
    opp_pet,
    opp_pps,
    opp_types: tuple[str, ...],
) -> float:
    """纯通用公开机制功能感知换宠初筛分（零隐藏属性、零单宠硬编码）。"""
    score = _HELPER_BOT._switch_score(game, side, slot, opp_pet, opp_pps, opp_types)
    own_team = game.battle.teams[side]
    opp_team = game.battle.teams[1 - side]
    own_front = own_team.front
    opp_front = opp_team.front
    m = own_team.members[slot]
    bench_pet = game.spec[side][slot]
    bench_pps = game.pp[side][slot]
    hp_r = max(0.0, m.hp) / max(1, m.maximum)

    cur_pet = game.spec[side][own_team.active]
    cur_types = tuple(cur_pet.types[:2]) if cur_pet.types else ()
    cur_opp_eff = _max_skill_eff(opp_pet, opp_pps, cur_types) * 4.0
    bench_types = tuple(bench_pet.types[:2]) if bench_pet.types else ()
    bench_opp_eff = _max_skill_eff(opp_pet, opp_pps, bench_types) * 4.0

    opp_off_boost = max(
        int(opp_front.stages.get('攻击', 0) or 0),
        int(opp_front.stages.get('魔攻', 0) or 0),
    )
    opp_pos_total = sum(max(0, int(v or 0)) for v in opp_front.stages.values())

    has_clear = any(
        pp > 0 and is_clear_boost_skill(int(sk.sid))
        for sk, pp in zip(bench_pet.skills, bench_pps)
    )
    if (opp_off_boost >= 3 or opp_pos_total >= 5) and has_clear and hp_r >= 0.25:
        score += 1.25 * min(1.0, hp_r / 0.5)

    opp_has_status = any(
        pp > 0 and len(get_skill_semantic(int(sk.sid), sk)) > 14 and get_skill_semantic(int(sk.sid), sk)[14] > 0.5
        for sk, pp in zip(opp_pet.skills, opp_pps)
    )
    has_guard = any(
        pp > 0 and is_guard_skill(int(sk.sid))
        for sk, pp in zip(bench_pet.skills, bench_pps)
    )
    if (bool(own_front.ticks) or opp_has_status or cur_opp_eff >= 2.0) and has_guard and hp_r >= 0.35:
        score += 0.45 * hp_r

    if (cur_opp_eff >= 2.0 or opp_off_boost >= 3) and bench_opp_eff <= 0.5 and hp_r >= 0.50:
        score += 0.55 * hp_r

    if m.ticks:
        if any(st in m.ticks for st in _HARD_CC_STATUSES):
            score -= 0.60
        if any(st in m.ticks for st in _DOT_STATUSES):
            score -= 0.20

    return score


def _cond_switch_probs(own_probs: np.ndarray, cmds: list[str]) -> dict[str, float]:
    """零前向成本还原条件换宠头概率 P_sw(s_k | switch)，绕开塌缩的 gate_head。"""
    sw_cmds = [c for c in cmds if c.startswith('s')]
    if not sw_cmds:
        return {}
    raw = [max(0.0, float(own_probs[action_to_idx(c)])) for c in sw_cmds]
    total = float(sum(raw))
    if total > 1e-30:
        return {c: v / total for c, v in zip(sw_cmds, raw)}
    u = 1.0 / len(sw_cmds)
    return {c: u for c in sw_cmds}


def _rank_ply2_own_moves(
    game,
    side: int,
    legal_cmds: list[str],
    *,
    top_k: int = 3,
    pp_tactics: bool = False,
) -> list[str]:
    """纯公开信息 2-ply 己方留场动作初排（零神经网络前向、零泄漏、严格镜像对称）。"""
    stay_cmds = [c for c in legal_cmds if c.startswith('m') and len(c) == 2 and c[1].isdigit()]
    if not stay_cmds:
        return sorted(legal_cmds)[:max(1, top_k)]
    opp = 1 - side
    own_team = game.battle.teams[side]
    opp_team = game.battle.teams[opp]
    own_front = own_team.front
    opp_front = opp_team.front
    own_pet = game.spec[side][own_team.active]
    opp_pet = game.spec[opp][opp_team.active]
    opp_types = tuple(opp_pet.types[:2]) if opp_pet.types else ()
    own_hp_r = max(0.0, own_front.hp) / max(1, own_front.maximum)
    opp_off_boost = max(
        int(opp_front.stages.get('攻击', 0) or 0),
        int(opp_front.stages.get('魔攻', 0) or 0),
    )
    opp_pos_total = sum(max(0, int(v or 0)) for v in opp_front.stages.values())
    m_own = read_realtime_mechanisms(game, side, own_team.active, 0)
    is_imm = bool(m_own.get('is_immune_now'))
    opp_has_low_pp = any(0 < int(x) <= 5 for x in game.pp[opp][opp_team.active][:4])

    scored = []
    for c in stay_cmds:
        k = int(c[1])
        score = 0.85
        if k < len(own_pet.skills):
            sk = own_pet.skills[k]
            sid = int(sk.sid)
            pw = int(getattr(sk, 'power', 0) or 0)
            sem = get_skill_semantic(sid, sk)
            if pw > 0:
                if getattr(sk, 'fixed_formula', False):
                    rel = 1.0
                else:
                    try:
                        rel = float(type_relation(getattr(sk, 'element', None) or '普通', opp_types))
                    except Exception:
                        rel = 1.0
                prio = int(getattr(sk, 'priority', 8) or 8)
                score = 1.0 + (pw / 100.0) * rel * 1.4 + (0.30 if prio >= 11 else 0.0)
            if (opp_off_boost >= 2 or opp_pos_total >= 3) and is_clear_boost_skill(sid):
                score += 2.6
            if (not is_imm) and is_guard_skill(sid):
                score += 1.4
            if own_hp_r <= 0.65 and len(sem) > 16 and sem[16] > 0.5:
                score += 1.5
            if pp_tactics and opp_has_low_pp and len(sem) > 13 and sem[13] > 0.5:
                score += 1.35
            if pw <= 0 and ((len(sem) > 11 and sem[11] > 0.5) or (len(sem) > 17 and sem[17] > 0.5)):
                score = max(score, 1.05)
        scored.append((round(float(score), 9), c))
    scored.sort(reverse=True)
    return [c for _, c in scored[:max(1, top_k)]]


def _should_trigger_selective_ply2(
    game,
    side: int,
    a_me: list[str],
    ev_me: np.ndarray,
) -> tuple[bool, str]:
    """纯公开条件触发门控（严格零泄漏、镜像对称）。"""
    stay_idxs = [i for i, c in enumerate(a_me) if not c.startswith('s')]
    sw_idxs = [i for i, c in enumerate(a_me) if c.startswith('s')]
    if not sw_idxs or not stay_idxs:
        return False, 'no_choice'
    opp = 1 - side
    own_team = game.battle.teams[side]
    opp_team = game.battle.teams[opp]
    own_front = own_team.front
    opp_front = opp_team.front
    own_pet = game.spec[side][own_team.active]
    opp_pet = game.spec[opp][opp_team.active]
    own_hp_r = max(0.0, own_front.hp) / max(1, own_front.maximum)
    own_off_boost = max(
        int(own_front.stages.get('攻击', 0) or 0),
        int(own_front.stages.get('魔攻', 0) or 0),
    )
    opp_off_boost = max(
        int(opp_front.stages.get('攻击', 0) or 0),
        int(opp_front.stages.get('魔攻', 0) or 0),
    )
    front_pp_sum = sum(max(0, int(x)) for x in game.pp[side][own_team.active][:4])
    if own_off_boost >= 3 and own_hp_r > 0.50 and front_pp_sum > 2 and opp_off_boost < 3:
        return False, 'own_boost_sweep'

    own_types = tuple(own_pet.types[:2]) if own_pet.types else ()
    opp_types = tuple(opp_pet.types[:2]) if opp_pet.types else ()
    own_eff = _max_skill_eff(own_pet, game.pp[side][own_team.active], opp_types) * 4.0
    opp_eff = _max_skill_eff(opp_pet, game.pp[opp][opp_team.active], own_types) * 4.0
    own_cost = int(getattr(own_pet, 'cost', 0) or 0)
    best_stay_ev = max(float(ev_me[i]) for i in stay_idxs)
    best_sw_ev = max(float(ev_me[i]) for i in sw_idxs)

    if (best_stay_ev - best_sw_ev) < 0.04:
        return True, 'close_stay_sw'
    if opp_off_boost >= 3:
        return True, 'high_opp_boost'
    if (opp_eff >= 2.0 and own_eff <= 1.0) or (opp_eff >= 1.5 and own_eff <= 0.5):
        return True, 'bad_matchup'
    if own_hp_r <= 0.35 or (own_cost >= 3 and own_hp_r <= 0.50):
        return True, 'core_low_hp'
    if front_pp_sum <= 2:
        return True, 'front_pp_low'
    return False, 'calm_skip'


def _ply2_own_options(
    state2,
    side: int,
    legal_cmds: list[str],
    *,
    is_after_stay: bool,
    pp_tactics: bool = False,
) -> list[str]:
    """Turn t+1 己方对称 2 动作选项：为受压留场分支保留换走退路，避免不对称留场折价。"""
    ranked = _rank_ply2_own_moves(state2, side, legal_cmds, top_k=2, pp_tactics=pp_tactics)
    if not ranked:
        return sorted(legal_cmds)[:2]
    m_best = ranked[0]
    options = [m_best]

    opp = 1 - side
    own_team = state2.battle.teams[side]
    opp_team = state2.battle.teams[opp]
    own_front = own_team.front
    opp_front = opp_team.front
    own_pet = state2.spec[side][own_team.active]
    opp_pet = state2.spec[opp][opp_team.active]
    hp_r = max(0.0, own_front.hp) / max(1, own_front.maximum)
    opp_off_boost = max(
        int(opp_front.stages.get('攻击', 0) or 0),
        int(opp_front.stages.get('魔攻', 0) or 0),
    )
    front_pp_sum = sum(max(0, int(x)) for x in state2.pp[side][own_team.active][:4])
    own_types = tuple(own_pet.types[:2]) if own_pet.types else ()
    opp_types = tuple(opp_pet.types[:2]) if opp_pet.types else ()
    own_eff = _max_skill_eff(own_pet, state2.pp[side][own_team.active], opp_types) * 4.0
    opp_eff = _max_skill_eff(opp_pet, state2.pp[opp][opp_team.active], own_types) * 4.0
    under_pressure = (
        hp_r <= 0.45
        or opp_off_boost >= 3
        or front_pp_sum <= 2
        or (opp_eff >= 2.0 and own_eff <= 1.0)
    )

    sw_legal = [c for c in legal_cmds if c.startswith('s')]
    if is_after_stay and under_pressure and sw_legal:
        sw_best = _best_ply2_replacement(state2, side, pp_tactics=pp_tactics)
        if sw_best not in options:
            options.append(sw_best)
            return options

    # 否则优先选互补的防控/回复/清强留场技
    stay_rest = [c for c in legal_cmds if c.startswith('m') and c != m_best and c[1:].isdigit()]
    defensive = []
    for c in stay_rest:
        k = int(c[1])
        if k < len(own_pet.skills):
            sk = own_pet.skills[k]
            sid = int(sk.sid)
            sem = get_skill_semantic(sid, sk)
            if is_guard_skill(sid) or is_clear_boost_skill(sid) or (len(sem) > 16 and sem[16] > 0.5):
                defensive.append(c)
    if defensive:
        defensive.sort()
        options.append(defensive[0])
    elif len(ranked) >= 2:
        options.append(ranked[1])
    return options[:2]


def _best_ply2_replacement(game, p_side: int, *, pp_tactics: bool = False) -> str:
    """阵亡补位单步公开最优替补（同分按命令名打破平局，严格镜像对称）。"""
    legal = _legal_cmds_for(game, p_side)
    if not legal:
        return 'wait'
    if len(legal) == 1:
        return legal[0]
    foe = 1 - p_side
    foe_pet = game.spec[foe][game.battle.teams[foe].active]
    foe_pps = game.pp[foe][game.battle.teams[foe].active]
    foe_types = tuple(foe_pet.types[:2]) if foe_pet.types else ()

    def _key(c: str):
        if c.startswith('s') and c[1:].isdigit():
            sl = int(c[1:])
            pp_ok = 1 if (not pp_tactics or sum(max(0, int(x)) for x in game.pp[p_side][sl][:4]) > 0) else 0
            return (pp_ok, round(float(_smart_switch_score(game, p_side, sl, foe_pet, foe_pps, foe_types)), 9), c)
        return (0, -999.0, c)

    return max(legal, key=_key)


def _select_own_candidates(
    game,
    side: int,
    legal_cmds: list[str],
    own_probs: np.ndarray,
    *,
    top_k_me: int = 5,
    forced_switches: int = 2,
    full_cover_threshold: int = 6,
    smart_switch_candidates: bool = False,
    pp_tactics: bool = False,
    selective_ply2: bool = False,
) -> tuple[list[str], np.ndarray]:
    """裁剪己方候选动作：
    - 阵亡补位、关键残局（任一方存活 <=2）、或合法动作数 <= full_cover_threshold 时全量覆盖；
    - 常规回合 Top-3 合法动作（确保至少 1 个高克制威力技）+ 强制补入 Top-2 合法主动换宠。
    """
    if not legal_cmds:
        return ['wait'], np.array([1.0], dtype=np.float64)

    pending = _pending_sides(game)
    if pending or len(legal_cmds) <= full_cover_threshold or _is_critical_endgame(game, full_cover_threshold):
        cands = list(legal_cmds)
        priors = np.array([max(1e-6, float(own_probs[action_to_idx(c)])) for c in cands], dtype=np.float64)
        priors /= max(1e-12, priors.sum())
        return cands, priors

    opp = 1 - side
    opp_pet = game.spec[opp][game.battle.teams[opp].active]
    opp_pps = game.pp[opp][game.battle.teams[opp].active]
    opp_types = tuple(opp_pet.types[:2]) if opp_pet.types else ()

    sorted_all = sorted(
        legal_cmds,
        key=lambda c: float(own_probs[action_to_idx(c)]),
        reverse=True,
    )
    selected: list[str] = []
    base_k = max(1, top_k_me - forced_switches) if any(c.startswith('s') for c in legal_cmds) else top_k_me
    for c in sorted_all:
        if len(selected) >= base_k:
            break
        selected.append(c)

    # 若候选留场招式里没有任何威力技但当前存在合法威力技，确保至少纳入 1 个最高威力*公开克制招式（防漏斩杀）
    own_pet = game.spec[side][game.battle.teams[side].active]
    def _is_power_cmd(cmd: str) -> bool:
        if not (cmd.startswith('m') and len(cmd) == 2 and cmd[1].isdigit()):
            return False
        ki = int(cmd[1])
        return ki < len(own_pet.skills) and int(getattr(own_pet.skills[ki], 'power', 0) or 0) > 0

    if not any(_is_power_cmd(c) for c in selected):
        pwr_cmds = [c for c in legal_cmds if _is_power_cmd(c)]
        if pwr_cmds:
            def _pwr_key(cmd: str) -> float:
                sk = own_pet.skills[int(cmd[1])]
                pw = float(getattr(sk, 'power', 0) or 0)
                if getattr(sk, 'fixed_formula', False):
                    rel = 1.0
                else:
                    try:
                        rel = float(type_relation(getattr(sk, 'element', None) or '普通', opp_types))
                    except Exception:
                        rel = 1.0
                return pw * rel + 10.0 * float(own_probs[action_to_idx(cmd)])
            best_pwr = max(pwr_cmds, key=_pwr_key)
            if selected:
                selected[-1] = best_pwr
            else:
                selected.append(best_pwr)

    # 强制补入先验分数最高的 2 个合法主动换宠（若概率并列或极小，用公开对位分打破平局）
    sw_cmds = [c for c in legal_cmds if c.startswith('s')]
    if sw_cmds and forced_switches > 0:
        def _bench_pp_ok(cmd: str) -> int:
            if not pp_tactics:
                return 0
            sl = int(cmd[1:])
            return 1 if sum(max(0, int(x)) for x in game.pp[side][sl][:4]) > 0 else 0

        if selective_ply2:
            cond_sw = _cond_switch_probs(own_probs, sw_cmds)
            sw_ranked = sorted(
                sw_cmds,
                key=lambda c: (
                    _bench_pp_ok(c),
                    round(
                        2.5 * float(cond_sw.get(c, 0.0))
                        + _smart_switch_score(game, side, int(c[1:]), opp_pet, opp_pps, opp_types),
                        9,
                    ),
                    c,
                ),
                reverse=True,
            )
        elif smart_switch_candidates:
            sw_ranked = sorted(
                sw_cmds,
                key=lambda c: (
                    _bench_pp_ok(c),
                    float(own_probs[action_to_idx(c)]) * 6.0
                    + _smart_switch_score(game, side, int(c[1:]), opp_pet, opp_pps, opp_types),
                ),
                reverse=True,
            )
        else:
            sw_ranked = sorted(
                sw_cmds,
                key=lambda c: (
                    _bench_pp_ok(c),
                    round(float(own_probs[action_to_idx(c)]), 6),
                    _HELPER_BOT._switch_score(game, side, int(c[1:]), opp_pet, opp_pps, opp_types),
                ),
                reverse=True,
            )
        added_sw = sum(1 for c in selected if c.startswith('s'))
        for c in sw_ranked:
            if added_sw >= forced_switches:
                break
            if c not in selected:
                selected.append(c)
                added_sw += 1

    # 若仍有空余槽位，按先验补满 top_k_me
    for c in sorted_all:
        if len(selected) >= top_k_me:
            break
        if c not in selected:
            selected.append(c)

    priors = np.array([max(1e-6, float(own_probs[action_to_idx(c)])) for c in selected], dtype=np.float64)
    priors /= max(1e-12, priors.sum())
    return selected, priors


def _select_opp_candidates(
    game,
    opp_side: int,
    opp_act_probs: np.ndarray,
    opp_sw_probs: np.ndarray | None = None,
    *,
    top_k_opp_moves: int = 3,
    top_k_opp_switches: int = 2,
    full_cover_threshold: int = 6,
    opp_prior_smooth: bool = False,
) -> tuple[list[str], np.ndarray]:
    """裁剪对手候选动作：
    - 默认保留 Top-3 合法留场招式 + Top-2 合法换宠（不再只留 1 个换宠槽）；
    - 当合法动作数 <= full_cover_threshold 或任一方存活 <= 2 只关键残局时，自动覆盖全部合法动作。
    """
    opp_legal = _legal_cmds_for(game, opp_side)
    if not opp_legal:
        return ['wait'], np.array([1.0], dtype=np.float64)

    me = 1 - opp_side
    me_pet = game.spec[me][game.battle.teams[me].active]
    me_pps = game.pp[me][game.battle.teams[me].active]
    me_types = tuple(me_pet.types[:2]) if me_pet.types else ()

    pending = _pending_sides(game)
    if pending:
        if opp_side not in pending:
            return ['wait'], np.array([1.0], dtype=np.float64)
        ranked = sorted(
            opp_legal,
            key=lambda c: _HELPER_BOT._switch_score(game, opp_side, int(c[1:]), me_pet, me_pps, me_types) if c.startswith('s') else 0.0,
            reverse=True,
        )
        if len(ranked) <= full_cover_threshold or _is_critical_endgame(game, full_cover_threshold):
            chosen = ranked
        else:
            chosen = ranked[:max(1, top_k_opp_moves + top_k_opp_switches)]
        if opp_prior_smooth and len(chosen) > 1:
            sw_scores = np.array([
                _HELPER_BOT._switch_score(game, opp_side, int(c[1:]), me_pet, me_pps, me_types) if c.startswith('s') else 0.0
                for c in chosen
            ], dtype=np.float64)
            sw_scores = sw_scores - sw_scores.max()
            sw_soft = np.exp(sw_scores)
            sw_soft /= max(1e-12, sw_soft.sum())
            act_raw = np.array([max(1e-5, float(opp_act_probs[action_to_idx(c)])) for c in chosen], dtype=np.float64)
            act_norm = act_raw / max(1e-12, act_raw.sum())
            priors = 0.5 * sw_soft + 0.5 * act_norm
            priors /= max(1e-12, priors.sum())
        else:
            priors = np.ones(len(chosen), dtype=np.float64) / len(chosen)
        return chosen, priors

    sk_cmds = [c for c in opp_legal if c.startswith('m') or c == 'wait']
    sw_cmds = [c for c in opp_legal if c.startswith('s')]

    if len(opp_legal) <= full_cover_threshold or _is_critical_endgame(game, full_cover_threshold):
        chosen = list(opp_legal)
        chosen_sw = [c for c in chosen if c.startswith('s')]
    else:
        sk_ranked = sorted(sk_cmds, key=lambda c: float(opp_act_probs[action_to_idx(c)]), reverse=True)
        sw_ranked = sorted(
            sw_cmds,
            key=lambda c: (
                round(float(opp_act_probs[action_to_idx(c)]), 6),
                _HELPER_BOT._switch_score(game, opp_side, int(c[1:]), me_pet, me_pps, me_types),
            ),
            reverse=True,
        )
        chosen = sk_ranked[:max(1, top_k_opp_moves)]
        chosen_sw = sw_ranked[:max(0, top_k_opp_switches)]
        chosen.extend(chosen_sw)

    priors = np.array([max(1e-5, float(opp_act_probs[action_to_idx(c)])) for c in chosen], dtype=np.float64)
    # 若对手换宠概率头给出了显著换宠概率，按相对得分把换宠总质量分配给全部入选换宠位（不再集中给单一替补）
    if chosen_sw and opp_sw_probs is not None and len(opp_sw_probs) >= 2:
        sw_p = float(opp_sw_probs[1])
        sw_idxs = [chosen.index(c) for c in chosen_sw]
        stay_idxs = [i for i in range(len(chosen)) if i not in sw_idxs]
        if (opp_prior_smooth or sw_p > 0.05) and stay_idxs:
            stay_sum = float(priors[stay_idxs].sum())
            if stay_sum > 0:
                target_sw = max(0.01, min(0.70, sw_p)) if opp_prior_smooth else max(0.05, min(0.65, sw_p))
                raw_sw = np.array([float(opp_act_probs[action_to_idx(c)]) for c in chosen_sw], dtype=np.float64)
                if raw_sw.max() - raw_sw.min() < 1e-4:
                    sw_scores = np.array([
                        _HELPER_BOT._switch_score(game, opp_side, int(c[1:]), me_pet, me_pps, me_types)
                        for c in chosen_sw
                    ], dtype=np.float64)
                    sw_scores = sw_scores - sw_scores.max()
                    sw_w = np.exp(sw_scores)
                    sw_w /= max(1e-12, sw_w.sum())
                else:
                    sw_w = np.maximum(1e-5, raw_sw)
                    sw_w /= max(1e-12, sw_w.sum())
                for local_i, g_i in enumerate(stay_idxs):
                    priors[g_i] = priors[g_i] / stay_sum * (1.0 - target_sw)
                for local_i, g_i in enumerate(sw_idxs):
                    priors[g_i] = target_sw * float(sw_w[local_i])
    priors /= max(1e-12, priors.sum())
    return chosen, priors


def solve_simultaneous_game(
    payoff: np.ndarray,
    p_me: np.ndarray,
    p_opp: np.ndarray,
    *,
    solver: str = 'regret',
    iters: int = 25,
    alpha_me: float = 0.05,
    alpha_opp: float = 0.50,
    prior_bonus: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """同时行动收益矩阵求解。

    返回 (x_strategy, y_strategy, ev_me)，其中 ev_me = payoff @ y_strategy（若提供 prior_bonus 则叠加之）。
    """
    m, n = payoff.shape
    pm = np.asarray(p_me, dtype=np.float64)
    po = np.asarray(p_opp, dtype=np.float64)
    pm = pm / max(1e-12, pm.sum())
    po = po / max(1e-12, po.sum())
    pb = np.asarray(prior_bonus, dtype=np.float64) if prior_bonus is not None else None

    if m == 1:
        ev = payoff @ po if pb is None else (payoff @ po + pb)
        return np.array([1.0], dtype=np.float64), po, ev
    if n == 1:
        ev = payoff[:, 0] if pb is None else (payoff[:, 0] + pb)
        x = np.zeros(m, dtype=np.float64)
        best = int(np.argmax(ev + 1e-4 * pm))
        x[best] = 1.0
        return x, np.array([1.0], dtype=np.float64), ev

    if solver == 'expected':
        ev = payoff @ po if pb is None else (payoff @ po + pb)
        x = np.zeros(m, dtype=np.float64)
        best = int(np.argmax(ev + 0.01 * pm))
        x[best] = 1.0
        return x, po, ev

    # 先验正则化 Regret Matching（25 轮近似混合纳什，以 p_opp 为强锚点防过拟合）
    reg_me = np.zeros(m, dtype=np.float64)
    reg_opp = np.zeros(n, dtype=np.float64)
    sum_x = np.zeros(m, dtype=np.float64)
    sum_y = np.zeros(n, dtype=np.float64)

    for _ in range(max(1, iters)):
        pos_me = np.maximum(0.0, reg_me)
        s_me = float(pos_me.sum())
        raw_x = (pos_me / s_me) if s_me > 1e-12 else pm
        x = (1.0 - alpha_me) * raw_x + alpha_me * pm

        pos_opp = np.maximum(0.0, reg_opp)
        s_opp = float(pos_opp.sum())
        raw_y = (pos_opp / s_opp) if s_opp > 1e-12 else po
        y = (1.0 - alpha_opp) * raw_y + alpha_opp * po

        u_me = payoff @ y if pb is None else (payoff @ y + pb)
        v_me = float(x @ u_me)
        reg_me += u_me - v_me

        # 零和博弈对手收益 = -payoff
        u_opp = -(x @ payoff)
        v_opp = float(y @ u_opp)
        reg_opp += u_opp - v_opp

        sum_x += x
        sum_y += y

    x_avg = sum_x / max(1e-12, sum_x.sum())
    y_avg = sum_y / max(1e-12, sum_y.sum())
    ev_me = payoff @ y_avg if pb is None else (payoff @ y_avg + pb)
    return x_avg, y_avg, ev_me


class SearchAgentV3:
    """V3.4 零泄露同时行动博弈搜索智能体（兼容 V3.2 与 V3.1 权重，默认 depth=1、value_nn_weight=0.0）。"""

    def __init__(
        self,
        model,
        *,
        device: str | torch.device = 'cpu',
        depth: int = 1,
        num_worlds: int = 3,
        top_k_me: int = 5,
        top_k_opp: int | None = None,
        top_k_opp_moves: int = 3,
        top_k_opp_switches: int = 2,
        full_cover_threshold: int = 6,
        forced_switches: int = 2,
        solver: str = 'regret',
        regret_iters: int = 25,
        time_budget_ms: float = 250.0,
        seed: int = 12345,
        value_nn_weight: float = 0.0,
        public_value_weight: float = 0.0,
        public_value_head: torch.nn.Module | None = None,
        public_value_worlds: str = 'all',
        store_leaf_components: bool = False,
        cover_moves: bool = True,
        obs_version: str = 'legacy',
        development: str | None = None,
        policy_prior_weight: float = 0.0,
        smart_switch_candidates: bool = False,
        opp_prior_smooth: bool = False,
        opp_style_adapt: bool = False,
        pp_tactics: bool = False,
        selective_ply2: bool = False,
    ):
        self.model = model
        self.device = torch.device(device)
        self.model.eval()
        self.depth = max(1, min(2, int(depth)))
        self.num_worlds = max(1, int(num_worlds))
        self.top_k_me = max(1, int(top_k_me))
        if development is None:
            development = 'routes' if (self.depth == 1 and not public_value_weight and not value_nn_weight) else 'off'
        if development not in ('off', 'progress', 'forecast', 'routes'):
            raise ValueError(development)
        if development != 'off' and (self.depth != 1 or value_nn_weight):
            raise ValueError('development requires depth=1 and non-privileged leaves')
        self.development = development
        self.cover_moves = cover_moves
        if obs_version not in ('legacy', 'b95', 'b99'):
            raise ValueError(obs_version)
        if obs_version != 'legacy' and value_nn_weight:
            raise ValueError('旧特权价值头仅兼容 legacy 观测')
        self.obs_version = obs_version
        if public_value_worlds not in ('all', 'mid'):
            raise ValueError(f'非法 public_value_worlds: {public_value_worlds!r}，允许 ("all", "mid")')
        self.public_value_worlds = str(public_value_worlds)
        if top_k_opp is not None:
            self.top_k_opp_moves = max(1, int(top_k_opp) - 1)
            self.top_k_opp_switches = max(0, min(1, int(top_k_opp) - self.top_k_opp_moves))
        else:
            self.top_k_opp_moves = max(1, int(top_k_opp_moves))
            self.top_k_opp_switches = max(0, int(top_k_opp_switches))
        self.full_cover_threshold = max(0, int(full_cover_threshold))
        self.forced_switches = max(0, int(forced_switches))
        self.solver = solver
        self.regret_iters = int(regret_iters)
        self.time_budget_ms = float(time_budget_ms)
        self.seed = int(seed)
        if not math.isfinite(float(value_nn_weight)) or not (0.0 <= float(value_nn_weight) <= 1.0):
            raise ValueError(f'非法 value_nn_weight: {value_nn_weight}')
        if not math.isfinite(float(public_value_weight)) or not (0.0 <= float(public_value_weight) <= 1.0):
            raise ValueError(f'非法 public_value_weight: {public_value_weight}')
        self.value_nn_weight = float(value_nn_weight)
        self.public_value_weight = float(public_value_weight)
        if self.value_nn_weight > 0.0 and self.public_value_weight > 0.0:
            raise ValueError('严禁同时启用旧特权 value_nn_weight 与新公开 public_value_weight')
        self.public_value_head = None
        if self.public_value_weight > 0.0:
            pv_head = public_value_head if public_value_head is not None else getattr(model, 'public_value_head', None)
            if pv_head is None:
                raise ValueError('public_value_weight > 0 但未提供有效的 public_value_head，禁止静默退回战术分')
            in_dim = int(getattr(pv_head, 'in_dim', getattr(model, 'hidden_dim', 0)))
            if hasattr(model, 'hidden_dim') and in_dim != int(model.hidden_dim):
                raise ValueError(f'public_value_head 输入维度 {in_dim} 与 model.hidden_dim {model.hidden_dim} 不匹配')
            head_obs_ver = str(getattr(pv_head, 'obs_version', 'legacy'))
            if head_obs_ver != self.obs_version:
                raise ValueError(f'公开价值头观测版本不匹配: head={head_obs_ver} search={self.obs_version}')
            pv_head.eval()
            self.public_value_head = pv_head
        if not math.isfinite(float(policy_prior_weight)) or not (0.0 <= float(policy_prior_weight) <= 0.5):
            raise ValueError(f'非法 policy_prior_weight: {policy_prior_weight}')
        self.policy_prior_weight = float(policy_prior_weight)
        self.smart_switch_candidates = bool(smart_switch_candidates)
        self.opp_prior_smooth = bool(opp_prior_smooth)
        self.opp_style_adapt = bool(opp_style_adapt)
        self.pp_tactics = bool(pp_tactics)
        self.selective_ply2 = bool(selective_ply2)
        self.opp_style_tracker = OpponentStyleTracker()
        self.store_leaf_components = bool(store_leaf_components)
        self.has_opp_head = hasattr(model, 'act_with_opp_preds')
        self.h: torch.Tensor | None = None
        self.last_search_info: dict = {}

    def reset(self) -> None:
        self.h = self.model.init_hidden(1, device=self.device)
        self.opp_style_tracker.reset()
        self.last_search_info = {}

    def _forecast96(self, leaves, side, columns, deadline):
        """Two further turns on the modal reply in the middle world, all rows or none.

        Continuation is deliberately cheap: greedy legal skills facing the most likely
        offensive response. Never supply a real future command or read the live RNG.
        """
        increments = {}
        probes = 0
        for ix in columns:
            state = leaves[ix]
            changes = []
            for depth in (1, 2):
                if state is None or self._is_terminal_leaf(state) or _pending_sides(state):
                    break
                if time.perf_counter() >= deadline:
                    return {}, probes, True
                root = _fast_copy_game_shell(state)
                seed = self.seed + side * 131 + state.turn * 997 + depth * 217
                root.rng = random.Random(seed)
                legal = [_legal_cmds_for(root, s) for s in (0, 1)]
                me = [c for c in legal[side] if c.startswith('m')]
                opp = legal[1-side]
                if not me or not opp:
                    break
                prior = _heuristic_opp_action_probs(root, 1-side, opp)
                reply = max(opp, key=lambda c: prior[action_to_idx(c)])
                before = dev96.pair(root, side)
                base = evaluate_state_v3(root, side, pp_tactics=self.pp_tactics)
                best = None
                for cmd in me:
                    if time.perf_counter() >= deadline:
                        return {}, probes, True
                    child = _fast_copy_game_shell(root)
                    child.rng = random.Random(seed)
                    pair = (reply, cmd) if side else (cmd, reply)
                    _step_sim(child, *pair)
                    probes += 1
                    tactical = evaluate_state_v3(child, side, pp_tactics=self.pp_tactics)
                    gain = (0. if self._is_terminal_leaf(child) else
                            dev96.adjustment(before, dev96.pair(child, side)))
                    # Include near-term danger. Clip single-reply tactical outliers.
                    change = gain + .4 * max(-.10, min(.10, tactical - base))
                    if best is None or change > best[0]:
                        best = (change, child)
                change, state = best
                changes.append(change * (.55 if depth == 1 else .25))
            increments[ix] = max(-.025, min(.025, sum(changes)))
        if time.perf_counter() >= deadline:
            return {}, probes, True
        return increments, probes, False

    def _world_profiles(self) -> list[str | float]:
        base = ['mid', 'high', 'low']
        if self.num_worlds <= 3:
            return base[:self.num_worlds]
        return base + ['rand'] * (self.num_worlds - 3)

    @torch.no_grad()
    def _root_forward(self, game, side: int, tracker: EventTrackerV3 | None, legal_cmds: list[str]):
        if self.h is None:
            self.h = self.model.init_hidden(1, device=self.device)
        pub = extract_public_obs_v3(game, side, tracker, version=self.obs_version)
        mk = legal_mask(legal_cmds or ['wait'])
        obs_t = collate_public_obs_v3([pub], device=self.device)
        mask_t = torch.tensor([mk], dtype=torch.bool, device=self.device)
        if self.has_opp_head:
            _, own_probs_t, opp_sw_t, opp_act_t, next_h = self.model.act_with_opp_preds(
                obs_t, mask_t, self.h, deterministic=True,
            )
            own_probs = own_probs_t[0].cpu().numpy().astype(np.float64)
            opp_sw = opp_sw_t[0].cpu().numpy().astype(np.float64)
            opp_act = opp_act_t[0].cpu().numpy().astype(np.float64)
        else:
            _, _, _, next_h, own_probs_t = self.model.act(
                obs_t, None, mask_t, self.h, deterministic=True,
            )
            own_probs = own_probs_t[0].cpu().numpy().astype(np.float64)
            opp_sw = None
            opp_act = _heuristic_opp_action_probs(game, 1 - side, _legal_cmds_for(game, 1 - side))
        self.h = next_h
        return own_probs, opp_sw, opp_act

    @staticmethod
    def _is_terminal_leaf(sim_g) -> bool:
        if sim_g.outcome is not None:
            return True
        t0, t1 = sim_g.battle.teams
        a0 = sum(1 for m in t0.members if m.hp > 0)
        a1 = sum(1 for m in t1.members if m.hp > 0)
        return (a0 == 0) or (a1 == 0)

    @staticmethod
    def _public_scalar_sig(d: dict | None) -> tuple:
        if not isinstance(d, dict):
            return ()
        items = []
        for k in sorted(d.keys()):
            v = d[k]
            if isinstance(v, (bool, int, float, str)):
                items.append((str(k), v))
        return tuple(items)

    @classmethod
    def _public_leaf_signature(cls, sim_g, side: int, tracker: EventTrackerV3 | None) -> tuple:
        """纯公开、零泄漏、镜像对称的叶子状态去重签名（严禁读取敌方隐藏五维与 rng）。"""
        opp = 1 - side
        auras = getattr(sim_g, 'team_auras', ({}, {}))
        sides_sig = []
        for s in (side, opp):
            t = sim_g.battle.teams[s]
            m_sigs = tuple(
                (
                    int(m.hp),
                    int(m.shield),
                    bool(m.locked),
                    tuple(sorted((str(k), int(v) if isinstance(v, (int, float)) else str(v)) for k, v in (m.ticks or {}).items())),
                    tuple(sorted((str(k), int(v)) for k, v in (m.stages or {}).items())),
                    tuple(int(x) for x in sim_g.pp[s][sl]),
                )
                for sl, m in enumerate(t.members)
            )
            f_mem = sim_g.memory[s][t.active]
            f_loc = f_mem.get('local', {})
            sides_sig.append((
                int(t.active),
                m_sigs,
                cls._public_scalar_sig(auras[s] if s < len(auras) else None),
                cls._public_scalar_sig(f_mem),
                cls._public_scalar_sig(f_loc),
            ))
        w = sim_g.fields.weather
        e = sim_g.fields.environment
        tr_sig = (
            (
                int(tracker.last_own_action[side]),
                int(tracker.last_opp_public_action[side]),
                int(tracker.turns_on_field[side]),
                int(tracker.turns_on_field[opp]),
                int(tracker.same_target_turns[side]),
            )
            if tracker is not None
            else ()
        )
        return (
            int(sim_g.turn),
            str(sim_g.common_field() or ''),
            (str(w.active or ''), int(getattr(w, 'rounds', 0) or 0)),
            (str(e.active or ''), int(getattr(e, 'rounds', 0) or 0)),
            sides_sig[0],
            sides_sig[1],
            tr_sig,
        )

    @torch.no_grad()
    def _score_leaves_batch(
        self,
        leaves: list,
        leaf_trackers: list[EventTrackerV3 | None] | None,
        side: int,
        root_h: torch.Tensor,
        *,
        use_nn_value: bool,
        use_public_value: bool = False,
        world_stride: int | None = None,
    ) -> tuple[np.ndarray, str, dict]:
        """批量评估叶子节点：异常格子记 NaN（绝不悄悄填 0.0）。
        - use_public_value=True: 纯公开路径，绝不调用 extract_privileged_obs_v2 或旧 value_head；
          支持 public_value_worlds='all'（全量）与 'mid'（仅中心世界 w=0 去重推理并平移残差）；
        - use_nn_value=True: 旧特权 Critic 路径（仅向后兼容）；
        - 两者皆 False: 纯战术 evaluate_state_v3（H=0% 零额外开销）。
        """
        out = np.full(len(leaves), np.nan, dtype=np.float64)
        tac_arr = np.full(len(leaves), np.nan, dtype=np.float64)
        v_leaf_arr = np.full(len(leaves), np.nan, dtype=np.float64)
        non_term_indices: list[int] = []
        tac_scores: list[float] = []
        obs_list: list[dict] = []
        priv_list: list[list[float]] = []
        term_cnt = 0
        pending_cnt = 0

        use_mid_pv = bool(use_public_value and self.public_value_worlds == 'mid' and world_stride and world_stride > 0)
        sig_to_obs_idx: dict[tuple, int] = {}
        mid_cell_to_obs_idx: dict[int, int] = {}

        for idx, sim_g in enumerate(leaves):
            if sim_g is None:
                continue
            tac = evaluate_state_v3(sim_g, side, pp_tactics=self.pp_tactics)
            tac_arr[idx] = tac
            if self._is_terminal_leaf(sim_g):
                out[idx] = tac
                term_cnt += 1
            else:
                if _pending_sides(sim_g):
                    pending_cnt += 1
                non_term_indices.append(idx)
                tac_scores.append(tac)
                if use_public_value:
                    if use_mid_pv:
                        if idx < world_stride:
                            tr_i = leaf_trackers[idx] if (leaf_trackers is not None and idx < len(leaf_trackers)) else None
                            sig = self._public_leaf_signature(sim_g, side, tr_i)
                            oi = sig_to_obs_idx.get(sig)
                            if oi is None:
                                oi = len(obs_list)
                                sig_to_obs_idx[sig] = oi
                                obs_list.append(extract_public_obs_v3(sim_g, side, tr_i, version=self.obs_version))
                            mid_cell_to_obs_idx[idx] = oi
                    else:
                        tr_i = leaf_trackers[idx] if (leaf_trackers is not None and idx < len(leaf_trackers)) else None
                        obs_list.append(extract_public_obs_v3(sim_g, side, tr_i, version=self.obs_version))
                elif use_nn_value:
                    tr_i = leaf_trackers[idx] if (leaf_trackers is not None and idx < len(leaf_trackers)) else None
                    obs_list.append(extract_public_obs_v3(sim_g, side, tr_i, version=self.obs_version))
                    priv_list.append(extract_privileged_obs_v2(sim_g, side))

        meta = {
            'fused_calls': 0,
            'nonterm_leaves': len(non_term_indices),
            'terminal_leaves': term_cnt,
            'pending_leaves': pending_cnt,
            'unique_mid_leaves': len(obs_list) if use_mid_pv else len(non_term_indices),
            'unfused_reason': None,
            'tac_arr': tac_arr,
            'v_leaf_arr': v_leaf_arr,
        }

        if not non_term_indices:
            if use_public_value:
                meta['unfused_reason'] = 'all_invalid' if all(g is None for g in leaves) else 'all_terminal'
                return out, 'pub_v_no_nonterm', meta
            meta['unfused_reason'] = 'all_invalid' if all(g is None for g in leaves) else 'all_terminal'
            return out, 'tac', meta

        if use_public_value:
            if self.public_value_head is None:
                raise RuntimeError('public_value_weight > 0 但 public_value_head 为空')
            if use_mid_pv and not obs_list:
                # 中心世界全部为终局或异常时，其他世界退回战术分，不伪造融合
                for local_i, g_idx in enumerate(non_term_indices):
                    out[g_idx] = tac_scores[local_i]
                meta['unfused_reason'] = 'mid_world_no_nonterm'
                return out, 'pub_v_no_nonterm', meta
            obs_b = collate_public_obs_v3(obs_list, device=self.device)
            h_b = root_h.expand(1, len(obs_list), -1).contiguous()
            _, _, feat_b, _ = self.model.evaluate_leaves_batch(obs_b, None, h_b)
            logits_t = self.public_value_head(feat_b)
            if not bool(torch.isfinite(logits_t).all().item()):
                raise RuntimeError('public_value_head 推理输出包含 NaN/Inf，禁止静默回退')
            probs_t = torch.sigmoid(logits_t)
            v_leaf_t = PUBLIC_VALUE_LEAF_SCALE * (2.0 * probs_t - 1.0)
            v_leaf_np = v_leaf_t.cpu().numpy().astype(np.float64)
            if not np.isfinite(v_leaf_np).all():
                raise RuntimeError('V_leaf 包含非有限值，禁止静默回退')
            w = self.public_value_weight
            if use_mid_pv:
                delta_pv: dict[int, float] = {}
                cap = float(PUBLIC_VALUE_LEAF_SCALE)
                for cell, oi in mid_cell_to_obs_idx.items():
                    delta_pv[cell] = float(v_leaf_np[oi]) - float(tac_arr[cell])
                for local_i, g_idx in enumerate(non_term_indices):
                    tac_v = tac_scores[local_i]
                    if g_idx < world_stride:
                        vl = float(v_leaf_np[mid_cell_to_obs_idx[g_idx]])
                        v_leaf_arr[g_idx] = vl
                        out[g_idx] = (1.0 - w) * tac_v + w * vl
                    else:
                        cell = g_idx % world_stride
                        if cell in delta_pv:
                            v_est = max(-cap, min(cap, tac_v + delta_pv[cell]))
                            v_leaf_arr[g_idx] = v_est
                            out[g_idx] = max(-cap, min(cap, (1.0 - w) * tac_v + w * v_est))
                        else:
                            out[g_idx] = tac_v
            else:
                for local_i, g_idx in enumerate(non_term_indices):
                    vl = float(v_leaf_np[local_i])
                    v_leaf_arr[g_idx] = vl
                    out[g_idx] = (1.0 - w) * tac_scores[local_i] + w * vl
            meta['fused_calls'] = 1
            return out, 'pub_v+tac', meta

        if use_nn_value and self.value_nn_weight > 0.0 and obs_list:
            obs_b = collate_public_obs_v3(obs_list, device=self.device)
            priv_b = torch.tensor(priv_list, dtype=torch.float32, device=self.device)
            h_b = root_h.expand(1, len(obs_list), -1).contiguous()
            vals_t, _, _, _ = self.model.evaluate_leaves_batch(obs_b, priv_b, h_b)
            if vals_t is not None:
                nn_vals = np.clip(vals_t.cpu().numpy().astype(np.float64), -0.95, 0.95)
                w = self.value_nn_weight
                for local_i, g_idx in enumerate(non_term_indices):
                    out[g_idx] = w * nn_vals[local_i] + (1.0 - w) * tac_scores[local_i]
                meta['fused_calls'] = 1
                return out, 'nn+tac', meta

        meta['unfused_reason'] = 'weight_zero'
        for local_i, g_idx in enumerate(non_term_indices):
            out[g_idx] = tac_scores[local_i]
        return out, 'tac', meta

    @torch.no_grad()
    def _apply_selective_ply2(
        self,
        game,
        side: int,
        leaves_w0: list,
        a_me: list[str],
        p_me: np.ndarray,
        a_opp: list[str],
        p_opp: np.ndarray,
        own_probs: np.ndarray,
        payoff: np.ndarray,
        x_strat: np.ndarray,
        y_strat: np.ndarray,
        ev_me: np.ndarray,
        *,
        prior_bonus: np.ndarray | None,
        develop: bool,
        reverted: bool,
        deadline: float,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict]:
        """在中心世界对 Top-2 留场技能 + Top-2 主动换宠做纯引擎 2-ply 对称续演（零 NN 前向）。"""
        m, n = len(a_me), len(a_opp)
        info = {'enabled': True, 'used': False, 'aborted': False, 'steps': 0, 'expanded_me': [], 'reason': 'init'}
        triggered, trig_reason = _should_trigger_selective_ply2(game, side, a_me, ev_me)
        info['reason'] = trig_reason
        if not triggered:
            return payoff, x_strat, y_strat, ev_me, info
        if time.perf_counter() + 0.020 >= deadline:
            info['aborted'] = True
            info['reason'] = 'budget_skip'
            return payoff, x_strat, y_strat, ev_me, info

        cond_sw = _cond_switch_probs(own_probs, a_me)
        stay_idxs = [i for i, c in enumerate(a_me) if not c.startswith('s')]
        sw_idxs = [i for i, c in enumerate(a_me) if c.startswith('s')]
        stay_idxs.sort(key=lambda i: (round(float(ev_me[i]), 9), a_me[i]), reverse=True)
        sw_idxs.sort(
            key=lambda i: (round(float(ev_me[i]) + 0.08 * float(cond_sw.get(a_me[i], 0.0)), 9), a_me[i]),
            reverse=True,
        )
        exp_stay = stay_idxs[:2]
        exp_sw = sw_idxs[:2]
        exp_me = exp_stay + exp_sw
        if not exp_me:
            return payoff, x_strat, y_strat, ev_me, info
        info['expanded_me'] = [a_me[i] for i in exp_me]

        opp_idxs = list(range(n))
        opp_idxs.sort(
            key=lambda j: (round(0.5 * float(p_opp[j]) + 0.5 * float(y_strat[j]), 9), a_opp[j]),
            reverse=True,
        )
        exp_opp = opp_idxs[:2]
        if not exp_opp:
            return payoff, x_strat, y_strat, ev_me, info

        root_dev_pair = dev96.pair(game, side) if (develop and not reverted) else None

        def eval_leaf_fn(leaf_g) -> float:
            v = evaluate_state_v3(leaf_g, side, pp_tactics=self.pp_tactics)
            if root_dev_pair is not None and not self._is_terminal_leaf(leaf_g):
                extra = dev96.adjustment(root_dev_pair, dev96.pair(leaf_g, side))
                v = max(-0.92, min(0.92, v + extra))
            return float(v)

        ply2_base_seed = self.seed + side * 131 + game.turn * 7001
        delta_2: dict[tuple[int, int], float] = {}
        steps = 0

        for i in exp_me:
            for j in exp_opp:
                if time.perf_counter() >= deadline:
                    info['aborted'] = True
                    info['steps'] = steps
                    return payoff, x_strat, y_strat, ev_me, info
                leaf1 = leaves_w0[i * n + j]
                if leaf1 is None:
                    info['aborted'] = True
                    info['steps'] = steps
                    return payoff, x_strat, y_strat, ev_me, info
                if self._is_terminal_leaf(leaf1):
                    delta_2[(i, j)] = 0.0
                    continue

                v1_w0 = eval_leaf_fn(leaf1)
                pend1 = _pending_sides(leaf1)
                if pend1:
                    state2 = _fast_copy_game_shell(leaf1)
                    state2.rng = random.Random(ply2_base_seed + (i + 1) * 193 + (j + 1) * 53 + 1)
                    c0 = _best_ply2_replacement(state2, 0, pp_tactics=self.pp_tactics) if 0 in pend1 else 'wait'
                    c1 = _best_ply2_replacement(state2, 1, pp_tactics=self.pp_tactics) if 1 in pend1 else 'wait'
                    try:
                        _step_sim_with_tracker(state2, None, c0, c1)
                        steps += 1
                    except Exception:
                        info['aborted'] = True
                        info['steps'] = steps
                        return payoff, x_strat, y_strat, ev_me, info
                    if self._is_terminal_leaf(state2):
                        delta_2[(i, j)] = max(-0.35, min(0.35, eval_leaf_fn(state2) - v1_w0))
                        continue
                else:
                    state2 = leaf1

                me2_legal = _legal_cmds_for(state2, side)
                opp2_legal = _legal_cmds_for(state2, 1 - side)
                if not me2_legal or not opp2_legal:
                    delta_2[(i, j)] = max(-0.35, min(0.35, eval_leaf_fn(state2) - v1_w0))
                    continue

                me2 = _ply2_own_options(
                    state2, side, me2_legal,
                    is_after_stay=(not a_me[i].startswith('s')),
                    pp_tactics=self.pp_tactics,
                )
                opp2_probs_all = _heuristic_opp_action_probs(state2, 1 - side, opp2_legal)
                opp2_ranked = sorted(
                    opp2_legal,
                    key=lambda c: (round(float(opp2_probs_all[action_to_idx(c)]), 9), c),
                    reverse=True,
                )
                opp2 = opp2_ranked[:2]
                mat2 = np.zeros((len(me2), len(opp2)), dtype=np.float64)

                for ci, cm2 in enumerate(me2):
                    for cj, co2 in enumerate(opp2):
                        if time.perf_counter() >= deadline:
                            info['aborted'] = True
                            info['steps'] = steps
                            return payoff, x_strat, y_strat, ev_me, info
                        child = _fast_copy_game_shell(state2)
                        child.rng = random.Random(
                            ply2_base_seed + (i + 1) * 193 + (j + 1) * 53 + (ci + 1) * 17 + (cj + 1) * 7
                        )
                        c0, c1 = (cm2, co2) if side == 0 else (co2, cm2)
                        try:
                            _step_sim_with_tracker(child, None, c0, c1)
                            mat2[ci, cj] = eval_leaf_fn(child)
                            steps += 1
                        except Exception:
                            info['aborted'] = True
                            info['steps'] = steps
                            return payoff, x_strat, y_strat, ev_me, info

                p_me2 = np.ones(len(me2), dtype=np.float64) / len(me2)
                p_opp2 = np.array([max(1e-6, float(opp2_probs_all[action_to_idx(c)])) for c in opp2], dtype=np.float64)
                p_opp2 /= max(1e-12, float(p_opp2.sum()))
                x2, _, ev2 = solve_simultaneous_game(mat2, p_me2, p_opp2, solver=self.solver, iters=15)
                v2 = float(x2 @ ev2)
                delta_2[(i, j)] = max(-0.35, min(0.35, v2 - v1_w0))

        beta = 0.18
        payoff2 = payoff.copy()
        exp_me_set = set(exp_me)
        exp_opp_set = set(exp_opp)
        exp_opp_stay = [j for j in exp_opp if not a_opp[j].startswith('s')]

        # 1) 已展开格
        for i in exp_me:
            for j in exp_opp:
                payoff2[i, j] = max(-0.98, min(0.98, float(payoff2[i, j]) + beta * delta_2[(i, j)]))

        # 2) 未展开的敌方留场列防伪逃逸（阻尼均值 0.5*beta）
        if exp_opp_stay:
            for i in exp_me:
                avg_d = float(np.mean([delta_2[(i, k)] for k in exp_opp_stay]))
                for j in range(n):
                    if j not in exp_opp_set and not a_opp[j].startswith('s'):
                        payoff2[i, j] = max(-0.98, min(0.98, float(payoff2[i, j]) + 0.5 * beta * avg_d))

        # 3) 未展开己方行负漂移守卫
        for i in range(m):
            if i in exp_me_set:
                continue
            peer_rows = exp_sw if a_me[i].startswith('s') else exp_stay
            if not peer_rows:
                continue
            for j in exp_opp:
                drift = min(0.0, float(np.mean([delta_2[(r, j)] for r in peer_rows])))
                if drift:
                    payoff2[i, j] = max(-0.98, min(0.98, float(payoff2[i, j]) + beta * drift))
            if exp_opp_stay:
                drift_s = min(0.0, float(np.mean([delta_2[(r, k)] for r in peer_rows for k in exp_opp_stay])))
                if drift_s:
                    for j in range(n):
                        if j not in exp_opp_set and not a_opp[j].startswith('s'):
                            payoff2[i, j] = max(-0.98, min(0.98, float(payoff2[i, j]) + 0.5 * beta * drift_s))

        x2_fin, y2_fin, ev2_fin = solve_simultaneous_game(
            payoff2, p_me, p_opp, solver=self.solver, iters=self.regret_iters,
            prior_bonus=prior_bonus,
        )
        old_best = max(range(m), key=lambda i: (round(float(x_strat[i]), 6), float(ev_me[i]), float(p_me[i])))
        new_best = max(range(m), key=lambda i: (round(float(x2_fin[i]), 6), float(ev2_fin[i]), float(p_me[i])))
        if new_best != old_best:
            both_stay = (not a_me[old_best].startswith('s')) and (not a_me[new_best].startswith('s'))
            min_margin = 0.025 if both_stay else 0.005
            if float(ev2_fin[new_best] - ev2_fin[old_best]) < min_margin:
                info['steps'] = steps
                info['reason'] = 'reverted_noise_stay' if both_stay else 'reverted_noise_sw'
                return payoff, x_strat, y_strat, ev_me, info

        info['used'] = True
        info['steps'] = steps
        return payoff2, x2_fin, y2_fin, ev2_fin, info

    @torch.no_grad()
    def _expand_depth2_branch(
        self,
        sim_g,
        sim_tracker: EventTrackerV3 | None,
        side: int,
        h_parent: torch.Tensor,
        *,
        use_nn_value: bool,
        sim_seed_base: int,
    ) -> tuple[float | None, int]:
        """在 1-ply 选中的高价值分支上使用推进后的 sim_tracker 与 h_ply1 执行 1 步展开。"""
        if sim_g is None:
            return None, 0
        if sim_g.outcome is not None:
            return evaluate_state_v3(sim_g, side), 0
        me_legal = _legal_cmds_for(sim_g, side)
        if not me_legal:
            return evaluate_state_v3(sim_g, side), 0

        sim_errs = 0
        if _pending_sides(sim_g) and side not in _pending_sides(sim_g):
            opp_legal = _legal_cmds_for(sim_g, 1 - side)
            if opp_legal:
                opp_p = _heuristic_opp_action_probs(sim_g, 1 - side, opp_legal)
                best_o = opp_legal[int(np.argmax([opp_p[action_to_idx(c)] for c in opp_legal]))]
                s2 = _fast_copy_game_shell(sim_g)
                s2.rng = random.Random(sim_seed_base + 17)
                tr2 = _clone_tracker(sim_tracker)
                c0, c1 = ('wait', best_o) if side == 0 else (best_o, 'wait')
                try:
                    _step_sim_with_tracker(s2, tr2, c0, c1)
                    return evaluate_state_v3(s2, side), 0
                except Exception:
                    return None, 1
            return evaluate_state_v3(sim_g, side), 0

        # 从 ply-1 推进后的公开状态与 sim_tracker 编码，并严格串联 h_ply1
        pub = extract_public_obs_v3(sim_g, side, sim_tracker, version=self.obs_version)
        obs_t = collate_public_obs_v3([pub], device=self.device)
        mk_t = torch.tensor([legal_mask(me_legal)], dtype=torch.bool, device=self.device)
        if self.has_opp_head:
            _, own_p_t, opp_sw_t, opp_act_t, h_ply1 = self.model.act_with_opp_preds(obs_t, mk_t, h_parent, deterministic=True)
            own_p = own_p_t[0].cpu().numpy().astype(np.float64)
            opp_sw = opp_sw_t[0].cpu().numpy().astype(np.float64)
            opp_act = opp_act_t[0].cpu().numpy().astype(np.float64)
        else:
            _, _, _, h_ply1, own_p_t = self.model.act(obs_t, None, mk_t, h_parent, deterministic=True)
            own_p = own_p_t[0].cpu().numpy().astype(np.float64)
            opp_sw = None
            opp_act = _heuristic_opp_action_probs(sim_g, 1 - side, _legal_cmds_for(sim_g, 1 - side))

        a_me, p_me = _select_own_candidates(sim_g, side, me_legal, own_p, top_k_me=3, forced_switches=1, full_cover_threshold=4)
        a_opp, p_opp = _select_opp_candidates(sim_g, 1 - side, opp_act, opp_sw, top_k_opp_moves=2, top_k_opp_switches=1, full_cover_threshold=4)

        leaves = []
        leaf_trackers = []
        for i, cm in enumerate(a_me):
            for j, co in enumerate(a_opp):
                s2 = _fast_copy_game_shell(sim_g)
                s2.rng = random.Random(sim_seed_base + i * 13 + j * 3)
                tr2 = _clone_tracker(sim_tracker) if use_nn_value else None
                c0, c1 = (cm, co) if side == 0 else (co, cm)
                try:
                    _step_sim_with_tracker(s2, tr2, c0, c1)
                    leaves.append(s2)
                    leaf_trackers.append(tr2)
                except Exception:
                    sim_errs += 1
                    leaves.append(None)
                    leaf_trackers.append(None)

        scores, _, _ = self._score_leaves_batch(leaves, leaf_trackers, side, h_ply1, use_nn_value=use_nn_value)
        if np.isnan(scores).all():
            return None, sim_errs
        fallback_val = float(np.nanmin(scores)) - 0.05
        clean_scores = np.where(np.isnan(scores), fallback_val, scores)
        mat2 = clean_scores.reshape(len(a_me), len(a_opp))
        x2, y2, ev2 = solve_simultaneous_game(mat2, p_me, p_opp, solver=self.solver, iters=15)
        return float(x2 @ ev2), sim_errs

    @torch.no_grad()
    def select_action(
        self,
        game,
        side: int,
        tracker: EventTrackerV3 | None,
        legal_cmds: list[str],
        *,
        deterministic: bool = True,
    ) -> int:
        t0 = time.perf_counter()
        if not legal_cmds:
            self.last_search_info = {
                'cmd': 'wait', 'elapsed_ms': 0.0, 'reason': 'no_legal', 'sim_errs': 0,
                'search_root_value': float('nan'),
            }
            return action_to_idx('wait')

        # 统一 GRU 时钟：即使在对手补位或单一合法动作时也先推进隐状态 self.h
        pending = _pending_sides(game)
        if self.opp_style_adapt:
            self.opp_style_tracker.observe(game, side, tracker, is_pending=bool(pending))
        if pending and side not in pending:
            self._root_forward(game, side, tracker, ['wait'])
            self.last_search_info = {
                'cmd': 'wait',
                'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
                'reason': 'opp_pending',
                'sim_errs': 0,
                'search_root_value': float('nan'),
            }
            return action_to_idx('wait')

        own_probs, opp_sw, opp_act = self._root_forward(game, side, tracker, legal_cmds)
        if len(legal_cmds) == 1:
            cmd = legal_cmds[0]
            aid = action_to_idx(cmd)
            lm = legal_mask(legal_cmds)
            probs11 = [1.0 if i == aid else 0.0 for i in range(ACTION_DIM)]
            cand = [{'cmd': cmd, 'action_id': aid, 'ev': 0.0, 'prior': 1.0, 'raw_prior': 1.0, 'weight': 1.0}]
            self.last_search_info = {
                'cmd': cmd,
                'raw_top_cmd': cmd,
                'changed_from_raw': False,
                'active_switch_overtook_stay': False,
                'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
                'reason': 'single_legal',
                'me_action_ids': [aid],
                'me_cmds': [cmd],
                'opp_action_ids': [],
                'opp_cmds': [],
                'legal_mask': lm,
                'searched_mask': list(lm),
                'opp_legal_mask': [False] * ACTION_DIM,
                'opp_searched_mask': [False] * ACTION_DIM,
                'search_policy_probs': probs11,
                'search_root_value': float('nan'),
                'raw_policy_probs': probs11,
                'opp_prior_probs': [0.0] * ACTION_DIM,
                'opp_nash_probs': [0.0] * ACTION_DIM,
                'me_evs': [0.0],
                'payoff_matrix': [],
                'world_payoff_matrices': [],
                'ranked_candidates': cand,
                'candidates': cand,
                'ranked_opp_responses': [],
                'opp_responses': [],
                'sim_errs': 0,
                'invalid_cells': 0,
                'timed_out': False,
                'did_depth2': False,
                'depth2_fallback_to_ply1': False,
                'selective_ply2_enabled': self.selective_ply2,
                'selective_ply2_used': False,
                'selective_ply2_aborted': False,
                'selective_ply2_steps': 0,
                'selective_ply2_expanded_me': [],
            }
            return aid

        a_me, p_me = _select_own_candidates(
            game, side, legal_cmds, own_probs,
            top_k_me=self.top_k_me,
            forced_switches=0 if pending else self.forced_switches,
            full_cover_threshold=self.full_cover_threshold,
            smart_switch_candidates=self.smart_switch_candidates,
            pp_tactics=self.pp_tactics,
            selective_ply2=self.selective_ply2,
        )
        if self.cover_moves and not pending:
            # Append only. Common matrix rows must keep their original RNG streams.
            missing = [c for c in legal_cmds if c.startswith('m') and c not in a_me]
            if missing:
                a_me.extend(missing)
                p_me = np.array([max(1e-6, float(own_probs[action_to_idx(c)])) for c in a_me])
                p_me /= p_me.sum()
        opp_legal = _legal_cmds_for(game, 1 - side)
        a_opp, p_opp = _select_opp_candidates(
            game, 1 - side, opp_act, opp_sw,
            top_k_opp_moves=self.top_k_opp_moves,
            top_k_opp_switches=self.top_k_opp_switches,
            full_cover_threshold=self.full_cover_threshold,
            opp_prior_smooth=self.opp_prior_smooth,
        )
        opp_style_snap = None
        if self.opp_style_adapt and not pending:
            p_opp, opp_style_snap = self.opp_style_tracker.calibrate_opp_priors(game, 1 - side, a_opp, p_opp)
        prior_bonus = None if pending else _compute_stay_prior_bonus(a_me, own_probs, self.policy_prior_weight)

        # 构造零泄露信念世界并执行 1-ply 推演
        profiles = self._world_profiles()
        use_public_value = bool(self.public_value_weight > 0.0)
        use_nn_value = bool((not use_public_value) and self.value_nn_weight > 0.0 and getattr(self.model, 'has_trained_value', False))
        root_h = self.h if self.h is not None else self.model.init_hidden(1, device=self.device)
        m, n = len(a_me), len(a_opp)
        world_mats: list[np.ndarray] = []
        field_hits = set()
        if self.development == 'routes':
            from ai_v3 import routes97
        world_leaves: list[list] = []
        world_trackers: list[list[EventTrackerV3 | None]] = []
        timed_out = False
        sim_errs = 0
        need_trackers = (self.depth >= 2) or use_nn_value or use_public_value

        for w_idx, prof in enumerate(profiles):
            if w_idx > 0 and (time.perf_counter() - t0) * 1000.0 >= self.time_budget_ms:
                timed_out = True
                break
            sim_seed = self.seed + game.turn * 997 + side * 131 + w_idx * 4099
            base_world = build_belief_state(game, side, tracker, world_profile=prof, sim_seed=sim_seed)
            need_trackers_w = (
                (self.depth >= 2)
                or use_nn_value
                or (use_public_value and (self.public_value_worlds == 'all' or w_idx == 0))
            )
            leaves_w = []
            trackers_w = []
            for i, cm in enumerate(a_me):
                for j, co in enumerate(a_opp):
                    sim_g = _fast_copy_game_shell(base_world)
                    sim_g.rng = random.Random(sim_seed + (i + 1) * 37 + (j + 1) * 101)
                    tr_w = _clone_tracker(tracker) if need_trackers_w else None
                    c0, c1 = (cm, co) if side == 0 else (co, cm)
                    try:
                        events = _step_sim_with_tracker(sim_g, tr_w, c0, c1)
                        if self.development == 'routes' and routes97.changes_field_on_hit(
                                events, side, sim_g.common_field()):
                            field_hits.add((w_idx, i*n+j))
                        leaves_w.append(sim_g)
                        trackers_w.append(tr_w)
                    except Exception:
                        sim_errs += 1
                        leaves_w.append(None)
                        trackers_w.append(None)
            world_leaves.append(leaves_w)
            world_trackers.append(trackers_w)

        # 跨全部已采样世界拼成单次批量估值推理（异常格子为 NaN，绝不悄悄填 0.0）
        flat_leaves = [g for lw in world_leaves for g in lw]
        flat_trackers = [tr for tw in world_trackers for tr in tw]
        flat_scores, value_source_str, leaf_meta = self._score_leaves_batch(
            flat_leaves, flat_trackers, side, root_h,
            use_nn_value=use_nn_value,
            use_public_value=use_public_value,
            world_stride=(m * n),
        )
        n_worlds_done = len(world_leaves)
        develop = self.development != 'off' and not pending
        details = []
        projected = np.zeros((m, n), dtype=float) if develop else None
        probes = 0
        route_info = {}
        forecast_aborted = False
        reverted = False
        if develop:
            base_flat = flat_scores.copy()
            start = dev96.pair(game, side)
            board = game.common_field()
            for k, leaf in enumerate(flat_leaves):
                if leaf is None:
                    details.append(None)
                    continue
                end = dev96.pair(leaf, side)
                extra = 0. if self._is_terminal_leaf(leaf) else dev96.adjustment(start, end)
                desc = dev96.describe(start, end, board, leaf.common_field())
                if extra:
                    extra = max(-.92, min(.92, float(flat_scores[k]) + extra)) - flat_scores[k]
                desc['development'] = extra
                details.append(desc)
                flat_scores[k] += extra
            if self.development == 'routes' and not timed_out and not sim_errs:
                gains, route_info, probes, forecast_aborted = routes97.project(
                    self, game, side, world_leaves, a_me, a_opp, p_opp,
                    t0 + self.time_budget_ms / 1000, field_hits,
                    pp_tactics=self.pp_tactics)
                if gains is not None:
                    for ix, gain in enumerate(gains.flat):
                        if gain:
                            gain = min(gain, max(0., .92 - flat_scores[ix]))
                            flat_scores[ix] += gain
                            projected[ix//n % m, ix%n] += gain/n_worlds_done
            if self.development == 'forecast' and not timed_out and not sim_errs:
                # Only change the evaluated response column, not unseen worlds.
                col = int(np.argmax(p_opp))
                indices = [i*n+col for i in range(m)]
                gains, probes, forecast_aborted = self._forecast96(
                    world_leaves[0], side, indices, t0 + self.time_budget_ms / 1000)
                for ix, gain in gains.items():
                    if gain:
                        gain = max(-.92, min(.92, float(flat_scores[ix]) + gain)) - flat_scores[ix]
                    flat_scores[ix] += gain
                    projected[ix//n, ix%n] = gain/n_worlds_done
        t_world_mats: list[list[list[float | None]]] | None = [] if self.store_leaf_components else None
        v_world_mats: list[list[list[float | None]]] | None = [] if self.store_leaf_components else None
        for w_idx in range(n_worlds_done):
            seg = flat_scores[w_idx * m * n : (w_idx + 1) * m * n]
            world_mats.append(seg.reshape(m, n))
            if self.store_leaf_components and t_world_mats is not None and v_world_mats is not None:
                t_seg = leaf_meta['tac_arr'][w_idx * m * n : (w_idx + 1) * m * n].reshape(m, n)
                v_seg = leaf_meta['v_leaf_arr'][w_idx * m * n : (w_idx + 1) * m * n].reshape(m, n)
                t_world_mats.append([[None if np.isnan(x) else float(x) for x in row] for row in t_seg])
                v_world_mats.append([[None if np.isnan(x) else float(x) for x in row] for row in v_seg])

        stacked = np.stack(world_mats, axis=0)  # (W, M, N)
        with np.errstate(all='ignore'):
            payoff_raw = np.nanmean(stacked, axis=0)
        invalid_mask = np.isnan(payoff_raw)
        invalid_cells = int(invalid_mask.sum())
        if invalid_cells > 0:
            root_fallback = float(np.nanmin(payoff_raw)) - 0.05 if not np.isnan(payoff_raw).all() else evaluate_state_v3(game, side, pp_tactics=self.pp_tactics)
            payoff_ply1 = np.where(invalid_mask, root_fallback, payoff_raw)
        else:
            payoff_ply1 = payoff_raw

        # 可选 depth-2 选择性展开：
        # ① 使用 ply-1 推进后的 sim_tracker；② 串联 h_ply1；③ 覆盖全部已完成世界；
        # ⑤ 超时则整层回退到完整 1-ply payoff_ply1，绝不混用半截 2-ply 结果。
        payoff = payoff_ply1.copy()
        did_depth2 = False
        depth2_fallback = False
        if self.depth >= 2 and n_worlds_done > 0 and not timed_out and not pending:
            if (time.perf_counter() - t0) * 1000.0 < self.time_budget_ms * 0.85:
                _, _, ev1 = solve_simultaneous_game(
                    payoff_ply1, p_me, p_opp, solver=self.solver, iters=self.regret_iters,
                    prior_bonus=prior_bonus,
                )
                top_me_idx = list(np.argsort(-ev1)[:min(2, m)])
                top_opp_idx = list(np.argsort(-p_opp)[:min(2, n)])
                d2_updates: dict[tuple[int, int], float] = {}
                d2_aborted = False
                for i in top_me_idx:
                    for j in top_opp_idx:
                        vals_w: list[float] = []
                        for w_idx in range(n_worlds_done):
                            if (time.perf_counter() - t0) * 1000.0 >= self.time_budget_ms:
                                timed_out = True
                                d2_aborted = True
                                break
                            g_branch = world_leaves[w_idx][i * n + j]
                            tr_branch = world_trackers[w_idx][i * n + j]
                            v2, e2 = self._expand_depth2_branch(
                                g_branch, tr_branch, side, root_h,
                                use_nn_value=use_nn_value,
                                sim_seed_base=self.seed + game.turn * 7001 + w_idx * 313 + i * 53 + j * 17,
                            )
                            sim_errs += e2
                            if v2 is not None and math.isfinite(v2):
                                vals_w.append(v2)
                        if d2_aborted:
                            break
                        if vals_w:
                            d2_updates[(i, j)] = float(np.mean(vals_w))
                    if d2_aborted:
                        break
                if d2_aborted:
                    depth2_fallback = True
                    payoff = payoff_ply1.copy()
                else:
                    did_depth2 = bool(d2_updates)
                    for (i, j), v2_mean in d2_updates.items():
                        payoff[i, j] = 0.45 * payoff_ply1[i, j] + 0.55 * v2_mean
            else:
                timed_out = True
                depth2_fallback = True
        elif self.depth >= 2 and timed_out and not pending:
            depth2_fallback = True

        x_strat, y_strat, ev_me = solve_simultaneous_game(
            payoff, p_me, p_opp, solver=self.solver, iters=self.regret_iters,
            prior_bonus=prior_bonus,
        )

        def best_index(strategy, values):
            return max(range(m), key=lambda i: (round(float(strategy[i]), 6), float(values[i]), float(p_me[i])))

        # A speculative re-ranking smaller than the utility of one recovered slot
        # cannot justify a new top pick. Restore the whole solution, including labels.
        if develop and not sim_errs and not invalid_cells:
            base_worlds = base_flat.reshape(n_worlds_done, m, n)
            base_matrix = base_worlds.mean(axis=0)
            bx, by, bev = solve_simultaneous_game(
                base_matrix, p_me, p_opp, solver=self.solver, iters=self.regret_iters,
                prior_bonus=prior_bonus,
            )
            preferred = best_index(x_strat, ev_me)
            previous = best_index(bx, bev)
            margin = ev_me[preferred] - ev_me[previous]
            if (preferred != previous and route_info.get('reason') == 'evaluated'
                    and projected.any() and deterministic):
                route_info['single_margin'] = float(margin)
                rm_payoff = payoff if prior_bonus is None else (payoff + prior_bonus[:, None])
                margin = routes97.robust_margin(rm_payoff, preferred, previous, by, y_strat)
                route_info['paired_margin'] = margin
            if preferred != previous and margin < .007:
                reverted = True
                payoff, world_mats = base_matrix, base_worlds
                x_strat, y_strat, ev_me = bx, by, bev

        sp2_info = {
            'enabled': self.selective_ply2,
            'used': False,
            'aborted': False,
            'steps': 0,
            'expanded_me': [],
            'reason': 'disabled' if not self.selective_ply2 else 'skipped',
        }
        if (
            self.selective_ply2
            and self.depth == 1
            and not pending
            and n_worlds_done > 0
            and not timed_out
            and not sim_errs
            and m >= 2
        ):
            payoff, x_strat, y_strat, ev_me, sp2_info = self._apply_selective_ply2(
                game,
                side,
                world_leaves[0],
                a_me,
                p_me,
                a_opp,
                p_opp,
                own_probs,
                payoff,
                x_strat,
                y_strat,
                ev_me,
                prior_bonus=prior_bonus,
                develop=develop,
                reverted=reverted,
                deadline=t0 + self.time_budget_ms / 1000.0,
            )

        if deterministic:
            best_i = best_index(x_strat, ev_me)
        else:
            best_i = int(np.random.default_rng(self.seed + game.turn * 19 + side).choice(m, p=x_strat / x_strat.sum()))

        chosen_cmd = a_me[best_i]
        raw_top_cmd = max(legal_cmds, key=lambda c: float(own_probs[action_to_idx(c)]))
        stay_evs = [float(ev_me[i]) for i, c in enumerate(a_me) if not c.startswith('s')]
        sw_evs = [float(ev_me[i]) for i, c in enumerate(a_me) if c.startswith('s')]
        overtook = (
            (not pending)
            and chosen_cmd.startswith('s')
            and (not raw_top_cmd.startswith('s'))
            and bool(stay_evs)
            and bool(sw_evs)
        )

        # 严格按原始动作 ID 1-to-1 对齐导出（绝不打乱行列索引）
        me_action_ids = [action_to_idx(c) for c in a_me]
        opp_action_ids = [action_to_idx(c) for c in a_opp]
        lm = legal_mask(legal_cmds)
        opp_lm = legal_mask(opp_legal or ['wait'])
        searched_mask = [False] * ACTION_DIM
        opp_searched_mask = [False] * ACTION_DIM
        search_policy_probs = [0.0] * ACTION_DIM
        opp_prior_probs = [0.0] * ACTION_DIM
        opp_nash_probs = [0.0] * ACTION_DIM
        for i, aid in enumerate(me_action_ids):
            searched_mask[aid] = True
            search_policy_probs[aid] = float(x_strat[i])
        for j, aid in enumerate(opp_action_ids):
            opp_searched_mask[aid] = True
            opp_prior_probs[aid] = float(p_opp[j])
            opp_nash_probs[aid] = float(y_strat[j])

        # 合法掩码归一化后的原始策略概率
        raw_policy_probs = [float(own_probs[k]) if lm[k] else 0.0 for k in range(ACTION_DIM)]
        raw_sum = sum(raw_policy_probs)
        if raw_sum > 0:
            raw_policy_probs = [v / raw_sum for v in raw_policy_probs]

        if route_info.get('reason') == 'simulation_error':
            sim_errs += 1
        diagnostics = {}
        if develop:
            for i, cmd in enumerate(a_me):
                row = {}
                for w in range(n_worlds_done):
                    for j in range(n):
                        desc = details[w*m*n+i*n+j]
                        if desc is not None:
                            for key, value in desc.items():
                                row[key] = row.get(key, 0.) + float(y_strat[j])*value/n_worlds_done
                row['forecast'] = float(projected[i] @ y_strat)
                diagnostics[cmd] = {key: round(value, 6) for key, value in row.items()}

        ranked_candidates = [
            {
                'cmd': a_me[i],
                'action_id': me_action_ids[i],
                'ev': round(float(ev_me[i]), 4),
                'prior': round(float(p_me[i]), 4),
                'raw_prior': round(float(own_probs[me_action_ids[i]]), 4),
                'weight': round(float(x_strat[i]), 4),
            }
            for i in range(m)
        ]
        ranked_candidates.sort(key=lambda d: (d['weight'], d['ev']), reverse=True)

        ranked_opp = [
            {
                'cmd': a_opp[j],
                'action_id': opp_action_ids[j],
                'prior': round(float(p_opp[j]), 4),
                'weight': round(float(y_strat[j]), 4),
            }
            for j in range(n)
        ]
        ranked_opp.sort(key=lambda d: d['prior'], reverse=True)

        # 未舍入完整精度收益矩阵（NaN 替换为 None 供 JSON 安全序列化）
        payoff_list = [[float(v) for v in row] for row in payoff]
        world_payoff_list = [
            [[None if np.isnan(v) else float(v) for v in row] for row in wm]
            for wm in world_mats
        ]

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        wall_over_budget = bool(elapsed_ms > self.time_budget_ms)
        self.last_search_info = {
            'cmd': chosen_cmd,
            'development_mode': self.development,
            'development_reverted': reverted,
            'milestones': dev96.milestones(game, side) if develop else [],
            'action_outcomes': diagnostics,
            **({'route_info': route_info} if self.development == 'routes' else {}),
            'forecast_probes': probes,
            'forecast_aborted': forecast_aborted,
            'action_id': action_to_idx(chosen_cmd),
            'raw_top_cmd': raw_top_cmd,
            'changed_from_raw': chosen_cmd != raw_top_cmd,
            'active_switch_overtook_stay': overtook,
            'worlds_done': n_worlds_done,
            'did_depth2': did_depth2,
            'depth2_fallback_to_ply1': depth2_fallback,
            'selective_ply2_enabled': bool(sp2_info['enabled']),
            'selective_ply2_used': bool(sp2_info['used']),
            'selective_ply2_aborted': bool(sp2_info['aborted']),
            'selective_ply2_steps': int(sp2_info['steps']),
            'selective_ply2_expanded_me': list(sp2_info['expanded_me']),
            'selective_ply2_reason': str(sp2_info.get('reason', '')),
            'timed_out': timed_out,
            'budget_aborted': bool(timed_out),
            'wall_over_budget': wall_over_budget,
            'sim_errs': sim_errs,
            'invalid_cells': invalid_cells,
            'solver': self.solver,
            'value_source': (
                (f'{value_source_str}+{self.development}' if use_public_value else ('tac+' + self.development))
                if develop and not reverted else value_source_str
            ),
            'public_value_weight': self.public_value_weight,
            'public_value_worlds': self.public_value_worlds,
            'public_value_fused_calls': int(leaf_meta['fused_calls']) if use_public_value else 0,
            'public_value_nonterm_leaves': int(leaf_meta['nonterm_leaves']),
            'public_value_terminal_leaves': int(leaf_meta['terminal_leaves']),
            'public_value_pending_leaves': int(leaf_meta['pending_leaves']),
            'public_value_unique_mid_leaves': int(leaf_meta.get('unique_mid_leaves', 0)),
            'public_value_unfused_reason': leaf_meta['unfused_reason'],
            'elapsed_ms': round(elapsed_ms, 2),
            # 严格固定原始行列顺序的对齐数据
            'me_action_ids': me_action_ids,
            'me_cmds': list(a_me),
            'opp_action_ids': opp_action_ids,
            'opp_cmds': list(a_opp),
            'legal_mask': lm,
            'searched_mask': searched_mask,
            'opp_legal_mask': opp_lm,
            'opp_searched_mask': opp_searched_mask,
            'search_policy_probs': search_policy_probs,
            'search_root_value': float(x_strat @ ev_me),
            'raw_policy_probs': raw_policy_probs,
            'opp_prior_probs': opp_prior_probs,
            'opp_nash_probs': opp_nash_probs,
            'me_evs': [float(v) for v in ev_me],
            'prior_bonus': ([0.0] * m if prior_bonus is None else [float(v) for v in prior_bonus]),
            'opp_style': opp_style_snap,
            'payoff_matrix': payoff_list,
            'world_payoff_matrices': world_payoff_list,
            't_world_matrices': t_world_mats,
            'v_leaf_world_matrices': v_world_mats,
            # 仅用于人类展示的排序视图（不得用于拼回矩阵）
            'ranked_candidates': ranked_candidates,
            'candidates': ranked_candidates,
            'ranked_opp_responses': ranked_opp,
            'opp_responses': ranked_opp,
        }
        return action_to_idx(chosen_cmd)
