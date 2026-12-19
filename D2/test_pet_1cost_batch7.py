"""1 费宠物 #31-35（潞虹、娑儿、镇煞玄武、阿努拉尼、权天使·肆意）专项测试。"""
from unittest import TestCase
import arena
import ladder


def _arena(pet0, pet1=ladder.PAN, *, seed=501, awake=True, skills0=None, talent_id=None):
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


class Test1CostBatch7(TestCase):
    def test_luhong_yunqi_and_youlan(self):
        a = _arena('潞虹', seed=501)
        a.step('m0', 'm0')  # 云起雪飞
        self.assertEqual(a.game.common_field(), '')
        a.step('m2', 'm0')  # 幽兰
        self.assertEqual(a.game.common_field(), '')
        self.assertEqual(a.game.battle.teams[0].front.stages.get('魔攻', 0), 1)

    def test_suoer_dual_forms(self):
        a = _arena('娑儿', seed=502)
        a.step('m0', 'm0')  # 瘴满雾
        self.assertEqual(a.game.common_field(), '瘴气')
        self.assertTrue(a.game.battle.teams[0].front.defence.get('dot_keep_1'))
        a.step('m1', 'm0')  # 萌生枝
        self.assertEqual(a.game.common_field(), '芬芳')
        self.assertFalse(a.game.battle.teams[0].front.defence.get('dot_keep_1'))

    def test_zhensha_xuanwu_zhiming_and_yuandou(self):
        a = _arena('镇煞玄武', seed=503)
        a.step('m0', 'm0')  # 执明
        self.assertTrue(a.game.battle.teams[0].immune)
        a.step('m1', 'm0')  # 元斗
        self.assertGreaterEqual(a.game.info(1)[1].get('xingqiong', 0), 1)

    def test_anulani_youming_and_wangling(self):
        a = _arena('阿努拉尼', seed=504)
        a.step('m0', 'm0')  # 幽冥终章
        self.assertTrue(a.game.immune(0, '睡眠'))
        a.step('m1', 'm0')  # 亡灵续曲
        self.assertLess(a.game.battle.teams[1].front.hp, a.game.battle.teams[1].front.maximum)

    def test_quantianshi_siyi_qingxiao_and_pp_exhaust(self):
        a = _arena('权天使·肆意', seed=505)
        a.step('m0', 'm0')  # 青霄松风
        self.assertEqual(a.game.common_field(), '乐园')
        a.game.pp[0][0][0] = 0
        a.step('m1', 'm0')  # 飞宇云浮（青霄松风耗尽）
        self.assertTrue(a.game.immune(0, '睡眠'))
