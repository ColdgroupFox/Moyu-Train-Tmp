import unittest as u
from effects import Board,Ground,Move,group_pp,recipient,apply_status,purify,advance,audit_moves
from replay import NeedEvidence
from audit import Subject
from test_replay import case

sun=Ground('天气','圣光',2)
dragon=Ground('环境','龙阵',3)
lock=Ground('锁定','锁定',1)

def demo():
    trace=next(iter(case().values()))
    moves={(0,1):Move(6,6),(1,1):Move(4,4,blind=2),(1,2):Move(8,8,blind=1)}
    final,rows=audit_moves(trace,moves,{0:1,1:1},{(0,0):dict(sure=True),(1,2):dict(sure=True)})
    return dict(events=rows,remaining=[dict(side=i,slot=s,pp=m.pp,blind=m.blind) for (i,s),m in final.items()],
        followup_left=advance({(1,2):2},trace)[1,2])

class Effects(u.TestCase):
    def setUp(self):
        self.p=[Subject(400,400),Subject(300,300)]
        self.m=Move(4,6,True,blind=2)
    def test_cancel(self):
        r=demo()
        self.assertEqual([(x['pp'],x['blind']) for x in r['remaining']],[(5,0),(3,2),(8,0)])
        self.assertEqual(r['followup_left'],1)
    def test_no_tick(self):
        trace=list(case().values())[1]
        self.assertEqual(advance({(1,2):1},trace),{(1,2):1})
    def test_expire(self):
        self.assertFalse(advance({(1,2):1},next(iter(case().values()))))
    def test_protected(self):
        for n in (1,-1):self.assertEqual(self.m.adjust(n),self.m)
        self.assertEqual(self.m.adjust(-9,exception=True).pp,0)
    def test_group(self):
        pool=[self.m,Move(1,6),Move(3,4)]
        self.assertEqual([x.pp for x in group_pp(pool,3,1)],[4,1,4])
        self.assertEqual([x.pp for x in group_pp(pool,-2)],[4,0,1])
    def test_pressure(self):self.assertEqual(self.m.choose([(3,True),(1,False)]).pp,3)
    def test_cost(self):self.assertEqual(self.m.choose([(1,True),(2,True)]).pp,2)
    def test_overwrite(self):self.assertEqual(self.m.choose([(3,True),(3,False)]).pp,3)
    def test_tie(self):self.assertRaises(NeedEvidence,self.m.choose,[(2,True),(2,False)])
    def test_induced(self):
        self.assertEqual(self.m.choose(induced=True),self.m)
        self.assertRaises(ValueError,Move(0,2).choose,induced=True)
    def test_seal(self):self.assertRaises(ValueError,Move(2,2,sealed=True).choose)
    def test_sure(self):
        m,r=self.m.cast(sure=True,dodge='必闪')
        self.assertEqual((m.blind,r['hit']),(1,True))
    def test_partial(self):
        _,r=self.m.cast(independent=['删除PP'])
        self.assertEqual((r['hit'],r['guaranteed_parts']),(False,['删除PP']))
    def test_self(self):self.assertTrue(self.m.cast(target='自身',dodge='必闪',observed=True)[1]['hit'])
    def test_late(self):self.assertTrue(self.m.cast(target='自身',dodge='闪避后手',later=True,observed=True)[1]['hit'])
    def test_unsure(self):self.assertRaises(NeedEvidence,Move(1,2).cast)
    def test_reflect(self):
        self.assertEqual(recipient(0,later=True,reflect=True),0)
        self.assertEqual(recipient(0,later=False,reflect=True),1)
        self.assertEqual(recipient(0,later=True,reflect=True,boss=True),1)
    def test_pierce(self):self.assertEqual(recipient(1,later=True,reflect=True,pierce=True,confused=True),0)
    def test_redirect_immunity(self):
        p=self.p[0];p.ticks={'烧伤':1}
        self.assertEqual(apply_status(self.p,Board(),0,'恐惧',later=True,reflect=True,immune={(0,'恐惧')}),(0,'免疫'))
        self.assertEqual(p.ticks,{'烧伤':1})
    def test_cleanse(self):
        p=self.p[0];p.ticks={'中毒':2,'烧伤':1};p.stages={'攻击':-2,'防御':1}
        purify(p,statuses=('烧伤',),negative=True)
        self.assertEqual((p.ticks,p.stages),({'中毒':2},{'防御':1}))
    def test_class(self):
        b=Board().cast(sun)
        self.assertEqual(b.cast(dragon),b)
        self.assertEqual(b.cast(Ground('天气','血月',3)).common().weather.active,'血月')
    def test_lock(self):
        b=Board().cast(dragon).cast(lock)
        self.assertEqual(b.cast(sun),b)
        self.assertEqual(b.end(),Board())
    def test_clear(self):
        b=Board().cast(lock,only=0)
        self.assertEqual(b.clear('均非锁定'),b)
        self.assertEqual(b.clear('非双锁'),Board())
    def test_local(self):
        b=Board().cast(sun,only=1)
        self.assertEqual(apply_status(self.p,b,0,'中毒')[1],'免疫')
        self.assertEqual(apply_status(self.p,b,1,'中毒')[1],'已记录')
        self.assertRaises(NeedEvidence,b.common)
    def test_inactive(self):
        b=Board().cast(Ground('天气','血月',3),only=0)
        self.assertEqual(b.local(0),'')
if __name__=='__main__':
    import json
    print(json.dumps(demo(),ensure_ascii=False,indent=2))

