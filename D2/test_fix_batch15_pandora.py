from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

import ladder
from pets.pandora import PandoraPlugin


class PandoraFollow(TestCase):
    def test_actual_cast_including_first_slot(self):
        for active in (0, 2, None):
            with self.subTest(active=active):
                c = SimpleNamespace(follow=True, k=1, l=dict(cast=active, selected=3, last=3), restore=Mock())
                PandoraPlugin().skill_3913(c)
                if active is None:
                    c.restore.assert_not_called()
                else:
                    c.restore.assert_called_once_with(1, slots=[active])

    def test_follow_after_protection(self):
        pan = ladder.load('厄影潘多拉', skills=(3910, 3913, 3914, 3912))
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[pan, foe], [foe]], seed=42)
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum = 5000
        g.step('m1', 'm0')
        before = list(g.pp[0][0])
        g.step('m0', 'm0')
        self.assertEqual(list(g.pp[0][0])[:2], before[:2])
