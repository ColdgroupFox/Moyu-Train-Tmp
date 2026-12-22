"""Batch 53：五只高费宠与镇煞折锐的条款和实机边界。"""
import unittest
from dataclasses import replace
from unittest.mock import Mock, call

import ladder
from rules215 import ability
from segments import segment


def make(name, sid, *, skills=None, talent=None, foe=ladder.TEA, bench=1, mate=ladder.TEA, **stats):
    pet = replace(ladder.load(name, skills=skills, talent_id=talent), **stats)
    rival = replace(ladder.load(foe), awake=False)
    g = ladder.LadderGame([[pet] + [ladder.load(mate) for _ in range(bench)],
                           [rival, ladder.load(ladder.INK)]], seed=53)
    g.turn, g.first, g.before, g.hurt = 1, 0, [0, 0], [0, 0]
    skill = next(s for s in pet.skills if s.sid == sid)
    g.selected = [pet.skills.index(skill), 1]
    return ladder.Cast(g, g.battle, 0, skill, False, 1)


def switch(g, side, slot=1):
    old = g.battle.teams[side].active
    g.battle.switch(side, slot, rng=g.rng, engine=g)
    g._switched(side, old)


class Medea(unittest.TestCase):
    def test_yuanxin_thresholds_round_down_and_include_own_slot(self):
        for rem, gain in ((0, 0), (7, 1), (8, 2), (19, 2), (20, 3)):
            c = make('美狄亚', 2648)
            # 泷景共 41 PP。两条阈值向下取整为 8 和 20。
            total = sum(c.g.pp[0][1])
            self.assertEqual(total, 41)
            c.a.members[1].hp = 0
            c.own[:] = [1, 0, 3, 1]
            c.g.pp[0][1][:] = [0, min(rem, 12), max(0, rem - 12), 0]
            c.plugin._exec_2648(c, True)
            self.assertEqual(c.own, [1 + min(gain, 2), int(gain == 3), 3 + min(gain, 2), 1 + min(gain, 2)])
            self.assertEqual(c.m.get('fanshi', 0), gain)
            self.assertEqual(sum(c.g.pp[0][1]), 0)

    def test_yuanxin_highest_bench_only_and_miss(self):
        c = make('美狄亚', 2648, bench=5, magic=300)
        for k in range(1, 5):
            c.a.members[k].hp = 0
        c.g.pp[0][1][0] = 0
        c.a.members[5].hp = 10
        c.delete, c.strike = Mock(), Mock()
        c.plugin._exec_2648(c, False)
        c.strike.assert_not_called()
        c.delete.assert_called_once_with(2)
        self.assertEqual(c.a.members[5].hp, 160)
        self.assertEqual([sum(row) for row in c.g.pp[0][1:5]], [34, 0, 41, 41])

    def test_yuanxin_protected_ignored_and_delete_cap(self):
        c = make('美狄亚', 2648, bench=4, mate='美狄亚')
        for k in (1, 2, 3, 4):
            c.a.members[k].hp = 0
        c.d.members[1].hp = 0
        c.g.pp[0][1][:] = [6, 3, 10, 12]
        for k in (2, 3, 4):
            c.g.pp[0][k][:] = [0] * 4
        c.delete, c.strike = Mock(), Mock()
        c.plugin._exec_2648(c, True)
        self.assertEqual(c.delete.call_args_list, [call(2), call(1)])
        self.assertEqual(c.g.pp[0][1], [0, 3, 0, 0])

    def test_anyue_half_hp_snapshot_before_healing(self):
        c = make('美狄亚', 2646, magic=200, bench=4)
        for k, hp in enumerate((199, 160, 200, 0), 1):
            c.a.members[k].maximum, c.a.members[k].hp = 400, hp
        c.splash = Mock()
        c.plugin.skill_2646(c)
        c.splash.assert_called_once_with(100)
        self.assertEqual([m.hp for m in c.a.members[1:]], [369, 330, 270, 0])

    def test_changyu_force_both_steps_and_paid_balance(self):
        for remaining, pct in ((2, 100), (1, 75), (0, 50)):
            c = make('美狄亚', 2647)
            ally = c.a.members[1]
            ally.hp, ally.immune_down = 10, True
            c.l.update(last_pay_before=remaining + 1, last_pay_spent=1)
            c.g.pp[0][1][:] = [0] * 4
            c.plugin.skill_2647(c)
            self.assertEqual(ally.hp, min(ally.maximum, 10 + ally.maximum * pct // 100))
            self.assertEqual(ally.stages.get('攻击', 0), 0)
            self.assertEqual(c.g.pp[0][1][1], (12 * (25 + 5 * remaining) + 99) // 100)

    def test_zhenyu_poison_base_and_missing_resistances(self):
        for missing in range(4):
            c = make('美狄亚', 2649)
            c.status, c.delete = Mock(return_value='已记录'), Mock()
            c.immune = Mock(side_effect=[False] * missing + [True] * (3 - missing))
            c.plugin.skill_2649(c)
            c.delete.assert_called_once_with(2 * (missing + 1), [1])
            self.assertEqual((c.power, c.scale), (200 * (3 + missing) // 3, 100))
        c = make('美狄亚', 2649)
        c.status, c.delete = Mock(return_value='免疫'), Mock()
        c.plugin.skill_2649(c)
        c.delete.assert_not_called()
        self.assertEqual(c.power, 200)

    def test_zhenyu_after_hit_thresholds_healing_and_locks(self):
        for hp in (76, 75, 31, 30):
            c = make('美狄亚', 2649)
            c.v.maximum, c.v.hp, c.output = 100, hp, 200
            c.v.stages.update({'速度': 2, '攻击': 2, '闪避': -1})
            c.d.lock_stage('速度', duration=1)
            c.v.immune_down = True
            c.u.hp = c.a.members[1].hp = 20
            c.delete = Mock()
            c.plugin.on_cast_after(c)
            middle = 30 < hp <= 75
            self.assertEqual(c.v.stages.get('攻击', 0), 0 if middle else 2)
            self.assertEqual((c.v.stages['速度'], c.v.stages['闪避']), (2, -1))
            self.assertEqual((c.u.hp, c.a.members[1].hp), (90, 90) if middle else (20, 20))
            self.assertEqual(c.delete.called, hp > 75)
            self.assertEqual('reverse' in c.r, hp <= 30)

    def test_zhenyu_backlash_forces_hit_and_skips_normal_branch(self):
        c = make('美狄亚', 2649)
        c.v.hp, c.m['fanshi'] = 10, 1
        c.status, c.delete = Mock(), Mock()
        self.assertTrue(c.plugin.on_check_certain(c, False))
        c.plugin.skill_2649(c)
        self.assertEqual(c.power, 180)
        c.plugin.on_cast_after(c)
        self.assertFalse(c.u.hp)
        c.status.assert_not_called()
        c.delete.assert_not_called()


class Ysera(unittest.TestCase):
    def test_harp_enemy_only_halves_three_stats(self):
        c = make('伊瑟拉', 2599)
        before = dict.fromkeys(('攻击', '魔攻', '魔防', '防御', '命中', '闪避', '速度'), 4)
        c.v.stages.update(before)
        c.plugin.on_cast_passive(c)
        self.assertEqual(c.v.stages, dict(before, 攻击=2, 魔攻=2, 魔防=2))

    def test_harp_thresholds_and_return_then_attack(self):
        for hit, dodge in ((284, 284), (285, 284), (284, 285), (285, 285)):
            c = make('伊瑟拉', 2598, hit=hit, dodge=dodge)
            c.u.hp = 100
            c.plugin.on_cast_passive(c)
            self.assertEqual(c.u.hp, 100 + int(hit >= 285) - int(dodge >= 285))
            self.assertEqual(bool(c.g.team_no_crit[0]), hit >= 285)
            self.assertEqual(c.a.immune, dodge >= 285)
            switch(c.g, 0)
            switch(c.g, 0, 0)
            self.assertEqual(c.a.immune, dodge >= 285)
            self.assertEqual(bool(c.g.team_no_crit[0]), hit >= 285)
            c.s = c.p.skills[1]
            c.plugin.on_cast_before_script(c, True)
            self.assertFalse(c.a.immune)
            self.assertFalse(c.g.team_no_crit[0])

    def test_yaoguang_reads_combat_resist_and_preserves_block_order(self):
        for level in (-2, 0, 2, 6):
            c = make('伊瑟拉', 2599)
            c.q = replace(c.q, resist=400)
            c.v.stages['魔防'] = level
            c.u.ticks['烧伤'] = 1
            c.g.last_hurt[0] = 190
            events = Mock()
            c.strike, c.splash, c.heal = events.strike, events.splash, events.heal
            c.plugin.skill_2599(c)
            amount = min(200, ability(c.v, c.q, '魔防') // 5 + 40)
            self.assertEqual(events.mock_calls, [call.strike(amount), call.splash(amount), call.heal(400)])

    def test_jinse_ceiling(self):
        c = make('伊瑟拉', 2598)
        c.u.maximum = 1000
        c.u.ticks['中毒'] = 1
        c.heal = Mock()
        c.plugin.skill_2598(c)
        c.heal.assert_called_once_with(600)

    def test_yinxin_low_magic_vs_reset_all_positive(self):
        for level in (-2, 0, 1, 3):
            c = make('伊瑟拉', 2600)
            c.u.stages.update({'攻击': 2, '魔攻': level, '防御': 1, '速度': -2})
            c.g.apply_status = Mock(return_value='免疫')
            c.plugin.skill_2600(c)
            self.assertEqual(c.u.stages['攻击'], 2)
            c.plugin.on_cast_after(c)
            self.assertEqual(c.u.stages.get('攻击', 0), 2 if level < 1 else 0)
            self.assertEqual(c.u.stages.get('魔攻', 0), 1 if level < 1 else 0)
            self.assertEqual(c.u.stages.get('防御', 0), 1 if level < 1 else 0)
            self.assertEqual(c.u.stages['速度'], -2)

    def test_yinxin_freeze_extra_after_power(self):
        c = make('伊瑟拉', 2600)
        c.strike = Mock()
        c.plugin.skill_2600(c)
        self.assertGreater(c.power, 0)
        c.strike.assert_not_called()
        c.plugin.on_cast_after(c)
        c.strike.assert_called_once_with(999)


class Cynthia(unittest.TestCase):
    def test_non_aroma_cap_both_bloodlines(self):
        for talent in (99, 100):
            for n in (0, 1, 3):
                c = make('弥迹辛西娅', 3492, talent=talent)
                c.m['plucked_count'] = n
                self.assertEqual(segment(c.g, 0, 900, source=1, power=True)['hp_loss'],
                                 c.u.maximum * (30 + 5*n) // 100)
                c.field('芬芳', 6)
                self.assertIsNone(c.plugin.on_segment_pre(c.g, 0, c.p, c.m, 800, 0, None, [], [])[-1])

    def test_nourish_stops_at_three(self):
        c = make('弥迹辛西娅', 3490)
        c.d.members[1].hp = 100
        c.m['foe_buds']['1']['nourished'] = 2
        for _ in range(2):
            c.plugin.on_cast_passive(c)
        self.assertEqual(c.m['foe_buds']['1']['nourished'], 3)
        self.assertEqual(c.d.members[1].hp, 120)

    def test_no_blood_skill_bud_without_passive_bench(self):
        c = make('弥迹辛西娅', 3490, awake=False)
        c.plugin.skill_3490(c)
        self.assertEqual(c.plugin.on_team_heal_rate(c.g, 0, 0, 1, c.p, c.m), (5, 0, False))
        self.assertNotIn('1', c.m['foe_buds'])

    def test_shengxi_power_cap_and_either_side_switch(self):
        for side in (0, 1):
            c = make('弥迹辛西娅', 3492, talent=99)
            c.m['foe_buds']['0']['plucked'] = True
            c.v.stages.update(dict.fromkeys(('攻击', '魔攻', '闪避', '速度'), 1))
            c.plugin.on_cast_before_script(c, True)
            self.assertEqual(c.power - c.s.power, 60)
            c.plugin.on_cast_passive(c)
            self.assertTrue(c.v.locked)
            switch(c.g, side)
            self.assertFalse(c.v.locked)

    def test_caixie_cost_survives_caster_exit_only(self):
        c = make('弥迹辛西娅', 3493, talent=100)
        c.l['foe_was_plucked'] = True
        c.plugin.on_cast_passive(c)
        switch(c.g, 0)
        c.g.selected[1] = 1
        self.assertEqual(c.g.pay(1)['spent'], 2)
        switch(c.g, 1)
        switch(c.g, 1, 0)
        c.g.selected[1] = 1
        self.assertEqual(c.g.pay(1)['spent'], 1)

    def test_guizi_hp_threshold_and_shengxi_aroma_follow(self):
        for hp in (700, 701):
            c = make('弥迹辛西娅', 3493, talent=99)
            c.m['plucked_count'], c.l['guizi'] = 4, 6
            c.u.maximum, c.u.hp, c.own[1] = 1000, hp, 2
            c.plugin.on_cast_before_script(c, True)
            self.assertEqual((c.g.common_field() == '芬芳', c.own[1]), (hp == 700, 3 if hp == 700 else 2))
            c.follow = True
            self.assertEqual(c.plugin.on_attack_params(c).get('atk_stage_override'), 1 if hp == 700 else None)

    def test_xinglin_living_counts_two_caps_and_no_bench_pluck_pp(self):
        for maximum, expected in ((1000, 175), (400, 140)):
            c = make('弥迹辛西娅', 3490)
            c.u.maximum, c.u.hp = maximum, 10
            c.m['plucked_count'] = 4
            c.d.members[1].hp = 0
            c.m['foe_buds']['1']['nourished'] = 1
            c.own[:] = [1] * 4
            c.heal = Mock()
            c.plugin.skill_3490(c)
            self.assertEqual(c.m['plucked_count'], 5)
            self.assertEqual(c.own, [1] * 4)
            c.heal.assert_called_once_with(expected)
            c.a.members[1].hp = 20
            c.plugin.on_round_end_team(c.g, 0, None)
            self.assertEqual(c.a.members[1].hp, 120)

    def test_xinglin_ignores_unfed_and_plucked(self):
        c = make('弥迹辛西娅', 3490)
        c.m['foe_buds']['0']['plucked'] = True
        c.heal = Mock()
        c.plugin.skill_3490(c)
        c.heal.assert_called_once_with(150)

    def test_hanying_cleanse_once_on_either_order_and_equal_fixed_heal(self):
        for first, loss, amount in ((True, 0, 80), (False, 100, 90), (True, 450, 120)):
            c = make('弥迹辛西娅', 3492)
            c.l['foe_was_plucked'] = True
            c.u.hp = c.u.maximum - loss
            c.u.ticks['烧伤'], c.u.stages['攻击'] = 1, -2
            c.r['selected' if first else 'cast'] = 1
            c.first, c.own[0] = first, 0
            c.delete, c.strike, c.heal = Mock(), Mock(), Mock()
            c.plugin.skill_3492(c)
            c.delete.assert_called_once_with(4, slots=[1])
            c.strike.assert_called_once_with(amount)
            c.heal.assert_called_once_with(amount)
            self.assertEqual(c.own[0], 2)


class Bahamut(unittest.TestCase):
    def test_injection_after_action_not_applied_to_current_hit(self):
        c = make('巴哈姆特', 3269, foe=ladder.DRAGON)
        c.plugin.on_cast_before_script(c, True)
        c.plugin.on_attack_scale(c)
        self.assertEqual((c.scale, c.m['gangqi']), (100, 6))
        self.assertNotIn('gangqi_immune', c.l)
        c.plugin.on_post_follow_clear(c)
        self.assertEqual(c.m['gangqi_targets']['0'], 1)
        c.plugin.on_cast_before_script(c, True)
        c.plugin.on_attack_scale(c)
        self.assertEqual(c.scale, 150)
        self.assertIn('gangqi_immune', c.l)

    def test_counter_survives_target_switch_but_not_own_exit(self):
        for talent in (78, 79):
            c = make('巴哈姆特', 3270, talent=talent)
            c.plugin.on_post_follow_clear(c)
            self.assertEqual(c.m['attack_counts']['0'], 1)
            switch(c.g, 1)
            switch(c.g, 1, 0)
            self.assertEqual(c.m['attack_counts']['0'], 1)
            switch(c.g, 0)
            switch(c.g, 0, 0)
            self.assertFalse(c.m.get('attack_counts'))
            self.assertEqual(c.m['gangqi'], 6)

    def test_same_element_and_follow_do_not_advance_counter(self):
        c = make('巴哈姆特', 3269, foe=ladder.DRAGON)
        c.plugin.on_post_follow_clear(c)
        self.assertEqual((c.m['attack_counts'].get('0', 0), c.m['gangqi']), (0, 5))
        c.follow = True
        c.plugin.on_attack_scale(c)
        c.plugin.on_post_follow_clear(c)
        self.assertEqual((c.scale, c.m['gangqi']), (100, 5))

    def test_water_then_dragon_then_water_follow(self):
        c = make('巴哈姆特', 3268, foe='海芙约忒')
        c.plugin.skill_3268(c)
        self.assertEqual(c.g.last_heal_effective, 52)
        c.plugin.on_post_follow_clear(c)
        dragon = ladder.Cast(c.g, c.b, 0, c.p.skills[3], False, 1)
        c.plugin.on_post_follow_clear(dragon)
        self.assertEqual(c.m['gangqi_targets'], {'0': 1})
        c.follow, c.strike = True, Mock()
        c.plugin.skill_3268(c)
        c.strike.assert_called_once_with(52)
        self.assertEqual(c.g.last_heal_effective, 50)

    def test_reclaim_after_ko_and_no_new_mark(self):
        c = make('巴哈姆特', 3269)
        c.m.update(gangqi=4, gangqi_targets={'0': 2})
        c.v.hp = 0
        c.plugin.on_post_follow_clear(c)
        self.assertEqual((c.m['gangqi'], c.m['gangqi_targets']), (6, {}))

    def test_chejia_reentry_shield_uses_current_loss_once(self):
        c = make('巴哈姆特', 3269, talent=78)
        c.m['gangqi_targets']['0'] = 2
        switch(c.g, 0)
        c.u.hp = c.u.maximum - 200
        switch(c.g, 0, 0)
        self.assertEqual(c.u.shield, 60)
        self.assertNotIn('chejia_exit_shield', c.m)

    def test_qiyun_cap_follow_and_no_advance_injection(self):
        for loss, initial, follow in ((0, 40, 40), (240, 60, 60), (800, 150, 200)):
            c = make('巴哈姆特', 3268, foe='海芙约忒')
            c.u.maximum, c.u.hp = 1000, 1000 - loss
            c.heal = Mock(wraps=c.heal)
            c.plugin.on_cast_before_script(c, True)
            c.plugin.skill_3268(c)
            c.heal.assert_called_once_with(initial)
            self.assertEqual(c.l['qiyun_heal'], follow)
            self.assertEqual(c.m['gangqi'], 6)
            self.assertEqual(c.l['follow'].count(c.k), 1)
            c.plugin.on_post_follow_clear(c)
            self.assertEqual(c.m['gangqi'], 5)

    def test_shanzhi_and_tengjiao_stack_muri_power_only(self):
        c = make('巴哈姆特', 3271, skills=(3267, 3268, 3270, 3271))
        c.m['gangqi_targets'] = {'0': 2, '1': 1}
        c.l.update(shanzhi=4, tengjiao_prio=1)
        self.assertEqual(c.s.priority + c.plugin.priority_bonus(c.g, 0, c.p, c.m, c.s), 12)
        c.first = False
        c.g.hurt[0] = 800
        for power, expected in ((0, 0), (100, 35), (600, 180)):
            c.g.hurt_power[0] = power
            c.power = c.s.power
            c.plugin.skill_3271(c)
            self.assertEqual(c.power - c.s.power, expected)

    def test_tengjiao_overflow_each_capped_and_no_overflow_deletes(self):
        c = make('巴哈姆特', 3269)
        c.m.update(gangqi=4, gangqi_targets={'0': 2})
        c.output, c.out['base_power'] = 700, 150
        c.strike, c.delete = Mock(), Mock()
        c.plugin.on_cast_after(c)
        self.assertEqual(c.strike.call_args_list, [call(120, bypass=True)] * 2)
        c.u.hp = 20
        c.plugin.on_cast_after(c)
        c.delete.assert_called_once_with(1, [1])


class Hafyote(unittest.TestCase):
    def test_fuying_extra_charge_streak_and_reset(self):
        c = make('海芙约忒', 3016)
        c.out['check'] = {'hit': True}
        for prev, remaining in ((None, 10), (2, 9), (2, 7), (1, 7), (2, 6)):
            c.l['previous_cast'] = prev
            c.plugin.skill_3016(c)
            self.assertEqual(c.own[2], remaining)

    def test_fuying_stored_damage_only_on_hit_and_both_effects_on_miss(self):
        for hit in (False, True):
            c = make('海芙约忒', 3016)
            c.m['fuying_stored'] = {'power': 100, 'mult': '1'}
            c.out['check'] = {'hit': hit}
            c.g.apply_status = Mock(return_value='免疫')
            c.strike = Mock()
            c.plugin.skill_3016(c)
            self.assertEqual(c.strike.called, hit)
            self.assertNotIn('fuying_stored', c.m)
            self.assertEqual(c.l['fuying_record_turn'], c.turn)
            self.assertIn('zero_next_power', c.r)
            self.assertEqual(c.g.common_field(), '阴雨')

    def test_tianhe_shield_and_exact_half_after_drain(self):
        for hp, shield, bonus, pp in ((140, 400, 60, 1), (141, 100, 30, 0)):
            c = make('海芙约忒', 3046)
            c.v.shield, c.u.hp, c.u.maximum = shield, hp, 400
            c.own[1] = 0
            c.plugin.skill_3046(c)
            self.assertEqual((c.power - c.s.power, c.own[1]), (bonus, pp))

    def test_yuanyun_damage_bonus_ceiling_and_element(self):
        for rage, expected in ((50, 112), (200, 120), (300, 120)):
            c = make('海芙约忒', 3046, talent=48)
            c.m['nuqi'] = rage
            c.l.update(yuanyun=6, yuanyun_50=True)
            c.plugin.on_attack_scale(c)
            self.assertEqual(c.scale, expected)
            c.v.types = ('神草',)
            c.plugin.on_attack_scale(c)
            self.assertEqual(c.scale, expected)

    def test_lingxu_heal_and_overflow_cap_before_spending(self):
        c = make('海芙约忒', 3044, talent=48, bench=2)
        c.l['cast_start_zhanyi'] = c.m['zhanyi'] = 5
        c.a.members[1].hp = 10
        c.splash = Mock()
        c.plugin.on_cast_passive(c)
        self.assertEqual((c.a.members[1].hp, c.m['zhanyi']), (130, 4))
        c.splash.assert_called_once_with(120)

    def test_feixing_failed_field_without_eligible_moves(self):
        for skills, bonus in (((3044, 3046, 3047), 0), ((3044, 3016, 3046, 3047), 50)):
            c = make('海芙约忒', 3047, skills=skills)
            c.field = Mock(return_value=False)
            c.plugin.skill_3047(c)
            self.assertEqual(c.m.get('nuqi', 0), bonus)


class FrostThorn(unittest.TestCase):
    def test_zhensha_uses_base_priority_and_restores_once(self):
        for slot, expected in ((0, 1), (1, 0)):
            c = make('审判者霜刺', 4004)
            c.g.selected[1] = slot
            c.own[:] = [1] * 4
            c.plugin.skill_4004(c)
            self.assertEqual(c.own, [1 + expected] * 4)
            self.assertEqual(c.l['zhensha_extra'], bool(expected))
            self.assertEqual(c.g.common_field() == '曙光', bool(expected))
            c.follow = True
            c.plugin.skill_4004(c)
            self.assertEqual(c.own, [1 + expected] * 4)


if __name__ == '__main__':
    unittest.main()
