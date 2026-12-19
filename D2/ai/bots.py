"""基准对手（RandomBot 与基于公开信息的 HeuristicBot）。"""
import random

import rules215 as fx
from ai.obs import action_to_idx

_GUARD_SIDS = frozenset({3810, 3811, 2647, 2646, 3634, 3910, 3673, 3675, 3438})


class RandomBot:
    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)

    def select_action(self, game, side: int, legal_cmds: list[str]) -> int:
        return action_to_idx(self.rng.choice(legal_cmds))


class HeuristicBot:
    """只读取公开可见状态的战术规则 Bot，用作训练期基准标尺与陪练。"""

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)

    def select_action(self, game, side: int, legal_cmds: list[str]) -> int:
        if len(legal_cmds) == 1:
            return action_to_idx(legal_cmds[0])

        opp = 1 - side
        own_team = game.battle.teams[side]
        opp_team = game.battle.teams[opp]
        own_front = own_team.front
        opp_front = opp_team.front
        own_pet = game.spec[side][own_team.active]
        loc = game.memory[side][own_team.active].get('local', {})
        field = game.common_field()

        # 1. 阵亡补位阶段：只看血量健康度与属性克制
        if all(c.startswith('s') for c in legal_cmds):
            best_cmd = legal_cmds[0]
            best_score = -1e9
            for c in legal_cmds:
                slot = int(c[1])
                m = own_team.members[slot]
                p = game.spec[side][slot]
                hp_r = m.hp / max(1, m.maximum)
                best_mult = max(
                    float(fx.skill_affinity(m, opp_front, sk, field, commit=False).multiplier)
                    for sk in p.skills[:4]
                )
                score = hp_r * 2.0 + best_mult + self.rng.uniform(0, 0.05)
                if score > best_score:
                    best_score = score
                    best_cmd = c
            return action_to_idx(best_cmd)

        # 2. 常规回合：评估每个合法技能
        moves = [c for c in legal_cmds if c.startswith('m')]
        swaps = [c for c in legal_cmds if c.startswith('s')]
        hp_r = own_front.hp / max(1, own_front.maximum)
        has_immune = loc.get('immune', -1) >= game.turn or own_front.rates('免控')
        need_heal_or_guard = (hp_r < 0.45 or bool(own_front.ticks)) and not has_immune

        best_cmd = moves[0] if moves else legal_cmds[0]
        best_score = -1e9
        for c in moves:
            idx = int(c[1])
            sk = own_pet.skills[idx]
            if sk.sid in _GUARD_SIDS:
                score = 120.0 if need_heal_or_guard else (15.0 if not has_immune else -10.0)
            elif sk.power <= 0:
                score = 55.0 if hp_r < 0.7 else 30.0
            else:
                mult = float(fx.skill_affinity(own_front, opp_front, sk, field, commit=False).multiplier)
                stab = 1.25 if sk.element in own_front.types else 1.0
                score = sk.power * mult * stab + sk.priority * 2.5
                if opp_front.hp < opp_front.maximum * 0.25:
                    score += sk.priority * 5.0
            score += self.rng.uniform(0, 2.0)
            if score > best_score:
                best_score = score
                best_cmd = c

        # 3. 若当前被严重克制或残血无回复且有健康替补，偶发战术换宠
        if swaps and hp_r < 0.35 and best_score < 60.0 and self.rng.random() < 0.4:
            healthy = [c for c in swaps if own_team.members[int(c[1])].hp > own_team.members[int(c[1])].maximum * 0.5]
            if healthy:
                return action_to_idx(self.rng.choice(healthy))

        return action_to_idx(best_cmd)
