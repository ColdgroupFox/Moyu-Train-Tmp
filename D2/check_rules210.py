"""白名单只包含独立函数、数据和配置检查，禁止误调用对局方法。"""
from unittest import TestLoader,TextTestRunner
from unittest.mock import patch
from contextlib import ExitStack
from arena import Arena
from game import Game
from lifecycle import Battle

CASES="""
test_rules210
test_rules29
test_rules28
test_accuracy
test_lifecycle.HP
test_arena.Configuration.test_same_as_d26
test_arena.Configuration.test_stat_order
test_arena.Configuration.test_gear_fields
test_arena.Configuration.test_unfinished_bond
test_arena.Configuration.test_validation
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
        result=TextTestRunner().run(suite)
        raise SystemExit(int(not result.wasSuccessful()))


