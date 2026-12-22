"""Batch 50: 反删按发动去重，原始面板顺序，替死与主动技分开。"""
import unittest
from types import SimpleNamespace
from dataclasses import replace

import ladder
from rules28 import ground
from replay_diff_audit import _panel_ev


def dragon_battle(field=None):
    king = ladder.load('圣裁战龙王', skills=(2940, 2941, 2942, 2939))
    foe = replace(ladder.load('凌羽圣翼王', skills=(2570,2571,2572,2573)), awake=False)
    g = ladder.LadderGame([[king],[foe]],seed=1)
    g.first = 0
    g.before = [0,0]
    if field:
        g.board = g.board.cast(ground(field, 5), 1)
    g.pp[0][0][:] = [1]*4
    g.pp[1][0][:] = [4]*4
    g.info(0)[1]['local'].update(shengnu_later_immune=g.turn, souls=3)
    g._active_cast = SimpleNamespace()
    return g


class Dragon(unittest.TestCase):
    def test_two_status_one_pp_exchange(self):
        g = dragon_battle()
        for status in ('中毒','诅咒'):
            self.assertEqual(g.apply_status(0,status,source=1), '免疫')
            self.assertIn(status,g.battle.teams[1].front.ticks)
        self.assertEqual(g.pp[0][0], [2]*4)
        self.assertEqual(g.pp[1][0], [3]*4)
        self.assertEqual(g.info(0)[1]['local']['souls'],3)

    def test_dragon_array_only_change(self):
        g = dragon_battle('龙阵')
        for status in ('束缚','恐惧'):
            g.apply_status(0,status,source=1)
        self.assertEqual(g.pp[1][0], [3,4,4,3])  # 行空驭气、重明万方都是变化技
        self.assertEqual(g.pp[0][0], [2]*4)

    def test_new_cast_in_same_turn(self):
        g = dragon_battle('铁壁')
        for _ in range(2):
            g._active_cast = SimpleNamespace()
            g.apply_status(0,'束缚',source=1)
            g.apply_status(0,'恐惧',source=1)
        self.assertEqual(g.pp[0][0], [3]*4)
        self.assertEqual(g.pp[1][0], [2]*4)

    def test_expired_or_late_or_self(self):
        for early, fresh, source in [(False,True,1),(True,False,1),(True,True,0)]:
            g = dragon_battle()
            g.first = 0 if early else 1
            if not fresh:
                g.info(0)[1]['local']['shengnu_later_immune'] = g.turn - 1
            g.apply_status(0,'诅咒',source=source)
            self.assertEqual(g.pp[0][0],[1]*4)
            self.assertEqual(g.pp[1][0],[4]*4)


class Panel(unittest.TestCase):
    def test_both_snapshot_sources(self):
        for tag in [dict(matched=True),dict(source='ownTeamSnapshot')]:
            self.assertEqual(_panel_ev(dict(**tag,efforts=[1,2,3,4,5,6])), (6,1,2,3,4,5))

    def test_native_panel_unchanged(self):
        self.assertEqual(_panel_ev(dict(efforts=[1,2,3,4,5,6])),(1,2,3,4,5,6))

    def test_effort_tiers_and_change(self):
        for ev,bonus in [(119,0),(120,1),(251,1),(252,2)]:
            values = _panel_ev(dict(matched=True,efforts=[0,0,138,0,ev,120]))
            p = ladder.load('艾克斯菲特', skills=(3919,3915,3916,3917),ev=values)
            g = ladder.LadderGame([[p],[ladder.load('厄影潘多拉')]],seed=1)
            self.assertEqual(g.final_priority(0,p.skills[0]),9+bonus)
            self.assertEqual(g.final_priority(0,p.skills[1]),15)

    def test_algorithm_outspeeds_charged_song(self):
        ev = _panel_ev(dict(source='ownTeamSnapshot',efforts=[0,0,138,0,252,120]))
        p = replace(ladder.load('艾克斯菲特',skills=(3916,3919,3917,3915),ev=ev),speed=328)
        q = replace(ladder.load('厄影潘多拉',skills=(3914,3913,3911,3910)),speed=348)
        g = ladder.LadderGame([[q],[p]],seed=1)
        g.memory[0][0]['mana'] = 2
        self.assertEqual((g.final_priority(0,q.skills[0]),g.final_priority(1,p.skills[1])),(10,11))
        g.step('m0','m1')
        self.assertEqual(g.first,1)
        self.assertEqual(g.memory[0][0]['mana'],1)


class Pandora(unittest.TestCase):
    def setup_cast(self):
        p = ladder.load('厄影潘多拉',skills=(3914,3913,3911,3910))
        g = ladder.LadderGame([[p,ladder.load('琴澜鸣鹤')],[ladder.load('砾尊狂狮')]],seed=1)
        g.before = [0,0]
        g.first = 1
        g.memory[0][1]['shadow'] = True
        return ladder.Cast(g,g.battle,0,p.skills[1],False,1)

    def test_bench_rescue_does_not_grant_attack(self):
        c = self.setup_cast()
        self.assertTrue(c.plugin.on_segment_rescue(c.g,0,c.p,c.m,[]))
        self.assertEqual(c.a.members[1].hp,0)
        self.assertEqual(c.u.stages.get('魔攻',0),1)
        self.assertEqual(c.m.get('mana',0),1)

    def test_dead_shadow_active_then_follow(self):
        c = self.setup_cast()
        c.a.members[1].hp = 0
        c.plugin.skill_3913(c)
        self.assertEqual(c.u.stages['魔攻'],1)
        self.assertEqual(c.m['mana'],1)
        self.assertEqual(c.l['huanyu_next_power'],40)
        c.follow = True
        c.plugin.skill_3913(c)
        self.assertEqual(c.u.stages['魔攻'],1)
        self.assertEqual(c.m['mana'],1)
