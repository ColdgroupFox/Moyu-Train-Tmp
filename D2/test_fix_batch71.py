"""Batch 71 专项回归测试：云举瑶鹿、巴哈姆特、赑瑞玄龟 + 击杀类巡检宠掉血异常与致死来源核查。"""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

from unittest.mock import patch
import ladder
from pets.common_skills import skill_1369, skill_1429


def _spec(item, **kw):
    return ladder.load(item, **kw) if isinstance(item, str) else item


def _game(left, right, *, seed=19):
    return ladder.LadderGame([[_spec(x) for x in left], [_spec(x) for x in right]], seed=seed)


def _make_cast(name, sid, *, foe='寂夜魔王', target_side=1, awake=True, talent_id=None, seed=19):
    kw = {}
    if talent_id is not None:
        kw['talent_id'] = talent_id
    p0 = replace(ladder.load(name, **kw), awake=awake)
    p1 = replace(ladder.load(foe), awake=False)
    g = _game([p0, ladder.PAN], [p1, ladder.INK], seed=seed)
    slot = next(idx for idx, s in enumerate(p0.skills) if s.sid == sid)
    c = ladder.Cast(g, g.battle, 0, p0.skills[slot], False, target_side)
    c.out['check'] = {'hit': True, 'reason': '必中'}
    return c


class TestYunjuyaoluDotKo(unittest.TestCase):
    def test_skill_lethal_triggers_tongling(self):
        g = _game([replace(ladder.load('云举瑶鹿'), awake=True, speed=1), ladder.PAN],
                  [replace(ladder.load('寂夜魔王'), awake=False)])
        g.memory[0][0]['lingqi'] = 500
        g.battle.teams[0].front.hp = 50
        g.step('m3', 'm2')
        self.assertGreater(g.battle.teams[0].members[0].hp, 0)
        self.assertTrue(g.memory[0][0].get('tongling'))
        self.assertLess(g.memory[0][0].get('lingqi'), 500)

    def test_pure_dot_kills_without_tongling(self):
        for dot in ('诅咒', '剧毒', '中毒', '烧伤', '寄生'):
            with self.subTest(dot=dot):
                g = _game([replace(ladder.load('云举瑶鹿'), awake=True, speed=1), ladder.PAN],
                          [replace(ladder.load('寂夜魔王'), awake=False)])
                g.memory[0][0]['lingqi'] = 500
                g.battle.teams[0].front.hp = 10
                g.battle.teams[0].front.ticks[dot] = 1
                g.step('m3', 'm0')
                self.assertEqual(g.battle.teams[0].members[0].hp, 0)
                self.assertFalse(g.memory[0][0].get('tongling'))
                self.assertEqual(g.memory[0][0].get('lingqi'), 500)

    def test_hit_survive_then_round_end_dot_kills_without_tongling(self):
        for dot, start_hp, tick_n in (('诅咒', 110, 1), ('剧毒', 110, 2)):
            with self.subTest(dot=dot):
                g = _game([replace(ladder.load('云举瑶鹿'), awake=True, speed=1), ladder.PAN],
                          [replace(ladder.load('寂夜魔王'), awake=False, attack=10)])
                g.memory[0][0]['lingqi'] = 400
                g.battle.teams[0].front.hp = start_hp
                g.battle.teams[0].front.ticks[dot] = tick_n
                g.step('m3', 'm2')
                events = [e.get('event') for e in g.history[-1]['events']]
                self.assertIn('效果', events)
                self.assertIn('异常结算', events)
                self.assertEqual(g.battle.teams[0].members[0].hp, 0)
                self.assertFalse(g.memory[0][0].get('tongling'))
                self.assertGreaterEqual(g.memory[0][0].get('lingqi'), 400)


class TestBahamutReclaimAndRevive(unittest.TestCase):
    def test_chejia_and_cunjin_skill_kill_reclaims_and_clears_cunjin(self):
        for talent_id, cap in ((78, 2), (79, 1)):
            with self.subTest(talent_id=talent_id):
                g = _game([ladder.load('巴哈姆特', talent_id=talent_id), ladder.PAN],
                          [replace(ladder.load('寂夜魔王'), awake=False, speed=1), ladder.INK])
                g.memory[0][0]['gangqi'] = 6 - cap
                g.memory[0][0]['gangqi_targets'] = {'0': cap}
                if talent_id == 79:
                    g.memory[1][0]['cunjin'] = {'owner': [0, 0], 'taken': 20, 'dealt': 20, 'vs_taken': 40, 'vs_dealt': 40}
                    g.memory[1][0]['crit_damage_mult'] = 50
                g.battle.teams[1].front.hp = 1
                g.step('m3', 'm2')
                self.assertEqual(g.battle.teams[1].members[0].hp, 0)
                self.assertEqual(g.memory[0][0]['gangqi'], 6)
                self.assertEqual(g.memory[0][0]['gangqi_targets'].get('0', 0), 0)
                self.assertNotIn('cunjin', g.memory[1][0])
                self.assertNotIn('crit_damage_mult', g.memory[1][0])

    def test_cunjin_bench_kill_reclaims_and_clears_cunjin(self):
        c = _make_cast('巴哈姆特', 3268, talent_id=79)
        c.follow = True
        c.l['qiyun_low'] = True
        c.m['gangqi'] = 5
        c.m['gangqi_targets'] = {'1': 1}
        c.g.memory[1][1]['cunjin'] = {'owner': [0, 0], 'taken': 20, 'dealt': 20, 'vs_taken': 40, 'vs_dealt': 40}
        c.g.memory[1][1]['crit_damage_mult'] = 50
        c.d.members[1].hp = 10
        def _lethal_bench(dmg, *, targets=None, **kw):
            c.d.members[1].hp = 0
            return {'splash': False, 'losses': {1: 10}}
        with patch.object(c.d, 'bench_damage', side_effect=_lethal_bench):
            c.plugin.skill_3268(c)
        self.assertEqual(c.d.members[1].hp, 0)
        self.assertEqual(c.m['gangqi'], 6)
        self.assertNotIn('1', c.m['gangqi_targets'])
        self.assertNotIn('cunjin', c.g.memory[1][1])
        self.assertNotIn('crit_damage_mult', c.g.memory[1][1])

    def test_dot_kill_does_not_reclaim_and_revive_keeps_mark_for_later_reclaim(self):
        for dot in ('诅咒', '剧毒'):
            with self.subTest(dot=dot):
                g = _game([ladder.load('巴哈姆特', talent_id=79), ladder.PAN],
                          [replace(ladder.load('寂夜魔王'), awake=False), ladder.INK])
                g.memory[0][0]['gangqi'] = 5
                g.memory[0][0]['gangqi_targets'] = {'0': 1}
                g.memory[1][0]['cunjin'] = {'owner': [0, 0], 'taken': 20, 'dealt': 20, 'vs_taken': 40, 'vs_dealt': 40}
                g.memory[1][0]['crit_damage_mult'] = 50
                g.battle.teams[1].front.hp = 10
                g.battle.teams[1].front.ticks[dot] = 1
                g.step('m0', 'm0')
                self.assertEqual(g.battle.teams[1].members[0].hp, 0)
                self.assertEqual(g.memory[0][0]['gangqi'], 5)
                self.assertEqual(g.memory[0][0]['gangqi_targets'].get('0'), 1)
                self.assertIn('cunjin', g.memory[1][0])

                # 经 Team.revive 复活后 B 标记与 cunjin 仍保留，随后被巴哈姆特技能击败正常回收
                g.battle.teams[1].active = 1
                revived_idx = g.battle.teams[1].revive(200, eligible={0})
                self.assertEqual(revived_idx, 0)
                g.battle.teams[1].active = 0
                self.assertEqual(g.memory[0][0]['gangqi_targets'].get('0'), 1)
                self.assertIn('cunjin', g.memory[1][0])
                g.battle.teams[1].members[0].hp = 1
                g.step('m3', 'm2')
                self.assertEqual(g.battle.teams[1].members[0].hp, 0)
                self.assertEqual(g.memory[0][0]['gangqi'], 6)
                self.assertEqual(g.memory[0][0]['gangqi_targets'].get('0', 0), 0)
                self.assertNotIn('cunjin', g.memory[1][0])
                self.assertNotIn('crit_damage_mult', g.memory[1][0])

    def test_foe_suicide_1429_and_1369_do_not_reclaim_and_revive_keeps_mark(self):
        # 1429 天魔解体自杀不回收
        g = _game([ladder.load('巴哈姆特', talent_id=79), ladder.PAN],
                  [replace(ladder.load('寂夜魔王'), awake=False), ladder.INK])
        g.memory[0][0]['gangqi'] = 5
        g.memory[0][0]['gangqi_targets'] = {'0': 1}
        g.memory[1][0]['cunjin'] = {'owner': [0, 0], 'taken': 20, 'dealt': 20, 'vs_taken': 40, 'vs_dealt': 40}
        foe_cast = ladder.Cast(g, g.battle, 1, g.spec[1][0].skills[0], False, 0)
        skill_1429(foe_cast)
        self.assertEqual(g.battle.teams[1].members[0].hp, 0)
        self.assertEqual(g.memory[0][0]['gangqi'], 5)
        self.assertEqual(g.memory[0][0]['gangqi_targets'].get('0'), 1)
        self.assertIn('cunjin', g.memory[1][0])

        # 1369 怪我咯复活带 B 标记队友并自杀（不回收自己，且原阵亡者 B 标记保留）
        g.battle.teams[1].active = 1
        rev_cast = ladder.Cast(g, g.battle, 1, g.spec[1][1].skills[0], False, 1)
        g.memory[0][0]['gangqi'] = 4
        g.memory[0][0]['gangqi_targets'] = {'0': 1, '1': 1}
        g.memory[1][1]['cunjin'] = {'owner': [0, 0], 'taken': 20, 'dealt': 20, 'vs_taken': 40, 'vs_dealt': 40}
        skill_1369(rev_cast)
        self.assertGreater(g.battle.teams[1].members[0].hp, 0)
        self.assertEqual(g.battle.teams[1].members[1].hp, 0)
        self.assertEqual(g.memory[0][0]['gangqi'], 4)
        self.assertEqual(g.memory[0][0]['gangqi_targets'], {'0': 1, '1': 1})
        self.assertIn('cunjin', g.memory[1][0])
        self.assertIn('cunjin', g.memory[1][1])


class TestXuanguiDotKo(unittest.TestCase):
    def test_skill_ko_deals_damage_while_dot_ko_does_not(self):
        g = _game(['赑瑞玄龟', ladder.PAN], [replace(ladder.load('寂夜魔王'), awake=False)])
        g.battle.teams[0].front.hp = 1
        before = g.battle.teams[1].front.hp
        g.step('m1', 'm2')
        self.assertEqual(g.battle.teams[0].members[0].hp, 0)
        self.assertLess(g.battle.teams[1].front.hp, before)

        for dot in ('诅咒', '剧毒', '中毒', '烧伤', '寄生'):
            with self.subTest(dot=dot):
                g2 = _game(['赑瑞玄龟', ladder.PAN], [replace(ladder.load('寂夜魔王'), awake=False)])
                g2.battle.teams[0].front.hp = 10
                g2.battle.teams[0].front.ticks[dot] = 1
                before2 = g2.battle.teams[1].front.hp
                g2.step('m1', 'm0')
                self.assertEqual(g2.battle.teams[0].members[0].hp, 0)
                self.assertEqual(g2.battle.teams[1].front.hp, before2)

    def test_hit_survive_and_fake_death_revive_then_dot_ko_does_not_deal_damage(self):
        for dot in ('诅咒', '剧毒'):
            with self.subTest(case='survive', dot=dot):
                g = _game([replace(ladder.load('赑瑞玄龟'), speed=1), ladder.PAN],
                          [replace(ladder.load('寂夜魔王'), awake=False)])
                g.battle.teams[0].front.hp = 150
                g.battle.teams[0].front.ticks[dot] = 1
                g.battle.teams[0].front.defence['cap'] = 100
                before = g.battle.teams[1].front.hp
                g.step('m1', 'm2')
                self.assertEqual(g.battle.teams[0].members[0].hp, 0)
                self.assertEqual(g.battle.teams[1].front.hp, before)

        # 假死复活后再被回合末诅咒跳死
        g2 = _game([replace(ladder.load('赑瑞玄龟'), speed=1), ladder.PAN],
                   [replace(ladder.load('寂夜魔王'), awake=False)])
        p = g2.battle.teams[0].front
        p.hp = 10
        p.ticks['诅咒'] = 1
        p.defence.update({'block_lethal': True, 'charges': 1, 'mode': '持续', 'immediate': True, 'hp': 50, 'pp': 0})
        before2 = g2.battle.teams[1].front.hp
        g2.step('m1', 'm2')
        ev = [e.get('event') for e in g2.history[-1]['events']]
        self.assertIn('复活', ev)
        self.assertIn('异常结算', ev)
        self.assertEqual(g2.battle.teams[0].members[0].hp, 0)
        self.assertEqual(g2.battle.teams[1].front.hp, before2)


class TestPatrolKillSourceGuards(unittest.TestCase):
    def test_heixiaohu_xixing_ignores_self_redirect(self):
        c_self = _make_cast('黑小虎', 3488, target_side=0)
        c_self.l['xixing'] = c_self.turn + 4
        c_self.u.hp = 0
        c_self.m['gongli'] = 2
        c_self.own[:] = [1, 1, 1, 1]
        c_self.plugin.on_cast_after(c_self)
        self.assertEqual(c_self.m['gongli'], 2)
        self.assertEqual(list(c_self.own), [1, 1, 1, 1])

        c_foe = _make_cast('黑小虎', 3488, target_side=1)
        c_foe.l['xixing'] = c_foe.turn + 4
        c_foe.v.hp = 0
        c_foe.m['gongli'] = 2
        c_foe.own[:] = [1, 1, 1, 1]
        c_foe.plugin.on_cast_after(c_foe)
        self.assertEqual(c_foe.m['gongli'], 4)
        self.assertEqual(list(c_foe.own), [2, 2, 2, 2])

    def test_shuoji_xila_3934_ignores_self_redirect(self):
        c_self = _make_cast('烁戟锡拉', 3934, target_side=0)
        c_self.u.hp = 0
        c_self.own[c_self.k] = 2
        c_self.plugin.on_cast_after(c_self)
        self.assertEqual(c_self.own[c_self.k], 2)

        c_foe = _make_cast('烁戟锡拉', 3934, target_side=1)
        c_foe.v.hp = 0
        c_foe.own[c_foe.k] = 2
        c_foe.plugin.on_cast_after(c_foe)
        self.assertEqual(c_foe.own[c_foe.k], 4)

    def test_lucifer_3672_ignores_self_redirect(self):
        c_self = _make_cast('路西法', 3672, target_side=0)
        c_self.l['pomo_duoluo_ko_check'] = True
        c_self.u.hp = 0
        c_self.plugin.on_cast_after(c_self)
        self.assertFalse(c_self.m.get('pomo_no_decay'))

        c_foe = _make_cast('路西法', 3672, target_side=1)
        c_foe.l['pomo_duoluo_ko_check'] = True
        c_foe.v.hp = 0
        c_foe.plugin.on_cast_after(c_foe)
        self.assertTrue(c_foe.m.get('pomo_no_decay'))

    def test_representative_patrol_pets_ignore_dot_ko(self):
        # 钢铁加鲁鲁兽：钢铁守护期间敌方异常致死不给导弹/战斧导弹
        g_mg = _game([ladder.load('钢铁加鲁鲁兽'), ladder.PAN],
                     [replace(ladder.load('寂夜魔王'), awake=False)])
        g_mg.memory[0][0]['local']['steel_guard'] = 5
        g_mg.memory[0][0]['missiles'] = 10
        g_mg.memory[0][0]['axe_missiles'] = 0
        g_mg.battle.teams[1].front.hp = 10
        g_mg.battle.teams[1].front.ticks['诅咒'] = 1
        g_mg.step('m0', 'm0')
        self.assertEqual(g_mg.battle.teams[1].members[0].hp, 0)
        self.assertEqual(g_mg.memory[0][0]['missiles'], 10)
        self.assertEqual(g_mg.memory[0][0]['axe_missiles'], 0)

        # 钧霆奥德诺：神系敌方异常致死不置 slain_god
        g_au = _game([ladder.load('钧霆奥德诺'), ladder.PAN],
                     [replace(ladder.load('圣萌王者·金冕'), awake=False)])
        g_au.battle.teams[1].front.hp = 10
        g_au.battle.teams[1].front.ticks['诅咒'] = 1
        g_au.step('m0', 'm0')
        self.assertEqual(g_au.battle.teams[1].members[0].hp, 0)
        self.assertFalse(g_au.memory[0][0].get('slain_god'))

        # 砾尊狂狮：敌方异常致死不触发鏖斗 +2 白堕（用 wait 避开变化技/新目标主动 +1 白堕）
        g_lz = _game([ladder.load('砾尊狂狮'), ladder.PAN],
                     [replace(ladder.load('寂夜魔王'), awake=False, speed=1)])
        g_lz.memory[0][0]['baiduo'] = 2
        g_lz.memory[0][0]['local']['attacked_foe_slots'] = [0]
        g_lz.pp[0][0] = [0, 0, 0, 0]
        g_lz.battle.teams[1].front.hp = 10
        g_lz.battle.teams[1].front.ticks['诅咒'] = 1
        g_lz.step('wait', 'm1')
        self.assertEqual(g_lz.battle.teams[1].members[0].hp, 0)
        self.assertEqual(g_lz.memory[0][0].get('baiduo', 0), 2)

        # 墨菲斯：异常致死不触发丹青描风骨 on_ko 回写生队友 PP，敌异常致死也不触发 on_cast_ko_ally
        g_mo = _game([ladder.load('墨菲斯'), ladder.PAN],
                     [replace(ladder.load('寂夜魔王'), awake=False)])
        g_mo.memory[0][0]['sketch'] = 1
        g_mo.memory[0][0]['colors'] = [0]
        g_mo.memory[0][0]['local']['paint'] = 5
        g_mo.pp[0][1] = [1, 1, 1, 1]
        g_mo.battle.teams[0].front.hp = 10
        g_mo.battle.teams[0].front.ticks['诅咒'] = 1
        g_mo.step('m0', 'm0')
        self.assertEqual(g_mo.battle.teams[0].members[0].hp, 0)
        self.assertEqual(g_mo.pp[0][1], [1, 1, 1, 1])


if __name__ == '__main__':
    unittest.main()
