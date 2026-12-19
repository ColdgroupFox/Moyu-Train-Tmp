"""1 费宠物 #26-30（硕果格兰、激斗奎因、蜃海齿鲨、滟媚迪娜、虹霞翼虫）专项测试。"""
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


class Test1CostBatch6(TestCase):
    def test_shuoguo_gelan_seasons_and_replay(self):
        a = _arena('硕果格兰', seed=501, skills0=(3263, 3264, 3265, 3266))
        a.step('m0', 'm0')  # 春水淙淙
        a.step('m1', 'm0')  # 夏木阴阴
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_jidou_kuiyin_paodan_and_replay(self):
        a = _arena('激斗奎因', seed=502, skills0=(3251, 3252, 3253, 3185))
        a.step('m0', 'm0')  # 炮弹装载
        self.assertEqual(a.game.fields.environment.active, '芬芳')
        a.step('m2', 'm0')  # 炮无虚发
        self.assertEqual(a.game.pp[0][0][0], 0)
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_shenhai_chisha_hunt_and_replay(self):
        a = _arena('蜃海齿鲨', seed=503, skills0=(3248, 3249, 3250, 1550))
        a.step('m0', 'm0')  # 猎影秘术
        a.step('m1', 'm0')  # 蜃海秘技
        self.assertGreater(a.game.info(1)[1]['local'].get('hunt_mark', 0), 0)
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_yanmei_dina_jishui_and_replay(self):
        a = _arena('滟媚迪娜', seed=504, skills0=(3191, 3192, 3193, 1386))
        a.step('m0', 'm1')  # 积水成渊
        self.assertEqual(a.game.fields.weather.active, '阴雨')
        a.step('m1', 'm0')  # 夜涌狂澜
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_hongxia_yichong_lingbo_and_replay(self):
        a = _arena('虹霞翼虫', seed=505, skills0=(3187, 3188, 3189, 3190))
        a.step('m0', 'm0')  # 虹裳蜉羽
        a.step('m1', 'm0')  # 凌波弄影
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])
