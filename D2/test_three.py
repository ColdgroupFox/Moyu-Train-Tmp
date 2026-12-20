import unittest
import json
from random import Random
from example_three import demo
from ladder import LadderGame, SETS, load, PAN, TEA, INK, QUEEN, DRAGON, MECH


def game(left,right,**kw):
    return LadderGame([[load(n) for n in row] for row in (left,right)],**kw)


def effects(g):
    return [e['detail'] for e in g.history[-1]['events'] if e['event']=='效果']


class ThreeTests(unittest.TestCase):
    def test_roster(self):
        import pets
        for name in SETS:
            p=load(name)
            if name in pets.DEFAULT_ROSTER:
                self.assertEqual(p.cost,3)
                self.assertTrue(p.talent_id)
            self.assertEqual([s.sid for s in p.skills],list(SETS[name]))

    def test_reject_old(self):
        self.assertRaises(ValueError,load,'未接入测试宠')

    def test_sql_values(self):
        self.assertEqual(load(PAN).skills[0].pp,6)
        s=load(INK).skills[2]
        self.assertEqual((s.pp,s.priority),(12,11))

    def test_first_shield(self):
        g=game([QUEEN],[INK])
        self.assertEqual(g.battle.teams[0].front.shield,200)
        g.step('m2','m1')
        self.assertEqual(g.battle.teams[0].front.shield,0)
        self.assertEqual(effects(g)[1]['events'][1]['raw'],100)

    def test_protected_pp(self):
        g=game([QUEEN],[INK])
        g.before=[0,0]
        g.change_pp(0,-2)
        g.change_pp(1,-2)
        self.assertEqual(g.pp[0][0],[4,4,10,8])
        self.assertEqual(g.pp[1][0][0],6)

    def test_armor_fire(self):
        g=game([QUEEN],[INK])
        g.step('m1','m1')
        self.assertEqual(g.memory[0][0]['fire'],2)

    def test_pandora(self):
        g=game([PAN,INK],[QUEEN])
        g.step('m3','m0')
        self.assertEqual(effects(g)[1]['base_power'],120)
        # 259 楼厄影改造与实测首招时序。内讧同属主动威力技能，每次都扣 40。
        self.assertEqual(g.battle.teams[0].members[1].maximum,477)
        self.assertEqual(g.battle.teams[0].members[1].hp,437)
        g.step('m3','m0')
        self.assertEqual(g.battle.teams[0].members[1].hp,397)

    def test_tea(self):
        g=game([TEA],[INK])
        g.step('m0','m0')
        self.assertEqual(g.memory[1][0]['local']['dew'],1)
        g.step('m2','m1')
        self.assertEqual(g.memory[0][0]['local']['energy'],2)

    def test_ink(self):
        g=game([INK,TEA],[QUEEN])
        g.battle.teams[0].members[1].hp=1
        g.step('m0','m0')
        self.assertEqual(g.pp[0][0][0],0)
        self.assertEqual(g.battle.teams[0].members[1].hp,176)
        g.step('m2','m0')
        self.assertEqual(g.pp[0][0][0],1)
        self.assertEqual(g.memory[0][0]['colors'],[0])

    def test_dragon(self):
        g=game([DRAGON],[INK])
        g.step('m0','m1')
        self.assertEqual(g.memory[0][0]['local']['souls'],5)
        self.assertEqual(g.fields.environment.active,'龙阵')
        self.assertEqual(g.pp[1][0][1],6)
        g.step('m2','m1')
        paid=next(e['detail'] for e in g.history[-1]['events'] if e['event']=='消耗PP' and e['side']==1)
        # P6.3 龙阵不再直接产生选招双损，后续删除与主动费用分开。
        self.assertEqual((paid['before'],paid['spent'],paid['remaining']),(6,1,5))
        changes=[e for e in g.last_pp if e['side']==1]
        self.assertEqual([e['kind'] for e in changes],['主动选择','删除'])
        self.assertEqual(g.pp[1][0][1],4)

    def test_entry(self):
        g=game([INK,MECH],[QUEEN])
        g.step('m1','m0')
        g.step('s1','m0')
        self.assertFalse(g.memory[0][1]['local']['odd'])

    def test_follow(self):
        g=game([MECH],[INK])
        g.step('m0','m1')
        g.step('m1','m1')
        self.assertEqual([r['id'] for r in effects(g) if r['follow']],[2638])
        self.assertEqual(g.pp[0][0][0],12)

    def test_miss_partial(self):
        g=LadderGame([[load(QUEEN)],[load(INK,dodge=185)]],seed=2)
        g.memory[0][0]['fire']=3
        g.step('m3','m1')
        r=effects(g)[1]
        self.assertFalse(r['check']['hit'])
        self.assertNotIn('output',r)
        self.assertEqual(g.pp[1][0][1],4)

    def test_demo(self):
        g=demo()
        used={e['detail']['id'] for t in g.history for e in t['events'] if e['event']=='效果'}
        import pets
        self.assertEqual(used,{sid for n in pets.DEFAULT_ROSTER for sid in SETS[n]})
        self.assertIn(g.outcome,(0,1))
        self.assertEqual(LadderGame.replay(json.loads(json.dumps(g.record()))).observe(),g.observe())

    def test_many(self):
        pool=[load(n,dodge=185) for n in SETS]
        for seed in range(20):
            rng=Random(seed)
            rng.shuffle(pool)
            g=LadderGame([pool[:3],pool[3:6]],seed=seed,limit=50)
            while g.outcome is None:
                g.step(*(rng.choice(g.legal(i)) for i in (0,1)))
                for i,t in enumerate(g.battle.teams):
                    for j,p in enumerate(t.members):
                        self.assertTrue(0<=p.hp<=p.maximum)
                        for n,s in zip(g.pp[i][j],g.spec[i][j].skills):
                            self.assertTrue(0<=n<=s.pp)
            self.assertEqual(LadderGame.replay(g.record()).observe(),g.observe())
