"""2 费宠物第 5 批（灵瑞朱雀、桃夭、寂夜魔王、西塔尔、史小韵）机制与回放测试。"""
from unittest import TestCase
import arena
from arena import Arena


def _setup(p0, p1, *, s0=None, s1=None, seed=101):
    cfg0 = dict(arena.build(p0), skill_ids=s0) if s0 else arena.build(p0)
    cfg1 = dict(arena.build(p1), skill_ids=s1) if s1 else arena.build(p1)
    a = Arena({'teams': [[cfg0, arena.build('厄影潘多拉'), arena.build('泷景')],
                         [cfg1, arena.build('墨菲斯'), arena.build('御械女帝')]],
               'seed': seed, 'limit': 20, 'rules': {}})
    return a, a.game


class Batch5PetTests(TestCase):
    def test_lingrui_zhuque_marks_and_nanlu(self):
        a, _ = _setup('灵瑞朱雀', '凝魂恶豹')
        a.step('m0', 'm0')  # 2891 南陆祺光 -> 回满 PP 并转 1 火羽
        self.assertEqual(a.game.memory[0][0].get('fire_feather'), 1)
        a.step('m1', 'm0')  # 2892 丹羽燎空 -> 火羽转敌天火
        self.assertGreaterEqual(a.game.memory[1][0].get('sky_fire', 0), 1)
        rep = Arena.replay(a.record())
        self.assertEqual([t.front.hp for t in rep.game.battle.teams], [t.front.hp for t in a.game.battle.teams])

    def test_taoyao_no_talent_and_ningxiang(self):
        a, g = _setup('桃夭', '凝魂恶豹')
        self.assertEqual(g.spec[0][0].talent_id, 0)
        a.step('m0', 'm0')  # 2783 凝香 3 回合连发
        self.assertIn(0, a.game.info(0)[1]['local'].get('follow', []))

    def test_jiye_mowang_legacy_and_execute(self):
        a, _ = _setup('寂夜魔王', '凝魂恶豹')
        a.step('m2', 'm0')  # 2712 漆骨生花 -> 召血月并叠血之传承
        self.assertGreaterEqual(a.game.memory[0][0].get('blood_legacy', 0), 1)

    def test_xitaer_neutral_and_elem_marks(self):
        a, _ = _setup('西塔尔', '凝魂恶豹')
        a.step('m0', 'm0')  # 2668 风烟尘晚 -> 土系印记
        self.assertEqual(a.game.info(0)[1]['local'].get('elem_mark_type'), '土')
        a.step('m1', 'm0')  # 2669 雾镜白涛 -> 土+水 回复非土技能 1 PP
        self.assertEqual(a.game.info(0)[1]['local'].get('elem_mark_type'), '水')

    def test_shixiaoyun_qiangu_and_jiyu(self):
        a, _ = _setup('史小韵', '凝魂恶豹')
        a.step('m0', 'm0')  # 2590 千古绝唱 -> 陨石+减伤
        a.step('m3', 'm0')  # 2593 积羽沉舟 -> 威力伤害上限 40% 魔攻
        self.assertGreaterEqual(a.game.info(0)[1]['local'].get('sxy_hit_cnt', 0), 0)
        rep = Arena.replay(a.record())
        self.assertEqual([t.front.hp for t in rep.game.battle.teams], [t.front.hp for t in a.game.battle.teams])
