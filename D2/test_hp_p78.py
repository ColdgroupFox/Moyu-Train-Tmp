import os
from dataclasses import replace
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch

from audit import received, Subject
from hp_core import damage_share
from lifecycle import drain, reflect
from ladder import Cast
from protection_core import worksheet
from arena import defaults, compile_pet
from rules215 import apply, absorb
from segments import segment
from test_rules211 import context
from test_rules215 import setup
from replay_p78 import audit, compute


class HealthSettlement(TestCase):
    def test_legacy_events(self):
        from test_game import duel
        from game import Game
        g=duel(sure=True,fixed=10)
        g.step('m0','m0')
        record=g.record()
        del record['damage_trace']
        for e in record['turns'][0]['events']:
            if e['event']=='效果' and 'fixed' in e['detail']:
                d=e['detail']['fixed']
                for k in ('overkill','kept','payable','diverted','rescue_prevented'):
                    del d[k]
        self.assertEqual(Game.replay(record).observe(),g.observe())
        d['hp_loss']+=1
        with self.assertRaises(ValueError):
            Game.replay(record)

    def test_new_trace_validation(self):
        from test_game import duel
        from game import Game
        g=duel(sure=True,fixed=10)
        g.step('m0','m0')
        record=g.record()
        e=next(e for e in record['turns'][0]['events'] if e['event']=='效果')
        e['detail']['fixed']['overkill']=90
        with self.assertRaises(ValueError):
            Game.replay(record)

    def test_conservation(self):
        for hp in (1,35,100):
            for keep in (0,1):
                for shield in (0,30,200):
                    for n in (0,1,45,120,300):
                        p=Subject(100,hp,shield=shield,defence={'floor':10})
                        r=received(p,n,keep=keep,percent=80,block=5,cap=120)
                        self.assertEqual(r['limited'],sum(r[k] for k in
                            ('overkill','kept','diverted','rescue_prevented','prevented','hp_loss')))
                        self.assertEqual(r['hp_loss'],hp-p.hp)
                        self.assertEqual(r['after_block'],r['after_shield']+r['absorbed'])

    def test_rescue_vs_overkill(self):
        r=received(Subject(500,40),250,rescue=lambda:True)
        self.assertEqual((r['overkill'],r['rescue_prevented'],r['hp_loss']),(210,40,0))
        self.assertFalse(r['knocked_out'])

    def test_divert(self):
        for kw in [dict(transfer=Subject(500,35)),dict(convert=50)]:
            r=received(Subject(500,30),220,**kw)
            self.assertEqual((r['overkill'],r['diverted'],r['hp_loss']),(0,220,0))

    def test_split_display(self):
        c=context(cap=100)
        r=segment(c.g,0,150,power=True,extra=50,parts=3)
        self.assertEqual((r['fixed_loss'],r['power_loss'],r['hp_loss']),(50,50,100))
        self.assertTrue(r['mixed_estimate'])
        self.assertEqual(damage_share(r,'实扣',50),50)
        self.assertEqual(damage_share(r,'威力输出',50),75)
        self.assertEqual(damage_share(r,'固伤实扣',50),25)
        self.assertEqual(sum(segment(c.g,0,150)['hp_loss'] for _ in range(3)),300)

    def test_preview(self):
        cfg=defaults()['teams'][0][0]
        cfg['initial'].update(hp=80,shield=50,defence=dict(cap=100))
        r=worksheet(compile_pet(cfg)[0],cfg['initial'],dict(power=150,fixed=40,count=1))[0]
        self.assertEqual((r['absorbed'],r['excess'],r['overkill'],r['fixed_loss'],r['power_loss']),
                         (50,40,20,40,40))

    def test_drain_and_reflection(self):
        c=setup()
        p=c.b.teams[1].front
        p.hp=100
        c.output=120
        c.fixed_loss=15
        self.assertEqual(absorb(c,{},1,1,50),60)
        self.assertEqual(absorb(c,{'basis':'固伤实扣'},1,1,50),7)
        self.assertEqual(drain(p,120,50),60)
        p.shield=30
        self.assertEqual(reflect(p,120,50)['hp_loss'],30)
        c.incoming=dict(enemy=True,output=120,hp_loss=10,power_output=90,fixed_output=30)
        for basis,expected in [('实扣',5),('输出',60),('威力输出',45),('固伤输出',15)]:
            r=apply(c,dict(op='反甲',basis=basis),0,1,'test',50,0)
            self.assertEqual(r['hp_loss'],expected)
        c.indirect=True
        self.assertEqual(apply(c,dict(op='反甲'),0,1,'test',50,0),0)

    def cast(self,**kwargs):
        g=setup().g
        g.first=0
        s=replace(g.spec[0][0].skills[1],replace_script=True,power=100,target='对方',**kwargs)
        return Cast(g,g.battle,0,s,False,1)

    def test_miss(self):
        c=self.cast(sure=False,independent=())
        c.r['dodge']=c.turn
        with patch.object(c,'attack') as attack:
            c.run()
        self.assertFalse(c.out['check']['hit'])
        attack.assert_not_called()

    def test_critical_and_mixed(self):
        c=self.cast(force_crit=True,sure=True,extra=50)
        c.v.shield=5000
        out=c.run()
        self.assertTrue(out['critical'])
        self.assertEqual(out['calculation']['relation'],out['relation'])
        event=next(e for e in out['events'] if e['event']=='威力')
        self.assertEqual((event['fixed_output'],event['hp_loss']),(50,0))
        self.assertEqual(event['hp_after_recovery'],event['hp_before'])

    def test_no_state_leak(self):
        pre=dict(slot=(1,10),hp=90,maximum=100)
        own=dict(before=pre,after=dict(pre,hp=80))
        row=dict(round=1,sides=dict(clientOwn=own,clientRival=dict(before=pre,after=pre)))
        def hit(delta,left):
            return dict(side='self',slot=1,hpObserved=True,hits=1,hpDelta=delta,hpLeft=left)
        event=dict(round=1,blocks=[dict(block=0,kind='action',skillId=1,impacts=[hit(-10,70),hit(10,80)])])
        tables,stats=compute([(1,row,event)])
        self.assertEqual(stats['单步一致'],1)
        self.assertEqual(tables['末值'][0]['含异常'],90)

    @skipUnless(os.getenv('P75_REPLAYS'),'需要四场本地原录像')
    def test_local(self):
        tables,stats=audit(Path(os.environ['P75_REPLAYS']))
        self.assertEqual((stats['单步数'],stats['单步一致']),(586,583))
        self.assertEqual((stats['末值样本'],stats['仅动作一致'],stats['含异常一致']),(320,309,317))
        self.assertEqual([(r['局'],r['回合'],r['单步差额']) for r in tables['单步差异']],
                         [(4,20,-68),(4,45,200),(4,45,-63)])
