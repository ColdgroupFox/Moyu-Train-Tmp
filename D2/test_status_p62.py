"""只检查状态与单次结算，不提交行动。"""
from unittest import TestCase
from types import SimpleNamespace as NS
from audit import Subject,Fields,status_event
from replay import decision,replacement,NeedEvidence
from configuration import validate_rules
from rules28 import thaw
import status_core as sc

class Status(TestCase):
    def test_pairs(self):
        for group in sc.GROUPS:
            for old in group:
                for new in sc.KNOWN:
                    with self.subTest(old=old,new=new):
                        p=Subject(100,100,ticks={old:1})
                        Fields().add_status(p,new)
                        want={old:1} if old==new else {new:0} if new in group else {old:1,new:0}
                        self.assertEqual(p.ticks,want)

    def test_repeat(self):
        for k,limit in sc.LIMIT.items():
            p=Subject(100,100,ticks={k:limit-1},defence={'repeat_status':'刷新'})
            self.assertEqual(sc.grant(p,k),'已保留')
            self.assertEqual(p.ticks[k],limit-1)
            sc.validate_ticks(p.ticks)
            with self.assertRaises(ValueError):sc.validate_ticks({k:limit})
        for ticks in ({'恐惧':0,'烧伤':0},{'麻醉':-1},{'迷惑':True},{'未知':0}):
            with self.assertRaises(ValueError):sc.validate_ticks(ticks)

    def test_immunity_before_replace(self):
        for k,types in sc.IMMUNE.items():
            for t in types:
                p=Subject(100,100,types=('水',t),ticks={'睡眠':2,'诅咒':1})
                self.assertEqual(Fields().add_status(p,k),'免疫')
                self.assertEqual(p.ticks,{'睡眠':2,'诅咒':1})

    def test_release(self):
        for k,rates in [('恐惧',[0,40,40,100]),('混乱',[70,50,50,100]),('睡眠',[0,None,None,100]),('冰冻',[10]*4)]:
            self.assertEqual([sc.rate(k,'解除',n) for n in range(len(rates))],rates)
        with self.assertRaises(NeedEvidence):decision('睡眠','解除',1,roll=0)
        with self.assertRaises(NeedEvidence):decision('睡眠','解除',2,roll=0)
        self.assertTrue(decision('睡眠','解除',3)['result'])
        self.assertFalse(decision('睡眠','解除',1,roll=30,sleep_rate=30)['result'])

    def test_legacy(self):
        self.assertEqual(validate_rules({'wake':[15,30,50,80]})[0]['wake'],[15,30])
        self.assertEqual(validate_rules({'wake':[15,30]})[0]['wake'],[15,30])

    def test_chaining(self):
        for k,r in [('迷惑',50),('麻醉',50)]:
            p=Subject(100,100,ticks={k:1})
            for roll in (r,r-1):
                sc.mark_block(p,decision(k,'禁行',1,roll=roll))
                p.hp=0
                self.assertEqual(replacement(p,Subject(100,100)).mask_first,roll<r)
                self.assertFalse(replacement(p,Subject(100,100),expelled=True).mask_first)
                p.hp=100
            sc.grant(p,'冰冻')
            self.assertFalse(sc.chained(p))
            p.ticks['冰冻']=1
            self.assertTrue(sc.chained(p))

    def test_pending_control(self):
        from timing import selection_plan
        from random import Random
        rng=Random(1)
        before=rng.getstate()
        soft=[NS(front=Subject(100,100,ticks={k:0})) for k in ('麻醉','迷惑')]
        self.assertTrue(all(selection_plan(soft,rng)))
        self.assertEqual(before,rng.getstate())
        self.assertTrue(all(selection_plan(soft,rng,commit=True)))
        self.assertNotEqual(before,rng.getstate())
        hard_rng=Random(1)
        hard_before=hard_rng.getstate()
        hard=[NS(front=Subject(100,100,ticks={k:0})) for k in ('睡眠','冰冻','恐惧')]
        self.assertEqual(selection_plan(hard,hard_rng,commit=True),[None,None,None])
        self.assertEqual(hard_before,hard_rng.getstate())

    def test_redirect(self):
        pet=NS(skills=[NS(targets_enemy=False),NS(targets_enemy=True)])
        g=NS(selected=[0],info=lambda i:(pet,))
        self.assertFalse(sc.may_redirect(g,0,0))
        self.assertTrue(sc.may_redirect(g,0,2))

    def test_release_hits(self):
        for k,t in [('睡眠','水'),('烧伤','神水'),('冰冻','神火')]:
            p=Subject(100,100,ticks={k:1})
            self.assertEqual(thaw(p,NS(types=('光',))),[])
            self.assertEqual(thaw(p,NS(types=(t,))),[k])
            self.assertFalse(p.ticks)
        p=Subject(100,100,ticks={'睡眠':1},deep_sleep=True)
        self.assertEqual(thaw(p,NS(types=('火',))),[])

    def test_loss(self):
        for k,n,loss in [('中毒',0,200),('烧伤',0,200),('剧毒',0,250),('剧毒',2,500),('诅咒',0,500)]:
            p=Subject(4000,4000,ticks={k:n},shield=300)
            other=Subject(800,401)
            self.assertEqual(status_event(p,other,k)['loss'],loss)
            self.assertEqual(p.shield,300)
            self.assertEqual(other.hp,351 if k=='诅咒' else 401)
            self.assertEqual(status_event(p,other,k)['other_loss'],0)

    def test_first_effect(self):
        for k,stat,d in [('麻醉','速度',-1),('烧伤','攻击',-2)]:
            p=Subject(800,800,ticks={k:0},immune_down=True,locked=True)
            for _ in range(2):
                status_event(p,Subject(100,100),k)
                self.assertEqual(p.stages[stat],d)

    def test_expiry(self):
        for k,n in [('寄生',7),('束缚',3)]:
            p=Subject(800,31,ticks={k:n})
            other=Subject(100,10)
            self.assertTrue(status_event(p,other,k)['expired'])
            self.assertEqual(other.hp,41 if k=='寄生' else 10)
            self.assertFalse(p.ticks)

    def test_worksheet(self):
        initial={'ticks':{'睡眠':3,'剧毒':2}}
        rows=sc.worksheet(NS(types=('火',),hp=800),initial,[20,30])
        self.assertEqual(len(rows),12)
        by={r['name']:r for r in rows}
        self.assertEqual(by['烧伤']['result'],'免疫')
        self.assertEqual(by['睡眠']['note'],'下次解除 100%')
        self.assertEqual(by['剧毒']['note'],'下次理论扣 150')
        self.assertEqual(initial['ticks'],{'睡眠':3,'剧毒':2})
        rows4=sc.worksheet(NS(types=('火',),hp=800),{'ticks':{'睡眠':2}},[20,30])
        by4={r['name']:r for r in rows4}
        self.assertEqual(by4['睡眠']['note'],'下次解除 30%')
