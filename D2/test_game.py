import json
import unittest
from game import Game, Pet, Skill
from example_game import demo


def pet(speed=100,**kw):
    return Pet('测试',100,speed,(Skill('测试技',8,**(kw or dict(fixed=20))),))


def duel(**kw):
    return Game([[pet(120,**kw)],[pet(),pet()]],seed=1)


class GameTests(unittest.TestCase):
    def test_size(self):
        self.assertRaises(ValueError,Game,[[pet()]*7,[pet()]])
        self.assertRaises(ValueError,Game,[[],[pet()]])
        self.assertRaises(ValueError,Pet,'甲',10,1,[Skill('击',1,fixed=1)]*5)

    def test_legal(self):
        g=duel()
        self.assertEqual(g.legal(1),['m0','s1'])
        self.assertRaises(ValueError,g.step,'m0','s0')
        self.assertEqual(g.turn,0)
        self.assertEqual(g.pp[0][0],[8])

    def test_switch_target(self):
        g=duel()
        g.step('m0','s1')
        t=g.battle.teams[1]
        self.assertEqual([p.hp for p in t.members],[80,100])
        self.assertEqual(g.pp[1],[[8],[8]])

    def test_both_switch(self):
        g=Game([[pet(),pet()]]*2)
        g.step('s1','s1')
        self.assertEqual([t.active for t in g.battle.teams],[1,1])
        self.assertEqual(g.pp,[[[8],[8]]]*2)

    def test_knockout(self):
        g=duel(fixed=100)
        g.step('m0','m0')
        self.assertEqual(g.battle.teams[0].front.hp,100)
        self.assertEqual(g.pp[1],[[7],[8]])
        self.assertEqual(g.battle.teams[1].active,1)
        self.assertEqual(g.step('m0','m0')['outcome'],0)
        self.assertEqual(g.legal(0),[])
        self.assertRaises(ValueError,g.step,'m0','m0')

    def test_timeout(self):
        g=Game([[pet(heal=10)]]*2,limit=9)
        for _ in range(8):
            g.step('m0','m0')
        self.assertEqual(g.legal(0),['wait'])
        self.assertEqual(g.step('wait','wait')['outcome'],'limit')

    def test_shield(self):
        g=duel(shield=30)
        g.step('m0','m0')
        self.assertEqual(g.battle.teams[0].front.shield,10)

    def test_confine(self):
        g=duel(confine=1)
        g.step('m0','m0')
        self.assertEqual(g.legal(1),['wait'])
        with self.assertRaises(ValueError):
            g.step('m0','s1')
        g.step('m0','wait')
        self.assertEqual(g.pp[1][0],[7])

    def test_restrict(self):
        p=Pet('甲',100,200,(Skill('限制',1,restrict=1),Skill('攻',5,fixed=1)))
        g=Game([[p],[pet(),pet()]])
        g.step('m0','m0')
        self.assertNotIn('s1',g.legal(1))
        g.step('m1','m0')
        self.assertIn('s1',g.legal(1))

    def test_expel(self):
        g=duel(expel=True)
        g.step('m0','m0')
        self.assertEqual(g.battle.teams[1].active,1)
        self.assertEqual(g.battle.teams[0].front.hp,100)

    def test_splash(self):
        g=duel(splash=150)
        g.step('m0','m0')
        self.assertEqual(g.battle.teams[1].members[1].hp,1)

    def test_status(self):
        g=duel(status='中毒')
        g.step('m0','m0')
        self.assertEqual(g.battle.teams[1].front.hp,88)

    def test_control(self):
        g=duel(status='恐惧')
        g.step('m0','m0')
        self.assertEqual(g.battle.teams[0].front.hp,100)
        self.assertIn('wait',g.legal(1))

    def test_sure(self):
        target=Pet('乙',100,1,pet().skills,dodge=185)
        for sure,expected in [(False,100),(True,70)]:
            g=Game([[pet(120,fixed=30,sure=sure)],[target]],seed=2)
            g.step('m0','m0')
            self.assertEqual(g.battle.teams[1].front.hp,expected)

    def test_observation_copy(self):
        g=duel()
        obs=g.step('m0','m0')
        obs['pp'][0][0][0]=0
        self.assertEqual(g.pp[0][0],[7])
        self.assertEqual(g.history[0]['state']['pp'][0][0],[7])

    def test_seed(self):
        self.assertEqual(demo().record(),demo().record())
        self.assertNotEqual(demo().history,demo(3).history)

    def test_full_game(self):
        g=demo()
        self.assertIn(g.outcome,(0,1))
        replacements=[e for t in g.history for e in t['events']
                      if e['event']=='自动补位' and e['side']==1-g.outcome]
        self.assertEqual(len(replacements),5)
        self.assertEqual(Game.replay(json.loads(json.dumps(g.record()))).observe(),g.observe())

    def test_tamper(self):
        g=duel()
        for _ in range(2):
            g.step('m0','m0')
        r=g.record()
        r['turns'][1]['state']['pp'][0][0][0]=0
        with self.assertRaisesRegex(ValueError,'第2回合'):
            Game.replay(r)
