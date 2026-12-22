"""1 费宠物 #16-20（协律迪莫、路西法、织魇帅帅、超强水晶巨人、岩鳞蜥蜴侠）专项测试。"""
from unittest import TestCase
import arena
import ladder


def _arena(pet0, pet1=ladder.DRAGON, *, seed=301, awake=True, skills0=None, extra0=None):
    cfg = arena.defaults()
    cfg['seed'] = seed
    p0 = dict(arena.build(pet0), awake=awake)
    if skills0:
        p0['skill_ids'] = skills0
    cfg['teams'][0] = [p0, arena.build(extra0 or ladder.INK)]
    cfg['teams'][1] = [arena.build(pet1), arena.build(ladder.PAN)]
    return arena.Arena(cfg)


class Test1CostBatch4(TestCase):
    def test_xielv_dimo_huiguang_and_replay(self):
        a = _arena('协律迪莫', seed=301, skills0=(3690, 3689, 1754, 2050))
        a.step('m0', 'm1')  # 辉光时域
        self.assertEqual(a.game.fields.weather.active, '雷暴')
        a.step('m1', 'm0')  # 协奏终章
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_lucifer_chenxing_and_replay(self):
        a = _arena('路西法', seed=302, skills0=(3669, 3670, 3671, 3672))
        self.assertTrue(a.game.info(0)[1].get('chenxing_state'))
        self.assertGreater(a.game.battle.teams[0].front.shield, 0)
        a.step('m0', 'm0')  # 堕落晨星
        self.assertEqual(a.game.fields.weather.active, '曙光')
        a.step('m2', 'm0')  # 炼狱铸权
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_zhiyan_shuaishuai_jiamian_and_replay(self):
        a = _arena('织魇帅帅', seed=303, skills0=(3665, 3666, 3667, 3668))
        a.step('m0', 'm1')  # 假面之邀
        self.assertEqual(a.game.fields.environment.active, '铁壁')
        a.step('m1', 'm0')  # 虚言妄语
        self.assertGreater(a.game.info(0)[1].get('huangyan', 0), 0)
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_shuijing_juren_jifa_and_replay(self):
        a = _arena('超强水晶巨人', seed=304, skills0=(3650, 3651, 3652, 1768), extra0='协律迪莫')
        self.assertEqual(a.game.info(0)[1].get('dianzi'), 1)
        a.step('m0', 'm0')  # 电荷跃迁
        self.assertEqual(a.game.fields.weather.active, '雷暴')
        a.step('m1', 'm0')  # 极矩耦合
        self.assertIsNotNone(a.game.info(1)[1]['local'].get('foe_dianzi'))
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_yanlin_xiyi_shoulie_and_replay(self):
        a = _arena('岩鳞蜥蜴侠', pet1=ladder.INK, seed=305, skills0=(3647, 3648, 3649, 1916))
        a.step('m0', 'm0')  # 狩猎本能（Batch 69：按 all.json 移除错误下限 80，记录值为实际受击总伤上限 120）
        self.assertIn('shoulie_rec', a.game.info(0)[1])
        self.assertLessEqual(a.game.info(0)[1]['shoulie_rec'], 120)
        a.step('m1', 'm1')  # 穿林箭
        self.assertEqual(a.game.fields.weather.active, '陨石')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])
