"""1 费宠物 #56-60（阿尔戈斯、赛施尔、超凡蔴球、圣域白狐、赫斯提亚）专项测试。"""
from unittest import TestCase
import arena
import ladder


def _arena(pet0, pet1=ladder.PAN, *, seed=706, awake=True):
    cfg = arena.defaults()
    cfg['seed'] = seed
    p0 = dict(arena.build(pet0), awake=awake)
    cfg['teams'][0] = [p0, arena.build(ladder.INK)]
    cfg['teams'][1] = [arena.build(pet1), arena.build(ladder.PAN)]
    return arena.Arena(cfg)


class Test1CostBatch12(TestCase):
    def test_aergesi_shield_and_nayun(self):
        a = _arena('阿尔戈斯', seed=706)
        a.step('m0', 'm0')  # 拏云翻霄 -> 镇岳蔽身叠盾
        self.assertGreater(a.game.battle.teams[0].front.shield, 0)
        self.assertTrue(a.game.immune(0, '睡眠'))

    def test_saishier_yuanyue_and_banyue(self):
        a = _arena('赛施尔', seed=707)
        a.step('m0', 'm0')  # 圆月佑
        self.assertEqual(a.game.pp[0][0][0], 0)
        self.assertGreater(a.game.battle.teams[0].front.shield, 0)

    def test_chaofan_maqiu_xingwu_and_songluo(self):
        a = _arena('超凡蔴球', seed=708)
        a.step('m0', 'm0')  # 超凡醒悟
        self.assertTrue(a.game.immune(0, '睡眠'))

    def test_shengyu_baihu_ziyang_and_yushou(self):
        a = _arena('圣域白狐', seed=709)
        a.step('m1', 'm0')  # 白狐御守
        self.assertTrue(a.game.immune(0, '睡眠'))
        self.assertEqual(a.game.battle.teams[0].front.shield, 150)

    def test_hesitiya_gawu_cover(self):
        a = _arena('赫斯提亚', seed=710)
        a.step('m0', 'm0')  # 尬舞
        self.assertTrue(a.game.info(0)[1].get('gawu_cover'))
        a.step('s1', 'm0')  # 换下赫斯提亚，由其替场下代承伤害
        self.assertEqual(a.game.battle.teams[0].active, 1)
