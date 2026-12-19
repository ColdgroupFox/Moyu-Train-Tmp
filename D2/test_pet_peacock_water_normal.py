"""光明孔雀女王、汐纱水王、革凡普王专项回归测试。"""
from pathlib import Path
import sys
from unittest import TestCase

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import arena  # noqa: E402
import ladder  # noqa: E402


class PeacockWaterNormalTests(TestCase):
    def _game(self, left_specs, right_specs, *, seed=1):
        return ladder.LadderGame([left_specs, right_specs], seed=seed)

    def test_light_peacock_passive_bloodline_and_skills(self):
        p0 = ladder.load('光明孔雀女王', skills=(2477, 2478, 2479, 2483))
        p1 = ladder.load('汐纱水王')
        g = self._game([p0], [p1], seed=7)

        # 被动三免
        for st in ('睡眠', '冰冻', '麻醉'):
            self.assertTrue(g.immune(0, st))

        # 2477 苏生绽放：留魔攻/速度负向，连发 4 回合
        g.battle.teams[0].front.change('攻击', -1)
        g.battle.teams[0].front.change('速度', -1)
        g.battle.teams[0].front.hp -= 200
        g.step('m0', g.legal(1)[0])
        self.assertNotIn('攻击', g.battle.teams[0].front.stages)
        # 首回合 +1 速抵消 -1 速 -> 0
        self.assertEqual(g.battle.teams[0].front.stages.get('速度', 0), 0)
        # 主动使用技能清盾重算：0 强化 -> 65
        self.assertEqual(g.battle.teams[0].front.shield, 65)
        self.assertEqual(g.info(0)[1]['local']['susheng_step'], 1)
        self.assertEqual(len(g.info(0)[1]['local'].get('follow', ())), 3)

        # 第 2 回合带出：+1 速
        g.step('m1', 'm1')
        self.assertEqual(g.battle.teams[0].front.stages.get('速度', 0), 1)
        self.assertGreaterEqual(g.battle.teams[0].front.shield, 0)

        # 第 3、4 回合带出：-1 速
        g.step('m1', 'm1')
        self.assertEqual(g.battle.teams[0].front.stages.get('速度', 0), 0)
        g.step('m1', 'm1')
        self.assertEqual(g.battle.teams[0].front.stages.get('速度', 0), -1)

        # 2479 玄晖沐羽：无场主动用不触发免控且取消本技免控
        g2 = self._game([ladder.load('光明孔雀女王', skills=(2477, 2478, 2479, 2483))], [ladder.load('圣裁战龙王')], seed=9)
        g2.step('m2', 'm1')
        self.assertLess(g2.info(0)[1]['local'].get('immune', -1), g2.turn)

    def test_water_king_energy_bloodline_and_skills(self):
        p0 = ladder.load('汐纱水王', skills=(2245, 2248, 2246, 2247))
        ally = ladder.load('墨菲斯')
        p1 = ladder.load('圣裁战龙王')
        g = self._game([p0, ally], [p1], seed=11)

        # 被动七免
        for st in ('睡眠', '麻醉', '迷惑', '束缚', '烧伤', '寄生', '诅咒'):
            self.assertTrue(g.immune(0, st))

        # 血脉 <3 储能时使用其他技：全队回血 + 回 1 储能（满 4 上限）
        g.battle.teams[0].front.hp -= 100
        g.battle.teams[0].members[1].hp -= 100
        g.pp[0][0][0] = 2
        g.step('m1', g.legal(1)[0])
        # 2248 无正面强化额外回 1 储能 + 血脉回 1 储能 -> 4
        self.assertEqual(g.pp[0][0][0], 4)
        self.assertGreater(g.battle.teams[0].members[1].hp, g.battle.teams[0].members[1].maximum - 100)

        # 2245 碧天清晓：4 储能净化并给受净化队友回 PP 且清空储能
        g.pp[0][0][0] = 4
        g.pp[0][1][0] = 0
        g.pp[0][1][1] = 0
        g.battle.teams[0].front.ticks['中毒'] = 2
        g.battle.teams[0].members[1].ticks['烧伤'] = 2
        g.step('m0', g.legal(1)[0])
        self.assertEqual(g.pp[0][0][0], 0)
        self.assertGreater(g.pp[0][1][1], 0)
        self.assertGreaterEqual(g.info(0)[1]['local'].get('bitian_flat80', -1), g.turn)

        # 2248 灵渊移星：免疫冰冻时为下只登场宠提供护盾
        g2 = self._game([ladder.load('汐纱水王'), ladder.load('圣裁战龙王')], [ladder.load('汐纱水王')], seed=13)
        g2.step('m1', g2.legal(1)[0])
        self.assertGreater(g2.battle.teams[0].shared.get('next_entry_shield', 0), 0)
        g2.step('s1', g2.legal(1)[-1])
        self.assertGreaterEqual(g2.battle.teams[0].front.shield, 0)

    def test_normal_king_bloodline_dual_guard_and_fenjiao(self):
        p0 = ladder.load('革凡普王', skills=(2227, 2228, 2231, 2230))
        ally = ladder.load('圣裁战龙王')
        p1 = ladder.load('汐纱水王', skills=(2245, 2248, 2246, 2247))
        g = self._game([p0, ally], [p1], seed=17)

        # 2228 燕侠高志：血脉删对手变化技 2 PP（1+1）
        before_4 = g.pp[1][0][3]
        g.step('m1', 'm2')
        self.assertEqual(g.pp[1][0][0], 4)
        self.assertEqual(g.pp[1][0][3], before_4 - 2)
        self.assertGreaterEqual(g.info(0)[1]['local'].get('yanxia', -1), g.turn)

        # 2227 怀霜临云：终止燕侠高志并刷新护盾
        g.step('m0', g.legal(1)[0])
        self.assertLess(g.info(0)[1]['local'].get('yanxia', -1), g.turn)
        self.assertGreaterEqual(g.info(0)[1]['local'].get('huaishuang', -1), g.turn)
        self.assertGreater(g.battle.teams[0].front.shield, 0)

        # 2230 分蛟落雁：无强化时开启 4 回合防踢，提前换下延续至战斗结束
        g.step('m3', g.legal(1)[0])
        self.assertTrue(g.battle.teams[0].immune)
        self.assertIsNotNone(g.battle.teams[0].immune_left)
        g.step('s1', g.legal(1)[0])
        self.assertTrue(g.battle.teams[0].immune)
        self.assertIsNone(g.battle.teams[0].immune_left)

    def test_arena_deterministic_replay(self):
        for name in ('光明孔雀女王', '汐纱水王', '革凡普王'):
            with self.subTest(pet=name):
                cfg = arena.defaults()
                cfg['seed'] = 2026
                cfg['teams'][0] = [arena.build(name), arena.build('墨菲斯')]
                cfg['teams'][1] = [arena.build('厄影潘多拉'), arena.build('圣裁战龙王')]
                a = arena.Arena(cfg)
                for _ in range(6):
                    if a.observe()['outcome'] is not None:
                        break
                    a.step(a.legal(0)[0], a.legal(1)[0])
                rec = a.record()
                rep = arena.Arena.replay(rec)
                self.assertEqual(rep.observe()['battle'], a.observe()['battle'])
                self.assertEqual(rep.observe()['pp'], a.observe()['pp'])

    def test_normal_king_hanguang_asymmetric_board(self):
        nk = ladder.load('革凡普王')
        foe = ladder.load('朝曦冰夕')
        g = self._game([nk], [foe], seed=21)
        from extensions214 import cast_ground
        cast_ground(g, 0, '梦境', 5, True, only=0)
        g.step('m2', g.legal(1)[0])
        self.assertEqual(g.board.sides[0].name, '梦境')
        self.assertLess(g.info(0)[1]['local'].get('dodge', -1), g.turn)
