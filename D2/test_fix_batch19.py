"""Batch 19：已确认规则，独立于录像编号与随机结果。"""
from unittest import TestCase
from effects import Board, Move
from rules28 import ground, summon, end_board
import ladder
from replay_roster import metadata_skill


class FieldTiming(TestCase):
    def test_live_and_renewal(self):
        for present, same, other in [('迷宫','芬芳','冰雹'), ('阴雨','冰雹','乐园')]:
            active,old=end_board(Board().cast(ground(present,2)))
            self.assertFalse(summon(active,old,ground(other,4),True)[1])
            new,ok=summon(active,old,ground(same,6),True)
            self.assertTrue(ok)
            self.assertEqual(summon(new,old,ground(other,4),False),(new,False))
            self.assertEqual(end_board(new)[0].sides[0],ground(same,5))

    def test_expiry_both_actions(self):
        for previous, first, second in [('乐园','阴雨','暴晒'),('阴雨','乐园','芬芳'),('锁定','乐园','迷宫')]:
            live,old=end_board(Board().cast(ground(previous,1)))
            for leads in [True,False]:
                new,ok=summon(live,old,ground(first,4),leads)
                self.assertTrue(ok)
                blocked='冰雹' if first=='乐园' else '芬芳'
                self.assertFalse(summon(new,old,ground(blocked,6),False)[1])
                result,ok=summon(new,old,ground(second,6),False)
                self.assertTrue(ok)
                self.assertEqual(end_board(result)[0].sides[1],ground(second,5))

    def test_active_lock(self):
        active,old=end_board(Board().cast(ground('锁定',2)))
        for force in [True,False]:
            self.assertFalse(summon(active,old,ground('阴雨',6),True,force=force)[1])


def make(name,sid,opponent='塞勒姆',follow=False):
    p=ladder.load(name,skills=(sid,))
    g=ladder.LadderGame([[p],[ladder.load(opponent)]],seed=9)
    g.turn=1
    g.first=1
    return ladder.Cast(g,g.battle,0,p.skills[0],follow,1)


class Accuracy(TestCase):
    def test_per_move(self):
        for name,sid,all_hits in [
            ('琴澜鸣鹤',3496,True),('厄影潘多拉',3913,True),('碎镜冰龙王',90052,True),
            ('踏云蹦影',1870,True),('斗战胜佛',2134,True),('塞勒姆',3813,False),
            ('巴哈姆特',3268,False),('卡利俄珀',3351,False),('织魇帅帅',3667,False)]:
            for follow in (False,True):
                with self.subTest(sid=sid,follow=follow):
                    c=make(name,sid,follow=follow)
                    c.r['later']=c.turn
                    self.assertEqual(c.check(),not follow or all_hits)
        self.assertTrue(metadata_skill({'id':2125}).sure)

    def test_dodge_window(self):
        for target in ('自身','对方'):
            for sure in (True,False):
                info=Move(1,1).cast(target=target,sure=sure,dodge='必闪',observed=True)[1]
                self.assertEqual(info['hit'],target=='自身' or sure)
        self.assertTrue(Move(1,1).cast(target='自身',observed=True)[1]['hit'])

    def test_dawn(self):
        for sid in (2103,2106):
            for follow in (True,False):
                for source in ('dodge','later'):
                    c=make('破晓凯瑞尔',sid,follow=follow)
                    c.r[source]=c.turn
                    self.assertTrue(c.check())
                    self.assertFalse(c.out['check']['display_miss'])

    def test_source_miss_effects(self):
        for name in ('阿努拉尼','伊瑟拉'):
            for sid in (2103,2106):
                c=make('破晓凯瑞尔',sid,name,follow=sid==2103)
                c.r.update(later=c.turn,report_later_miss_turn=c.turn)
                self.assertFalse(c.check())
                self.assertTrue(c.out['check']['display_miss'])
                self.assertIn('效果',c.out['check']['guaranteed_parts'])
                c.r['report_later_miss_turn']-=1
                self.assertTrue(c.check())

    def test_dawn_vs_harp(self):
        g=ladder.LadderGame([[ladder.load('伊瑟拉',skills=(2599,))],
                             [ladder.load('破晓凯瑞尔',skills=(2106,))]],seed=6)
        g.pp[0][0][0]=5
        events=g.step_fast('m0','m0')
        d=next(e['detail'] for e in events if e['event']=='效果' and e['side']==1)
        self.assertTrue(d['check']['display_miss'])
        self.assertTrue(any(x['event']=='诅咒' for x in d['events']))
        self.assertIn('烧伤',g.battle.teams[0].front.ticks)

    def test_sword_comparison(self):
        for intent,energy in [(0,1),(1,1),(2,1)]:
            c=make('审判者霜刺',4005)
            c.l['jianyi']=intent
            c.n['jianqi']=energy
            c.u.hp=100
            c.g.board=Board().cast(ground('乐园',4))
            c.plugin.skill_4005(c)
            self.assertEqual(c.u.hp,160 if intent<=energy else 100)
            self.assertEqual('dodge' in c.l,intent<=energy)
            self.assertEqual(c.g.board.sides[0].name,'乐园' if intent<=energy else '')
