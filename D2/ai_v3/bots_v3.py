"""V3.2 轻量专项对手：SwitchPressBot（高频主动换宠压制、保高费核心、优势位强打输出）。"""
import random

from ai_v2.obs_v2 import action_to_idx
from ai_v3.obs_v3 import _max_skill_eff
from ai_v3.skill_meta_v3 import get_skill_semantic, is_clear_boost_skill, is_guard_skill


class SwitchPressBot:
    """零隐藏信息泄露的战术换宠压制对手（无 3 回合换宠冷却）。

    规则：
    - 仅读取公开属性、当前 HP/PP、费用、强化与技能语义；
    - 属性劣势（敌方对我最大克制 >= 2.0 或己方对敌 <= 0.5）或高费保核（cost >= 3 且 HP < 45%）时，
      优先切入健康且能克制对手的替补宠；
    - 留场时优先打高克制威力输出或清强打断。
    """

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)

    def _switch_score(self, game, side: int, slot: int, opp_pet, opp_pps, opp_types: tuple[str, ...]) -> float:
        team = game.battle.teams[side]
        m = team.members[slot]
        p = game.spec[side][slot]
        pps = game.pp[side][slot]
        hp_r = max(0.0, m.hp) / max(1, m.maximum)
        own_types = tuple(p.types[:2]) if p.types else ()
        own_eff = _max_skill_eff(p, pps, opp_types) * 4.0
        opp_eff = _max_skill_eff(opp_pet, opp_pps, own_types) * 4.0
        cost = int(getattr(p, 'cost', 0) or 0) or 1
        return hp_r * 2.2 + own_eff * 1.4 - opp_eff * 1.5 + (cost / 4.0) * 0.25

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
        opp_pet = game.spec[opp][opp_team.active]
        own_pps = game.pp[side][own_team.active]
        opp_pps = game.pp[opp][opp_team.active]
        own_types = tuple(own_pet.types[:2]) if own_pet.types else ()
        opp_types = tuple(opp_pet.types[:2]) if opp_pet.types else ()

        skill_cmds = [c for c in legal_cmds if c.startswith('m')]
        switch_cmds = [c for c in legal_cmds if c.startswith('s')]

        # 阵亡补位或仅剩换宠
        if not skill_cmds and switch_cmds:
            best_c = max(switch_cmds, key=lambda c: self._switch_score(game, side, int(c[1:]), opp_pet, opp_pps, opp_types))
            return action_to_idx(best_c)

        own_hp_r = max(0.0, own_front.hp) / max(1, own_front.maximum)
        own_cost = int(getattr(own_pet, 'cost', 0) or 0) or 1
        own_best_eff = _max_skill_eff(own_pet, own_pps, opp_types) * 4.0
        opp_best_eff = _max_skill_eff(opp_pet, opp_pps, own_types) * 4.0
        cur_score = self._switch_score(game, side, own_team.active, opp_pet, opp_pps, opp_types)

        if switch_cmds:
            best_sw = max(switch_cmds, key=lambda c: self._switch_score(game, side, int(c[1:]), opp_pet, opp_pps, opp_types))
            sw_slot = int(best_sw[1:])
            sw_hp_r = max(0.0, own_team.members[sw_slot].hp) / max(1, own_team.members[sw_slot].maximum)
            sw_score = self._switch_score(game, side, sw_slot, opp_pet, opp_pps, opp_types)
            disadvantaged = (opp_best_eff >= 2.0 and own_best_eff < 2.0) or (own_best_eff <= 0.5 and own_best_eff > 0.0)
            save_core = (own_cost >= 3 and own_hp_r < 0.45 and sw_hp_r >= 0.55)
            if sw_hp_r >= 0.40 and (save_core or (disadvantaged and sw_score > cur_score + 0.5) or sw_score > cur_score + 1.8):
                return action_to_idx(best_sw)

        # 留场：若敌方强强化 >= +3 优先清强，否则打最高克制威力技
        opp_pos_max = max((v for v in opp_front.stages.values() if v > 0), default=0)
        best_cmd = skill_cmds[0]
        best_val = -1e9
        for c in skill_cmds:
            k = int(c[1:])
            if k >= len(own_pet.skills):
                continue
            sk = own_pet.skills[k]
            pw = int(getattr(sk, 'power', 0) or 0)
            val = 0.0
            if pw > 0:
                if getattr(sk, 'fixed_formula', False):
                    rel = 1.0
                else:
                    from affinity import relation as type_relation
                    try:
                        rel = float(type_relation(getattr(sk, 'element', None) or '普通', opp_types))
                    except Exception:
                        rel = 1.0
                val = (pw / 100.0) * rel * 3.0 + (0.2 if getattr(sk, 'priority', 8) >= 11 else 0.0)
            elif opp_pos_max >= 3 and is_clear_boost_skill(int(sk.sid)):
                val = 5.0
            else:
                val = 0.6 + self.rng.uniform(0.0, 0.25)
            if val > best_val:
                best_val = val
                best_cmd = c
        return action_to_idx(best_cmd)


class RotationBotV3(SwitchPressBot):
    """纯通用零泄漏高频轮转对手（清强联防 + PP 枯竭轮转 + 防控/回复穿插），零单宠硬编码。"""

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
        opp_pet = game.spec[opp][opp_team.active]
        own_pps = game.pp[side][own_team.active]
        opp_pps = game.pp[opp][opp_team.active]
        own_types = tuple(own_pet.types[:2]) if own_pet.types else ()
        opp_types = tuple(opp_pet.types[:2]) if opp_pet.types else ()

        skill_cmds = [c for c in legal_cmds if c.startswith('m')]
        switch_cmds = [c for c in legal_cmds if c.startswith('s')]

        if not skill_cmds and switch_cmds:
            best_c = max(switch_cmds, key=lambda c: self._switch_score(game, side, int(c[1:]), opp_pet, opp_pps, opp_types))
            return action_to_idx(best_c)

        own_hp_r = max(0.0, own_front.hp) / max(1, own_front.maximum)
        opp_hp_r = max(0.0, opp_front.hp) / max(1, opp_front.maximum)
        opp_off_boost = max(
            int(opp_front.stages.get('攻击', 0) or 0),
            int(opp_front.stages.get('魔攻', 0) or 0),
        )
        front_pp_sum = sum(max(0, int(x)) for x in own_pps[:4])
        front_has_pwr = any(
            int(own_pps[k]) > 0 and int(getattr(sk, 'power', 0) or 0) > 0
            for k, sk in enumerate(own_pet.skills)
            if k < len(own_pps)
        )
        front_has_clear = any(
            int(own_pps[k]) > 0 and is_clear_boost_skill(int(sk.sid))
            for k, sk in enumerate(own_pet.skills)
            if k < len(own_pps)
        )

        if switch_cmds:
            healthy_sw = [
                c for c in switch_cmds
                if (
                    max(0.0, own_team.members[int(c[1:])].hp) / max(1, own_team.members[int(c[1:])].maximum) >= 0.45
                    and sum(max(0, int(x)) for x in game.pp[side][int(c[1:])][:4]) > 0
                )
            ]
            # 1) 清强联防轮转：敌方高强化 >= +3，前排无清强，后排有健康清强位
            if opp_off_boost >= 3 and (not front_has_clear) and healthy_sw:
                clear_sw = [
                    c for c in healthy_sw
                    if any(
                        int(game.pp[side][int(c[1:])][k]) > 0 and is_clear_boost_skill(int(sk.sid))
                        for k, sk in enumerate(game.spec[side][int(c[1:])].skills)
                        if k < len(game.pp[side][int(c[1:])])
                    )
                ]
                if clear_sw:
                    best_c = max(clear_sw, key=lambda c: self._switch_score(game, side, int(c[1:]), opp_pet, opp_pps, opp_types))
                    return action_to_idx(best_c)

            # 2) 前排 PP 枯竭轮转：前排总 PP <= 2，或可用威力技全空且对手血线仍健康
            if (front_pp_sum <= 2 or ((not front_has_pwr) and opp_hp_r > 0.40)) and healthy_sw:
                best_c = max(healthy_sw, key=lambda c: self._switch_score(game, side, int(c[1:]), opp_pet, opp_pps, opp_types))
                return action_to_idx(best_c)

        # 3) 留场：高强化清强 / 中低血适度穿插防控回复 / 继承 SwitchPressBot 基础出招
        if skill_cmds and opp_off_boost >= 3 and front_has_clear:
            clear_cmds = [c for c in skill_cmds if is_clear_boost_skill(int(own_pet.skills[int(c[1:])].sid))]
            if clear_cmds:
                return action_to_idx(clear_cmds[0])

        if skill_cmds and own_hp_r <= 0.55 and not own_front.ticks and self.rng.random() < 0.35:
            def_cmds = []
            for c in skill_cmds:
                k = int(c[1:])
                if k < len(own_pet.skills):
                    sk = own_pet.skills[k]
                    sem = get_skill_semantic(int(sk.sid), sk)
                    if is_guard_skill(int(sk.sid)) or (len(sem) > 16 and sem[16] > 0.5):
                        def_cmds.append(c)
            if def_cmds:
                return action_to_idx(self.rng.choice(def_cmds))

        return super().select_action(game, side, legal_cmds)
