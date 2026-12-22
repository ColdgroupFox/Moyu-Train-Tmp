"""上游时序：命中异常、旧标记和清场范围。"""
import unittest
import ladder
from unittest.mock import Mock
from extensions214 import cast_ground



def cast_for(name, sid, *, skills=None, allies=0):
    pet = ladder.load(name, skills=skills)
    foe = ladder.load('塞勒姆', skills=(3814, 3812, 3813, 3810))
    g = ladder.LadderGame([[pet] + [foe]*allies, [foe]], seed=40)
    s = next(s for s in pet.skills if s.sid == sid)
    g.selected = [pet.skills.index(s), 1]
    g.first = 0
    g.before = [0, 0]
    c = ladder.Cast(g, g.battle, 0, s, False, 1)
    c.delete = Mock()
    c.restore = Mock()
    c.field = Mock(return_value=False)
    return c



class UpstreamTests(unittest.TestCase):
    def test_poison_if_hit_and_not_immune(self):
        for immune in (False, True):
            c = cast_for('美狄亚', 2649)
            if immune:
                c.r['immune'] = c.turn + 1
            c.plugin.skill_2649(c)
            self.assertEqual('剧毒' in c.v.ticks, not immune)

    def test_miss_has_no_poison(self):
        c = cast_for('美狄亚', 2649)
        c.plugin.on_cast_miss(c)
        self.assertNotIn('剧毒', c.v.ticks)

    def test_first_stamp_does_not_summon(self):
        c = cast_for('巴哈姆特', 3270)
        c.m['gangqi'] = 6
        c.m['attack_counts'] = {'0': 1}
        c.plugin.on_cast_before_script(c, True)
        c.plugin.skill_3270(c)
        c.plugin.on_cast_after(c)
        self.assertEqual(c.m['gangqi_targets']['0'], 1)
        c.field.assert_not_called()

    def test_existing_stamp_summons(self):
        c = cast_for('巴哈姆特', 3270)
        c.m['gangqi_targets'] = {'0': 1}
        c.plugin.on_cast_before_script(c, True)
        c.plugin.skill_3270(c)
        c.field.assert_called_once_with('化境', 4)

    def test_huacai_preserves_weather_and_limit(self):
        for name, weather, active, count, cleared in [
            ('曙光', True, True, 0, False),
            ('乐园', False, True, 2, True),
            ('乐园', False, True, 3, False),
            ('乐园', False, False, 0, False),
        ]:
            with self.subTest(field=name, active=active, count=count):
                c = cast_for('云举瑶鹿', 2857)
                c.u.hp = c.u.maximum // 2
                c.m.update(tongling=active, huacai_clear_cnt=count)
                cast_ground(c.g, 0, name, 6, weather)
                self.assertEqual(c.g.common_field(), name)
                c.plugin.skill_2857(c)
                self.assertEqual(bool(c.g.common_field()), not cleared)
                self.assertEqual(c.m['huacai_clear_cnt'], count + int(cleared))
