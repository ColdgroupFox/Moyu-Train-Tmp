"""观测只影响可归属动作中的真实概率判定。"""
import unittest
from types import SimpleNamespace as NS
from random import Random
from copy import copy,deepcopy
from replay_rng import Decisions,StatusStream
from field_core import fog
from unittest.mock import Mock
from effects import Move
from rules28 import critical


def block(slot=1, sid=77, miss=0, crit=1, idx=0):
    return dict(block=idx,kind='action',skillType=1,skillId=sid,miss=miss,critical=crit,
                actor=dict(side='self',slot=slot),target=dict(side='rival',slot=1),impacts=[])


def hook(*blocks,post=None):
    return Decisions(dict(blocks=blocks),post or {},dict(局=1,回合=1,轨道='校正'))


def cast():
    return NS(i=0,j=1,a=NS(active=0),d=NS(active=0),s=NS(sid=77,hits=1,targets_enemy=True))


def switch(positive=True):
    b=block(slot=2,sid=2)
    b.update(skillType=2,impacts=[dict(side='self',slot=2,buffs=[dict(id=7,type=1,cause=1)] if positive else [])])
    return b


class TestObserved(unittest.TestCase):
    def test_order_and_isolation(self):
        h=hook(block(slot=2),block(miss=1,idx=1),block(idx=2))
        trial=deepcopy(h)
        for x in [h,trial]:
            for k in (1,2):
                info=dict(probability=.7,draw=2,reason='民间公式',hit=k==1)
                x.accuracy(cast(),info)
                self.assertEqual(info['hit'],k==2)
                self.assertEqual(info['evaded'],k==1)
                self.assertEqual(x.current['block'],k)
        self.assertEqual(len(h.rows),2)

    def test_deterministic_hit(self):
        for opts,truth in ((dict(sure=True),True),(dict(dodge='必闪'),False),(dict(invalid=True),False)):
            _,info=Move(1,1).cast(**opts)
            h=hook(block(miss=int(truth)))
            h.accuracy(cast(),info)
            self.assertEqual(info['hit'],truth)
            self.assertEqual(h.rows[0]['处理'],'规则冲突')
        for p in (0,1):
            info=dict(probability=p,draw=0,reason='民间公式',hit=bool(p))
            hook(block(miss=p)).accuracy(cast(),info)
            self.assertEqual(info['hit'],bool(p))

    def test_crit(self):
        for opts,expected in ((dict(force=True),True),(dict(immune=True),False),({},False)):
            c=cast()
            chance,actual=critical(1,0,Random(1),**opts)
            self.assertEqual(actual,expected)
            h=hook(block(crit=int(not actual)))
            h.accuracy(c,dict(hit=True,reason='必中'))
            self.assertEqual(h.critical(c,chance,actual),actual if opts else not actual)
            self.assertEqual(h.rows[-1]['处理'],'规则冲突' if opts else '改判')
            self.assertEqual(h.critical(c,chance,actual),actual)

    def test_no_evidence(self):
        c=cast()
        for b in (block(miss=1),block(miss=2),block(crit=2),block(slot=2),block(sid=2),dict(block(),skillType=5)):
            h=hook(b)
            h.accuracy(c,dict(hit=True,reason='必中'))
            self.assertFalse(h.critical(c,10,False))
        c.s.hits=2
        h=hook(block())
        h.accuracy(c,dict(hit=True,reason='必中'))
        self.assertFalse(h.critical(c,10,False))

    def test_fixed_damage_cannot_crit(self):
        h=hook(block())
        h.accuracy(cast(),dict(hit=True,reason='必中'))
        out=dict(power_to_fixed=True,critical=False)
        h.fixed(out)
        self.assertFalse(out['critical'])
        self.assertEqual(h.rows[-1]['依据'],'威力转固伤')
        self.assertEqual(h.rows[-1]['处理'],'规则冲突')

    def test_switch_fog(self):
        g=Mock()
        g.board.sides=[NS(name='迷雾')]*2
        g.battle.teams=[NS(active=1,front=NS(ticks={},hp=42))]
        g.immune.return_value=False
        g.rng.randrange.return_value=97
        g.apply_status.return_value='已记录'
        g.decision_hook=hook(switch())
        self.assertFalse(fog(g,0,Mock()))
        self.assertTrue(fog(g,0,Mock(),switch_in=True))
        self.assertEqual(g.rng.randrange.call_count,2)
        self.assertEqual(g.apply_status.call_count,1)
        g.immune.return_value=True
        g.decision_hook=hook(switch())
        self.assertFalse(fog(g,0,Mock(),switch_in=True))
        self.assertEqual(g.decision_hook.rows[-1]['处理'],'规则冲突')
        g.immune.return_value=False
        self.assertTrue(hook(switch(False)).switch_fog(g,0,True))
        self.assertFalse(hook(switch(False),post=dict(clientOwn=dict(index=2,buffs=[]))).switch_fog(g,0,True))

    def test_choice_and_stream(self):
        b=block()
        b['impacts']=[dict(side='rival',slot=1,buffs=[dict(id=8,type=1,cause=1)])]
        g=NS(_active_cast=cast(),decision_hook=hook(b))
        g.decision_hook.accuracy(g._active_cast,dict(hit=True,reason='必中'))
        stream=StatusStream(g,Random(1))
        ref=copy(stream)
        self.assertEqual(ref.choice(('冰冻','恐惧')),'冰冻')
        self.assertEqual(stream.choice(('冰冻','恐惧')),'恐惧')
        self.assertEqual(stream.randint(80,100),ref.randint(80,100))
        self.assertEqual(ref.getstate(),stream.getstate())
