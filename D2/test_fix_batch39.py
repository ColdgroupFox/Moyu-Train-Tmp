"""Batch 39 逐动作回归。"""
import unittest
from dataclasses import replace
import ladder


class XuanguiTiming(unittest.TestCase):
    def prepare(self, awake=True):
        x = replace(ladder.load('赑瑞玄龟',skills=(3809,3808,3806,3807)),awake=awake)
        foe = replace(ladder.load('塞勒姆',skills=(3810,3812,3813,3814)),awake=False)
        g = ladder.LadderGame([[x],[foe]],seed=52)
        g.pp[0][0][:] = [4,5,4,3]
        g.battle.teams[0].front.maximum = 800
        g.battle.teams[0].front.hp = 450
        g.battle.teams[1].front.maximum = g.battle.teams[1].front.hp = 5000
        g.memory[1][0]['qingfu'] = 4
        return g

    def test_3808_four_layers_two_turns_no_reclaim(self):
        g = self.prepare()
        for i in (1,2):
            g.step('m1','m0')
            self.assertEqual(g.memory[1][0]['qingfu'],4)
            self.assertEqual(g.pp[0][0],[4+i,5-i,4+i,3])
            self.assertEqual(g.battle.teams[0].front.hp,450+80*i)
            self.assertFalse(g.memory[0][0].get('reclaim_count'))
            self.assertEqual(g.battle.teams[0].front.stages.get('速度',0),0)
        g.step('m2','m3')
        self.assertEqual(g.memory[1][0]['qingfu'],1)
        self.assertEqual(g.pp[0][0],[7,4,6,5])
        effects = next(e['detail']['events'] for e in g.history[-1]['events']
                       if e['event']=='效果' and e['side']==0)
        self.assertEqual([e['amount'] for e in effects if e['event']=='回复'],[20])

    def test_damage_reclaim_before_heal(self):
        for action in ('m0','m2'):
            with self.subTest(action=action):
                g = self.prepare()
                g.step(action,'m0')
                self.assertEqual(g.battle.teams[0].front.hp,470)
                self.assertEqual(g.memory[0][0]['reclaim_count'],1)
                self.assertEqual(g.battle.teams[0].front.stages['速度'],-1)
                self.assertEqual(g.pp[0][0][3],5)

    def test_no_bloodline_keeps_carried_heal(self):
        g = self.prepare(False)
        g.step('m2','m0')
        self.assertEqual(g.battle.teams[0].front.hp,530)
        self.assertEqual(g.memory[1][0]['qingfu'],4)


class SalemTiming(unittest.TestCase):
    def cast(self, reset=True, resist=False):
        s = ladder.load('塞勒姆',skills=(3810,3812,3813,3814),talent_id=118)
        g = ladder.LadderGame([[s],[replace(s,awake=False)]],seed=42)
        g.battle.teams[0].front.hp = 100
        if reset:
            g.battle.teams[0].front.stages['速度'] = 1
        if resist:
            g.info(0)[1]['local']['liuyun_resist_next']=True
        g.step('m1','m0')
        return next(e['detail']['events'] for e in g.history[-1]['events']
                    if e['event']=='效果' and e['side']==0)

    def test_3812_use_settled_fixed(self):
        events=self.cast()
        fixed=next(e for e in events if e['event']=='固伤')
        self.assertGreater(fixed['raw'],fixed['output'])
        self.assertEqual([e['amount']for e in events if e['event']=='回复'],[fixed['output']])

    def test_3812_no_reset_no_heal(self):
        self.assertFalse(any(e['event']=='回复' for e in self.cast(False)))

    def test_3812_resistance_extra_not_healed(self):
        events=self.cast(resist=True)
        fixed=[e for e in events if e['event']=='固伤']
        self.assertEqual(len(fixed),2)
        self.assertEqual([e['amount']for e in events if e['event']=='回复'],[fixed[0]['output']])
