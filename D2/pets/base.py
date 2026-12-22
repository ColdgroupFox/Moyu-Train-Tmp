"""宠物插件基类与通用辅助函数。"""


def positive(p):
    return {k: n for k, n in p.stages.items() if n > 0}


def cleanse_status(p):
    """清除异常状态（尊重 no_cleanse_dot），返回实际清除的异常项数。"""
    before = len(p.ticks)
    if p.defence.get('no_cleanse_dot'):
        dots = {'中毒', '剧毒', '寄生', '烧伤', '诅咒'}
        if '睡眠' in p.ticks:
            p.deep_sleep = False
        for k in list(p.ticks):
            if k not in dots:
                p.ticks.pop(k, None)
    else:
        if '睡眠' in p.ticks:
            p.deep_sleep = False
        p.ticks.clear()
    return max(0, before - len(p.ticks))


def cleanse(p):
    cleanse_status(p)
    p.cleanse_down(force=True)


def reset(p, force=True, rule='', bypass_lock=False):
    total = 0
    for k in list(positive(p)):
        row = p.change(k, mode='reset', force=force, rule=rule, bypass_lock=bypass_lock)
        total += abs(row['old'] - row['new'])
    return total


def reset_all(p, force=True, rule='', bypass_lock=False):
    total = 0
    for k in list(p.stages):
        row = p.change(k, mode='reset', force=force, rule=rule, bypass_lock=bypass_lock)
        total += abs(row['old'] - row['new'])
    return total


def is_negative_immune(subject, local=None, turn=None):
    """目标是否处于“免疫负面强化”状态（计入普通锁强 locked/locks，排除圣光祝福 holy_locks）。"""
    if subject.immune_down or subject.has_buff('免疫负面', '双免') or subject.locked or bool(subject.locks):
        return True
    if local is not None and turn is not None:
        from phases import remaining_sustain
        if remaining_sustain(local, 'negative', turn) > 0:
            return True
    return False


def try_induce(c, turns, *, allow=True, defer_pp=True):
    """统一插件诱导入口：对齐 operations.py:145-153，条件失败时立即解除目标已有诱导。"""
    if c.i == c.j:
        old = c.g.info(1 - c.i)[1]['local']
        if old.get('induce') and old.get('induce_source') == [c.i, c.a.active, c.k]:
            old['induce_detached'] = True
        return False
    foe_sel = c.g.selected[c.j]
    if allow and foe_sel is not None and c.g.induce(c.j, foe_sel, turns, defer_pp=defer_pp):
        c.r['induce_source'] = [c.i, c.a.active, c.k]
        return True
    c.g.induce(c.j, None, 0)
    return False


class PetPlugin:
    name = ''
    default_skills = ()
    skill_pool = ()
    supplemental_skills = frozenset()
    extra_skill_meta = {}
    self_target_skills = frozenset()
    independent_skills = {}
    repeat_skills = {}
    protected_skills = frozenset()
    own_restore_exception_skills = frozenset()
    confusion_immune_skills = frozenset()
    ignore_bind_skills = frozenset()
    automatic_skills = frozenset()
    pierce_skills = frozenset()
    non_inducible_skills = frozenset()
    hide_number_skills = frozenset()
    skill_base_accuracy = {}
    skill_tips = {}
    crest = None
    talent_override = None
    default_talent = None
    innate_immunities = frozenset()

    def allowed_skills(self):
        return set(self.skill_pool or self.default_skills)

    def entry_shield(self, pet):
        return 0

    def on_enter(self, game, side, old, turn):
        pass

    def on_ally_enter(self, game, side, ally_slot, active_slot, old, turn):
        pass

    def on_foe_enter(self, game, owner_side, foe_side, entering_slot, owner_pet, owner_mem):
        pass

    def on_round_prepare(self, game, side, pet, mem):
        pass

    def on_order(self, game, side, first, subject, pet, mem):
        pass

    def on_round_end_team(self, game, side, old):
        pass

    def priority_bonus(self, game, side, pet, mem, skill):
        return 0

    def is_immune(self, game, side, pet, mem, status):
        return False

    def on_immune_block(self, game, side, pet, mem, status):
        pass

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        return main, fixed, cap

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        return n, cap

    def on_segment_rescue(self, game, side, defender, mem, saved):
        return False

    def on_segment_post(self, game, side, defender, mem, result):
        pass

    def on_splash_intercept(self, cast, n):
        return False

    def on_heal_scale(self, cast, n):
        return n

    def on_attack_params(self, cast):
        return {}

    def on_attack_scale(self, cast):
        pass

    def on_check_certain(self, cast, certain):
        return certain

    def on_cast_before_script(self, cast, hit):
        pass

    def on_before_power_hit(self, cast):
        pass

    def no_random_crit(self, cast):
        return False

    def defend_crit_mult(self, cast):
        return 100

    def crit_factor_delta(self, cast, owner_side):
        return 0

    def on_cast_miss(self, cast):
        pass

    def on_skill(self, cast, sid):
        fn = getattr(self, f'skill_{sid}', None)
        if fn is not None:
            fn(cast)
            return True
        from pets.skills import run_registered_skill
        return run_registered_skill(cast, sid)

    def status_badges(self, game, side, slot, mem):
        return []

    def on_cast_after(self, cast):
        pass

    def on_cast_passive(self, cast):
        pass

    def on_cast_ko_ally(self, cast, ally_slot, ally_mem):
        pass

    def on_cast_reaction(self, cast, hit):
        pass

    def on_power_hit_reflect(self, cast, n, result):
        pass

    def on_post_follow_clear(self, cast):
        pass

    def on_exit(self, game, side, exiting_slot, pet, mem):
        pass

    def is_skill_immune(self, game, side, pet, mem, status):
        return False

    # 仅对已验证可与瘴气叠乘的自身血脉增疗开启。
    miasma_self_boost = False

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        return 0, 0, False

    def on_heal_overflow(self, game, side, pet, mem, overflow_amount, source):
        pass

    def on_defend_params(self, cast):
        return {}

    def on_segment_pre_hit(self, game, side, defender, mem, pre_events):
        pass

    def on_segment_cap_keep(self, game, side, defender, mem, plan):
        return 0, None

    def on_strike_post(self, cast, result, power):
        pass

    def field_damage_override(self, game, owner_side, field_name, target_side, base_loss):
        return base_loss

    def suppress_gear_stats(self, cast):
        return False

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        return []

    def on_board_change(self, game, side, pet, mem, old_board, new_board, reason):
        pass

    def on_defend_scale(self, cast):
        pass

    def on_defend_power(self, cast, hit_power):
        return hit_power

    def on_defend_dodge(self, cast):
        return ''

    def on_fixed_scale(self, game, source, target, pet, mem, amount):
        return amount

    def on_heal_mods(self, game, owner_side, target_side, pet, mem):
        return 0, 100

    def on_team_heal_rate(self, game, owner_side, owner_slot, target_side, pet, mem):
        return 0, 0, False

    def foe_priority_adjust(self, game, owner_side, foe_side, skill, prio):
        return prio

    def order_force(self, game, side, own_base_prio, foe_base_prio, own_skill, foe_skill):
        return 0

    converted_crit_flag = False
    converted_real_stats = False

    def is_power_to_fixed(self, cast):
        return False

    def on_ko(self, game, side, slot, pet, mem, emit):
        pass

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        pass

    def on_team_attack_scale(self, game, side, slot, mem, atk_pet, def_pet, skill):
        return 100

    def on_team_defend_scale(self, game, side, slot, mem, atk_pet, def_pet, skill):
        return 100

    def on_foe_active_cast(self, cast, hit, owner_side):
        pass

    def on_ally_active_cast(self, cast, ally_slot, ally_mem):
        pass

    def on_attack_power(self, cast, hit_power):
        return hit_power

    def on_duration_tick(self, game, side, pet, mem, key, left_after, slot, emit):
        pass

    def on_segment_fixed_bonus(self, game, owner_side, target_side, owner_pet, owner_mem, fixed):
        return fixed

    def defend_no_random_crit(self, cast):
        return False

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        pass

    def on_enter_always(self, game, side, old, turn):
        pass

    def on_use_item(self, game, side, pet, mem):
        pass

    def on_heal_ceiling_overflow(self, game, side, pet, mem, overflow_amount, source):
        pass

    def ignores_dream_order(self, game, side, pet, mem):
        return False

    def is_pressure_immune(self, game, side, pet, mem, skill):
        return False

    def on_no_restore_attempt(self, game, blocked_side, blocked_slot, skill_slot, owner_side):
        pass

    def on_bench_splash(self, game, side, slot, pet, mem, loss):
        pass

    def on_status_applied(self, game, side, pet, mem, status, result):
        pass

    def on_cannot_act(self, game, side, pet, mem):
        pass

    def on_stages_changed(self, game, side, pet, mem, old_own, new_own, old_foe, new_foe):
        pass

    def on_status_intercept(self, game, side, pet, mem, status):
        return False

    def on_power_immune_intercept(self, cast, output):
        return False

    def on_heal_intercept(self, game, side, pet, mem, amount, source):
        return False

    def on_heal_after(self, game, owner_side, target_side, pet, mem, gain, source):
        pass

    def on_heal_flat_floor(self, game, owner_side, target_side, pet, mem):
        return 0

    def extra_pp_cost(self, game, actor_side, owner_side, owner_pet, owner_mem, skill):
        return False

    def ignores_evasion(self, cast):
        return False

    def on_expelled(self, game, side, slot, pet, mem):
        pass

    def foe_pp_restore_half(self, game, target_side, owner_side, owner_pet, owner_mem):
        return False
