import os
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pp_core as pp
from arena import Arena
from replay_p76 import predict, audit
from test_three import game, MECH, INK


class Settlement(unittest.TestCase):
    def setUp(self):
        self.values=[2,0,4,1]
        self.log=pp.RoundPP([[self.values]])

    def test_double_submission(self):
        pp.charge(self.log,0,0,self.values,0,4,[(3,True)])
        with self.assertRaises(ValueError):
            pp.charge(self.log,0,0,self.values,2,4)
        self.assertEqual(self.values,[0,0,4,1])
        self.assertEqual(len(self.log.events),1)

    def test_rejected_not_paid(self):
        with self.assertRaises(ValueError):
            pp.charge(self.log,0,0,self.values,1,4)
        pp.charge(self.log,0,0,self.values,0,4,[(1,True)],induced=True)
        self.assertEqual(self.values[0],2)
        self.assertEqual(self.log.events[0]['kind'],'诱导')

    def test_sleep(self):
        pp.charge(self.log,0,0,self.values,0,4,[(1,True)],automatic=True)
        self.assertEqual(self.values[0],1)
        self.assertEqual(self.log.events[0]['kind'],'睡眠补位')

    def test_atomic(self):
        with self.assertRaises(ValueError):
            pp.apply_group(self.log,0,0,self.values,{0:pp.adjust(2,4,-2),2:pp.adjust(3,4,-2)},'删除')
        self.assertEqual(self.values,[2,0,4,1])
        self.assertFalse(self.log.events)

    def test_group_and_net_zero(self):
        g=Arena().game
        g.pp[0][0]=[2,1,1,1]
        g.pp_book=pp.RoundPP(g.pp)
        g.battle.teams[0].front.defence['protected']=[1]
        g.change_pp(0,-2)
        g.change_pp(0,2,slots=[0])
        self.assertEqual(g.pp[0][0][0:2],[2,1])
        events=g.pp_book.finish(g.pp)
        self.assertEqual([e['kind'] for e in events],['删除','回复'])
        self.assertTrue(events[0]['slots'][1]['blocked'])
        self.assertEqual(events[0]['slots'][0]['after'],0)

    def test_percentage_as_group(self):
        from extensions214 import percent_delete
        g=Arena().game
        g.pp[0][0]=[3,2,1,0]
        g.pp_book=pp.RoundPP(g.pp)
        percent_delete(g,0,dict(all_slots=True,amount=50,basis='剩余PP'),[0])
        self.assertEqual(g.pp[0][0],[2,1,1,0])
        self.assertEqual(len(g.pp_book.events),1)

    def test_follow_only_pays_once(self):
        g=game([MECH],[INK])
        g.step('m0','m1')
        g.step('m1','m1')
        self.assertTrue(any(e['event']=='效果' and e['detail']['follow'] for e in g.history[-1]['events']))
        paid=[e for e in g.last_pp if e['side']==0 and e['kind']=='主动选择']
        self.assertEqual([e['slots'][0]['slot'] for e in paid],[1])

    def test_step_failure(self):
        g=Arena().game
        before=deepcopy(g.pp)
        original=type(g).pay
        def fail_after_payment(trial,side):
            original(trial,side)
            self.assertNotEqual(trial.pp,before)
            raise ValueError('中止')
        with patch.object(type(g),'pay',fail_after_payment):
            with self.assertRaisesRegex(ValueError,'中止'):
                g.step('m0','m0')
        self.assertEqual(g.pp,before)
        self.assertIsNone(g.pp_book)
        self.assertFalse(g.last_pp)

    def test_rewind(self):
        a=Arena()
        a.step('m0','m0')
        old=deepcopy(a.steps[0]['pp'])
        self.assertTrue(old)
        a.seek(0)
        self.assertEqual(a.game.last_pp,[])
        a.step('m0','m0')
        self.assertEqual(Arena.replay(a.record()).steps[0]['pp'],old)

    def test_prediction(self):
        pre=dict(slot=(1,10),pp={'8':4,'9':1})
        q=dict(kind='request',skillType=1,slot=1,skillId=8)
        self.assertEqual(predict(pre,[q,q,dict(kind='ack',ppLeft=0)])[1],{'8':3,'9':1})
        self.assertEqual(pre['pp']['8'],4)
        with self.assertRaises(ValueError):
            predict(pre,[q,dict(q,skillId=9)])

    @unittest.skipUnless(os.getenv('P75_REPLAYS'),'需要四场原始录像')
    def test_local(self):
        _,stats=audit(Path(os.environ['P75_REPLAYS']))
        self.assertEqual((stats['费用一致'],stats['费用样本']),(156,156))
        self.assertEqual(stats['分组'],{'无快照一致':224,'有快照差异':226,'有快照一致':198})
