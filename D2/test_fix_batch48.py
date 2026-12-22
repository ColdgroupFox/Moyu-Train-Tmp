"""三费双视角第 4 批。独立小局面，不需要录像包。"""
import unittest
from types import SimpleNamespace as NS

import ladder
from pets.anmailun import AnmailunPlugin
from phases import sustain
from replay_diff_audit import _expire_skipped_yanxia


def game(left, right):
    return ladder.LadderGame([[ladder.load(name) for name in team]
                              for team in (left, right)], seed=1)


class WaterAndShelly(unittest.TestCase):
    def water(self, incoming):
        g = game(['汐纱水王'], ['革凡普王', incoming])
        g.pp[0][0] = [0, 4, 4, 4]
        g.step('m3', 's1')
        return g.pp[0][0], g.battle.teams[1].shared.get('next_entry_extra_pp', False)

    def test_both_immunities_only_blood_restores_energy(self):
        self.assertEqual(self.water('雪莉再生机'), ([1, 4, 4, 3], False))

    def test_ice_without_sleep_restores_current_slot_too(self):
        self.assertEqual(self.water('碎镜冰龙王'), ([1, 5, 5, 4], True))

    def test_two_missing_immunities_restore_twice_not_energy(self):
        self.assertEqual(self.water('云举瑶鹿'), ([1, 6, 6, 5], True))

    def test_pressure_exit_keeps_current_payment_only(self):
        g = game(['雪莉再生机', '云举瑶鹿'], ['汐纱水王'])
        g.step('m1', 'm3')
        self.assertEqual(g.info(1)[1]['local']['last_pay_spent'], 1)
        g.step('s1', 'm3')
        self.assertEqual(g.info(1)[1]['local']['last_pay_spent'], 2)
        g.step('m0', 'm3')
        self.assertEqual(g.info(1)[1]['local']['last_pay_spent'], 1)

    def test_pressure_uses_actual_slot_and_four_turn_window(self):
        p = ladder.load('雪莉再生机', skills=(2625, 2624, 2623, 2622))
        g = ladder.LadderGame([[p], [ladder.load('汐纱水王')]], seed=1)
        g.step('m2', 'm3')
        task = g.info(0)[1]['local']['pressure_tasks']['2']
        self.assertEqual(task['ends'], [task['applied'] + 4])
        self.assertTrue(task['clear_on_caster_exit'])


class SandAndDeer(unittest.TestCase):
    def attack(self, count, active=True):
        p = ladder.load('安麦伦', skills=(3405, 3404, 3410, 3402))
        g = ladder.LadderGame([[p], [ladder.load('圣裁战龙王'), ladder.load('汐纱水王')]], seed=1)
        g.pp[0][0] = [7, 9, 7, 1]
        g.info(0)[1]['shajin'] = count
        if active:
            sustain(g.info(0)[1]['local'], 'hanhai', 6, 3, g.turn)
        g.step('m0', 's1')
        return g.pp[0][0]

    def test_distinct_restore_sources(self):
        self.assertEqual(self.attack(5), [7, 11, 8, 2])
        self.assertEqual(self.attack(3), [6, 10, 8, 3])
        self.assertEqual(self.attack(5, False), [6, 10, 8, 5])

    def test_hanhai_samples_before_hit_then_restores_after_fixed(self):
        p = AnmailunPlugin()
        events = []
        c = NS(p=NS(awake=False, skills=[NS(sid=i) for i in (3402, 3405, 3404, 3410)]),
               key=3405, k=1, i=0, j=1, s=NS(category='物理', element='土'),
               m={'shajin': 5}, l={'hanhai': 3}, turn=2, output=100, follow=False,
               u=NS(stages={'攻击': 2}, change=lambda *args: events.append(args)),
               v=NS(hp=300), strike=lambda value: events.append(value),
               restore=lambda n, slots: events.append((n, slots)))
        p.on_cast_before_script(c, True)
        self.assertFalse(events)
        p.on_cast_after(c)
        self.assertEqual(events, [90, ('攻击', 1), (1, [1, 2, 3])])

    def test_miss_or_follow_cannot_arm_hanhai(self):
        for hit, follow in [(False, False), (True, True)]:
            c = NS(p=NS(awake=False), s=NS(category='物理', element='土'), turn=1,
                   m={'shajin': 5}, l={'hanhai': 2}, follow=follow)
            AnmailunPlugin().on_cast_before_script(c, hit)
            self.assertFalse(getattr(c, 'hanhai_full', False))

    def deer(self, hp, stage=0, move='m3'):
        g = game(['云举瑶鹿'], ['汐纱水王'])
        t = g.battle.teams[0].front
        t.maximum, t.hp = 540, hp
        if stage:
            t.stages['魔攻'] = stage
        g.step(move, 'm0')
        return g.battle.teams[0].front.stages.get('魔攻', 0)

    def test_jiheng_checks_before_self_damage(self):
        self.assertEqual(self.deer(405), 1)
        self.assertEqual(self.deer(404), 0)
        self.assertEqual(self.deer(404, 2), 0)

    def test_jiheng_does_not_stack_or_infer_negative_branch(self):
        self.assertEqual(self.deer(540, 1), 1)
        self.assertEqual(self.deer(540, 3), 1)
        self.assertEqual(self.deer(540, -1), -1)

    def test_huacai_zero_remains_zero(self):
        self.assertEqual(self.deer(540, move='m2'), 0)


class ItemGap(unittest.TestCase):
    def setUp(self):
        self.g = game(['踏云蹦影'], ['革凡普王'])
        self.local = self.g.info(1)[1]['local']
        for key in ('yanxia', 'immune'):
            sustain(self.local, key, 5, 0, self.g.turn)
        self.view = {'clientRival': {'index': 4, 'guards': []}}
        actor = dict(side='rival', slot=4)
        self.obs = {i: dict(blocks=[dict(kind='action', actor=actor, skillType=3)])
                    for i in range(1, 7)}
        self.obs[6]['blocks'].append(dict(kind='action', actor=actor, skillType=5, skillId=2228))

    def sync(self):
        _expire_skipped_yanxia(self.g, self.view, self.obs, 7)

    def test_confirmed_expiry_preserves_other_sources_and_clock(self):
        sustain(self.local, 'immune', 8, 1, self.g.turn)
        before = self.g.turn
        self.sync()
        self.assertNotIn('yanxia', self.local)
        self.assertNotIn('yanxia', self.local['durations'])
        self.assertIn('immune', self.local)
        self.assertEqual(self.g.turn, before)

    def test_both_effects_expire_from_same_slot(self):
        self.sync()
        self.assertNotIn('immune', self.local)
        self.assertNotIn('yanxia', self.local)

    def test_no_expiry_from_missing_guard_alone(self):
        self.obs[6]['blocks'].pop()
        self.sync()
        self.assertIn('yanxia', self.local)

    def test_gap_or_replacement_does_not_expire(self):
        self.obs[5]['blocks'][0]['actor'] = dict(side='rival', slot=3)
        self.sync()
        self.assertIn('yanxia', self.local)
        del self.obs[5]
        self.sync()
        self.assertIn('yanxia', self.local)

    def test_recast_during_item_interval_suppresses_expiry(self):
        self.obs[5]['blocks'].append(dict(kind='action', actor=dict(side='rival', slot=4),
                                          skillType=1, skillId=2228))
        self.sync()
        self.assertIn('yanxia', self.local)

    def test_visible_guard_suppresses_expiry(self):
        self.view['clientRival']['guards'].append({'skillId': 2228, 'turns': 2})
        self.sync()
        self.assertIn('yanxia', self.local)
