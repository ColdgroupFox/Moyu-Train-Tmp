"""Batch 102a 专项验收单测：默认零回归、零泄漏扰动、16 局面镜像对称、解耦换宠防死锁、风格收敛与平滑 opp_sw。"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import patch

import numpy as np
import torch

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

from ai_v2.obs_v2 import ACTION_DIM, action_to_idx
from ai_v3 import eval_search_v3 as es3
from ai_v3 import search_v3 as s3
from ai_v3 import tactics95 as t95
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import build_model_v3, load_actor_bundle_v3
from ai_v3.opp_style_v3 import (
    CAT_MULT_MAX,
    CAT_MULT_MIN,
    SW_LOG_ODDS_MAX,
    SW_LOG_ODDS_MIN,
    OpponentStyleTracker,
)
from ai_v3.skill_meta_v3 import is_clear_boost_skill


def _load_test_model():
    torch.set_num_threads(1)
    if t95.RUN_G.is_file():
        return load_actor_bundle_v3(str(t95.RUN_G), device='cpu')
    torch.manual_seed(102)
    m = build_model_v3('v3_2')
    m.eval()
    return m


def _make_agent(model, seed: int, side: int, *, b102_on: bool = False, **overrides):
    kwargs = dict(
        device='cpu',
        depth=1,
        num_worlds=3,
        top_k_me=5,
        top_k_opp_moves=3,
        top_k_opp_switches=2,
        solver='regret',
        time_budget_ms=1000.0,
        seed=seed + 777 - side * 131,
        cover_moves=True,
        development='routes',
        obs_version='legacy',
    )
    if b102_on:
        kwargs.update(
            policy_prior_weight=0.025,
            smart_switch_candidates=True,
            opp_prior_smooth=True,
            opp_style_adapt=True,
        )
    else:
        kwargs.update(
            policy_prior_weight=0.0,
            smart_switch_candidates=False,
            opp_prior_smooth=False,
            opp_style_adapt=False,
        )
    kwargs.update(overrides)
    ag = s3.SearchAgentV3(model, **kwargs)
    ag.reset()
    return ag


class TestBatch102(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = _load_test_model()
        cls.pool, cls.teams = t95.pool_and_teams()

    def _new_env(self, idx: int, side: int = 0, seed: int | None = None) -> LadderBattleEnvV3:
        sd = (951001 + 37 * idx) if seed is None else seed
        a, b = self.teams[idx], self.teams[18 + idx]
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, use_pbrs=False, max_turns=100, seed=sd)
        env.reset(seed=sd, team0=(b if side else a), team1=(a if side else b))
        return env

    def test_default_zero_regression_bit_for_bit(self):
        """默认全关时与显式全关参数在常规/多回合上逐位完全一致。"""
        for idx in (0, 3, 7):
            env = self._new_env(idx, side=0)
            ag_def = s3.SearchAgentV3(
                self.model,
                device='cpu',
                depth=1,
                num_worlds=3,
                top_k_me=5,
                top_k_opp_moves=3,
                top_k_opp_switches=2,
                solver='regret',
                time_budget_ms=1000.0,
                seed=951001 + 37 * idx + 777,
                cover_moves=True,
                development='routes',
                obs_version='legacy',
            )
            ag_def.reset()
            ag_off = _make_agent(self.model, 951001 + 37 * idx, 0, b102_on=False)

            d1 = t95.decide(env, 0, ag_def)
            d2 = t95.decide(env, 0, ag_off)

            self.assertEqual(d1['cmd'], d2['cmd'])
            self.assertEqual(d1['me_cmds'], d2['me_cmds'])
            self.assertEqual(d1['opp_cmds'], d2['opp_cmds'])
            self.assertEqual(d1['payoff_matrix'], d2['payoff_matrix'])
            self.assertEqual(d1['me_evs'], d2['me_evs'])
            self.assertEqual(d1['opp_prior_probs'], d2['opp_prior_probs'])
            self.assertEqual(d1['prior_bonus'], [0.0] * len(d1['me_cmds']))
            self.assertIsNone(d1['opp_style'])

        # 同时校验 solve_simultaneous_game(prior_bonus=None) 与全零 prior_bonus 精确等价
        payoff = np.array([[0.12, -0.04, 0.03], [0.05, 0.09, -0.02], [-0.07, 0.14, 0.01]], dtype=np.float64)
        pm = np.array([0.5, 0.3, 0.2], dtype=np.float64)
        po = np.array([0.2, 0.5, 0.3], dtype=np.float64)
        r_none = s3.solve_simultaneous_game(payoff, pm, po, prior_bonus=None)
        r_zero = s3.solve_simultaneous_game(payoff, pm, po, prior_bonus=np.zeros(3, dtype=np.float64))
        for a, b in zip(r_none, r_zero):
            self.assertTrue(np.array_equal(a, b))

    def test_zero_leak_perturbation_all_on(self):
        """开启全部 3 项开关并积累 3 回合风格统计后，扰动对手隐藏属性与隐藏 RNG 结果 100% 不变。"""
        seed = 951888
        env_a = self._new_env(2, side=0, seed=seed)
        env_b = self._new_env(2, side=0, seed=seed)
        ag_a = _make_agent(self.model, seed, 0, b102_on=True)
        ag_b = _make_agent(self.model, seed, 0, b102_on=True)

        # 先推进 3 回合，让 OpponentStyleTracker 积累真实公开事件
        for _ in range(3):
            if env_a.done:
                break
            a_l = env_a.legal_commands(0)
            b_l = env_a.legal_commands(1)
            if not env_a.pending_sides():
                ag_a.select_action(env_a.game, 0, env_a.tracker, a_l, deterministic=True)
                ag_b.select_action(env_b.game, 0, env_b.tracker, env_b.legal_commands(0), deterministic=True)
                c0 = a_l[0]
                c1 = b_l[-1] if b_l else 'wait'
                env_a.step(action_to_idx(c0), action_to_idx(c1))
                env_b.step(action_to_idx(c0), action_to_idx(c1))

        # 剧烈扰动 env_b 中对手（side=1）全部隐藏五维及真实战斗 rng
        perturbed_opp = tuple(
            replace(
                p,
                attack=max(1, int(p.attack * 1.8)),
                defense=max(1, int(p.defense * 0.55)),
                magic=max(1, int(p.magic * 1.8)),
                resist=max(1, int(p.resist * 0.55)),
                speed=max(1, int(p.speed * 1.8)),
            )
            for p in env_b.game.spec[1]
        )
        env_b.game.spec = (env_b.game.spec[0], perturbed_opp)
        env_b.game.rng = random.Random(99999999)

        d_a = t95.decide(env_a, 0, ag_a)
        d_b = t95.decide(env_b, 0, ag_b)

        self.assertEqual(d_a['cmd'], d_b['cmd'])
        self.assertEqual(d_a['opp_prior_probs'], d_b['opp_prior_probs'])
        self.assertEqual(d_a['prior_bonus'], d_b['prior_bonus'])
        self.assertEqual(d_a['opp_style'], d_b['opp_style'])
        self.assertEqual(d_a['payoff_matrix'], d_b['payoff_matrix'])

    def test_mirror_symmetry_16_all_on(self):
        """3 项全开下 16 个固定局面 S0/S1 镜像对称：gap == 0.0、选招与先验完全一致。"""
        for idx in range(16):
            seed = 951001 + 37 * idx
            ref = None
            for side in (0, 1):
                env = self._new_env(idx, side=side, seed=seed)
                ag = _make_agent(self.model, seed, side, b102_on=True)
                info = t95.decide(env, side, ag)
                if side == 0:
                    ref = info
                    continue
                self.assertEqual(ref['me_cmds'], info['me_cmds'], f'idx={idx} me_cmds')
                self.assertEqual(ref['opp_cmds'], info['opp_cmds'], f'idx={idx} opp_cmds')
                gap = float(np.max(np.abs(np.array(ref['payoff_matrix']) - np.array(info['payoff_matrix']))))
                self.assertEqual(gap, 0.0, f'idx={idx} gap={gap}')
                self.assertEqual(ref['cmd'], info['cmd'], f'idx={idx} cmd')
                self.assertEqual(ref['prior_bonus'], info['prior_bonus'], f'idx={idx} prior_bonus')
                self.assertEqual(ref['opp_prior_probs'], info['opp_prior_probs'], f'idx={idx} opp_prior_probs')

    def test_decoupled_switch_prior_and_smart_switch_admission(self):
        """极低裸换宠先验下 s* 行 prior_bonus == 0.0 不压死换宠；smart_switch 优先纳入清强替补。"""
        # 1) 直接验证 _compute_stay_prior_bonus 解耦性质与幅值硬封顶
        a_me = ['m0', 'm1', 'm2', 'm3', 's1', 's2']
        own_probs = np.zeros(ACTION_DIM, dtype=np.float64)
        own_probs[0] = 0.999
        own_probs[1] = 0.0005
        own_probs[2] = 0.0003
        own_probs[3] = 0.000194
        own_probs[4:10] = 1e-6
        bonus = s3._compute_stay_prior_bonus(a_me, own_probs, 0.03)
        self.assertIsNotNone(bonus)
        self.assertEqual(float(bonus[4]), 0.0)
        self.assertEqual(float(bonus[5]), 0.0)
        self.assertTrue(np.all(np.abs(bonus[:4]) <= 0.045 + 1e-12))

        # 2) 在真实高压残血局面中注入 own_probs[4:10] == 1e-6，验证 SearchAgentV3 严格把全部 s* 行 prior_bonus 置为 0.0 且 m* 封顶 ±0.045
        from ai_v3 import tactics98 as t98
        own_p = np.zeros(ACTION_DIM, dtype=np.float64)
        own_p[0] = 0.90
        own_p[1] = 0.05
        own_p[2] = 0.03
        own_p[3] = 0.019994
        own_p[4:10] = 1e-6
        opp_p = np.ones(ACTION_DIM, dtype=np.float64) / ACTION_DIM
        opp_sw = np.array([0.9, 0.1], dtype=np.float64)

        sw_task = next(t for t in t98.DISRUPTION_TASKS if t.goal == '属性完克压制逼换')
        env = t98.fixture98(sw_task, 0, t98.SEEDS98[0])
        ag_on = _make_agent(self.model, t98.SEEDS98[0], 0, b102_on=False, policy_prior_weight=0.03)
        with patch.object(ag_on, '_root_forward', return_value=(own_p, opp_sw, opp_p)):
            d_on = t95.decide(env, 0, ag_on)
        sw_seen = 0
        for cmd, pb in zip(d_on['me_cmds'], d_on['prior_bonus']):
            if cmd.startswith('s'):
                self.assertEqual(pb, 0.0)
                sw_seen += 1
            else:
                self.assertLessEqual(abs(pb), 0.045 + 1e-12)
        self.assertGreaterEqual(sw_seen, 1)

        # 同时验证解耦收益矩阵层：留场技即使拿到最大正向 prior_bonus，仍无法压过明显更优的 s* 行
        pay_mat = np.array([
            [-0.12, -0.10],  # m0 (NN 极偏爱 0.999)
            [-0.15, -0.13],  # m1
            [0.02, 0.01],    # s1 (NN 仅 1e-6，但战术明显更优)
        ], dtype=np.float64)
        b_vec = s3._compute_stay_prior_bonus(['m0', 'm1', 's1'], own_p, 0.03)
        self.assertEqual(float(b_vec[2]), 0.0)
        x_s, _, ev_s = s3.solve_simultaneous_game(
            pay_mat,
            np.array([0.999, 0.001, 1e-6], dtype=np.float64),
            np.array([0.5, 0.5], dtype=np.float64),
            prior_bonus=b_vec,
        )
        self.assertEqual(int(np.argmax(x_s)), 2)
        self.assertGreater(float(ev_s[2]), float(ev_s[0]))

        # 3) 验证 smart_switch_candidates=True 在敌方物攻+4 且 len(legal_cmds)>6 时优先纳入清强替补
        found = False
        for idx in range(len(self.teams) // 2):
            e = self._new_env(idx, side=0, seed=960001 + idx)
            legal = e.legal_commands(0)
            if len(legal) <= 6:
                continue
            clear_slots = []
            for sl in e.game.battle.teams[0].bench():
                pet = e.game.spec[0][sl]
                pps = e.game.pp[0][sl]
                if any(pp > 0 and is_clear_boost_skill(int(sk.sid)) for sk, pp in zip(pet.skills, pps)):
                    clear_slots.append(sl)
            if not clear_slots:
                continue
            e.game.battle.teams[1].front.stages['攻击'] = 4
            flat_p = np.zeros(ACTION_DIM, dtype=np.float64)
            flat_p[:4] = 0.249
            flat_p[4:10] = 1e-6
            cands, _ = s3._select_own_candidates(
                e.game, 0, legal, flat_p,
                top_k_me=5, forced_switches=2, full_cover_threshold=6,
                smart_switch_candidates=True,
            )
            chosen_sw = [int(c[1:]) for c in cands if c.startswith('s')]
            if any(sl in clear_slots for sl in chosen_sw):
                found = True
                break
        self.assertTrue(found, '未找到带清强替补被 smart_switch_candidates 选中的验证样本')

    def test_opp_style_convergence_and_smooth_opp_sw_and_cli(self):
        """验证风格跟踪器单调收敛/前3回合近零收缩/限幅、opp_sw 连续无跳变、补位非均匀及 CLI 对称参数。"""
        # 1) 高频换宠流：单调上升且 <= SW_LOG_ODDS_MAX；重复同回合去重
        tr_sw = OpponentStyleTracker()
        shifts = []
        for t in range(1, 9):
            self.assertTrue(tr_sw.observe_public_action(t, 5, had_bench=True))
            self.assertFalse(tr_sw.observe_public_action(t, 5, had_bench=True))  # 同回合去重
            shifts.append(tr_sw.switch_log_odds_shift())
        self.assertTrue(all(shifts[i] <= shifts[i + 1] + 1e-12 for i in range(len(shifts) - 1)))
        self.assertGreater(shifts[-1], 0.0)
        self.assertLessEqual(shifts[-1], SW_LOG_ODDS_MAX + 1e-12)

        # 2) 零换宠直伤流：换宠赔率单调下降且 >= SW_LOG_ODDS_MIN；前 3 回合近零收缩
        tr_atk = OpponentStyleTracker()
        atk_shifts = []
        off_mults = []
        for t in range(1, 9):
            tr_atk.observe_public_action(t, 0, opp_skill_cat='offense', had_bench=True)
            atk_shifts.append(tr_atk.switch_log_odds_shift())
            m = tr_atk.category_multipliers()
            off_mults.append(m['offense'])
            for v in m.values():
                self.assertGreaterEqual(v, CAT_MULT_MIN - 1e-12)
                self.assertLessEqual(v, CAT_MULT_MAX + 1e-12)
        self.assertTrue(all(atk_shifts[i] >= atk_shifts[i + 1] - 1e-12 for i in range(len(atk_shifts) - 1)))
        self.assertLess(atk_shifts[-1], 0.0)
        self.assertGreaterEqual(atk_shifts[-1], SW_LOG_ODDS_MIN - 1e-12)
        self.assertLess(abs(off_mults[0] - 1.0), 0.02)  # 第 1 回合近零收缩
        self.assertGreater(off_mults[-1], off_mults[2])

        # 3) 校验 calibrate_opp_priors 合法归一化且换宠质量同向变化
        env = self._new_env(1, side=0, seed=953001)
        a_opp = ['m0', 'm1', 'm2', 's1', 's2']
        p_base = np.array([0.4, 0.25, 0.15, 0.12, 0.08], dtype=np.float64)
        p_hi, _ = tr_sw.calibrate_opp_priors(env.game, 1, a_opp, p_base)
        p_lo, _ = tr_atk.calibrate_opp_priors(env.game, 1, a_opp, p_base)
        self.assertAlmostEqual(float(p_hi.sum()), 1.0, places=9)
        self.assertAlmostEqual(float(p_lo.sum()), 1.0, places=9)
        self.assertGreater(float(p_hi[3:].sum()), float(p_base[3:].sum()))
        self.assertLess(float(p_lo[3:].sum()), float(p_base[3:].sum()))

        # 4) 验证 opp_prior_smooth=True 在 sw_p ∈ [0.02, 0.08] 连续无跳变
        opp_act = np.ones(ACTION_DIM, dtype=np.float64) / ACTION_DIM
        sw_masses = []
        for sw_p in (0.02, 0.03, 0.04, 0.05, 0.06, 0.07, 0.08):
            cands, pri = s3._select_opp_candidates(
                env.game, 1, opp_act, np.array([1.0 - sw_p, sw_p], dtype=np.float64),
                opp_prior_smooth=True,
            )
            sw_mass = sum(float(pri[i]) for i, c in enumerate(cands) if c.startswith('s'))
            sw_masses.append(sw_mass)
        for i in range(len(sw_masses) - 1):
            self.assertAlmostEqual(sw_masses[i + 1] - sw_masses[i], 0.01, places=6)

        # 5) 验证对手 pending 补位回合 opp_prior_smooth=True 非均匀融合
        env_p = self._new_env(1, side=0, seed=953002)
        env_p.game.battle.teams[1].front.hp = 0
        opp_act_p = np.full(ACTION_DIM, 0.01, dtype=np.float64)
        opp_act_p[4 + env_p.game.battle.teams[1].bench()[0]] = 0.80
        c_off, pr_off = s3._select_opp_candidates(env_p.game, 1, opp_act_p, opp_prior_smooth=False)
        c_on, pr_on = s3._select_opp_candidates(env_p.game, 1, opp_act_p, opp_prior_smooth=True)
        self.assertEqual(c_off, c_on)
        if len(c_on) > 1:
            self.assertAlmostEqual(float(np.std(pr_off)), 0.0, places=9)
            self.assertGreater(float(np.std(pr_on)), 1e-4)

        # 6) 验证 eval_search_v3 CLI 全部 8 个对称参数默认关闭且可解析
        args_def = es3.parse_args([])
        self.assertEqual(args_def.policy_prior_weight, 0.0)
        self.assertEqual(args_def.opp_policy_prior_weight, 0.0)
        self.assertFalse(args_def.smart_switch_candidates)
        self.assertFalse(args_def.opp_smart_switch_candidates)
        self.assertFalse(args_def.opp_prior_smooth)
        self.assertFalse(args_def.opp_opp_prior_smooth)
        self.assertFalse(args_def.opp_style_adapt)
        self.assertFalse(args_def.opp_opp_style_adapt)

        args_on = es3.parse_args([
            '--policy-prior-weight', '0.025',
            '--opp-policy-prior-weight', '0.015',
            '--smart-switch-candidates',
            '--opp-smart-switch-candidates',
            '--opp-prior-smooth',
            '--opp-opp-prior-smooth',
            '--opp-style-adapt',
            '--opp-opp-style-adapt',
        ])
        self.assertAlmostEqual(args_on.policy_prior_weight, 0.025)
        self.assertAlmostEqual(args_on.opp_policy_prior_weight, 0.015)
        self.assertTrue(args_on.smart_switch_candidates)
        self.assertTrue(args_on.opp_smart_switch_candidates)
        self.assertTrue(args_on.opp_prior_smooth)
        self.assertTrue(args_on.opp_opp_prior_smooth)
        self.assertTrue(args_on.opp_style_adapt)
        self.assertTrue(args_on.opp_opp_style_adapt)


if __name__ == '__main__':
    unittest.main()
