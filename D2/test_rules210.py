"""D2.10 独立规则回归。只调用局部函数，不生成对战或行动序列。"""
from unittest import TestCase
from unittest.mock import Mock,patch
from types import SimpleNamespace as NS
from test_rules29 import unit
from mechanics import Action,order
from effects import Accuracy,Board,Move
from rules28 import ground,project
from replay import resolve_tie
from phases import Phases,sustain
from ladder import Cast
from operations import run_effects,notify_damage
from segments import segment
from timing import pressure_cast,pressure_expire,pressures
from lifecycle import Mark

class Corrections(TestCase):
    def test_A1(self):
        a=Action(8,150)
        f=project(Board().cast(ground('梦境',1)))
        self.assertEqual(order(a,a,environment='梦境'),(None,'同速待核'))
        for r in (0,1):
            rng=Mock()
            rng.randrange.return_value=r
            self.assertEqual(resolve_tie(rng,f),1-r)
            rng.randrange.assert_called_once_with(2)
        self.assertEqual(order(a,Action(8,151),environment='梦境')[0],0)

    def test_A2(self):
        for target in ('对方','自身','全场'):
            for sure in (True,False):
                hit=Move(1,1).cast(target=target,accuracy=Accuracy(extrapolate=True),
                                  sure=sure,dodge='闪避后手',later=True)[1]['hit']
                self.assertEqual(hit,sure)
                hit_turn=Move(1,1).cast(target=target,accuracy=Accuracy(extrapolate=True),
                                        sure=sure,dodge='必闪',later=True)[1]['hit']
                self.assertEqual(hit_turn,target!='对方' or sure)
        self.assertTrue(Move(1,1,blind=2).cast(target='全场',accuracy=Accuracy(extrapolate=True),dodge='必闪')[1]['hit'])

    def test_A3(self):
        p,t,g=unit()
        x=dict(op='闪避后手',amount=3,target='自身')
        c=NS(g=g,b=g.battle,i=0,j=1,k=0,key=42,s=NS(effects=[x]),log=Mock())
        run_effects(c,'命中')
        local=g.info(0)[1]['local']
        self.assertEqual(local['later'],g.turn+2)
        self.assertNotIn('dragon_reset',local)
        c.r,c.turn,c.first,c.s.targets_enemy=local,g.turn,False,True
        c.u,c.v=p,g.battle.teams[1].front
        c.u.change('攻击',1)
        c.v.change('速度',1)
        Cast.dragon_reaction(c,True)
        self.assertTrue(c.u.stages and c.v.stages)
        local['dragon_reset']=g.turn
        Cast.dragon_reaction(c,False)
        self.assertTrue(c.u.stages and c.v.stages)
        Cast.dragon_reaction(c,True)
        self.assertFalse(c.u.stages or c.v.stages)

    def test_A4(self):
        p,t,g=unit(chain_target=1,fixed_percent=50)
        g.battle.teams[1].front.defence={'out_percent':50}
        g.recoveries=[]
        g.recover=Mock()
        g.common_field=lambda:'风林火山'
        c=NS(g=g,i=1,j=0,u=g.battle.teams[1].front,v=p,s=NS(element='水',bypass=True),
             r={},log=Mock(),first=True)
        p.shield=10
        Cast.strike(c,80,environment=True)
        self.assertEqual((p.hp,p.shield,t.members[1].hp),(470,0,200))
        g.recover.assert_called_once_with(False,0)

    def test_A5(self):
        for pair in (1,[0,1],[1,1],[1,0]):
            p,t,g=unit(chain_target=pair)
            g.battle.teams[1].members.append(type(p)(100,1))
            t.members[1].hp=1
            g.recover=Mock()
            g.recoveries=[]
            c=NS(g=g,i=1,j=0,v=p,log=Mock())
            result=segment(g,0,80,source=1)
            with patch('operations.notify') as spy:
                notify_damage(c,result,False,False)
            events=[(call.args[0].j,call.args[1]) for call in spy.call_args_list]
            if pair==[1,0]:
                self.assertEqual(events.count((1,'固伤受击')),1)
                self.assertNotIn('chain',result['chain'])
            else:
                owner=0 if pair==1 else pair[0]
                self.assertEqual([j for j,k in events if k=='受到波及'],[owner])
                self.assertEqual(result['chain']['losses'],{1:0})

    def test_A6(self):
        for side in (0,1):
            peers=[{},{}]
            target=[0,0]
            peers[0]['pressure']=[(1,'龙'),(3,'火')]
            pressure_cast(peers[side],0,target,2,6,3,'',False,peers=peers)
            pressure_cast(peers[1-side],1,target,2,1,3,'水',False,peers=peers)
            def rows():return [x for l in peers for x in pressures(l,target,'水')]
            self.assertEqual(rows(),[(3,False)])
            self.assertEqual(peers[0]['pressure'],[(1,'龙')])
            self.assertEqual(Move(5,5).choose(rows()).pp,4)
            pressure_expire(peers[1-side],1,3)
            self.assertEqual(rows(),[])
            self.assertEqual(peers[side]['pressure_tasks']['0']['ends'],[8])

    def test_A7(self):
        p,t,g=unit()
        m=g.info(0)[1]
        m['blind']={'1':3}
        for key in ('immune','rain'):sustain(m['local'],key,2,1,1)
        emit=Mock()
        g.before=[0,0]
        Phases.tick_slot(g,0,1,emit)
        Phases.silent_follow(g,0,1,emit)
        self.assertEqual(m['blind'],{'1':2})
        self.assertEqual(m['local']['follows'],[1])

    def test_A8(self):
        for power,extra,hidden,expected in [(0,40,False,False),(100,40,False,True),(0,0,True,True)]:
            p,t,g=unit()
            p.shield=200
            r=segment(g,0,power,source=1,power=True,extra=extra)
            r['hidden']=hidden
            with patch('operations.notify') as spy:
                notify_damage(NS(v=p),r,True,False)
            events=[call.args[1] for call in spy.call_args_list]
            self.assertEqual('威力受击' in events,expected)
            self.assertNotIn('实扣',events)

    def test_A9(self):
        p,t,g=unit()
        p.change('暴击',1,source='3912')
        p.change('暴击',mode='reset',source='3912')
        self.assertEqual(p.critical,1)
        p.change('暴击',mode='reset',rule='怒气中烧',own=True)
        self.assertEqual(p.critical,0)

    def test_A10(self):
        p,t,g=unit()
        b=g.battle
        b.confined=[2,2]
        b.restricted=[1,1]
        b.marks=[Mark(str(i),1,(i,None),((i,0),)) for i in range(2)]
        for i in (0,1):
            b.teams[i].front.hp=0
            b.on_ko(i)
        self.assertEqual(b.confined,[0,0])
        self.assertEqual(len(b.marks),2)
        b._exit(1)
        self.assertEqual([m.name for m in b.marks],['0'])
        self.assertEqual(b.restricted,[0,1])
        b._exit(0)
        self.assertFalse(b.marks)

