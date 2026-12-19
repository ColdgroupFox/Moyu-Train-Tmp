"""P7.9 通用异常时序、精力和原始录像证据。"""
from pathlib import Path
import os
from unittest import TestCase,skipUnless
from unittest.mock import patch

from arena import Arena,defaults
from audit import Subject,Fields,status_event
from configuration import defence
from mechanics import Action
from replay import review_round
from replay_p79 import audit,identify,update,probe_cost,score
import status_core as sc


class StatusSettlement(TestCase):
    def test_same_group_not_settled_twice(self):
        def replace_after(p,other,kind):
            detail=status_event(p,other,kind)
            sc.grant(p,'剧毒')
            return detail
        target=Subject(400,400,ticks={'中毒':0})
        with patch('replay.status_event',side_effect=replace_after):
            ps,_,_=review_round([Subject(400,400),target],(Action(12,100),Action(8,90)),Fields())
        self.assertEqual((ps[1].hp,ps[1].ticks),(350,{'剧毒':0}))

    def test_observed_control_outweighs_rate(self):
        target=Subject(400,400,ticks={'恐惧':3})
        ps,_,trace=review_round([Subject(400,400),target],(Action(12,100),Action(8,90)),Fields(),
            observations={(1,'恐惧','解除',0):{'observed':False}})
        self.assertTrue(any(e.get('conflict') for e in trace))
        self.assertEqual(ps[1].ticks,{'恐惧':4})

    def test_sleep_overwrite(self):
        p=Subject(500,500,ticks={'睡眠':1},deep_sleep=True)
        sc.grant(p,'睡眠')
        self.assertTrue(p.deep_sleep)
        sc.grant(p,'麻醉')
        self.assertTrue(p.deep_sleep)
        sc.grant(p,'睡眠')
        self.assertIsNone(sc.release_on_hit(p,('火',)))

    def test_sleep_expiry(self):
        p=Subject(500,500,ticks={'睡眠':3},deep_sleep=True)
        ps,_,_=review_round([Subject(300,300),p],(Action(12,100),Action(8,90)),Fields())
        self.assertTrue(ps[1].deep_sleep)
        self.assertNotIn('睡眠',ps[1].ticks)
        self.assertTrue(p.deep_sleep)

    def test_conversion_preview_and_config(self):
        cfg=defaults()
        a=cfg['teams'][0][0]['initial']
        a.update(ticks={'剧毒':2},deep_sleep=True,defence={'status_convert':True})
        game=Arena(cfg).game
        p=game.battle.teams[0].front
        self.assertTrue(p.deep_sleep)
        self.assertTrue(p.defence['status_convert'])
        rows=sc.worksheet(game.spec[0][0],a,[0,0])
        self.assertIn(f'下次理论回 {min(500,p.maximum*3//16)}',[r['note'] for r in rows])
        with self.assertRaises(ValueError):defence({'status_convert':1})

    def test_toxic_progression(self):
        p=Subject(677,100,ticks={'剧毒':0},shield=90,defence={'status_convert':True})
        other=Subject(500,123)
        p.modify('a','减疗','全部',80,5)
        for n,d in enumerate((42,84,126,169),1):
            r=status_event(p,other,'剧毒')
            self.assertEqual((r['tick'],r['loss'],r['converted_heal']),(n,0,d))
        self.assertEqual((p.hp,p.shield),(521,90))
        sc.remove(p,'剧毒')
        sc.grant(p,'剧毒')
        self.assertEqual(status_event(p,other,'剧毒')['theory'],42)

    def test_curse_cost(self):
        for convertible in (False,True):
            p=Subject(677,600,ticks={'诅咒':0},defence={'status_convert':convertible})
            payer=Subject(730,730,shield=500)
            first=status_event(p,payer,'诅咒')
            self.assertEqual(first['other_loss'],91)
            self.assertEqual((payer.hp,payer.shield),(639,500))
            self.assertEqual(p.hp,677 if convertible else 431)
            self.assertEqual(first.get('converted_heal',0),77 if convertible else 0)
            self.assertEqual(status_event(p,payer,'诅咒')['other_loss'],0)

    def test_parasite(self):
        p=Subject(678,50,ticks={'寄生':7},shield=120,defence={'floor':12})
        other=Subject(711,700)
        r=status_event(p,other,'寄生')
        self.assertEqual((r['theory'],r['loss'],r['other_heal'],other.hp),(84,38,11,711))
        self.assertEqual((p.hp,p.shield,p.ticks),(12,120,{}))
        other.hp=300
        p.defence['status_convert']=True
        sc.grant(p,'寄生')
        r=status_event(p,other,'寄生')
        self.assertEqual((r['converted_heal'],r['other_heal'],other.hp),(84,0,300))

    def test_lethal_interrupt_and_converted(self):
        for converted in (False,True):
            p=Subject(400,10,ticks={'烧伤':0,'剧毒':0,'束缚':0},defence={'status_convert':converted})
            ps,_,events=review_round([Subject(400,400),p],(Action(12,100),Action(8,90)),Fields())
            got=[e['status'] for e in events if e['event']=='异常结算']
            self.assertEqual(got,['烧伤','剧毒','束缚'] if converted else ['烧伤'])
            self.assertEqual(ps[1].hp,85 if converted else 0)
            self.assertEqual(events[-1]['reason'],'正常' if converted else '异常致死')
            self.assertEqual(ps[1].stages['攻击'],-2)

    def test_counter_and_unknown_side(self):
        state={'冰冻':3,'剧毒':2}
        update(state,'剧毒',1)
        self.assertEqual(state['剧毒'],2)
        update(state,'寄生',1)
        self.assertEqual(state,{'冰冻':3,'寄生':0})
        update(state,'寄生',2)
        self.assertEqual(state,{'冰冻':3})
        self.assertIsNone(identify(dict(side=None,slot=0)))

    def test_cost_prediction_not_fitted_to_left(self):
        probe=probe_cost({},('self',1),511,650)
        score(probe,1,0,dict(hpDelta=-31,hpLeft=99))
        self.assertEqual((probe['无代价预测'],probe['有代价预测']),(480,417))

    @skipUnless(os.getenv('P75_REPLAYS'),'需要四场本地原始录像')
    def test_raw(self):
        tables,stats=audit(Path(os.environ['P75_REPLAYS']))
        self.assertEqual((stats['动作异常数'],stats['未归属'],stats['结算数']),(16,1,17))
        self.assertEqual(stats['分类'],{'普通扣血':2,'同位转回复':8,'无伤害公式':7})
        self.assertEqual((stats['有代价吻合'],stats['无代价吻合']),(2,0))
        rows=tables['异常结算']
        self.assertEqual([r['次数'] for r in rows if r['异常']=='剧毒'],[1,2,3,4])
        self.assertEqual([r['关联变化'] for r in rows if r['异常']=='寄生'],[83,84])
        self.assertEqual([r['速度变化'] for r in rows if r['异常']=='麻醉'],[-1,-1])
