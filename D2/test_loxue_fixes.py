"""P0/P1/P2 底层机制对齐《初等洛学》专项回归测试。"""
from random import Random
from unittest import TestCase
from arena import Arena, defaults
from audit import Subject
from lifecycle import Healing
from mechanics import Action
from replay import Entry
import status_core as sc


class LoxueFixesTests(TestCase):
    def test_miasma_and_paradise_healing(self):
        poison = Subject(500, 100, types=('毒',))
        self.assertEqual(Healing(50, chain=50).apply(poison, 100, miasma=True), 25)
        fire = Subject(500, 100, types=('火',))
        self.assertEqual(Healing(80).apply(fire, 100, miasma=True), 50)
        self.assertEqual(Healing(60).apply(fire, 100, paradise=True), 40)

    def test_second_layer_damage_and_gale_do_not_change_drain(self):
        cfg = defaults()
        cfg['rules'].update(field='疾风', rounds=3)
        cfg['teams'][0][0]['types'] = ['翼']
        cfg['teams'][0][0]['profiles'][0] = dict(
            power=100, sure=True, magic=True,
            effects=[dict(op='吸血', amount=50, when='后置', target='自身')]
        )
        cfg['teams'][1][0]['initial'].update(
            shield=0,
            modifiers=[dict(op='减伤', amount=50, category='全部', duration=2)]
        )
        cfg['teams'][0][0]['awake'] = False
        cfg['teams'][1][0]['awake'] = False
        a = Arena(cfg)
        a.game.battle.teams[0].front.hp = 100
        a.step('m0', 'm0')
        eff = next(e['detail'] for e in a.steps[-1]['events'] if e['event'] == '效果' and e['side'] == 0)
        power_ev = next(e for e in eff['events'] if e['event'] == '威力')
        self.assertEqual(eff['output'], power_ev['output'])
        self.assertEqual(power_ev['hp_loss'], power_ev['output'] * 50 // 100 * 115 // 100)
        drain_ev = next(e for e in eff['events'] if e['event'] == '附加效果' and e['operation'] == '吸血')
        self.assertEqual(drain_ev['detail'], power_ev['output'] // 2)

    def test_deep_sleep_persists_until_exit_or_sleep_cleanse(self):
        cfg = defaults()
        cfg['teams'][0][0]['initial'].update(ticks={'睡眠': 3}, deep_sleep=True)
        a = Arena(cfg)
        a.step('wait', 'm0')
        p = a.game.battle.teams[0].front
        self.assertNotIn('睡眠', p.ticks)
        self.assertTrue(p.deep_sleep)
        sc.grant(p, '麻醉')
        self.assertTrue(p.deep_sleep)
        sc.grant(p, '睡眠')
        self.assertIsNone(sc.release_on_hit(p, ('火',)))
        a.game.battle.switch(0, 1, rng=Random(1))
        self.assertFalse(a.game.battle.teams[0].members[0].deep_sleep)

    def test_confinement_clears_immediately_on_caster_ko(self):
        cfg = defaults()
        cfg['teams'][0][0]['profiles'][0] = dict(
            power=0, sure=True, effects=[dict(op='禁锢', amount=3, target='对方')]
        )
        a = Arena(cfg)
        a.step('m0', 'm0')
        a.game.battle.teams[0].front.hp = 0
        a.game.battle.on_ko(0)
        self.assertEqual(a.game.battle.confined, [0, 0])

    def test_field_heal_respects_block_and_reverse(self):
        cfg = defaults()
        cfg['rules'].update(field='血月', rounds=3)
        cfg['teams'][0][0]['types'] = ['恶魔']
        cfg['teams'][0][0]['initial'].update(hp=200)
        a = Arena(cfg)
        a.game.battle.healing[0] = Healing(reversed=True)
        a.step('m0', 'm0')
        self.assertLess(a.game.battle.teams[0].front.hp, 200)

    def test_next_status_sleep_on_replacement_does_not_force_sleep_cost(self):
        cfg = defaults()
        a = Arena(cfg)
        a.game.battle.teams[0].front.hp = 0
        a.game.battle.teams[0].next_status = '睡眠'
        a.step('s1', 'wait')
        p = a.game.battle.teams[0].front
        self.assertEqual(p.ticks.get('睡眠'), 0)
        self.assertFalse(a.game.battle.teams[0].entry.sleeping)
        self.assertIn('m0', a.legal(0))

    def test_dawn_resets_after_action_not_before_attack(self):
        cfg = defaults()
        cfg['rules'].update(field='曙光', rounds=3)
        cfg['teams'][0][0]['types'] = ['水']
        cfg['teams'][0][0]['initial']['stages'] = {'魔攻': 2}
        cfg['teams'][0][0]['profiles'][0] = dict(
            power=80, magic=True, sure=True, effects=[dict(op='强化', key='速度', amount=1, target='自身', when='威力结算后')]
        )
        cfg['teams'][1][0]['awake'] = False
        a = Arena(cfg)
        a.step('m0', 'm0')
        eff = next(e['detail'] for e in a.steps[-1]['events'] if e['event'] == '效果' and e['side'] == 0)
        self.assertEqual(eff['calculation']['stages']['attack'], 2)
        self.assertEqual(a.game.battle.teams[0].front.stages, {})

    def test_mask_first_blocks_switch_potion_and_escape(self):
        cfg = defaults()
        cfg['rules'].update(escape=True, potions=[dict(count=1, hp=50, pp=0)])
        cfg['teams'][0][0]['awake'] = False
        cfg['teams'][1][0]['awake'] = False
        cfg['teams'][0][0]['ev'] = [0, 0, 0, 0, 0, 252]
        cfg['teams'][0][0]['nature'] = '胆小'
        cfg['teams'][1][0]['nature'] = '勇敢'
        a = Arena(cfg)
        a.game.battle.teams[0].entry = Entry(mask_first=True)
        a.step('p0', 's1')
        self.assertEqual(a.game.inventory[0][0]['count'], 1)
        a.game.battle.teams[0].entry = Entry(mask_first=True)
        a.step('s1', 's2')
        self.assertEqual(a.game.battle.teams[0].active, 0)
        a.game.battle.teams[0].entry = Entry(mask_first=True)
        a.step('escape', 's1')
        self.assertIsNone(a.game.outcome)
