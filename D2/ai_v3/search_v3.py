"""V3.3 零泄露同时行动博弈搜索器（1–2 步前瞻 + 信念采样 + 先验正则化后悔匹配）。"""
from copy import deepcopy
from dataclasses import replace
import math
import random
import time

import numpy as np
import torch

from affinity import relation as type_relation
from ai_v2.obs_v2 import ACTIONS, action_to_idx, extract_privileged_obs_v2, legal_mask
from ai_v3.bots_v3 import SwitchPressBot
from ai_v3.env_v3 import compute_team_resource_value
from ai_v3.model_v3 import collate_public_obs_v3
from ai_v3.obs_v3 import EventTrackerV3, _max_skill_eff, extract_public_obs_v3, read_realtime_mechanisms
from ai_v3.skill_meta_v3 import is_clear_boost_skill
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
    - 敌方 6 宠仅保留公开物种/血脉/技能/装备/守护兽，五维从 panel_infer_v3 区间按 world_profile 采样。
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
        # 仅保留公开信息（HP 最大值仍从 battle.teams[opp].members[slot].maximum 保留），清空隐藏 EV
        new_opp_spec.append(replace(
            pet,
            attack=atk,
            defense=df,
            magic=ma,
            resist=md,
            speed=spd,
            ev=(0, 0, 0, 0, 0, 0),
        ))

    if side == 0:
        trial.spec = (game.spec[0], tuple(new_opp_spec))
    else:
        trial.spec = (tuple(new_opp_spec), game.spec[1])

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
    """在克隆信念世界上推进 1 步（支持常规行动阶段与阵亡补位阶段）。"""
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
    return game.step_fast(cmd0, cmd1)


def _boost_threat(stages: dict, hp_ratio: float) -> float:
    """对存活前排正物攻/魔攻强化施加凸威胁惩罚（+3..+6 推队核权重陡升）。"""
    if hp_ratio <= 0.0:
        return 0.0
    atk_s = max(0, int(stages.get('物攻', 0) or 0))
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


def evaluate_state_v3(sim_game, side: int) -> float:
    """评估信念世界状态（严格零泄露）：
    - 终局返回精确胜负（附微小回合偏好，让快斩杀优于慢斩杀）；
    - 非终局返回 [-0.92, +0.92] 的综合战术势能值。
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
    score += _boost_threat(f_own.stages, own_hp_r) - _boost_threat(f_opp.stages, opp_hp_r)

    # 4) 前排异常控场差
    score += _status_penalty(f_opp) - _status_penalty(f_own)

    # 5) 护盾与静态免控/保护收益（不奖励重复刷已有免控）
    sh_diff = (max(0, f_own.shield) - max(0, f_opp.shield)) / 1000.0
    score += max(-0.04, min(0.04, 0.04 * sh_diff))
    m_own = read_realtime_mechanisms(sim_game, side, t_own.active, 0)
    m_opp = read_realtime_mechanisms(sim_game, opp, t_opp.active, 0)
    score += 0.018 * (float(m_own['is_immune_now']) - float(m_opp['is_immune_now']))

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


def _select_own_candidates(
    game,
    side: int,
    legal_cmds: list[str],
    own_probs: np.ndarray,
    *,
    top_k_me: int = 5,
    forced_switches: int = 2,
) -> tuple[list[str], np.ndarray]:
    """裁剪己方候选动作：阵亡补位全量评估；常规回合 Top-3 合法动作 + 强制补入 Top-2 合法主动换宠。"""
    if not legal_cmds:
        return ['wait'], np.array([1.0], dtype=np.float64)

    pending = _pending_sides(game)
    if pending:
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
        sw_ranked = sorted(
            sw_cmds,
            key=lambda c: (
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
    top_k_opp: int = 4,
) -> tuple[list[str], np.ndarray]:
    """裁剪对手候选动作：Top-3 合法留场招式 + Top-1 合法换宠（严禁只取 argmax）。"""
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
        chosen = ranked[:max(1, top_k_opp)]
        priors = np.ones(len(chosen), dtype=np.float64) / len(chosen)
        return chosen, priors

    sk_cmds = [c for c in opp_legal if c.startswith('m') or c == 'wait']
    sw_cmds = [c for c in opp_legal if c.startswith('s')]

    sk_ranked = sorted(sk_cmds, key=lambda c: float(opp_act_probs[action_to_idx(c)]), reverse=True)
    sw_ranked = sorted(
        sw_cmds,
        key=lambda c: (
            round(float(opp_act_probs[action_to_idx(c)]), 6),
            _HELPER_BOT._switch_score(game, opp_side, int(c[1:]), me_pet, me_pps, me_types),
        ),
        reverse=True,
    )

    k_sk = max(1, top_k_opp - (1 if sw_ranked else 0))
    chosen = sk_ranked[:k_sk]
    if sw_ranked:
        chosen.append(sw_ranked[0])
    if len(chosen) < top_k_opp:
        for c in sk_ranked[k_sk:]:
            if len(chosen) >= top_k_opp:
                break
            chosen.append(c)

    priors = np.array([max(1e-5, float(opp_act_probs[action_to_idx(c)])) for c in chosen], dtype=np.float64)
    # 若对手换宠概率头给出了显著换宠概率，确保 Top-1 换宠位不被淹没
    if sw_ranked and opp_sw_probs is not None and len(opp_sw_probs) >= 2:
        sw_p = float(opp_sw_probs[1])
        sw_idx = chosen.index(sw_ranked[0])
        if sw_p > 0.05 and len(chosen) > 1:
            stay_mask = np.ones(len(chosen), dtype=bool)
            stay_mask[sw_idx] = False
            stay_sum = float(priors[stay_mask].sum())
            if stay_sum > 0:
                target_sw = max(0.05, min(0.65, sw_p))
                priors[stay_mask] = priors[stay_mask] / stay_sum * (1.0 - target_sw)
                priors[sw_idx] = target_sw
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
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """同时行动收益矩阵求解。

    返回 (x_strategy, y_strategy, ev_me)，其中 ev_me = payoff @ y_strategy。
    """
    m, n = payoff.shape
    pm = np.asarray(p_me, dtype=np.float64)
    po = np.asarray(p_opp, dtype=np.float64)
    pm = pm / max(1e-12, pm.sum())
    po = po / max(1e-12, po.sum())

    if m == 1:
        ev = payoff @ po
        return np.array([1.0], dtype=np.float64), po, ev
    if n == 1:
        ev = payoff[:, 0]
        x = np.zeros(m, dtype=np.float64)
        best = int(np.argmax(ev + 1e-4 * pm))
        x[best] = 1.0
        return x, np.array([1.0], dtype=np.float64), ev

    if solver == 'expected':
        ev = payoff @ po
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

        u_me = payoff @ y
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
    ev_me = payoff @ y_avg
    return x_avg, y_avg, ev_me


class SearchAgentV3:
    """V3.3 推理期同时行动博弈搜索智能体（兼容 V3.2 与 V3.1 权重）。"""

    def __init__(
        self,
        model,
        *,
        device: str | torch.device = 'cpu',
        depth: int = 1,
        num_worlds: int = 3,
        top_k_me: int = 5,
        top_k_opp: int = 4,
        forced_switches: int = 2,
        solver: str = 'regret',
        regret_iters: int = 25,
        time_budget_ms: float = 250.0,
        seed: int = 12345,
        value_nn_weight: float = 0.65,
    ):
        self.model = model
        self.device = torch.device(device)
        self.model.eval()
        self.depth = max(1, min(2, int(depth)))
        self.num_worlds = max(1, int(num_worlds))
        self.top_k_me = max(1, int(top_k_me))
        self.top_k_opp = max(1, int(top_k_opp))
        self.forced_switches = max(0, int(forced_switches))
        self.solver = solver
        self.regret_iters = int(regret_iters)
        self.time_budget_ms = float(time_budget_ms)
        self.seed = int(seed)
        self.value_nn_weight = float(value_nn_weight)
        self.has_opp_head = hasattr(model, 'act_with_opp_preds')
        self.h: torch.Tensor | None = None
        self.last_search_info: dict = {}

    def reset(self) -> None:
        self.h = self.model.init_hidden(1, device=self.device)
        self.last_search_info = {}

    def _world_profiles(self) -> list[str | float]:
        base = ['mid', 'high', 'low']
        if self.num_worlds <= 3:
            return base[:self.num_worlds]
        return base + ['rand'] * (self.num_worlds - 3)

    @torch.no_grad()
    def _root_forward(self, game, side: int, tracker: EventTrackerV3 | None, legal_cmds: list[str]):
        if self.h is None:
            self.h = self.model.init_hidden(1, device=self.device)
        pub = extract_public_obs_v3(game, side, tracker)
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

    @torch.no_grad()
    def _score_leaves_batch(
        self,
        leaves: list,
        side: int,
        tracker: EventTrackerV3 | None,
        root_h: torch.Tensor,
        *,
        use_nn_value: bool,
    ) -> np.ndarray:
        """批量评估叶子节点：终局精确值，非终局支持战术势能与训练过的 value_head 批量融合。"""
        out = np.zeros(len(leaves), dtype=np.float64)
        non_term_indices: list[int] = []
        tac_scores: list[float] = []
        obs_list: list[dict] = []
        priv_list: list[list[float]] = []

        for idx, sim_g in enumerate(leaves):
            if sim_g is None:
                out[idx] = 0.0
                continue
            tac = evaluate_state_v3(sim_g, side)
            if sim_g.outcome is not None:
                out[idx] = tac
            else:
                non_term_indices.append(idx)
                tac_scores.append(tac)
                if use_nn_value:
                    obs_list.append(extract_public_obs_v3(sim_g, side, tracker))
                    priv_list.append(extract_privileged_obs_v2(sim_g, side))

        if not non_term_indices:
            return out

        if use_nn_value and obs_list:
            obs_b = collate_public_obs_v3(obs_list, device=self.device)
            priv_b = torch.tensor(priv_list, dtype=torch.float32, device=self.device)
            h_b = root_h.expand(1, len(obs_list), -1).contiguous()
            vals_t, _, _, _ = self.model.evaluate_leaves_batch(obs_b, priv_b, h_b)
            if vals_t is not None:
                nn_vals = np.clip(vals_t.cpu().numpy().astype(np.float64), -0.95, 0.95)
                w = self.value_nn_weight
                for local_i, g_idx in enumerate(non_term_indices):
                    out[g_idx] = w * nn_vals[local_i] + (1.0 - w) * tac_scores[local_i]
                return out

        for local_i, g_idx in enumerate(non_term_indices):
            out[g_idx] = tac_scores[local_i]
        return out

    @torch.no_grad()
    def _expand_depth2_branch(
        self,
        sim_g,
        side: int,
        tracker: EventTrackerV3 | None,
        h_parent: torch.Tensor,
        *,
        use_nn_value: bool,
        sim_seed_base: int,
    ) -> float:
        """在 1-ply 选中的高价值分支上再执行 1 步轻量选择性展开。"""
        if sim_g is None or sim_g.outcome is not None:
            return 0.0 if sim_g is None else evaluate_state_v3(sim_g, side)
        me_legal = _legal_cmds_for(sim_g, side)
        if not me_legal:
            return evaluate_state_v3(sim_g, side)
        if _pending_sides(sim_g) and side not in _pending_sides(sim_g):
            # 对手阵亡补位：直接取对手最优补位估算
            opp_legal = _legal_cmds_for(sim_g, 1 - side)
            if opp_legal:
                opp_p = _heuristic_opp_action_probs(sim_g, 1 - side, opp_legal)
                best_o = opp_legal[int(np.argmax([opp_p[action_to_idx(c)] for c in opp_legal]))]
                s2 = _fast_copy_game_shell(sim_g)
                s2.rng = random.Random(sim_seed_base + 17)
                c0, c1 = ('wait', best_o) if side == 0 else (best_o, 'wait')
                _step_sim(s2, c0, c1)
                return evaluate_state_v3(s2, side)
            return evaluate_state_v3(sim_g, side)

        pub = extract_public_obs_v3(sim_g, side, tracker)
        obs_t = collate_public_obs_v3([pub], device=self.device)
        mk_t = torch.tensor([legal_mask(me_legal)], dtype=torch.bool, device=self.device)
        if self.has_opp_head:
            _, own_p_t, opp_sw_t, opp_act_t, _ = self.model.act_with_opp_preds(obs_t, mk_t, h_parent, deterministic=True)
            own_p = own_p_t[0].cpu().numpy().astype(np.float64)
            opp_sw = opp_sw_t[0].cpu().numpy().astype(np.float64)
            opp_act = opp_act_t[0].cpu().numpy().astype(np.float64)
        else:
            _, _, _, _, own_p_t = self.model.act(obs_t, None, mk_t, h_parent, deterministic=True)
            own_p = own_p_t[0].cpu().numpy().astype(np.float64)
            opp_sw = None
            opp_act = _heuristic_opp_action_probs(sim_g, 1 - side, _legal_cmds_for(sim_g, 1 - side))

        a_me, p_me = _select_own_candidates(sim_g, side, me_legal, own_p, top_k_me=3, forced_switches=1)
        a_opp, p_opp = _select_opp_candidates(sim_g, 1 - side, opp_act, opp_sw, top_k_opp=2)

        leaves = []
        for i, cm in enumerate(a_me):
            for j, co in enumerate(a_opp):
                s2 = _fast_copy_game_shell(sim_g)
                s2.rng = random.Random(sim_seed_base + i * 13 + j * 3)
                c0, c1 = (cm, co) if side == 0 else (co, cm)
                try:
                    _step_sim(s2, c0, c1)
                    leaves.append(s2)
                except Exception:
                    leaves.append(None)

        scores = self._score_leaves_batch(leaves, side, tracker, h_parent, use_nn_value=use_nn_value)
        mat2 = scores.reshape(len(a_me), len(a_opp))
        x2, y2, ev2 = solve_simultaneous_game(mat2, p_me, p_opp, solver=self.solver, iters=15)
        return float(x2 @ ev2)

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
            self.last_search_info = {'cmd': 'wait', 'elapsed_ms': 0.0, 'reason': 'no_legal'}
            return action_to_idx('wait')

        # 单一合法动作（或阵亡补位阶段己方无需选择）零开销直出
        pending = _pending_sides(game)
        if pending and side not in pending:
            self.last_search_info = {'cmd': 'wait', 'elapsed_ms': 0.0, 'reason': 'opp_pending'}
            return action_to_idx('wait')

        own_probs, opp_sw, opp_act = self._root_forward(game, side, tracker, legal_cmds)
        if len(legal_cmds) == 1:
            cmd = legal_cmds[0]
            self.last_search_info = {
                'cmd': cmd,
                'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
                'reason': 'single_legal',
                'candidates': [{'cmd': cmd, 'ev': 0.0, 'prior': 1.0, 'weight': 1.0}],
            }
            return action_to_idx(cmd)

        a_me, p_me = _select_own_candidates(
            game, side, legal_cmds, own_probs,
            top_k_me=self.top_k_me,
            forced_switches=0 if pending else self.forced_switches,
        )
        a_opp, p_opp = _select_opp_candidates(
            game, 1 - side, opp_act, opp_sw,
            top_k_opp=self.top_k_opp,
        )

        # 构造零泄露信念世界并执行 1-ply 推演
        profiles = self._world_profiles()
        use_nn_value = bool(getattr(self.model, 'has_trained_value', False))
        root_h = self.h if self.h is not None else self.model.init_hidden(1, device=self.device)
        m, n = len(a_me), len(a_opp)
        world_mats: list[np.ndarray] = []
        world_leaves: list[list] = []
        timed_out = False

        for w_idx, prof in enumerate(profiles):
            if w_idx > 0 and (time.perf_counter() - t0) * 1000.0 >= self.time_budget_ms:
                timed_out = True
                break
            sim_seed = self.seed + game.turn * 997 + side * 131 + w_idx * 4099
            base_world = build_belief_state(game, side, tracker, world_profile=prof, sim_seed=sim_seed)
            leaves_w = []
            for i, cm in enumerate(a_me):
                for j, co in enumerate(a_opp):
                    sim_g = _fast_copy_game_shell(base_world)
                    sim_g.rng = random.Random(sim_seed + (i + 1) * 37 + (j + 1) * 101)
                    c0, c1 = (cm, co) if side == 0 else (co, cm)
                    try:
                        _step_sim(sim_g, c0, c1)
                        leaves_w.append(sim_g)
                    except Exception:
                        leaves_w.append(None)
            world_leaves.append(leaves_w)

        # 跨全部已采样世界拼成单次批量估值推理
        flat_leaves = [g for lw in world_leaves for g in lw]
        flat_scores = self._score_leaves_batch(flat_leaves, side, tracker, root_h, use_nn_value=use_nn_value)
        n_worlds_done = len(world_leaves)
        for w_idx in range(n_worlds_done):
            seg = flat_scores[w_idx * m * n : (w_idx + 1) * m * n]
            world_mats.append(seg.reshape(m, n))
        payoff = np.mean(world_mats, axis=0) if world_mats else np.zeros((m, n), dtype=np.float64)

        # 可选 depth-2 选择性展开（对 1-ply 排名前 2x2 高价值分支再走 1 步，受 time_budget_ms 保护）
        did_depth2 = False
        if self.depth >= 2 and n_worlds_done > 0 and not timed_out and not pending:
            if (time.perf_counter() - t0) * 1000.0 < self.time_budget_ms * 0.85:
                did_depth2 = True
                _, _, ev1 = solve_simultaneous_game(payoff, p_me, p_opp, solver=self.solver, iters=self.regret_iters)
                top_me_idx = list(np.argsort(-ev1)[:min(2, m)])
                top_opp_idx = list(np.argsort(-p_opp)[:min(2, n)])
                mid_leaves = world_leaves[0]
                for i in top_me_idx:
                    for j in top_opp_idx:
                        if (time.perf_counter() - t0) * 1000.0 >= self.time_budget_ms:
                            timed_out = True
                            break
                        g_branch = mid_leaves[i * n + j]
                        v2 = self._expand_depth2_branch(
                            g_branch, side, tracker, root_h,
                            use_nn_value=use_nn_value,
                            sim_seed_base=self.seed + game.turn * 7001 + i * 53 + j * 17,
                        )
                        payoff[i, j] = 0.45 * payoff[i, j] + 0.55 * v2
                    if timed_out:
                        break

        x_strat, y_strat, ev_me = solve_simultaneous_game(
            payoff, p_me, p_opp, solver=self.solver, iters=self.regret_iters,
        )

        if deterministic:
            # 确定性模式按混合策略权重主序、期望收益次序选出最佳动作
            best_i = max(range(m), key=lambda i: (round(float(x_strat[i]), 6), float(ev_me[i]), float(p_me[i])))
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

        candidates_info = [
            {
                'cmd': a_me[i],
                'ev': round(float(ev_me[i]), 4),
                'prior': round(float(p_me[i]), 4),
                'raw_prior': round(float(own_probs[action_to_idx(a_me[i])]), 4),
                'weight': round(float(x_strat[i]), 4),
            }
            for i in range(m)
        ]
        candidates_info.sort(key=lambda d: (d['weight'], d['ev']), reverse=True)

        opp_info = [
            {
                'cmd': a_opp[j],
                'prior': round(float(p_opp[j]), 4),
                'weight': round(float(y_strat[j]), 4),
            }
            for j in range(n)
        ]
        opp_info.sort(key=lambda d: d['prior'], reverse=True)

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.last_search_info = {
            'cmd': chosen_cmd,
            'raw_top_cmd': raw_top_cmd,
            'changed_from_raw': chosen_cmd != raw_top_cmd,
            'active_switch_overtook_stay': overtook,
            'worlds_done': n_worlds_done,
            'did_depth2': did_depth2,
            'timed_out': timed_out,
            'solver': self.solver,
            'value_source': 'nn+tac' if use_nn_value else 'tac',
            'elapsed_ms': round(elapsed_ms, 2),
            'candidates': candidates_info,
            'opp_responses': opp_info,
            'payoff_matrix': payoff.round(4).tolist(),
        }
        return action_to_idx(chosen_cmd)
