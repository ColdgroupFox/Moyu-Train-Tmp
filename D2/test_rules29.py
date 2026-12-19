"""D2.11 的独立规则断言。不提交指令、生成回合或回放。"""
import json
from random import Random
from types import SimpleNamespace
from unittest import TestCase
from pathlib import Path
from unittest.mock import Mock
from arena import Arena,defaults,build,compile_pet,PETS
from audit import Subject,Fields,compare
from mechanics import Action
from effects import Board
from lifecycle import Team,Battle,Healing,Mark
from replay import Entry
from rules28 import ground,project,end_board,take,delta_display
from configuration import validate_effects,defence
from segments import segment
from operations import notify_damage,run_effects
from timing import (ordering_board,natural_clear,entry_status,selection_plan,reflect_window,
                    release_gaze,new_death,settle_combo,combo_sure,pressure_cast,
                    pressure_slots,pressure_expire,pressures)

def unit(**defense):
    p=Subject(500,500,defence=defence(defense))
    team=Team([p,Subject(200,200)])
    b=Battle((team,Team([Subject(500,500)])))
    mem=[{'local':{}},{'local':{}}]
    g=SimpleNamespace(battle=b,info=lambda i:(SimpleNamespace(awake=False,types=(),name=''),mem[i]),
                      turn=2,hurt=[0,0],first=0)
    return p,team,g

class Timing(TestCase):
    def test_expiring_order(self):
        live,expired=end_board(Board().cast(ground('梦境',1)))
        actors=[Subject(10,10),Subject(10,10)]
        order=project(ordering_board(live,expired))
        self.assertEqual(compare((Action(11,1),Action(8,100)),actors,order)[0],1)
        self.assertEqual(project(natural_clear(live,expired,1,False)),Fields())

    def test_partial_expiry(self):
        live,expired=end_board(Board().cast(ground('龙阵',1)))
        board=natural_clear(live,expired,1,True)
        self.assertEqual((board.local(0),board.local(1)),('龙阵',''))
        self.assertFalse(project(board).environment.name)

    def test_new_death(self):
        ps=[Subject(5,0),Subject(10,5)]
        self.assertFalse(new_death((False,True),ps))
        ps[1].lose(5)
        self.assertTrue(new_death((False,True),ps))

    def test_replacement(self):
        p=Subject(10,8,ticks={'睡眠':1})
        t=Team([p],entry=Entry(mask_first=True,sleeping=True),free_switch=True)
        Fields().add_status(p,'恐惧')
        self.assertEqual(entry_status(t),Entry(mask_first=True))
        Fields().add_status(p,'睡眠')
        t.entry=Entry(mask_first=True,sleeping=False)
        self.assertFalse(entry_status(t).sleeping)
        t.entry=Entry(mask_first=True,sleeping=True)
        self.assertTrue(entry_status(t).sleeping)

    def test_late_bounce(self):
        l={}
        self.assertFalse(reflect_window(l,1,1,0,2,3))
        self.assertFalse(l)
        self.assertTrue(reflect_window(l,0,0,0,2,3))
        self.assertEqual(l['bounce'],4)

    def test_control_plan(self):
        teams=[Team([Subject(10,10,ticks={k:1})]) for k in ('麻醉','迷惑')]
        stream=Random(1)
        before=stream.getstate()
        plan=selection_plan(teams,stream)
        self.assertEqual(before,stream.getstate())
        self.assertEqual(plan,selection_plan(teams,stream,commit=True))
        self.assertNotEqual(before,stream.getstate())
        self.assertEqual([x['result'] for x in plan],[True,False])

    def test_mask_initial_only(self):
        cfg=defaults()
        cfg['seed']=1
        cfg['teams'][0][0]['initial'].update(ticks={'麻醉':1},induce=[2,3])
        a=Arena(cfg)
        before=a.game.rng.getstate()
        self.assertEqual(a.legal(0),['wait'])
        self.assertEqual(a.observe()['legal'][0],['wait'])
        self.assertEqual(before,a.game.rng.getstate())
        self.assertEqual(a.game.turn,0)

    def test_gaze(self):
        m={'blind':{'0':1,'2':2}}
        release_gaze(m,{'induce':[2,2],'gaze':'2'})
        self.assertEqual(m['blind'],{'0':1})
        release_gaze(m,{'gaze':'0'})
        self.assertEqual(m['blind'],{'0':1})

    def test_pressure_overlap(self):
        local={}
        for turn in (1,2,3,5,6):
            pressure_cast(local,2,[1,0],turn,3,3,'水',True)
        self.assertEqual(local['pressure_tasks']['2']['ends'],[8,9])
        self.assertFalse(pressure_slots(local,7,None))
        self.assertEqual(pressures(local,[1,0],'火'),[(3,True)])
        self.assertEqual(pressure_slots(local,8,None),{3})
        self.assertFalse(pressure_slots(local,8,2))
        self.assertTrue(pressure_expire(local,2,8))
        self.assertFalse(pressures(local,[1,0],'火'))

    def test_pressure_early_release(self):
        local={}
        for turn in (1,2,3):pressure_cast(local,2,[1,0],turn,3,3,'',True)
        self.assertFalse(pressure_expire(local,2,4))
        self.assertTrue(pressure_expire(local,2,5))

class Combinations(TestCase):
    def test_first_miss(self):
        for mode in range(1,9):
            l={}
            settle_combo(l,1,2,mode,False,False)
            self.assertEqual(len(l['follow']),0 if mode in (1,3,8) else 3 if mode==5 else 2)
            self.assertEqual(combo_sure(mode,False,False),mode==6)

    def test_later_hit_policy(self):
        for mode in range(1,9):
            self.assertEqual(combo_sure(mode,True,True),mode in (3,4,6,7))
        self.assertFalse(combo_sure(4,True,False))
        for mode in (1,2,4,5,8):
            l={}
            settle_combo(l,3,2,mode,False,True)
            settle_combo(l,3,2,mode,True,False)
            self.assertEqual(len(l['follow']),2 if mode in (1,5) else 1)
            settle_combo(l,3,2,mode,True,True)
            self.assertEqual(len(l['follow']),1 if mode in (1,5) else 0)

    def test_restart_uses_current_slot(self):
        l={'follow':[0,2,2]}
        settle_combo(l,2,2,8,False,False)
        self.assertEqual(l['follow'],[0])

    def test_eight_clears(self):
        types=['无条件','双方有场地','非双指定或双锁','一致且非指定非锁',
               '非双锁','均非锁定','同类非锁定','己方非指定']
        for a,b,expected in [('阴雨','阴雨','11001110'),('阴雨','暴晒','11101110'),
                             ('锁定','锁定','11000001'),('锁定','阴雨','11101001'),
                             ('暴晒','暴晒','11111111'),('阴雨','','10101100')]:
            board=Board((ground(a,1),ground(b,int(bool(b)))))
            actual=''.join('1' if board.clear(k,exclude=['阴雨']) is not board else '0' for k in types)
            self.assertEqual(actual,expected,(a,b))
        mixed=Board((ground('阴雨',1),ground('暴晒',1)))
        self.assertEqual(mixed.clear('己方非指定',actor=1,exclude=['阴雨']),Board())

    def test_reflected_clear_uses_local(self):
        board=Board((ground('阴雨',1),ground('迷宫',1)))
        self.assertIs(board.clear('非双指定或双锁',0,exclude=['阴雨']),board)
        self.assertEqual(board.clear('同类非锁定',1),Board((board.sides[0],ground())))

    def test_preset_metadata(self):
        import pets
        self.assertEqual(sum(s.attack_type==1 and s.targets_enemy for n in pets.DEFAULT_ROSTER for s in PETS[n].skills),3)
        for target in ('自身','对方','全场'):
            b=build('泷景')
            b['profiles'][0]=dict(target=target,repeats=2,combo=4)
            self.assertEqual(compile_pet(b)[0].skills[0].target,target)

class Outputs(TestCase):
    def test_environment(self):
        p,t,g=unit(fixed_percent=50)
        self.assertEqual(segment(g,0,80)['hp_loss'],40)
        self.assertEqual(segment(g,0,50)['hp_loss'],25)
        self.assertEqual(p.hp,435)

    def test_mixed(self):
        p,t,g=unit(fixed_percent=50)
        self.assertEqual(segment(g,0,100,power=True,extra=40,source=1)['hp_loss'],120)
        self.assertEqual(take(t,100,power=True,extra=40)['hp_loss'],120)

    def test_merge_before_shield(self):
        p,t,g=unit(fixed_percent=50,block=30,cap=60)
        p.shield=25
        r=segment(g,0,100,power=True,extra=40,source=1)
        self.assertEqual((r['after_block'],r['after_shield'],r['hp_loss'],r['capped']),(90,65,60,True))

    def test_display(self):
        self.assertEqual(delta_display(-40000),[25536])
        self.assertEqual(delta_display(40000),[-25536])
        self.assertEqual(delta_display(-100,3),[-34]*3)

    def test_reversal(self):
        p,t,g=unit(charges=1,reversal_lock=True,hp=100)
        self.assertEqual(Healing(reversed=True).apply(p,500),-500)
        self.assertEqual((p.hp,p.locks_left()),(0,1))
        result=segment(g,0,40)
        self.assertTrue(result['restored_to_one'])
        self.assertEqual(result['display'],[1])
        self.assertEqual((p.hp,p.locks_left()),(1,0))

    def test_chain(self):
        p,t,g=unit(chain_target=1,splash_reduction=50)
        result=segment(g,0,80,source=1)
        self.assertTrue(result['chain']['splash'])
        self.assertEqual(t.members[1].hp,190)
        self.assertNotIn('chain',segment(g,0,80))

    def test_chain_front(self):
        p,t,g=unit(chain_target=[1,0])
        g.battle.teams[1].front.defence=dict(fixed_percent=50,chain_target=[0,0])
        g.recover=Mock()
        result=segment(g,0,80,source=1)
        self.assertEqual(result['chain']['hp_loss'],10)
        self.assertNotIn('chain',result['chain'])

    def test_shared(self):
        cfg=defaults()
        cfg['teams'][0]=[build('泷景'),build('泷景')]
        for b in cfg['teams'][0]:b['initial']['defence']=dict(charges=1,share_charges=True,hp=50)
        a=Arena(cfg)
        p,q=a.game.battle.teams[0].members
        p.lose(p.hp)
        self.assertEqual(q.locks_left(),0)
        self.assertEqual(a.game.turn,0)

    def test_mark(self):
        p,t,g=unit()
        p.pid=10
        t.members[1].pid=20
        b=g.battle
        b.marks.append(Mark('印',2,(0,None),pid=10))
        self.assertEqual(b.stacks(0,'印'),2)
        t.active=1
        self.assertEqual(b.consume(0,'印',1),0)
        t.front.pid=10
        self.assertEqual(b.consume(0,'印',1),1)

    def test_temporary_caps(self):
        p,t,g=unit(cap=180)
        x=dict(op='限伤',amount=150,target='自身',duration=1)
        validate_effects([x])
        c=SimpleNamespace(g=g,b=g.battle,i=0,j=1,k=0,key=42,s=SimpleNamespace(effects=[x]),log=Mock())
        run_effects(c,'命中')
        self.assertEqual(segment(g,0,250)['hp_loss'],150)
        c.key=43
        x.update(amount=160,duration=2)
        run_effects(c,'命中')
        self.assertEqual(segment(g,0,250)['hp_loss'],150)
        g.turn+=1
        self.assertEqual(segment(g,0,250)['hp_loss'],160)
        g.turn+=1
        p.hp=500
        self.assertEqual(segment(g,0,250)['hp_loss'],180)

    def test_mid_hit(self):
        p,t,g=unit()
        g.change_pp=Mock()
        g.board=Board().cast(ground('龙阵',3))
        g.expired=Board()
        r=g.info(0)[1]['local']
        r['reactions']=[dict(when='限伤',op='PP',amount=-1,once=True,all_slots=True),
              dict(when='限伤',op='清场',key='己方非指定',exclude=['暴晒','阴雨','芬芳'],once=True)]
        validate_effects(r['reactions'])
        c=SimpleNamespace(g=g,b=g.battle,r=r,i=1,j=0,k=2,key=99,log=Mock(),v=p)
        x=dict(op='限伤',amount=150,target='自身')
        run_effects(SimpleNamespace(g=g,b=g.battle,i=0,j=1,k=0,key=42,s=SimpleNamespace(effects=[x]),log=Mock()),'命中')
        notify_damage(c,segment(g,0,100),False,False)
        g.change_pp.assert_not_called()
        for _ in range(2):notify_damage(c,segment(g,0,200),False,False)
        self.assertEqual(p.hp,100)
        self.assertEqual(g.board,Board())
        g.change_pp.assert_called_once_with(1,-1,slots=None)

    def test_special_locks(self):
        p,t,g=unit()
        p.stages['攻击']=2
        p.holy_locks=['攻击','防御']
        self.assertEqual(p.change('防御',-1,rule='克敌制衡')['new'],-1)
        p.locks=['攻击','魔攻']
        self.assertEqual(p.change('攻击',mode='reset',rule='云隐')['new'],2)
        p.locks.remove('攻击')
        p.immune_down=True
        self.assertEqual(p.change('攻击',mode='reset',rule='云隐')['new'],2)
        p.immune_down=False
        self.assertEqual(p.change('攻击',mode='reset',rule='金秋路霸')['new'],0)
        self.assertEqual(p.change('魔攻',1,rule='荒海降临')['new'],1)
        self.assertEqual(p.change('魔攻',mode='invert',rule='寂灭封印')['new'],-1)
        self.assertEqual(p.change('魔攻',mode='reset',rule='轻雷霁光')['new'],0)

    def test_crit_exceptions(self):
        p,t,g=unit()
        for rule in ('纯白','白之雾','雪吟','圣光祝福','缠绕之根'):
            p.critical=2
            self.assertEqual(p.change('暴击',mode='reset',rule=rule,own=True)['new'],2)
            self.assertEqual(p.change('暴击',mode='reset',rule=rule)['new'],0)
        p.critical=1
        self.assertEqual(p.change('暴击',mode='reset',rule='怒气中烧',own=True)['new'],0)

    def test_revive_pid(self):
        p,t,g=unit()
        t.members.extend([Subject(20,0,pid=7),Subject(20,0,pid=7)])
        t.members[1].hp=0
        x=dict(op='复活',amount=15,pid=7,target='自身')
        validate_effects([x])
        run_effects(SimpleNamespace(g=g,b=g.battle,i=0,j=1,k=0,key=42,s=SimpleNamespace(effects=[x]),log=Mock()),'命中')
        self.assertEqual([a.hp for a in t.members],[500,0,15,0])

    def test_preserve_deep(self):
        p,t,g=unit()
        p.deep_sleep=True
        p.ticks={'睡眠':1}
        x=dict(op='净化',key='睡眠',target='自身',preserve_deep=True)
        c=SimpleNamespace(g=g,b=g.battle,i=0,j=1,k=0,key=1,s=SimpleNamespace(effects=[x]),log=Mock())
        run_effects(c,'命中')
        self.assertIn('睡眠',p.ticks)
        x['preserve_deep']=False
        run_effects(c,'命中')
        self.assertFalse(p.ticks or p.deep_sleep)

    def test_no_program_launch(self):
        from workbench import Workbench
        data=Workbench(Path(__file__).with_name('__no_session29__')).call('init',None)
        self.assertEqual(data['version'],'D2.26')
        self.assertEqual(len(data['patterns']),9)
        self.assertEqual(data['current']['state']['turn'],0)
        json.dumps(data)

