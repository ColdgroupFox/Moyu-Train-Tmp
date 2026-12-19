"""P6.1 仅用独立状态、配置与计算函数。"""
from copy import deepcopy
from unittest import TestCase
from audit import Subject,STATS
from arena import Arena,defaults
from configuration import validate_effects
from stage_core import decide,worksheet
from test_rules211 import context,apply
from test_rules215 import setup
from damage_core import inputs
from dataclasses import replace

class Stage(TestCase):
    def test_bounds(self):
        for old in range(-6,7):
            p=Subject(10,10,stages={'攻击':old})
            for n in range(-12,13):
                self.assertEqual(decide(p,'攻击',n)['new'],min(6,max(-6,old+n)))
                self.assertEqual(p.stages['攻击'],old)
            self.assertEqual(decide(p,'攻击',3,cap_stage=3)['new'],min(max(old,3),old+3))

    def test_immune(self):
        p=Subject(1,1,immune_down=True,stages={'防御':2,'攻击':-3})
        self.assertEqual(p.change('防御',mode='reset')['reason'],'负面免疫')
        self.assertEqual(p.change('攻击',mode='invert')['new'],3)
        self.assertEqual(p.change('防御',-1,force=True)['new'],1)
        p.locked=True
        self.assertEqual(p.change('防御',-1,force=True)['reason'],'锁强')

    def test_all_lock(self):
        c=context()
        apply(c,dict(op='锁强',key='全部',duration=2,target='全场'))
        for t in c.b.teams:
            for p in t.members:
                self.assertEqual(set(p.locks),set(STATS))
                self.assertEqual(p.change('暴击',1)['new'],1)
        apply(c,dict(op='解锁',key='全部'))
        self.assertFalse(c.v.locks)
        self.assertTrue(c.b.teams[1].front.locks)

    def test_holy(self):
        c=context()
        t=c.b.teams[0]
        apply(c,dict(op='锁强',key='攻击',stage_rule='圣光祝福',duration=2))
        apply(c,dict(op='锁强',key='全部',duration=1))
        t.tick_locks()
        self.assertEqual(c.v.holy_locks,['攻击'])
        self.assertFalse(c.v.locks)
        t.tick_locks()
        self.assertFalse(c.v.holy_locks)

    def test_holy_lock_negative_immune_condition(self):
        from conditions import matches
        c=context()
        c.v.holy_locks=['攻击']
        self.assertFalse(matches(c,1,0,{'foe_negative_immune':True}))
        c.v.locks=['攻击']
        self.assertTrue(matches(c,1,0,{'foe_negative_immune':True}))

    def test_sign(self):
        c=context()
        c.v.stages=dict(攻击=3,防御=-2)
        c.v.critical=2
        apply(c,dict(op='重置',key='全部',direction='正向'))
        self.assertEqual(c.v.stages,dict(防御=-2))
        apply(c,dict(op='倒置',key='全部',direction='负向'))
        self.assertEqual(c.v.stages,dict(防御=2))
        self.assertEqual(c.v.critical,2)

    def test_dawn(self):
        p=Subject(10,10,stages=dict(攻击=3,速度=-4),critical=2,immune_down=True,holy_locks=['攻击'],locks=['速度'])
        p.dawn_reset()
        self.assertEqual((p.stages,p.critical),({},2))
        self.assertEqual(p.change('速度',1)['reason'],'锁强')

    def test_rules(self):
        p=Subject(10,10,stages=dict(攻击=3),immune_down=True)
        self.assertEqual(p.change('攻击',mode='reset',rule='衔烛移星')['new'],0)
        p.stages['攻击']=3
        p.locked=True
        self.assertEqual(p.change('攻击',mode='reset',rule='衔烛移星')['new'],3)
        self.assertEqual(p.change('攻击',mode='invert',rule='寂灭封印')['new'],-3)
        self.assertEqual(p.change('攻击',mode='invert',rule='寂灭封印')['new'],-3)

    def test_ignore_positive(self):
        c=setup()
        p,q=c.g.info(1)[0],c.g.info(0)[0]
        s=replace(p.skills[1],magic=False)
        apply(c,dict(op='无视强化',key='防御',direction='正向'))
        for n,d in [(2,q.defense),(-2,q.defense/2)]:
            c.v.stages['防御']=n
            self.assertEqual(inputs(s,p,q,c.b.teams[1].front,c.v)[1],d)
            self.assertEqual(c.v.stages['防御'],n)

    def test_override_expiry(self):
        c=context()
        c.v.stages=dict(防御=2,攻击=5)
        apply(c,dict(op='隐藏强化',key='防御',copy_stage='攻击',add_stage=2,duration=2),
              dict(op='无视强化',key='防御',duration=1))
        self.assertEqual(c.v.combat_stage('防御'),0)
        c.v.expire_modifiers()
        self.assertEqual(c.v.combat_stage('防御'),6)
        c.v.stages['攻击']=-3
        self.assertEqual(c.v.combat_stage('防御'),-1)
        c.v.expire_modifiers()
        self.assertEqual(c.v.combat_stage('防御'),2)

    def test_initial(self):
        cfg=defaults()
        a=cfg['teams'][0][0]['initial']
        a['stages']['攻击']=3
        a['modifiers']=[dict(op='无视强化',key='攻击',direction='正向'),
                        dict(op='强化反转',key='攻击',direction='正向')]
        before=deepcopy(a)
        rows=worksheet(a,[],2)
        self.assertEqual(a,before)
        self.assertEqual((rows[0]['real'],rows[0]['effective']),(3,0))
        p=Arena(cfg).game.battle.teams[0].front
        self.assertEqual(p.combat_stage('攻击'),0)
        self.assertEqual(rows[0]['changes'][0],p.change('攻击',2))

    def test_config(self):
        for x in [dict(op='无视强化',key='速度'),dict(op='无视强化',key='攻击',amount=1),
                  dict(op='隐藏强化',key='魔防',amount=1,add_stage=1)]:
            self.assertRaises(ValueError,validate_effects,[x])

