"""Batch 104a 单测：对称非线性 PP 归零封锁价值与前排 PP 枯竭滞留惩罚。"""
from dataclasses import replace
import json
from pathlib import Path
import random
import sys
import unittest

import numpy as np

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

from ai_v2.obs_v2 import ACTIONS
from ai_v2.team_pool import TeamPool
from ai_v3 import eval_search_v3 as ev3
from ai_v3 import routes97 as r97
from ai_v3 import search_v3 as s3
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import load_actor_bundle_v3

U200_CKPT = D2_DIR / 'checkpoints' / 'v4_b99_u200.pt'


def _load_meta_team(pool: TeamPool, idx: int):
    raw = json.loads((D2_DIR / 'ai_v2' / 'meta_teams.json').read_text(encoding='utf-8-sig'))['teams']
    return list(pool.compile_team(raw[idx]['members']))


def _make_env(pool: TeamPool, t0, t1, seed: int = 104001, obs_version: str = 'b99'):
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


class TestBatch104PPTactics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pool = TeamPool()
        cls.t0 = _load_meta_team(cls.pool, 0)
        cls.t5 = _load_meta_team(cls.pool, 5)
        cls.model = load_actor_bundle_v3(str(U200_CKPT), device='cpu') if U200_CKPT.is_file() else None

    def test_pp_tactics_mirror_symmetry(self):
        rng = random.Random(104101)
        for trial in range(5):
            a = list(self.t0)
            b = list(self.t5)
            env0 = _make_env(self.pool, a, b, seed=104100 + trial)
            env1 = _make_env(self.pool, b, a, seed=104100 + trial)
            g0, g1 = env0.game, env1.game
            for slot in range(6):
                pp_a = [rng.randint(0, max(1, sk.pp)) for sk in g0.spec[0][slot].skills]
                pp_b = [rng.randint(0, max(1, sk.pp)) for sk in g0.spec[1][slot].skills]
                g0.pp[0][slot] = list(pp_a)
                g0.pp[1][slot] = list(pp_b)
                g1.pp[1][slot] = list(pp_a)
                g1.pp[0][slot] = list(pp_b)
            # 构造非对称血量/盾/强化
            g0.battle.teams[0].front.shield = 200
            g1.battle.teams[1].front.shield = 200
            g0.battle.teams[1].front.stages['攻击'] = 3
            g1.battle.teams[0].front.stages['攻击'] = 3
            v0 = s3.evaluate_state_v3(g0, 0, pp_tactics=True)
            v1 = s3.evaluate_state_v3(g1, 1, pp_tactics=True)
            self.assertAlmostEqual(v0, v1, places=9)
            self.assertAlmostEqual(
                s3.evaluate_state_v3(g0, 0, pp_tactics=True) + s3.evaluate_state_v3(g0, 1, pp_tactics=True),
                0.0,
                places=9,
            )

        if self.model is not None:
            e0 = _make_env(self.pool, list(self.t0), list(self.t5), seed=104199)
            e1 = _make_env(self.pool, list(self.t5), list(self.t0), seed=104199)
            e0.game.pp[0][0] = [0, 0, 0, 0]
            e1.game.pp[1][0] = [0, 0, 0, 0]
            e0.game.battle.teams[0].front.shield = 250
            e1.game.battle.teams[1].front.shield = 250
            ag0 = s3.SearchAgentV3(
                self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
                cover_moves=True, development='routes', obs_version='b99',
                pp_tactics=True, time_budget_ms=2000.0, seed=104777,
            )
            ag1 = s3.SearchAgentV3(
                self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
                cover_moves=True, development='routes', obs_version='b99',
                pp_tactics=True, time_budget_ms=2000.0, seed=104777 - 131,
            )
            ag0.reset()
            ag1.reset()
            ag0.select_action(e0.game, 0, e0.tracker, e0.legal_commands(0), deterministic=True)
            ag1.select_action(e1.game, 1, e1.tracker, e1.legal_commands(1), deterministic=True)
            i0, i1 = ag0.last_search_info, ag1.last_search_info
            self.assertEqual(i0['me_cmds'], i1['me_cmds'])
            self.assertEqual(i0['opp_cmds'], i1['opp_cmds'])
            self.assertEqual(i0['cmd'], i1['cmd'])
            gap = float(np.max(np.abs(np.array(i0['payoff_matrix']) - np.array(i1['payoff_matrix']))))
            self.assertEqual(gap, 0.0)

    def test_pp_tactics_zero_leak_and_false_compat(self):
        env = _make_env(self.pool, list(self.t0), list(self.t5), seed=104201)
        g = env.game
        g.pp[0][0] = [0, 1, 2, 5]
        g.pp[1][0] = [0, 0, 3, 6]
        # 扰动敌方隐藏五维与 EV，断言零泄漏
        base_lock = s3._pp_lock_value(g, 1)
        base_dep = s3._front_pp_depletion_penalty(g, 1)
        g_pert = s3._fast_copy_game_shell(g)
        opp_pert = [
            replace(p, attack=500, defense=500, magic=500, resist=500, speed=500, ev=(252, 252, 6, 0, 0, 0))
            for p in g.spec[1]
        ]
        g_pert.spec = (g.spec[0], tuple(opp_pert))
        self.assertEqual(s3._pp_lock_value(g_pert, 1), base_lock)
        self.assertEqual(s3._front_pp_depletion_penalty(g_pert, 1), base_dep)

        # 双方满 PP 时，改变当前 HP 不得产生任何虚假 PP 估值差（防重复计分血量伤害）
        g_full = s3._fast_copy_game_shell(g)
        for s_idx in (0, 1):
            for slot, p in enumerate(g_full.spec[s_idx]):
                g_full.pp[s_idx][slot] = [sk.pp for sk in p.skills]
        g_full.battle.teams[1].front.hp = max(1, g_full.battle.teams[1].front.maximum // 3)
        self.assertEqual(s3._pp_lock_value(g_full, 0) - s3._pp_lock_value(g_full, 1), 0.0)

        # pp_tactics=False 必须与默认完全一致
        self.assertEqual(
            s3.evaluate_state_v3(g, 0),
            s3.evaluate_state_v3(g, 0, pp_tactics=False),
        )
        if self.model is not None:
            ag_def = s3.SearchAgentV3(
                self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
                cover_moves=True, development='routes', obs_version='b99',
                time_budget_ms=2000.0, seed=104202,
            )
            ag_off = s3.SearchAgentV3(
                self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
                cover_moves=True, development='routes', obs_version='b99',
                pp_tactics=False, time_budget_ms=2000.0, seed=104202,
            )
            ag_def.reset()
            ag_off.reset()
            a1 = ag_def.select_action(g, 0, env.tracker, env.legal_commands(0), deterministic=True)
            a2 = ag_off.select_action(g, 0, env.tracker, env.legal_commands(0), deterministic=True)
            self.assertEqual(a1, a2)
            self.assertEqual(ag_def.last_search_info['payoff_matrix'], ag_off.last_search_info['payoff_matrix'])

    def test_zero_pp_front_must_switch_with_u200(self):
        if self.model is None:
            self.skipTest('未找到 D2/checkpoints/v4_b99_u200.pt')
        # 分别测试：无盾无免控 & 带 250 残盾 + 3 回合免控
        for with_shield in (False, True):
            env = _make_env(self.pool, list(self.t5), list(self.t0), seed=104301)
            g = env.game
            g.pp[0][0] = [0, 0, 0, 0]
            if with_shield:
                g.battle.teams[0].front.shield = 250
                g.memory[0][0]['local']['immune'] = g.turn + 3
            agent = s3.SearchAgentV3(
                self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
                cover_moves=True, development='routes', obs_version='b99',
                pp_tactics=True, time_budget_ms=1500.0, seed=104302,
            )
            agent.reset()
            leg = env.legal_commands(0)
            self.assertIn('wait', leg)
            act = agent.select_action(g, 0, env.tracker, leg, deterministic=True)
            cmd = ACTIONS[act]
            self.assertTrue(
                cmd.startswith('s'),
                f'with_shield={with_shield}: 0 PP 前排且有健康替补时必须主动换宠，实际选了 {cmd} ({agent.last_search_info.get("ranked_candidates")})',
            )

    def test_last_pet_zero_pp_no_spurious_penalty(self):
        env = _make_env(self.pool, list(self.t5), list(self.t0), seed=104401)
        g = env.game
        g.pp[0][0] = [0, 0, 0, 0]
        # 所有替补阵亡 -> 末宠残局
        for slot in range(1, len(g.battle.teams[0].members)):
            g.battle.teams[0].members[slot].hp = 0
        self.assertEqual(s3._front_pp_depletion_penalty(g, 0), 0.0)
        # 替补存活但全 0 PP -> 无可用替补
        for slot in range(1, len(g.battle.teams[0].members)):
            g.battle.teams[0].members[slot].hp = g.battle.teams[0].members[slot].maximum
            g.pp[0][slot] = [0, 0, 0, 0]
        self.assertEqual(s3._front_pp_depletion_penalty(g, 0), 0.0)

    def test_single_delete_5pp_to_zero_beats_aoe_delete_2pp(self):
        # 1) 叶子估值层面：对手第 0 技剩 5 PP，单删 5 -> 0 必须以 >= +0.010 压过群删 4x2 -> (3,6,6,6)
        env = _make_env(self.pool, list(self.t0), list(self.t5), seed=104501)
        g_single = s3._fast_copy_game_shell(env.game)
        g_aoe = s3._fast_copy_game_shell(env.game)
        g_single.pp[1][0] = [0, 8, 8, 8]
        g_aoe.pp[1][0] = [3, 6, 6, 6]
        v_single = s3.evaluate_state_v3(g_single, 0, pp_tactics=True)
        v_aoe = s3.evaluate_state_v3(g_aoe, 0, pp_tactics=True)
        self.assertGreaterEqual(v_single - v_aoe, 0.010)

        # 2) 端到端真实 u200 + B98 Search（厄影潘多拉 缚影漩涡 m1 单删清零 vs 魇梦哀歌 m0 群删刮痧）
        if self.model is not None:
            team0 = list(self.t0)
            idx = next(i for i, p in enumerate(team0) if p.name == '厄影潘多拉')
            team0[0], team0[idx] = team0[idx], team0[0]
            team1 = list(self.t0)
            e = _make_env(self.pool, team0, team1, seed=104502)
            g = e.game
            p1 = g.spec[1][0]
            g.pp[1][0] = [min(5, p1.skills[0].pp), min(6, p1.skills[1].pp), min(6, p1.skills[2].pp), min(6, p1.skills[3].pp)]
            g.memory[1][0]['local']['last'] = 0
            ag = s3.SearchAgentV3(
                self.model, device='cpu', depth=1, num_worlds=3, solver='regret',
                cover_moves=True, development='routes', obs_version='b99',
                pp_tactics=True, time_budget_ms=1500.0, seed=104503,
            )
            ag.reset()
            act = ag.select_action(g, 0, e.tracker, e.legal_commands(0), deterministic=True)
            cmd = ACTIONS[act]
            self.assertEqual(
                cmd, 'm1',
                f'预期优先选 m1 缚影漩涡单删清零对手第 0 技，实际选了 {cmd} ({ag.last_search_info.get("ranked_candidates")})',
            )

    def test_routes97_urgent_on_depleted_front_and_cli_flags(self):
        env = _make_env(self.pool, list(self.t0), list(self.t5), seed=104601)
        g = env.game
        g.pp[0][0] = [0, 0, 0, 0]
        self.assertEqual(r97.window(g, 0, pp_tactics=True), 'urgent')

        args_def = ev3.parse_args([])
        self.assertFalse(args_def.pp_tactics)
        self.assertFalse(args_def.opp_pp_tactics)
        args_on = ev3.parse_args(['--pp-tactics', '--opp-pp-tactics'])
        self.assertTrue(args_on.pp_tactics)
        self.assertTrue(args_on.opp_pp_tactics)
        cfg = ev3._base_cfg(args_on, record_log=False)
        self.assertIn('_ppt', ev3._ablation_suffix(cfg))
        self.assertIn('_opp_ppt', ev3._ablation_suffix(cfg))


if __name__ == '__main__':
    unittest.main()
