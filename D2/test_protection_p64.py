"""防护的单段入口、计数及独立配置试算。"""
from unittest import TestCase
from copy import deepcopy
from test_rules211 import context,apply
from arena import defaults,compile_pet,Arena
from configuration import validate_effects,defence
from rules28 import recover_pet
from segments import segment
from protection_core import worksheet

class Protection(TestCase):
    def test_order(self):
        c=context(override=200,percent=80,block=20,cap=60,floor=450)
        c.v.shield=70
        r=segment(c.g,0,300)
        self.assertEqual([r[k] for k in ('direct','scaled','after_block','after_shield','limited','hp_loss')],[200,160,140,70,60,50])
        self.assertEqual((r['excess'],r['prevented'],r['shield_broken']),(10,10,True))

    def test_special_cap_counter(self):
        from types import SimpleNamespace as NS
        c=context(cap=40)
        c.r.update(odd=False)
        c.g.info=lambda i:(NS(name='噬元械龙',awake=True),dict(local=c.r))
        self.assertEqual(segment(c.g,0,300)['cap_source'],'常驻')
        self.assertNotIn('caps',c.r)
        del c.v.defence['cap']
        self.assertEqual(segment(c.g,0,300)['cap_source'],'专属')
        self.assertEqual(c.r['caps'],1)

    def test_same_skill_two_caps(self):
        c=context()
        apply(c,dict(op='限伤',amount=60,uses=1),dict(op='限伤',amount=80,uses=1))
        self.assertEqual([segment(c.g,0,120)['hp_loss'] for _ in range(3)],[60,80,120])

    def test_tied_sources(self):
        c=context(first_cap=80)
        apply(c,dict(op='限伤',amount=80,uses=1))
        self.assertEqual([segment(c.g,0,90)['hp_loss'] for _ in range(3)],[80,80,90])
        c.g.turn+=1
        self.assertEqual(segment(c.g,0,90)['hp_loss'],80)

    def test_permanent_cap(self):
        c=context(cap=100,first_cap=100)
        apply(c,dict(op='限伤',amount=100,uses=1))
        self.assertEqual(segment(c.g,0,150)['cap_source'],'常驻')
        del c.v.defence['cap']
        self.assertEqual([segment(c.g,0,150)['hp_loss'] for _ in range(3)],[100,100,150])

    def test_threshold(self):
        c=context(first_cap=100)
        c.v.shield=100
        self.assertFalse(segment(c.g,0,200)['capped'])
        self.assertEqual(segment(c.g,0,120)['excess'],20)
        self.assertEqual(segment(c.g,0,120)['hp_loss'],120)

    def test_block(self):
        c=context(block=20)
        apply(c,dict(op='段减',amount=80,uses=1,target='对方'))
        self.assertEqual(segment(c.g,0,20)['hp_loss'],0)
        r=segment(c.g,0,150,power=True,extra=50,parts=3)
        self.assertEqual((r['display'],r['hp_loss']),([-34]*3,100))
        self.assertEqual(segment(c.g,0,120)['hp_loss'],100)

    def test_shield(self):
        c=context()
        c.v.shield=65530
        apply(c,dict(op='护盾',amount=10))
        self.assertEqual(c.v.shield,4)
        apply(c,dict(op='刷新盾',amount=80))
        self.assertFalse(segment(c.g,0,100,bypass=True)['shield_broken'])
        self.assertEqual(c.v.shield,80)
        apply(c,dict(op='清除护盾'))
        self.assertEqual(c.v.shield,0)

    def test_floor(self):
        c=context(charges=1,block_lethal=True)
        apply(c,dict(op='锁血',amount=50,uses=1,target='对方'))
        segment(c.g,0,450)
        self.assertEqual(c.v.hp_floor(),50)
        segment(c.g,0,90)
        self.assertEqual((c.v.hp,c.v.hp_floor(),c.v.locks_left()),(50,0,1))
        self.assertTrue(segment(c.g,0,50)['rescued'])

    def test_static_floor(self):
        c=context(floor=80)
        c.v.hp=50
        self.assertEqual(segment(c.g,0,100)['hp'],50)
        self.assertEqual(c.v.true_loss(100),50)

    def test_pending_lethal(self):
        for mode,want in [('持续',(500,1,1)),('单次',(0,1,1)),('排队',(500,2,0))]:
            c=context(mode=mode,charges=2,block_lethal=True)
            for _ in range(2):segment(c.g,0,600)
            self.assertEqual((c.v.hp,len(c.v.pending),c.v.locks_left()),want)

    def test_delayed_pp(self):
        c=context(charges=1,hp=50,pp=75)
        values=[8,7,1,0]
        segment(c.g,0,600)
        self.assertFalse(recover_pet(c.v,values,False,c.v.heal))
        self.assertEqual((c.v.hp,values),(1,[8,7,1,0]))
        recover_pet(c.v,values,True,c.v.heal)
        self.assertEqual((c.v.hp,values),(51,[2,2,1,0]))

    def test_transfer(self):
        c=context(transfer=1,charges=1,cap=100,convert=True)
        c.v.shield=60
        c.v.hp=40
        mate=c.b.teams[0].members[1]
        mate.hp=80
        r=segment(c.g,0,180,source=1)
        self.assertEqual((r['transferred'],r['excess'],c.v.hp,c.v.locks_left()),(80,20,40,1))
        self.assertEqual(segment(c.g,0,180,source=1)['converted'],100)

    def test_preview(self):
        build=defaults()['teams'][0][0]
        pet=compile_pet(build)[0]
        initial=build['initial']
        initial.update(hp=220,shield=90,defence=dict(first_cap=90,charges=1,hp=40,pp=50))
        old=deepcopy(initial)
        rows=worksheet(pet,initial,dict(power=150,fixed=50,count=4))
        self.assertEqual([r['final'] for r in rows],[130,41,0])
        self.assertEqual(rows[1]['recovery'],40)
        self.assertEqual(old,initial)

    def test_invalid(self):
        for op in ('段减','锁血','限伤'):
            for n in (0,-1,True):
                with self.assertRaises(ValueError):validate_effects([dict(op=op,amount=20,uses=n)])
        with self.assertRaises(ValueError):defence(dict(floor=-1))

    def test_share(self):
        cfg=defaults()
        team=cfg['teams'][0]
        team[1]=deepcopy(team[0])
        for b in team[:2]:b['initial']['defence']=dict(charges=2,share_charges=True)
        g=Arena(cfg).game
        p,q=g.battle.teams[0].members[:2]
        p.lose(p.hp)
        self.assertEqual(q.locks_left(),1)
