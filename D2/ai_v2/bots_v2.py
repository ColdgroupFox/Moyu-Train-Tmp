"""多宠通用基准对手（零隐藏信息泄露：RandomBotV2 与 HeuristicBotV2）。"""
import random

import affinity
import pets
import rules215 as fx
from ai_v2.obs_v2 import action_to_idx

_DEF_KEYWORDS = ('净化', '防控', '免疫', '免控', '免负', '护盾', '限伤', '减伤', '闪避', '守护', '屏障', '隐匿', '锁强')
_HEAL_KEYWORDS = ('回复', '回血', '治愈', '再生', '汲取', '甘露', '甘霖', '生息', '复苏', '回精力', '恢复', '吸取')
_BUFF_KEYWORDS = ('强化', '提升', '觉醒', '祝福', '鼓舞', '凝神', '蓄力', '剑舞', '冥想', '龙威', '魔攻+', '攻击+', '物攻+', '速度+')
_DISRUPT_KEYWORDS = ('删', '恐', '睡', '冻', '乱', '麻', '惑', '驱逐', '诅咒', '剧毒', '中毒', '烧伤', '寄生', '限制换')


def _own_skill_tip(pet_name: str, skill_name: str) -> str:
    """读取己方宠物自己的公开技能说明文本（绝不读取敌方信息）。"""
    pl = pets.get_plugin(pet_name)
    if pl is None:
        return ''
    tips = getattr(pl, 'skill_tips', None) or {}
    return str(tips.get(skill_name, ''))


def _is_effective_threat(opp_types: tuple[str, ...], own_types: tuple[str, ...]) -> float:
    """仅基于对手当前公开属性估算对己方的最坏属性克制倍率。"""
    if not opp_types or not own_types:
        return 1.0
    worst = 0.0
    for ot in opp_types:
        try:
            m = float(affinity.calculate(ot, own_types).multiplier)
        except Exception:
            m = 1.0
        if m > worst:
            worst = m
    return worst


class RandomBotV2:
    """全合法动作均匀随机基线。"""

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)

    def select_action(self, game, side: int, legal_cmds: list[str]) -> int:
        if not legal_cmds:
            return action_to_idx('wait')
        return action_to_idx(self.rng.choice(legal_cmds))


class HeuristicBotV2:
    """仅读取己方全队公开状态与敌方前台公开属性/HP/强化的通用多宠规则陪练。

    严格不读取：
    - 敌方未登场替补的身份/血量/属性；
    - 敌方未暴露技能槽或真实 PP/基础面板；
    - 敌方任何内部 local 标志。
    """

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)
        self._last_switch_turn: dict[int, int] = {}

    def _score_switch_target(self, game, side: int, slot: int, opp_types: tuple[str, ...], opp_front, field: str) -> float:
        team = game.battle.teams[side]
        m = team.members[slot]
        p = game.spec[side][slot]
        hp_r = max(0.0, m.hp) / max(1, m.maximum)
        pps = game.pp[side][slot]
        pp_sum = sum(max(0, pps[i]) for i in range(min(len(pps), len(p.skills))))
        pp_max = sum(max(1, s.pp) for s in p.skills) or 1
        pp_r = pp_sum / pp_max
        cost = int(getattr(p, 'cost', 0) or 0) or 1

        best_off = 1.0
        for i, sk in enumerate(p.skills[:4]):
            if sk.power > 0 and i < len(pps) and pps[i] > 0:
                try:
                    mult = float(fx.skill_affinity(m, opp_front, sk, field, commit=False).multiplier)
                except Exception:
                    mult = 1.0
                if mult > best_off:
                    best_off = mult
        worst_in = _is_effective_threat(opp_types, tuple(p.types))
        return hp_r * 2.6 + best_off * 1.4 - worst_in * 1.15 + pp_r * 0.6 + (cost / 5.0) * 0.3

    def select_action(self, game, side: int, legal_cmds: list[str]) -> int:
        if not legal_cmds:
            return action_to_idx('wait')
        if len(legal_cmds) == 1:
            return action_to_idx(legal_cmds[0])

        opp = 1 - side
        own_team = game.battle.teams[side]
        opp_team = game.battle.teams[opp]
        own_front = own_team.front
        opp_front = opp_team.front
        own_pet = game.spec[side][own_team.active]
        own_pps = game.pp[side][own_team.active]
        opp_types = tuple(opp_front.types)
        own_loc = game.memory[side][own_team.active].get('local', {})
        field = game.common_field()

        # 1. 阵亡补位阶段
        if all(c.startswith('s') for c in legal_cmds):
            best_cmd = legal_cmds[0]
            best_score = -1e9
            for c in legal_cmds:
                slot = int(c[1])
                sc = self._score_switch_target(game, side, slot, opp_types, opp_front, field)
                sc += self.rng.uniform(0.0, 0.08)
                if sc > best_score:
                    best_score = sc
                    best_cmd = c
            return action_to_idx(best_cmd)

        moves = [c for c in legal_cmds if c.startswith('m')]
        swaps = [c for c in legal_cmds if c.startswith('s')]
        hp_r = max(0.0, own_front.hp) / max(1, own_front.maximum)
        opp_hp_r = max(0.0, opp_front.hp) / max(1, opp_front.maximum)
        has_status = bool(own_front.ticks)
        has_immune = (own_loc.get('immune', -1) >= game.turn) or bool(own_front.rates('免控'))
        pos_stage_sum = sum(v for v in own_front.stages.values() if v > 0)
        off_stage_phys = own_front.stages.get('攻击', 0)
        off_stage_mag = own_front.stages.get('魔攻', 0)
        worst_in = _is_effective_threat(opp_types, tuple(own_front.types))

        # 2. 评估所有合法技能
        best_cmd = moves[0] if moves else legal_cmds[0]
        best_score = -1e9
        best_off_mult = 0.0
        has_power_move = False

        for c in moves:
            idx = int(c[1])
            sk = own_pet.skills[idx]
            cur_pp = own_pps[idx] if idx < len(own_pps) else 0
            pp_r = cur_pp / max(1, sk.pp)
            sname = sk.name or ''
            tip = _own_skill_tip(own_pet.name, sname)
            text = sname + ' ' + tip
            is_def = any(k in text for k in _DEF_KEYWORDS)
            is_heal = any(k in text for k in _HEAL_KEYWORDS)
            is_buff = any(k in text for k in _BUFF_KEYWORDS)
            is_disrupt = any(k in text for k in _DISRUPT_KEYWORDS)

            if sk.power > 0:
                has_power_move = True
                try:
                    mult = float(fx.skill_affinity(own_front, opp_front, sk, field, commit=False).multiplier)
                except Exception:
                    mult = 1.0
                if mult > best_off_mult:
                    best_off_mult = mult
                stab = 1.25 if sk.element in own_front.types else 1.0
                if sk.magic:
                    stat_w = max(0.65, own_pet.magic / max(1, max(own_pet.attack, own_pet.magic)))
                    stage_mult = 1.0 + max(-0.4, min(0.9, off_stage_mag * 0.16))
                else:
                    stat_w = max(0.65, own_pet.attack / max(1, max(own_pet.attack, own_pet.magic)))
                    stage_mult = 1.0 + max(-0.4, min(0.9, off_stage_phys * 0.16))
                score = sk.power * mult * stab * stat_w * stage_mult
                score += sk.priority * 3.5
                if is_heal and hp_r < 0.70:
                    score += 32.0 * (1.0 - hp_r)
                if is_def and not has_immune:
                    score += 24.0
                if is_disrupt and opp_hp_r > 0.30:
                    score += 14.0
                # 残血收割或己方危血时优先高先手威力技
                if opp_hp_r <= 0.32:
                    score += sk.priority * 10.0 + (30.0 if mult >= 1.0 else 0.0)
                elif hp_r <= 0.25:
                    score += sk.priority * 6.0
                if cur_pp == 1 and opp_hp_r > 0.35:
                    score -= 6.0
                elif pp_r < 0.25:
                    score -= 2.5
                if sk.sure:
                    score += 8.0
                if opp_front.shield > 0 and sk.pierce:
                    score += 20.0
            else:
                # 通用变化技打分（结合己方公开技能说明与当前自身公开状态）
                if is_def and (has_status or not has_immune):
                    score = 165.0 if has_status else (145.0 if hp_r > 0.30 else 115.0)
                elif is_heal and hp_r < 0.65:
                    score = 160.0 * (1.0 - hp_r) + 55.0
                elif is_buff and pos_stage_sum < 4 and hp_r > 0.45:
                    score = 115.0 - pos_stage_sum * 12.0
                elif not sk.targets_enemy:
                    score = 115.0 if (not has_immune and hp_r > 0.35) else 35.0
                elif is_disrupt:
                    score = 88.0 if (opp_hp_r > 0.30 and not has_status) else 30.0
                else:
                    score = 55.0 if (opp_hp_r > 0.35 and not has_status) else 20.0
                if has_immune and hp_r > 0.72 and pos_stage_sum >= 3:
                    score -= 50.0
                if opp_hp_r <= 0.20 and not is_def:
                    score -= 40.0
                score += sk.priority * 2.5
                if cur_pp <= 1:
                    score -= 8.0

            score += self.rng.uniform(0.0, 2.5)
            if score > best_score:
                best_score = score
                best_cmd = c

        # 3. 战术克制避险换宠（避免同回合连续无意义对换）
        last_sw = self._last_switch_turn.get(side, -10)
        if swaps and (game.turn - last_sw >= 3):
            bad_matchup = (
                (not has_power_move)
                or (best_off_mult <= 0.5 and worst_in >= 2.0 and not has_immune)
                or (hp_r < 0.28 and worst_in >= 2.0 and best_score < 110.0)
            )
            if bad_matchup:
                cur_val = self._score_switch_target(game, side, own_team.active, opp_types, opp_front, field)
                best_sw = None
                best_sw_val = cur_val + 1.25
                for c in swaps:
                    slot = int(c[1])
                    if own_team.members[slot].hp <= own_team.members[slot].maximum * 0.50:
                        continue
                    sv = self._score_switch_target(game, side, slot, opp_types, opp_front, field)
                    if sv > best_sw_val:
                        best_sw_val = sv
                        best_sw = c
                if best_sw is not None:
                    self._last_switch_turn[side] = game.turn
                    return action_to_idx(best_sw)

        return action_to_idx(best_cmd)
