from unittest import TestCase
from unittest.mock import patch

import ladder
from extensions214 import cast_ground


class SalemTiming(TestCase):
    def game(self, talent=119):
        p = ladder.load('塞勒姆', talent_id=talent, skills=(3810, 3811, 3812, 3814))
        g = ladder.LadderGame([[p], [ladder.load('厄影潘多拉'), ladder.load('塞勒姆')]], seed=43)
        g.battle.teams[0].front.maximum = 650
        g.battle.teams[0].front.hp = 50
        return g, g.memory[0][0]

    def test_heal_before_ordinary_melody(self):
        for field, start, skill, heal, left, songs in [
            ('沃土', 0, 'm0', 390, 1, 0),
            ('铁壁', 1, 'm0', 409, 2, 0),
            ('', 3, 'm0', 468, 0, 1),
            ('', 4, 'm0', 487, 1, 1),
            ('', 0, 'm3', 60, 1, 0),
            ('星云', 1, 'm0', 409, 1, 0),
        ]:
            with self.subTest(field=field, start=start, skill=skill):
                g, mem = self.game()
                mem['melody'] = start
                if field:
                    cast_ground(g, 1, field, 5, False)
                seen = []
                original = ladder.Cast.heal
                def observe(c, amount):
                    gain = original(c, amount)
                    if c.i == 0:
                        seen.append(gain)
                    return gain
                with patch.object(ladder.Cast, 'heal', observe):
                    g.step_fast(skill, 's1')
                self.assertEqual(seen, [heal])
                self.assertEqual((mem['melody'], mem.get('songs', 0)), (left, songs))
                self.assertEqual(g.battle.teams[0].front.stages.get('速度', 0), songs)

    def test_hail_nebula_hail_converts_once(self):
        g, mem = self.game(118)
        cast_ground(g, 1, '冰雹', 4, False)
        mem['melody'] = 1
        mem['local']['yaojie_next_nebula'] = True
        g.step_fast('m2', 's1')
        self.assertEqual((g.common_field(), mem['melody'], mem['songs']), ('冰雹', 0, 1))
        self.assertEqual(g.battle.teams[0].front.stages['速度'], 1)

    def test_failed_summons_and_same_weather_do_not_add(self):
        for field in ('沃土', '星云'):
            g, mem = self.game(118)
            cast_ground(g, 1, field, 6, False)
            mem.update(songs=3, melody=2)
            mem['local']['yaojie_next_nebula'] = True
            g.step_fast('m2', 's1')
            self.assertEqual(mem['songs'], 3)
            self.assertEqual(mem['melody'], 2 if field == '沃土' else 3)
