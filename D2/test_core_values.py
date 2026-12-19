"""纯数值层验收。无需数据库、宠物脚本、随机源或回合。"""
from fractions import Fraction
from unittest import TestCase
from mechanics import stat,boosted,damage,relation,hp_change,pp_change,pp_cost,CHART,GODS

class Values(TestCase):
    def test_panel(self):
        bag=stat(158,31,252,100,bond=30,nature=110)
        self.assertEqual((bag,bag+90+50),(489,629))
        self.assertEqual(boosted(629,-1),Fraction(1258,3))

    def test_chart(self):
        for a in set(CHART)|GODS:
            for b in set(CHART)|GODS:
                self.assertIn(relation(a,(b,)),(Fraction(1,2),1,2))
        self.assertEqual(relation('火',('草','冰')),3)
        self.assertEqual(relation('火',('草','水')),1)
        self.assertEqual(relation('火',('火','水')),Fraction(1,2))
        self.assertEqual(relation('火',('水','石')),Fraction(1,3))

    def test_damage_floor(self):
        out=damage(99,100,101,110,roll=81,relation=2,critical=True,crit_factor=175)
        self.assertEqual((out['base'],out['normal'],out['result']),(77,124,217))
        self.assertEqual(damage(100,100,100,100,roll=100,critical=True,crit_factor=0)['result'],0)

    def test_hp_boundaries(self):
        self.assertEqual(hp_change(90,100,50).actual,10)
        self.assertEqual(hp_change(0,100,50).after,0)
        self.assertEqual(hp_change(0,100,150,revive=True).after,100)
        self.assertEqual(hp_change(80,100,-99,floor=50).actual,-30)
        self.assertEqual(hp_change(20,100,-10,floor=50).after,20)

    def test_pp_boundaries(self):
        for maximum in range(1,26):
            for old in range(maximum+1):
                for delta in (-100,-2,-1,0,1,2,100):
                    r=pp_change(old,maximum,delta)
                    self.assertEqual(r.after,min(maximum,max(0,old+delta)))
                    self.assertEqual(r.actual,r.after-old)
                    if delta<0:self.assertEqual(r,pp_cost(old,-delta))

    def test_bad_inputs(self):
        for fn,args in [(pp_change,(7,5,-1)),(hp_change,(0,0,1)),(pp_cost,(1,-1)),(hp_change,(5,10,False))]:
            with self.assertRaises(ValueError):fn(*args)

