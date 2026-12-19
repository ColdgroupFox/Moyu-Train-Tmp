import unittest
from unittest.mock import patch
import ladder
from test_pet_medea import _game
from test_replay_p11 import opening, team
from replay_roster import FullReplay, can_attempt
from replay_p13 import p11


class Review(unittest.TestCase):
    def test_common_replay_only(self):
        cat,_=p11.q.p.source.catalog()
        for raw,sid in [(614,614),(1581,1581),(437,90021)]:
            data=opening()
            t=data['teams']['self']=team('爱丽赛亚')
            t['pets'][0]['skills']=[dict(id=raw,pp=3)]
            tr=FullReplay(data,cat)
            f=tr.g.spec[0][0]
            self.assertEqual([a.sid for a in f.skills],[sid])
            self.assertTrue(can_attempt(f,sid))
            self.assertFalse(can_attempt(f,218))
            with self.assertRaises(ValueError):
                ladder.LadderGame(tr.g.spec)

    def test_equal_pp_before_cycle(self):
        g=_game(['谟玛乌图'],['塞勒姆'])
        g.pp[0][0][0]=2
        pl=ladder.pets.get_plugin('谟玛乌图')
        original=pl.on_attack_scale
        seen=[]
        def observe(c):
            before=c.scale
            original(c)
            seen.append((c.own[:2],before,c.scale))
        with patch.object(pl,'on_attack_scale',observe):
            g.step('m1','m0')
        self.assertEqual(seen[0][0],[2,2])
        self.assertEqual(seen[0][2],seen[0][1]*150//100)
        self.assertEqual(g.pp[0][0][:2],[3,2])

    def test_full_hp_shield_and_reduction(self):
        for down in (0,50,100):
            g=_game(['赫斯提亚','塞勒姆'],['塞勒姆'])
            g.battle.teams[0].front.modify('test','减疗','全部',down,1)
            g.step('m0','m0')
            front=g.battle.teams[0].front
            self.assertEqual(front.shield,(front.maximum*20//100)*(100-down)//100//2)

    def test_frost_window(self):
        for delay in (1,2):
            g=_game(['审判者霜刺'],['塞勒姆'])
            pl=ladder.pets.get_plugin('审判者霜刺')
            pet,m=g.info(0)
            m['local']['first_skill_slot']=1
            g.battle.teams[1].front.hp=0
            pl.on_foe_exit(g,0,1,0,pet,m)
            g.battle.teams[1].front.hp=300
            g.turn+=delay-1
            g.step('m0','m0')
            self.assertEqual(g.info(0)[1]['local']['first_skill_slot'],0 if delay==1 else 1)

    def test_mozhang_only_once(self):
        g=_game(['乾坤武圣'],['塞勒姆','赫斯提亚'])
        g.step('m0','s1')
        self.assertTrue(g.memory[1][0]['mozhang'])
        g.step('m0','s0')
        self.assertEqual(g.battle.teams[1].front.stages['防御'],-1)

    def test_salem_existing_melody(self):
        for melody,expected in [(4,0),(5,1)]:
            g=_game([ladder.load('塞勒姆',talent_id='宣叙调')],['赫斯提亚'])
            g.info(0)[1]['melody']=melody
            pl=ladder.pets.get_plugin('塞勒姆')
            original=pl.skill_3810
            seen=[]
            def observe(c):
                seen.append(c.m.get('songs',0))
                original(c)
            with patch.object(pl,'skill_3810',observe):
                g.step('m0','m0')
            self.assertEqual(seen,[expected])
            self.assertEqual(g.info(0)[1]['songs'],1)
