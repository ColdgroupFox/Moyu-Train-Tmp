"""2 费宠物 #36-39, #41 单元测试：艾瑟丽贝、蹦天御尊、豪炎战神、立春、柴可司机。"""
from unittest import TestCase

import arena
import ladder


class TestPet2CostBatch8(TestCase):
    def test_aiselibei_fire_dance_and_self_destruct(self):
        cfg = arena.defaults()
        cfg['seed'] = 801
        cfg['teams'][0] = [
            dict(arena.build('艾瑟丽贝'), awake=True, skill_ids=(1805, 1808, 1807, 1806)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')
        self.assertGreaterEqual(a.game.info(1)[1]['local'].get('fire_dance', 0), 1)
        a.step('m1', 'm0')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_bengtian_yuzun_induce_and_replay(self):
        cfg = arena.defaults()
        cfg['seed'] = 802
        cfg['teams'][0] = [
            dict(arena.build('蹦天御尊'), skill_ids=(1756, 1758, 1757, 1755)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')
        a.step('m2', 'm0')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_haoyan_zhanshen_burn_delete_pp(self):
        cfg = arena.defaults()
        cfg['seed'] = 803
        cfg['teams'][0] = [
            dict(arena.build('豪炎战神'), awake=True, skill_ids=(2254, 2255, 2256, 2257)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m2', 'm0')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_lichun_and_chaike_siji_revive(self):
        cfg = arena.defaults()
        cfg['seed'] = 804
        cfg['teams'][0] = [
            arena.build('立春'),
            arena.build('柴可司机'),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.game.battle.teams[0].members[2].hp = 0
        a.step('m1', 'm0')
        self.assertGreater(a.game.battle.teams[0].members[2].hp, 0)
        a.game.battle.teams[0].members[2].hp = 0
        a.step('s1', 'm0')
        a.step('m0', 'm0')
        self.assertGreater(a.game.battle.teams[0].members[2].hp, 0)
        self.assertEqual(a.game.battle.teams[0].members[1].hp, 0)

    def test_shunshun_pair_all_six_skills_and_replay(self):
        cfg = arena.defaults()
        cfg['seed'] = 805
        cfg['teams'][0] = [
            dict(arena.build('普之舜舜'), skill_ids=(90003, 90002, 90001, 1410)),
            dict(arena.build('禁之舜舜'), skill_ids=(90003, 1342, 1410, 1369)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')  # 神圣庇护
        self.assertEqual(sum(a.game.battle.teams[0].front.stages.values()), 4)
        a.step('m1', 'm0')  # 守护之力
        a.step('m2', 'm0')  # 发牌
        a.step('m3', 'm0')  # 吸风饮露
        if 's1' in a.legal(0) and a.legal(1):
            a.step('s1', a.legal(1)[0])  # 切禁之舜舜
        if 'm1' in a.legal(0) and a.legal(1):
            a.step('m1', a.legal(1)[0])  # 超人射线
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])
