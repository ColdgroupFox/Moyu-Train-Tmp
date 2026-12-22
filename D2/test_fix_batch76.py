"""Batch 76 回归测试：命中/必闪/致盲、天气环境、禁锢穿透与风林火山。"""
import unittest
from dataclasses import replace

import ladder
import field_core
from audit import Subject, Slot
from effects import Move, Accuracy
from extensions214 import cast_ground
from rules28 import field_damage
from test_fix_batch19 import make
import pets


def _cast(g, i, k, *, first=True, follow=False, j=None):
    if j is None:
        j = 1 - i
    g.first = i if first else j
    return ladder.Cast(g, g.battle, i, g.info(i)[0].skills[k], follow, j)


def _make_cast_pair(p0_name, p1_name, sid0, *, first=True, follow=False, skills0=None):
    p0 = ladder.load(p0_name, skills=skills0) if skills0 else ladder.load(p0_name)
    p1 = ladder.load(p1_name)
    g = ladder.LadderGame([[p0], [p1]], seed=1)
    k = next(i for i, s in enumerate(p0.skills) if s.sid == sid0)
    g.selected = [k, 0]
    return _cast(g, 0, k, first=first, follow=follow)


class TestBatch76(unittest.TestCase):
    def test_l3a_force_miss_1786_vs_ghost_is_invalid(self):
        base = ladder.load('华魇萌少')
        sids = tuple(s.sid for s in base.skills[:3]) + (1786,)
        c = _make_cast_pair('华魇萌少', '寂夜魔王', 1786, first=True, skills0=sids)
        c.v.types = ('幽灵',)
        out = c.run()
        self.assertFalse(out['check']['hit'])
        self.assertEqual(out['check']['reason'], '无效')
        self.assertFalse(out['check']['evaded'])

    def test_l3a_all_miss_until_not_overwritten(self):
        c = _make_cast_pair('戴安娜', '蓝漪水灵', ladder.load('戴安娜').skills[0].sid, first=True)
        c.s = replace(c.s, sure=False, target='对方', blind_over_sure=False)
        c.l['all_miss_until'] = c.turn + 1
        hit = c.check()
        self.assertFalse(hit)
        self.assertEqual(c.out['check']['reason'], '致盲')
        self.assertFalse(c.out['check']['evaded'])

    def test_l3b_614_vs_ice_is_invalid_and_advances_follow(self):
        p0 = ladder.load('超大双筒丁丁', skills=(3768, 3769, 3770, 614))
        p1 = ladder.load('蓝漪水灵')
        g = ladder.LadderGame([[p0], [p1]], seed=1)
        g.battle.teams[1].front.types = ('冰',)
        g.selected = [3, 0]
        c = _cast(g, 0, 3, first=True, follow=False)
        out = c.run()
        self.assertFalse(out['check']['hit'])
        self.assertEqual(out['check']['reason'], '无效')
        self.assertFalse(out['check']['evaded'])
        self.assertNotIn('bingtian_hits', c.l)

        # 续段遇冰系仍为无效，且通过 registered miss handler 推进 bingtian_hits
        c2 = _cast(g, 0, 3, first=True, follow=True)
        c2.l['bingtian_hits'] = 2
        out2 = c2.run()
        self.assertEqual(out2['check']['reason'], '无效')
        self.assertEqual(c2.l.get('bingtian_hits'), 3)

    def test_l2a_blind_overwrite_all_six_plugins(self):
        checked = 0
        for name, mod_sid, expected in [
            ('晨曦凯露儿', 2332, 3),
            ('碎镜冰龙王', 90053, 3),
            ('寂夜魔王', 2711, 3),
            ('雾影灵仙', 3631, 2),
            ('鬼魅雪影', 2386, 1),
            ('凌羽圣翼王', 2573, 3),
        ]:
            p = ladder.load(name)
            k = next(i for i, s in enumerate(p.skills) if s.sid == mod_sid)
            g = ladder.LadderGame([[p], [ladder.load('戴安娜')]], seed=1)
            g.selected = [k, 0]
            g.memory[1][0]['blind'] = {'0': 5}
            g.memory[0][0]['blind'] = {str(k): 5}
            if name == '寂夜魔王':
                g.hurt[0] = 50
            elif name == '鬼魅雪影':
                g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum // 3
                c = _cast(g, 0, k, first=True, follow=False)
                c.out['check'] = {'hit': True}
                pets.get_plugin(name).on_cast_after(c)
                self.assertEqual(g.memory[0][0]['blind'][str(k)], expected, name)
                checked += 1
                continue
            elif name == '凌羽圣翼王':
                g.battle.teams[1].front.ticks['混乱'] = 1
            elif name == '雾影灵仙':
                g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
            c = _cast(g, 0, k, first=True, follow=False)
            c.out['check'] = {'hit': True}
            pets.get_plugin(name).on_skill(c, mod_sid)
            self.assertEqual(g.memory[1][0]['blind']['0'], expected, name)
            checked += 1
        self.assertEqual(checked, 6)

    def test_na_luosen_mier_confine_pierces_reflect(self):
        p0 = ladder.load('萝森米尔')
        p1 = ladder.load('戴安娜')
        g = ladder.LadderGame([[p0], [p1]], seed=1)
        cast_ground(g, 0, '芬芳', 12, True)
        k = next(i for i, s in enumerate(p0.skills) if s.sid == 3945)
        g.selected = [k, 0]
        c = _cast(g, 0, k, first=True, follow=False)
        c.j = 0  # 模拟反射/混乱改写目标为自身
        pets.get_plugin('萝森米尔').on_skill(c, 3945)
        self.assertGreaterEqual(g.battle.confined[1], 1)
        self.assertEqual(g.battle.confined[0], 0)

    def test_l1a_dodge_types_and_martial_perfect(self):
        # 必闪不拦对自身非必中变化技；必闪后手与属性闪避拦截
        _, d_turn = Move(1, 1).cast(target='自身', accuracy=Accuracy(extrapolate=True), dodge='必闪', later=True)
        _, d_later = Move(1, 1).cast(target='自身', accuracy=Accuracy(extrapolate=True), dodge='闪避后手', later=True)
        _, d_elem = Move(1, 1).cast(target='自身', accuracy=Accuracy(extrapolate=True), elemental=True)
        self.assertTrue(d_turn['hit'])
        self.assertFalse(d_later['hit'])
        self.assertFalse(d_elem['hit'])

        # legacy_later 仅拦对敌
        c_self = make('帽兜小玉', 3983)
        c_self.s = replace(c_self.s, sure=False)
        c_self.r['legacy_later'] = c_self.turn
        c_self.first = False
        self.assertTrue(c_self.check())

        # 化境仍按武系宠物判定（ladder.py:1041 未改动）
        g = ladder.LadderGame([[ladder.load('乾坤武圣')], [ladder.load('戴安娜')]], seed=1)
        cast_ground(g, 0, '化境', 4, True)
        p0 = g.spec[0][0]
        self.assertIn('武', p0.types)
        c = _cast(g, 0, 0, first=True, follow=False)
        c.s = replace(c.s, sure=False, element='普通', target='对方', base_accuracy=10)
        self.assertTrue(c.check())
        self.assertEqual(c.out['check']['reason'], '无概率闪避')

    def test_m3a_volcano_triggers_on_any_active_hit(self):
        g = ladder.LadderGame([[ladder.load('戴安娜')], [ladder.load('蓝漪水灵')]], seed=1)
        cast_ground(g, 0, '风林火山', 4, True)
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum - 500
        c = _cast(g, 0, 0, first=True, follow=False)
        c.out.update(declared_target='对方', check={'hit': True, 'reason': '命中'})
        # 非威力技命中也应标记 volcano
        field_core.volcano_mark(c, True)
        self.assertTrue(getattr(c, 'volcano', False))
        self.assertEqual(field_core.volcano_loss(c), 100)

        # 未命中/自身/续段/无效不触发
        for kw in [
            dict(follow=True, hit=True, target='对方', reason='命中'),
            dict(follow=False, hit=False, target='对方', reason='闪避'),
            dict(follow=False, hit=True, target='自身', reason='命中'),
            dict(follow=False, hit=True, target='对方', reason='无效'),
        ]:
            cx = _cast(g, 0, 0, first=True, follow=kw['follow'])
            cx.out.update(declared_target=kw['target'], check={'hit': kw['hit'], 'reason': kw['reason']})
            field_core.volcano_mark(cx, kw['hit'])
            self.assertFalse(getattr(cx, 'volcano', False))

        # 神火 15% 上限 200
        g.battle.teams[1].front.types = ('神火',)
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum - 1000
        self.assertEqual(field_core.volcano_loss(c), 150)

    def test_m2a_zhiyan_ignores_locked_field(self):
        g = ladder.LadderGame([[ladder.load('织魇帅帅')], [ladder.load('戴安娜')]], seed=1)
        g.fields = replace(g.fields, weather=Slot('暴晒', 5, locked=True), environment=Slot())
        pet, mem = g.info(0)
        pets.get_plugin('织魇帅帅').on_round_prepare(g, 0, pet, mem)
        self.assertEqual(mem['local']['cur_f_rounds'], 0)

    def test_m1a_field_damage_reduction_rounds_up(self):
        src = Subject(100, 100)
        dst = Subject(100, 100)
        self.assertEqual(field_damage(1, '暴晒', '水', src, dst), 1)
        self.assertEqual(field_damage(101, '阴雨', '火', src, dst), 61)
        self.assertEqual(field_damage(101, '暴晒', '火', src, dst), 141)


if __name__ == '__main__':
    unittest.main()
