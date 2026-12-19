"""1 费宠物 #1-5 单元测试：萝森米尔、烁戟锡拉、眠境艾拉、迪斯佩尔、倒牛奶柴可。"""
from unittest import TestCase

import arena
import ladder


class TestPet1CostBatch1(TestCase):
    def test_luosen_mier_petals_and_replay(self):
        cfg = arena.defaults()
        cfg['seed'] = 1001
        cfg['teams'][0] = [
            dict(arena.build('萝森米尔'), awake=True, skill_ids=(3942, 3943, 3944, 3945)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')
        a.step('m2', 'm0')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_shuoji_xila_hongcheng_and_shenying(self):
        cfg = arena.defaults()
        cfg['seed'] = 1002
        cfg['teams'][0] = [
            dict(arena.build('烁戟锡拉'), awake=True, skill_ids=(3931, 3933, 3932, 3934)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')
        a.step('m3', 'm0')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_mianjing_aila_dual_bloodline_and_garble(self):
        for tid in (72, 129):
            cfg = arena.defaults()
            cfg['seed'] = 1003 + tid
            cfg['teams'][0] = [
                dict(arena.build('眠境艾拉'), awake=True, talent_id=tid, skill_ids=(3920, 3921, 3922, 2985)),
                arena.build(ladder.INK),
            ]
            cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
            a = arena.Arena(cfg)
            a.step('m0', 'm0')
            a.step('m1', 'm0')
            self.assertGreaterEqual(a.game.info(1)[1].get('garble', 0), 1)
            self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_disipeier_lock_and_dage(self):
        cfg = arena.defaults()
        cfg['seed'] = 1004
        cfg['teams'][0] = [
            dict(arena.build('迪斯佩尔'), awake=True, skill_ids=(3907, 3908, 3909, 2399)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')
        self.assertTrue(a.game.memory[1][0].get('disi_locked'))
        a.step('m2', 'm0')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_daoniunai_chaike_barrier_and_chaihua(self):
        cfg = arena.defaults()
        cfg['seed'] = 1005
        cfg['teams'][0] = [
            dict(arena.build('倒牛奶柴可'), awake=True, skill_ids=(3901, 3902, 3903, 1426)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        self.assertGreaterEqual(a.game.battle.teams[0].front.shield, 100)
        a.step('m0', 'm0')
        a.step('m2', 'm0')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])
