"""只核算表格、配置及拦截扣血的单次计算。"""
from unittest import TestCase
from unittest.mock import Mock
from dataclasses import replace
from fractions import Fraction as F
from arena import Arena,defaults,compile_pet,PETS
from ladder import Cast
from damage_core import inputs,formula,preview
from rules215 import attach,tick,scale_damage
from mechanics import damage
import json

class Damage(TestCase):
    def setUp(self):
        self.cfg=defaults()
        self.g=Arena(self.cfg).game
        self.g.turn=1
        self.g.first=0
        self.p,self.q=[t[0] for t in self.g.spec]
        self.s=self.p.skills[1]
        self.u,self.v=[t.front for t in self.g.battle.teams]

    def cast(self,**patch):
        c=Cast(self.g,self.g.battle,0,replace(self.s,**patch),False,1)
        c.strike=Mock()
        c.attack()
        return c

    def test_rolls(self):
        for mult in (F(1,3),F(1,2),F(1),F(2),F(3)):
            for r in range(80,101):
                t=formula(self.s,100,100,(300,200),mult,r,True,175)
                n=128*r*mult.numerator//(100*mult.denominator)
                self.assertEqual((t['base'],t['normal'],t['result']),(128,n,n*175//100))

    def test_bounds(self):
        for roll in (79,101,True):
            self.assertRaises(ValueError,damage,100,100,100,100,roll=roll)
            b=self.cfg['teams'][0][0]
            b['profiles'][1]={'fixed_roll':roll}
            self.assertRaises(ValueError,compile_pet,b)

    def test_channels(self):
        p=replace(self.p,attack=301,magic=401)
        q=replace(self.q,defense=200,resist=300)
        s=replace(self.s,magic=False,attack_pct=120,defense_pct=75)
        self.assertEqual(inputs(s,p,q),(F(1806,5),150))
        self.assertEqual(inputs(replace(s,magic=True),p,q),(F(2406,5),225))

    def test_stages(self):
        self.u.stages['攻击']=-1
        self.v.stages['防御']=2
        s=replace(self.s,magic=False)
        self.assertEqual(inputs(s,self.p,self.q,self.u,self.v,guard=50,ignore_positive=True),
                         (F(self.p.attack*2,3),self.q.defense+50))
        self.u.modifiers['hidden']=('隐藏强化','攻击',2,1)
        self.assertEqual(inputs(s,self.p,self.q,self.u,self.v),(self.p.attack*2,self.q.defense*2))
        self.assertEqual(self.u.stages['攻击'],-1)

    def test_fixed(self):
        s=replace(self.s,fixed_formula=True,attack_pct=200,defense_pct=50,fixed_roll=85)
        t=formula(s,100,100,(300,200),3,99,True)
        self.assertEqual((t['normal'],t['result'],t['relation']),(108,108,'1'))
        self.assertEqual(inputs(s,self.p,self.q),inputs(self.s,self.p,self.q))
        self.g.rng=Mock()
        c=self.cast(fixed_formula=True,force_crit=True,fixed_roll=85,extra=10)
        self.assertFalse(self.g.rng.mock_calls)
        c.strike.assert_called_once_with(c.out['formula_fixed']+10)
        self.assertFalse(c.out['critical'])

    def test_immune(self):
        self.v.modifiers['protect']=('免伤威力','全部',1,1)
        c=self.cast(extra=50)
        self.assertGreater(c.out['theory'],0)
        self.assertEqual(c.output,0)
        self.assertEqual(c.strike.call_args.args,(0,True))

    def test_override(self):
        attach(self.u,dict(op='虚弱',amount=20,duration=3),'a')
        attach(self.u,dict(op='虚弱',amount=60,category='威力'),'b')
        def amounts():return [scale_damage(100,self.u,self.v,k) for k in (True,False)]
        self.assertEqual(amounts(),[40,80])
        tick(self.u)
        self.assertEqual(amounts(),[100,80])
        attach(self.u,dict(op='虚弱',amount=10),'c')
        self.assertEqual(amounts(),[90,90])

    def test_forum(self):
        for i,(p,op,k) in enumerate([(self.u,'增伤',40),(self.u,'虚弱',20),(self.v,'减伤',30),
                                     (self.v,'易伤',25),(self.v,'减伤',25)]):
            attach(p,dict(op=op,amount=k,category='威力'),str(i))
        self.assertEqual(scale_damage(1000,self.u,self.v,True),735)
        attach(self.v,dict(op='减伤',amount=50,category='全部'),'all')
        self.assertEqual(scale_damage(1000,self.u,self.v,True),735)

    def test_preview(self):
        for p in PETS.values():
            for q in PETS.values():
                data=preview(p,q,self.g.rules)
                self.assertEqual(len(data['rows']),len(p.skills))
                json.dumps(data)
        c=self.cast(force_crit=True)
        row=preview(self.p,self.q,self.g.rules)['rows'][1]
        self.assertEqual(c.out['calculation']['base'],row['base'])
        self.assertTrue(row['burst'][0]<=c.out['theory']<=row['burst'][1])

