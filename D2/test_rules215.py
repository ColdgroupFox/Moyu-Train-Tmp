"""每个审阅编号均编译一次。其余断言只调用孤立规则和局部事件。"""
from unittest import TestCase
from unittest.mock import Mock
from types import SimpleNamespace as NS
from pathlib import Path
import re,json
import rules215 as f
from arena import Arena,defaults,build
from ladder import Cast
from operations import run_effects,notify_damage,notify
from catalog215 import SAMPLES
from conditions import matches
from configuration import validate_effects
from lifecycle import Healing,Mark
from mechanics import Action
from segments import segment
from rules28 import first_output
from extensions214 import cast_ground
from test_rules211 import context,apply

def sample(n):return next(r['effect'] for r in SAMPLES if r['num']==n)
def config(row):
    cfg=defaults()
    pet=cfg['teams'][0][0]
    if row['area']=='被动':pet['initial']['passives']=[row['effect']]
    else:pet['profiles'][1]['effects']=[row['effect']]
    return cfg

class Templates(TestCase):
    def test_ids(self):
        text=Path(__file__).with_name('D2.13-122项效果核查.md').read_text('utf-8-sig')
        self.assertEqual([int(v) for v in re.findall(r'(?m)^\|(\d+)\|[^\n]*?\|部分\|',text)],[r['num'] for r in SAMPLES])
        self.assertEqual(len(SAMPLES),59)

def make(row):
    def test(self):
        a=Arena(config(row))
        json.dumps(a.snapshot())
        if row['area']=='技能':self.assertIn(row['effect'],a.game.info(0)[0].skills[1].effects)
        else:self.assertEqual(a.game.info(0)[1]['passives'][0]['op'],row['effect']['op'])
    return test
for row in SAMPLES:setattr(Templates,'test_%03d'%row['num'],make(row))

def setup():
    cfg=defaults()
    for row in cfg['teams']:
        row[0].update(awake=False,entry_shield=0)
    g=Arena(cfg).game
    g.turn=1
    c=context()
    c.g=g
    c.b=g.battle
    c.v=c.b.teams[0].front
    c.r=g.info(0)[1]['local']
    return c

class Rules(TestCase):
    def test_innate(self):
        cfg=defaults()
        pid=Arena(cfg).game.spec[0][1].pid
        cfg['teams'][0][0]['initial']['innate']={str(pid):['睡眠']}
        t=Arena(cfg).game.battle.teams[0]
        self.assertIn('睡眠',t.members[1].immunity)
        self.assertNotIn('睡眠',t.front.immunity)

    def test_stages(self):
        c=context()
        c.v.stages.update(攻击=4,速度=-3)
        apply(c,dict(sample(4),target='对方'),dict(sample(6),target='对方'))
        self.assertEqual(c.v.stages,{'攻击':4})
        self.assertEqual(c.b.teams[0].members[1].stages,{'攻击':2})
        apply(c,dict(sample(7),target='对方'))
        self.assertEqual(c.v.change('速度',-2)['new'],0)
        f.tick(c.v)
        f.tick(c.v)
        f.tick(c.v)
        self.assertEqual(c.v.change('速度',-2)['new'],-2)

    def test_directions(self):
        for num,want in [(11,-2),(12,3),(13,1)]:
            c=context()
            apply(c,sample(num))
            self.assertEqual(c.v.adjust_delta('攻击',2),want)
            self.assertEqual(c.v.adjust_delta('攻击',-2),-2)
        c.v.stages['防御']=4
        apply(c,dict(sample(14),target='对方'))
        self.assertEqual(c.v.combat_stage('攻击'),5)
        self.assertNotIn('攻击',c.v.stages)

    def test_ground(self):
        for num,want in [(18,[0,7]),(19,[5,0])]:
            c=context()
            cast_ground(c.g,1,'阴雨',5,False,0)
            cast_ground(c.g,1,'乐园',5,False,1)
            apply(c,sample(22),sample(num))
            self.assertEqual([x.left for x in c.g.board.sides],want)

    def test_relation(self):
        c=setup()
        g=c.g
        user=c.b.teams[1].front
        f.attach(user,sample(32),'a')
        self.assertEqual(f.neutralize(user,c.v,2),2)
        self.assertEqual(f.neutralize(user,c.v,0.5),1)
        self.assertFalse(user.buffs)
        apply(c,sample(31))
        self.assertEqual(f.neutralize(user,c.v,2),1)
        apply(c,sample(28))
        self.assertTrue(c.v.has_buff('失去属性'))

    def test_order(self):
        c=context()
        s=NS(category='物理')
        p=c.v
        f.attach(p,sample(35),'a')
        for _ in range(2):self.assertEqual(f.priority(p,s,8),10)
        f.priority(p,NS(category='变化'),8,True)
        self.assertEqual(f.priority(p,s,8,True),10)
        self.assertEqual(f.priority(p,s,8),8)
        f.attach(p,sample(36),'b')
        self.assertEqual(f.priority(p,s,2),1)
        f.attach(p,sample(38),'c')
        self.assertEqual(f.speed(p,NS(speed=150)),50)
        for num,gap,force in [(39,1,1),(40,0,-1)]:
            f.attach(p,sample(num),'d')
            self.assertEqual(f.force_order(p,Action(8,1),Action(8+gap,1)).force,force)
            self.assertEqual(f.force_order(p,Action(8,1),Action(10,1)).force,0)

    def test_crit(self):
        c=setup()
        p=c.v
        q=c.b.teams[1].front
        f.attach(q,sample(47),'a')
        f.attach(p,sample(48),'b')
        p.stages['速度']=2
        self.assertEqual(f.crit_bonus(q,p,NS(speed=150)),20-10-6-4)
        c.b._exit(1)
        self.assertTrue(q.has_buff('暴伤提升'))

    def test_multiplier(self):
        c=context()
        p=c.v
        q=c.b.teams[1].front
        apply(c,sample(49),dict(sample(50),target='对方'),sample(57),dict(sample(58),target='自身'))
        self.assertEqual(first_output(1000,q,p,True),921)
        self.assertEqual(first_output(1000,q,p,False),1000)
        self.assertFalse(f.attach(p,dict(sample(50),priority=1),'b'))
        self.assertTrue(f.attach(p,dict(sample(50),amount=50),'b'))
        self.assertEqual(first_output(1000,q,p,True),576)

    def test_damage(self):
        c=context()
        apply(c,dict(sample(52),target='对方'),dict(sample(54),target='对方'))
        self.assertEqual(segment(c.g,0,80,power=True,extra=100)['hp_loss'],80)
        self.assertEqual(segment(c.g,0,999,power=True)['hp_loss'],370)
        self.assertEqual(c.v.hp,50)
        c=setup()
        c.v.shield=200
        prev=c.v.hp
        apply(c,sample(67))
        self.assertEqual((c.v.hp,c.v.shield),(prev-80,200))

    def test_power(self):
        c=context()
        apply(c,sample(63),dict(sample(64),amount=10,target='自身'))
        self.assertEqual(f.delta(c.b.teams[1].front,'威力提升','威力降低'),20)

    def test_heal(self):
        c=setup()
        t=c.b.teams[1]
        t.front.hp=100
        c.fixed_loss=36
        apply(c,sample(69),phase='后置')
        self.assertEqual(t.front.hp,118)
        t.members[1].hp=10
        apply(c,sample(70))
        self.assertEqual(t.members[1].hp,10+t.front.maximum//5)
        apply(c,dict(sample(69),basis='己方场下',member=1,dest_slot=2),phase='后置')
        self.assertGreaterEqual(t.members[1].hp,1)
        apply(c,sample(73),sample(74))
        t.front.hp=10
        self.assertEqual(Healing(reduction=90).apply(t.front,100),130)
        self.assertEqual(Healing(reduction=90).apply(t.front,100,source='场地'),130)

    def test_burst(self):
        c=setup()
        t=c.b.teams[1]
        t.members[1].hp=0
        t.front.hp=200
        t.front.shield=500
        apply(c,sample(54))
        apply(c,sample(71),phase='后置')
        self.assertFalse(t.members[1].hp)
        apply(c,sample(86),sample(71),phase='后置')
        self.assertEqual((t.front.hp,t.members[1].hp),(0,100))

    def test_pp(self):
        c=setup()
        g=c.g
        g.pp[0][0][1]=1
        g.pp[1][0][2]=0
        apply(c,dict(sample(82),target='对方'),sample(105))
        self.assertEqual(g.pp[1][0][2],0)
        g.change_pp(0,1,slots=[1])
        self.assertEqual(g.pp[0][0][1],2)
        c.v.buffs.clear()
        apply(c,sample(105))
        self.assertEqual(g.pp[1][0][2],2)
        g.pp[1][1]=[0]*4
        apply(c,sample(104))
        self.assertEqual(g.pp[1][1][1],g.spec[1][1].skills[1].pp//4)
        self.assertEqual(f.amount(g,1,dict(sample(97),energy_slot=2)),50)
        l=g.info(0)[1]['local']
        l.update(previous_selected=1,selected=2,last=3)
        for key,n in [('上回合',1),('本回合',2),('最近',3)]:self.assertEqual(f.select_slot(dict(selector=key),l),n)

    def test_execute(self):
        c=context()
        c.v.hp=50
        self.assertFalse(matches(c,1,0,sample(87)['if']))
        c.v.hp-=1
        self.assertTrue(matches(c,1,0,sample(87)['if']))
        c.g.pp[0][0][:2]=[0,0]
        self.assertFalse(matches(c,1,0,sample(85)['if']))
        c.v.ticks['中毒']=1
        self.assertTrue(matches(c,1,0,sample(85)['if']))

    def test_reaction(self):
        c=setup()
        u=c.b.teams[1].front
        before=u.hp
        c.r['reactions']=[sample(92),sample(107)]
        c.g.info(1)[1]['local']['last']=2
        c.g.pp[1][0][2]=3
        notify_damage(c,dict(output=100,hp_loss=55),True,False)
        self.assertEqual(u.hp,before-55)
        self.assertEqual(c.g.pp[1][0][2],3)
        notify(c,'受击结算')
        self.assertEqual(c.g.pp[1][0][2],1)

    def test_redirect(self):
        c=context()
        c.j=c.i
        apply(c,dict(op='强化',target='全场',key='速度'))
        self.assertNotIn('速度',c.v.stages)
        apply(c,dict(op='强化',target='全场',key='速度',redirect=False))
        self.assertEqual(c.v.stages['速度'],1)


    def test_protected_slot(self):
        c=setup()
        row=c.g.pp[1][0]
        row[1]=3
        c.g.change_pp(1,-2,slots=[1])
        self.assertEqual(row[1],3)
        c.g.change_pp(1,2,slots=[1])
        self.assertEqual(row[1],3)

    def test_entry_exit_death(self):
        cfg=defaults()
        cfg['teams'][0][0]['initial'].update(pp=[0,-1,-1,-1],passives=[sample(j) for j in [83,94,103,116,117]])
        cfg['teams'][1][1]['initial']['passives']=[dict(sample(94),when='敌方阵亡',key='敌方')]
        g=Arena(cfg).game
        b=g.battle
        self.assertTrue(g.immune(0,'睡眠'))
        self.assertEqual(b.stacks(0,'登场印'),1)
        b.teams[0].members[2].hp=0
        for _ in range(2):f.deaths(g,set(),Mock())
        self.assertEqual(b.stacks(0,'追思'),1)
        self.assertEqual(b.stacks(1,'敌方'),1)
        b.marks.append(Mark('原印',7,(0,0)))
        b.switch(0,1,rng=g.rng,engine=g)
        self.assertEqual(b.stacks(0,'余印'),7)
        self.assertEqual(b.stacks(0,'离场印'),1)

    def test_expel(self):
        c=setup()
        g=c.g
        ps=[t.front for t in c.b.teams]
        apply(c,dict(sample(90),member=2,immediate=True))
        f.flush_exits(g,ps,Mock())
        self.assertEqual(c.b.teams[1].active,2)
        self.assertIs(ps[1],c.b.teams[1].members[2])
        self.assertEqual(g.info(1)[1]['entries'],1)

    def test_form(self):
        c=setup()
        g=c.g
        p,m=g.info(1)
        apply(c,sample(95))
        self.assertEqual(g.info(1)[0].skills[1].power,120)
        apply(c,dict(op='切换形态',target='自身',key='常态'))
        self.assertEqual(g.info(1)[0],p)
        apply(c,sample(96))
        g.change_pp(1,-999,slots=[0])
        self.assertEqual(g.info(1)[0].skills[2].power,150)
        f.check_shape(g,1,0)
        f.check_shape(g,1,2)
        self.assertEqual(m['local']['form'],'狂暴')
        f.check_shape(g,1,3)
        self.assertEqual(g.info(1)[0],p)
        apply(c,sample(120))
        self.assertEqual(g.info(1)[0].skills[1].priority,12)
        for _ in range(3):f.tick(c.b.teams[1].front)
        self.assertEqual(g.info(1)[0],p)

    def test_dual(self):
        c=setup()
        self.assertIn('机械',c.b.teams[1].front.types)
        self.assertTrue(c.g.immune(1,'中毒'))
        c.b.teams[1].front.types=('水',)
        apply(c,sample(100))
        self.assertTrue(c.g.immune(1,'睡眠'))
        self.assertFalse(c.g.immune(1,'中毒'))
        self.assertEqual(c.b.teams[1].front.change('速度',-1)['new'],0)

    def test_actual(self):
        a=Arena()
        initial=a.observe()['actual'][0][0]
        p=a.game.battle.teams[0].front
        f.attach(p,sample(118),'a')
        f.attach(p,dict(sample(119),amount=20),'b')
        self.assertEqual(a.observe()['actual'][0][0],initial+30)
        self.assertEqual(f.stat(p,a.game.info(0)[0],'攻击'),initial+30)

    def test_first(self):
        g=Arena(config(SAMPLES[-1])).game
        def check(follow=False):
            c=Cast(g,g.battle,0,g.info(0)[0].skills[1],follow,1)
            f.first_use(c)
        check(True)
        self.assertEqual(g.battle.stacks(0,'初鸣'),0)
        check()
        check()
        self.assertEqual(g.battle.stacks(0,'初鸣'),1)
        g.enter(0,1,2)
        check()
        self.assertEqual(g.battle.stacks(0,'初鸣'),2)

    def test_bad(self):
        for x in [dict(sample(119),key='命中'),dict(sample(96),watch_slot=4),
                  dict(sample(4),cap_stage=7),dict(sample(120),patches={'4':{}}),
                  dict(sample(87),**{'if':{'foe_hp_lt':101}})]:
            with self.assertRaises(ValueError):validate_effects([x])


    def test_floor_saves_charge(self):
        c=context(charges=1,block_lethal=True)
        apply(c,dict(sample(54),target='对方'))
        segment(c.g,0,1000)
        self.assertEqual((c.v.hp,c.v.locks_left()),(50,1))

    def test_entry_clock(self):
        cfg=defaults()
        cfg['teams'][0][0]=build('泷景')
        cfg['teams'][0][0].update(awake=False)
        cfg['teams'][0][0]['initial'].update(pp=[0,-1,-1,-1],passives=[sample(103)])
        g=Arena(cfg).game
        self.assertEqual(g.turn,0)
        for turn in (1,2,3,4):
            g.turn=turn
            self.assertEqual(g.immune(0,'睡眠'),turn<=3)

    def test_ally_death_event_signature(self):
        cfg=defaults()
        cfg['teams'][1][0]['initial']['passives']=[dict(sample(94),when='敌方阵亡')]
        g=Arena(cfg).game
        events=[]
        def emit(event,side,**kw):events.append((event,side))
        g.battle.teams[0].front.hp=0
        f.deaths(g,{0},emit)
        self.assertFalse(events)
        g.battle.teams[0].members[1].hp=0
        f.deaths(g,set(),emit)
        self.assertEqual(events,[('附加效果',1)])

    def test_patch_effects(self):
        c=setup()
        x=dict(sample(95),patches={'1':{'effects':[sample(4)]}})
        apply(c,x)
        self.assertEqual(c.g.info(1)[0].skills[1].effects,[sample(4)])
        self.assertFalse(c.g.spec[1][0].skills[1].effects)


    def test_roles(self):
        c=context()
        p,q=[t.front for t in c.b.teams]
        f.attach(p,dict(sample(31),role='受方'),'a')
        self.assertEqual(f.neutralize(p,q,2),2)
        self.assertEqual(f.neutralize(q,p,2),1)
        f.attach(p,dict(sample(28),role='攻方'),'b')
        self.assertTrue(f.neutral(p,'攻方'))
        self.assertFalse(f.neutral(p,'受方'))

    def test_kill_bonus(self):
        g=Arena(config(next(r for r in SAMPLES if r['num']==47))).game
        for _ in range(2):g.action_hook(0,'击败',Mock())
        self.assertEqual(f.crit_bonus(*[t.front for t in g.battle.teams],g.info(1)[0]),40)

    def test_two_stacks(self):
        c=context()
        f.attach(c.v,dict(op='减伤',amount=20,duration=1,category='威力'),'a')
        f.attach(c.v,dict(op='减伤',amount=30,duration=2,category='威力'),'b')
        self.assertEqual(first_output(100,None,c.v,True),56)
        f.tick(c.v)
        self.assertEqual(first_output(100,None,c.v,True),70)
        f.tick(c.v)
        f.attach(c.v,dict(op='减伤',amount=20,duration=1,category='全部'),'c')
        f.attach(c.v,dict(op='减伤',amount=30,duration=2,category='全部'),'d')
        self.assertEqual(first_output(100,None,c.v,True),100)
        self.assertEqual(segment(c.g,0,100,power=True,source=1)['hp_loss'],56)
        f.tick(c.v)
        self.assertEqual(segment(c.g,0,100,power=True,source=1)['hp_loss'],70)

