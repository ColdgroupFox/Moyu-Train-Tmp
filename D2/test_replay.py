import unittest as u
from replay import decision,review_round,replacement,Entry,NeedEvidence
from audit import Fields,Subject,Slot
from mechanics import Action

def case():
    f=Fields()
    a,b=Subject(400,400),Subject(480,480)
    state,_,first=review_round((a,b),(Action(12,100),Action(9,110)),f,
        effects={(0,0,'效果'):lambda p:f.add_status(p[1],'恐惧'),(1,2,'效果'):lambda p:p[0].lose(40)},
        followups=((),(2,)))
    a,b=state
    ps,_,second=review_round((a,b),(Action(12,100),Action(9,110)),f,
        effects={(0,0,'效果'):lambda p:p[1].lose(480)})
    c=Subject(360,360)
    _,_,third=review_round((ps[0],c),(Action(10,100),Action(12,110)),f,
        entries=(Entry(),replacement(ps[1],c)),followups=((),(3,)),
        effects={(1,0,'效果'):lambda p:p[0].lose(200),(1,3,'效果'):lambda p:p[0].lose(20)})
    return {'片段一：恐惧与后续行动':first,'片段二：受控阵亡':second,'片段三：替补先手':third}

class Review(u.TestCase):
    def setUp(self):
        self.a=Subject(400,400);self.b=Subject(480,480)
        self.f=Fields()
    def play(self,**kw):return review_round((self.a,self.b),(Action(12,100),Action(9,110)),self.f,**kw)
    def test_thresholds(self):
        for k,phase,n,r in [('恐惧','解除',1,40),('冰冻','解除',0,10),('麻醉','禁行',1,30),('迷惑','禁行',1,50),('混乱','改向',0,50),('混乱','解除',0,70),('混乱','解除',1,50)]:
            for roll in (r-1,r):self.assertEqual(decision(k,phase,n,roll=roll)['result'],roll<r)
    def test_no_sleep_guess(self):self.assertRaises(NeedEvidence,decision,'睡眠','解除',2,roll=1)
    def test_limits(self):
        for k,n in [('睡眠',5),('恐惧',3)]:
            self.assertFalse(decision(k,'解除',0)['result'])
            self.assertTrue(decision(k,'解除',n)['result'])
    def test_conflict(self):self.assertTrue(decision('恐惧','解除',1,roll=99,observed=True)['conflict'])
    def test_invalid(self):self.assertRaises(ValueError,decision,'恐惧','解除',1,roll=100)
    def test_exclusion(self):
        for k in ['束缚','烧伤','中毒','睡眠','剧毒']:self.f.add_status(self.a,k)
        self.assertEqual(set(self.a.ticks),{'束缚','睡眠','剧毒'})
    def test_rejected(self):
        self.a.ticks={'恐惧':1}
        Fields(Slot('圣光',1)).add_status(self.a,'麻醉')
        self.assertEqual(self.a.ticks,{'恐惧':1})
    def test_invalid_pair(self):
        self.a.ticks={'睡眠':0,'恐惧':0}
        self.assertRaises(ValueError,self.play)
    def test_cases(self):
        a,b,c=case().values()
        self.assertEqual(a[-1]['hp'],[360,480])
        self.assertIn('主动取消',[x['event'] for x in a])
        self.assertEqual(b[-1]['replace_sides'],[1])
        self.assertEqual(c[-1]['hp'],[340,360])
        self.assertEqual([x['slot'] for x in c if x.get('masked')],[0])
    def test_self_ko(self):
        self.b.ticks={'中毒':0}
        ps,_,t=self.play(effects={(0,0,'效果'):lambda p:p[0].lose(400)})
        self.assertEqual((ps[1].hp,t[-1]['reason']),(420,'行动方阵亡'))
    def test_status_stop(self):
        self.b.ticks={'烧伤':0,'剧毒':0};self.b.hp=5
        ps,_,t=self.play()
        self.assertEqual(ps[1].ticks['剧毒'],0)
        self.assertEqual(t[-1]['reason'],'异常致死')
    def test_after_skipped(self):
        ps,_,t=self.play(effects={(0,0,'效果'):lambda p:p[1].lose(480),(0,0,'行动后'):lambda p:p[0].lose(20)})
        self.assertEqual(ps[0].hp,400)
        self.assertEqual(self.b.hp,480)
    def test_empty_stays_empty(self):
        self.b.ticks={'睡眠':5}
        ps,_,t=self.play(effects={(1,0,'效果'):lambda p:p[0].lose(10)})
        self.assertEqual((ps[0].hp,ps[1].ticks),(400,{}))
    def test_paralysis(self):
        self.b.ticks={'麻醉':1}
        self.b.stages={'速度':-1}
        ps,_,t=self.play(observations={(1,'麻醉','禁行',0):{'roll':29}})
        self.assertTrue(next(x for x in t if x['event']=='选招' and x['side']==1)['empty'])
        self.assertEqual(ps[1].stages,{'速度':-1})
    def test_freeze_thaw(self):
        self.b.ticks={'冰冻':0}
        ps,_,t=self.play(observations={(1,'冰冻','解除',0):{'roll':9}})
        self.assertNotIn('冰冻',ps[1].ticks)
        self.assertEqual(len([x for x in t if x['event']=='出招']),2)
    def test_expel(self):
        self.b.hp=0;self.b.ticks={'睡眠':1}
        self.assertFalse(replacement(self.b,self.a,expelled=True).mask_first)
    def test_mask_second(self):
        ps,_,t=self.play(entries=(Entry(),Entry(True)),effects={(1,0,'效果'):lambda p:p[0].lose(99)})
        self.assertEqual(ps[0].hp,301)
    def test_confused(self):
        self.a.ticks={'混乱':1}
        ps,_,t=self.play(observations={(0,'混乱','改向',0):{'roll':0},(0,'混乱','解除',0):{'roll':10}},
            effects={(0,0,'效果'):lambda p:p[1].lose(90),(0,0,'改向效果'):lambda p:p[0].lose(90)})
        self.assertEqual(t[-1]['hp'],[310,480])
    def test_unknown_no_mutation(self):
        self.b.ticks={'睡眠':2}
        self.assertRaises(NeedEvidence,self.play,effects={(0,0,'效果'):lambda p:p[1].lose(10)})
        self.assertEqual(self.b.hp,480)
    def test_sleep_entry(self):
        self.b.ticks={'睡眠':0}
        _,_,t=self.play(entries=(Entry(),Entry(sleeping=True)))
        self.assertTrue(next(x for x in t if x['event']=='选招' and x['side']==1)['empty'])
if __name__=='__main__':
    import json
    print(json.dumps(case(),ensure_ascii=False,indent=2))

