"""Public mechanisms, legal continuation, search parity and budget guardrails."""
import copy
from dataclasses import replace
import random
import time
import unittest
from unittest.mock import patch

import torch

from ai_v3 import development96 as dev, tactics95 as t
from ai_v3 import search_v3 as search
from ai_v3.tactics96 import compare


def case(goal, side=0):
    return t.fixture(next(q for q in t.tasks() if q.goal == goal), side, t.SEEDS[0])


class ProgressTests(unittest.TestCase):
    def test_song_thresholds_and_saturation(self):
        for name, need in [('轮换成歌',3), ('空场成歌',5)]:
            g = case(name).game
            mem = g.memory[0][0]
            mem.update(melody=need-1,songs=0)
            near = dev.snapshot(g,0).built
            self.assertAlmostEqual(near,.8*(need-1)/need)
            mem.update(melody=0,songs=1)
            self.assertGreater(dev.snapshot(g,0).built,near)
            mem.update(melody=6,songs=3)
            self.assertEqual(dev.snapshot(g,0).built,3.)

    def test_weather_transition_and_public_ledger(self):
        env = case('星云临界')
        g = env.game
        start = dev.pair(g,0)
        board = g.common_field()
        t.step(env,0,'m1','s1')
        end = dev.pair(g,0)
        d = dev.describe(start,end,board,g.common_field())
        self.assertGreater(d['built'],0)
        self.assertEqual(d['field_change'],1.)
        self.assertAlmostEqual(dev.adjustment(start,end),-dev.adjustment(start[::-1],end[::-1]))
        self.assertEqual(dev.adjustment(end,end),0.)

    def test_no_phantom_bench_progress(self):
        g = case('空场成歌').game
        g.memory[0][0].update(songs=1, melody=1)
        prior = dev.snapshot(g,0)
        g.battle.teams[0].active = 1
        self.assertEqual(dev.snapshot(g,0).built, prior.built)
        g.battle.teams[0].members[0].hp = 0
        self.assertEqual(dev.snapshot(g,0).built, 0.)

    def test_mark_conversion_and_target_exit(self):
        g = case('三层采撷').game
        self.assertEqual(dev.snapshot(g,0).marks,1.)
        mem = g.memory[0][0]
        mem['foe_buds']['0']['plucked'] = True
        mem['plucked_count'] = 1
        self.assertEqual(dev.snapshot(g,0).marks,0.)
        self.assertEqual(dev.snapshot(g,0).built,1.)
        g = case('已有标记开化境').game
        initial = dev.snapshot(g,0)
        g.battle.teams[1].front.hp = 0
        self.assertEqual(initial.marks-dev.snapshot(g,0).marks,1.)

    def test_spendable_stock_and_follow(self):
        g = case('魔能兑现').game
        a = dev.snapshot(g,0)
        g.memory[0][0]['mana'] = 0
        g.memory[0][0]['local']['follow'] = [1,1]
        b = dev.snapshot(g,0)
        self.assertAlmostEqual(a.stock-b.stock,.25)
        self.assertEqual(b.follow,2)

    def test_critical_bench_and_empty_pp(self):
        g = case('首口救最低上限').game
        a = dev.pair(g,0)
        for member in g.battle.teams[0].members:
            member.hp = member.maximum
        b = dev.pair(g,0)
        self.assertGreater(dev.adjustment(a,b),0.)
        self.assertLessEqual(dev.adjustment(a,b),.065)
        g.pp[0][1][0] = 0
        self.assertEqual(dev.snapshot(g,0).usable,b[0].usable-1)

    def test_public_distances_are_independent(self):
        g = case('空场四段').game
        self.assertEqual(dev.milestones(g,0)[0]['to_song'],1)
        g.memory[0][0].update(songs=3)
        self.assertIsNone(dev.milestones(g,0)[0]['to_song'])
        g = case('三层采撷').game
        self.assertEqual(dev.milestones(g,0)[0]['to_pluck']['0'],0)
        g = case('已有标记开化境').game
        dev.milestones(g,0)[0]['injected']['0'] = 9
        self.assertEqual(g.memory[0][0]['gangqi_targets']['0'],1)

    def test_death_is_not_healing(self):
        env = case('首口救最低上限')
        g = env.game
        mate = min(g.battle.teams[0].members,key=lambda p:p.hp)
        before = dev.snapshot(g,0)
        mate.hp = 0
        after = dev.snapshot(g,0)
        self.assertGreaterEqual(after.critical,before.critical)
        self.assertLess(after.utility(),before.utility())

    def test_pairing_rejects_missing_cases(self):
        row = dict(group='X',goal='Y',seed=8,side=1,passed=True)
        with self.assertRaises(ValueError):
            compare([row],[])


@unittest.skipUnless(t.RUN_G.is_file(),'Run G checkpoint required')
class ForecastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.threads = torch.get_num_threads()
        torch.set_num_threads(1)
        cls.model = t.load_actor_bundle_v3(str(t.RUN_G),device='cpu')

    @classmethod
    def tearDownClass(cls):
        torch.set_num_threads(cls.threads)

    def decide(self,env,side=0,mode='forecast'):
        return t.decide(env,side,t.make_agent(self.model,t.SEEDS[0],side,True,development=mode))

    def test_hidden_panel_rng_and_no_state_pollution(self):
        env = case('三层采撷')
        g = env.game
        def state():
            return copy.deepcopy((g.pp,g.memory,g.turn,g.rng.getstate(),g.board,
                                  [(p.hp,p.shield,p.stages) for team in g.battle.teams for p in team.members]))
        before = state()
        a = self.decide(env)
        self.assertEqual(before,state())
        g.spec = (g.spec[0],tuple(replace(p,attack=999,defense=1,magic=999,resist=1,
                   speed=999,ev=(252,252,0,0,0,0),intimacy=100) for p in g.spec[1]))
        g.rng = random.Random(976)
        b = self.decide(env)
        for k in ('cmd','payoff_matrix','search_policy_probs','action_outcomes'):
            self.assertEqual(a[k],b[k],k)

    def test_seat_mirror_and_bounded_cost(self):
        a,b = [self.decide(case('空场三段',s),s) for s in (0,1)]
        for key in ('cmd','payoff_matrix','action_outcomes'):
            self.assertEqual(a[key], b[key],key)
        self.assertGreater(a['forecast_probes'],0)
        self.assertLessEqual(a['forecast_probes'],len(a['me_cmds'])*8)
        self.assertEqual(set(a['me_cmds']),set(a['action_outcomes']))

    def test_deadline_rollback(self):
        agent = t.make_agent(self.model,115,0,True,development='forecast')
        state = case('空场成歌').game
        with patch.object(search.time,'perf_counter',side_effect=[1,1,3]):
            gains, probes, aborted = agent._forecast96([state],0,[0],2)
        self.assertEqual(gains,{})
        self.assertTrue(aborted)
        self.assertEqual(probes,1)

    def test_terminal_and_pending_not_advanced(self):
        agent = t.make_agent(self.model,115,0,True,development='forecast')
        g = case('空场成歌').game
        g.battle.teams[0].front.hp = 0
        for outcome in (None,0,1,'draw'):
            g.outcome = outcome
            self.assertEqual(agent._forecast96([g],0,[0],time.perf_counter()+5),({0:0},0,False))

    def test_terminal_scores_untouched(self):
        env = case('优先斩杀')
        for p in env.game.battle.teams[1].members[1:]:
            p.hp = 0
        a = self.decide(env,mode='off')
        b = self.decide(env)
        self.assertEqual(a['me_cmds'],b['me_cmds'])
        checked = 0
        for x,y in zip(a['world_payoff_matrices'],b['world_payoff_matrices']):
            for old,new in zip(x,y):
                for i,j in zip(old,new):
                    if abs(i) > .92:
                        self.assertEqual(i,j)
                        checked += 1
        self.assertGreater(checked,0)

    def test_guard_restores_matrix_and_strategy(self):
        env = case('空场成歌')
        t.step(env,0,'m3','m3')
        control = self.decide(env,mode='off')
        # Force an arbitrarily small proposed flip to exercise rollback without
        # relying on a particular model version actually making that choice.
        orig = search.solve_simultaneous_game
        calls = []
        def close_solution(matrix, *args, **kw):
            x,y,ev = orig(matrix,*args,**kw)
            calls.append(matrix)
            if len(calls) == 1:
                i = (control['me_cmds'].index(control['cmd'])+1)%len(x)
                x.fill(0.)
                x[i] = 1.
                ev.fill(0.)
                ev[i] = .001
            return x,y,ev
        with patch.object(search,'solve_simultaneous_game',side_effect=close_solution):
            updated = self.decide(env,mode='progress')
        self.assertTrue(updated['development_reverted'])
        for key in ('cmd','world_payoff_matrices','payoff_matrix','search_policy_probs',
                    'opp_nash_probs','me_evs'):
            self.assertEqual(control[key],updated[key])

    def test_incompatible_modes(self):
        for args in (dict(depth=2),dict(value_nn_weight=.2),dict(public_value_weight=.2)):
            with self.assertRaises(ValueError):
                search.SearchAgentV3(self.model, development='forecast', **args)


if __name__ == '__main__':
    unittest.main()
