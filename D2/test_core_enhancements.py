from unittest import TestCase
from arena import Arena, defaults


class CoreEnhancementTests(TestCase):
    def test_pressure_persists_when_caster_exits_and_clears_on_target_exit(self):
        cfg = defaults()
        cfg['teams'][0][0]['profiles'][0] = {
            'sure': True,
            'effects': [{'op': '双损', 'amount': 2, 'rank': 3, 'when': '命中'}],
        }
        a = Arena(cfg)
        a.step('m0', 'm0')
        a.step('s1', 'm0')
        before = a.game.pp[1][0][0]
        a.step('m0', 'm0')
        self.assertEqual(a.game.pp[1][0][0], before - 2)
        a.step('m0', 's1')
        before_sub = a.game.pp[1][1][0]
        a.step('m0', 'm0')
        self.assertEqual(a.game.pp[1][1][0], before_sub - 1)

    def test_expel_guard_persists_when_caster_exits_or_ko(self):
        cfg = defaults()
        cfg['teams'][0][0]['profiles'][0] = {
            'target': '自身',
            'effects': [{'op': '免驱', 'target': '自身', 'amount': 2, 'duration': 2, 'when': '命中'}],
        }
        a = Arena(cfg)
        a.step('m0', 'm0')
        t = a.game.battle.teams[0]
        self.assertTrue(t.immune)
        self.assertEqual(t.immune_left, 1)
        a.step('s1', 'm0')
        t = a.game.battle.teams[0]
        self.assertTrue(t.immune)
        self.assertIsNone(t.immune_left)
        for _ in range(3):
            a.step('m0', 'm0')
        self.assertTrue(a.game.battle.teams[0].immune)

        a2 = Arena(cfg)
        a2.step('m0', 'm0')
        a2.game.battle.teams[0].front.hp = 0
        a2.game.battle.on_ko(0)
        self.assertTrue(a2.game.battle.teams[0].immune)
        self.assertIsNone(a2.game.battle.teams[0].immune_left)

    def test_bench_active_passive_and_listener_self_target(self):
        cfg = defaults()
        cfg['teams'][0][1]['initial']['passives'] = [
            {'when': '威力受击前', 'op': '减伤', 'category': '威力', 'amount': 50, 'bench_active': True},
            {'when': '受击', 'op': '标记', 'key': '援护', 'target': '监听者', 'amount': 1, 'bench_active': True, 'once': True},
            {'when': '受击', 'op': '强化', 'key': '魔攻', 'target': '监听者', 'amount': 1, 'bench_active': True, 'once': True},
        ]
        cfg['teams'][1][0]['profiles'][0] = {
            'category': '物理',
            'power': 100,
            'magic': False,
            'sure': True,
            'effects': [],
        }
        a = Arena(cfg)
        a.step('m0', 'm0')
        b = a.game.battle
        self.assertEqual(b.stacks(0, '援护', member=1), 1)
        self.assertEqual(b.stacks(0, '援护', member=0), 0)
        self.assertEqual(b.teams[0].members[1].stages.get('魔攻', 0), 1)
        self.assertEqual(b.teams[0].front.stages.get('魔攻', 0), 0)

        b.teams[0].members[1].hp = 0
        a.step('m0', 'm0')
        self.assertEqual(b.stacks(0, '援护', member=1), 1)

    def test_true_multi_hit_independent_rolls_and_caps(self):
        cfg = defaults()
        cfg['teams'][0][0]['profiles'][0] = {
            'target': '对方',
            'category': '魔法',
            'power': 120,
            'magic': True,
            'sure': True,
            'hits': 3,
            'effects': [],
        }
        cfg['teams'][1][0]['initial']['defence'] = {'cap': 30}
        cfg['teams'][1][0]['initial']['shield'] = 0
        a = Arena(cfg)
        max_hp = a.game.battle.teams[1].front.maximum
        a.step('m0', 'm2')
        self.assertEqual(a.game.battle.teams[1].front.hp, max_hp - 90)
        eff = next(e['detail'] for e in a.steps[-1]['events'] if e['event'] == '效果' and e['side'] == 0)
        self.assertEqual(len(eff['hits']), 3)

        cfg_pseudo = defaults()
        cfg_pseudo['teams'][0][0]['profiles'][0] = {
            'target': '对方',
            'category': '魔法',
            'power': 120,
            'magic': True,
            'sure': True,
            'parts': 3,
            'effects': [],
        }
        cfg_pseudo['teams'][1][0]['initial']['defence'] = {'cap': 30}
        cfg_pseudo['teams'][1][0]['initial']['shield'] = 0
        a2 = Arena(cfg_pseudo)
        a2.step('m0', 'm2')
        self.assertEqual(a2.game.battle.teams[1].front.hp, max_hp - 30)

    def test_pandora_tea_passive_not_on_follow_and_2195_miss_reverses(self):
        from dataclasses import replace
        from ladder import LadderGame, load, PAN, MECH, INK
        mech = replace(load(MECH), speed=400)
        g = LadderGame([[mech], [load(INK, dodge=20000)]], seed=1)
        g.step('m3', 'm3')
        r = next(e['detail'] for e in g.history[-1]['events'] if e['event'] == '效果' and e['side'] == 0)
        self.assertFalse(r['check']['hit'])
        self.assertEqual(g.memory[1][0]['local'].get('reverse'), g.turn)

        g2 = LadderGame([[load(PAN), load(INK)], [load(MECH)]], seed=1)
        g2.memory[0][0]['mana'] = 2
        g2.memory[0][0]['local']['follow'] = [3]
        g2.step('m0', 'm0')
        self.assertEqual(g2.memory[0][0]['mana'], 2)
