import copy
import unittest

import replay_p73 as r


class RealEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matches = r.analyze()
        cls.data = next(iter(r.exported_attachments(r.SAMPLE).values()))
        cls.skills = r.catalog()[1]

    def test_counts(self):
        self.assertEqual([len(m['rounds']) for m in self.matches], [34, 59, 30, 51])
        self.assertEqual(sum(len(row['actions']) for m in self.matches for row in m['rounds']), 575)

    def test_panels(self):
        for m in self.matches:
            self.assertEqual(len(m['panels']), 6)
            for p in m['panels']:
                self.assertEqual(p['gear'], [(120, 0, 0, 0, 0, 0)])
                self.assertEqual([p['hp50']], p['observed'])
        self.assertEqual(self.matches[0]['rounds'][0]['sides']['clientOwn']['before']['hp'], 684)

    def test_order_exception(self):
        wrong = [(j, row['round']) for j, m in enumerate(self.matches, 1)
                 for row in m['rounds'] if row['checks'][0]['status'] == '差异']
        self.assertEqual(wrong, [(1, 2)])
        self.assertEqual(r.summary(self.matches)['顺序'], {'一致':57, '差异':1, '待核':116})

    def test_pp(self):
        pp = [p for m in self.matches for y in m['rounds'] for p in y['probes'] if '魔与道' in p[0]]
        self.assertEqual(len(pp), 24)
        self.assertTrue(all(p[1] == p[2] for p in pp))
        self.assertEqual([p[1] for p in self.matches[3]['rounds'][3]['probes']], [1,3,1,1])

    def test_field_and_stage(self):
        row = self.matches[0]['rounds'][1]
        self.assertEqual(row['checks'][1]['baseline'], [2, 5])
        self.assertEqual(row['checks'][1]['observed'], [2, 3])
        self.assertEqual([x[1] for x in row['probes'][:2]], [0, ['阴雨天气', 3]])

    def test_no_answer_leak(self):
        d = copy.deepcopy(self.data)
        d['events'][1]['clientRival']['skills'][0]['pp'] = 0
        row = r.compare(d, self.skills)[0]
        self.assertEqual(row['probes'][1][1:], [8, 0, '未吻合'])

    def test_invalid(self):
        for key, value in [('hp', -1), ('stages', [7]*8)]:
            d = copy.deepcopy(self.data)
            d['events'][1]['clientOwn'][key] = value
            with self.assertRaises(ValueError):
                r.compare(d, self.skills)
        d = copy.deepcopy(self.data)
        d['events'].pop(1)
        with self.assertRaises(ValueError):
            r.compare(d, self.skills)

    def test_switch(self):
        for match in self.matches:
            for row in match['rounds']:
                for who, k in zip('我敌', r.SIDES):
                    s = row['sides'][k]
                    if s['before']['slot'] != s['after']['slot']:
                        self.assertTrue(any(c['key']=='精力' and c['status']=='待核'
                                            and c['detail'].startswith(who) for c in row['checks']))
