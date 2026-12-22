"""仅检查配置、公式和独立效果。禁止推进回合。"""
from unittest import TestCase
from unittest.mock import Mock
from arena import Arena,defaults,compile_pet,build
from audit import Subject
from rules28 import critical,ground
from lifecycle import Healing
from ladder import Cast
from replay import death_hooks
from segments import segment
from test_rules211 import context,apply
from configuration import validate_effects


class Glossary(TestCase):
    def test_crit_order(self):
        rng=Mock()
        self.assertEqual(critical(0,0,rng,force=True,immune=True),(100,True))
        self.assertEqual(critical(100,2,rng,immune=True),(0,False))
        rng.randrange.assert_not_called()

    def formula(self,**profile):
        cfg=defaults()
        cfg['teams'][0][0]=build('泷景')
        cfg['teams'][1][0]=build('圣裁战龙王')
        cfg['rules']['crit']=100
        cfg['teams'][0][0]['profiles'][1]=profile
        g=Arena(cfg).game
        g.turn=1
        g.first=0
        g.hurt=[0,0]
        c=Cast(g,g.battle,0,g.spec[0][0].skills[1],False,1)
        c.strike=Mock()
        c.attack()
        return c

    def test_shared_rate(self):
        self.assertEqual(self.formula().out['crit_rate'],100)
        self.assertRaises(ValueError,self.formula,crit_rate=0)

    def test_formula_fixed(self):
        c=self.formula(fixed_formula=True)
        self.assertGreater(c.out['formula_fixed'],0)
        c.strike.assert_called_once_with(c.out['formula_fixed'])
        self.assertEqual((c.output,c.out['critical']),(0,False))

    def test_profiles(self):
        for x in (dict(crit_rate=101),dict(force_crit=1),dict(hidden=True,fixed_formula=True)):
            b=build('泷景')
            b['profiles'][1]=x
            self.assertRaises(ValueError,compile_pet,b)

    def test_reverse(self):
        c=context()
        c.v.stages['攻击']=2
        apply(c,dict(op='强化反转',key='攻击',duration=2))
        c.v.change('攻击',2)
        self.assertNotIn('攻击',c.v.stages)
        c.v.change('速度',1)
        self.assertEqual(c.v.stages['速度'],1)
        c.v.expire_modifiers()
        c.v.change('攻击',-1)
        self.assertEqual(c.v.stages['攻击'],1)
        c.v.expire_modifiers()
        self.assertFalse(c.v.modifiers)

    def test_efficiency(self):
        c=context()
        apply(c,dict(op='强化减效',amount=50,key='魔攻'),dict(op='强化增效',amount=100,key='攻击'))
        c.v.change('魔攻',2)
        c.v.change('攻击',2)
        self.assertEqual(c.v.stages,{'魔攻':1,'攻击':4})
        c.v.change('攻击',mode='invert')
        self.assertEqual(c.v.stages['攻击'],-4)

    def test_hidden(self):
        c=context()
        c.v.stages={'防御':4}
        apply(c,dict(op='隐藏强化',key='防御',amount=0))
        self.assertEqual(c.v.combat_stage('防御'),0)
        self.assertEqual(c.v.stages,{'防御':4})
        c.v.expire_modifiers()
        self.assertEqual(c.v.combat_stage('防御'),4)

    def test_healing(self):
        c=context()
        c.v.hp=10
        xs=[dict(op='增疗',amount=10),dict(op='增疗',amount=25),
            dict(op='减疗',amount=20),dict(op='减疗',amount=10)]
        apply(c,*xs)
        apply(c,*xs)
        self.assertEqual(c.g.heal(0,200),243)
        self.assertEqual(len(c.v.modifiers),3)

    def test_paradise(self):
        c=context()
        c.v.hp=50
        c.v.types=('萌',)
        apply(c,dict(op='减疗',amount=70),dict(op='定额增疗',amount=5))
        c.g.board=c.g.board.cast(ground('乐园',3))
        self.assertEqual(c.g.heal(0,100),130)
        self.assertEqual(Healing(reversed=True).apply(c.v,100,paradise=True),-100)
        self.assertEqual(c.g.heal(0,100,'药剂'),100)

    def test_recovery_ceiling(self):
        c=context()
        apply(c,dict(op='压低血限',amount=85))
        self.assertEqual(c.g.heal(0,100),0)
        self.assertEqual(c.v.hp,500)
        c.v.hp=400
        self.assertEqual(c.g.heal(0,100),25)
        self.assertEqual(c.v.maximum,500)

    def test_true_heal(self):
        p=Subject(500,100)
        self.assertEqual(Healing(100,reversed=True).apply(p,80,source='真实回血'),80)
        self.assertEqual(Healing(blocked=True).apply(p,80,source='真实回血'),0)

    def test_immunity(self):
        c=context()
        c.j=c.i
        apply(c,dict(op='免伤',duration=2))
        c.v.shield=60
        self.assertEqual(segment(c.g,0,200)['hp_loss'],0)
        self.assertEqual(c.v.shield,60)
        c.v.expire_modifiers()
        c.v.expire_modifiers()
        self.assertEqual(segment(c.g,0,200)['hp_loss'],140)

    def test_lethal_bench(self):
        c=context()
        t=c.b.teams[0]
        self.assertEqual(t.bench_damage(300)['losses'][1],199)
        self.assertEqual(t.bench_damage(300,lethal=True)['losses'][1],1)
        self.assertRaises(ValueError,validate_effects,[dict(op='固伤',lethal=True)])

    def test_death(self):
        c=context()
        c.v.hp=0
        other=c.b.teams[1].front
        c.g.info(0)[1]['passives']=[dict(when='亡语',op='固伤',amount=600)]
        c.g.recover=Mock()
        emit=Mock()
        death_hooks(c.g,[c.v,other],{0},emit)
        self.assertEqual(other.hp,500)
        death_hooks(c.g,[c.v,other],set(),emit)
        self.assertEqual(other.hp,0)
        self.assertEqual(emit.call_count,1)

    def test_confinement_survivor(self):
        c=context()
        c.b.confined=[2,3]
        c.v.hp=0
        c.b.on_ko(0)
        self.assertEqual(c.b.confined,[0,0])
        c.b._exit(0)
        self.assertEqual(c.b.confined,[0,0])

    def test_forms(self):
        c=context()
        apply(c,dict(op='切换形态',key='觉醒'),{'if':{'foe_form':'觉醒'},'op':'强化','key':'魔攻','amount':2})
        self.assertEqual(c.v.stages,{'魔攻':2})
        apply(c,dict(op='切换形态',key='常态'),{'if':{'foe_form':'觉醒'},'op':'强化','key':'魔攻','amount':2})
        self.assertEqual(c.v.stages,{'魔攻':2})
