"""1 费宠物 #11-15（恶灵总长、幻梦天使、橙阳庆灵、绿藤协灵、爱丽赛亚）专项测试。"""
from unittest import TestCase
import arena
import ladder


def _arena(pet0, pet1=ladder.DRAGON, *, seed=101, awake=True, skills0=None, extra0=None):
    cfg = arena.defaults()
    cfg['seed'] = seed
    p0 = dict(arena.build(pet0), awake=awake)
    if skills0:
        p0['skill_ids'] = skills0
    cfg['teams'][0] = [p0, arena.build(extra0 or ladder.INK)]
    cfg['teams'][1] = [arena.build(pet1), arena.build(ladder.PAN)]
    return arena.Arena(cfg)


class Test1CostBatch3(TestCase):
    def test_eling_zongzhang_bini_and_replay(self):
        a = _arena('恶灵总长', seed=201, skills0=(3817, 3818, 3819, 3008))
        a.step('m0', 'm1')  # 狱车囚界
        self.assertEqual(a.game.fields.weather.active, '血月')
        a.step('m1', 'm0')  # 烙轨链
        a.step('m2', 'm0')  # 骸灵贯穿
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_huanmeng_tianshi_longyin_and_replay(self):
        a = _arena('幻梦天使', seed=202, skills0=(3778, 3779, 3780, 1700))
        a.step('m0', 'm1')  # 龙吟侔天
        self.assertEqual(a.game.fields.environment.active, '乐园')
        a.step('m1', 'm0')  # 裂镜幻爪
        a.step('m3', 'm0')  # 幻化重影
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_chengyang_qingling_qingdian_and_replay(self):
        a = _arena('橙阳庆灵', seed=203, skills0=(3772, 3773, 3774, 1650))
        a.step('m0', 'm0')  # 舞动时刻
        a.step('m2', 'm0')  # 丰稔庆典
        self.assertEqual(a.game.info(0)[1]['local'].get('qingdian'), 1)
        a.step('m3', 'm0')  # 残焰幻影
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_lvteng_xieling_yanzou_and_replay(self):
        a = _arena('绿藤协灵', seed=204, skills0=(3754, 3755, 3756, 2880))
        a.step('m0', 'm1')  # 鸣音瑞禾
        self.assertGreater(a.game.battle.teams[0].front.shield, 0)
        a.step('m1', 'm1')  # 号角怀丰
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_ailisaiya_shilun_and_replay(self):
        a = _arena('爱丽赛亚', seed=205, skills0=(3699, 3700, 3701, 216))
        a.step('m0', 'm1')  # 蹁若棄云
        self.assertEqual(a.game.fields.environment.active, '迷宫')
        a.step('m2', 'm0')  # 裁光匿影
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])
