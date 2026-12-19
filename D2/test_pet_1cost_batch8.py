"""1 费宠物 #36-40（梅花德尔勒、超大双筒丁丁、王牌灵猫、冬瓜吨吨、雷嘉）专项测试。"""
from unittest import TestCase
import arena
import ladder


def _arena(pet0, pet1=ladder.PAN, *, seed=506, awake=True, skills0=None, talent_id=None):
    cfg = arena.defaults()
    cfg['seed'] = seed
    p0 = dict(arena.build(pet0), awake=awake)
    if skills0:
        p0['skill_ids'] = skills0
    if talent_id is not None:
        p0['talent_id'] = talent_id
    cfg['teams'][0] = [p0, arena.build(ladder.INK)]
    cfg['teams'][1] = [arena.build(pet1), arena.build(ladder.PAN)]
    return arena.Arena(cfg)


class Test1CostBatch8(TestCase):
    def test_meihua_deerle_shenshi_and_wangpai(self):
        a = _arena('梅花德尔勒', seed=506)
        a.step('m0', 'm0')  # 绅士剑舞
        self.assertEqual(a.game.common_field(), '芬芳')
        a.step('m1', 'm0')  # 王牌突刺 (PP=10 -> 额外损3PP)
        self.assertTrue(a.game.info(0)[1]['local'].get('shenshi_half_active'))

    def test_shuangtong_dingding_dual_talents(self):
        a1 = _arena('超大双筒丁丁', seed=507, talent_id=60)
        self.assertEqual(a1.game.spec[0][0].talent_id, 60)
        a2 = _arena('超大双筒丁丁', seed=507, talent_id=115)
        self.assertEqual(a2.game.spec[0][0].talent_id, 115)
        a2.step('m0', 'm0')  # 柠檬吹雪
        self.assertEqual(a2.game.common_field(), '乐园')

    def test_wangpai_lingmao_toushou_and_haoqiu(self):
        a = _arena('王牌灵猫', seed=508)
        a.step('m0', 'm0')  # 王牌投手
        self.assertEqual(a.game.common_field(), '芬芳')
        a.step('m1', 'm0')  # 好球
        self.assertTrue(a.game.immune(0, '睡眠'))

    def test_donggua_dundun_guatian_meteor(self):
        a = _arena('冬瓜吨吨', seed=509)
        a.step('m0', 'm0')  # 瓜田石阵
        self.assertEqual(a.game.common_field(), '芬芳')
        a.step('m1', 'm0')  # 饭瓜流弹 (非芬芳环境下瓜田石阵触发陨石)
        self.assertIn(a.game.common_field(), ('乐园', '陨石'))

    def test_leijia_yaoguang_thunder_boost(self):
        a = _arena('雷嘉', seed=510)
        a.step('m0', 'm0')  # 瑶光启明
        self.assertEqual(a.game.common_field(), '乐园')
        self.assertTrue(a.game.immune(0, '睡眠'))
