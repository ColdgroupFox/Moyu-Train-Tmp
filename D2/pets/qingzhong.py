"""青钟翾狐插件（血脉：雷鸣千古）。"""
from dataclasses import replace
import damage_core
import rules215 as fx
import status_core
from extensions214 import clear_board, cast_ground
from phases import restart_follow, remaining_sustain
from pets.base import PetPlugin, cleanse, reset


class QingzhongPlugin(PetPlugin):
    name = '青钟翾狐'
    default_skills = (2996, 2997, 2998, 2999)
    skill_pool = (2996, 2997, 2998, 2999)
    self_target_skills = frozenset({2996})
    independent_skills = {2999: ('效果',)}
    innate_immunities = frozenset({'睡眠', '麻醉', '迷惑'})
    crest = (
        '#f5d442',
        '#3861b5',
        'M24 4c-6 10-16 14-16 24a16 16 0 0 0 32 0c0-10-10-14-16-24Zm-4 22 6-10-2 8h6l-6 10 2-8Z',
    )
    skill_tips = {
        '展诗会舞': '净化回 60%，6 回合免控召雷暴，主动威力 +30，变化技后全队回 25 血，驰援北斗先手 +1。',
        '鸣钟蔽日': '连发 3 回合；首回合净异常免控类 3 回合、打敌已损固伤等量回血禁后手回血、恐惧召雷暴（失败清环境锁 2 回合）；后续打覆雷固伤；末回合-1 攻按首回合召雷暴或还原环境。必中。',
        '翾灵击雷': '重置魔攻、非强制-1 魔防（失败置 1 魔攻）；删敌本回合与上回合各 2 PP（无天气删全技 2）；后手+1 覆雷回血、<9 回驰援 PP（限 3 次）、=9 追固伤。必中。',
        '驰援北斗': '按覆雷增威；净化（净异常回全技 1 PP、净异/负召雷暴删 2 PP）；上回合未用威力则强消敌正强；删全技 1 回其他 1、3 回合闪敌本回合技（仍受伤删 1 PP）。miss 仍生效。',
    }

    @staticmethod
    def _add_fulei(loc, delta=1):
        loc['fulei'] = min(9, max(0, loc.get('fulei', 0) + delta))

    def on_board_change(self, game, side, pet, mem, old_board, new_board, reason):
        if not pet.awake:
            return
        ac = getattr(game, '_active_cast', None)
        if ac is None or ac.follow or ac.i == side:
            return
        for idx in (0, 1):
            og = old_board.sides[idx]
            ng = new_board.sides[idx]
            if og.kind == '天气' and og.name == '雷暴' and (ng.kind != '天气' or ng.name != '雷暴'):
                game.change_pp(ac.i, -2, slots=[ac.k])
                break

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid == 2999 and mem.get('local', {}).get('zhanshi', -1) >= game.turn:
            return 1
        return 0

    def is_skill_immune(self, game, side, pet, mem, status):
        return mem.get('local', {}).get('mingzhong_ctrl_immune', -1) >= game.turn and status in status_core.CONTROL

    def on_attack_scale(self, cast):
        if cast.p.awake:
            fl = cast.l.get('fulei', 0)
            if fl > 0:
                cast.scale = cast.scale * (100 + 5 * fl) // 100

    def on_defend_params(self, cast):
        if cast.q.awake:
            fl = cast.r.get('fulei', 0)
            if fl > 0:
                return {'def_pct': 100 + 5 * fl}
        return {}

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if defender.awake and n > 0:
            fl = mem.get('local', {}).get('fulei', 0)
            n = max(0, n - max(0, 75 - 5 * fl))
            new_cap = game.battle.teams[side].front.maximum * (20 + 5 * fl) // 100
            cap = new_cap if cap is None else min(cap, new_cap)
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem['local']
        if result.get('output', 0) > 0:
            if defender.awake and loc.get('fulei_hurt_turn') != game.turn:
                loc['fulei_hurt_turn'] = game.turn
                self._add_fulei(loc, 1)
                if game.battle.teams[side].front.hp > 0 and loc.get('fulei', 0) > 0:
                    game.heal(side, loc['fulei'])
            ac = getattr(game, '_active_cast', None)
            if ac is not None and ac.i == 1 - side and not ac.follow:
                slots = loc.get('dodge_foe_slots', {})
                if slots.get(str(ac.k), -1) >= game.turn:
                    seq = getattr(game, '_active_cast_seq', 0)
                    if loc.get('chiyuan_hurt_seq') != seq:
                        loc['chiyuan_hurt_seq'] = seq
                        game.change_pp(ac.i, -1, slots=[ac.k])

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.s.category != '变化' and cast.l.get('zhanshi', -1) >= cast.turn:
            cast.power += 30

    def skill_2996(self, c):
        c.protect(6, 60)
        c.field('雷暴', 6, True)
        c.sustain('zhanshi', 6)

    def skill_2997(self, c):
        if not c.follow:
            restart_follow(c.l, c.k, 2)
            if c.u.defence.get('no_cleanse_dot'):
                for st in [k for k in c.u.ticks if k not in status_core.DOT]:
                    c.u.ticks.pop(st, None)
                if '睡眠' not in c.u.ticks:
                    c.u.deep_sleep = False
            else:
                if '睡眠' in c.u.ticks:
                    c.u.deep_sleep = False
                c.u.ticks.clear()
            c.sustain('mingzhong_ctrl_immune', 3)
            if c.v.hp > 0:
                amt = 50 + (c.v.maximum - c.v.hp) * 15 // 100
                c.strike(amt)
                c.heal(amt)
            if c.first and c.i != c.j:
                c.r['blocked'] = max(c.r.get('blocked', -1), c.turn)
            c.status('恐惧')
            env_name = c.g.fields.environment.active
            env_rounds = c.g.fields.environment.rounds if env_name else 0
            if c.field('雷暴', 3, True):
                c.l['mingzhong_restore'] = None
            else:
                c.l['mingzhong_restore'] = [env_name, env_rounds]
                if env_name:
                    clear_board(c.g, '无条件')
                c.field('锁定', 2)
        else:
            fl = c.l.get('fulei', 0)
            if c.v.hp > 0:
                off = fx.stat(c.u, c.p, '魔攻')
                dfn = fx.stat(c.v, c.q, '魔防')
                tmp_s = replace(c.s, element='', magic=True, fixed_formula=False)
                trace = damage_core.formula(tmp_s, c.p.level, 70 + 5 * fl, (off, dfn), 1, 100, False, 100)
                c.strike(trace['result'], skill_element='无')
            if c.k not in c.l.get('follow', ()):
                c.u.change('攻击', -1)
                rec = c.l.pop('mingzhong_restore', None)
                if not rec or not rec[0] or rec[1] <= 3:
                    cast_ground(c.g, c.i, '雷暴', 6, c.first, force=True)
                else:
                    cast_ground(c.g, c.i, rec[0], rec[1] - 3, c.first, force=True)

    def skill_2998(self, c):
        if c.u.stages.get('魔攻', 0) != 0:
            c.u.change('魔攻', mode='reset', force=True)
        ch = c.v.change('魔防', -1)
        if ch['new'] == ch['old']:
            old_m = c.u.stages.get('魔攻', 0)
            c.u.stages['魔攻'] = 1
            if 1 < old_m:
                c.u.defence['dropped_levels'] = c.u.defence.get('dropped_levels', 0) + (old_m - 1)
        if c.i != c.j:
            if not c.g.common_field():
                c.delete(2)
            else:
                targets = []
                if c.g.selected[c.j] is not None:
                    targets.append(c.g.selected[c.j])
                foe_prev = c.r.get('previous_cast')
                if foe_prev is not None and foe_prev not in targets:
                    targets.append(foe_prev)
                if targets:
                    c.delete(2, targets)
        if not c.first:
            self._add_fulei(c.l, 1)
        fl = c.l.get('fulei', 0)
        if fl > 0:
            c.heal(10 * fl)
        if fl < 9:
            if c.l.get('xuanling_2999_cnt', 0) < 3:
                slots_2999 = [idx for idx, s in enumerate(c.p.skills) if s.sid == 2999]
                if slots_2999:
                    c.l['xuanling_2999_cnt'] = c.l.get('xuanling_2999_cnt', 0) + 1
                    c.restore(1, slots=slots_2999)
        else:
            c.l['_xuanling_after'] = True

    def skill_2999(self, c):
        c.power += 10 * c.l.get('fulei', 0)
        had_status = bool(c.u.ticks)
        had_neg = any(v < 0 for v in c.u.stages.values())
        if had_status or had_neg:
            cleanse(c.u)
        if had_status:
            c.restore(1)
        if had_status or had_neg:
            c.field('雷暴', 3, True)
            if c.i != c.j and c.g.selected[c.j] is not None:
                c.delete(2, [c.g.selected[c.j]])
        prev_slot = c.l.get('previous_cast')
        if c.i != c.j and (prev_slot is None or c.p.skills[prev_slot].category == '变化'):
            reset(c.v, True)
        if c.i != c.j:
            c.delete(1)
        c.restore(1, exclude=c.k)
        foe_sel = c.g.selected[1 - c.i]
        if foe_sel is not None:
            c.l.setdefault('dodge_foe_slots', {})[str(foe_sel)] = c.turn + (2 if c.first else 3)

    def on_cast_after(self, c):
        if c.key == 2998 and c.l.pop('_xuanling_after', False) and c.i != c.j and c.u.hp > 0 and c.v.hp > 0:
            c.strike(min(120, 40 + (c.v.maximum - c.v.hp) * 15 // 100))
        if c.s.category == '变化' and c.u.hp > 0 and c.l.get('zhanshi', -1) >= c.turn:
            c.heal(25)
            for idx in c.a.bench():
                c.a.members[idx].heal(25)

    def on_cast_passive(self, c):
        if not c.p.awake or c.follow:
            return
        self._add_fulei(c.l, 1)
        if c.u.hp > 0 and c.l.get('fulei', 0) > 0:
            c.heal(c.l['fulei'])

    def status_badges(self, game, side, slot, mem):
        out = []
        loc = mem.get('local', {})
        if loc.get('fulei'):
            out.append('覆雷 ' + str(loc['fulei']))
        if loc.get('zhanshi', -1) >= game.turn:
            out.append('展诗')
        return out
