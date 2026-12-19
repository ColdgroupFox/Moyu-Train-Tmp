"""D2.14 只调用局部规则与编译器，不推进对局。"""
from unittest import TestCase
from fractions import Fraction
from unittest.mock import Mock
from arena import Arena,defaults
from test_rules211 import context,apply
from rules28 import relation,ground,project
from effects import Board
from lifecycle import Healing
from segments import segment
from phases import Phases
from configuration import validate_effects


class Conflicts(TestCase):
    def test_lock_team(self):
        c=context()
        t=c.b.teams[0]
        apply(c,dict(op='锁强',key='攻击',duration=6))
        for p in t.members:self.assertEqual(p.change('攻击',1)['new'],0)
        apply(c,dict(op='锁强',key='攻击',duration=1))
        t.tick_locks()
        for p in t.members:self.assertEqual(p.change('攻击',1)['new'],1)

    def test_holy(self):
        t=context().b.teams[0]
        t.lock_stage('攻击',duration=6)
        t.lock_stage('攻击',holy=True,duration=2)
        self.assertFalse(t.lock_stage('攻击',duration=5))
        t.tick_locks()
        self.assertEqual(t.members[1].holy_locks,['攻击'])
        t.tick_locks()
        self.assertFalse(t.members[1].holy_locks or t.front.locks)

    def test_initial_lock(self):
        cfg=defaults()
        cfg['teams'][0][0]['initial']['locks']=['速度']
        t=Arena(cfg).game.battle.teams[0]
        self.assertEqual(t.members[1].change('速度',1)['new'],0)

    def test_queen(self):
        for kw in [dict(reverse=True),dict(neutral=True),dict(reverse=True,neutral=True)]:
            self.assertEqual(relation('机械',('普通',),force=True,**kw),2)
        self.assertEqual(relation('机械',('普通',),force=True,deny_effective=True),1)

    def test_resist(self):
        for t in [('普通',),('冰',),('火','水')]:
            self.assertEqual(relation('机械',t,resist=True),Fraction(1,2))

    def test_field_block(self):
        p=context().v
        p.hp=100
        self.assertEqual(Healing(blocked=True).apply(p,80,source='场地'),0)
        self.assertEqual(Healing(blocked=True).apply(p,80),0)

    def test_field_reverse(self):
        p=context().v
        p.hp=20
        self.assertEqual(Healing(reversed=True).apply(p,80,source='场地'),-20)
        p.hp=100
        self.assertEqual(Healing(reversed=True).apply(p,80),-80)

    def test_convert(self):
        c=context(convert=True,charges=1,block_lethal=True)
        c.v.hp=200
        self.assertEqual(segment(c.g,0,80)['hp_loss'],80)
        self.assertEqual(segment(c.g,0,20,source=0)['hp_loss'],20)
        self.assertEqual(segment(c.g,0,150,source=1)['converted'],150)
        self.assertEqual(c.v.locks_left(),1)

    def test_empty_induce(self):
        g=Arena().game
        g.pp[0][0][1]=0
        self.assertFalse(g.induce(0,1,2))
        g.pp[0][0][1]=1
        self.assertNotIn('induce',g.info(0)[1]['local'])
        self.assertTrue(g.induce(0,1,2))
        self.assertEqual(g.legal(0),['m1'])


from extensions214 import cast_ground,finish_board,relation_types,percent_delete,recycle,register

class Extensions(TestCase):
    def test_shorten(self):
        c=context()
        cast_ground(c.g,1,'阴雨',5,False)
        apply(c,dict(op='缩短场效',target='全场',amount=2))
        self.assertEqual([f.left for f in c.g.board.sides],[3,3])
        apply(c,dict(op='缩短场效',amount=3))
        self.assertEqual(c.g.board,Board())

    def test_summon_long(self):
        c=context()
        apply(c,dict(op='召唤延长',key='天气',amount=2))
        cast_ground(c.g,1,'阴雨',5,False)
        self.assertEqual(c.g.board.sides[0].left,7)

    def test_summon_short(self):
        c=context()
        apply(c,dict(op='召唤缩短',amount=5))
        cast_ground(c.g,1,'阴雨',5,False)
        self.assertEqual(c.g.board.sides[0].left,5)
        cast_ground(c.g,0,'暴晒',5,False)
        self.assertEqual(c.g.board,Board())

    def test_end_long(self):
        c=context()
        apply(c,dict(op='结算延长',amount=2,target='全场'))
        cast_ground(c.g,1,'阴雨',5,False)
        self.assertEqual([f.left for f in finish_board(c.g)[0].sides],[6,6])

    def test_end_short(self):
        c=context()
        apply(c,dict(op='结算缩短',amount=2,key='环境'))
        cast_ground(c.g,1,'乐园',5,False,0)
        cast_ground(c.g,1,'阴雨',5,False,1)
        c.g.board,_=finish_board(c.g)
        self.assertEqual([f.left for f in c.g.board.sides],[2,4])
        b,e=finish_board(c.g)
        self.assertEqual((b.sides[0].left,e.sides[0].name),(0,'乐园'))

    def test_relation_override(self):
        c=context()
        p=c.b.teams[1].front
        old=c.v.types
        apply(c,dict(op='修改属性',key='火'),dict(op='修改属性',key='冰',scope='宠物',target='对方'))
        self.assertEqual(relation_types(p,c.v,'水'),('火',('冰',)))
        c.v.expire_modifiers()
        self.assertEqual(relation_types(p,c.v,'水'),('火',old))

    def test_speed(self):
        cfg=defaults()
        speed=Arena(cfg).observe()['actual'][0][-1]
        cfg['teams'][0][0]['initial']['modifiers']=[dict(op='提升速度',amount=100,duration=5)]
        a=Arena(cfg)
        p=a.game.battle.teams[0].front
        p.expire_modifiers()
        for _ in range(5):
            self.assertEqual(a.observe()['actual'][0][-1],speed+100)
            p.expire_modifiers(ordering=True)
        self.assertEqual(a.observe()['actual'][0][-1],speed)

    def test_follow(self):
        g=Arena().game
        p,q=[t.front for t in g.battle.teams]
        for t in (p,q):register(t,dict(op='跟随回血',amount=50),'a')
        p.hp=p.maximum-40
        q.hp=100
        self.assertEqual(g.heal(0,80),40)
        self.assertEqual(q.hp,120)
        g.heal(0,80)
        self.assertEqual(q.hp,120)

    def test_percent(self):
        g=Arena().game
        x=dict(op='比例删',amount=50,slot=1,basis='剩余PP')
        validate_effects([x])
        g.pp[0][0][1]=7
        self.assertEqual(percent_delete(g,0,x,[0])['0/1'],3)
        x['basis']='最大PP'
        self.assertEqual(percent_delete(g,0,x,[0])['0/1'],4)

    def test_recycle(self):
        g=Arena().game
        x=dict(op='化奶',amount=5,slot=1)
        validate_effects([x])
        g.pp[0][0][1]-=3
        self.assertEqual(recycle(g,0,x)['gain'],0)
        g.battle.teams[0].members[1].hp=0
        before=sum(g.pp[0][1])
        self.assertEqual(recycle(g,0,x)['gain'],3)
        self.assertEqual(before-sum(g.pp[0][1]),3)
        self.assertEqual(recycle(g,0,x)['gain'],0)

    def test_rage(self):
        c=context(cap=100)
        c.v.shield=20
        apply(c,dict(op='限伤转怒',target='对方'))
        segment(c.g,0,170)
        self.assertEqual(c.b.stacks(0,'怒气'),50)

    def test_bounce(self):
        cfg=defaults()
        for side in cfg['teams']:
            side[0]['awake']=False
            side[0]['initial']['modifiers']=[dict(op='异常反弹')]
        g=Arena(cfg).game
        self.assertEqual(g.apply_status(0,'睡眠',source=1),'反弹：已记录')
        self.assertIn('睡眠',g.battle.teams[1].front.ticks)
        self.assertNotIn('睡眠',g.battle.teams[0].front.ticks)

    def test_bad_options(self):
        for x in [dict(op='比例删',amount=101),dict(op='修改属性'),dict(op='化奶',amount=0),
                  dict(op='异常反弹',key='未知'),dict(op='召唤缩短',key='未知')]:
            with self.assertRaises(ValueError):validate_effects([x])


    def test_converted_follow(self):
        c=context(convert=True)
        c.v.hp=200
        q=c.b.teams[1].front
        q.hp=100
        apply(c,dict(op='跟随回血',amount=50))
        segment(c.g,0,80,source=1)
        self.assertEqual(q.hp,140)

    def test_recycle_protected_destination(self):
        g=Arena().game
        g.pp[0][0][1]=0
        t=g.battle.teams[0]
        t.front.defence['protected']=[1]
        t.members[1].hp=0
        before=list(g.pp[0][1])
        self.assertEqual(recycle(g,0,dict(amount=5,slot=1))['gain'],0)
        self.assertEqual(g.pp[0][1],before)

    def test_locked_ground(self):
        c=context()
        cast_ground(c.g,1,'锁定',3,False)
        apply(c,dict(op='召唤缩短',amount=10),dict(op='缩短场效',amount=5))
        self.assertFalse(cast_ground(c.g,0,'阴雨',5,False))
        self.assertEqual(c.g.board.sides[0].left,3)

