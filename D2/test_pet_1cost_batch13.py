"""1 费宠物 #61-64（极丶先锋君主、星耀独角兽、立夏、西圣兽白鄂）专项测试。"""
from unittest import TestCase
import arena
import ladder


def _arena(pet0, pet1=ladder.PAN, *, seed=801, awake=True):
    cfg = arena.defaults()
    cfg['seed'] = seed
    p0 = dict(arena.build(pet0), awake=awake)
    cfg['teams'][0] = [p0, arena.build(ladder.INK)]
    cfg['teams'][1] = [arena.build(pet1), arena.build(ladder.PAN)]
    return arena.Arena(cfg)


class Test1CostBatch13(TestCase):
    def test_xianfeng_junzhu_forms(self):
        a = _arena('极丶先锋君主', seed=801)
        a.step('m0', 'm0')  # 白与黑 -> PP变9(奇数)->恶魔形态
        a.step('m2', 'm0')  # 因与果 (恶魔形态必中追固伤)
        self.assertLess(a.game.battle.teams[1].front.hp, a.game.battle.teams[1].front.maximum)

    def test_xingyao_dujiaoshou_shengyao(self):
        a = _arena('星耀独角兽', seed=802)
        a.step('m0', 'm0')  # 圣耀星翼
        self.assertTrue(a.game.immune(0, '睡眠'))

    def test_lixia_nanke_and_jinghua(self):
        a = _arena('立夏', seed=803)
        a.step('m0', 'm0')  # 南柯一梦
        self.assertEqual(a.game.common_field(), '梦境')

    def test_xishengshou_baie_baiyu(self):
        a = _arena('西圣兽白鄂', seed=804)
        a.step('m0', 'm0')  # 白羽虎啸
        self.assertEqual(a.game.battle.teams[0].front.stages.get('攻击', 0), 2)
        self.assertTrue(a.game.immune(0, '睡眠'))
