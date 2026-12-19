"""白名单只包含独立函数、数据和配置检查，禁止误调用对局方法。"""
from unittest import TestLoader,TextTestRunner
from unittest.mock import patch
from contextlib import ExitStack
from arena import Arena
from game import Game
from lifecycle import Battle

CASES="""
test_core_values
test_panel_p0
test_affinity_p1
test_damage_p2
test_hp_p3
test_pp_p4
test_rules.Tests.test_events
test_rules.Tests.test_book
test_rules.Tests.test_tie
test_rules.Tests.test_conflict
test_turn_p5
test_stage_p61
test_status_p62
test_field_p63
test_protection_p64
test_special_p65
test_rules.Tests.test_loss
test_rules.Tests.test_duration
test_rules.Tests.test_limit
test_replay.Review.test_thresholds
test_replay.Review.test_limits
test_replay.Review.test_conflict
test_replay.Review.test_invalid
test_replay.Review.test_expel
test_replay.Review.test_no_sleep_guess
test_three.ThreeTests.test_protected_pp
test_effects.Effects.test_protected
test_effects.Effects.test_group
test_effects.Effects.test_tie
test_rules.Tests.test_pp
test_rules.Tests.test_spend
test_rules.Tests.test_empty
test_rules215
test_rules214
test_rules213
test_rules212
test_rules211
test_rules210
test_rules29
test_rules28
test_accuracy
test_lifecycle.HP
test_arena.Configuration.test_panel_migration
test_arena.Configuration.test_same_as_d26
test_arena.Configuration.test_stat_order
test_arena.Configuration.test_gear_fields
test_arena.Configuration.test_equipment_panel
test_arena.Configuration.test_equipment_validation
test_arena.Configuration.test_unfinished_bond
test_arena.Configuration.test_validation
test_arena.Configuration.test_intimacy_points
test_arena.Configuration.test_intimacy_limits
test_rules.Tests.test_floor
test_rules.Tests.test_roll
test_rules.Tests.test_multipliers
test_rules.Tests.test_reverse
test_rules.Tests.test_gale
test_rules.Tests.test_mist
test_effects.Effects.test_pressure
test_effects.Effects.test_cost
test_effects.Effects.test_induced
test_effects.Effects.test_overwrite
test_effects.Effects.test_seal
test_effects.Effects.test_sure
test_effects.Effects.test_late
test_audit.Audit.test_stage_limit
test_audit.Audit.test_negative_immunity
test_audit.Audit.test_lock
test_audit.Audit.test_reset
test_audit.Audit.test_cleanse
test_audit.Audit.test_crit
test_audit.Audit.test_burn
test_audit.Audit.test_paralysis
test_audit.Audit.test_curse
test_audit.Audit.test_parasite
test_audit.Audit.test_bind
test_audit.Audit.test_round_up_bind
test_audit.Audit.test_poison
test_audit.Audit.test_sunlight
test_audit.Audit.test_lock_field
test_audit.Audit.test_rounding
test_audit.Audit.test_weather
test_audit.Audit.test_stacked
test_audit.Audit.test_shield_before_cap
test_audit.Audit.test_transfer
test_audit.Audit.test_keep
test_audit.Audit.test_bypass
test_audit.Audit.test_negative
test_audit.Audit.test_wrap
test_audit.Audit.test_invalid
test_effects.Effects.test_reflect
test_effects.Effects.test_pierce
test_effects.Effects.test_redirect_immunity
test_effects.Effects.test_cleanse
test_effects.Effects.test_class
test_effects.Effects.test_lock
test_effects.Effects.test_clear
test_effects.Effects.test_local
test_effects.Effects.test_inactive
test_effects.Effects.test_partial
"""

if __name__=='__main__':
    with ExitStack() as stack:
        for cls,method in [(Game,'step'),(Game,'_advance'),(Arena,'step'),(Arena,'replay'),(Game,'replay'),(Battle,'play')]:
            stack.enter_context(patch.object(cls,method,side_effect=AssertionError('禁止启动对局或回放')))
        for module in ('lifecycle','replay'):
            stack.enter_context(patch(module+'.review_round',side_effect=AssertionError('禁止执行回合')))
        suite=TestLoader().loadTestsFromNames(CASES.split())
        def case_ids(group):
            for case in group:
                if hasattr(case,'id'):yield case.id()
                else:yield from case_ids(case)
        names=list(case_ids(suite))
        if len(names)!=len(set(names)):raise ValueError('白名单中有重复测试')
        result=TextTestRunner().run(suite)
        raise SystemExit(int(not result.wasSuccessful()))


