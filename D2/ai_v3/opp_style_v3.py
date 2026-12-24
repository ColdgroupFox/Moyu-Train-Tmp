"""Batch 102 零泄漏局内对手风格自适应跟踪器（O(1) 纯公开事件统计）。"""
from __future__ import annotations

import math

import numpy as np

from ai_v3.skill_meta_v3 import get_skill_semantic

SW_PRIOR_ALPHA = 0.6
SW_PRIOR_BETA = 9.4  # 先验换宠率 0.06，等效伪计数 10.0
SW_LOG_ODDS_MIN = -0.8
SW_LOG_ODDS_MAX = 1.0

CAT_PRIOR = {
    'offense': 0.50,
    'setup_dev': 0.25,
    'control_field': 0.25,
}
CAT_PSEUDO = 6.0
CAT_MULT_MIN = 0.75
CAT_MULT_MAX = 1.35


def classify_public_skill(skill) -> str:
    """仅基于静态公开技能元数据做互斥三分：直伤 / 强化发育 / 防控异常改天。"""
    if skill is None:
        return 'control_field'
    power = int(getattr(skill, 'power', 0) or 0)
    sid = int(getattr(skill, 'sid', 0) or 0)
    sem = get_skill_semantic(sid, skill)
    if power > 0 or (len(sem) > 5 and sem[5] > 0.5):
        return 'offense'
    has_setup = (len(sem) > 11 and sem[11] > 0.5) or (len(sem) > 16 and sem[16] > 0.5)
    has_ctrl = (len(sem) > 8 and sem[8] > 0.5) or (len(sem) > 14 and sem[14] > 0.5)
    if has_setup and not has_ctrl:
        return 'setup_dev'
    return 'control_field'


class OpponentStyleTracker:
    """每局内仅根据公开动作与静态技能语义做有界贝叶斯风格校准。"""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.opp_free_turns = 0
        self.opp_active_switches = 0
        self.cat_counts = {
            'offense': 0,
            'setup_dev': 0,
            'control_field': 0,
        }
        self._last_seen_turn = -1
        self._prev_opp_active: int | None = None
        self._prev_opp_had_bench: bool | None = None

    def observe_public_action(
        self,
        turn: int,
        opp_action: int,
        *,
        opp_skill_cat: str | None = None,
        had_bench: bool = True,
    ) -> bool:
        """按 turn 去重记录一次公开的对手动作。补位回合 turn 不推进，会自动跳过。"""
        t = int(turn)
        if t <= self._last_seen_turn:
            return False
        self._last_seen_turn = t
        act = int(opp_action)
        if 4 <= act <= 9:
            if had_bench:
                self.opp_free_turns += 1
                self.opp_active_switches += 1
        elif 0 <= act <= 3:
            if had_bench:
                self.opp_free_turns += 1
            if opp_skill_cat in self.cat_counts:
                self.cat_counts[opp_skill_cat] += 1
        return True

    def observe(self, game, side: int, tracker, *, is_pending: bool = False) -> None:
        """从公开 game 与 EventTrackerV3 状态推进一次风格观测（严格零泄露）。"""
        opp_side = 1 - side
        opp_team = game.battle.teams[opp_side]
        cur_turn = int(game.turn)
        if tracker is not None:
            if self._last_seen_turn < 0 and cur_turn == 0:
                self._last_seen_turn = 0
            elif cur_turn > self._last_seen_turn:
                act = int(tracker.last_opp_public_action[side])
                actor_slot = self._prev_opp_active if self._prev_opp_active is not None else opp_team.active
                had_bench = (
                    self._prev_opp_had_bench
                    if self._prev_opp_had_bench is not None
                    else bool(opp_team.bench())
                )
                cat = None
                if 0 <= act <= 3 and 0 <= actor_slot < len(game.spec[opp_side]):
                    opp_pet = game.spec[opp_side][actor_slot]
                    if act < len(opp_pet.skills):
                        cat = classify_public_skill(opp_pet.skills[act])
                self.observe_public_action(
                    cur_turn,
                    act,
                    opp_skill_cat=cat,
                    had_bench=had_bench,
                )
        if not is_pending:
            self._prev_opp_active = int(opp_team.active)
            self._prev_opp_had_bench = bool(opp_team.bench())

    def switch_log_odds_shift(self) -> float:
        """Beta 共轭换宠率相对先验的对数赔率偏移，限幅 [-0.8, +1.0]。"""
        if self.opp_free_turns <= 0:
            return 0.0
        p0 = SW_PRIOR_ALPHA / (SW_PRIOR_ALPHA + SW_PRIOR_BETA)
        p_post = (SW_PRIOR_ALPHA + self.opp_active_switches) / (
            SW_PRIOR_ALPHA + SW_PRIOR_BETA + self.opp_free_turns
        )
        delta = math.log(p_post / (1.0 - p_post)) - math.log(p0 / (1.0 - p0))
        return max(SW_LOG_ODDS_MIN, min(SW_LOG_ODDS_MAX, delta))

    def category_multipliers(self) -> dict[str, float]:
        """留场三类动作的有界乘子（前 3 回合近零收缩，单类限幅 [0.75, 1.35]）。"""
        n_stay = sum(self.cat_counts.values())
        if n_stay <= 0:
            return {'offense': 1.0, 'setup_dev': 1.0, 'control_field': 1.0}
        shrink = (n_stay / (n_stay + 6.0)) * min(1.0, (n_stay / 3.0) ** 2)
        out: dict[str, float] = {}
        for cat, prior in CAT_PRIOR.items():
            post = (CAT_PSEUDO * prior + self.cat_counts[cat]) / (CAT_PSEUDO + n_stay)
            ratio = post / prior
            mult = 1.0 + shrink * (ratio - 1.0)
            out[cat] = max(CAT_MULT_MIN, min(CAT_MULT_MAX, mult))
        return out

    def snapshot(self) -> dict:
        return {
            'opp_free_turns': int(self.opp_free_turns),
            'opp_active_switches': int(self.opp_active_switches),
            'cat_counts': dict(self.cat_counts),
            'sw_log_odds_shift': round(self.switch_log_odds_shift(), 6),
            'cat_multipliers': {k: round(v, 6) for k, v in self.category_multipliers().items()},
            'last_seen_turn': int(self._last_seen_turn),
        }

    def calibrate_opp_priors(
        self,
        game,
        opp_side: int,
        a_opp: list[str],
        p_opp: np.ndarray,
    ) -> tuple[np.ndarray, dict]:
        """对 _select_opp_candidates 输出的对手先验 p_opp 施加有界贝叶斯风格校准。"""
        p = np.asarray(p_opp, dtype=np.float64).copy()
        if len(a_opp) <= 1:
            return p, self.snapshot()

        sw_idxs = [i for i, c in enumerate(a_opp) if c.startswith('s')]
        stay_idxs = [i for i, c in enumerate(a_opp) if not c.startswith('s')]

        delta_sw = self.switch_log_odds_shift()
        if sw_idxs and stay_idxs and abs(delta_sw) > 1e-12:
            sw_sum = float(p[sw_idxs].sum())
            stay_sum = float(p[stay_idxs].sum())
            if sw_sum > 0.0 and stay_sum > 0.0:
                q_sw = min(1.0 - 1e-4, max(1e-4, sw_sum))
                logit_new = math.log(q_sw / (1.0 - q_sw)) + delta_sw
                q_sw_new = 1.0 / (1.0 + math.exp(-logit_new))
                p[sw_idxs] = p[sw_idxs] * (q_sw_new / sw_sum)
                p[stay_idxs] = p[stay_idxs] * ((1.0 - q_sw_new) / stay_sum)

        mults = self.category_multipliers()
        move_idxs = [i for i in stay_idxs if a_opp[i].startswith('m') and len(a_opp[i]) == 2 and a_opp[i][1].isdigit()]
        if len(move_idxs) >= 2 and any(abs(v - 1.0) > 1e-12 for v in mults.values()):
            stay_target = float(p[stay_idxs].sum())
            if stay_target > 0.0:
                opp_team = game.battle.teams[opp_side]
                opp_pet = game.spec[opp_side][opp_team.active]
                for i in move_idxs:
                    ki = int(a_opp[i][1])
                    if ki < len(opp_pet.skills):
                        cat = classify_public_skill(opp_pet.skills[ki])
                        p[i] *= mults[cat]
                cur_stay = float(p[stay_idxs].sum())
                if cur_stay > 0.0:
                    p[stay_idxs] = p[stay_idxs] * (stay_target / cur_stay)

        total = float(p.sum())
        if total > 0.0:
            p /= total
        else:
            p = np.ones(len(a_opp), dtype=np.float64) / len(a_opp)
        return p, self.snapshot()
