"""P8.4 合成单击。条件解不代表录像中实际面板。"""
from dataclasses import replace
from unittest import TestCase
from configuration import validate_effects
from damage_core import actual_power,formula,share_plan,inputs
from ladder import Cast
from lifecycle import Mark
from rules215 import attach
from rules28 import first_output
from segments import segment
from test_rules215 import setup

def make(effects=(),fixed=False):
    g=setup().g
    validate_effects(effects)
    s=replace(g.info(1)[0].skills[0],power=120,magic=True,bypass=False,
              fixed_formula=fixed,replace_script=True,effects=effects,hidden=False,extra=0)
    c=Cast(g,g.battle,1,s,False,0)
    c.out['check']={'reason':'合成'}
    c.check=lambda:True
    return c

def passive(m,x):
    validate_effects([x])
    m['passives']=[dict(x,_sid='passive',_slot=None,_index=0)]

class GenericHit(TestCase):
    def test_two_conditional_examples(self):
        c=make()
        x=dict(op='威力倍率',key='印记',amount=150,per_stack=50,active_only=True)
        validate_effects([x])
        attach(c.u,x,'p')
        for count,defense,roll,crit,n in [(3,466,90,True,714),(2,512,85,False,256)]:
            power=actual_power(120,c.u,lambda k:count)['result']
            self.assertEqual(power,360 if crit else 300)
            self.assertEqual(formula(c.s,100,power,(610,defense),1,roll,crit)['result'],n)
        self.assertEqual(actual_power(120,c.u,lambda k:0)['result'],120)
        self.assertEqual(actual_power(120,c.u,lambda k:3,follow=True)['result'],120)
        plan=share_plan(714,35,50,[1,3],'各自')
        self.assertEqual((plan['after'],[x['requested'] for x in plan['shares']]),(464,[124,124]))

    def test_cast_passive(self):
        c=make((dict(op='威力提升',amount=10,when='威力计算前'),))
        passive(c.m,dict(op='威力倍率',when='威力计算前',key='歌曲',amount=150,per_stack=50))
        passive(c.n,dict(op='减伤',when='威力受击前',amount=25,category='威力'))
        c.b.marks.append(Mark('歌曲',2,(1,0)))
        c.run()
        self.assertEqual(c.out['calculation']['power'],325)
        r=next(x for x in c.out['calculation']['steps'] if x['step']=='减伤')
        self.assertEqual(r['after'],r['before']*75//100)
        self.assertFalse(any(x.get('_this_hit') for p in (c.u,c.v) for x in p.buffs.values()))

    def test_stage_snapshot(self):
        x=dict(op='强化',key='魔攻',amount=1,target='自身')
        c=make(tuple(dict(x,when=w) for w in ('威力计算前','威力结算后')))
        c.u.stages['魔攻']=1
        expected=inputs(c.s,c.p,c.q,c.u,c.v)
        c.u.stages['魔攻']=0
        c.run()
        self.assertEqual(c.out['calculation']['offense'],str(expected[0]))
        self.assertEqual(c.out['calculation']['stages']['attack'],1)
        self.assertEqual(c.u.stages['魔攻'],2)

    def test_fixed_excluded(self):
        c=make((dict(op='威力倍率',amount=250,when='威力计算前'),),True)
        c.run()
        self.assertNotIn('power_plan',c.out)
        self.assertEqual(c.out['calculation']['power'],120)

    def test_order(self):
        c=make()
        for p,op,n in [(c.u,'增伤',40),(c.u,'虚弱',20),(c.v,'减伤',30),(c.v,'易伤',25)]:
            attach(p,dict(op=op,amount=n,category='威力'),op)
        c.v.defence['power_percent']=75
        steps=[]
        self.assertEqual(first_output(1000,c.u,c.v,True),735)
        self.assertEqual(first_output(103,c.u,c.v,True,trace=steps),75)
        self.assertEqual([r['after'] for r in steps[:4]],[144,115,80,100])
        self.assertEqual(first_output(103,c.u,c.v,False),103)

    def test_split(self):
        c=make()
        x=dict(op='伤害分摊',amount=50,category='威力',recipient='场下',distribution='均分')
        validate_effects([x])
        attach(c.v,x,'p')
        c.d.members[1].hp=2
        r=segment(c.g,0,102,power=True,source=1,extra=15)
        plan=r['shares'][0]
        self.assertEqual(sum(x['requested'] for x in plan['shares']),51)
        self.assertEqual(plan['shares'][0]['loss'],1)
        self.assertEqual(r['hp_loss'],66)
        for k in c.d.bench():c.d.members[k].hp=0
        self.assertEqual(segment(c.g,0,100,power=True,source=1)['hp_loss'],100)

    def test_split_before_shield_and_transfer(self):
        c=make()
        attach(c.v,dict(op='伤害分摊',amount=20,category='固伤'),'p')
        c.v.shield=10
        c.v.defence['transfer']=2
        r=segment(c.g,0,100,source=1)
        self.assertEqual(r['shares'][0]['shares'][0]['loss'],20)
        self.assertEqual((c.v.shield,r['transferred'],r['hp_loss']),(0,70,0))

    def test_split_all(self):
        c=make()
        attach(c.v,dict(op='伤害分摊',amount=100),'p')
        r=segment(c.g,0,100,source=1,power=True)
        self.assertEqual(r['hp_loss'],0)
        self.assertEqual(r['shares'][0]['shares'][0]['loss'],100)

    def test_reject(self):
        for x in (dict(op='伤害分摊',amount=101),dict(op='威力倍率',amount=100,per_stack=1),
                  dict(op='伤害分摊',amount=10,distribution='未知')):
            with self.assertRaises(ValueError):validate_effects([x])
