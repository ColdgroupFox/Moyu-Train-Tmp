"""选择性合并的回放边界和零层霜契。"""
import unittest
import replay_diff_audit as audit
from ladder import LadderGame, load
from pets import get_plugin


class MergeTests(unittest.TestCase):
    def setUp(self):
        self.ice = load('碎镜冰龙王')
        self.g = LadderGame([[self.ice, load('塞勒姆'), load('耀阳土王')], [load('弥迹辛西娅')]], seed=42)
        self.pid = {0: {p.pid:i for i,p in enumerate(self.g.spec[0])}, 1:{}}
        self.slots = {0: {1:self.ice.pid, 6:self.g.spec[0][2].pid}, 1:{}}

    def command(self, st, sid, nxt=None):
        ev={'blocks':[dict(kind='action',actor={'side':'self'},skillType=st,skillId=sid)]}
        return audit._extract_cmds(self.g,ev,{},self.pid,self.slots,nxt)[0]

    def test_real_target(self):
        self.assertEqual(self.command(2,6),'s2')
        self.assertEqual(self.command(2,None,{'clientOwn':{'id':self.slots[0][6],'index':6}}),'s2')
        self.assertIsNone(self.command(2,5))
        self.assertIsNone(self.command(2,1))

    def test_alias_cast_and_pp(self):
        self.assertEqual(self.command(1,3999),'m1')
        obs=audit._sync_own_pp(self.g,{'id':self.ice.pid,'skills':[{'id':3999,'pp':3}]},self.pid)
        self.assertEqual(obs[90052],3)
        self.assertEqual(self.g.pp[0][0][1],3)
        self.assertIsNone(self.command(1,2412))

    def test_zero_and_expire(self):
        pl=get_plugin(self.ice.name)
        t=self.g.battle.teams[1].front
        t.stages.update({'物攻':5,'魔防':-6})
        mem={'local':{'enter_sq':0,'bingshuang_yingpo':self.g.turn}}
        pl.on_foe_enter(self.g,0,1,0,self.ice,mem)
        self.assertEqual((t.stages['物攻'],t.stages['魔防']),(2,-2))
        pl.on_duration_expire(self.g,0,self.ice,mem,'bingshuang_yingpo',0,None)
        self.assertNotIn('stage_abs_cap',t.defence)
        pl.on_round_prepare(self.g,0,self.ice,mem)
        self.assertEqual(t.defence.get('stage_abs_cap'),2)
        pl.on_exit(self.g,0,0,self.ice,mem)
        self.assertNotIn('stage_abs_cap',t.defence)

    def test_paid_before_rival_switch(self):
        from replay_p83 import _before_rival_replacement
        ready=dict(clientOwn=dict(id=1,index=1,skills=[dict(id=10,pp=7)]))
        view=dict(phase='switch',clientOwn=dict(id=1,index=1,skills=[dict(id=10,pp=6)]),clientRival=dict(id=3))
        ack=dict(slot=1,skillSlot=1,ppLeft=6)
        new=_before_rival_replacement(ready,view,ack)
        self.assertEqual(new['clientOwn']['skills'][0]['pp'],7)
        self.assertIs(new['clientRival'],view['clientRival'])
        self.assertEqual(view['clientOwn']['skills'][0]['pp'],6)
        for bad in (None,dict(ack,ppLeft=5),dict(ack,slot=2),dict(ack,skillSlot=2)):
            self.assertIs(_before_rival_replacement(ready,view,bad),view)

    def test_medea_three_heals_after_payment(self):
        from dataclasses import replace
        for start, extra, left, target in [(3,False,2,1),(2,False,1,2),(1,False,0,2),(3,True,1,2)]:
            with self.subTest(start=start,extra=extra):
                g=LadderGame([[load('美狄亚'),load('塞勒姆'),load('耀阳土王'),load('琴澜鸣鹤')],
                              [replace(load('厄影潘多拉'),awake=False)]],seed=31)
                g.pp[0][0][1]=start
                if extra:
                    g.info(0)[1]['local']['pressure']=[(3,'水')]
                for i,(maximum,hp) in enumerate(((500,250),(700,40),(200,0)),1):
                    mate=g.battle.teams[0].members[i]
                    mate.maximum,mate.hp=maximum,hp
                    g.pp[0][i]=[0]*len(g.pp[0][i])
                g.step('m1','m3')
                m=g.battle.teams[0].members
                self.assertEqual(g.pp[0][0][1],left)
                self.assertGreater(m[target].hp, {1:250,2:40}[target])
                self.assertEqual(m[3-target].hp, {1:250,2:40}[3-target])
                self.assertGreater(sum(g.pp[0][target]),0)
                self.assertEqual(sum(g.pp[0][3-target]),0)
                self.assertEqual(m[3].hp,0)
