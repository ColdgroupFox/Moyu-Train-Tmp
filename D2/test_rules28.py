"""只检查公式、数据结构和初始配置。没有对战、回放或 UI 操作。"""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from fractions import Fraction as F
from audit import Subject,Fields,compare
from arena import defaults,compile_pet,Arena,ACTIONS
from configuration import defence,validate_rules,validate_effects
from effects import Board,Accuracy,Move
from lifecycle import Team,Battle,Mark
from mechanics import Action
from phases import sustain,tick_durations,pending_slots,restart_follow,consume_blind
from rules28 import (WEATHER,ENV,CHART,GODS,ground,summon,end_board,project,
                    relation,field_damage,critical,thaw,take,first_output,display,recover_pet)

class RuleUnits(unittest.TestCase):
    def test_order(self):
        self.assertEqual(compare([Action(8,999),Action(11,1)],[Subject(1,1),Subject(1,1)],Fields())[0],1)

    def test_elements(self):
        for element in set(CHART)|GODS:
            for t in set(CHART)|GODS:
                x=relation(element,[t])
                self.assertIn(x,[F(1,2),1,2])
                y=relation(element,[t],reverse=True)
                self.assertEqual(x,y if element in GODS or t in GODS else F(1,y))
        self.assertEqual(relation('火',['草','虫']),3)
        self.assertEqual(relation('火',['草','水']),1)
        self.assertEqual(relation('火',['草','虫'],reverse=True),F(1,3))
        self.assertEqual(relation('神水',['火','石']),2)
        self.assertEqual(relation('神草',['神水']),2)
        self.assertEqual(relation('火',['神草']),1)

    def test_fields(self):
        for field in WEATHER+ENV+['锁定']:
            g=ground(field,1)
            a=Board().cast(g)
            self.assertEqual(project(a).weather.name or project(a).environment.name,field)
            empty,previous=end_board(a)
            self.assertEqual(empty,Board())
            self.assertEqual(previous,a)

    def test_cross_kind(self):
        b=Board().cast(ground('龙阵',1))
        rain=ground('阴雨',6)
        self.assertIs(b.cast(rain),b)
        empty,old=end_board(b)
        self.assertEqual(old.local(0),'龙阵')
        self.assertTrue(summon(empty,old,rain,True)[1])
        self.assertTrue(summon(empty,old,rain,False)[1])
        self.assertTrue(summon(empty,old,ground('化境',3),True)[1])

    def test_asymmetric(self):
        for f in WEATHER+ENV:
            b=Board().cast(ground(f,6),0)
            self.assertEqual(project(b),Fields())
            self.assertEqual(b.local(1),'')
            self.assertEqual(bool(b.local(0)),f in ('圣光','迷雾','龙阵','瘴气','风林火山'))

    def test_field_output(self):
        a=Subject(20,20,('翼','毒'))
        b=Subject(20,20,('石','虫'),ticks={'剧毒':1})
        for f,n in {'暴晒':60,'阴雨':140,'迷宫':50,'瘴气':130,'疾风':100}.items():
            self.assertEqual(field_damage(100,f,'水',a,b,first=True),n)
        self.assertEqual(field_damage(101,'陨石','光',a,b,physical=True),50)
        self.assertEqual(field_damage(101,'迷宫','光',a,b),51)
        self.assertEqual(field_damage(101,'疾风','光',a,a,first=True),101)
        r=take(Team([Subject(200,200)]),100,power=True,gale=True)
        self.assertEqual((r['output'],r['hp_loss']),(100,115))

    def test_boundaries(self):
        self.assertEqual(Accuracy(185,185).probability(),1)
        self.assertEqual(Accuracy(0,0,0,1,120).probability(),F(9,10))
        self.assertEqual(Accuracy(0,0,-1,0,100,True).probability(),F(2,3))
        self.assertFalse(Move(1,1).cast(invalid=True,sure=True)[1]['hit'])
        self.assertFalse(Move(1,1,blind=1).cast(perfect=True)[1]['hit'])
        self.assertTrue(Move(1,1).cast(perfect=True)[1]['hit'])

    def test_immunity(self):
        for key,t in [('剧毒','机械'),('中毒','毒'),('烧伤','神火'),('寄生','神草'),('冰冻','冰')]:
            self.assertEqual(Fields().add_status(Subject(1,1,(t,)),key),'免疫')

    def test_wake(self):
        p=Subject(2,2,ticks={'睡眠':2})
        self.assertFalse(thaw(p,SimpleNamespace(types=('光',),name='')))
        p.deep_sleep=True
        self.assertFalse(thaw(p,SimpleNamespace(types=('水',),name='')))
        p.deep_sleep=False
        self.assertEqual(thaw(p,SimpleNamespace(types=('水','光'),name='')),['睡眠'])

    def test_critical(self):
        p=Subject(1,1)
        p.change('暴击',2,source='a')
        p.change('暴击',mode='reset',source='b')
        self.assertEqual((p.stages,p.critical),({},2))
        self.assertEqual(critical(50,p.critical,Mock()),(100,True))
        self.assertEqual(critical(50,2,Mock(),force=True,immune=True),(100,True))
        p.change('暴击',mode='reset',source='a')
        self.assertEqual(p.critical,2)
        p.change('暴击',mode='reset',rule='白之雾')
        self.assertEqual(p.critical,0)

    def test_exit(self):
        p=Subject(10,10,ticks={'诅咒':2,'麻醉':3},deep_sleep=True)
        b=Battle((Team([p]),Team([Subject(1,1)])))
        b._exit(0)
        self.assertEqual(p.ticks,{'麻醉':3})
        self.assertFalse(p.deep_sleep)

    def test_duration(self):
        l={}
        sustain(l,'rain',2,2,1)
        self.assertFalse(tick_durations(l,2,1))
        self.assertFalse(tick_durations(l,0,2))
        self.assertFalse(tick_durations(l,2,3))
        self.assertEqual(tick_durations(l,2,4),['rain'])
        self.assertNotIn('rain',l)

    def test_mark(self):
        b=Battle((Team([Subject(10,10)]),Team([Subject(1,1)])))
        b.marks=[Mark('甲',5,(0,None),((1,0),),2,(1,0))]
        self.assertEqual(b.consume(0,'甲',3),3)
        b.tick_marks((0,0))
        self.assertEqual(b.marks[0].remaining,2)
        b._exit(1)
        self.assertEqual(b.stacks(0,'甲'),0)

    def test_chain(self):
        a=Subject(200,100,defence=defence(dict(out_percent=150)))
        p=Subject(200,100,shield=10,defence=defence(dict(power_percent=50,power_block=5,block=20,cap=30)))
        n=first_output(100,a,p,True)
        self.assertEqual(n,70)
        r=take(Team([p]),n,power=True,extra=10)
        self.assertEqual((r['output'],r['absorbed'],r['hp_loss']),(80,10,30))
        self.assertEqual(display(100,3),[34]*3)
        self.assertEqual(display(65535),[-1])

    def test_conversion(self):
        p=Subject(200,100,shield=20,defence=defence(dict(convert_percent=50,block=10,cap=40)))
        r=take(Team([p]),100,enemy=True)
        self.assertEqual((r['hp_loss'],p.hp,p.shield),(0,120,0))

    def test_transfer(self):
        p=Subject(100,10,shield=30,defence=defence(dict(transfer=1,cap=40)))
        t=Team([p,Subject(200,200)])
        self.assertEqual(take(t,100)['transferred'],40)
        self.assertEqual((p.hp,t.members[1].hp),(10,160))

    def test_pending(self):
        for mode,left,count in [('持续',1,1),('单次',0,1),('排队',1,2)]:
            p=Subject(200,10,defence=defence(dict(charges=2,mode=mode,hp=30,pp=50)))
            p.lose(15)
            p.lose(15)
            self.assertEqual((p.hp,len(p.pending)),(left,count))
            values=[8]
            self.assertFalse(recover_pet(p,values,False,p.heal))
            if left:
                self.assertEqual(len(recover_pet(p,values,True,p.heal)),count)
                self.assertEqual((p.hp,values),(1+30*count,[8//(2**count)]))

    def test_reject(self):
        self.assertRaises(ValueError,validate_rules,dict(crit=101))
        self.assertRaises(ValueError,validate_effects,[dict(op='未知')])
        self.assertRaises(ValueError,validate_rules,dict(field='龙阵',rounds=0))

    def test_schedule(self):
        local={'follow':[3,1,3]}
        self.assertEqual(pending_slots(local,1),[3])
        self.assertEqual(local['follow'],[3,1,3])
        restart_follow(local,3,1)
        self.assertEqual(local['follow'],[1,3])
        self.assertEqual(pending_slots(local,None),[1,3])

    def test_blind(self):
        m={'blind':{'2':3},'local':{'follow':[2]}}
        self.assertEqual(consume_blind(m,2),3)
        m['local']={}
        self.assertEqual(consume_blind(m,2),2)
        self.assertEqual(consume_blind(m,1),0)

    def test_profiles(self):
        b=defaults()['teams'][0][0]
        b['profiles'][1]=dict(automatic=True,repeats=2,effects=[
            dict(op='诱导',amount=3),dict(op='限换',amount=4),
            dict(op='下只异常',key='冰冻'),dict(op='反弹',target='自身'),
            dict(op='标记',key='甲',duration=2,scope='队伍',exit='来源')])
        move=compile_pet(b)[0].skills[1]
        self.assertTrue(move.pierce)
        self.assertFalse(move.inducible)
        self.assertEqual(move.repeats,2)

    def test_spec(self):
        cfg=defaults()
        b=cfg['teams'][0][0]
        pet,_=compile_pet(b)
        b['slots']=[1,2,3,0]
        b['ev'][3]=252
        b['gear'][0].update(enabled=False,name='永恒时光',sub='命中')
        other,_=compile_pet(b)
        self.assertEqual(other.skills[-1].sid,pet.skills[0].sid)
        self.assertEqual((other.magic-pet.magic,other.hit),(63,0))

    def test_initial_config_only(self):
        cfg=defaults()
        cfg['rules'].update(field='铁壁',rounds=3,escape=True,potions=[dict(count=1,pp=2,hp=50)])
        cfg['teams'][0][0]['initial'].update(blind=[1,2,3,4],hp=12,sealed=[2],critical=1)
        a=Arena(cfg)
        self.assertEqual(a.cursor,0)
        state=json.loads(json.dumps(a.observe()))
        self.assertEqual(state['turn'],0)
        self.assertEqual(state['memory'][0][0]['blind']['1'],2)
        self.assertNotIn('m2',state['legal'][0])
        self.assertIn('p0',state['legal'][0])
        self.assertEqual(len(state['mask'][0]),len(ACTIONS))
        self.assertEqual(state['actual'][1][-1],state['spec'][1][0]['speed']/2)
        view=a.policy(0)
        self.assertNotIn('memory',view['opponent'])
        self.assertNotIn('seed',view)
        self.assertEqual(view['own']['team']['members'][0]['hp'],12)

