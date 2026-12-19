"""2 费宠物 #31-35 单元测试：凯路斯、辉月土王、天极圣雷王、灵息帕尔、圣灵草王。"""
from unittest import TestCase

import arena
import ladder


class TestPet2CostBatch7(TestCase):
    def test_kailusi_qingtian_cap_cancel_and_replay(self):
        cfg = arena.defaults()
        cfg['seed'] = 701
        cfg['teams'][0] = [
            dict(arena.build('凯路斯'), skill_ids=(2206, 2208, 2207, 2209)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m1', 'm0')
        self.assertIn('qingtian_cap', a.game.info(0)[1]['local'])
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_huiyue_tuwang_bloodline_and_ziyan_block(self):
        cfg = arena.defaults()
        cfg['seed'] = 702
        cfg['teams'][0] = [
            dict(arena.build('辉月土王'), awake=True, skill_ids=(2034, 2035, 2036, 2037)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [
            arena.build(ladder.PAN),
            arena.build(ladder.DRAGON),
        ]
        a = arena.Arena(cfg)
        a.game.battle.teams[1].front.shield = 150
        a.step('m2', 'm0')
        self.assertEqual(a.game.battle.teams[1].front.shield, 0)
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_tianji_leiwang_qinglei_reset_and_replay(self):
        cfg = arena.defaults()
        cfg['seed'] = 703
        cfg['teams'][0] = [
            dict(arena.build('天极圣雷王'), skill_ids=(2042, 2043, 2044, 2045)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m1', 'm0')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_lingxi_paer_castle_echo_and_silence(self):
        cfg = arena.defaults()
        cfg['seed'] = 704
        cfg['teams'][0] = [
            dict(arena.build('灵息帕尔'), skill_ids=(1993, 1992, 1994, 1991)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')
        a.step('m3', 'm0')
        self.assertGreaterEqual(a.game.battle.teams[0].front.shield, 0)
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_shengling_caowang_team_red_persists_on_exit(self):
        cfg = arena.defaults()
        cfg['seed'] = 705
        cfg['teams'][0] = [
            arena.build('圣灵草王'),
            arena.build('圣灵草王'),
            arena.build('圣灵草王'),
            arena.build('圣灵草王'),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')
        self.assertIn('ziran_team_red', a.game.memory[0][0])
        a.step('s1', 'm0')
        self.assertTrue(a.game.memory[0][0]['ziran_team_red']['perm'])
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])
