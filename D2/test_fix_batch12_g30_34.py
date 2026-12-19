from unittest import TestCase
from types import SimpleNamespace as NS
import ladder
from replay_roster import FullReplay
from replay_p11 import update_bench, q
from test_replay_p11 import team,opening


class Batch12(TestCase):
    def test_first_ready_keeps_entry_once(self):
        data=opening()
        data['teams']['self']=team('安麦伦')
        data['teams']['self']['pets'][0]['blood']=dict(id=88,level=1)
        tr=FullReplay(data,q.p.source.catalog()[0])
        view=dict(clientField=dict(visible=False))
        for i,key in enumerate(('clientOwn','clientRival')):
            view[key]=dict(index=1,id=tr.g.info(i)[0].pid,maxHp=680,hp=680,skills=[],stages=[0]*8)
        tr.correct(1,view)
        u=tr.g.battle.teams[0].front
        self.assertEqual((u.stages['攻击'],u.stages['速度']),(1,1))
        self.assertEqual(view['clientOwn']['stages'],[0]*8)
        tr.correct(2,view)
        self.assertEqual(u.stages['攻击'],0)

    def test_single_event_two_field_slots(self):
        from extensions214 import cast_ground,clear_board
        g=ladder.LadderGame([[ladder.load('安麦伦',talent_id=88)],[ladder.load('塞勒姆')]],seed=8)
        cast_ground(g,0,'沃土',6,True)
        self.assertEqual(g.info(0)[1]['shajin'],1)
        cast_ground(g,0,'沃土',6,True)
        self.assertEqual(g.info(0)[1]['shajin'],1)
        clear_board(g,'无条件')
        self.assertEqual(g.info(0)[1]['shajin'],2)

    def test_cloud_first_turn_only(self):
        def turn(enemy):
            g=ladder.LadderGame([[ladder.load('破晓凯瑞尔')],[ladder.load('帽兜小玉')]],seed=1)
            g.step('m1',enemy)
            return next(x['detail']['check'] for x in g.history[-1]['events'] if x['event']=='效果' and x['side']==1)
        self.assertEqual(turn('m3')['reason'],'闪避后手')
        self.assertTrue(turn('m2')['hit'])

    def test_first_pp_full_does_not_redirect(self):
        f=ladder.load('圣湮伊莱娜',skills=(2433,2437,2435,2436))
        g=ladder.LadderGame([[f],[f]],seed=9)
        g.pp[0][0][1]-=1
        g.step('m3','m0')
        self.assertEqual(g.pp[0][0],[6,11,12,8])

    def test_observed_hp_last_known_only(self):
        t=NS(active=1,members=[NS(maximum=680,hp=580),NS(maximum=680,hp=555)])
        tr=NS(g=NS(battle=NS(teams=[t])),slots=[[1,2]])
        def apply(*items):
            update_bench(tr,dict(blocks=[dict(impacts=list(items))]))
        h=dict(side='self',slot=1,hpObserved=True,hpLeft=577)
        apply(h,dict(h,hpObserved=False,hpLeft=0),dict(h,slot=2))
        self.assertEqual([p.hp for p in t.members],[577,555])
        apply(h,dict(side='self',teamHp=[580,510]))
        self.assertEqual(t.members[0].hp,580)
