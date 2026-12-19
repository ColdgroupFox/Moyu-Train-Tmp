"""P11 输入隔离、结算时序与离线回归。"""
from copy import deepcopy
from pathlib import Path
from unittest import TestCase, skipUnless

import ladder
from replay_lineup import Replay, plans, Action, Plan
from replay_p11 import q, run, FREE, SYNC
from replay_state import compact
from segments import segment


def team(name,guard=41):
    f=ladder.load(name)
    pet=dict(id=f.pid,slot=1,hp=680,maxHp=680,panel=dict(panelAttack=410,panelMagic=300,
        panelDefense=310,panelMagicDefense=290,panelSpeed=301),
        skills=[dict(id=s.sid,pp=s.pp) for s in f.skills],
        equipment=[dict(mainAttr=6,mainValue=120,subAttr=7,subValue=65),
                   dict(mainAttr=1,mainValue=90,subAttr=7,subValue=60),
                   dict(mainAttr=4,mainValue=90,subAttr=7,subValue=60)],
        blood=dict(id=f.talent_id,level=1))
    return dict(active=1,pets=[pet],guardian=dict.fromkeys(('hp','attack','defense','magic','magicDefense'),guard))


def opening():
    return dict(teams=dict(self=team('塞勒姆',50),rival=team('巴哈姆特')))


class Inputs(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog=q.p.source.catalog()[0]

    def test_gear_guardian_once(self):
        tr=Replay(opening(),self.catalog)
        a,b=(tr.g.info(i)[0] for i in (0,1))
        self.assertEqual((a.hp,a.attack,a.magic,a.resist,a.speed,a.hit),(680,550,350,430,301,185))
        bare=ladder.load('巴哈姆特')
        self.assertEqual((b.speed,b.attack,b.resist),(bare.speed,bare.attack+131,bare.resist+131))
        self.assertEqual(tr.bounds()[1][0],p9_stat(self.catalog[b.pid]['md'])+131)

    def test_opening_skills_and_blood(self):
        data=opening()
        p=data['teams']['self']['pets'][0]
        p.update(skills=[dict(id=614,pp=3),dict(id=1581,pp=5)],blood=dict(id=119,level=1))
        data['teams']['rival']['pets'][0]['blood']=dict(id=0,level=0)
        g=Replay(data,self.catalog).g
        self.assertEqual(g.pp[0][0],[3,5])
        self.assertEqual(g.info(0)[0].talent_id,119)
        self.assertFalse(g.info(1)[0].awake)

    def test_no_result_feedback(self):
        data=opening()
        left,right=[t['pets'][0]['skills'][0]['id'] for t in data['teams'].values()]
        ev=[dict(kind='request',slot=1,skillType=1,skillId=left),
            dict(kind='ack',ppLeft=0),dict(kind='settlement',round=1,
            blocks=[dict(kind='action',actor=dict(side=s,slot=1),skillType=1,skillId=sid,
                        miss=0,critical=1,impacts=[dict(hpLeft=80)]) for s,sid in [('self',left),('rival',right)]])]
        changed=deepcopy(ev)
        changed[1]['ppLeft']=10
        changed[2]['blocks'].reverse()
        for b in changed[2]['blocks']:
            b.update(miss=1,critical=0,impacts=[dict(hpLeft=610)])
        p1,p2=next(plans(ev)),next(plans(changed))
        self.assertEqual(p1,p2)
        a,b=Replay(data,self.catalog),Replay(data,self.catalog)
        self.assertEqual(a.forward(p1),b.forward(p2))
        self.assertEqual(compact(a.g.observe()),compact(b.g.observe()))

    def test_replacement_cannot_kill(self):
        tr=Replay(opening(),self.catalog)
        with self.assertRaisesRegex(ValueError,'补位时机'):
            tr.forward(Plan(1,((1,1,2),),(None,None)))
        self.assertEqual(tr.g.battle.teams[1].front.hp,680)

    def test_missing_move_is_not_free_wait(self):
        tr=Replay(opening(),self.catalog)
        with self.assertRaisesRegex(ValueError,'缺指令'):
            tr.forward(Plan(1,(),(None,None)))
        self.assertEqual(tr.g.turn,0)

    def test_zero_pp_follow(self):
        data=opening()
        tr=Replay(data,self.catalog)
        tr.g.pp[1][0][0]=0
        tr.g.info(1)[1]['local']['follow']=[0]
        a=Action(1,1,tr.g.info(1)[0].skills[0].sid,'执行反推')
        self.assertEqual(tr.commands_for(Plan(1,(),(None,a)),False),['wait','wait'])

    def test_expiring_field_is_available_for_order_only(self):
        data=opening()
        tr=Replay(data,self.catalog)
        def front(side):
            p=data['teams'][side]['pets'][0]
            return dict(p,index=1,stages=[0]*8,buffs=[])
        view=dict(clientOwn=front('self'),clientRival=front('rival'),
                  clientField=dict(visible=True,name='冰雹天气',weatherLeft=6))
        tr.correct(2,view)
        self.assertEqual(tr.g.board.sides[0].left,5)
        self.assertEqual(tr.visible_field()[0],('冰雹',6))
        view['clientField']['weatherLeft']=1
        tr.correct(7,view)
        self.assertFalse(tr.g.board.sides[0].left)
        self.assertEqual(tr.g.order_board().sides[0].name,'冰雹')
        self.assertEqual(tr.visible_field()[0],('冰雹',1))
        view['clientField']['visible']=False
        tr.correct(8,view)
        self.assertEqual(tr.visible_field()[0],('',0))


def p9_stat(base):
    from mechanics import stat
    return stat(int(base),0,0,100,nature=90)


class Timing(TestCase):
    def test_shield_before_absorption(self):
        for n in (462,463):
            for power in (True,False):
                g=ladder.LadderGame([[ladder.load('塞勒姆')],[ladder.load('巴哈姆特')]],seed=42)
                g.battle.teams[1].front.shield=199
                r=segment(g,1,n,source=0,power=power,critical=power)
                self.assertEqual((r['output'],r['absorbed'],r['hp_loss']),(231,199,32))
                self.assertEqual(segment(g,1,60,source=0)['hp_loss'],60)

    def test_regen_after_payment(self):
        f=ladder.load('辉月土王',skills=(2035,2038,2036,2034))
        g=ladder.LadderGame([[f],[ladder.load('塞勒姆')]],seed=1)
        g.info(0)[1]['local'].update(didong_regen_left=2,didong_regen_slot=1)
        g.pp[0][0][0]=4
        events=g.step_fast('m0','m0')
        pay=next(e['detail'] for e in events if e['event']=='消耗PP' and e['side']==0)
        self.assertEqual((pay['before'],pay['remaining']),(4,3))
        self.assertEqual(g.info(0)[1]['local']['didong_regen_left'],1)


Z=Path(__file__).parent/'results/p81_1797238695144/paired-7.zip'


@skipUnless(Z.exists(),'需要配对七局')
class Archive(TestCase):
    def test_paired_archive(self):
        t,s=run([Z])
        self.assertEqual((s['局'],s['回合']),(7,340))
        self.assertEqual(len(t['回合']),680)
        self.assertEqual(len(t['阵容']),84)
        self.assertEqual(sum(s['严格'].values()),36)
        self.assertGreater(s[FREE]['完成'],0)
        self.assertGreater(s[SYNC]['完成'],s[FREE]['完成'])
        for r in t['逐局']:
            if r['轨道']==FREE and r['首次中断轮']:
                self.assertEqual(r['完成'],r['首次中断轮']-1)
