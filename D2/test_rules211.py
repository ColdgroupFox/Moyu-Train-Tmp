"""仅覆盖局部规则、配置、独立效果，不提交行动。"""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock
from arena import build,compile_pet,defaults,Arena
from test_rules29 import unit
from configuration import validate_effects
from conditions import matches_field, matches, fixed_amount, pp_targets, adjusted_stats
from lifecycle import Mark,Healing
from effects import Board,Move,Accuracy
from audit import Fields
from rules28 import ground
from phases import Phases
from operations import run_effects, notify_damage
from segments import segment

def context(**kwargs):
    p,t,g=unit(**kwargs)
    g.board=Board()
    g.sort_board=Board()
    g.expired=Board()
    g.recoveries=[]
    g.before=[0,0]
    g.pp=[[[4]*4],[[3]*4]]
    g._heal_context=lambda *args,**kw:Phases._heal_context(g,*args,**kw)
    g.heal=lambda *args:Phases.heal(g,*args)
    g.action_hook=lambda *args:Phases.action_hook(g,*args)
    g.change_pp=Mock()
    return NS(g=g,b=g.battle,i=1,j=0,k=1,key=11,output=110,v=p,r=g.info(0)[1]['local'],
              out={'theory':160,'check':{'hit':True}},s=NS(effects=[]),strike=Mock(),log=Mock())

def apply(c,*xs,phase='命中'):
    validate_effects(xs)
    c.s.effects=xs
    run_effects(c,phase)

class Additional(TestCase):
    def test_category(self):
        b=build('泷景')
        b['profiles'][0]=dict(category='变化',power=90,magic=True,attack_pct=120,defense_pct=80)
        s=compile_pet(b)[0].skills[0]
        self.assertEqual((s.category,s.magic,s.power),('变化',True,90))
        self.assertEqual(adjusted_stats(s,100,100),(120,80))

    def test_auto(self):
        b=build('泷景')
        b['profiles'][0]=dict(automatic=True,repeats=1,inducible=True)
        self.assertFalse(compile_pet(b)[0].skills[0].inducible)

    def test_apparent(self):
        _,r=Move(1,1).cast(sure=True,dodge='必闪',miss_on_dodge=True)
        self.assertTrue(r['hit'] and r['display_miss'] and r['evaded'])
        self.assertFalse(Move(1,1).cast(sure=True,dodge='必闪')[1]['evaded'])

    def test_elemental(self):
        for target in ('自身','全场','对方'):
            self.assertEqual(Move(1,1).cast(target=target,elemental=True,accuracy=Accuracy(extrapolate=True))[1]['hit'],target!='对方')
        self.assertTrue(Move(1,1).cast(sure=True,elemental=True)[1]['hit'])

    def test_immune(self):
        c=context()
        apply(c,dict(op='免疫',statuses=['恐惧'],amount=2))
        self.assertTrue(Phases.immune(c.g,0,'恐惧'))
        self.assertFalse(Phases.immune(c.g,0,'束缚'))
        c.g.turn+=2
        self.assertFalse(Phases.immune(c.g,0,'恐惧'))

    def test_shared_immunity(self):
        c=context()
        c.v.pid=10
        apply(c,dict(op='免疫',statuses=['睡眠'],scope='同编号'))
        t=c.b.teams[0]
        t.active=1
        self.assertFalse(Phases.immune(c.g,0,'睡眠'))
        t.front.pid=10
        self.assertTrue(Phases.immune(c.g,0,'睡眠'))

    def test_repeat(self):
        c=context(repeat_status='刷新')
        c.v.ticks={'剧毒':3}
        Fields().add_status(c.v,'剧毒')
        self.assertEqual(c.v.ticks,{'剧毒':0})

    def test_transfer(self):
        c=context()
        source=c.b.teams[1].front
        source.ticks={'恐惧':2}
        c.g.apply_status=lambda i,k,**kw:Fields().add_status(c.b.teams[i].front,k)
        apply(c,dict(op='转移异常',key='恐惧'))
        self.assertEqual((source.ticks,c.v.ticks),({},{'恐惧':0}))

    def test_split_field(self):
        b=Board((ground('阴雨',2),ground('暴晒',3)))
        self.assertTrue(matches_field(b,'天气'))
        self.assertFalse(matches_field(b,'无') or matches_field(b,'阴雨'))
        self.assertTrue(matches_field(b,'阴雨',0))

    def test_conditions(self):
        c=context()
        c.v.types=('水','火')
        self.assertTrue(matches(c,1,0,{'foe_pp_even':0,'foe_primary':'水','foe_type':'火','pp_odd':1,'hit':True,'foe_hp_ge':100}))
        self.assertFalse(matches(c,1,0,{'foe_primary':'火'}))

    def test_interleaved(self):
        c=context(cap=150)
        c.g.sort_board=c.g.board=Board().cast(ground('雷暴',3))
        c.r['reactions']=[dict(when='限伤',op='清场',key='己方非指定',exclude=['暴晒','阴雨','芬芳']),
                          dict(when='限伤',op='PP',amount=-1,all_slots=True)]
        validate_effects(c.r['reactions'])
        c.g.change_pp=lambda i,n,slots:c.g.pp[i][0].__setitem__(0,c.g.pp[i][0][0]+n)
        notify_damage(c,segment(c.g,0,160,power=True,source=1),True,False)
        apply(c,{'op':'固伤','when':'后置','basis':'理论威力','amount':80,
                 'if':{'not_field':'雷暴','order_field':'雷暴','pp_even':0,'hit':True}},phase='后置')
        c.strike.assert_called_once_with(128)
        self.assertEqual(c.v.hp,350)

    def test_basis(self):
        c=context()
        self.assertEqual(fixed_amount(c,dict(basis='威力输出',amount=150),1,0),165)
        c.g.rng=Mock()
        c.g.rng.randint.return_value=16
        self.assertEqual(fixed_amount(c,dict(basis='最大精力',range=[16,25]),1,0),80)

    def test_bench_attack(self):
        c=context()
        c.g.spec=[[None,NS(attack=100)],[]]
        c.g.info=lambda i:(NS(level=100,defense=100),{})
        self.assertEqual(fixed_amount(c,dict(basis='场下最高物攻',amount=100,roll=80),0,1),68)

    def test_cap_uses(self):
        c=context()
        apply(c,dict(op='限伤',amount=100,uses=1))
        self.assertEqual([segment(c.g,0,n)['hp_loss'] for n in (50,180,180)],[50,100,180])

    def test_first_cap(self):
        c=context(first_cap=80)
        self.assertEqual([segment(c.g,0,110)['hp_loss'] for _ in range(2)],[80,110])
        c.g.turn+=1
        self.assertEqual(segment(c.g,0,110)['hp_loss'],80)

    def test_pre(self):
        c=context(pre_heal=40)
        c.v.hp=10
        self.assertEqual(segment(c.g,0,30)['hp'],20)

    def test_lethal(self):
        c=context(charges=1,block_lethal=True)
        self.assertEqual(segment(c.g,0,800)['hp_loss'],0)
        self.assertEqual(c.v.locks_left(),0)
        self.assertTrue(c.v.pending)

    def test_mercy(self):
        c=context()
        c.v.shield=200
        segment(c.g,0,800,bypass=True,mercy=True,power=True)
        self.assertEqual((c.v.hp,c.v.shield),(1,200))

    def test_reversal_blocked(self):
        c=context(reversal_lock=True,charges=1,block=80)
        Healing(reversed=True).apply(c.v,500)
        segment(c.g,0,60)
        self.assertEqual(c.v.hp,0)
        self.assertTrue(segment(c.g,0,100)['restored_to_one'])

    def test_bench_pp(self):
        c=context()
        t=c.b.teams[0]
        t.members[1].hp=0
        self.assertEqual(pp_targets(t,'场下存活'),[])
        apply(c,dict(op='PP',members='场下阵亡',amount=-2,allow_protected=True,all_slots=True))
        c.g.change_pp.assert_called_once_with(0,-2,member=1,slots=None,allow_protected=True)

    def test_overflow(self):
        c=context(overflow_mark='印',revive_mark='印',charges=1)
        c.v.hp=490
        self.assertEqual(c.g.heal(0,120),10)
        self.assertEqual(c.b.stacks(0,'印'),110)
        c.v.lose(500)
        Phases.recover(c.g,True,0)
        self.assertEqual((c.v.hp,c.b.stacks(0,'印')),(111,0))

    def test_revive_once_per_charge(self):
        c=context(charges=2,mode='排队',hp=10)
        c.g.info(0)[1]['passives']=[dict(op='PP',when='复活后',target='自身',amount=1)]
        c.v.lose(600)
        c.v.lose(600)
        Phases.recover(c.g,False,0)
        self.assertEqual(c.g.change_pp.call_count,0)
        Phases.recover(c.g,True,0)
        Phases.recover(c.g,True,0)
        self.assertEqual((c.v.hp,len(c.g.recoveries),c.g.change_pp.call_count),(21,2,2))

    def test_mark_slot(self):
        c=context()
        c.b.marks=[Mark('印',2,(0,0),remaining=1,source=(0,0),source_slot=2)]
        c.b.tick_marks((0,0),0)
        self.assertTrue(c.b.marks)
        c.b.tick_marks((0,0),2)
        self.assertFalse(c.b.marks)

    def test_passive(self):
        c=context()
        c.v.hp=400
        c.g.info(0)[1]['passives']=[dict(when='主动换入',op='回复',target='自身',amount=30)]
        c.g.action_hook(0,'主动换入',Mock())
        self.assertEqual(c.v.hp,430)

    def test_induce_reflection(self):
        c=context()
        c.g.induce=Mock()
        c.g.selected=[0,1]
        c.j=c.i
        c.r.update(induce=[1,2],induce_source=[1,0,1])
        apply(c,dict(op='诱导',amount=2))
        self.assertTrue(c.r['induce_detached'])

    def test_pp_exceptions(self):
        c=context()
        apply(c,dict(op='PP',amount=2,exclude_ids=[3910],members='场下存活'))
        c.g.change_pp.assert_called_once_with(0,2,member=1,slots=[0],exclude_ids=[3910])

    def test_config(self):
        cfg=defaults()
        cfg['teams'][0][0]['initial']['passives']=[dict(when='行动后',op='回复',amount=60,target='自身')]
        a=Arena(cfg)
        self.assertEqual(a.game.turn,0)
        self.assertTrue(a.game.info(0)[1]['passives'])
        with self.assertRaises(ValueError):validate_effects([{'op':'回复','if':{'unknown':True}}])

