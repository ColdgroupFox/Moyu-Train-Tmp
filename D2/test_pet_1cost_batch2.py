"""1 费宠物 #6-10 单元测试：大鼻子叮咚、蓝漪水灵·醇梦、冥光绮涟、皓月洛神、荷裳仙灵。"""
from unittest import TestCase

import arena
import ladder


class TestPet1CostBatch2(TestCase):
    def test_dabizi_dingdong_oath_and_replay(self):
        cfg = arena.defaults()
        cfg['seed'] = 1006
        cfg['teams'][0] = [
            dict(arena.build('大鼻子叮咚'), awake=True, skill_ids=(3890, 3891, 3892, 3893)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')
        a.step('m1', 'm0')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_lanyi_chunmeng_juice_and_replay(self):
        cfg = arena.defaults()
        cfg['seed'] = 1007
        cfg['teams'][0] = [
            dict(arena.build('蓝漪水灵·醇梦'), skill_ids=(3867, 3866, 3868, 3869)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')
        a.step('m2', 'm0')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_mingguang_qilian_toxin_and_replay(self):
        cfg = arena.defaults()
        cfg['seed'] = 1008
        cfg['teams'][0] = [
            dict(arena.build('冥光绮涟'), skill_ids=(3863, 3864, 3865, 1912)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')
        a.step('m1', 'm0')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_haoyue_luoshen_yuehua_and_replay(self):
        cfg = arena.defaults()
        cfg['seed'] = 1009
        cfg['teams'][0] = [
            dict(arena.build('皓月洛神'), skill_ids=(3850, 3851, 1798, 2455)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')
        a.step('m1', 'm0')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_heshang_xianling_lotus_and_replay(self):
        cfg = arena.defaults()
        cfg['seed'] = 1010
        cfg['teams'][0] = [
            dict(arena.build('荷裳仙灵'), awake=True, skill_ids=(3820, 3821, 3822, 2725)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')
        self.assertGreaterEqual(a.game.battle.teams[0].front.shield, 120)
        a.step('m2', 'm0')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])
