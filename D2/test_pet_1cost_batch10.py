"""1 费宠物 #46-50（戴安娜、斗战胜佛、晨曦凯露儿、伊冥、元夕白鄂）专项测试。"""
from unittest import TestCase
import arena
import ladder


def _arena(pet0, pet1=ladder.PAN, *, seed=606, awake=True):
    cfg = arena.defaults()
    cfg['seed'] = seed
    p0 = dict(arena.build(pet0), awake=awake)
    cfg['teams'][0] = [p0, arena.build(ladder.INK)]
    cfg['teams'][1] = [arena.build(pet1), arena.build(ladder.PAN)]
    return arena.Arena(cfg)


class Test1CostBatch10(TestCase):
    def test_daianna_yuning_and_qinghui(self):
        a = _arena('戴安娜', seed=606)
        a.step('m0', 'm0')  # 玉凝
        self.assertTrue(a.game.immune(0, '睡眠'))
        a.step('m1', 'm0')  # 清辉
        self.assertLess(a.game.battle.teams[1].front.hp, a.game.battle.teams[1].front.maximum)

    def test_douzhan_shengfo_dapin_and_jiuming(self):
        a = _arena('斗战胜佛', seed=607)
        a.step('m0', 'm0')  # 大品天仙决
        self.assertGreater(a.game.battle.teams[0].front.stages.get('攻击', 0), 0)
        a.step('m3', 'm0')  # 救命毫毛
        self.assertGreaterEqual(a.game.info(0)[1]['local'].get('jiuming_until_turn', -1), a.game.turn)
        # 致死锁 1 血后调用 game.heal 回复 50% 最大精力（1 + max_hp // 2，且受减疗影响）
        from segments import segment
        front = a.game.battle.teams[0].front
        a.game.info(0)[1]['local']['reduction'] = [50, a.game.turn + 2]
        segment(a.game, 0, front.hp + 500, source=1, enemy_skill=True)
        expected_heal = (front.maximum * 50 // 100) * 50 // 100
        self.assertEqual(front.hp, 1 + expected_heal)

    def test_chenxi_kailuer_forms(self):
        a = _arena('晨曦凯露儿', seed=608)
        a.step('m0', 'm0')  # 华景长明 -> 进入初阳形态且永久免控
        self.assertEqual(a.game.pp[0][0][0], 0)
        self.assertTrue(a.game.immune(0, '睡眠'))

    def test_yiming_dark_power_and_soul(self):
        a = _arena('伊冥', seed=609)
        a.step('m0', 'm0')  # 黑暗权能
        self.assertIsNotNone(a.game.team_no_crit[0])
        a.step('m1', 'm0')  # 冥刃汲魂
        self.assertLess(a.game.battle.teams[1].front.hp, a.game.battle.teams[1].front.maximum)

    def test_yuanxi_baie_xiguo(self):
        a = _arena('元夕白鄂', seed=610)
        a.step('m0', 'm0')  # 夕过境迁
        self.assertLess(a.game.pp[1][0][0], a.game.spec[1][0].skills[0].pp)
