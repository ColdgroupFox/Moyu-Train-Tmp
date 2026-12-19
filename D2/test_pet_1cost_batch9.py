"""1 费宠物 #41-45（蓝漪水灵、福熙水灵、梦魇紫罗、神煜修罗王、揽月圣女）专项测试。"""
from unittest import TestCase
import arena
import ladder


def _arena(pet0, pet1=ladder.PAN, *, seed=601, awake=True):
    cfg = arena.defaults()
    cfg['seed'] = seed
    p0 = dict(arena.build(pet0), awake=awake)
    cfg['teams'][0] = [p0, arena.build(ladder.INK)]
    cfg['teams'][1] = [arena.build(pet1), arena.build(ladder.PAN)]
    return arena.Arena(cfg)


class Test1CostBatch9(TestCase):
    def test_lanyi_shuiling_store_and_charge(self):
        a = _arena('蓝漪水灵', seed=601)
        a.step('m0', 'm0')  # 雪浪琼觞
        self.assertEqual(a.game.pp[0][0][0], 0)
        a.step('m1', 'm0')  # 涸泽引泉 -> 回复储能 PP
        self.assertGreaterEqual(a.game.pp[0][0][0], 1)

    def test_fuxi_shuiling_store_and_charge(self):
        a = _arena('福熙水灵', seed=602)
        a.step('m0', 'm0')  # 福盈门
        self.assertEqual(a.game.pp[0][0][0], 0)
        a.step('m1', 'm0')  # 阖家欢
        self.assertGreaterEqual(a.game.pp[0][0][0], 1)

    def test_mengyan_ziluo_wuxing_and_hanyin(self):
        a = _arena('梦魇紫罗', seed=603)
        a.step('m0', 'm0')  # 无形铠甲
        self.assertTrue(a.game.immune(0, '睡眠'))
        a.step('m1', 'm0')  # 寒音萦绕
        self.assertLess(a.game.battle.teams[1].front.hp, a.game.battle.teams[1].front.maximum)

    def test_shenyu_xiuluowang_zhenyu_and_wubian(self):
        a = _arena('神煜修罗王', seed=604)
        a.step('m0', 'm0')  # 镇狱之力
        self.assertEqual(a.game.pp[0][0][0], 0)
        a.step('m1', 'm0')  # 无边业火 -> 回复镇狱之力 1 PP
        self.assertEqual(a.game.pp[0][0][0], 1)

    def test_lanyue_shengnv_feitian(self):
        a = _arena('揽月圣女', seed=605)
        a.step('m0', 'm0')  # 月影圣火
        self.assertEqual(a.game.info(0)[1].get('feitian', 0), 2)
