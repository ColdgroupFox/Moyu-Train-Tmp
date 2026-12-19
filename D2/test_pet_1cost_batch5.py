"""1 费宠物 #21-25（雾影灵仙、黑小虎、空灵糖心、轰鼓元帅、赤翼牦牛）专项测试。"""
from unittest import TestCase
import arena
import ladder


def _arena(pet0, pet1=ladder.PAN, *, seed=401, awake=True, skills0=None, talent_id=None):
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


class Test1CostBatch5(TestCase):
    def test_wuying_lingxian_and_replay(self):
        a = _arena('雾影灵仙', seed=401, skills0=(3634, 3631, 3632, 3633))
        a.step('m0', 'm0')  # 腾雾游空
        self.assertGreater(a.game.battle.teams[0].front.shield, 0)
        a.step('m3', 'm0')  # 浪涌虹流
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_heixiaohu_gongli_and_replay(self):
        a = _arena('黑小虎', seed=402, skills0=(3485, 3486, 3487, 3488))
        a.step('m0', 'm1')  # 吸星大法
        self.assertEqual(a.game.fields.weather.active, '血月')
        a.step('m2', 'm0')  # 黑虎掏心
        self.assertGreater(a.game.info(0)[1].get('gongli', 0), 0)
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_kongling_tangxin_candy_and_replay(self):
        a = _arena('空灵糖心', seed=403, skills0=(3473, 3474, 3475, 3186))
        a.step('m0', 'm0')  # 幽糖幻影
        self.assertGreater(a.game.info(0)[1]['local'].get('candy', 0), 0)
        a.step('m1', 'm0')  # 甜圈怒吼
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_honggu_yuanshuai_marks_and_replay(self):
        a = _arena('轰鼓元帅', seed=404, skills0=(3459, 3460, 3461, 1921))
        a.step('m0', 'm1')  # 平阵掣电
        self.assertEqual(a.game.fields.weather.active, '雷暴')
        a.step('m1', 'm0')  # 雷杼
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_chiyi_maoniu_nuhuo_and_replay(self):
        a = _arena('赤翼牦牛', seed=405, skills0=(3438, 3439, 3440, 3441))
        a.step('m0', 'm1')  # 纳火斩勘
        self.assertEqual(a.game.fields.weather.active, '暴晒')
        a.step('m1', 'm0')  # 焰影逐日
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])
