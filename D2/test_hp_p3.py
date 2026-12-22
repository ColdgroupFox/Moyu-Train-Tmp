"""P3 只做精力局部算例，不执行行动或回合。"""
from unittest import TestCase
from audit import Subject,received
from configuration import defence
from hp_core import recovery,worksheet
from lifecycle import Healing,LastStand,Team
from mechanics import hp_change
from segments import segment
from test_rules211 import context,apply
from test_rules215 import setup,sample

class Health(TestCase):
    def test_bounds(self):
        for hp in range(11):
            for floor in range(13):
                for n in range(13):
                    d=hp_change(hp,10,-n,floor=floor)
                    self.assertEqual(-d.actual,min(n,max(0,hp-floor)))
                    self.assertEqual(hp_change(hp,10,n).after,min(10,hp+n) if hp else 0)

    def test_forum_ratio(self):
        p=Subject(2000,100)
        for i,(op,n) in enumerate([('增疗',10),('增疗',25),('减疗',10),('减疗',20)]):
            p.modify(str(i),op,'全部',n,1)
        self.assertEqual(Healing().apply(p,1000),1080)
        self.assertEqual(Healing().apply(p,100),108)
        p.hp=100
        p.modify('overwrite','减疗','全部',10,1)
        self.assertEqual(Healing().apply(p,1000),1215)

    def test_environment(self):
        p=Subject(500,20,types=('萌',))
        p.modify('u','增疗','全部',100,1)
        p.modify('b','定额减疗','全部',7,1)
        self.assertEqual(Healing(80).apply(p,100,paradise=True),118)
        self.assertEqual(Healing(80).apply(p,100,miasma=True),43)

    def test_ceiling(self):
        for hp,gain in [(400,25),(425,0),(450,0),(0,0)]:
            h=recovery(hp,500,80,ceiling=85)
            self.assertEqual((h['actual'],h['after']),(gain,hp+gain))
        self.assertEqual(recovery(400,500,80,ceiling=85)['overflow'],0)
        self.assertEqual(recovery(490,500,80)['overflow'],70)

    def test_block_priority(self):
        p=Subject(500,100)
        h=Healing(blocked=True,reversed=True)
        self.assertEqual(h.apply(p,100),0)
        self.assertEqual(h.apply(p,100,source='真实回血'),0)
        self.assertEqual(h.apply(p,100,source='场下'),100)
        self.assertEqual(Healing(reversed=True).apply(p,100,source='真实回血'),100)

    def test_reversal(self):
        c=context(charges=1,reversal_lock=True)
        p=c.v
        p.shield=200
        p.buffs['lock']=sample(54)
        self.assertEqual(Healing(100,reversed=True).apply(p,600),-500)
        self.assertEqual((p.hp,p.shield,p.locks_left()),(0,200,1))
        r=segment(c.g,0,250)
        self.assertEqual((r['hp_before'],r['hp_delta'],r['hp_loss'],p.hp),(0,1,0,1))

    def test_true_loss(self):
        c=setup()
        p=c.v
        p.hp=40
        p.shield=100
        p.defence=defence(dict(charges=2,block_lethal=True,cap=10))
        p.buffs['lock']=sample(54)
        apply(c,sample(67))
        self.assertEqual((p.hp,p.shield,p.locks_left(),c.fixed_loss),(0,100,2,40))
        self.assertFalse(p.pending)

    def test_last_stand(self):
        p=Subject(500,75)
        p.buffs['lock']=sample(54)
        s=LastStand(100)
        r=s.strike(p,200,enemy_skill=True)
        self.assertFalse(s.used)
        self.assertEqual((r['hp_delta'],r['hp_loss']),(-25,25))
        p.buffs.clear()
        r=s.strike(p,200,enemy_skill=True)
        self.assertEqual((r['hp_delta'],r['hp_loss'],p.hp),(51,49,101))

    def test_lock_modes(self):
        for mode,expected in [('持续',(1,1,1)),('排队',(1,0,2)),('单次',(0,1,1))]:
            c=context(charges=2,mode=mode)
            p=c.v
            p.lose(501)
            p.lose(1)
            self.assertEqual((p.hp,p.locks_left(),len(p.pending)),expected)
            if not p.hp:
                c.b.on_ko(0)
                self.assertFalse(p.pending)

    def test_transfer(self):
        c=context(transfer=1)
        mate=c.b.teams[0].members[1]
        mate.hp=35
        r=segment(c.g,0,300)
        self.assertEqual((r['transferred'],r['hp_loss'],r['hp_delta'],mate.hp),(35,0,0,0))

    def test_conversion(self):
        c=context(convert=True)
        c.v.hp=480
        r=segment(c.g,0,250,source=1)
        self.assertEqual((r['hp_delta'],r['converted'],r['hp_loss']),(20,20,0))
        self.assertFalse(r['knocked_out'])

    def test_mixed(self):
        c=context()
        c.v.hp=110
        r=segment(c.g,0,100,power=True,extra=40)
        self.assertEqual((r['fixed_loss'],r['power_loss'],r['hp_delta']),(40,70,-110))
        self.assertTrue(r['mixed_estimate'] and r['knocked_out'])

    def test_revive(self):
        t=Team([Subject(200,10),Subject(500,0),Subject(300,0)])
        t.members[1].pending.append({})
        t.members[1].reversal_ko=True
        self.assertEqual(t.revive(999),1)
        self.assertEqual(t.members[1].hp,500)
        self.assertFalse(t.members[1].pending or t.members[1].reversal_ko)
        self.assertEqual(t.members[2].hp,0)

    def test_input(self):
        p=Subject(100,60,shield=100)
        self.assertRaises(ValueError,received,p,80,convert=101)
        self.assertEqual(p.shield,100)
        self.assertRaises(ValueError,worksheet,100,dict(current=101))

    def test_worksheet(self):
        rows=worksheet(500,dict(current=0,amount=600))
        self.assertTrue(all(r['after']==0 for r in rows[:-1]))
        self.assertEqual(rows[-1]['after'],500)

