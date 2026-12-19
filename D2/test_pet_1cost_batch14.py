"""1 费宠物 #65-68（噬魂战龙王、魅影幽兰、灭却战龙王、苍翼天使）专项测试。"""
from unittest import TestCase
import arena
import ladder


def _arena(pet0, pet1=ladder.PAN, *, seed=805, awake=True):
    cfg = arena.defaults()
    cfg['seed'] = seed
    p0 = dict(arena.build(pet0), awake=awake)
    cfg['teams'][0] = [p0, arena.build(ladder.INK)]
    cfg['teams'][1] = [arena.build(pet1), arena.build(ladder.PAN)]
    return arena.Arena(cfg)


class Test1CostBatch14(TestCase):
    def test_shihun_zhanlongwang_hunshi(self):
        a = _arena('噬魂战龙王', seed=805)
        a.step('m0', 'm0')  # 魂逝龙息
        self.assertTrue(a.game.immune(0, '睡眠'))

    def test_meiying_youlan_ningshuang(self):
        a = _arena('魅影幽兰', seed=806)
        a.step('m0', 'm0')  # 凝霜
        self.assertTrue(a.game.immune(0, '睡眠'))

    def test_mieque_zhanlongwang_zhanhou(self):
        a = _arena('灭却战龙王', seed=807)
        a.step('m1', 'm0')  # 龙鳞战甲
        self.assertTrue(a.game.immune(0, '睡眠'))

    def test_cangyi_tianshi_zhongling_and_mingmu(self):
        a = _arena('苍翼天使', seed=808)
        a.step('m0', 'm0')  # 钟灵
        self.assertTrue(a.game.immune(0, '睡眠'))
        a.step('m1', 'm0')  # 明目
        self.assertLess(a.game.battle.teams[1].front.hp, a.game.battle.teams[1].front.maximum)
