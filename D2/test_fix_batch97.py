"""Auditable search checks. No training and no engine edits."""
import copy
from dataclasses import replace
import random
import unittest
from unittest.mock import patch

import numpy as np
import torch

from ai_v3 import routes97 as r, tactics95 as t


def question(goal):
    return next(q for q in t.tasks() if q.goal == goal)


def fixture(goal='轮换成歌', side=0):
    return t.fixture(question(goal), side, t.SEEDS[0])


class RouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.threads = torch.get_num_threads()
        torch.set_num_threads(1)
        cls.model = t.load_actor_bundle_v3(str(t.RUN_G), device='cpu')

    @classmethod
    def tearDownClass(cls):
        torch.set_num_threads(cls.threads)

    def decide(self, env, side=0, mode='routes'):
        return t.decide(env, side, t.make_agent(self.model,t.SEEDS[0],side,True,development=mode))

    def same_policy(self, first, second):
        for k in ('cmd','payoff_matrix','world_payoff_matrices','search_policy_probs',
                  'opp_nash_probs','me_evs'):
            self.assertEqual(first[k], second[k], k)

    def test_no_stock_farming_or_double_payment(self):
        a = r.Ledger(0,0,0,0,0,False,False)
        self.assertEqual(r.advance(a,a,True),0.)
        self.assertLess(r.advance(a,replace(a,half=1),False),1.)
        self.assertEqual(r.advance(a,replace(a,songs=1,melody=1),False),1.)
        full = replace(a, songs=3)
        self.assertEqual(r.advance(full,replace(full,melody=4),False),0.)
        marked = replace(a,marked=True)
        self.assertEqual(r.advance(marked,replace(marked,locked=True),False),1.)
        self.assertEqual(r.advance(marked,marked,False),0.)

    def test_real_summon_and_hit_from_same_side_and_action(self):
        field = dict(event='场地',result='场',rounds=1)
        hit = dict(event='威力',enemy=True,hp_loss=1)
        def block(*events):
            return dict(event='效果',side=1,detail=dict(events=events))
        self.assertTrue(r.changes_field_on_hit([block(hit,field)],1,'场'))
        self.assertFalse(r.changes_field_on_hit([block(hit,field)],0,'场'))
        self.assertFalse(r.changes_field_on_hit([block(hit),block(field)],1,'场'))
        self.assertFalse(r.changes_field_on_hit([block(hit,field)],1,'另一个场'))
        self.assertFalse(r.changes_field_on_hit([block(dict(hit,hp_loss=0),field)],1,'场'))

    def test_both_response_mixtures_matter(self):
        matrix = np.array([[.1,.05],[0.,.05]])
        a,b = np.array([1,0]),np.array([0,1])
        self.assertAlmostEqual(r.robust_margin(matrix,0,1,a,b),.05)
        self.assertAlmostEqual(r.robust_margin(matrix,0,1,b,a),.05)
        self.assertLess(r.robust_margin(matrix,1,0,a,b),0.)

    def test_zero_leak_and_state_immutability(self):
        e = fixture()
        g = e.game
        def snapshot():
            return copy.deepcopy((g.pp,g.turn,g.memory,g.board,g.rng.getstate(),
                                  [(p.hp,p.shield,p.stages,p.ticks) for team in g.battle.teams
                                   for p in team.members]))
        before = snapshot()
        a = self.decide(e)
        self.assertEqual(snapshot(),before)
        g.spec = (g.spec[0],tuple(replace(p,attack=999,magic=999,resist=1,defense=1,
                  speed=999,ev=(252,252,0,0,0,0),intimacy=100) for p in g.spec[1]))
        g.rng = random.Random(12)
        b = self.decide(e)
        self.same_policy(a,b)
        self.assertEqual(a['route_info'],b['route_info'])
        self.assertGreater(a['forecast_probes'],0)
        self.assertLessEqual(a['forecast_probes'],32)

    def test_mirror_and_bounded_gain(self):
        a,b = [self.decide(fixture(side=s),s) for s in (0,1)]
        self.same_policy(a,b)
        self.assertEqual(a['route_info'],b['route_info'])
        for cmd, row in a['action_outcomes'].items():
            self.assertTrue(0. <= row['forecast'] <= .10)
            if cmd.startswith('s'):
                self.assertEqual(row['forecast'],0.)

    def test_partial_projection_is_discarded(self):
        e = fixture()
        prior = self.decide(e,mode='progress')
        with patch.object(r,'time') as clock:
            clock.perf_counter.side_effect = [0,0,1e20]
            attempt = self.decide(e)
        self.assertTrue(attempt['forecast_aborted'])
        self.assertEqual(attempt['forecast_probes'],1)
        self.same_policy(prior,attempt)

    def test_low_hp_and_bench_guards(self):
        for seat,slot,why in [(0,0,'urgent'),(1,0,'urgent'),(0,1,'ally')]:
            e = fixture()
            e.game.battle.teams[seat].members[slot].hp = 20
            a = self.decide(e)
            self.assertEqual(a['route_info']['reason'],why)
            self.same_policy(a,self.decide(e,mode='progress'))

    def test_bench_healing_is_slot_specific_and_bounded(self):
        e = fixture()
        own = e.game.battle.teams[0]
        own.members[2].hp = 20
        trial = copy.deepcopy(own)
        trial.members[2].hp = 0
        self.assertEqual(r.rescue(own,trial),0.)
        trial.members[2].hp = trial.members[2].maximum
        self.assertTrue(0 < r.rescue(own,trial) <= .04)

    def test_followup_failure_is_visible(self):
        from ai_v3 import search_v3 as s
        env = fixture()
        agent = t.make_agent(self.model,t.SEEDS[0],0,True,development='routes')
        original = s._step_sim
        def fail_next(game,*cmds):
            if game.turn > env.game.turn:
                raise RuntimeError('probe failed')
            return original(game,*cmds)
        with patch.object(s,'_step_sim',side_effect=fail_next):
            agent.select_action(env.game,0,env.tracker,env.legal_commands(0))
        d = agent.last_search_info
        self.assertEqual(d['sim_errs'],1)
        self.assertTrue(d['forecast_aborted'])
        self.assertEqual(d['route_info']['reason'],'simulation_error')
        self.assertFalse(any(x['forecast'] for x in d['action_outcomes'].values()))

    def test_full_song_and_untracked_fallback(self):
        for goal in ('空场成歌','白堕复原空槽'):
            e = fixture(goal)
            if goal == '空场成歌':
                e.game.memory[0][0]['songs'] = 3
            a = self.decide(e)
            self.assertEqual(a['route_info']['reason'],'no_track')
            self.same_policy(a,self.decide(e,mode='progress'))

    def test_payoff_stage_conversions(self):
        for name in ('连续打入','已有标记开化境','三层采撷','已采撷锁强','溢疗成盾'):
            with self.subTest(goal=name):
                row = t.run_task(self.model,question(name),0,t.SEEDS[0],True,'legacy',development='routes')
                self.assertTrue(row['passed'])

    def test_distinct_growth_paths(self):
        for goal in ('轮换成歌','空场成歌'):
            with self.subTest(goal=goal):
                row = t.run_task(self.model,question(goal),0,t.SEEDS[0],True,'legacy',development='routes')
                self.assertTrue(row['passed'])
                fields = [x['field'] for x in row['trace']]
                if goal == '轮换成歌':
                    self.assertGreater(len(set(fields)),1)
                else:
                    self.assertFalse(any(fields))


if __name__ == '__main__':
    unittest.main()
