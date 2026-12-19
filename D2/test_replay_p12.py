from collections import defaultdict
from copy import deepcopy
from unittest import TestCase, skipUnless
from test_replay_p11 import opening, Z
from replay_lineup import Replay, Plan
from replay_p12 import HealthAudit, run, p11


class Health(TestCase):
    def test_splash_from_adjacent_consumption(self):
        import ladder
        pan=ladder.load('厄影潘多拉',skills=(3910,3913,3914,3912))
        ally=ladder.load('塞勒姆')
        for count in (1,2):
            g=ladder.LadderGame([[ally,pan]+[ally]*(count-1),[ally,ally]],seed=42)
            g.battle.teams[0].active=1
            g.enter(0,0,1)
            foe=g.battle.teams[1]
            foe.front.hp=foe.front.maximum=2000
            g.step_fast('m1','m0')
            self.assertEqual(ally.hp-g.battle.teams[1].members[1].hp,40*count)

    def setUp(self):
        data=opening()
        data['teams']['rival']['pets'][0]['blood']=dict(id=0,level=0)
        team=data['teams']['self']
        team['pets'].append(dict(deepcopy(team['pets'][0]),slot=2))
        self.tr=Replay(data,p11.q.p.source.catalog()[0])
        self.g=self.tr.g

    def test_follow_receipt(self):
        a,b=(t.front for t in self.g.battle.teams)
        a.hp-=20
        b.hp-=100
        b.modifiers['follow']=('跟随回血','全部',50,3)
        self.assertEqual(self.g.heal(0,80),20)
        self.assertEqual(b.hp,b.maximum-90)
        self.assertEqual((self.g.last_heal_overflow,self.g.last_heal_effective),(60,80))

    def test_ko_replacement(self):
        tr=self.tr
        t=self.g.battle.teams[0]
        t.front.ticks['恐惧']=1
        t.members[1].hp=0
        plan=Plan(2,((0,1,2),),(None,None))
        pid=self.g.spec[0][0].pid
        post=dict(clientOwn=dict(id=pid,index=1,hp=0))
        view=dict(clientOwn=dict(id=pid,index=2,hp=550,buffs=[]))
        HealthAudit().prepare(tr,plan,view,post,{},defaultdict(list))
        self.assertEqual([m.hp for m in t.members],[0,550])
        self.assertTrue(t.entry.mask_first)
        self.assertTrue(t.free_switch)

    def test_no_ko_without_evidence(self):
        with self.assertRaisesRegex(ValueError,'补位证据冲突'):
            HealthAudit().prepare(self.tr,Plan(2,((0,1,2),),(None,None)),
                dict(clientOwn=dict(index=2)),dict(clientOwn=dict(index=1,hp=1)),{},defaultdict(list))
        self.assertEqual(self.g.battle.teams[0].front.hp,680)

    @skipUnless(Z.exists(),'需要配对七局')
    def test_diagnostics(self):
        t,s=run([Z])
        self.assertEqual(s['回合'],340)
        self.assertTrue(t['补位'])
        self.assertTrue(t['治疗与转盾'])
        self.assertTrue(t['伤害与吸收'])
        self.assertEqual(len(t['精力对照']),sum(s['校正']['核对']['末血'].values()))
        self.assertTrue(all(r['轨道']=='校正' for r in t['补位']))
