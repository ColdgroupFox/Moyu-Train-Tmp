"""P6.5 独立效果、局部事件与配置。禁止整回合和回放。"""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import Mock
from arena import Arena,defaults,compile_pet
from configuration import validate_effects
from operations import notify_damage,indirect_context
from test_rules211 import apply
from test_rules215 import setup,sample
from rules215 import check_shape,flush_exits,deaths,broadcast
from special_core import worksheet
from turn_core import replacement_options

class Special(TestCase):
    def test_limited_conversion(self):
        c=setup()
        apply(c,dict(op='标记',target='自身',key='甲',amount=5,stack_limit=4),
                dict(op='标记',target='自身',key='乙',amount=2))
        x=dict(op='转换印记',key='甲',into='乙',stack_limit=3,scope='同编号',exit='目标')
        apply(c,x,x)
        self.assertEqual([c.b.stacks(1,k) for k in '甲乙'],[3,3])
        self.assertEqual(c.b.marks[-1].pid,c.b.teams[1].front.pid)
        c.b._exit(1)
        self.assertEqual(c.b.stacks(1,'乙'),2)

    def test_mark_expiry(self):
        c=setup()
        apply(c,dict(op='标记',target='自身',key='甲',amount=3),
                dict(op='转换印记',key='甲',into='乙',amount=2,duration=1))
        c.b.tick_marks((1,0),0)
        self.assertEqual(c.b.stacks(1,'乙'),2)
        c.b.tick_marks((1,0),1)
        self.assertEqual([c.b.stacks(1,k) for k in '甲乙'],[1,0])

    def test_loaded_marks(self):
        cfg=defaults()
        row=cfg['teams'][0]
        row[2]=deepcopy(row[0])
        row[0]['initial']['marks']=[dict(key='私'),dict(key='公',scope='队伍'),dict(key='同',scope='同编号')]
        a=Arena(cfg)
        b=a.game.battle
        self.assertEqual(len(a.policy(0)['own']['marks']),3)
        self.assertFalse(a.policy(1)['own']['marks'])
        b.switch(0,1,rng=a.game.rng)
        self.assertEqual([b.stacks(0,k) for k in '私公同'],[0,1,0])
        b.switch(0,2,rng=a.game.rng)
        self.assertEqual([b.stacks(0,k) for k in '私公同'],[0,1,1])

    def test_delayed_member(self):
        c=setup()
        apply(c,dict(sample(90),member=2))
        self.assertFalse(c.g.pending_exits)
        self.assertEqual(c.b.teams[1].active,0)
        self.assertIsNone(c.b.suppressed)
        events=c.b.finish_expels([],c.g.rng,c.g)
        self.assertEqual(events[0]['slot'],2)
        self.assertEqual(c.b.teams[1].active,2)

    def test_immune_self(self):
        c=setup()
        c.b.teams[1].immune=True
        for immediate in (True,False):
            apply(c,dict(sample(90),member=2,immediate=immediate))
            self.assertFalse(c.g.pending_exits)
            c.b.finish_expels([],c.g.rng,c.g)
            self.assertEqual(c.b.teams[1].active,0)

    def test_guard_clock(self):
        c=setup()
        t=c.b.teams[1]
        apply(c,dict(op='免驱',duration=2))
        t.tick_guard()
        self.assertTrue(t.immune)
        c.b.expel(0,1)
        c.b.finish_expels([],c.g.rng,c.g)
        self.assertEqual(t.active,0)
        t.tick_guard()
        self.assertFalse(t.immune)
        t.expel_guard(True)
        t.expel_guard(True,1)
        t.tick_guard()
        self.assertTrue(t.immune)

    def test_recheck(self):
        c=setup()
        t=c.b.teams[0]
        t.immune=True
        c.b.expel(1,0,2)
        self.assertIsNone(c.b.suppressed)
        t.immune=False
        c.b.finish_expels([],c.g.rng,c.g)
        self.assertEqual(t.active,2)

    def test_stale_target(self):
        c=setup()
        c.b.expel(1,0,2)
        c.b.switch(0,1,rng=c.g.rng)
        c.b.finish_expels([],c.g.rng,c.g)
        self.assertEqual(c.b.teams[0].active,1)

    def test_member_lost(self):
        c=setup()
        c.b.expel(1,0,1)
        c.b.teams[0].members[1].hp=0
        c.b.finish_expels([],c.g.rng,c.g)
        self.assertEqual(c.b.teams[0].active,0)

    def test_forced_ko(self):
        for member,options in [(2,['s2']),(None,['wait'])]:
            c=setup()
            c.v.ticks['恐惧']=1
            c.b.expel(1,0,member)
            c.v.hp=0
            t=c.b.teams[0]
            c.b.finish_expels([0],c.g.rng,c.g)
            self.assertEqual(replacement_options(t,0,[0],0),options)
            self.assertIn(c.b.switch(0,None,rng=c.g.rng),[1,2])
            self.assertFalse(t.entry.mask_first or t.expelled_ko)

    def test_immune_ko(self):
        c=setup()
        c.b.teams[0].immune=True
        c.b.expel(1,0)
        c.v.hp=0
        c.b.finish_expels([0],c.g.rng,c.g)
        self.assertFalse(c.b.teams[0].expelled_ko)

    def test_immediate_ko(self):
        c=setup()
        apply(c,dict(op='驱逐',immediate=True,member=2))
        c.v.hp=0
        flush_exits(c.g,[t.front for t in c.b.teams],Mock())
        c.b.finish_expels([0],c.g.rng,c.g)
        self.assertEqual(c.b.teams[0].forced_slot,2)

    def test_rage_cycle(self):
        c=setup()
        apply(c,sample(96))
        pp=c.g.pp[1][0]
        for _ in range(2):
            c.g.change_pp(1,-999,slots=[0])
            local=c.g.info(1)[1]['local']
            self.assertEqual(local['form'],'狂暴')
            check_shape(c.g,1,0)
            check_shape(c.g,1,1)
            self.assertEqual(pp[0],0)
            check_shape(c.g,1,2)
            self.assertEqual((pp[0],local['form']),(1,'常态'))

    def test_bounce_pass(self):
        c=setup()
        c.j=c.i
        apply(c,dict(op='禁锢',amount=2),dict(op='限换',amount=3),dict(op='标记',key='返'))
        self.assertEqual((c.b.confined,c.b.restricted),([2,0],[3,0]))
        self.assertEqual(c.b.stacks(1,'返'),1)

    def test_counter_source(self):
        c=setup()
        p=c.b.teams[1].front
        before=p.hp
        c.r['reactions']=[sample(92)]
        r=dict(output=100,hp_loss=50,enemy=False)
        notify_damage(c,r,False,False)
        notify_damage(indirect_context(c.g,0,Mock()),dict(r,enemy=True),False,False)
        self.assertEqual(p.hp,before)
        notify_damage(c,dict(r,enemy=True),False,False)
        self.assertEqual(p.hp,before-50)

    def test_revived_bench_death(self):
        c=setup()
        member=c.b.teams[1].members[1]
        member.hp=0
        c.g.alive_before.discard((1,1))
        c.g.info(1)[1]['passives']=[dict(sample(94),_sid='passive',_index=0,_slot=None)]
        apply(c,dict(op='复活',member=1,amount=30,target='自身'))
        self.assertEqual(member.hp,30)
        member.hp=0
        for _ in range(2):deaths(c.g,set(),Mock())
        self.assertEqual(c.b.stacks(1,'追思'),1)

    def test_death_not_live_exit(self):
        cfg=defaults()
        cfg['teams'][0][0]['initial']['passives']=[sample(117),dict(sample(94),when='亡语')]
        g=Arena(cfg).game
        g.battle.teams[0].front.hp=0
        deaths(g,set(),Mock())
        g.battle.switch(0,1,rng=g.rng,engine=g)
        self.assertEqual(g.battle.stacks(0,'追思'),1)
        self.assertEqual(g.battle.stacks(0,'离场印'),0)

    def test_induce_eligibility(self):
        b=defaults()['teams'][0][0]
        b['profiles'][1]=dict(effects=[dict(op='诱导')],inducible=True)
        self.assertFalse(compile_pet(b)[0].skills[1].inducible)

    def test_preview(self):
        b=defaults()['teams'][0][0]
        old=deepcopy(b)
        report=worksheet(compile_pet(b)[0],b['initial'],dict(later=True,reflect=True,member=2,bench=[1,2]))
        self.assertEqual(report['choice'],'换入第 3 格')
        self.assertEqual(report['rows'][1][-2:],['自身','对方'])
        self.assertEqual(old,b)

    def test_invalid(self):
        for x in [dict(op='标记',key='甲',stack_limit=0),dict(op='转换印记',key='甲',into='甲'),
                  dict(op='转换印记',key='甲',into='乙',scope='全部'),dict(op='切换形态',key='狂暴',revert_pp=1)]:
            with self.assertRaises(ValueError):validate_effects([x])
