"""Batch 98 专项单测：'攻击' 强化键名修复、默认配置与显式回退、--coupled-seeds 对称性、178 宠兼容与干扰考场校验。"""
import copy
from dataclasses import replace
from pathlib import Path
import random
import sys
import unittest

import numpy as np
import torch

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

from ai_v2.team_pool import TeamPool
from ai_v3 import development96 as dev96
from ai_v3 import eval_search_v3
from ai_v3 import play_cli_v3
from ai_v3 import routes97 as r97
from ai_v3 import search_v3 as s3
from ai_v3 import tactics95 as t95
from ai_v3 import tactics98 as t98
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import UniversalBattleACV32, load_actor_bundle_v3
import pets


class Batch98Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.threads = torch.get_num_threads()
        torch.set_num_threads(1)
        cls.pool = TeamPool()
        cls.tiny = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        cls.tiny.has_trained_value = False
        cls.tiny.eval()
        cls.run_g = load_actor_bundle_v3(str(t95.RUN_G), device='cpu') if t95.RUN_G.is_file() else None

    @classmethod
    def tearDownClass(cls):
        torch.set_num_threads(cls.threads)

    def test_attack_stage_key_bug_fixed_and_window_urgent(self):
        # '攻击' 必须与 '魔攻' 给出完全一致的凸威胁值；旧错键 '物攻' 不再计入
        atk_val = s3._boost_threat({'攻击': 4}, 1.0)
        mag_val = s3._boost_threat({'魔攻': 4}, 1.0)
        wrong_val = s3._boost_threat({'物攻': 4}, 1.0)
        self.assertGreater(atk_val, 0.15)
        self.assertAlmostEqual(atk_val, mag_val, places=8)
        self.assertEqual(wrong_val, 0.0)

        # routes97.window 在敌方 '攻击' >= 3 或 '魔攻' >= 3 时均返回 'urgent'
        env = t95.fixture(next(q for q in t95.tasks() if q.goal == '空场成歌'), 0, t95.SEEDS[0])
        self.assertNotEqual(r97.window(env.game, 0), 'urgent')
        env.game.battle.teams[1].front.stages['攻击'] = 3
        self.assertEqual(r97.window(env.game, 0), 'urgent')
        env.game.battle.teams[1].front.stages.pop('攻击')
        env.game.battle.teams[1].front.stages['魔攻'] = 3
        self.assertEqual(r97.window(env.game, 0), 'urgent')

    def test_defaults_and_explicit_fallbacks(self):
        # SearchAgentV3 默认启用 cover_moves=True 与 development='routes'
        ag_def = s3.SearchAgentV3(self.tiny)
        self.assertTrue(ag_def.cover_moves)
        self.assertEqual(ag_def.development, 'routes')

        # 显式关闭可复现 H 组
        ag_h = s3.SearchAgentV3(self.tiny, cover_moves=False, development='off')
        self.assertFalse(ag_h.cover_moves)
        self.assertEqual(ag_h.development, 'off')

        # depth=2 或 value 融合时未显式指定 development 则自动回退 'off'
        ag_d2 = s3.SearchAgentV3(self.tiny, depth=2)
        self.assertEqual(ag_d2.development, 'off')
        ag_nn = s3.SearchAgentV3(self.tiny, value_nn_weight=0.2)
        self.assertEqual(ag_nn.development, 'off')

        # 显式非法组合仍然报错
        with self.assertRaises(ValueError):
            s3.SearchAgentV3(self.tiny, depth=2, development='routes')

        # eval_search_v3 默认配置与显式回退
        args_def = eval_search_v3.parse_args([])
        cfg_def = eval_search_v3._base_cfg(args_def)
        self.assertTrue(cfg_def['cover_moves'])
        self.assertEqual(cfg_def['development'], 'routes')
        self.assertFalse(cfg_def['opp_cover_moves'])
        self.assertEqual(cfg_def['opp_development'], 'off')
        self.assertFalse(cfg_def['coupled_seeds'])

        args_h = eval_search_v3.parse_args(['--no-cover-moves', '--development', 'off'])
        cfg_h = eval_search_v3._base_cfg(args_h)
        self.assertFalse(cfg_h['cover_moves'])
        self.assertEqual(cfg_h['development'], 'off')

        args_raw = eval_search_v3.parse_args(['--no-search'])
        cfg_raw = eval_search_v3._base_cfg(args_raw)
        self.assertFalse(cfg_raw['cover_moves'])
        self.assertEqual(cfg_raw['development'], 'off')

        args_cp = eval_search_v3.parse_args(['--coupled-seeds'])
        self.assertTrue(args_cp.coupled_seeds)
        self.assertIn('_coupled', eval_search_v3._ablation_suffix(eval_search_v3._base_cfg(args_cp)))

        # play_cli_v3 默认开启 cover_moves 与 development=None (depth=1 -> routes)
        cli_def = play_cli_v3.parse_args([])
        self.assertTrue(cli_def.cover_moves)
        self.assertIsNone(cli_def.development)
        cli_off = play_cli_v3.parse_args(['--no-cover-moves', '--development', 'off'])
        self.assertFalse(cli_off.cover_moves)
        self.assertEqual(cli_off.development, 'off')

    def test_eval_coupled_seeds_mirror_symmetry(self):
        model = self.run_g if self.run_g is not None else self.tiny
        pool, teams = t95.pool_and_teams()
        seed = 500001
        tx, ty = teams[0], teams[18]
        infos = []
        for side in (0, 1):
            env = LadderBattleEnvV3(mode='meta_teams', team_pool=pool, use_pbrs=False, seed=seed)
            env.reset(seed=seed, team0=(ty if side else tx), team1=(tx if side else ty))
            subj_seed = seed + 777 - side * 131
            ag = s3.SearchAgentV3(model, depth=1, num_worlds=3, cover_moves=True, development='routes', seed=subj_seed)
            ag.reset()
            ag.select_action(env.game, side, env.tracker, env.legal_commands(side), deterministic=True)
            infos.append(ag.last_search_info)
        a, b = infos
        self.assertEqual(a['cmd'], b['cmd'])
        self.assertEqual(a['me_cmds'], b['me_cmds'])
        self.assertEqual(a['opp_cmds'], b['opp_cmds'])
        np.testing.assert_allclose(a['payoff_matrix'], b['payoff_matrix'], atol=0.0)
        self.assertEqual(a['route_info'], b['route_info'])

    def test_development96_weights_field_synergy_and_zero_leak(self):
        env = t95.fixture(next(q for q in t95.tasks() if q.goal == '空场成歌'), 0, t95.SEEDS[0])
        g = env.game
        # 费用权重随费用单调不减
        w0 = dev96.unit_weight(g, 0, 0)
        self.assertGreater(w0, 0.5)
        self.assertEqual(dev96.field_synergy(g, 0), 0.0)
        # 反对称性
        start = dev96.pair(g, 0)
        t95.step(env, 0, 'm3', 'm3')
        end = dev96.pair(g, 0)
        self.assertAlmostEqual(
            dev96.adjustment(start, end),
            -dev96.adjustment(start[::-1], end[::-1]),
            places=8,
        )
        # 零泄露：扰动敌方隐藏五维与 rng 后 snapshot/adjustment 不变
        g_mut = copy.deepcopy(g)
        g_mut.spec = (g_mut.spec[0], tuple(replace(p, attack=999, defense=1, magic=999, resist=1, speed=999, intimacy=100) for p in g_mut.spec[1]))
        g_mut.rng = random.Random(123456)
        self.assertEqual(dev96.pair(g, 0), dev96.pair(g_mut, 0))

    def test_all_registered_pets_compatible(self):
        names = sorted(pets.REGISTRY.keys())
        self.assertGreaterEqual(len(names), 160)
        cat = self.pool.catalog
        batch_size = 6
        for start in range(0, len(names), batch_size):
            chunk = names[start : start + batch_size]
            while len(chunk) < batch_size:
                chunk.append(names[len(chunk) % len(names)])
            team = [{'name': nm} for nm in chunk]
            t0 = self.pool.compile_team(team)
            t1 = self.pool.compile_team(team)
            env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, use_pbrs=False, seed=9800 + start)
            env.reset(seed=9800 + start, team0=t0, team1=t1)
            for s in (0, 1):
                for sl in range(6):
                    self.assertGreater(dev96.unit_weight(env.game, s, sl), 0.0)
                dev96.field_synergy(env.game, s)
                dev96.snapshot(env.game, s)
                dev96.milestones(env.game, s)
                r97.window(env.game, s)
        # 抽样跑 1 步默认 B98 SearchAgentV3 冒烟
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, use_pbrs=False, seed=9899)
        env.reset(seed=9899)
        ag = s3.SearchAgentV3(self.tiny, num_worlds=1, seed=9899)
        ag.reset()
        ag.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
        self.assertEqual(ag.last_search_info['sim_errs'], 0)

    def test_tactics98_all_certificates(self):
        self.assertEqual(len(t98.DISRUPTION_TASKS), 12)
        for task in t98.DISRUPTION_TASKS:
            for sd in t98.SEEDS98:
                for side in (0, 1):
                    with self.subTest(goal=task.goal, seed=sd, side=side):
                        t98.certificate98(task, side, sd)


if __name__ == '__main__':
    unittest.main()
