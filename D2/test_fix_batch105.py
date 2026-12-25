"""Batch 105a 单测：tactics105 正反例考场认证 + selective_ply2 对称/零泄漏/回退/条件换宠准入。"""
from dataclasses import replace
import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

import numpy as np

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

from ai_v2.obs_v2 import ACTIONS, action_to_idx
from ai_v2.team_pool import TeamPool
from ai_v3 import eval_search_v3 as ev3
from ai_v3 import search_v3 as s3
from ai_v3 import tactics105 as t105
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import load_actor_bundle_v3

U200_CKPT = D2_DIR / 'checkpoints' / 'v4_b99_u200.pt'


def _load_meta_team(pool: TeamPool, idx: int):
    raw = json.loads((D2_DIR / 'ai_v2' / 'meta_teams.json').read_text(encoding='utf-8-sig'))['teams']
    return list(pool.compile_team(raw[idx]['members']))


def _make_env(pool: TeamPool, t0, t1, seed: int = 105001, obs_version: str = 'b99'):
    env = LadderBattleEnvV3(
        mode='meta_teams',
        team_pool=pool,
        use_pbrs=False,
        max_turns=100,
        obs_version=obs_version,
        seed=seed,
    )
    env.reset(seed=seed, team0=t0, team1=t1)
    return env


class TestBatch105SelectivePly2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pool = TeamPool()
        cls.t0 = _load_meta_team(cls.pool, 0)
        cls.t5 = _load_meta_team(cls.pool, 5)
        cls.t12 = _load_meta_team(cls.pool, 12)
        cls.model = load_actor_bundle_v3(str(U200_CKPT), device='cpu') if U200_CKPT.is_file() else None

    def test_tactics105_certificates_all_32(self):
        self.assertEqual(len(t105.CASES105), 16)
        neg_cnt = sum(1 for c in t105.CASES105 if c.is_negative_no_switch)
        self.assertGreaterEqual(neg_cnt, 4)
        certs = t105.certify_all105()
        self.assertEqual(len(certs), 32)
        for c in certs:
            self.assertGreaterEqual(len(c['successes']), 1)
            self.assertGreaterEqual(len(c['failures']), 1)

    def test_cond_switch_probs_bypasses_collapsed_gate(self):
        own_probs = np.zeros(len(ACTIONS), dtype=np.float64)
        # 模拟 gate_head 极度塌缩：总换宠概率只有 1e-6，但 s3 条件概率远高于 s1/s2
        own_probs[action_to_idx('m0')] = 0.999999
        own_probs[action_to_idx('s1')] = 1e-7
        own_probs[action_to_idx('s2')] = 2e-7
        own_probs[action_to_idx('s3')] = 7e-7
        cond = s3._cond_switch_probs(own_probs, ['s1', 's2', 's3'])
        self.assertAlmostEqual(cond['s3'], 0.7, places=6)
        self.assertAlmostEqual(cond['s2'], 0.2, places=6)
        self.assertAlmostEqual(cond['s1'], 0.1, places=6)

        env = _make_env(self.pool, list(self.t0), list(self.t5), seed=105101)
        # 确保旧分支 round(..., 6) 会把 s1/s2/s3 全部截断成 0，而新分支保留 s3 排名
        cands, _ = s3._select_own_candidates(
            env.game, 0, env.legal_commands(0), own_probs,
            top_k_me=5, forced_switches=2, selective_ply2=True,
        )
        self.assertIn('s3', cands)

    def test_selective_ply2_false_bit_for_bit_compat(self):
        if self.model is None:
            self.skipTest('未找到 D2/checkpoints/v4_b99_u200.pt')
        env = _make_env(self.pool, list(self.t0), list(self.t5), seed=105201)
        ag_def = s3.SearchAgentV3(
            self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
            cover_moves=True, development='routes', obs_version='b99',
            pp_tactics=True, time_budget_ms=2000.0, seed=105202,
        )
        ag_off = s3.SearchAgentV3(
            self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
            cover_moves=True, development='routes', obs_version='b99',
            pp_tactics=True, selective_ply2=False, time_budget_ms=2000.0, seed=105202,
        )
        ag_def.reset()
        ag_off.reset()
        a1 = ag_def.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
        a2 = ag_off.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
        self.assertEqual(a1, a2)
        self.assertEqual(ag_def.last_search_info['me_cmds'], ag_off.last_search_info['me_cmds'])
        self.assertEqual(ag_def.last_search_info['opp_cmds'], ag_off.last_search_info['opp_cmds'])
        self.assertEqual(ag_def.last_search_info['payoff_matrix'], ag_off.last_search_info['payoff_matrix'])
        self.assertFalse(ag_off.last_search_info['selective_ply2_used'])

    def test_selective_ply2_mirror_symmetry(self):
        if self.model is None:
            self.skipTest('未找到 D2/checkpoints/v4_b99_u200.pt')
        for case in t105.CASES105:
            e0 = t105.fixture105(case, 0, t105.SEED105)
            e1 = t105.fixture105(case, 1, t105.SEED105)
            ag0 = s3.SearchAgentV3(
                self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
                cover_moves=True, development='routes', obs_version='b99',
                pp_tactics=True, selective_ply2=True, time_budget_ms=2500.0, seed=105300,
            )
            ag1 = s3.SearchAgentV3(
                self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
                cover_moves=True, development='routes', obs_version='b99',
                pp_tactics=True, selective_ply2=True, time_budget_ms=2500.0, seed=105300 - 131,
            )
            ag0.reset()
            ag1.reset()
            ag0.select_action(e0.game, 0, e0.tracker, e0.legal_commands(0), deterministic=True)
            ag1.select_action(e1.game, 1, e1.tracker, e1.legal_commands(1), deterministic=True)
            i0, i1 = ag0.last_search_info, ag1.last_search_info
            self.assertEqual(i0['me_cmds'], i1['me_cmds'], msg=case.goal)
            self.assertEqual(i0['opp_cmds'], i1['opp_cmds'], msg=case.goal)
            self.assertEqual(i0['cmd'], i1['cmd'], msg=case.goal)
            self.assertEqual(i0['selective_ply2_expanded_me'], i1['selective_ply2_expanded_me'], msg=case.goal)
            gap = float(np.max(np.abs(np.array(i0['payoff_matrix']) - np.array(i1['payoff_matrix']))))
            self.assertEqual(gap, 0.0, msg=f'{case.goal} max_gap={gap}')

    def test_selective_ply2_zero_leak_hidden_perturbation(self):
        if self.model is None:
            self.skipTest('未找到 D2/checkpoints/v4_b99_u200.pt')
        env = _make_env(self.pool, list(self.t0), list(self.t5), seed=105401)
        g = env.game
        g.battle.teams[1].front.stages['攻击'] = 3
        g_pert = s3._fast_copy_game_shell(g)
        g_pert.rng = g.rng
        opp_pert = [
            replace(p, attack=500, defense=500, magic=500, resist=500, speed=500, ev=(252, 252, 6, 0, 0, 0))
            for p in g.spec[1]
        ]
        g_pert.spec = (g.spec[0], tuple(opp_pert))

        ag_a = s3.SearchAgentV3(
            self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
            cover_moves=True, development='routes', obs_version='b99',
            pp_tactics=True, selective_ply2=True, time_budget_ms=2500.0, seed=105402,
        )
        ag_b = s3.SearchAgentV3(
            self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
            cover_moves=True, development='routes', obs_version='b99',
            pp_tactics=True, selective_ply2=True, time_budget_ms=2500.0, seed=105402,
        )
        ag_a.reset()
        ag_b.reset()
        ag_a.select_action(g, 0, env.tracker, env.legal_commands(0), deterministic=True)
        ag_b.select_action(g_pert, 0, env.tracker, env.legal_commands(0), deterministic=True)
        ia, ib = ag_a.last_search_info, ag_b.last_search_info
        self.assertTrue(ia['selective_ply2_used'])
        self.assertEqual(ia['cmd'], ib['cmd'])
        self.assertEqual(ia['me_cmds'], ib['me_cmds'])
        self.assertEqual(ia['opp_cmds'], ib['opp_cmds'])
        self.assertEqual(ia['payoff_matrix'], ib['payoff_matrix'])

    def test_selective_ply2_timeout_atomic_rollback(self):
        if self.model is None:
            self.skipTest('未找到 D2/checkpoints/v4_b99_u200.pt')
        env = _make_env(self.pool, list(self.t0), list(self.t5), seed=105501)
        env.game.battle.teams[1].front.stages['攻击'] = 3
        # 1) 极小预算直接跳过 ply2，不崩溃、返回合法动作
        ag_tiny = s3.SearchAgentV3(
            self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
            cover_moves=True, development='routes', obs_version='b99',
            pp_tactics=True, selective_ply2=True, time_budget_ms=0.01, seed=105502,
        )
        ag_tiny.reset()
        leg = env.legal_commands(0)
        act = ag_tiny.select_action(env.game, 0, env.tracker, leg, deterministic=True)
        self.assertIn(ACTIONS[act], leg)
        self.assertFalse(ag_tiny.last_search_info['selective_ply2_used'])

        # 2) 中途超时原子回退：与无 ply-2 的 1-ply 矩阵严格一致
        ag_base = s3.SearchAgentV3(
            self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
            cover_moves=True, development='routes', obs_version='b99',
            pp_tactics=True, selective_ply2=False, time_budget_ms=2500.0, seed=105503,
        )
        ag_base.reset()
        ag_base.select_action(env.game, 0, env.tracker, leg, deterministic=True)

        real_step = s3._step_sim_with_tracker
        call_cnt = {'n': 0}
        ply1_calls = len(ag_base.last_search_info['me_cmds']) * len(ag_base.last_search_info['opp_cmds']) * 3
        def _boom_on_ply2(sim_g, tr, c0, c1):
            call_cnt['n'] += 1
            if call_cnt['n'] > ply1_calls:
                raise RuntimeError('simulated ply2 error')
            return real_step(sim_g, tr, c0, c1)

        ag_rb = s3.SearchAgentV3(
            self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
            cover_moves=True, development='routes', obs_version='b99',
            pp_tactics=True, selective_ply2=True, time_budget_ms=2500.0, seed=105503,
        )
        ag_rb.reset()
        with patch.object(s3, '_step_sim_with_tracker', side_effect=_boom_on_ply2):
            ag_rb.select_action(env.game, 0, env.tracker, leg, deterministic=True)
        self.assertTrue(ag_rb.last_search_info['selective_ply2_aborted'])
        self.assertFalse(ag_rb.last_search_info['selective_ply2_used'])
        self.assertEqual(ag_rb.last_search_info['sim_errs'], 0)

    def test_real_u200_must_switch_and_no_spurious_switch(self):
        if self.model is None:
            self.skipTest('未找到 D2/checkpoints/v4_b99_u200.pt')
        must_switch_goals = ('零PP带盾免控必换', '零PP无盾滞留必换')
        must_stay_goals = ('属性完克优势站场压制禁换', '残血敌方露头直接斩杀禁换', '己方强化成型站场收割禁换')
        for goal in must_switch_goals + must_stay_goals:
            case = next(c for c in t105.CASES105 if c.goal == goal)
            env = t105.fixture105(case, 0, t105.SEED105)
            ag = s3.SearchAgentV3(
                self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
                cover_moves=True, development='routes', obs_version='b99',
                pp_tactics=True, selective_ply2=True, time_budget_ms=2000.0, seed=105600,
            )
            ag.reset()
            act = ag.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
            cmd = ACTIONS[act]
            self.assertEqual(ag.last_search_info['sim_errs'], 0)
            if goal in must_switch_goals:
                self.assertTrue(cmd.startswith('s'), f'{goal} 应主动换宠，实际选了 {cmd}')
            else:
                self.assertTrue(cmd.startswith('m'), f'{goal} 严禁乱换，实际选了 {cmd}')

        # 验证高强化场景下 selective_ply2 条件触发（high_opp_boost），0 异常且不发生噪声回退误选
        boost_case = next(c for c in t105.CASES105 if c.goal == '敌方高强化换清强接管')
        env_b = t105.fixture105(boost_case, 0, t105.SEED105)
        ag_b = s3.SearchAgentV3(
            self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
            cover_moves=True, development='routes', obs_version='b99',
            pp_tactics=True, selective_ply2=True, time_budget_ms=2500.0, seed=105600,
        )
        ag_b.reset()
        ag_b.select_action(env_b.game, 0, env_b.tracker, env_b.legal_commands(0), deterministic=True)
        info_b = ag_b.last_search_info
        self.assertEqual(info_b['sim_errs'], 0)
        self.assertFalse(info_b['selective_ply2_aborted'])
        self.assertTrue(
            info_b['selective_ply2_used'] or str(info_b.get('selective_ply2_reason', '')).startswith('reverted_noise_'),
            f"预期高强化场景触发 2-ply: {info_b.get('selective_ply2_reason')}",
        )

        # 验证己方 +4 满血收割核触发优势护栏，直接跳过 2-ply 且必留场
        sweep_case = next(c for c in t105.CASES105 if c.goal == '己方强化成型站场收割禁换')
        env_sw = t105.fixture105(sweep_case, 0, t105.SEED105)
        ag_sw = s3.SearchAgentV3(
            self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
            cover_moves=True, development='routes', obs_version='b99',
            pp_tactics=True, selective_ply2=True, time_budget_ms=2000.0, seed=105600,
        )
        ag_sw.reset()
        act_sw = ag_sw.select_action(env_sw.game, 0, env_sw.tracker, env_sw.legal_commands(0), deterministic=True)
        self.assertTrue(ACTIONS[act_sw].startswith('m'))
        self.assertFalse(ag_sw.last_search_info['selective_ply2_used'])
        self.assertEqual(ag_sw.last_search_info.get('selective_ply2_reason'), 'own_boost_sweep')

    def test_eval_search_v3_cli_flags(self):
        args_def = ev3.parse_args([])
        self.assertFalse(args_def.selective_ply2)
        self.assertFalse(args_def.opp_selective_ply2)
        args_on = ev3.parse_args(['--selective-ply2', '--opp-selective-ply2'])
        self.assertTrue(args_on.selective_ply2)
        self.assertTrue(args_on.opp_selective_ply2)
        cfg = ev3._base_cfg(args_on, record_log=False)
        self.assertTrue(cfg['selective_ply2'])
        self.assertTrue(cfg['opp_selective_ply2'])
        suf = ev3._ablation_suffix(cfg)
        self.assertIn('_sp2', suf)
        self.assertIn('_opp_sp2', suf)


if __name__ == '__main__':
    unittest.main()
