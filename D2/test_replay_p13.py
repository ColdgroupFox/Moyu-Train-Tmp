"""全队效果、资料槽和单来源隔离。"""
from collections import defaultdict
from copy import deepcopy
from unittest import TestCase,skipUnless

import ladder
import replay_p13 as p
from replay_lineup import Action,Plan
from replay_roster import FullReplay,executable
from replay_state import alias
from test_replay_p11 import Z,team,opening


class Roster(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat=p.p11.q.p.source.catalog()[0]

    def test_original_order_and_sex(self):
        data=opening()
        t=data['teams']['self']
        t['active']=2
        t['pets'][0].update(sex=2,closeness=57)
        t['pets'].insert(0,dict(deepcopy(t['pets'][0]),slot=2,sex=1))
        tr=FullReplay(data,self.cat)
        self.assertEqual(tr.slots[0],[1,2])
        self.assertEqual(tr.g.battle.teams[0].active,1)
        self.assertEqual([m['gender'] for m in tr.g.memory[0]],['雌','雄'])
        self.assertEqual(tr.g.memory[0][0]['intimacy'],57)

    def test_known_and_unknown_moves_keep_positions(self):
        data=opening()
        t=data['teams']['self']=team('爱丽赛亚')
        m=t['pets'][0]['skills']
        m[1]=dict(id=218,pp=4)
        tr=FullReplay(data,self.cat)
        self.assertEqual([s.sid for s in tr.g.spec[0][0].skills],[x['id'] for x in m])
        self.assertEqual(tr.g.pp[0][0][1],4)
        with self.assertRaisesRegex(ValueError,'技能未映射'):
            tr.commands_for(Plan(1,(),(Action(1,1,218,'请求'),None)),False)
        with self.assertRaises(ValueError):
            ladder.LadderGame(tr.g.spec)

    def test_alias(self):
        for raw,sid in [(437,90021),(1252,90037),(1554,90039),(1433,90040),(1657,90041),(1698,90042)]:
            self.assertEqual(alias(raw),sid)
            self.assertIsNotNone(ladder.pets.get_skill(sid))
        self.assertEqual(ladder.load('极丶先锋君主',skills=(alias(437),)).skills[0].name,'黑洞')

    def test_light_guard(self):
        f=ladder.load('光之雪莉',skills=(1097,1042))
        g=ladder.LadderGame([[f],[ladder.load('塞勒姆')]],seed=42)
        g.step_fast('m0','m0')
        self.assertGreater(g.info(0)[1]['local']['immune'],g.turn)

    def test_off_field_and_source_isolation(self):
        data=opening()
        t=data['teams']['rival']
        t['pets'].append(dict(team('圣灵草王')['pets'][0],slot=2))
        g=FullReplay(data,self.cat).g
        g.memory[1][1]['ziran_team_red']={'perm':True}
        trial=deepcopy(g)
        trial.disabled=(1,1)
        self.assertEqual(g.rng.getstate(),trial.rng.getstate())
        for game in (g,trial):
            game.step_fast('m3','m2')
        self.assertTrue(any(r[:5]==('防御',1,1,1,75) for r in g.modifiers_log))
        self.assertGreater(g.battle.teams[1].front.hp,trial.battle.teams[1].front.hp)
        self.assertIsNone(g.disabled)

    @skipUnless(Z.exists(),'需要配对七局')
    def test_real_hera_slot_and_aura(self):
        _,_,d,m,_=list(p.p11.inputs([Z]))[4]
        tr=FullReplay(m['opening'],self.cat)
        self.assertEqual(tr.slots[1],[1,2,3,4,5,6])
        f=tr.g.spec[1][2]
        self.assertEqual((f.name,f.types),('赫拉',('草',)))
        self.assertTrue(executable(f))
        trial=deepcopy(tr.g)
        trial._advance(['s1','s2'])
        self.assertEqual(trial.info(1)[0].name,'赫拉')
        tr.forward(next(p.plans(m['events'])))
        self.assertIn('ziran_team_red',tr.g.memory[1][0])
        tables=defaultdict(list)
        diag=p.SquadAudit({(12,18):[]})
        p.p11.audit(12,d,m,self.cat,p.p11.q.catalog(),tables,replay_type=FullReplay,diagnostics=diag)
        self.assertEqual(sum(r['回合']==18 for r in tables['十二格']),12)
        self.assertTrue(any(r['当时在场']==False and r['宠物']=='圣灵草王' for r in tables['队伍修正']))
        self.assertTrue(tables['同轮对照'])
