"""P7 收尾，仅独立状态、事件和固定录像。"""
from collections import defaultdict
from pathlib import Path
import os
from unittest import TestCase,skipUnless
from unittest.mock import Mock

from arena import Arena, defaults
from damage_core import inputs
from effects import Board,Ground
from extensions214 import adjust_board,cast_ground
from field_core import shift,finish
from moyu_frames import STAGES
from replay_p7_final import levels,transition,analyze,audit
from rules215 import ability,broadcast,deaths
from rules28 import ground,summon,end_board
from stage_core import register,decide
from test_rules215 import setup,sample
from timing import ordering_board


class Final(TestCase):
    def test_protocol_order_and_clamp_each_block(self):
        a=dict.fromkeys(STAGES,0)
        a.update(defense=2,accuracy=-1,critical=1)
        b=dict(a,defense=-1,accuracy=1,critical=-1)
        before=[0,5,0,0,0,-6,0,2]
        after,trace=levels(before,[(1,a),(2,b)])
        self.assertEqual(after,[0,5,0,0,0,-5,0,1])
        self.assertIn('1/命中-1',trace)
        self.assertEqual(before[-1],2)

    def test_level_rules(self):
        p=setup().v
        p.stages['攻击']=5
        for mode,expected in [('add',6),('reset',0),('invert',-5)]:
            self.assertEqual(decide(p,'攻击',2,mode=mode)['new'],expected)
            p.locked=True
            self.assertEqual(decide(p,'攻击',2,mode=mode)['new'],5)
            p.locked=False

    def test_observation_separates_hidden(self):
        a=Arena(defaults())
        p=a.game.battle.teams[0].front
        pet=a.game.info(0)[0]
        p.stages['攻击']=2
        register(p,dict(op='无视强化',key='攻击'),'test')
        obs=a.observe()
        self.assertEqual(obs['actual'][0][0],2*pet.attack)
        self.assertEqual(obs['effective_stats'][0][0],pet.attack)
        self.assertEqual(obs['actual'][0][-1],obs['effective_stats'][0][-1])
        self.assertNotIn('effective_stats',a.policy(1))

    def test_guard_before_level(self):
        from types import SimpleNamespace
        p=setup().v
        pet=SimpleNamespace(attack=100,defense=101)
        s=SimpleNamespace(magic=False,fixed_formula=True)
        for n in [-2,0,2]:
            p.stages['防御']=n
            for ignore in [True,False]:
                expect=55 if n<0 else 220 if n and not ignore else 110
                self.assertEqual(inputs(s,pet,pet,None,p,guard=9,ignore_positive=ignore)[1],expect)
        self.assertEqual(ability(None,pet,'防御'),101)

    def test_field_clock_and_ordering(self):
        board=Board((ground('阴雨',1),ground('阴雨',3)))
        now,old=end_board(board)
        self.assertEqual((now,old),finish(board,lambda f:0))
        self.assertEqual(ordering_board(now,old).sides[0],board.sides[0])
        self.assertTrue(summon(now,old,ground('铁壁',2),True,0)[1])
        self.assertTrue(summon(now,old,ground('铁壁',2),False,0)[1])
        self.assertEqual(now.sides[1].left,2)

    def test_shift_runtime(self):
        g=setup().g
        g.board=Board((ground('锁定',2),ground('铁壁',4)))
        self.assertFalse(cast_ground(g,0,'阴雨',3,False,force=True))
        for d in [999,-998,-1,2]:
            expected,ids=shift(g.board,d)
            self.assertEqual(adjust_board(g,'全部',d),ids)
            self.assertEqual(g.board,expected)
        self.assertEqual(g.board.sides,(ground('锁定',2),Ground()))

    def test_listener_budget_survives_front_switch(self):
        cfg=defaults()
        for k in [1,2]:
            cfg['teams'][0][k]['initial']['passives']=[dict(sample(94),when='敌方登场',once=True)]
        g=Arena(cfg).game
        g.turn=5
        b=g.battle
        n=b.stacks(0,'追思')
        broadcast(g,1,'登场')
        self.assertEqual(b.stacks(0,'追思'),n+2)
        b.switch(0,1,rng=g.rng,engine=g)
        g.enter(0,0,g.turn)
        broadcast(g,1,'登场')
        self.assertEqual(b.stacks(0,'追思'),n+2)
        g.turn+=1
        broadcast(g,1,'登场')
        self.assertEqual(b.stacks(0,'追思'),n+4)

    def test_recovery_once_then_death(self):
        c=setup()
        g=c.g
        p=c.b.teams[0].front
        g.info(0)[1]['passives']=[dict(sample(94),when=k,key=k,_sid=str(j),_slot=None)
                                  for j,k in enumerate(['复活后','行动后','亡语'])]
        p.hp=1
        p.pending.append(dict(hp=10,immediate=True,pp=0))
        g.recoveries=[]
        g.recover(False,0)
        g.recover(False,0)
        self.assertEqual([m.name for m in c.b.marks],['复活后'])
        g.finished(0,1,Mock())
        p.hp=0
        for _ in range(2):deaths(g,set(),Mock())
        self.assertEqual([m.name for m in c.b.marks],['复活后','行动后','亡语'])

    def test_mark_source_and_exit(self):
        from special_core import mark_effect
        b=setup().b
        for slot in [0,1]:
            mark_effect(b,0,1,dict(op='标记',key='印',duration=1,exit='来源'),slot,1)
        b.tick_marks((1,0),0)
        b.tick_marks((0,1),0)
        self.assertEqual(b.stacks(1,'印'),2)
        b.tick_marks((0,0),0)
        self.assertEqual([m.source_slot for m in b.marks if m.name=='印'],[1])
        b._exit(0)
        self.assertEqual(b.stacks(1,'印'),0)

    def test_slot_and_identity(self):
        a=dict(slot=(1,23),hp=0)
        self.assertEqual(transition(a,dict(slot=(2,23),hp=1)),'零血后换位')
        self.assertEqual(transition(a,dict(slot=(1,24),hp=1)),'同格编号变化')
        self.assertEqual(transition(a,dict(a,hp=1)),'零血后恢复')

    def test_missing_frame(self):
        with self.assertRaises(ValueError):audit([{}],[],1,defaultdict(list))
        with self.assertRaises(ValueError):audit([dict(round=1)],[dict(round=2)],1,defaultdict(list))

    @skipUnless(os.getenv('P75_REPLAYS'),'需本地原录像')
    def test_archive(self):
        t,c=analyze(Path(os.environ['P75_REPLAYS']),all_reviews=True)
        self.assertEqual(c['P7.5']['回合'],c['回合'])
        self.assertEqual(c['P7.6']['费用样本'],c['P7.7']['样本'])
        self.assertEqual(c['P7.8']['末值样本']+c['强化跳过'],2*c['回合'])
        self.assertEqual(c['P7.9']['结算数'],17)
        self.assertEqual((c['局数'],c['回合'],len(t['动作顺序'])),(4,174,575))
        self.assertEqual((c['场地相符'],c['前态差异'],c['多次写入']),(174,0,7))
        self.assertEqual((c['有变动相符'],c['无变动相符'],c['强化跳过']),(70,248,28))
        self.assertEqual([(r['局'],r['回合'],r['侧']) for r in t['强化'] if r['结论']=='强化差异'],
                         [(1,1,'rival'),(3,13,'self')])
        self.assertEqual((c['降至零血'],c['零血后换位'],c['换位']),(29,28,28))
        self.assertEqual(len(t['生命周期']),4*174)
