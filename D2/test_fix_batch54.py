"""Batch 54 双视角伤害与瘴气增疗。固定波动只用于单测复算。"""
import unittest
from dataclasses import replace
from unittest.mock import patch

import ladder
from mechanics import damage
from test_fix_batch53 import make


def hanying(*, talent=100, count=1):
    c = make('弥迹辛西娅', 3492, talent=talent, magic=611, attack=283,
             hp=528, foe='美狄亚')
    c.q = replace(c.q, defense=589, resist=380)
    c.v.maximum = c.v.hp = 703
    c.u.stages['魔攻'] = 1
    c.m['plucked_count'] = count
    c.m['foe_buds']['0'].update(plucked=bool(count), nourished=3)
    c.r.update(anyue_mode='mag_to_phys', anyue_swap=6)
    c.field('瘴气', 6)
    return c


class PluckedConversion(unittest.TestCase):
    def test_real_panels_full_sequence(self):
        for roll, expected in ((80, 408), (92, 469), (97, 494), (100, 510)):
            with self.subTest(roll=roll):
                c = hanying()
                with patch.object(c.g.rng, 'randint', return_value=roll):
                    c.run()
                calc = c.out['calculation']
                self.assertEqual((calc['power'], calc['offense'], calc['defense'],
                                  calc['base'], calc['relation']), (125, '1833/2', '380', 255, '2'))
                self.assertEqual([e['hp_loss'] for e in c.out['events'] if e['event']=='固伤'],
                                 [80, expected])
                self.assertEqual(c.g.last_heal_effective, 42)
                self.assertEqual(c.u.hp, 528)
                self.assertEqual(c.v.hp, 703 - 80 - expected)

    def test_real_stages_and_types_with_critical_and_shield(self):
        c = hanying()
        c.v.stages['魔防'] = 2
        c.v.defence['neutral'] = True
        c.l['hanying_ignore_armed'] = True
        c.v.shield = 10
        with patch.object(c.g.rng, 'randint', return_value=100), \
             patch.object(c, '_roll_critical', return_value=(100, True)):
            c.attack()
        trace = c.out['calculation']
        self.assertEqual((trace['defense'], trace['relation'], trace['stages']['defense']),
                         ('760', '2', 2))
        self.assertEqual(c.out['crit_factor'], 100)
        self.assertEqual(c.out['output'], trace['base'] * 2)
        self.assertEqual(c.v.hp, 703 - c.output + 10)

    def test_receiving_converted_attack_bypasses_virtual_defense(self):
        c = hanying()
        c.l['guizi'] = 6
        c.u.stages['魔防'] = 1
        back = ladder.Cast(c.g, c.b, 1, next(s for s in c.q.skills if s.sid == 2649), False, 0)
        back.attack()
        self.assertTrue(back.out['power_to_fixed'])
        self.assertEqual(back.out['calculation']['defense'], str(c.p.resist * 3 // 2))

    def test_nonconverted_attack_keeps_anyue_swap(self):
        for talent, count in ((99, 1), (100, 0)):
            c = hanying(talent=talent, count=count)
            c.attack()
            calc = c.out['calculation']
            self.assertFalse(c.out.get('power_to_fixed'))
            self.assertEqual((calc['offense'], calc['defense']), ('283', '589'))


class Miasma(unittest.TestCase):
    def test_qiyun_before_injection(self):
        c = make('巴哈姆特', 3268, talent=78, hp=667, foe='海芙约忒')
        c.u.hp = 617
        c.m.update(gangqi=4, gangqi_targets={'0': 2})
        c.field('瘴气', 5)
        c.plugin.skill_3268(c)
        self.assertEqual((c.g.last_heal_effective, c.u.hp), (24, 641))
        self.assertEqual(c.l['qiyun_heal'], 40)

    def test_bloodline_boost_once_and_overflow(self):
        for talent in (78, 79):
            c = make('巴哈姆特', 3268, talent=talent, foe='海芙约忒')
            c.m['gangqi'] = 5
            c.heal(40)
            self.assertEqual(c.g.last_heal_effective, 50)
            c.field('瘴气', 5)
            c.u.shield = 0
            c.heal(40)
            self.assertEqual((c.g.last_heal_effective, c.u.shield), (25, 25))

    def test_no_double_scaling_or_direct_heal_boost(self):
        c = hanying()
        c.u.hp = 100
        self.assertEqual(c.g.heal(0, 80, source='真实回血'), 80)
        self.assertEqual(c.g.heal(0, 80, source='药剂'), 80)
        c.l['reverse'] = c.turn
        self.assertEqual(c.g.heal(0, 80), -80)
        c.l.pop('reverse')
        c.l['blocked'] = c.turn
        self.assertEqual(c.g.heal(0, 80), 0)

    def test_no_mark_and_poison_field_exemption(self):
        c = hanying(count=0)
        c.u.hp = 100
        self.assertEqual(c.g.heal(0, 80), 40)
        c.u.types = ('毒',)
        c.m['plucked_count'] = 1
        self.assertEqual(c.g.heal(0, 80), 84)


class FeixianEvidence(unittest.TestCase):
    def test_pre_action_range_and_unproven_split_timing(self):
        # 只界定当前规则可解释的区间，不把候选读层时机写成实机规则。
        values = {}
        for roll in range(80, 101):
            base = damage(100, 165, 571, 370, roll=roll)['result']
            values[roll] = (base * 150 // 100) * 15 // 100 + 35
        self.assertEqual((min(values.values()), values[87], max(values.values())), (73, 77, 83))
        self.assertEqual([k for k, v in values.items() if v + 35 == 114], [92, 93])


if __name__ == '__main__':
    unittest.main()
