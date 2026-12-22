"""QQ Roco攻略 all.json 条款与实际战斗槽位。"""
import unittest
from unittest.mock import Mock
import ladder


def cast(name, sid, *, first=True, follow=False, skills=None):
    p = ladder.load(name, skills=skills) if skills else ladder.load(name)
    q = ladder.load('凌羽圣翼王')
    g = ladder.LadderGame([[p], [q]], seed=1)
    g.before = [0, 0]
    g.first = 0 if first else 1
    g.selected = [0, 0]
    g.info(1)[1]['local']['last'] = 2
    c = ladder.Cast(g, g.battle, 0, next(s for s in p.skills if s.sid == sid), follow, 1)
    c.out['check'] = {'hit': True}
    c.own[:] = [1] * 4
    c.enemy[:] = [5] * 4
    c.strike = Mock()
    return c


class Battle49(unittest.TestCase):
    def test_paradise_and_dream(self):
        for field, turns, deleted in [('乐园', 4, 1), ('梦境', 5, 2), ('乐园', 14, 3)]:
            with self.subTest(field=field, turns=turns):
                c = cast('卡利俄珀', 3353, skills=(3351,3350,3353,3349))
                c.g.common_field = lambda: field
                c.g.fields = Mock()
                c.g.fields.environment.rounds = turns
                c.plugin.skill_3353(c)
                c.plugin.on_cast_after(c)
                self.assertEqual(c.own, [2,1,1,1])
                self.assertEqual(c.enemy, [5-deleted]*4)
                self.assertNotIn('liujing_next_prio', c.l)

    def test_no_dream_split_timing_and_bonus(self):
        c = cast('卡利俄珀', 3353, skills=(3353,3350,3351,3349))
        c.field = Mock()
        c.plugin.skill_3353(c)
        self.assertEqual(c.own, [2,1,1,1])
        self.assertEqual(c.u.stages['魔攻'], 1)
        c.output = 280
        c.plugin.on_cast_after(c)
        c.field.assert_called_once_with('乐园', 5)
        c.strike.assert_called_once_with(200)
        self.assertEqual(c.own, [2]*4)
        self.assertTrue(c.l['liujing_next_prio'])
        c.plugin.on_cast_before_script(c, True)
        self.assertNotIn('liujing_next_prio', c.l)

    def test_iris_change_only(self):
        for slot, amount in [(0,2),(2,0)]:
            c = cast('伊莉斯', 3941)
            c.g.selected[1] = slot
            c.enemy[3] = 1
            c.plugin.skill_3941(c)
            self.assertEqual(c.enemy, [5-amount]*3+[max(0,1-amount)])
            self.assertEqual(c.own[1], 1+int(bool(amount)))

    def test_iris_extra_no_second_delete(self):
        c = cast('伊莉斯', 3941, follow=True)
        c.plugin.skill_3941(c)
        self.assertEqual(c.enemy, [5]*4)

    def test_white_mark_once_per_target(self):
        c = cast('砾尊狂狮', 3225)
        c.plugin.on_cast_before_script(c, True)
        c.plugin.on_cast_before_script(c, True)
        self.assertEqual(c.m['baiduo'], 1)
        c.field = Mock(return_value=True)
        c.plugin.skill_3225(c)
        self.assertEqual((c.m['baiduo'], c.enemy[2]), (1,4))

    def test_white_mark_floor(self):
        c = cast('砾尊狂狮', 3225)
        c.m['baiduo'] = 4
        c.plugin.on_cast_before_script(c, True)
        c.field = Mock(return_value=True)
        c.plugin.skill_3225(c)
        self.assertEqual((c.m['baiduo'], c.enemy[2]), (3,2))

    def test_wing_late_both_segments(self):
        for follow in (False,True):
            c = cast('凌羽圣翼王', 2572, first=False, follow=follow, skills=(2571,2573,2572,2570))
            c.l.update(previous=0, last=1)
            c.plugin.skill_2572(c)
            self.assertEqual(c.own, [1,1,1,2])
            self.assertEqual(c.enemy[2], 4)

    def test_wing_first_repeat_excludes_self(self):
        for prev, expected in [(2,[2,1,2,1]),(3,[2,1,1,1]),(None,[2,1,1,1])]:
            c = cast('凌羽圣翼王', 2572, follow=True)
            c.l.update(previous_cast=prev, last=1)
            c.plugin.skill_2572(c)
            self.assertEqual(c.own, expected)
            self.assertEqual(c.enemy[2], 3)

    def test_wing_early_miss(self):
        c = cast('凌羽圣翼王', 2572, follow=True)
        c.out['check']['hit'] = False
        c.plugin.skill_2572(c)
        self.assertEqual((c.own, c.enemy), ([1]*4,[5]*4))

    def test_wing_without_xingkong(self):
        c = cast('凌羽圣翼王', 2572, follow=True, skills=(2571,2573,2572,1565))
        c.l['previous_cast'] = 3
        c.plugin.skill_2572(c)
        self.assertEqual(c.own, [1]*4)

    def test_crystal_exhausted_only_on_follow(self):
        c = cast('雪莉再生机', 2624)
        c.plugin.skill_2624(c)
        self.assertNotIn('魔攻', c.a.stage_locks)
        self.assertIn('攻击', c.a.stage_locks)
        c.own[0] = 0
        c.follow = True
        c.l['shelly_overdrive'] = c.turn
        c.plugin.skill_2624(c)
        self.assertEqual(c.enemy, [5]*4)
        self.assertEqual(c.u.stages['魔攻'], 1)

    def test_frenzy_delete_and_store(self):
        c = cast('雪莉再生机', 2624)
        c.own[0] = 0
        c.u.stages.update({'魔攻':-2, '速度':-3, '攻击':2})
        c.plugin.skill_2624(c)
        self.assertEqual(c.l['jinyu_m'], 5)
        self.assertEqual(c.enemy[2], 1)
        c.l['previous_cast'] = c.k
        c.plugin.skill_2624(c)
        self.assertEqual(c.l['jinyu_m'], 5)
        c.follow = True
        c.plugin.skill_2624(c)
        self.assertEqual(c.u.stages['魔攻'], 4)
        self.assertNotIn('jinyu_m', c.l)

    def test_overdrive_before_first_hit(self):
        c = cast('雪莉再生机', 2624)
        c.l['shelly_overdrive'] = c.turn
        c.own[0] = 0
        c.plugin.skill_2624(c)
        self.assertEqual(c.l['jinyu_m'], 1)
        self.assertEqual(c.enemy[2], 2)
        c.follow = True
        c.plugin.skill_2624(c)
        self.assertEqual(c.enemy[2], 2)
        self.assertEqual(c.u.stages['魔攻'], 1)
