import unittest
from random import Random
from audit import Subject, Fields, Slot, received
from mechanics import Action
from lifecycle import Battle, Team, Mark, LastStand, Healing, drain, reflect


def team():
    return Team([Subject(100,100), Subject(100,40), Subject(100,1)])


def play(b, first=None, second=None, **kw):
    effects = {(i,0,'效果'):f for i,f in enumerate((first,second)) if f}
    return b.play((Action(12,100),Action(9,50)),Fields(),rng=Random(1),
                  effects=effects,**kw)[::2]


class HP(unittest.TestCase):
    def setUp(self):
        self.p = Subject(200,50,shield=100)

    def test_block_over_reverse(self):
        self.assertEqual(Healing(blocked=True,reversed=True).apply(self.p,80),0)

    def test_reverse_bypasses_shield(self):
        self.assertEqual(Healing(75,reversed=True).apply(self.p,80),-50)
        self.assertEqual(self.p.shield,100)
        self.assertEqual(self.p.heal(10),0)

    def test_exempt(self):
        for k in ('寄生','场下','药剂','伤害转治疗'):
            self.assertEqual(Healing(blocked=True).apply(self.p,10,source=k),10)

    def test_chain(self):
        self.assertEqual(Healing(50,chain=50).apply(self.p,100),25)

    def test_miasma(self):
        self.assertEqual(Healing(75).apply(self.p,80,miasma=True),40)
        self.p.types=('毒',)
        self.assertEqual(Healing(75).apply(self.p,80,miasma=True),20)

    def test_first_output(self):
        r=received(self.p,90,block=20)
        self.assertEqual(r['hp_loss'],0)
        self.assertEqual(drain(self.p,r['output'],50),45)

    def test_reflection(self):
        self.assertEqual(reflect(self.p,120)['hp_loss'],20)

    def test_pending(self):
        stand=LastStand(60)
        for _ in range(2):
            r=stand.strike(self.p,200,enemy_skill=False)
            self.assertTrue(r['pending'])
            self.assertEqual(self.p.hp,1)
        self.assertTrue(stand.strike(self.p,15,enemy_skill=True)['triggered'])
        self.assertEqual(self.p.hp,61)
        self.assertEqual(stand.strike(self.p,100,enemy_skill=True)['hp'],0)

    def test_immediate(self):
        self.assertEqual(LastStand(60,True).strike(self.p,150,enemy_skill=False)['hp'],61)

    def test_nonlethal(self):
        self.assertFalse(LastStand(50).strike(self.p,149,enemy_skill=True)['triggered'])

    def test_splash(self):
        t=team()
        t.members[1].shield=100
        self.assertEqual(t.bench_damage(100)['losses'],{1:39,2:0})
        self.assertEqual(t.front.hp,100)

    def test_single(self):
        t=team()
        self.assertEqual(t.bench_damage(20,reduction=50)['losses'][1],10)
        self.assertFalse(t.bench_damage(20,targets=[1],reduction=50)['splash'])
        self.assertEqual(t.members[1].hp,10)

    def test_revive(self):
        t=team()
        for p in t.members:p.hp=0
        self.assertEqual(t.revive(200),1)
        self.assertEqual(t.members[1].hp,100)
        self.assertIsNone(t.revive(10,[1]))
        self.assertEqual(t.revive(10,[2]),2)


class Rounds(unittest.TestCase):
    def setUp(self):
        self.b=Battle((team(),team()))

    def test_expel(self):
        self.b.teams[0].front.ticks['中毒']=0
        self.b.teams[1].front.ticks['中毒']=0
        b,log=play(self.b,lambda x:x.expel(0,1),lambda x:self.fail(),
                   followups=((),(2,)))
        self.assertEqual(b.teams[0].front.hp,100)
        self.assertLess(b.teams[1].members[0].hp,100)
        self.assertEqual(b.teams[1].active,1)
        self.assertEqual(self.b.teams[1].active,0)
        self.assertFalse(any(e['event']=='出招' and e['side']==1 for e in log))

    def test_late_immunity_loss(self):
        self.b.teams[1].immune=True
        b,_=play(self.b,lambda x:x.expel(0,1),lambda x:setattr(x.teams[1],'immune',False))
        self.assertEqual(b.teams[1].active,1)

    def test_immune(self):
        self.b.teams[1].immune=True
        b,_=play(self.b,lambda x:x.expel(0,1))
        self.assertEqual(b.teams[1].active,0)

    def test_no_reserve(self):
        self.b.teams[1].members=self.b.teams[1].members[:1]
        b,_=play(self.b,lambda x:x.expel(0,1),lambda x:x.teams[0].front.lose(10))
        self.assertEqual(b.teams[0].front.hp,90)

    def test_self_expel(self):
        b,_=play(self.b,lambda x:x.expel(0,0),lambda x:x.teams[0].front.lose(10))
        self.assertEqual(b.teams[0].members[0].hp,90)
        self.assertEqual(b.teams[0].active,1)

    def test_confinement(self):
        hit=lambda x:x.teams[0].front.lose(10)
        b,_=play(self.b,lambda x:x.confined.__setitem__(1,2),hit)
        for hp in (90,90,80):
            b,_=play(b,None,hit)
            self.assertEqual(b.teams[0].front.hp,hp)

    def test_exit(self):
        self.b.confined[1]=2
        self.b.restricted[1]=3
        self.assertRaises(ValueError,self.b.switch,1,1,rng=Random())
        self.b.switch(0,1,rng=Random())
        self.assertEqual(self.b.confined[1]+self.b.restricted[1],0)

    def test_double_ko(self):
        self.b.restricted[1]=3
        for side in (0,1):
            b,_=play(self.b,lambda x:[t.front.lose(100) for t in x.teams])
            b.switch(side,2,rng=Random(1))
            b.switch(1-side,2,rng=Random(1))
            self.assertEqual(b.teams[1].active,1 if side else 2)

    def test_replacement(self):
        self.b.restricted[1]=3
        b,_=play(self.b,lambda x:x.teams[1].front.lose(100))
        self.assertEqual(b.switch(1,2,rng=Random(1)),1)
        self.assertEqual(b.switch(1,2,rng=Random(1)),2)
        self.assertRaises(ValueError,b.switch,1,1,rng=Random())

    def test_shared(self):
        self.b.marks=[Mark('共享',2,(0,None)),Mark('共享',1,(0,0),((0,0),)),
                      Mark('易损',1,(1,0),remaining=2)]
        self.assertEqual(self.b.stacks(0,'共享'),3)
        self.b.switch(0,1,rng=Random())
        self.assertEqual(self.b.stacks(0,'共享'),2)
        self.b.tick_marks()
        self.assertEqual(self.b.stacks(1,'易损'),1)
        self.b.tick_marks()
        self.assertEqual(self.b.stacks(1,'易损'),0)

    def test_blood_moon(self):
        p=self.b.teams[0].front
        p.types=('恶魔',)
        p.hp=10
        self.b.healing[0]=Healing(50)
        b,_,_=self.b.play((Action(12,10),Action(9,10)),Fields(Slot('血月',2)),rng=Random())
        # 场地回复走常规治疗路径，同样受 50% 减疗影响。
        self.assertEqual(b.teams[0].front.hp,50)
        self.assertEqual(self.b.healing[0].apply(p,80),40)

class Example(unittest.TestCase):
    def test_four_turns(self):
        from example_lifecycle import demo
        trace=demo()
        self.assertEqual([r['active'][1] for r in trace],[0,0,0,1])
        self.assertEqual([r['hp'] for r in trace],[[[130],[180,120]]]*4)
