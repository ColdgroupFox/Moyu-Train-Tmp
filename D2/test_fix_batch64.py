"""Batch 64 专项单测：8 只 1 费宠 + 7 个关联/跨费段共用技。"""
import unittest
from unittest import mock

import ladder
from phases import remaining_sustain
from pets.skills import check_registered_skill_certain


def _make_cast(pet_name, skills, foe_name='琴澜鸣鹤', foe_skills=None, sid_idx=0, first=True, foe_bench=None, ally_bench=None, seed=1, talent=None):
    p = ladder.load(pet_name, skills=skills)
    if talent is not None:
        object.__setattr__(p, 'talent_id', talent)
    foe = ladder.load(foe_name, skills=foe_skills) if foe_skills else ladder.load(foe_name)
    t0 = [p] + list(ally_bench or [])
    t1 = [foe] + list(foe_bench or [])
    g = ladder.LadderGame([t0, t1], seed=seed)
    g.before = [0, 0]
    g.first = 0 if first else 1
    g.selected = [sid_idx, 0]
    return ladder.Cast(g, g.battle, 0, p.skills[sid_idx], False, 1)


class CommonSkillsBatch64Tests(unittest.TestCase):
    def test_1586_explicit_cleanse_heal_immune_no_power_red(self):
        c = _make_cast('灭却战龙王', (1585, 1586, 1587, 1588), sid_idx=1)
        c.u.hp = c.u.maximum // 4
        c.u.ticks['中毒'] = 1
        c.u.change('攻击', -2, force=True)
        before_hp = c.u.hp
        c.plugin.on_skill(c, 1586)
        self.assertNotIn('中毒', c.u.ticks)
        self.assertEqual(c.u.stages.get('攻击', 0), 0)
        self.assertEqual(c.u.hp, before_hp + c.u.maximum * 50 // 100)
        self.assertEqual(remaining_sustain(c.l, 'immune', c.turn), 4)
        self.assertEqual(remaining_sustain(c.l, 'negative', c.turn), 4)
        self.assertEqual(remaining_sustain(c.l, 'dragon_scale_armor', c.turn), 2)

    def test_3143_restore_all_including_self_on_foe_switch(self):
        c = _make_cast('蜃海齿鲨', (3248, 3249, 3250, 3143), foe_name='琴澜鸣鹤', foe_bench=[ladder.load('砾尊狂狮')], sid_idx=3)
        c.own[0], c.own[1], c.own[2], c.own[3] = 2, 2, 2, 2
        c.follow = True
        c.l['miji_slot'] = 0
        c.d.active = 1
        c.g.battle.teams[1].members[1].hp = c.g.battle.teams[1].members[1].maximum
        c = ladder.Cast(c.g, c.g.battle, 0, c.p.skills[3], True, 1)
        c.l['miji_slot'] = 0
        c.plugin.on_skill(c, 3143)
        self.assertEqual(c.own[3], 3)
        self.assertEqual(c.own[0], 3)

    def test_1438_power_weak_duration_first_vs_second(self):
        from pets.common_skills import skill_1438
        c1 = _make_cast('王牌灵猫', (2548, 2549, 2550, 1213), sid_idx=3, first=True)
        c1.g.turn = 5
        c1 = ladder.Cast(c1.g, c1.g.battle, 0, c1.p.skills[3], False, 1)
        skill_1438(c1)
        self.assertEqual(c1.r['power_weak']['until'], 7)

        c2 = _make_cast('王牌灵猫', (2548, 2549, 2550, 1213), sid_idx=3, first=False)
        c2.g.turn = 5
        c2 = ladder.Cast(c2.g, c2.g.battle, 0, c2.p.skills[3], False, 1)
        skill_1438(c2)
        self.assertEqual(c2.r['power_weak']['until'], 8)

    def test_1400_chahui_partial_lock_upgrades_to_67_and_3_turns(self):
        c = _make_cast('苍翼天使', (3798, 3799, 3800, 1400), sid_idx=3, first=True)
        c.g.turn = 4
        c = ladder.Cast(c.g, c.g.battle, 0, c.p.skills[3], False, 1)
        c.v.change('攻击', 2, force=True)
        c.v.change('魔攻', 2, force=True)
        c.d.lock_stage('魔攻', duration=3, source='test')
        c.plugin.on_skill(c, 1400)
        self.assertEqual(c.v.stages.get('攻击', 0), 0)
        self.assertEqual(c.v.stages.get('魔攻', 0), 2)
        self.assertEqual(c.r['power_weak']['pct'], 67)
        self.assertEqual(c.r['power_weak']['until'], 6)
        self.assertEqual(c.r['power_weak']['owner'], (0, 0))
        self.assertEqual(c.r['power_weak']['source'], [0, 0])

    def test_1213_is_certain(self):
        c = _make_cast('王牌灵猫', (2548, 2549, 2550, 1213), sid_idx=3)
        self.assertTrue(check_registered_skill_certain(c, 1213, False))

    def test_1386_post_pp_tiers(self):
        for rem, stat, delta in ((2, '攻击', 1), (1, '速度', 1), (0, '闪避', 2)):
            c = _make_cast('滟媚迪娜', (3191, 3192, 3193, 1386), sid_idx=3)
            c.own[3] = rem
            c.plugin.on_skill(c, 1386)
            self.assertEqual(c.u.stages.get(stat, 0), delta, f'rem={rem}')
            if rem == 2:
                self.assertEqual(c.u.stages.get('魔攻', 0), 1)

    def test_3185_drops_stage_even_when_foe_all_zero(self):
        c = _make_cast('激斗奎因', (3251, 3252, 3253, 3185), sid_idx=3)
        self.assertTrue(all(v == 0 for v in c.v.stages.values()))
        c.plugin.on_skill(c, 3185)
        self.assertEqual(sum(c.v.stages.values()), -1)


class CangyiTianshiTests(unittest.TestCase):
    def test_3799_no_yuxiu_dodge_and_3800_heal_100(self):
        c = _make_cast('苍翼天使', (3798, 3799, 3800, 963), sid_idx=1)
        c.m['yuxiu'] = True
        c.plugin.on_skill(c, 3799)
        self.assertEqual(remaining_sustain(c.l, 'dodge', c.turn), 0)

        c2 = _make_cast('苍翼天使', (3798, 1455, 3800, 1401), sid_idx=2)
        c2.u.hp = c2.u.maximum // 2
        before = c2.u.hp
        c2.plugin.on_skill(c2, 3800)
        self.assertEqual(c2.u.hp, before + 100)


class MiequeZhanlongwangTests(unittest.TestCase):
    def test_execute_reward_only_on_ko_and_1587_strict_lt_quarter(self):
        c = _make_cast('灭却战龙王', (1585, 1586, 1587, 1588), foe_name='蓝漪水灵', sid_idx=0)
        c.v.change('攻击', 2, force=True)
        c.v.hp = 200
        c.u.hp = c.u.maximum // 2
        before_u = c.u.hp
        foe_mem = c.g.info(1)[1]
        foe_mem['local']['shuiling_cap'] = c.turn + 2
        c.plugin.on_skill(c, 1585)
        self.assertGreater(c.v.hp, 0)
        self.assertGreater(c.power, 0)
        self.assertEqual(c.u.hp, before_u)

        c2 = _make_cast('灭却战龙王', (1585, 1586, 1587, 1588), sid_idx=2)
        c2.u.maximum = 400
        c2.u.hp = 100
        c2.plugin.on_skill(c2, 1587)
        self.assertNotEqual(c2.power, 0)
        self.assertEqual(c2.u.stages.get('攻击', 0), 0)

        c3 = _make_cast('灭却战龙王', (1585, 1586, 1587, 1588), sid_idx=2)
        c3.u.maximum = 400
        c3.u.hp = 99
        c3.plugin.on_skill(c3, 1587)
        self.assertEqual(c3.power, 0)
        self.assertEqual(c3.u.stages.get('攻击', 0), 2)


class ShuilingBatch64Tests(unittest.TestCase):
    def test_store_min_layer_1_and_no_cleanse(self):
        for name, skills in (('蓝漪水灵', (2096, 2097, 2098, 2099)), ('福熙水灵', (2419, 2420, 2421, 2422))):
            c = _make_cast(name, skills, sid_idx=0)
            c.l['last_pay_before'] = 0
            c.u.ticks['中毒'] = 1
            c.u.hp = 100
            c.plugin.on_skill(c, skills[0])
            self.assertIn('中毒', c.u.ticks)
            self.assertEqual(c.u.hp, 100 + c.u.maximum * 30 // 100)

    def test_heal_splash_formula_and_fuxi_cleanse_pct(self):
        ally = ladder.load('砾尊狂狮')
        c_f = _make_cast('福熙水灵', (2419, 2420, 2421, 2422), ally_bench=[ally], sid_idx=1)
        c_f.a.members[1].hp = 10
        c_f.own[0] = 2
        c_f.u.ticks['烧伤'] = 1
        c_f.u.hp = 100
        c_f.g.hurt[0] = 0
        c_f.plugin.on_skill(c_f, 2420)
        self.assertNotIn('烧伤', c_f.u.ticks)
        self.assertEqual(c_f.u.hp, 100 + c_f.u.maximum * 20 // 100)
        self.assertEqual(c_f.a.members[1].hp, min(c_f.a.members[1].maximum, 10 + (c_f.u.maximum * 24 // 100) * 150 // 100))

        c_f2 = _make_cast('福熙水灵', (2419, 2420, 2421, 2422), sid_idx=1)
        c_f2.own[0] = 2
        c_f2.u.hp = 100
        c_f2.g.hurt[0] = 50
        c_f2.plugin.on_skill(c_f2, 2420)
        self.assertEqual(c_f2.u.hp, 100 + c_f2.u.maximum * 30 // 100)

    def test_sleep_expel_mutually_exclusive_and_immune_turns(self):
        c = _make_cast('蓝漪水灵', (2096, 2097, 2098, 2099), foe_name='琴澜鸣鹤', foe_bench=[ladder.load('砾尊狂狮')], sid_idx=2)
        c.v.ticks['睡眠'] = 1
        with mock.patch.object(c.b, 'expel') as expel_mock:
            c.plugin.on_skill(c, 2098)
            expel_mock.assert_called_once_with(0, 1)
        self.assertEqual(c.u.stages.get('魔攻', 0), 0)

        c_l = _make_cast('蓝漪水灵', (2096, 2097, 2098, 2099), sid_idx=3)
        c_l.l['shuiling_sleep_after'] = True
        c_l.plugin.on_cast_after(c_l)
        self.assertEqual(remaining_sustain(c_l.l, 'immune', c_l.turn), 2)

        c_f = _make_cast('福熙水灵', (2419, 2420, 2421, 2422), sid_idx=3)
        c_f.l['shuiling_sleep_after'] = True
        c_f.plugin.on_cast_after(c_f)
        self.assertEqual(remaining_sustain(c_f.l, 'immune', c_f.turn), 3)

    def test_rain_hit_negative_speed_and_counter_no_rain(self):
        c = _make_cast('蓝漪水灵', (2096, 2097, 2098, 2099), foe_name='噬元械龙', sid_idx=3)
        c.own[0] = 0
        c.u.change('速度', -1, force=True)
        base_pw = c.power
        c.plugin.on_skill(c, 2099)
        self.assertEqual(c.power, max(1, base_pw - 50))
        self.assertNotEqual(c.g.common_field(), '阴雨')


class WangpaiLingmaoTests(unittest.TestCase):
    def test_2548_fenfang_fail_heals_60_and_resets(self):
        c = _make_cast('王牌灵猫', (2548, 2549, 2550, 1213), sid_idx=0)
        c.u.hp = 50
        c.v.change('攻击', 3, force=True)
        c.d.lock_stage('攻击', duration=3, source='test')
        with mock.patch.object(c, 'field', return_value=False):
            c.plugin.on_skill(c, 2548)
        self.assertEqual(c.u.hp, 50 + c.u.maximum * 60 // 100)
        self.assertEqual(c.v.stages.get('攻击', 0), 0)

    def test_2549_haoqiu_clears_on_foe_exit(self):
        c = _make_cast('王牌灵猫', (2548, 2549, 2550, 1213), foe_bench=[ladder.load('砾尊狂狮')], sid_idx=1)
        c.r['previous_cast'] = 2  # 平波鹤唳 威力 80
        c.plugin.on_skill(c, 2549)
        self.assertGreater(remaining_sustain(c.l, 'haoqiu_red', c.turn), 0)
        self.assertEqual(c.l.get('haoqiu_target'), [1, 0])
        c.plugin.on_foe_exit(c.g, 0, 1, 0, c.p, c.m)
        self.assertEqual(remaining_sustain(c.l, 'haoqiu_red', c.turn), 0)
        self.assertNotIn('haoqiu_target', c.l)

    def test_2550_not_same_move_keeps_power(self):
        c = _make_cast('王牌灵猫', (2548, 2549, 2550, 1213), sid_idx=2, first=False)
        c.r['previous_cast'] = 1
        c.g.selected[1] = 0
        orig_pw = c.power
        c.plugin.on_skill(c, 2550)
        self.assertEqual(c.power, orig_pw)


class YanmeiDinaTests(unittest.TestCase):
    def test_3191_post_pp_and_3193_rain_3_pp_rule(self):
        c = _make_cast('滟媚迪娜', (3191, 3192, 3193, 1386), sid_idx=0)
        c.own[0] = 4
        c.plugin.on_skill(c, 3191)
        self.assertTrue(c.l.get('jishui_next_crit'))

        c2 = _make_cast('滟媚迪娜', (3191, 3192, 3193, 1386), foe_name='蓝漪水灵', foe_skills=(2096, 2097, 2098, 2099), sid_idx=2)
        c2.own[0] = 2
        c2.g.selected[1] = 1  # 涸泽引泉 先手 9 -> 扣 11-9 = 2 PP
        c2.plugin.on_skill(c2, 3193)
        self.assertEqual(c2.own[0], 0)
        self.assertEqual(c2.g.common_field(), '阴雨')
        self.assertEqual(c2.g.board.sides[0].left, 3)


class ShenhaiChishaTests(unittest.TestCase):
    def test_bloodline_awake_and_3250_deferred(self):
        c = _make_cast('蜃海齿鲨', (3248, 3249, 3250, 1550), sid_idx=2, talent=9)
        object.__setattr__(c.p, 'awake', True)
        c.u.hp = c.u.maximum // 4
        before = c.u.hp
        c.output = 0
        c.plugin.on_cast_passive(c)
        self.assertEqual(c.u.hp, before)
        c.output = 50
        c.plugin.on_cast_passive(c)
        self.assertEqual(c.u.hp, before + c.u.maximum * 20 // 100)

        c2 = _make_cast('蜃海齿鲨', (3248, 3249, 3250, 1550), sid_idx=2, talent=57)
        c2.u.stages.clear()
        object.__setattr__(c2.p, 'awake', False)
        c2.plugin.on_enter(c2.g, 0, None, 1)
        self.assertEqual(c2.u.stages.get('速度', 0), 0)

        c3 = _make_cast('蜃海齿鲨', (3248, 3249, 3250, 1550), sid_idx=2)
        c3.v.hp = c3.v.maximum
        c3.plugin.on_skill(c3, 3250)
        self.assertEqual(c3.r.get('hunt_mark'), 2)
        self.assertTrue(c3.l.get('shenying_after'))
        c3.v.hp = c3.v.maximum // 4
        c3.plugin.on_cast_after(c3)
        self.assertEqual(c3.r.get('hunt_mark'), 1)
        self.assertFalse(c3.l.get('shenying_expel', False))


class JidouKuiyinTests(unittest.TestCase):
    def test_3251_5_turns_3252_items_min1_3253_restore_all_other(self):
        c = _make_cast('激斗奎因', (3251, 3252, 3253, 3185), sid_idx=0)
        c.plugin.on_skill(c, 3251)
        self.assertEqual(remaining_sustain(c.l, 'paodan', c.turn), 5)
        self.assertEqual(remaining_sustain(c.l, 'immune', c.turn), 5)
        self.assertEqual(c.g.board.sides[1].left, 5)

        c2 = _make_cast('激斗奎因', (3251, 3252, 3253, 3185), sid_idx=1)
        c2.v.change('攻击', 4, force=True)
        before = c2.v.hp
        c2.plugin.on_skill(c2, 3252)
        self.assertEqual(before - c2.v.hp, 40)

        c3 = _make_cast('激斗奎因', (3251, 3252, 3253, 1213), sid_idx=2)
        c3.own[0], c3.own[1], c3.own[2], c3.own[3] = 0, 1, 2, 1
        c3.plugin.on_skill(c3, 3253)
        self.assertEqual(c3.own[1], 2)
        self.assertEqual(c3.own[3], 2)


if __name__ == '__main__':
    unittest.main()
