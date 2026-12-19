"""局外构造复现，不读取录像。"""
import unittest
from dataclasses import replace
from unittest.mock import patch
from effects import Board
from rules28 import ground
import ladder
from replay_state import dynamic_order, KEYS


class Batch10(unittest.TestCase):
    def test_snow_pp(self):
        for mode, expected in [('无', 3), ('负面', 4), ('异常', 5), ('禁止净化', 4)]:
            with self.subTest(mode=mode):
                f = ladder.load('伊西希斯')
                g = ladder.LadderGame([[f], [f]], seed=1)
                g.pp[0][0][0] = 4
                u = g.battle.teams[0].front
                if mode == '负面':
                    u.stages['防御'] = -1
                if mode in ('异常', '禁止净化'):
                    u.ticks['中毒'] = 1
                    u.defence['no_cleanse_dot'] = mode == '禁止净化'
                g.step('m0', 'm0')
                self.assertEqual(g.pp[0][0][0], expected)

    def test_fog_on_switch(self):
        f = replace(ladder.load('泷景'), awake=False)
        for roll in (79, 80):
            g = ladder.LadderGame([[f,f], [f,f]], seed=1)
            g.board = Board().cast(ground('迷雾', 3))
            with patch.object(type(g.rng), 'randrange', side_effect=lambda n,*args: roll if n==100 else 0):
                g.step('s1', 's1')
            events = g.history[-1]['events']
            for i,t in enumerate(g.battle.teams):
                self.assertEqual(t.active, 1)
                k = next(k for k,e in enumerate(events) if e['event']=='主动换宠' and e['side']==i)
                # 回合末另有解控判定，检查换入当刻。
                self.assertEqual((events[k+1]['event'], events[k+1]['side']) == ('场地异常',i), roll < 80)
                if roll < 80:
                    self.assertEqual(events[k+1]['result'], '已记录')

    def test_speed_ev_probe(self):
        a = replace(ladder.load('塞勒姆'), speed=263)
        b = ladder.load('艾克斯菲特')
        view = dict(zip(KEYS, [dict(index=1,id=a.pid),dict(index=1,id=b.pid)]))
        for awake in (True,False):
            g = ladder.LadderGame([[a],[replace(b,awake=awake)]], seed=1)
            for sid in (3916,3917):
                cmds = [f'm{next(k for k,s in enumerate(f.skills) if s.sid==i)}'
                        for f,i in [(a,3813),(b,sid)]]
                result = dynamic_order(g,cmds,view,{(1,a.pid):dict(panelSpeed=263)},{b.pid:dict(spd=115)})
                self.assertEqual(result['推算'], '' if awake else 'self')
                self.assertEqual(g.spec[1][0].ev[5], 0)
