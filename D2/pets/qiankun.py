"""乾坤武圣插件（血脉：诸武空相）。"""
from dataclasses import replace
import damage_core
import rules215 as fx
from phases import restart_follow
from pets.base import PetPlugin, cleanse, positive, reset


class QiankunPlugin(PetPlugin):
    name = '乾坤武圣'
    default_skills = (3694, 3697, 3696, 3698)
    skill_pool = (3694, 3697, 3696, 3698, 3695, 3194)
    self_target_skills = frozenset({3694})
    innate_immunities = frozenset({'恐惧'})
    crest = (
        '#f0b84d',
        '#8c3416',
        'M24 4 38 14 42 28 32 42 16 42 6 28 10 14ZM24 12 15 24 24 36 33 24Z',
    )
    skill_tips = {
        '涤尘净心': '净化回 50%，6 回合免控与召化境、自身免驱逐、双方无法概率暴击、降固伤、攻盾视物攻 1 级；携带时主动/受克/被抗蓄斩业之力，增威减伤增疗。',
        '般若澄明': '固伤吸血并赋 2 回合攻击技后回血；强置敌正面并锁定或净化自身；敌用翼/萌/神系追固伤并记录属性；后手按敌威力/变化赋必暴或耗斩业删最少 PP 并驱逐。必中。',
        '万象云何': '按使用次数增威，降敌物防删上回合 PP（失败多删并召化境）；2 斩业不被抵抗且敌有空 PP 回其他威力 PP；威力后按精力高低增威或追固伤。',
        '一默如雷': '按敌场下魔障数增威，删全技 PP 恐惧并回其他技 PP；按般若记录属性追物理公式固伤；4 斩业按敌空 PP 赋盾或耗 2 斩业追 9999 固伤回血回 PP。必中。',
        '威光赫奕': '按敌后手伤害段数连发，魔障先手再 +1；4 斩业同型回血赋魔障；每回合双同型必中否则删当回合 2 PP；后续威力增威、变化必闪。',
        '待势乘时': '按阵容位置：2 号位对敌前 3 位追 50% 固伤，3 号位对敌全体追 30% 固伤，末位删全技 1 PP。必中。',
    }

    @staticmethod
    def _has_3694(pet):
        return any(s.sid == 3694 for s in getattr(pet, 'skills', ()))

    @staticmethod
    def _gain_zhanye(local, delta=1):
        local['zhanye'] = min(4, local.get('zhanye', 0) + delta)

    @staticmethod
    def _own_active_skill(cast):
        if not cast.follow:
            return cast.s
        sel = cast.g.selected[cast.i]
        return cast.p.skills[sel] if sel is not None else None

    def on_enter_always(self, game, side, old, turn):
        pet, mem = game.info(side)
        if old is not None and getattr(game, '_active_switch', False) and self._has_3694(pet):
            loc = mem['local']
            loc['zy_act'] = loc.get('zy_act', 0) + 1
            if loc['zy_act'] % 2 == 0:
                self._gain_zhanye(loc, 1)

    def on_use_item(self, game, side, pet, mem):
        if self._has_3694(pet):
            loc = mem['local']
            loc['zy_act'] = loc.get('zy_act', 0) + 1
            if loc['zy_act'] % 2 == 0:
                self._gain_zhanye(loc, 1)

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        if owner_pet.awake and game.battle.teams[foe_side].members[exiting_slot].hp > 0:
            game.memory[foe_side][exiting_slot]['mozhang'] = True

    def on_segment_rescue(self, game, side, defender, mem, saved):
        if defender.awake and not mem.get('kongxiang_saved'):
            mem['kongxiang_saved'] = True
            game.battle.teams[side].front.hp = 1
            mem['local']['kongxiang_inv_cast'] = [game.turn, getattr(game, '_active_cast_seq', 0)]
            game.info(1 - side)[1]['mozhang'] = True
            return True
        return False

    def priority_bonus(self, game, side, pet, mem, skill):
        if game.info(1 - side)[1].get('mozhang'):
            return (2 if pet.awake else 0) + int(skill.sid == 3695)
        return 0

    def is_immune(self, game, side, pet, mem, status):
        loc = mem.get('local', {})
        if loc.get('mozhang_immune_turn') == game.turn:
            return True
        if game.info(1 - side)[1].get('mozhang') and game.selected[side] is not None:
            return True
        return False

    def no_random_crit(self, cast):
        return cast.l.get('dichen', -1) >= cast.turn

    def defend_no_random_crit(self, cast):
        return cast.r.get('dichen', -1) >= cast.turn

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'dichen':
            game.battle.teams[side].front.defence.pop('self_expel_immune', None)
        elif key == 'bore_lock_timer':
            target = mem['local'].pop('bore_lock_target', None)
            if target is not None:
                foe_side, foe_slot = target
                foe_team = game.battle.teams[foe_side]
                if foe_team.active == foe_slot:
                    foe_loc = game.memory[foe_side][foe_slot].get('local', {})
                    if foe_loc.pop('bore_locked', False) and not any(foe_loc.get(k) for k in ('cynthia_locked', 'nanyan_locked', 'pijia_locked', 'bubian_locked')):
                        foe_team.front.locked = False

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side == target_side and self._has_3694(pet):
            zy = mem.get('local', {}).get('zhanye', 0)
            if zy > 0:
                return 5 * zy, 0, False
        return 0, 0, False

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem['local']
        if loc.get('kongxiang_inv_cast') == [game.turn, getattr(game, '_active_cast_seq', 0)]:
            return 0, 0, cap
        if loc.get('dichen', -1) >= game.turn and fixed > 0 and getattr(game, '_segment_enemy', False):
            mz_cnt = sum(1 for fm in game.memory[1 - side] if fm.get('mozhang'))
            fixed = max(1, fixed - (50 + 10 * mz_cnt))
        return main, fixed, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem['local']
        if self._has_3694(defender) and result.get('power_output', 0) > 0 and getattr(game, '_segment_effective', False):
            loc['zy_eff_taken'] = loc.get('zy_eff_taken', 0) + 1
            if loc['zy_eff_taken'] % 2 == 0:
                self._gain_zhanye(loc, 1)
        if loc.get('weiguang_cast_turn') == game.turn and getattr(game, 'first', None) == side and result.get('enemy') and result.get('output', 0) > 0:
            loc['weiguang_foe_hits'] = loc.get('weiguang_foe_hits', 0) + 1
            target_extra = min(4, 1 + (loc['weiguang_foe_hits'] + 1) // 2)
            cur_extra = loc.get('weiguang_extra_added', 1)
            if target_extra > cur_extra:
                diff = target_extra - cur_extra
                loc['weiguang_extra_added'] = target_extra
                wslot = loc.get('weiguang_slot')
                if wslot is not None:
                    loc.setdefault('follow', []).extend([wslot] * diff)
                    loc['weiguang_left'] = loc.get('weiguang_left', 0) + diff

    def on_attack_params(self, cast):
        params = {}
        if cast.i != cast.j and not cast.follow and cast.l.get('dichen', -1) >= cast.turn and cast.v.shield > 0:
            params['atk_stage_override'] = 1
        if cast.key == 3696 and cast.l.get('zhanye', 0) >= 2:
            params['cancel_resist'] = True
        return params

    def on_attack_scale(self, cast):
        if cast.i != cast.j and cast.p.awake and not cast.follow and cast.s.category != '变化' and cast.g.info(1 - cast.i)[1].get('mozhang'):
            cast.scale = cast.scale * 120 // 100

    def on_defend_scale(self, cast):
        if self._has_3694(cast.q):
            zy = cast.r.get('zhanye', 0)
            if zy > 0:
                cast.scale = cast.scale * (100 - min(40, 25 + 5 * zy)) // 100

    def on_check_certain(self, cast, certain):
        if cast.i != cast.j and cast.p.awake and not cast.follow and cast.s.category != '变化' and cast.g.info(1 - cast.i)[1].get('mozhang'):
            return True
        if cast.key == 3696 and cast.u.hp < cast.v.hp:
            return True
        if cast.key == 3695:
            own_s = self._own_active_skill(cast)
            foe_sel = cast.g.selected[cast.j]
            if own_s is not None and foe_sel is not None and (cast.q.skills[foe_sel].category == '变化') == (own_s.category == '变化'):
                return True
        return certain

    def on_cast_before_script(self, cast, hit):
        if not cast.follow:
            if cast.p.awake and cast.g.info(1 - cast.i)[1].get('mozhang'):
                cast.l['mozhang_immune_turn'] = cast.turn
            if self._has_3694(cast.p):
                cast.l['zy_act'] = cast.l.get('zy_act', 0) + 1
                if cast.l['zy_act'] % 2 == 0:
                    self._gain_zhanye(cast.l, 1)
                if cast.s.category != '变化' and cast.l.get('zhanye', 0) > 0:
                    cast.power += 15 * cast.l['zhanye']
            up = cast.l.pop('wanxiang_next_80', 0)
            if up > 0 and cast.power > 0:
                cast.power += up

    def on_before_power_hit(self, cast):
        if not cast.follow:
            if cast.i != cast.j and cast.p.awake and cast.g.info(1 - cast.i)[1].get('mozhang'):
                cast.out['force_crit'] = True
            if cast.s.category != '变化' and cast.l.pop('bore_next_crit', False):
                cast.out['force_crit'] = True

    def skill_3694(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 6)
        c.field('化境', 6)
        c.sustain('dichen', 6)
        c.u.defence['self_expel_immune'] = True

    def skill_3697(self, c):
        amt = min(150, c.p.attack * 15 // 100 + c.v.shield * 30 // 100)
        if amt > 0:
            c.strike(amt)
            c.heal(amt)
        c.sustain('bore_heal_window', 2)
        zy = c.l.get('zhanye', 0)
        if any(v >= zy for v in positive(c.v).values()):
            reset(c.v, True)
            c.v.locked = True
            c.r['bore_locked'] = True
            c.sustain('bore_lock_timer', 1)
            c.l['bore_lock_target'] = [c.j, c.d.active]
        else:
            cleanse(c.u)
        foe_sel = c.g.selected[c.j]
        if foe_sel is not None:
            el = c.q.skills[foe_sel].element
            if el in ('翼', '萌') or el.startswith('神'):
                cnt = sum(1 for s in c.q.skills if s.element == el)
                c.strike(50 * cnt)
                c.m['bore_el'] = el
        if not c.first and foe_sel is not None:
            if c.q.skills[foe_sel].category != '变化':
                c.l['bore_next_crit'] = True
            elif c.l.get('zhanye', 0) > 0:
                c.l['zhanye'] -= 1
                import pp_core
                candidates = [
                    (v, idx) for idx, (v, s) in enumerate(zip(c.enemy, c.q.skills))
                    if v > 0 and not pp_core.protected_slot(s.sid, idx, c.v.defence)
                    and not any(rule.get('all_slots') or rule.get('slot', 0) == idx for rule in fx.active(c.v, '免删'))
                ]
                if candidates:
                    _, min_slot = min(candidates)
                    c.delete(2, [min_slot])
                if not c.l.get('bore_expelled'):
                    c.l['bore_expelled'] = True
                    c.b.expel(c.i, c.j)

    def skill_3696(self, c):
        uses = c.l.get('wanxiang_uses', 0)
        c.power += min(110, 15 * uses)
        c.l['wanxiang_uses'] = uses + 1
        ch = c.v.change('防御', -1)
        del_pp = 2
        if ch['new'] == ch['old']:
            del_pp += 2
            c.field('化境', 3)
        if c.r.get('previous_selected') is not None:
            c.delete(del_pp, [c.r['previous_selected']])
        if c.l.get('zhanye', 0) >= 2 and 0 in c.enemy:
            slots = [idx for idx, s in enumerate(c.p.skills) if idx != c.k and s.category != '变化']
            if slots:
                c.restore(1, slots=slots)
        c.l['_wanxiang_after'] = True

    def skill_3698(self, c):
        foe_side = 1 - c.i
        foe_team = c.b.teams[foe_side]
        mz_bench = sum(1 for idx in foe_team.bench() if c.g.memory[foe_side][idx].get('mozhang'))
        c.power += min(130, 30 * mz_bench)
        c.delete(1 + int(0 in c.own or 0 in c.enemy))
        c.status('恐惧')
        c.restore(1, exclude=c.k)
        bore_el = c.m.get('bore_el')
        if bore_el:
            tmp_s = replace(c.s, element=bore_el, magic=False, fixed_formula=False)
            off = fx.ability(c.u, c.p, '攻击')
            dfn = fx.ability(c.v, c.q, '防御')
            aff = fx.skill_affinity(c.u, c.v, tmp_s, c.g.common_field())
            roll = c.g.rng.randint(80, 100)
            trace = damage_core.formula(tmp_s, c.p.level, 120, (off, dfn), aff.multiplier, roll, False, 100)
            c.strike(min(200, trace['result']), skill_element=bore_el)
        c.l['_yimo_after'] = True

    def skill_3695(self, c):
        own_s = self._own_active_skill(c)
        foe_sel = c.g.selected[c.j]
        same_type = own_s is not None and foe_sel is not None and (c.q.skills[foe_sel].category == '变化') == (own_s.category == '变化')
        if not same_type and foe_sel is not None:
            c.delete(2, [foe_sel])
        if not c.follow:
            restart_follow(c.l, c.k, 1)
            c.l['weiguang_cast_turn'] = c.turn
            c.l['weiguang_slot'] = c.k
            c.l['weiguang_foe_hits'] = 0
            c.l['weiguang_extra_added'] = 1
            if c.l.get('zhanye', 0) >= 4 and foe_sel is not None and c.q.skills[foe_sel].category != '变化':
                c.l['zhanye'] = 0
                c.heal(80)
                c.n['mozhang'] = True
        else:
            if own_s is not None:
                if own_s.category != '变化':
                    c.power += min(70, (c.u.maximum - c.u.hp) * 15 // 100)
                else:
                    c.sustain('dodge', 1)

    def skill_3194(self, c):
        if c.a.active == len(c.a.members) - 1:
            c.delete(1)
        c.l['_daishi_after'] = True

    def on_cast_after(self, c):
        if c.key == 3698 and c.l.pop('_yimo_after', False) and c.l.get('zhanye', 0) >= 4 and c.v.hp > 0:
            empty_cnt = sum(1 for v in c.enemy if v == 0)
            if empty_cnt < 2:
                c.v.shield += 30
            else:
                c.l['zhanye'] -= 2
                c.strike(9999)
                c.heal(c.u.maximum * 25 // 100)
                c.restore(1, slots=[c.k])
        if not c.follow and c.l.get('bore_heal_window', -1) >= c.turn and c.key in (3695, 3696, 3698) and c.output > 0:
            c.heal(min(120, 40 + c.output * 30 // 100))
        if c.key == 3696 and c.l.pop('_wanxiang_after', False):
            if c.u.hp <= c.v.hp:
                c.l['wanxiang_next_80'] = 80
            else:
                c.strike(min(120, (c.v.maximum - c.v.hp) * 25 // 100))
        if self._has_3694(c.p) and str(c.out.get('relation', '')).startswith('1/') and c.output > 0:
            c.l['zy_res_dealt'] = c.l.get('zy_res_dealt', 0) + 1
            if c.l['zy_res_dealt'] % 2 == 0:
                self._gain_zhanye(c.l, 1)
        if c.i != c.j and c.key == 3194 and c.l.pop('_daishi_after', False) and c.output > 0:
            pos = c.a.active
            if pos == 1:
                amt = c.output * 50 // 100
                for idx in range(min(3, len(c.d.members))):
                    if idx == c.d.active and c.v.hp > 0:
                        c.strike(amt)
                    elif c.d.members[idx].hp > 0:
                        c.d.members[idx].lose(min(max(0, c.d.members[idx].hp - 1), amt))
            elif pos == 2:
                amt = c.output * 30 // 100
                if c.v.hp > 0:
                    c.strike(amt)
                bench_targets = [idx for idx in range(len(c.d.members)) if idx != c.d.active]
                if bench_targets:
                    c.splash(amt, targets=bench_targets)

    def on_cast_passive(self, c):
        if c.i != c.j and c.s.category != '变化' and c.n.get('mozhang'):
            c.delete(2)
            c.restore(1, exclude=c.k)
            c.n.pop('mozhang', None)

    def status_badges(self, game, side, slot, mem):
        zy = mem.get('local', {}).get('zhanye', 0)
        return ['斩业之力 ' + str(zy)] if zy else []

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        return ['魔障'] if game.memory[foe_side][foe_slot].get('mozhang') else []
