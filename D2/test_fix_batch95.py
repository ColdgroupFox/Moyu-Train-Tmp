"""Batch 95 tests. No training, DB writes, or historical replay runs."""
from dataclasses import replace
from pathlib import Path
import random
import tempfile
import unittest

import torch

from ai_v3 import tactics95 as t, skill_meta_v3 as meta, obs_v3 as obs
from ai_v3.env_v3 import _guard_result, _guard_snapshot


def sample(goal='空场成歌', side=0):
    return t.fixture(next(q for q in t.tasks() if q.goal == goal), side, t.SEEDS[0])


class Batch95Tests(unittest.TestCase):
    def test_cache_only_affinity(self):
        pet = t.team('咏叹调')[0]
        obs.type_relation.cache_clear()
        pp = [4]*4
        eff = obs._max_skill_eff(pet, pp, ('火',))
        self.assertGreater(eff, 0.)
        self.assertEqual(eff, obs._max_skill_eff(pet, pp, ('火',)))
        self.assertGreater(obs.type_relation.cache_info().hits, 0)
        self.assertEqual(obs._max_skill_eff(pet, [0]*4, ('火',)), 0.)
        for types in (('火',), ('水','龙'), ('神水',)):
            self.assertEqual(obs.type_relation('水', types), float(obs._base_relation('水', types)))

    def test_meta_no_cache_overwrite_and_one_hot(self):
        old = meta.CACHE_PATH.read_bytes()
        with self.assertRaises(ValueError):
            meta.build_skill_meta_cache(version='b95')
        with tempfile.TemporaryDirectory() as tmp:
            table = meta.build_skill_meta_cache(cache_path=Path(tmp)/'b95.json', version='b95')
        self.assertEqual(old, meta.CACHE_PATH.read_bytes())
        for key, vec in table.items():
            sid = int(key)
            self.assertEqual(sum(vec[:3]), 1., key)
            self.assertEqual(meta.get_skill_semantic(sid, version='b95'), vec, key)
            self.assertEqual(vec[3:], meta.get_skill_semantic(sid)[3:], key)
        for pet in (p for team in t.pool_and_teams()[1] for p in team):
            for sk in pet.skills:
                self.assertEqual(meta.get_skill_semantic(sk.sid, sk, version='b95'), table[str(sk.sid)])
        for key, index in [('3496',0), ('3812',1), ('3810',2), ('90052',1), ('90011',0)]:
            self.assertEqual(table[key][index], 1.)

    def test_resource_feature_indexes_and_legacy(self):
        env = sample('魔能兑现')
        g = env.game
        mem = g.memory[0][0]
        mem['local']['hunt_mark'] = 4
        mem['mana'] = 4
        for mode, expected in [('legacy', (.4,0.)), ('b95', (1.,.5))]:
            out = obs.extract_public_obs_v3(g, 0, env.tracker, version=mode)
            arr = out['own_slot_feats'][0]
            self.assertEqual(len(arr), obs.SLOT_FEAT_DIM_V3)
            start = obs.SLOT_MECH_START_V3 + 14
            self.assertEqual((arr[start+2], arr[start+6]), expected)
            if mode == 'legacy':
                self.assertEqual(out, obs.extract_public_obs_v3(g, 0, env.tracker))

    def test_guard_growth_both_sides(self):
        e = sample()
        for label in ('','progress','progress'):
            info = e.step('m3','m3')[-1]
            self.assertEqual(info['guard_diagnostics'], (label,label))
            self.assertEqual(info['repeat_noop_guard'], bool(label))

    def test_guard_classifications(self):
        e = sample()
        e.step('m3','m3')
        g = e.game
        snap = _guard_snapshot(g, 0, 'm3')
        event = dict(side=0, event='效果', detail={'id':3810, 'follow':True})
        classify = lambda: _guard_result(g, 0, 0, snap, [event])
        self.assertEqual(classify(), 'unexecuted')
        event['detail']['follow'] = False
        self.assertEqual(classify(), 'no_visible_gain')
        g.memory[0][0]['local']['immune'] += 1
        self.assertEqual(classify(), 'extension')
        g.battle.teams[0].front.shield += 1
        self.assertEqual(classify(), 'other_change')

    def test_all_certificates(self):
        qs = list(t.tasks())
        self.assertEqual(len({(q.group,q.goal) for q in qs}),36)
        for q in qs:
            for side in (0,1):
                for seed in t.SEEDS:
                    with self.subTest(case=q.goal, side=side, seed=seed):
                        t.certificate(q, side, seed)


@unittest.skipUnless(t.RUN_G.is_file(), 'requires local Run G')
class Search95Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.threads = torch.get_num_threads()
        torch.set_num_threads(1)
        cls.model = t.load_actor_bundle_v3(str(t.RUN_G), device='cpu')

    @classmethod
    def tearDownClass(cls):
        torch.set_num_threads(cls.threads)

    def test_all_moves_preserve_swaps_and_original_matrix_rows(self):
        env = sample('利用入场保护强化')
        a,b = [t.decide(env,0,t.make_agent(self.model, t.SEEDS[0], 0, cover)) for cover in (False,True)]
        self.assertEqual(a['opp_cmds'], b['opp_cmds'])
        n = len(a['me_cmds'])
        self.assertGreater(len(b['me_cmds']), n)
        self.assertEqual(b['me_cmds'][:n], a['me_cmds'])
        self.assertEqual(a['payoff_matrix'], b['payoff_matrix'][:n])
        self.assertGreaterEqual(sum(c.startswith('s') for c in b['me_cmds']),2)
        self.assertEqual({c for c in env.legal_commands(0) if c.startswith('m')},
                         {c for c in b['me_cmds'] if c.startswith('m')})

    def test_b95_hidden_stats_and_rng(self):
        env = sample()
        g = env.game
        def snapshot():
            public = obs.extract_public_obs_v3(g,0,env.tracker,version='b95')
            info = t.decide(env,0,t.make_agent(self.model,888,0,True,'b95'))
            return public, info['payoff_matrix'], info['search_policy_probs'], info['cmd']
        ref = snapshot()
        g.spec = (g.spec[0], tuple(replace(p, attack=999, defense=1, magic=999, resist=1,
                    speed=999, ev=(252,252,0,0,0,0), intimacy=100) for p in g.spec[1]))
        g.rng = random.Random(98888)
        self.assertEqual(ref,snapshot())

    def test_coupled_seats(self):
        left,right = [t.decide(sample('空场三段',s),s,t.make_agent(self.model,777,s,True,'b95'))
                      for s in (0,1)]
        for key in ('raw_policy_probs','me_cmds','opp_cmds','payoff_matrix','cmd'):
            self.assertEqual(left[key],right[key])

    def test_reject_unmatched_value_heads(self):
        for kw in ('public_value_weight','value_nn_weight'):
            with self.assertRaises(ValueError):
                t.SearchAgentV3(self.model, obs_version='b95', **{kw:.15})


if __name__ == '__main__':
    unittest.main()
