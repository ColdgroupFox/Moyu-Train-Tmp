import unittest
from fractions import Fraction
from unittest.mock import Mock
from effects import Accuracy, Move
from replay import NeedEvidence


class AccuracyTests(unittest.TestCase):
    move = Move(1, 1)

    def test_equal_or_better(self):
        rng = Mock()
        for gear in (185, 186):
            _, r = self.move.cast(accuracy=Accuracy(gear, 185), rng=rng)
            self.assertTrue(r['hit'])
            self.assertEqual(r['probability'], 1)
        rng.randrange.assert_not_called()

    def test_one_point_short(self):
        self.assertEqual(Accuracy(184, 185).probability(), Fraction(634, 635))

    def test_stages(self):
        self.assertEqual(Accuracy(dodge_stage=1).probability(), Fraction(3, 4))
        self.assertEqual(Accuracy(hit_stage=1,dodge_stage=2).probability(), Fraction(9, 10))

    def test_exact_sampling(self):
        rng = Mock()
        rng.randrange.side_effect = range(127)
        results = [self.move.cast(accuracy=Accuracy(0,185), rng=rng,
                                  independent=['删除PP'])[1] for _ in range(127)]
        self.assertEqual(sum(r['hit'] for r in results), 90)
        self.assertEqual(results[-1]['guaranteed_parts'], ['删除PP'])
        rng.randrange.assert_called_with(127)

    def test_priority(self):
        a = Accuracy()
        self.assertFalse(self.move.cast(accuracy=a, observed=False)[1]['hit'])
        self.assertFalse(self.move.cast(accuracy=a, dodge='必闪')[1]['hit'])
        self.assertFalse(Move(1,1,blind=1).cast(accuracy=a)[1]['hit'])
        self.assertTrue(self.move.cast(accuracy=a, sure=True, dodge='必闪')[1]['hit'])

    def test_limits(self):
        for a in (Accuracy(hit_stage=-1), Accuracy(dodge_stage=-1)):
            self.assertRaises(NeedEvidence, self.move.cast, accuracy=a)
            self.assertTrue(self.move.cast(accuracy=a, observed=True)[1]['hit'])
        for a in (Accuracy(-1), Accuracy(dodge_stage=7), Accuracy(hit_stage=True)):
            self.assertRaises(ValueError, a.probability)
        self.assertRaises(NeedEvidence, self.move.cast, accuracy=Accuracy(), target='自身')

    def test_target_scope(self):
        rng = Mock()
        rng.randrange.return_value = 99
        _, r = self.move.cast(target='全场', accuracy=Accuracy(dodge_stage=1, extrapolate=True), rng=rng)
        self.assertFalse(r['hit'])
        _, r = self.move.cast(target='自身', accuracy=Accuracy(dodge_stage=6, hit_gear=0, dodge_gear=185, extrapolate=True), status_move=True)
        self.assertTrue(r['hit'])
        _, r = self.move.cast(target='自身', accuracy=Accuracy(base=80, extrapolate=True), rng=rng, status_move=True)
        self.assertFalse(r['hit'])
        _, r = self.move.cast(target='自身', accuracy=Accuracy(dodge_stage=1, extrapolate=True), rng=rng, status_move=False)
        self.assertFalse(r['hit'])
