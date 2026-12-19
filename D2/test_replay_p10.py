"""P10 离线回归，合成状态和既有七局包。"""
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
from unittest import TestCase,skipUnless

import ladder
from lifecycle import Mark
from phases import sustain
import replay_p10 as p
from replay_state import Tracker,dynamic_order,alias,KEYS,compact
from pets.common_skills import SUPPLEMENTAL_META


Z=Path(__file__).parent/'results/p81_1797238695144/paired-7.zip'


def pet(name,index=1):
    f=ladder.load(name)
    return dict(index=index,id=f.pid,maxHp=660,hp=660,stages=[0]*8,guards=[],buffs=[],
                skills=[dict(id=s.sid,pp=s.pp) for s in f.skills])


class Tracking(TestCase):
    def setUp(self):
        self.tr=Tracker(p.q.p.source.catalog()[0])
        self.view=dict(clientOwn=pet('塞勒姆'),clientRival=pet('巴哈姆特'),
                       clientField=dict(visible=False,name=None,weatherId=0,weatherLeft=0))
        self.tr.start(1,self.view,{})

    def test_preserve_and_reanchor(self):
        g=self.tr.g
        g.memory[0][0]['songs']=2
        g.battle.marks.append(Mark('测试',3,(0,0)))
        q=g.battle.teams[1].front
        q.shield=71
        q.defence.update(cap=150,block=23)
        v=self.view['clientRival']
        v.update(hp=530,stages=[0,0,2,0,0,0,0,0])
        v['skills'][0]['pp']=2
        self.tr.start(2,self.view,{})
        self.assertEqual((q.hp,q.shield,q.defence['cap'],q.defence['block']),(530,71,150,23))
        self.assertEqual((g.pp[1][0][0],q.stages['魔攻'],g.battle.stacks(0,'测试'),g.memory[0][0]['songs']),(2,2,3,2))
        self.tr.start(4,self.view,{})
        self.assertEqual(self.tr.g.battle.teams[1].front.shield,0)
        self.assertNotIn('songs',self.tr.g.memory[0][0])

    def test_actual_overflow(self):
        g=self.tr.g
        g.heal(1,90)
        self.assertEqual(g.heals[-1]['实际变化'],0)
        self.assertGreater(g.heals[-1]['盾后'],0)
        old=g.heals[-1]['盾后']
        self.tr.start(2,self.view,{})
        self.assertEqual(g.battle.teams[1].front.shield,old)
        self.assertFalse(g.heals)

    def test_switch_identity(self):
        g=self.tr.g
        g.memory[1][0]['gangqi']=2
        g.memory[1][0]['local']['once']=True
        v=deepcopy(self.view)
        v['clientRival']=pet('塞勒姆',4)
        self.tr.start(2,v,{})
        self.assertEqual(self.tr.snapshot(1)['队格'],4)
        self.assertNotIn('gangqi',g.info(1)[1])
        self.tr.start(3,self.view,{})
        self.assertEqual(g.info(1)[1]['gangqi'],2)
        self.assertNotIn('once',g.info(1)[1]['local'])

    def test_field_and_status(self):
        self.view['clientField'].update(name='星云天气',visible=True,weatherId=20,weatherLeft=4)
        v=self.view['clientOwn']
        v['buffs']=[dict(id=13,buffType=1)]
        self.tr.start(2,self.view,{})
        self.assertEqual(self.tr.g.common_field(),'星云')
        self.assertEqual(self.tr.g.battle.teams[0].front.ticks['束缚'],0)
        self.tr.start(3,self.view,{})
        self.assertEqual(self.tr.g.battle.teams[0].front.ticks['束缚'],1)
        v['buffs']=[]
        self.view['clientField'].update(visible=False,weatherLeft=0)
        self.tr.start(4,self.view,{})
        self.assertNotIn('束缚',self.tr.g.battle.teams[0].front.ticks)
        self.assertFalse(self.tr.g.common_field())

    def test_order_is_readonly(self):
        g=self.tr.g
        before=compact(g.observe())
        result=dynamic_order(g,['m0','m1'],self.view,{},self.tr.pets)
        self.assertEqual(result['推算'],'self')
        self.assertEqual(compact(g.observe()),before)

    def test_expiration_by_skill_not_team_slot(self):
        for count in (1,3):
            g=ladder.LadderGame([[ladder.load('琴澜鸣鹤') for _ in range(count)],[ladder.load('塞勒姆')]])
            for q in g.battle.teams[0].members:q.modify('feilong_atk','基础提升','攻击',20,99)
            sustain(g.info(0)[1]['local'],'feilong_atk_timer',1,2,1)
            g.turn=2
            g.tick_slot(0,2,lambda *a,**k:None)
            self.assertNotIn('feilong_atk',g.battle.teams[0].front.modifiers)
            if count>1:self.assertIn('feilong_atk',g.battle.teams[0].members[2].modifiers)

    def test_observed_hit_condition_and_isolation(self):
        from unittest.mock import patch
        g=self.tr.g
        s=ladder.replace(next(s for s in g.info(0)[0].skills if s.power and s.sid!=3813),
                         sure=False,base_accuracy=75,target='对方')
        cast=p.p9._HitConditionedCast(g,g.battle,0,s,False,1)
        g.turn=1
        with patch.object(g.rng,'randrange',side_effect=lambda n:n-1):
            self.assertTrue(cast.check())
            self.assertEqual(cast.out['check']['reason'],'民间公式')
            self.assertEqual(g.rng.randrange(10),9)
            cast.r['dodge']=2
            self.assertFalse(cast.check())

    def test_diagnostic_does_not_update_game(self):
        g=self.tr.g
        s=next(s for s in g.info(0)[0].skills if s.power)
        before=compact(g.observe())
        state=g.rng.getstate()
        x=dict(技能=s.sid,类别=s.category,己格=1,分支='普通',场地='')
        p.p9._simulate_engine_span(self.view,{},x,self.tr.pets,tracked=g)
        self.assertEqual(before,compact(g.observe()))
        self.assertEqual(state,g.rng.getstate())

    def test_alias(self):
        for sid,name in enumerate(('冰霜映魄','碎琼乱玉','裂镜封川','断岳凝天','衔溟缀凇'),3997):
            self.assertEqual(SUPPLEMENTAL_META[alias(sid)]['skill'],name)
        self.assertEqual(alias(3814),3814)

    def test_impacts_not_conflated(self):
        def impact(side,n):
            return dict(side=side,slot=1,hpDelta=n,hpLeft=400+n,hpObserved=True,hits=1)
        b=dict(kind='action',block=1,actor=dict(side='self'),skillId=5,skillType=1,
               impacts=[impact('rival',-40),impact('rival',-20),impact('self',30)])
        ev=dict(blocks=[b])
        t=defaultdict(list)
        p.observed_segments({},self.view,ev,t)
        self.assertEqual([r['分类'] for r in t['录像分段']],['前排扣血','前排扣血','吸血候选'])
        p.align_parts({},ev,[dict(event='效果',side=0,detail=dict(id=5,events=[
            dict(event='威力',hp_loss=40,power_loss=40),dict(event='固伤',hp_loss=20,fixed_loss=20)]))],t)
        row=t['动作分段对照'][0]
        self.assertEqual(row['录像扣血'],row['引擎实扣'])
        self.assertEqual(row['固伤实扣'],[None,20])


@skipUnless(Z.exists(),'需要配对七局')
class Archive(TestCase):
    def test_dedup(self):
        self.assertEqual([z[-1] for z in p.inputs([Z,Z])],['已配对']*7+['重复录像']*7)

    def test_end_to_end(self):
        t,s=p.run([Z])
        self.assertEqual((s['有效局数'],s['回合']),(7,340))
        self.assertEqual(sum(s['严格']['连续结果'].values()),36)
        self.assertEqual(s['场地重建一致数与总数'],[340,340])
        self.assertEqual(len(t['前态']),680)
        self.assertGreater(len(t['跨回合状态']),500)
        self.assertTrue(t['引擎分段'])
        self.assertTrue(t['末PP'])
        self.assertEqual(sum(s['连续推演'].values()),340)
        self.assertTrue(all('hex' not in row for row in t['录像分段']))
