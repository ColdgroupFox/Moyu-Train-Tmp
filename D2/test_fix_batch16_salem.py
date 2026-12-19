from unittest import TestCase
from dataclasses import replace

import ladder
from extensions214 import cast_ground


class SalemTiming(TestCase):
    def game(self, talent=119):
        p = ladder.load('塞勒姆', talent_id=talent, skills=(3814, 3812, 3813, 3810))
        q = replace(ladder.load('厄影潘多拉'), awake=False)
        g = ladder.LadderGame([[p], [q, q]], seed=43)
        for foe in g.battle.teams[1].members:
            foe.hp = foe.maximum = 5000
        return g

    def test_third_natural_round_already_refunds_and_starts_follow(self):
        for talent in (118, 119):
            with self.subTest(talent=talent):
                g = self.game(talent)
                g.pp[0][0][3] = 3
                for _ in range(2):
                    g.step('m2', 'm3')
                    self.assertEqual(g.pp[0][0][3], 3)
                g.step('m2', 'm3')
                self.assertEqual(g.pp[0][0][3], 4)
                self.assertIn(2, g.memory[0][0]['local']['follow'])

    def test_switch_does_not_count_as_full_round_for_incoming_pet(self):
        g = self.game()
        g.step('m3', 's1')
        for _ in range(2):
            g.step('m2', 'm3')
        self.assertNotIn(1, g.memory[0][0].get('charmed_targets', []))
        g.step('m2', 'm3')
        self.assertIn(1, g.memory[0][0]['charmed_targets'])

    def test_first_liuyun_leaves_hail_and_spends_pending_nebula(self):
        g = self.game(118)
        cast_ground(g, 1, '阴雨', 6, False)
        loc = g.memory[0][0]['local']
        loc['yaojie_next_nebula'] = True
        g.step('m1', 's1')
        self.assertEqual(g.fields.weather.active, '冰雹')
        self.assertFalse(loc.get('yaojie_nebula_armed'))

