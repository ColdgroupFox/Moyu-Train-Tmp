"""P4 只检查配置、选项查询及独立 PP 操作，不执行回合。"""
from copy import deepcopy
from unittest import TestCase
from arena import Arena,build,compile_pet,PETS
from pp_core import payment,adjust,percent,worksheet
from rules28 import cost_pp
from test_rules211 import apply
from test_rules215 import setup

class PP(TestCase):
    def test_boundaries(self):
        for maximum in range(1,21):
            for v in range(maximum+1):
                for delta in (-100,-1,0,1,100):
                    r=adjust(v,maximum,delta)
                    self.assertEqual(r['after'],min(max(v+delta,0),maximum))
                    self.assertEqual(r['actual'],r['after']-v)
                if v:
                    r=payment(v,maximum,[(3,True)])
                    self.assertEqual((r['requested'],r['spent']),(2,min(v,2)))

    def test_pressure(self):
        for options,cost in [({},2),({'induced':True},0),({'automatic':True},1)]:
            self.assertEqual(payment(3,4,[(3,True),(2,True)],**options)['spent'],cost)
        self.assertEqual(payment(3,4,[(1,False),(3,True)])['spent'],1)

    def test_initial(self):
        for name in PETS:
            b=build(name)
            b['slots']=[2,3,0,1]
            b['initial']['pp']=[0,1,-1,0]
            p=compile_pet(b)[0]
            rows=worksheet(p,b['initial'],{})
            self.assertEqual([t['maximum'] for t in rows],[s.pp for s in p.skills])
            if len(p.skills)>=3:
                self.assertEqual(rows[2]['current'],p.skills[2].pp)
            self.assertIsNone(rows[0]['normal'])
            if len(p.skills)>=2:
                self.assertEqual(rows[1]['double'],0)

    def test_invalid(self):
        b=build(next(iter(PETS)))
        p=compile_pet(b)[0]
        for invalid in (-2,False,1.5,p.skills[0].pp+1):
            b['initial']['pp'][0]=invalid
            with self.assertRaisesRegex(ValueError,'第 1 格'):worksheet(p,b['initial'],{})

    def test_shield(self):
        self.assertEqual(adjust(2,6,3,temporary=True)['after'],5)
        self.assertEqual(adjust(2,6,3,protected=True)['after'],2)
        self.assertEqual(adjust(2,6,-2,temporary=True)['after'],2)
        self.assertEqual(adjust(2,6,-2,protected=True,exception=True)['after'],0)
        self.assertEqual(adjust(4,6,3,half=True)['after'],5)

    def test_pay(self):
        g=setup().g
        g.selected[0]=1
        g.info(0)[1]['local']['pressure']=[(3,'')]
        g.battle.teams[0].front.defence['protected']=[1]
        g.pp[0][0][1]=1
        self.assertIn('m1',g.legal(0))
        d=g.pay(0)
        self.assertEqual((d['spent'],d['requested'],d['remaining']),(1,2,0))
        self.assertNotIn('m1',g.legal(0))

    def test_legal_pure(self):
        g=Arena().game
        g.pp[0][0]=[0,1,0,0]
        g.info(0)[1]['local']['sealed']=[1]
        before=deepcopy(g.pp),g.rng.getstate()
        self.assertIn('wait',g.legal(0))
        self.assertFalse(any(s.startswith('m') for s in g.legal(0)))
        self.assertEqual((g.pp,g.rng.getstate()),before)

    def test_deferred_induction(self):
        c=setup()
        g=c.g
        g.selected[0]=1
        g.pp[0][0][1]=0
        apply(c,dict(op='诱导',amount=2))
        self.assertNotIn('m1',g.legal(0))
        g.change_pp(0,1,slots=[1])
        self.assertEqual(g.legal(0),['m1'])
        g.prepare_history(['m1','wait'])
        self.assertEqual(g.pay(0)['spent'],0)

    def test_percent(self):
        self.assertEqual(percent(7,12,50,'最大PP'),6)
        self.assertEqual(percent(7,12,50,'剩余PP'),3)
        row=[0,1,5,7]
        cost_pp(row,50)
        self.assertEqual(row,[0,1,3,4])

    def test_last(self):
        c=setup()
        c.r.update(selected=2,last=1)
        c.g.pp[0][0]=[4,7,4,4]
        apply(c,dict(op='比例删',amount=50,selector='最近',basis='剩余PP'))
        self.assertEqual(c.g.pp[0][0],[4,4,4,4])

    def test_member(self):
        c=setup()
        row=c.g.pp[0]
        before=deepcopy(row)
        apply(c,dict(op='比例删',amount=100,member=1,all_slots=True,allow_protected=True))
        self.assertEqual(row[0],before[0])
        self.assertEqual(row[1],[0]*4)
        self.assertEqual(row[2:],before[2:])

    def test_clear(self):
        c=setup()
        c.v.defence['protected']=[1]
        apply(c,dict(op='比例删',amount=100,all_slots=True))
        self.assertGreater(c.g.pp[0][0][1],0)
        apply(c,dict(op='清空PP',all_slots=True))
        self.assertEqual(c.g.pp[0][0],[0]*4)

    def test_dynamic_protection(self):
        c=setup()
        c.r['last']=2
        old=list(c.g.pp[0][0])
        apply(c,dict(op='免删',target='对方',selector='最近',duration=2))
        c.g.change_pp(0,-1)
        self.assertEqual(c.g.pp[0][0],[old[0]-1,old[1]-1,old[2],old[3]-1])

    def test_charge_cost_atomic(self):
        row=[2,4,-1,8]
        self.assertRaises(ValueError,cost_pp,row,50)
        self.assertEqual(row,[2,4,-1,8])

    def test_potion(self):
        g=setup().g
        p=g.battle.teams[0].front
        p.defence.update(protected=[0,1],potion_allow=[1])
        g.pp[0][0]=[0]*4
        g.change_pp(0,2,potion=True)
        self.assertEqual(g.pp[0][0],[0,2,2,2])
        p.defence['no_potion']=True
        g.change_pp(0,2,potion=True)
        self.assertEqual(g.pp[0][0],[0,2,2,2])

