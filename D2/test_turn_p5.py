"""只读查询和局部规则，不调用推进、回放或回合复算。"""
import json
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from unittest import TestCase
from arena import Arena,defaults
from audit import Subject,Fields
from configuration import validate_effects
from effects import Board
from mechanics import Action
from replay import Entry,replacement
from rules28 import ground,end_board
from turn_core import elimination,action_slots,interruption,masked,order_pair,speed_for_order
from rules215 import attach

class Turn(TestCase):
    def setUp(self):
        self.a=Arena()
        self.g=self.a.game
        self.t,self.u=self.g.battle.teams

    def test_readonly(self):
        self.t.front.ticks={'麻醉':1}
        before=deepcopy(self.a.observe()),self.g.rng.getstate(),self.a.record()
        for x in self.a.legal(0):
            for y in self.a.legal(1):
                p=self.a.preview(x,y)
                self.assertEqual(p,self.a.preview(x,y))
                json.dumps(p)
        self.assertEqual(before,(self.a.observe(),self.g.rng.getstate(),self.a.record()))

    def test_priority(self):
        r=self.a.preview('m1','m1')
        self.assertEqual((r['first'],r['reason']),(1,'先手值'))
        self.assertEqual([x['priority'] for x in r['rows']],[11,12])
        self.assertEqual(self.a.preview('s1','s1')['first'],0)

    def test_terrain(self):
        p=self.t.front
        pet=replace(self.g.info(0)[0],types=('水',),speed=301)
        self.assertEqual(speed_for_order(p,pet,'沃土'),Fraction(2107,10))
        self.assertEqual(speed_for_order(p,replace(pet,types=('机械',)),'铁壁'),Fraction(301,2))

    def test_expiring_dream(self):
        self.g.board,self.g.expired=end_board(Board().cast(ground('梦境',1)))
        r=self.a.preview('m1','m1')
        self.assertEqual((r['first'],r['reason']),(0,'梦境'))
        self.assertEqual(self.g.expired.sides[0].left,1)

    def test_equal(self):
        cfg=defaults()
        cfg['teams'][1]=deepcopy(cfg['teams'][0])
        a=Arena(cfg)
        before=a.game.rng.getstate()
        self.assertIsNone(a.preview('m1','m1')['first'])
        self.assertEqual(a.game.rng.getstate(),before)

    def test_empty(self):
        self.g.pp[0][0]=[0]*4
        self.t.front.ticks={'束缚':1}
        self.assertEqual(self.a.preview('wait','m1')['rows'][0]['priority'],8)
        self.assertEqual(self.a.preview('s1','m1')['rows'][0]['priority'],4)
        self.assertRaises(ValueError,self.a.preview,'m1','m1')

    def test_base_priority(self):
        x=dict(op='必定先手',base_gap=1)
        validate_effects([x])
        self.assertRaises(ValueError,validate_effects,[dict(x,gap=1)])
        attach(self.t.front,x,'first')
        self.t.front.ticks={'束缚':1}
        r=self.a.preview('m1','m1')
        self.assertEqual((r['rows'][0]['priority'],r['first']),(6,0))
        self.assertEqual(self.a.preview('s1','m1')['first'],1)
        attach(self.t.front,dict(op='必定先手',gap=1),'first')
        self.assertEqual(self.a.preview('m1','m1')['first'],1)

    def test_escape(self):
        actions=[Action(8,100),Action(13,200)]
        self.assertEqual(order_pair(actions,[self.t.front,self.u.front],Fields(),['逃跑',None]),(0,'逃跑'))
        self.assertEqual(order_pair(actions,[self.t.front,self.u.front],Fields(),['逃跑',None],
                                    entries=[Entry(mask_first=True),Entry()]),(1,'先手值'))

    def test_mask_passive_preview(self):
        self.a.game.rules['escape']=True
        self.u.entry=Entry(mask_first=True)
        for cmd in ('s1','escape'):
            r=self.a.preview('m0',cmd)
            self.assertEqual(r['first'],0 if cmd=='s1' else 0)
            self.assertFalse(r['rows'][1]['mask'])
        self.t.entry=Entry(mask_first=True)
        r=self.a.preview('escape','m0')
        self.assertEqual(r['first'],1)
        self.assertFalse(r['rows'][0]['mask'])

    def test_mask(self):
        p=Subject(100,0,ticks={'恐惧':1})
        e=replacement(p,self.t.front)
        self.assertTrue(masked(e,0,0,0))
        self.assertFalse(masked(e,0,1,0))
        self.assertFalse(masked(e,0,0,2))
        self.assertFalse(replacement(p,self.t.front,expelled=True).mask_first)
        self.u.entry=e
        r=self.a.preview('m1','m1')
        self.assertTrue(r['rows'][1]['mask'])
        self.assertEqual(r['first'],1)

    def test_follow(self):
        self.g.info(0)[1]['local']['follow']=[3,1,0]
        self.assertEqual(self.a.preview('m1','m1')['rows'][0]['follow'],[1,4])
        self.assertEqual(action_slots([4,1],timers=[2,4]),[0,1,2,4])
        self.assertEqual(action_slots([2],switched=True),[])
        self.assertEqual(action_slots([2],kind='药剂'),[2])

    def test_ko(self):
        self.assertEqual([interruption(i,j) for i,j in [(1,1),(1,0),(0,1),(0,0)]],
                         [None,'对方阵亡','行动方阵亡','双方阵亡'])

    def test_replacements(self):
        self.t.front.hp=self.u.front.hp=0
        self.g.battle.restricted=[1,1]
        self.assertEqual(self.a.preview('wait','s1'),dict(phase='补位',order=[0,1],random=[0]))
        self.g.rules['order']=[1,0]
        self.assertEqual(self.a.preview('s1','wait')['random'],[1])
        self.assertEqual(self.g.turn,0)
        self.assertEqual(self.a.cursor,0)

    def test_single_replacement(self):
        self.u.front.hp=0
        self.assertEqual(self.a.legal(0),['wait'])
        self.assertEqual(self.a.preview('wait','s1')['order'],[1])
        self.assertRaises(ValueError,self.a.preview,'m1','s1')

    def test_elimination(self):
        teams=self.g.battle.teams
        self.t.front.hp=self.u.front.hp=0
        self.assertIsNone(elimination(teams))
        for p in self.u.members:p.hp=0
        self.assertEqual(elimination(teams),0)
        for p in self.t.members:p.hp=0
        self.assertEqual(elimination(teams),'draw')

    def test_ending(self):
        self.g.outcome='draw'
        self.assertEqual(self.a.legal(0),[])
        self.assertRaises(ValueError,self.a.preview,'wait','wait')

