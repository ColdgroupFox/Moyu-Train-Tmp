from unittest import TestCase

import ladder
from extensions214 import cast_ground, clear_board


class SalemMarks(TestCase):
    def game(self, talent):
        p = ladder.load('塞勒姆', talent_id=talent, skills=(3810, 3811, 3812, 3813))
        q = ladder.load('厄影潘多拉')
        g = ladder.LadderGame([[p, q], [q, q]], seed=43)
        for team in g.battle.teams:
            for mate in team.members:
                mate.hp = mate.maximum = 6000
        return g, g.memory[0][0]

    def test_first_song_also_gives_melody(self):
        for talent, expected in [(118, 1), (119, 3)]:
            g, m = self.game(talent)
            m['charmed_targets'] = [0]
            g.step_fast('m1', 'm3')
            self.assertEqual((m['songs'], m['melody']), (1, expected))
            self.assertNotIn(0, m['charmed_targets'])
            for n in range(1, 4):
                g.step_fast('m3', 'm3')
                self.assertEqual(0 in m['charmed_targets'], n == 3)

    def test_zero_song_charm_before_conversion(self):
        g, m = self.game(118)
        m.update(charmed_targets=[0], melody=3)
        g.step_fast('m1', 'm3')
        self.assertEqual((m['songs'], m['melody'], m['charmed_targets']), (2, 1, []))

    def test_song_cap_keeps_melody(self):
        for talent in (118, 119):
            g, m = self.game(talent)
            m.update(songs=3, melody=6)
            g.step_fast('m3', 'm3')
            self.assertEqual((m['songs'], m['melody']), (3, 6))

    def test_early_clear_and_expiration(self):
        for talent, name in [(118, '阴雨'), (119, '乐园')]:
            g, m = self.game(talent)
            cast_ground(g, 1, name, 1, False)
            for _ in range(2):
                g.step_fast('m3', 'm3')
            self.assertFalse(g.common_field())
            self.assertEqual(m.get('songs', 0), 0)
            cast_ground(g, 1, name, 4, False)
            clear_board(g, '无条件')
            self.assertEqual(m['songs'], 1)

    def test_two_effective_weather_replacements(self):
        g, m = self.game(118)
        cast_ground(g, 1, '阴雨', 6, False)
        m['local']['yaojie_next_nebula'] = True
        g.step_fast('m2', 's1')
        self.assertEqual((g.common_field(), m['melody']), ('冰雹', 2))

    def test_four_turn_weather_exclusion(self):
        for skill, field in [('m2', '冰雹'), ('m3', '星云')]:
            g, m = self.game(119)
            m['local']['yaojie_next_nebula'] = skill == 'm3'
            g.step_fast(skill, 's1')
            self.assertEqual(g.common_field(), field)
            self.assertEqual(m.get('melody', 0), 0)

    def test_switch_keeps_marks_not_partial_progress(self):
        g, m = self.game(119)
        g.step_fast('m3', 'm3')
        m.update(songs=2, melody=1, charmed_targets=[1])
        g.step_fast('s1', 'm3')
        g.step_fast('s0', 'm3')
        self.assertEqual((m['songs'], m['melody'], m['charmed_targets']), (2, 1, [1]))
        self.assertEqual(m['local']['foe_stay_turns'], 0)

