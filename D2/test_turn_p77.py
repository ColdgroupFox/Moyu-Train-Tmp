"""P7.7 仅用合成效果和已有三费配置检查行动边界。"""
from random import Random
import os
from pathlib import Path
from unittest import skipUnless
from unittest import TestCase
from unittest.mock import patch

from arena import Arena, ManualGame
from audit import Subject, Fields
from lifecycle import Battle, Team
from mechanics import Action
from replay import review_round
from turn_core import action_plan


def pair():
    return Battle(tuple(Team([Subject(100,100) for _ in range(3)]) for _ in range(2)))


ORDER = (Action(12,100),Action(8,90))


class Interruptions(TestCase):
    @skipUnless(os.getenv('P75_REPLAYS'),'需要四场原始录像')
    def test_evidence(self):
        from replay_p77 import audit
        tables,stats=audit(Path(os.environ['P75_REPLAYS']))
        self.assertEqual(stats['分类'],{'有同技动作':145,'同位精力归零':9,'对方类型4且终局':1,'同位硬控记录':1})
        blocked=[r for r in tables['缺少同技动作'] if r['分类']=='同位硬控记录']
        self.assertEqual((blocked[0]['硬控记录'],blocked[0]['原位类型5']),('冰冻',2))

    def test_invalid_switch_is_local(self):
        for reason in ('指定替补不可用','限换'):
            b=pair()
            def invalidate(world):
                if reason=='限换':
                    world.restricted[1]=2
                else:
                    world.teams[1].members[1].lose(100)
            after,_,events=b.play(ORDER,Fields(),rng=Random(7),passive=(None,'换宠'),
                switch_targets=(None,1),on_switch=lambda *_:self.fail('不得改抽另一只'),
                effects={(0,0,'效果'):invalidate,(1,2,'效果'):lambda w:w.teams[0].front.lose(7)},
                followups=((),(2,)))
            self.assertEqual(after.teams[1].active,0)
            self.assertEqual(after.teams[0].front.hp,93)
            self.assertEqual([e['reason'] for e in events if e['event']=='主动取消'],[reason])
            if reason=='指定替补不可用':
                self.assertEqual(after.teams[1].bench(),[2])

    def test_control_after_payment(self):
        paid=[]
        def freeze(ps):
            ps[1].ticks['冰冻']=0
        _,_,events=review_round([Subject(100,100),Subject(100,100)],ORDER,Fields(),
            on_select=paid.append,observations={(1,'冰冻','解除',0):dict(roll=99)},
            effects={(0,0,'效果'):freeze,(1,0,'效果'):lambda _:self.fail()})
        self.assertEqual(paid,[0,1])
        self.assertIn('冰冻',[e.get('reason') for e in events if e['event']=='主动取消'])

    def test_double_ko_during_cleanup(self):
        other=Subject(100,1)
        other.ticks={'中毒':0}
        _,_,events=review_round([Subject(100,100),other],ORDER,Fields(),
            effects={(0,0,'效果'):lambda ps:ps[0].lose(100)})
        self.assertEqual(events[-1]['reason'],'双方阵亡')
        self.assertEqual(events[-1]['replace_sides'],[0,1])

    def test_expulsion_blocks_paid_action_and_follow(self):
        paid=[]
        b,_,events=pair().play(ORDER,Fields(),rng=Random(1),on_select=paid.append,
            followups=((),(3,)),effects={(0,0,'效果'):lambda w:w.expel(0,1,2),
            (1,0,'效果'):lambda _:self.fail(),(1,3,'效果'):lambda _:self.fail()})
        self.assertEqual(paid,[0,1])
        self.assertEqual(b.teams[1].active,2)
        self.assertIn('驱逐压制',[e['event'] for e in events])

    def test_simultaneous_replacement(self):
        a=Arena()
        for t in a.game.battle.teams:
            t.front.hp=0
        first,second=a.pending()
        enter=ManualGame.enter
        def eliminate_target(g,i,old,turn):
            enter(g,i,old,turn)
            if i==first:
                g.battle.teams[second].members[1].hp=0
        with patch.object(ManualGame,'enter',eliminate_target):
            a.step('s1','s1')
        self.assertEqual(a.pending(),[second])
        self.assertEqual(a.legal(second),['s2'])
        self.assertEqual(a.steps[-1]['events'][-1]['event'],'补位取消')
        cmds=['wait','wait']
        cmds[second]='s2'
        a.step(*cmds)
        self.assertEqual(a.game.turn,0)
        self.assertFalse(a.pending())
        a.seek(0)
        self.assertEqual(a.pending(),[first,second])

    def test_new_paralysis(self):
        target=Subject(100,100)
        target.ticks={'麻醉':0}
        ps,_,events=review_round([Subject(100,100),target],ORDER,Fields(),
            observations={(1,'麻醉','禁行',0):dict(roll=30)})
        self.assertEqual(ps[1].stages,{'速度':-1})
        self.assertEqual([e['side'] for e in events if e['event']=='出招'],[0,1])
        self.assertTrue(any(e.get('phase')=='禁行' and e.get('kind')=='麻醉' for e in events))

    def test_new_confusion(self):
        actor=Subject(100,100)
        actor.ticks={'混乱':0}
        _,_,events=review_round([actor,Subject(100,100)],ORDER,Fields(),
            observations={(0,'混乱','解除',0):dict(roll=99)},
            effects={(0,0,'效果'):lambda ps:ps[1].lose(10),(0,0,'改向效果'):lambda _:self.fail()})
        self.assertEqual(events[-1]['hp'],[100,90])

    def test_merge_slot_tasks(self):
        self.assertEqual(action_plan([4,2],timers=[1,2,2]),[(0,'主动'),(1,'计时'),(2,'带出'),(4,'带出')])
        self.assertEqual(action_plan([2],kind='换宠',switched=True,timers=[1]),[])
        self.assertEqual(action_plan([2],kind='药剂',timers=[1]),[(1,'计时'),(2,'带出')])

    def test_trigger_order(self):
        seen=[]
        keys=[(0,0,'效果'),(0,0,'主动附加'),(0,0,'行动后'),(0,1,'效果'),(0,1,'行动后'),(0,4,'效果')]
        effects={k:lambda _,key=k:seen.append(key) for k in keys}
        effects[0,1,'主动附加']=lambda _:self.fail()
        review_round([Subject(100,100),Subject(100,100)],ORDER,Fields(),
                     followups=((4,1),()),effects=effects)
        self.assertEqual(seen,keys)
