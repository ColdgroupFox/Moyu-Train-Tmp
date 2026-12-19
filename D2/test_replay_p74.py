import unittest
from collections import Counter
from copy import deepcopy

import replay_p74 as p


class Attribution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = p.analyze()
        cls.skills = p.source.catalog()[1]
        cls.rounds = p.source.analyze()[0]['rounds']

    def test_complete_partition(self):
        self.assertEqual(len(self.items), 2352)
        counts = Counter(i['归类'] for i in self.items if i['原判定'] == '差异')
        self.assertEqual(counts, {'动作重建相符':49, '修正后待核':1, '未解释':730,
                                  '条件吻合':70, '条件未吻合':30})
        conflicts = [i for i in self.items if i['归类'] == '新增冲突']
        self.assertEqual(len(conflicts), 9)
        self.assertTrue(all(i['原判定'] == '一致' for i in conflicts))

    def test_field_chain(self):
        fields = [i for i in self.items if i['机制'] == '场地']
        self.assertEqual(len(fields), 174)
        self.assertTrue(all(i['归类'] == '动作重建相符' for i in fields))
        self.assertEqual(p.field_step((2,1), [])[0], (0,0))
        self.assertEqual(p.field_step((2,5), [])[0], (2,4))
        def act(code, left):
            return dict(block=1, skillId=99, weather=code, skillBgFlag=left)
        for actions, expected in [([act(2,6)], (2,6)), ([act(3,5), act(100,0)], (0,0)),
                                  ([act(100,0), act(9,6)], (9,6))]:
            self.assertEqual(p.field_step((2,3), actions)[0], expected)

    def test_no_field_feedback(self):
        row = deepcopy(self.rounds[0])
        field, steps = p.field_step((0,0), row['actions'])
        row['field'][1]['weatherLeft'] = 4
        self.assertEqual(p.explain(row['checks'][1], row, self.skills, field, steps)[0], '重建冲突')
        self.assertEqual(p.field_step(field, [])[0], (2,5))

    def test_order_not_claimed(self):
        item = next(i for i in self.items if i['机制']=='顺序' and i['原判定']=='差异')
        self.assertEqual((item['局'], item['回合'], item['归类']), (1,2,'修正后待核'))
        self.assertIsNone(item['复算值'])

    def test_conditional_pp(self):
        slots = [i for i in self.items if '魔与道·27楼' in i['依据']]
        self.assertEqual(len(slots), 24)
        self.assertTrue(all(i['复算值'] == i['观测值'] for i in slots))
        self.assertEqual(sum(i['归类']=='条件吻合' for i in slots), 23)
        self.assertEqual([i['复算值'] for i in slots if i['局']==4 and i['回合']==4], [1,3,1,1])

    def test_pp_limits(self):
        def row(a,b):
            return dict(基础值=a,观测值=b,技能ID=1639)
        self.assertEqual(p.pp_pattern([row(1,0),row(5,3)],self.skills),'全槽统一-2可拟合')
        self.assertEqual(p.pp_pattern([row(1,2),row(10,10),row(2,3)],self.skills),'全槽统一+1可拟合')
        self.assertEqual(p.pp_pattern([row(3,4),row(5,3)],self.skills),'不同槽增减并存')

    def test_recovery_and_stages(self):
        pre = self.rounds[0]['sides']['clientOwn']['before']
        scenario = dict(pre, hp=189, maximum=711)
        self.assertEqual(p.panel_prediction('精力',scenario,[dict(skillId=1756)])[0],544)
        self.assertEqual(p.panel_prediction('精力',pre,[dict(skillId=1756)])[0],684)
        levels = [0,0,5,0,0,0,0,0]
        self.assertEqual(p.panel_prediction('强化',dict(pre, stages=levels),[dict(skillId=445)])[0][2],6)
        self.assertEqual(levels[2],5)

    def test_continuations_are_separate(self):
        group = [i for i in self.items if i['免扣对照']]
        self.assertEqual(Counter(i['免扣对照'] for i in group), {'吻合':15, '未吻合':10})
        self.assertTrue(all(i['假设段次'] > 1 for i in group))
        self.assertEqual(p.continuation({'actions':[]}, {('clientOwn',(1,1),614):2}), {})

    def test_switch_separated(self):
        isolated = [i for i in self.items if i['归类']=='换位隔离']
        self.assertEqual(len(isolated),84)
        self.assertTrue(all(i['复算值'] is None for i in isolated))
