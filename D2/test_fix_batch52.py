"""Batch 52 · 三宠脚本、自动续段、场上与离场边界。"""
import unittest
from dataclasses import replace
from unittest.mock import Mock, call

import ladder
from extensions214 import cast_ground
from phases import tick_durations
from segments import segment


def make(name, sid, *, follow=False, skills=None, **stats):
    pet = replace(ladder.load(name, skills=skills), **stats)
    foe = replace(ladder.load(ladder.TEA), awake=False)
    g = ladder.LadderGame([[pet, ladder.load(ladder.INK)], [foe, ladder.load(ladder.INK)]], seed=52)
    g.turn, g.before, g.first, g.hurt = 1, [0, 0], 0, [0, 0]
    skill = next(s for s in pet.skills if s.sid == sid)
    g.selected = [pet.skills.index(skill), 1]
    return ladder.Cast(g, g.battle, 0, skill, follow, 1)


def switch(g, side, slot=1):
    t = g.battle.teams[side]
    old, t.active = t.active, slot
    g.enter(side, old, g.turn)


def nog(sid, **kw):
    if sid == 2686:
        kw['skills'] = (2682, 2683, 2684, 2686)
    return make('诺格佩勒', sid, **kw)


def dawn(sid, *, awake=False, follow=False):
    c = make('破晓凯瑞尔', sid, follow=follow)
    c.m['dawn_awake'] = awake
    return c


class Nogpele(unittest.TestCase):
    def test_curse_passive_requires_qianming_and_absent_sanity_counts_as_four(self):
        c = nog(2683, skills=(2683, 2684, 2685, 2686))
        self.assertFalse(c.g.immune(0, '诅咒'))
        self.assertEqual(c.plugin._sanity(c.g, 0, c.p, 0), 4)
        self.assertTrue(nog(2682, awake=False).g.immune(0, '诅咒'))

    def test_blood_converts_only_after_revive_or_berserk(self):
        c = nog(2683)
        c.s = replace(c.s, element='普通')
        params = lambda: c.plugin.on_attack_params(c).get('skill_element')
        self.assertIsNone(params())
        c.own[0] = 0
        self.assertEqual(params(), '神火')
        c.own[0], c.m['revived'] = 4, True
        self.assertEqual(params(), '神火')
        c.p = replace(c.p, awake=False)
        self.assertIsNone(params())

    def test_segments_fixed_mixed_and_godfire_exception(self):
        for power, amount, extra, element, expected in (
            (False, 110, 0, '神火', 70), (True, 20, 90, '火', 70),
            (True, 100, 60, '神火', 120), (True, 110, 0, '神火', 110),
            (True, 100, 60, '火', 120),
        ):
            with self.subTest(power=power, element=element, amount=amount):
                c = nog(2682)
                res = segment(c.g, 0, amount, power=power, source=1, extra=extra, skill_element=element)
                self.assertEqual(res['hp_loss'], expected)

    def test_qianming_overrides_not_stacks_with_blood(self):
        for awake in (False, True):
            c = nog(2682, awake=awake)
            c.plugin.skill_2682(c)
            for pp in (4, 2, 0):
                c.own[0] = pp
                self.assertEqual(segment(c.g, 0, 120, source=1)['hp_loss'], 80 - 15 * pp)

    def test_revival_clears_only_control(self):
        c = nog(2682)
        c.u.ticks.update({'睡眠': 2, '中毒': 3})
        c.u.deep_sleep = True
        segment(c.g, 0, c.u.maximum + 100, source=1)
        self.assertEqual(c.u.ticks, {'中毒': 3})
        self.assertFalse(c.u.deep_sleep)
        self.assertEqual(c.u.hp, c.u.maximum)
        self.assertEqual(segment(c.g, 0, 100, source=1)['hp_loss'], 0)

    def test_enhance_opponents_summon_only_while_alive_and_awake(self):
        for awake, alive in ((True, True), (False, True), (True, False)):
            for field in ('暴晒', '风林火山'):
                c = nog(2682, awake=awake)
                if not alive:
                    c.u.hp = 0
                self.assertTrue(cast_ground(c.g, 1, field, 6, True))
                self.assertEqual(c.g.enhanced_fields, [field if awake and alive else ''] * 2)

    def test_qianming_paid_pp_healing_and_recovery(self):
        for pp in range(4):
            c = nog(2682)
            c.own[:] = [pp, 1, 0, 1]
            c.u.hp = 100
            c.heal = Mock()
            c.g.heal = Mock()
            c.plugin.skill_2682(c)
            maximum = c.u.maximum
            c.heal.assert_called_once_with(maximum * (60, 40, 20, 10)[pp] // 100
                                           + ((maximum - 100) // 4 if pp >= 2 else 0))
            self.assertEqual(c.own, [[4, 3, 1, 2], [4, 2, 1, 2], [4, 1, 0, 1], [4, 1, 0, 1]][pp])
            if not pp:
                c.g.heal.assert_called_once_with(0, c.p.skills[1].priority, source='真实回血')
            else:
                c.g.heal.assert_not_called()

    def test_berserk_without_blood_and_no_drain_on_follow(self):
        c = nog(2683, awake=False, follow=True)
        c.own[0] = 1
        c.plugin.on_post_follow_clear(c)
        self.assertEqual(c.own[0], 1)
        c.follow = False
        c.plugin.on_post_follow_clear(c)
        self.assertEqual(c.own[0], 0)
        self.assertEqual(c.g.apply_status(0, '睡眠', source=1), '免疫')

    def test_xiting_uses_panel_first_and_opposite_on_follow(self):
        for attack, magic in ((301, 300), (300, 300), (299, 300)):
            for follow in (False, True):
                c = nog(2683, attack=attack, magic=magic, follow=follow)
                c.u.stages['魔攻' if attack >= magic else '攻击'] = 6
                self.assertEqual(c.plugin.on_attack_params(c)['force_magic'], (magic > attack) != follow)

    def test_xiting_new_target_cleanses_status_only_and_repeat_curses(self):
        c = nog(2683)
        c.u.ticks['中毒'] = 2
        c.u.stages['防御'] = -1
        c.v.stages.update({'魔攻': 2, '防御': 2, '速度': -1})
        c.heal, c.status = Mock(), Mock()
        c.plugin.skill_2683(c)
        self.assertFalse(c.u.ticks)
        self.assertEqual(c.u.stages['防御'], -1)
        c.heal.assert_called_once_with(c.u.maximum * 30 // 100)
        self.assertEqual(c.v.stages.get('魔攻', 0), 0)
        c.plugin.skill_2683(c)
        c.status.assert_called_once_with('诅咒')
        c.follow, c.field = True, Mock()
        c.plugin.skill_2683(c)
        self.assertEqual(c.v.stages.get('防御', 0), 0)
        c.plugin.skill_2683(c)
        self.assertEqual(c.v.stages.get('速度', 0), 0)
        self.assertEqual(c.field.call_args_list, [call('风林火山', 5), call('暴晒', 5)])

    def test_ruomu_eligible_first_and_empty_nonfirst(self):
        for before, after in (
            ([0, 0, 2, 1], [0, 2, 3, 1]), ([2, 3, 2, 0], [2, 4, 2, 1]),
            ([2, 10, 2, 3], [2, 10, 2, 3]), ([1, 1, 2, 3], [1, 3, 2, 3]),
        ):
            c = nog(2684)
            c.own[:] = before
            c.g.apply_status = Mock(return_value='免疫')
            c.plugin.skill_2684(c)
            self.assertEqual(c.own, after)
            self.assertEqual(c.v.rates('减疗'), [25])

    def test_ruomu_same_type_uses_actual_deleted_and_clears_on_either_switch(self):
        for side in (0, 1):
            c = nog(2684)
            c.l['previous_cast'] = 1
            c.own[0], c.enemy[1] = 2, 3
            c.strike, c.heal = Mock(), Mock()
            c.plugin.skill_2684(c)
            c.strike.assert_called_once_with(105)
            c.heal.assert_called_once_with(105)
            self.assertEqual(c.r['ruomu_down']['1'], (20, 3))
            switch(c.g, side)
            self.assertNotIn('ruomu_down', c.g.memory[1][0]['local'])

    def test_ruomu_blind_stays_after_switch(self):
        c = nog(2684)
        c.g.selected[1] = 0
        c.plugin.skill_2684(c)
        switch(c.g, 0)
        switch(c.g, 1)
        self.assertEqual(c.n['blind'], {'0': 3})

    def test_jiangming_weight_max_and_lock(self):
        c = nog(2685)
        c.u.stages.update({'攻击': 1, '防御': -2})
        c.a.lock_stage('防御', duration=1)
        c.v.stages['速度'] = 3
        c.plugin.skill_2685(c)
        self.assertEqual(c.u.stages.get('攻击', 0), 0)
        self.assertEqual(c.u.stages['防御'], -2)
        self.assertEqual(c.v.stages['防御'], -3)

    def test_jiangming_failure_and_holy_exception(self):
        for holy, amount in ((False, 0), (False, 1), (True, 1)):
            c = nog(2685, attack=500, magic=400)
            c.delete, c.field = Mock(), Mock()
            c.d.lock_stage('防御', holy=holy, duration=2)
            if amount:
                c.u.stages['速度'] = -1
            c.plugin.skill_2685(c)
            self.assertEqual(c.power, c.s.power + (10 if not holy and not amount else 0))
            self.assertEqual(bool(c.out.get('force_crit')), not holy and bool(amount))
            self.assertEqual(c.field.called, not holy)
            self.assertEqual(c.delete.call_args_list, [call(1), call(1)])

    def test_jindeng_basic_then_bonus_and_no_lowering(self):
        for mag, initial, neg, expected in (
            (300, 0, 2, 3), (300, 1, 1, 2), (300, 2, 0, 2),
            (500, 1, 0, 2), (500, 2, 2, 3), (500, 4, 2, 4),
        ):
            c = nog(2686, attack=400, magic=mag)
            c.u.stages.update({'魔攻': initial, '防御': -neg})
            c.delete = Mock()
            c.plugin.skill_2686(c)
            self.assertEqual(c.u.stages.get('魔攻', 0), expected)
            self.assertEqual('dodge' in c.l, bool(neg))
            self.assertEqual(c.delete.called, mag > 400)

    def test_jindeng_stacks_two_deletions_with_extra_strike_and_drain_cap(self):
        c = nog(2686, attack=300, magic=400)
        c.own[0], c.v.immune_down, c.output = 0, True, 600
        c.strike, c.heal, c.delete = Mock(), Mock(), Mock()
        c.plugin.skill_2686(c)
        c.plugin.on_cast_after(c)
        self.assertEqual(c.delete.call_args_list, [call(1), call(1)])
        c.heal.assert_called_once_with(180)
        self.assertGreater(c.strike.call_args.args[0], 0)
        self.assertEqual(c.strike.call_args.kwargs, {'skill_element': '神火'})

    def test_jiangming_locked_changes_alone_do_not_count_as_cleansed(self):
        c = nog(2685, attack=300, magic=400)
        c.u.stages['攻击'] = 3
        c.a.lock_stage('攻击', duration=1)
        c.delete = Mock()
        c.plugin.skill_2685(c)
        self.assertEqual(c.u.stages['攻击'], 3)
        self.assertEqual(c.v.stages['防御'], -1)
        c.delete.assert_not_called()


class Kariel(unittest.TestCase):
    def test_shield_refresh_and_pp_on_midway_awakening(self):
        c = dawn(2103, awake=True, follow=True)
        c.own[:] = [0, 2, 4, 5]
        c.u.shield = 24
        c.heal = Mock()
        c.plugin.skill_2103(c)
        self.assertEqual((c.u.shield, c.own), (120, [0, 3, 5, 6]))
        c.heal.assert_called_once_with(c.u.maximum // 5)
        c.u.shield = 7
        c.m['dawn_awake'] = False
        c.l['yuntao_weather_fail'] = True
        c.strike = Mock()
        c.plugin.skill_2103(c)
        self.assertEqual(c.u.shield, 120)
        c.strike.assert_called_once_with(c.v.maximum * 15 // 100)

    def test_zhuoxia_curse_success_and_failure(self):
        for res, success in [('已记录', True), ('免疫', False), ('失败', False)]:
            c = dawn(2106)
            c.g.apply_status = Mock(return_value=res)
            c.own[:] = [0, 1, 2, 3]
            c.delete = Mock()
            c.plugin.skill_2106(c)
            self.assertEqual(c.g.common_field(), '曙光')
            self.assertEqual(c.g.board.sides[0].left, 6)
            self.assertEqual(c.own, [0, 1, 2, 3] if success else [0, 2, 2, 4])
            c.follow, c.field = True, Mock()
            c.plugin.skill_2106(c)
            c.field.assert_not_called()
            self.assertEqual(c.delete.call_args_list, [call(2), call(2 if success else 1)])

    def test_zhuoxia_awake_defence_before_count_and_double_heal(self):
        c = dawn(2106, awake=True)
        c.v.stages.update({'防御': -2, '闪避': 3, '攻击': -2})
        c.own[3] = 4
        c.g.apply_status = Mock(return_value='免疫')
        c.heal, c.strike, c.field = Mock(), Mock(), Mock()
        c.plugin.skill_2106(c)
        self.assertEqual((c.v.stages['防御'], c.own[3]), (1, 5))
        c.strike.assert_not_called()
        c.heal.assert_not_called()
        c.follow = True
        for before in (0, 3):
            c.v.stages['防御'] = before
            c.plugin.skill_2106(c)
            self.assertEqual(c.v.stages['防御'], max(1, before))
        self.assertEqual(c.strike.call_args_list, [call(60)] * 2)
        self.assertEqual(c.heal.call_args_list, [call(120)] * 2)
        c.field.assert_not_called()
        c.g.apply_status.assert_called_once()

    def test_liuhui_normal_damage_then_clear(self):
        for stages, percent in (({}, 18), ({'魔攻': -1}, 8), ({'防御': 2}, 8)):
            c = dawn(2105)
            c.u.stages['攻击'] = -3
            c.v.stages.update(stages)
            c.strike = Mock()
            c.plugin.skill_2105(c)
            self.assertEqual(c.u.stages['攻击'], 3)
            self.assertEqual(c.v.stages, stages)
            c.strike.assert_called_once_with(c.v.maximum * percent // 100)
            c.plugin.on_cast_after(c)
            self.assertFalse(any(c.v.stages.values()))

    def test_liuhui_awake_power_and_reduction_window(self):
        c = dawn(2105, awake=True)
        c.v.stages.update({'防御': 3, '攻击': 4, '闪避': -4})
        c.own[:] = [0, 1, 0, 1]
        c.heal, c.delete = Mock(), Mock()
        c.plugin.skill_2105(c)
        self.assertEqual(c.power, 165 + 60 + 420)
        self.assertTrue(c.out['force_crit'])
        self.assertEqual(c.v.stages['防御'], -3)
        c.heal.assert_not_called()
        c.delete.assert_not_called()
        c.output = 485
        c.plugin.on_cast_after(c)
        c.heal.assert_called_once_with(121)
        c.delete.assert_called_once_with(2)
        self.assertEqual(segment(c.g, 0, 100, power=True, extra=40, source=1)['hp_loss'], 110)
        tick_durations(c.l, c.k, c.turn + 1)
        self.assertEqual(segment(c.g, 0, 100, power=True, extra=40, source=1)['hp_loss'], 140)

    def test_liuhui_delete_check_after_inversion_or_clear(self):
        for field, defence, expected in ((False, 0, 1), (True, 0, 2), (False, 2, 2)):
            c = dawn(2105, awake=True)
            if field:
                c.field('曙光', 6, True)
            if defence:
                c.v.stages['防御'] = defence
            c.delete = Mock()
            c.plugin.skill_2105(c)
            self.assertEqual(c.power, 165)
            c.plugin.on_cast_after(c)
            c.delete.assert_called_once_with(expected)
            switch(c.g, 0)
            self.assertNotIn('liuhui_reduce', c.g.memory[0][0]['local'])


class Salem(unittest.TestCase):
    def test_aria_order_and_base_resistance_cap(self):
        for resist, expected in ((400, 80), (701, 120)):
            c = make('塞勒姆', 3813)
            c.q = replace(c.q, resist=resist)
            c.v.stages['魔防'] = -2
            events = []
            c.power_hit = lambda power: events.append('威力')
            c.strike = lambda n: events.append(n)
            c.run()
            self.assertEqual(events, ['威力', expected])

    def test_aria_no_extra_fixed_on_ko_or_follow(self):
        for follow in (True, False):
            c = make('塞勒姆', 3813, follow=follow)
            c.strike = Mock()
            c.plugin.skill_3813(c)
            self.assertEqual(c.power, c.s.power + (40 if follow else 0))
            if not follow:
                c.v.hp = 0
            c.plugin.on_cast_after(c)
            c.strike.assert_not_called()

    def test_chunbai_normal_timeout_and_late_exit(self):
        c = make('塞勒姆', 1581, skills=(3810, 3811, 3813, 1581))
        c.run()
        self.assertEqual(len(c.d.stage_locks), 7)
        for _ in range(5):
            c.d.tick_locks()
        switch(c.g, 0)
        self.assertFalse(c.d.stage_locks)

    def test_chunbai_caster_then_target_exit_preserves_other_sources(self):
        c = make('塞勒姆', 1581, skills=(3810, 3811, 3813, 1581))
        c.run()
        c.d.lock_stage('速度', holy=True, duration=9, source='other')
        switch(c.g, 0)
        for _ in range(6):
            c.d.tick_locks()
            c.a.tick_locks()
        self.assertFalse(c.a.stage_locks)
        self.assertIn('攻击', c.v.locks)
        self.assertEqual(c.d.stage_locks['速度']['left'], 3)
        switch(c.g, 1)
        self.assertEqual(list(c.d.stage_locks), ['速度'])
        self.assertNotIn('攻击', c.d.front.locks)
        self.assertIn('速度', c.d.front.holy_locks)


if __name__ == '__main__':
    unittest.main()
