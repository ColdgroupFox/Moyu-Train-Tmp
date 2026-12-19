import unittest as u
from audit import Subject,Fields,Slot,received,inspect_round,status_event,compare,field_power
from mechanics import Action
from example import demo

class Audit(u.TestCase):
    def setUp(self):
        self.a=Subject(800,800)
        self.b=Subject(500,300)
    def test_stage_limit(self):
        self.assertEqual(self.a.change('攻击',9)['new'],6)
        self.assertEqual(self.a.change('攻击',-14)['new'],-6)
    def test_negative_immunity(self):
        self.a.immune_down=True
        self.assertEqual(self.a.change('防御',-1)['new'],0)
        self.assertEqual(self.a.change('防御',-1,force=True)['new'],-1)
    def test_lock(self):
        self.a.locked=True
        self.assertEqual(self.a.change('速度',-1,force=True)['new'],0)
    def test_reset(self):
        self.a.stages={'命中':3};self.a.locked=True
        self.assertEqual(self.a.change('命中',mode='invert',force=True)['new'],-3)
        self.assertEqual(self.a.change('命中',mode='reset',force=True)['new'],0)
    def test_cleanse(self):
        self.a.stages={'防御':-3,'魔攻':2};self.a.cleanse_down()
        self.assertEqual(self.a.stages,{'魔攻':2})
    def test_crit(self):
        self.assertEqual(self.a.change('暴击',1)['new'],1)
        self.assertNotIn('暴击',self.a.stages)
    def test_burn(self):
        a=self.a;a.locked=a.immune_down=True;a.ticks={'烧伤':0};a.shield=500
        for _ in range(2):status_event(a,self.b,'烧伤')
        self.assertEqual((a.hp,a.shield,a.stages),(600,500,{'攻击':-2}))
    def test_paralysis(self):
        self.a.ticks={'麻醉':0}
        status_event(self.a,self.b,'麻醉')
        self.assertEqual(self.a.stages,{'速度':-1})
    def test_curse(self):
        self.a.ticks={'诅咒':0}
        for _ in range(2):status_event(self.a,self.b,'诅咒')
        self.assertEqual((self.a.hp,self.b.hp),(400,263))
    def test_parasite(self):
        self.a.ticks={'寄生':7}
        status_event(self.a,self.b,'寄生')
        self.assertEqual((self.a.hp,self.b.hp,self.a.ticks),(700,400,{}))
    def test_bind(self):
        self.a.ticks={'束缚':3}
        pair=(Action(9,111),Action(5,130))
        self.assertEqual(compare(pair,(self.a,self.b),Fields())[0],1)
        status_event(self.a,self.b,'束缚')
        self.assertEqual(compare(pair,(self.a,self.b),Fields())[0],0)
    def test_round_up_bind(self):
        self.a.ticks={'束缚':1}
        self.assertEqual(compare((Action(9,140),Action(5,130)),(self.a,self.b),Fields())[0],0)
    def test_no_guess(self):
        self.a.ticks={'恐惧':0}
        self.assertRaises(NotImplementedError,status_event,self.a,self.b,'恐惧')
    def test_poison(self):
        self.a.ticks={'剧毒':1}
        self.assertEqual(status_event(self.a,self.b,'剧毒')['loss'],100)
    def test_status_order(self):
        self.a.ticks={'束缚':2,'中毒':0,'烧伤':0}
        t,_=inspect_round([self.a,self.b],Fields(),0,{})
        self.assertEqual([x['status'] for x in t[-1]['records']],['烧伤','中毒','束缚'])
    def test_sunlight(self):
        f=Fields(Slot('圣光',1));self.a.ticks={'中毒':1}
        f.add_status(self.a,'麻醉')
        self.assertEqual(self.a.ticks,{'中毒':1})
        f.end().add_status(self.a,'麻醉')
        self.assertIn('麻醉',self.a.ticks)
    def test_lock_field(self):
        s=Slot('锁定',2,True)
        self.assertEqual((s.summon('暴晒',4),s.active),(s,''))
        self.assertEqual(s.end().end(),Slot())
    def test_blood_moon(self):
        self.b.types=('恶魔',)
        inspect_round([self.a,self.b],Fields(Slot('血月',2)),0,{},followups=((),(1,2)))
        self.assertEqual(self.b.hp,380)
    def test_rounding(self):
        self.assertEqual(field_power(3,'水',True,('石',),Fields(Slot('陨石',1))),1)
        self.assertEqual(field_power(3,'水',True,('恶魔',),Fields(environment=Slot('暗黑城',1))),3)
    def test_weather(self):
        self.assertEqual(field_power(100,'火',True,(),Fields(Slot('暴晒',1))),140)
    def test_stacked(self):
        self.assertEqual(field_power(100,'光',False,('光',),Fields(Slot('圣光',2))),100)
    def test_shield_before_cap(self):
        self.a.shield=70
        r=received(self.a,300,override=200,percent=80,block=20,cap=60)
        self.assertEqual((r['after_shield'],r['hp_loss'],r['shield']),(70,60,0))
    def test_transfer(self):
        r=received(self.a,160,cap=40,transfer=self.b)
        self.assertEqual((self.a.hp,self.b.hp,r['transferred']),(800,260,40))
    def test_keep(self):self.assertEqual(received(self.a,1000,keep=1)['hp'],1)
    def test_bypass(self):
        self.a.shield=100
        self.assertEqual(received(self.a,45,bypass=True)['shield'],100)
    def test_negative(self):
        self.a.shield=4
        self.assertEqual(received(self.a,20,block=40)['shield'],4)
    def test_wrap(self):
        self.a.give_shield(65535)
        self.assertEqual(self.a.give_shield(1),0)
    def test_invalid(self):
        self.a.shield=6
        self.assertRaises(ValueError,received,self.a,20,cap=-1)
        self.assertEqual(self.a.shield,6)
    def test_trace(self):
        r=demo()
        self.assertEqual(r['trace'][-1]['hp'],[218,300])
        self.assertEqual(r['remaining'],[1,0])
    def test_unknown_event(self):
        self.assertRaises(ValueError,inspect_round,[self.a,self.b],Fields(),0,{('未知',1,1):[]})
if __name__=='__main__':u.main()

