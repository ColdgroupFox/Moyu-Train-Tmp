"""Batch 51：三个插件的分支和退场边界。"""
import unittest
from dataclasses import replace
from unittest.mock import Mock, call

import ladder
from pets.common_skills import _after_1768, skill_1768
from timing import pressures, pressure_expire

QUEEN = '翡翠皇后'
DRAGON = '戮影龙皇'
ELENA = '圣湮伊莱娜'


def cast(name, sid, *, skills=None, follow=False):
    pet = ladder.load(name, skills=skills)
    # 泷景可正常被束缚、沉睡。免疫组另设防控，避免携带技能干扰。
    foe = replace(ladder.load(ladder.TEA), awake=False)
    g = ladder.LadderGame([[pet, ladder.load(DRAGON), foe], [foe, ladder.load(ladder.INK)]], seed=51)
    g.turn = 1
    s = next(x for x in pet.skills if x.sid == sid)
    g.selected = [pet.skills.index(s), 1]
    g.first = 0
    g.before = [0, 0]
    g.hurt = [0, 0]
    return ladder.Cast(g, g.battle, 0, s, follow, 1)


def switch(g, side, slot):
    team = g.battle.teams[side]
    old = team.active
    team.active = slot
    g.enter(side, old, g.turn)


class QueenTests(unittest.TestCase):
    def test_juqi_last_turn_heals_living_without_enemy(self):
        c = cast(QUEEN, 3309)
        c.plugin.skill_3309(c)
        c.u.hp, c.a.members[1].hp, c.a.members[2].hp = 100, 120, 0
        c.v.hp = 0
        for amount in (71, 96, 120, 122, 202):
            c.plugin.on_segment_post(c.g, 0, c.p, c.m, {'hp_loss': amount})
        for _ in range(4):
            c.g.turn += 1
            c.g.tick_slot(0, c.k, Mock())
        self.assertEqual(c.u.hp, 100)
        c.g.turn += 1
        c.g.tick_slot(0, c.k, Mock())
        self.assertEqual([x.hp for x in c.a.members], [313, 333, 0])
        c.plugin.on_segment_post(c.g, 0, c.p, c.m, {'hp_loss': 100})
        c.g.turn += 1
        c.g.tick_slot(0, c.k, Mock())
        self.assertEqual(c.u.hp, 313)
        self.assertNotIn('juqi_taken', c.l)

    def test_juqi_recast_clears_record(self):
        c = cast(QUEEN, 3309)
        c.l['juqi_taken'] = 400
        c.plugin.skill_3309(c)
        self.assertEqual(c.l['juqi_taken'], 0)
        enemy = c.v.hp
        c.l['juqi_taken'] = 100
        c.plugin.on_duration_tick(c.g, 0, c.p, c.m, 'juqi', 1, c.k, Mock())
        self.assertEqual(c.v.hp, enemy)

    def test_yinli_fourth_switch_no_shield(self):
        c = cast(QUEEN, 3309)
        c.b.expel = Mock()
        for _ in range(3):
            c.plugin._trigger_yinli(c.g, 0, 0, c.p, c.m)
            self.assertEqual(c.m.pop('yinli_pending_shield'), 100)
        c.plugin._trigger_yinli(c.g, 0, 0, c.p, c.m)
        self.assertNotIn('yinli_pending_shield', c.m)
        self.assertEqual(c.b.expel.call_count, 3)

    def test_qibu_current_lost_and_cap(self):
        c = cast(QUEEN, 3310, follow=True)
        c.strike = Mock()
        c.u.hp = 1
        c.v.maximum = 500
        for hp, expected in [(500, 100), (300, 60), (250, 50), (50, 90)]:
            c.v.hp = hp
            c.plugin.skill_3310(c)
            c.strike.assert_called_with(expected)
            self.assertEqual(c.l['qibu_reflect_turn'], c.turn)
        c.v.hp = c.v.maximum = 900
        c.first = False
        c.delete = Mock()
        c.a.members[1].hp = 10
        c.plugin.skill_3310(c)
        c.strike.assert_called_with(120)
        c.delete.assert_called_once_with(1, [1])
        self.assertEqual(c.a.members[1].hp, 90)

    def test_aroma_miss_still_boosts_and_sleeps(self):
        c = cast(QUEEN, 1948, skills=(1948, 3309))
        c.m['blind'] = {'0': 1}
        c.v.stages['速度'] = 2
        hp = c.v.hp
        res = c.run()
        self.assertFalse(res['check']['hit'])
        self.assertEqual(c.v.hp, hp)
        self.assertTrue(c.v.deep_sleep)
        self.assertEqual(c.v.stages['速度'], 2)
        self.assertEqual((c.u.stages['防御'], c.u.stages['魔防']), (2, 2))

    def test_aroma_only_reset_on_immunity_and_respect_lock(self):
        for locked in (True, False):
            c = cast(QUEEN, 1948, skills=(1948,))
            c.r['immune'] = 99
            c.v.locked = locked
            c.v.stages.update(攻击=2, 速度=-1)
            c.plugin.skill_1948(c)
            self.assertEqual(c.v.stages.get('攻击', 0), 2 if locked else 0)
            self.assertEqual(c.v.stages['速度'], -1)

    def test_taishan_hit_and_field_branches(self):
        c = cast(QUEEN, 1768)
        c.u.stages.update(魔攻=5, 防御=4)
        c.delete, c.heal, c.strike, c.splash = Mock(), Mock(), Mock(), Mock()
        skill_1768(c)
        self.assertEqual(c.power, 420)
        c.delete.assert_called_once_with(2)
        c.g.common_field = Mock(return_value='沃土')
        c.output = 101
        _after_1768(c)
        c.strike.assert_called_once_with(30)
        c.heal.assert_called_once_with(c.u.maximum // 5)
        c.splash.assert_not_called()
        c.g.common_field.return_value = ''
        _after_1768(c)
        c.splash.assert_called_once_with(30)
        c.g.common_field.return_value = '沃土'
        c.output = 0
        _after_1768(c)
        self.assertEqual(c.heal.call_count, 2)


class DragonTests(unittest.TestCase):
    def test_huaxian_dragon_on_field_not_full(self):
        c = cast(DRAGON, 2969)
        for m in c.a.members:
            m.hp = 100
        c.l['huaxian'] = c.turn
        self.assertEqual(c.plugin.on_segment_after_merge(c.g, 0, c.p, c.m, 200, None)[0], 150)
        c.plugin.on_segment_post(c.g, 0, c.p, c.m, {})
        self.assertEqual([m.hp for m in c.a.members], [135, 150, 135])

    def test_shalu_compares_after_healing(self):
        for hp, amt, splash in [(350, 120, False), (300, 135, False), (299, 95, True)]:
            c = cast(DRAGON, 2970)
            c.u.maximum = c.v.maximum = 500
            c.u.hp, c.v.hp = 150, hp
            c.strike, c.splash = Mock(), Mock()
            c.plugin.skill_2970(c)
            self.assertEqual(c.u.hp, 300)
            c.strike.assert_called_once_with(amt)
            self.assertEqual(c.splash.call_args_list, [call(amt)] if splash else [])

    def test_shalu_counter_excludes_own_slot(self):
        c = cast(DRAGON, 2970, skills=(2970, 2969, 2971, 2965))
        c.m['blind'] = {'0': 1}
        self.assertTrue(c.check())
        c.plugin.skill_2970(c)
        c.own[:] = [1]*4
        c.enemy[:] = [4]*4
        opp = ladder.Cast(c.g, c.b, 1, c.q.skills[1], False, 0)
        c.plugin.on_cast_reaction(opp, False)
        opp.out['check'] = {'display_miss': True}
        c.plugin.on_cast_reaction(opp, True)
        self.assertEqual(c.own, [1]*4)
        opp.out['check'] = {'display_miss': False}
        c.plugin.on_cast_reaction(opp, True)
        self.assertEqual(c.own, [1, 2, 2, 2])
        self.assertEqual(c.enemy, [3]*4)

    def test_shalu_leave_clears_cost_not_tear(self):
        for side in [0, 1]:
            c = cast(DRAGON, 2970)
            c.strike, c.splash, c.heal = Mock(), Mock(), Mock()
            c.plugin.skill_2970(c)
            self.assertEqual(pressures(c.l, [1, 0], '火'), [(3, True)])
            self.assertEqual(pressures(c.l, [1, 0], '龙'), [(3, False)])
            switch(c.g, side, 1)
            switch(c.g, side, 0)
            c.l = c.m['local']
            self.assertFalse(pressures(c.l, [1, 0], '火'))
            self.assertFalse(c.r.get('pressure'))
            self.assertEqual(c.m['tear_targets'], [0])
            c.plugin.skill_2970(c)
            self.assertEqual(c.m['tear_targets'], [0])
            c.heal.assert_called_with(c.u.maximum * (30 if side == 0 else 20) // 100)


class ElenaTests(unittest.TestCase):
    def test_contact_reset_both_sides_and_permanent_marks(self):
        for side in (0, 1):
            c = cast(ELENA, 2437)
            c.l['cast_hit'] = False
            for _ in range(2):
                c.plugin.on_cast_passive(c)
            switch(c.g, side, 1)
            switch(c.g, side, 0)
            c.l = c.m['local']
            c.plugin.on_cast_passive(c)
            self.assertFalse(c.m.get('attr_marks'))
            c.plugin.on_cast_passive(c)
            c.plugin.on_cast_passive(c)
            self.assertEqual(set(c.m['attr_marks']), set(c.v.types))
            self.assertEqual(c.plugin._mark_power_bonus(c.m, c.turn), 0)
            switch(c.g, side, 1)
            self.assertGreater(c.plugin._mark_power_bonus(c.m, c.turn + 1), 0)

    def test_xijie_four_splashes_one_bloodline_count(self):
        c = cast(ELENA, 2434)
        c.g.common_field = Mock(return_value='铁壁')
        c.strike, c.splash = Mock(), Mock()
        c.own[:] = [0, 0, 2, 3]
        c.u.hp = c.u.maximum
        c.v.hp = c.v.maximum - 150
        for i in range(4):
            c.follow = i > 0
            c.plugin.skill_2434(c)
        self.assertEqual(c.own, [0, 1, 2, 3])
        self.assertEqual(c.splash.call_args_list, [call(27)] + [call(34)]*3)
        self.assertEqual(c.l['type_hits'], {'0': 1})
        self.assertEqual(c.strike.call_args_list, [call(20)] + [call(30)]*3)

    def test_xijie_damage_or_no_iron_once_and_threshold(self):
        for field, hurt in [('',0), ('铁壁',1), ('',1)]:
            c = cast(ELENA, 2434)
            c.g.common_field = Mock(return_value=field)
            c.g.hurt[0] = hurt
            c.strike, c.splash = Mock(), Mock()
            c.own[:] = [1]*4
            c.u.maximum = c.u.hp = 1000
            c.plugin.skill_2434(c)
            self.assertEqual(c.own, [2,1,2,2])
            c.u.hp = 300
            c.follow = True
            c.plugin.skill_2434(c)
            c.strike.assert_called_with(200)
            c.splash.assert_not_called()

    def test_jinmie_bind_failure_locks_hit_or_miss(self):
        for miss in (True, False):
            c = cast(ELENA, 2435)
            c.r['immune'] = 99
            c.v.stages['速度'] = 1
            c.strike = Mock()
            if miss:
                c.plugin.on_cast_miss(c)
            else:
                c.plugin.skill_2435(c)
                c.plugin.on_cast_after(c)
            self.assertEqual(c.v.stages.get('速度', 0), int(miss))
            c.strike.assert_not_called()
            switch(c.g, 1, 1)
            switch(c.g, 1, 0)
            self.assertEqual(c.m['locked_targets'], [0])

    def test_jinmie_success_fixed_after_power_no_lock(self):
        for miss in (True, False):
            c = cast(ELENA, 2435)
            c.strike = Mock()
            c.v.hp = c.v.maximum - 100
            if miss:
                c.plugin.on_cast_miss(c)
            else:
                c.plugin.skill_2435(c)
                c.strike.assert_not_called()
                c.v.hp -= 100
                c.plugin.on_cast_after(c)
            c.strike.assert_called_once_with(30 if miss else 60)
            self.assertFalse(c.m.get('locked_targets'))

    def test_jinmie_execution_suppresses_power_even_if_saved(self):
        for miss in (True, False):
            c = cast(ELENA, 2435)
            c.strike = Mock()
            c.v.stages['速度'] = -1
            c.plugin.on_cast_miss(c) if miss else c.plugin.skill_2435(c)
            c.strike.assert_called_once_with(9999)
            self.assertEqual(c.power, 0)
            self.assertFalse(c.m.get('locked_targets'))

    def test_tiandong_miss_keeps_status_and_only_resets_attacks(self):
        c = cast(ELENA, 2436, skills=(2436,2433))
        c.u.ticks['烧伤'] = 2
        c.u.stages.update(攻击=-1, 魔攻=2, 速度=1)
        c.v.stages.update(攻击=1, 魔攻=-2, 防御=2)
        c.m['locked_targets'] = [0]
        c.field, c.delete, c.heal = Mock(), Mock(), Mock()
        c.plugin.on_cast_miss(c)
        for p in [c.u,c.v]:
            self.assertEqual((p.stages.get('攻击', 0), p.stages.get('魔攻', 0)), (0,0))
        self.assertEqual((c.u.stages['速度'],c.v.stages['防御']), (1,2))
        self.assertIn('烧伤', c.u.ticks)
        self.assertTrue(c.g.immune(0,'恐惧'))
        self.assertFalse(c.v.rates('减疗'))
        for fn in [c.field, c.delete, c.heal]:
            fn.assert_not_called()

    def test_tiandong_fail_heal_and_locked_debuff(self):
        c = cast(ELENA, 2436, skills=(2436,2433))
        c.last = 2
        c.u.hp -= 200
        c.u.ticks['烧伤'] = 1
        c.u.stages.update(攻击=2, 魔攻=-2)
        c.v.stages.update(攻击=2, 魔攻=-2)
        c.v.locked = True
        c.m['locked_targets'] = [0]
        c.field, c.delete, c.restore = Mock(return_value=False), Mock(), Mock()
        c.plugin.skill_2436(c)
        self.assertEqual(c.u.hp, c.u.maximum - 140)
        self.assertTrue(c.g.immune(0,'恐惧'))
        self.assertNotIn('烧伤', c.u.ticks)
        self.assertEqual(c.u.stages.get('魔攻', 0), 0)
        self.assertEqual(c.v.stages['魔攻'], -2)
        self.assertEqual(c.v.rates('减疗'), [35])
        self.assertIn(['减疗','全部',35,4], c.v.modifiers.values())
        self.assertEqual(c.delete.call_args_list, [call(2,slots=[2]),call(3)])
        c.restore.assert_not_called()

    def test_tiandong_first_slot_skip_xijie_only(self):
        for skills, idx in [((2434,2433,2436),1), ((2433,2436,2434),0)]:
            c = cast(ELENA, 2436, skills=skills)
            c.field = Mock(return_value=True)
            c.heal, c.restore = Mock(), Mock()
            c.plugin.skill_2436(c)
            c.restore.assert_called_once_with(1, slots=[idx])
            c.heal.assert_called_once_with(c.p.skills[idx].priority)
            self.assertFalse(c.v.rates('减疗'))

    def test_chencai_return_is_new_no_refresh_in_place(self):
        c = cast(ELENA, 2437)
        c.plugin.skill_2437(c)
        self.assertTrue(pressure_expire(c.l, c.k, c.turn+3))
        c.plugin.skill_2437(c)
        self.assertFalse(pressures(c.l, [1,0], '火'))
        switch(c.g, 1, 1)
        switch(c.g, 1, 0)
        c.plugin.skill_2437(c)
        self.assertEqual(pressures(c.l, [1,0], '火'), [(3,True)])


if __name__ == '__main__':
    unittest.main()
