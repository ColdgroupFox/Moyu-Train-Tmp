import os
import tempfile
import unittest
from pathlib import Path

import replay_p75 as p


class ChoiceTests(unittest.TestCase):
    pre = dict(slot=(2, 600), pp={'10':4,'12':2})
    q = dict(kind='request', skillType=1, slot=2, skillId=12, line=1)
    a = dict(kind='ack', requestType=1, slot=2, skillSlot=2, code=0, ppLeft=1, line=2)

    def test_duplicate_request(self):
        self.assertEqual(p.choice([self.q,self.a,dict(self.q,line=3)], self.pre)[0],12)

    def test_no_guess(self):
        for events in [[self.q], [self.a], [self.q,self.a,self.a],
                       [self.q,dict(self.q,skillId=10),self.a]]:
            self.assertIsNone(p.choice(events,self.pre))

    def test_bad_ack(self):
        for change in [dict(slot=1),dict(skillSlot=1),dict(code=1),dict(line=0),dict(skillSlot=0)]:
            self.assertIsNone(p.choice([self.q,dict(self.a,**change)],self.pre))

    def test_fee(self):
        self.assertEqual([p.fee(n,0) for n in range(5)],
                         ['不可核算','剩1无法区分','双损候选','其他','其他'])
        self.assertEqual(p.fee(4,3),'普通')

    def test_missing_raw(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
            p.analyze(Path(d))

    def test_output_guard(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(FileExistsError):
            p.write({}, {}, Path(d))


@unittest.skipUnless(os.getenv('P75_REPLAYS'), '需要四场本地录像')
class FourMatches(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables, cls.c = p.analyze(Path(os.environ['P75_REPLAYS']))

    def test_ack(self):
        self.assertEqual((self.c['技能请求'],self.c['技能回执']),(158,156))
        self.assertEqual(self.c['同技块'],{1:145,0:11})
        self.assertTrue(all(r['前值']==r['回执余量']+1 for r in self.tables['请求']))

    def test_order(self):
        rows = [(r['上次值'],r['当前值']) for r in self.tables['PP顺序']
                if r['局']==1 and r['回合']==12]
        self.assertEqual(rows,[(11,9),(10,8),(12,10),(6,4),(9,9),(8,9),(10,11),(4,5)])
        self.assertEqual(self.c['一致'],{True:648})
        self.assertEqual((self.c['按动作扣'],self.c['按选择扣']),(397,422))

    def test_extra(self):
        self.assertEqual(self.c['判别']['零点动作'],4)
        self.assertEqual(self.c['判别']['未见净扣'],30)
        self.assertEqual(self.c['分类']['续段候选'],24)
        self.assertEqual(self.c['分类']['追加候选'],28)

    def test_unknown(self):
        self.assertEqual([(a['局'],a['回合']) for a in self.tables['影响'] if a['受方']=='未知'],[(4,49)])
        self.assertEqual(len(self.tables['动作']),575)
        self.assertEqual(len(self.tables['PP快照']),290)
