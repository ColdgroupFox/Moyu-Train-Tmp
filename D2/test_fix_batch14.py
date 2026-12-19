import unittest
from types import SimpleNamespace as NS
from copy import deepcopy
import ladder
from replay_rng import ObservedGame
from test_fix_batch11 import block, hook, cast


class Batch14(unittest.TestCase):
    def test_knockout_delays_final_and_mana(self):
        g = ladder.LadderGame([[ladder.load('厄影潘多拉', skills=(3910,3911,3912,3914))],
                               [ladder.load('塞勒姆'), ladder.load('圣湮伊莱娜')]], seed=4)
        g.info(0)[1]['local']['follow'] = [1]
        g.battle.teams[1].front.hp = 1
        g.step('m2','m2')
        self.assertEqual(g.info(0)[1]['local']['follow'], [1])
        self.assertFalse(g.info(0)[1].get('mana'))
        g.step('m0','m2')
        self.assertEqual(g.info(0)[1]['local']['follow'], [])
        self.assertEqual(g.info(0)[1]['mana'], 1)

    def test_observed_boundary_requires_matching_lethal_hit(self):
        b = block()
        b['impacts'] = [dict(side='rival',slot=1,hpObserved=True,hpLeft=0,hpDelta=-10)]
        for observed, hp, later, hit, expected in [
            (True,0,False,True,True), (False,0,False,True,False),
            (True,1,False,True,False), (True,0,True,True,False),
            (True,0,False,False,False)]:
            b['impacts'][0]['hpObserved'] = observed
            blocks = [b,block(sid=78,idx=1)] if later else [b]
            h = deepcopy(hook(*blocks,post={'clientRival':dict(index=1,hp=hp)}))
            h.accuracy(cast(),dict(hit=hit,reason='确定'))
            self.assertEqual(h.stopped_actor is not None, expected)
            if not hit:
                self.assertEqual(h.rows[-1]['处理'],'规则冲突')

    def test_observed_slot_guard(self):
        g = ObservedGame.__new__(ObservedGame)
        g.battle = NS(teams=[NS(active=0),NS(active=0)])
        g.info = lambda i: (NS(skills=[NS(automatic=False,sid=78)]),{})
        h = g.decision_hook = hook()
        h.terminal = block()
        h.stopped_actor = (0,0,0)
        self.assertTrue(g.delay_follow(0,1))
        self.assertEqual(h.rows[-1]['处理'],'延后')
        self.assertFalse(g.delay_follow(1,1))
        g.battle.teams[1].active = 1
        self.assertFalse(g.delay_follow(0,1))

    def test_skill_specific_accuracy(self):
        import pets
        for name,sid,expected in [('塞勒姆',3813,(True,False)),
                                  ('织魇帅帅',3667,(True,False)),
                                  ('厄影潘多拉',3911,(True,True)),
                                  ('厄影潘多拉',3913,(True,True))]:
            s = ladder.load(name, skills=(sid,)).skills[0]
            plugin = pets.get_plugin(name)
            self.assertEqual(tuple(plugin.on_check_certain(NS(key=sid,follow=f),s.sure)
                                   for f in (False,True)),expected)
