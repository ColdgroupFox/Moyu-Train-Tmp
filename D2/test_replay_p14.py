import unittest
from copy import deepcopy
from dataclasses import replace
from test_pet_medea import _game
import ladder
from team_auras import update
from replay_p14 import compare, alternative, TraceReplay
from test_replay_p11 import opening, team
from replay_p13 import p11


class TeamAuraTests(unittest.TestCase):
    def grass(self,attack=False,count=3):
        medea=replace(ladder.load('美狄亚'),defense=350,resist=400 if attack else 350)
        g=_game(['圣灵草王',medea]+['圣灵草王']*count,[replace(ladder.load(ladder.PAN),awake=False)])
        g.step('m0','m3')
        return g

    def test_three_live_grass_block_same_direction_only(self):
        for attack in (False,True):
            g=self.grass(attack)
            self.assertEqual(g.team_auras[0]['def'],'圣灵草王:自然之友')
            self.assertIsNone(g.team_auras[1]['def'])
            g.step('s1','m3')
            g.pp[0][1][1]=2
            g.step('m1','m3')
            self.assertTrue(g.memory[0][1]['changyu_used'])
            self.assertEqual(g.memory[0][1].get('team_aura'),'atk_up_12' if attack else None)

    def test_below_threshold(self):
        self.assertIsNone(self.grass(count=2).team_auras[0]['def'])

    def test_expire_restores_previous_and_isolated_clone(self):
        g=self.grass()
        h=deepcopy(g)
        for k in (1,2,2):
            update(h,0,k,'def','龙之飞儿:真龙水晶')
        self.assertEqual(len(h.aura_sources[0]['def']),3)
        for k in (1,2):
            update(h,0,k,'def','龙之飞儿:真龙水晶',expired=True)
        self.assertEqual(h.team_auras,g.team_auras)
        self.assertEqual(len(g.aura_sources[0]['def']),1)

    def test_timer_and_permanent_recast(self):
        for switch in (False,True):
            g=self.grass()
            if switch:
                g.step('s1','m3')
                g.step('s0','m3')
                g.step('m0','m3')
            for _ in range(5):
                g.turn+=1
                g.tick_slot(0,0,lambda *a,**kw:None)
            self.assertEqual(bool(g.team_auras[0]['def']),switch)
            self.assertEqual(bool(g.memory[0][0].get('ziran_team_red')),switch)

    def test_dead_and_benched_are_separate(self):
        data=opening()
        data['teams']['rival']['pets'].append(dict(team('圣灵草王')['pets'][0],slot=2))
        g=alternative('阵亡失效')(data,p11.q.p.source.catalog()[0]).g
        self.assertEqual(g.team_modifier('防御',1,1,1,75),75)
        g.battle.teams[1].members[1].hp=0
        self.assertEqual(g.team_modifier('防御',1,1,1,75),100)
        self.assertEqual(g.team_modifier('治疗',1,1,1,(5,0,False)),(5,0,False))

    def test_team_scale_in_both_directions(self):
        data=opening()
        for side,name in zip(('self','rival'),('光之雪莉','圣灵草王')):
            data['teams'][side]['pets'].append(dict(team(name)['pets'][0],slot=2))
        original=TraceReplay(data,p11.q.p.source.catalog()[0]).g
        original.memory[1][1]['ziran_team_red']={'perm':True}
        original.memory[0][1]['shengguang_atk']={'perm':True,'pct':20}
        for muted,expected in [([],121),([(0,1)],101),([(1,1)],162),([(0,1),(1,1)],135)]:
            g=deepcopy(original)
            g.muted_power=muted
            g.step_fast('m3','m2')
            hit=next(h for h in g.hits if h['攻方']=='self')
            self.assertEqual((hit['修正前'],hit['修正后']),(135,expected))

    def test_compare_no_credit_for_unaligned(self):
        r=dict(方='self',格=1,录像末血=0,阵亡一致=False)
        self.assertEqual(compare(r,[(2,0)])[0],'换位')
        self.assertEqual(compare(r,None)[0],'中断')
        self.assertEqual(compare(r,[(1,0)])[0],'改善')
