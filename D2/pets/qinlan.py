"""琴澜鸣鹤插件（双血脉：57 猎手 / 98 鹤鸣九皋）。"""
import math
import rules215 as fx
from phases import restart_follow
from pets.base import PetPlugin, cleanse, positive, reset, reset_all


class QinlanPlugin(PetPlugin):
    name = '琴澜鸣鹤'
    default_talent = 98
    default_skills = (3497, 3495, 3496, 3494)
    skill_pool = (3497, 3495, 3496, 3494, 3498, 3143)
    self_target_skills = frozenset({3497})
    innate_immunities = frozenset({'睡眠', '麻醉', '诅咒'})
    crest = (
        '#5cd1e8',
        '#25649e',
        'M24 4 34 16 44 24 34 32 24 44 14 32 4 24 14 16ZM24 14 17 24 24 34 31 24Z',
    )
    skill_tips = {
        '浮影撷秀': '净化回 50%，召阴雨（首格虫系召迷宫）6 回合，6 回合免控与限伤降固伤；携带时正面速先手+1、威力前清敌狩猎转共鸣、离场赋狩猎、共鸣增疗、变化后按敌狩猎真实回血。',
        '飞龙激濑': '清共鸣转敌狩猎并固伤全队回等量血，4 回合免控；按转数加基础物攻、+1 速删 PP、为空 PP 其他技回 2 PP。必中。',
        '平波鹤唳': '每回合 +1 共鸣；首回合未受伤 +1 速（>=2 强置再连发）、冰冻删 PP、召阴雨、倒置负面+1 物攻；后续回 80 血回 PP，先手降敌回血/后手增威。',
        '扬灵翩仙': '按正面项增威，3 共鸣召迷宫追 30% 固伤；强置敌正面并强置己速度（无负面则 4 回合免负面）；删最近 3 PP，被抵抗则下招克制 +25%。必中。',
        '桂枻斫澜': '自身血 <= 敌血必中；按正面物攻降威，威力前追固伤，阴雨回血；威力后按敌血 >=70%/50% 删 PP 回 PP +1 物攻。',
    }

    @staticmethod
    def _has_3497(pet):
        return any(s.sid == 3497 for s in getattr(pet, 'skills', ()))

    def on_enter(self, game, side, old, turn):
        pet, mem = game.info(side)
        loc = mem['local']
        loc['first_cast_done'] = False
        if pet.talent_id == 57:
            front = game.battle.teams[side].front
            reset_total = reset_all(front, force=True)
            adv = '魔攻' if pet.magic > pet.attack else '攻击'
            front.change(adv, 1)
            front.change('速度', 1)
            loc['hunter_until'] = turn + 2
            if old is not None and game.battle.teams[1 - side].front.hp > 0:
                hunter_alive = sum(
                    1 for idx, q in enumerate(game.spec[side])
                    if q.talent_id == 57 and game.battle.teams[side].members[idx].hp > 0
                )
                add_h = min(hunter_alive, 1 + reset_total)
                if add_h > 0:
                    fl = game.info(1 - side)[1]['local']
                    fl['hunt_mark'] = min(8, fl.get('hunt_mark', 0) + add_h)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        game.battle.teams[side].members[exiting_slot].modifiers.pop('feilong_atk', None)
        if self._has_3497(pet) and game.battle.teams[1 - side].front.hp > 0:
            res = mem.get('resonance', 0)
            if res > 0:
                fl = game.info(1 - side)[1]['local']
                fl['hunt_mark'] = min(8, fl.get('hunt_mark', 0) + res)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'feilong_atk_timer':
            # tick_slot 传入的是技能栏编号，时限属于当前出战宠物。
            game.battle.teams[side].front.modifiers.pop('feilong_atk', None)

    def priority_bonus(self, game, side, pet, mem, skill):
        if self._has_3497(pet) and game.battle.teams[side].front.stages.get('速度', 0) > 0:
            return 1
        return 0

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side == target_side and self._has_3497(pet):
            res = mem.get('resonance', 0)
            if res > 0:
                return 5 * res, 0, False
        return 0, 0, False

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem['local']
        if loc.get('fuying', -1) >= game.turn and fixed > 0:
            pos_cnt = len(positive(game.battle.teams[side].front))
            if fixed > 30 + 10 * pos_cnt:
                fixed = max(0, fixed - (45 + 15 * pos_cnt))
        return main, fixed, cap

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem['local']
        if loc.get('fuying', -1) >= game.turn:
            p = game.battle.teams[side].front
            new_cap = p.maximum * (25 + 5 * len(positive(p))) // 100
            cap = new_cap if cap is None else min(cap, new_cap)
        if defender.awake and defender.talent_id == 98 and loc.get('heming_entry_turn') == game.turn and loc.get('heming_first_first') and getattr(game, '_segment_enemy', False):
            n = n * 50 // 100
        return n, cap

    def on_attack_params(self, cast):
        params = {}
        if cast.p.awake and cast.p.talent_id == 98:
            if not cast.follow and cast.s.category != '变化' and cast.first and cast.m.get('resonance', 0) >= 4 and not cast.l.get('_heming_res4_defer'):
                cur_atk = cast.u.stages.get('攻击', 0)
                if cur_atk < 3:
                    params['atk_stage_override'] = cur_atk + 1
                cast.l['_heming_res4_used'] = True
            if cast.l.get('heming_entry_turn') == cast.turn and cast.s.category != '变化':
                params['def_stage_override'] = -1
        return params

    def on_attack_scale(self, cast):
        if cast.p.awake and cast.p.talent_id == 57 and cast.l.get('hunter_until', -1) >= cast.turn:
            cast.scale = cast.scale * 120 // 100
        if cast.p.awake and cast.p.talent_id == 98 and not cast.out.get('effective'):
            cast.scale = cast.scale * 80 // 100
        if not cast.follow and cast.l.pop('yangling_eff_up', False) and cast.out.get('effective'):
            cast.scale = cast.scale * 125 // 100

    def on_defend_scale(self, cast):
        if cast.q.awake and cast.q.talent_id == 98 and cast.out.get('effective'):
            cast.scale = cast.scale * 80 // 100

    def on_check_certain(self, cast, certain):
        if cast.key == 3498 and cast.u.hp <= cast.v.hp:
            return True
        return certain

    def on_cast_before_script(self, cast, hit):
        cast.l.pop('_heming_res4_defer', None)
        if not cast.follow and cast.p.awake and cast.p.talent_id == 98 and not cast.l.get('first_cast_done'):
            cast.l['first_cast_done'] = True
            # 鹤鸣九皋（3）：首招回 PP 不限类别，只有物防视为 -1 限威力技。
            cast.l['_heming_first_restore'] = True
            if '睡眠' in cast.u.ticks:
                cast.u.deep_sleep = False
            old_ticks = list(cast.u.ticks)
            cast.u.ticks.clear()
            for st in old_ticks:
                cast.g.apply_status(1 - cast.i, st, source=cast.i)
            cast.l['heming_entry_turn'] = cast.turn
            cast.l['heming_first_first'] = cast.first
            if cast.first:
                cast.l['transfer_incoming_turn'] = cast.turn
        if not cast.follow and cast.i != cast.j and cast.s.category != '变化' and self._has_3497(cast.p):
            hunt = cast.r.pop('hunt_mark', 0)
            if hunt > 0:
                total = cast.m.get('resonance', 0) + hunt
                cast.m['resonance'] = min(4, total)
                if total > 4:
                    cast.power += 15 * (total - 4)

    def on_before_power_hit(self, cast):
        if cast.p.awake and cast.p.talent_id == 98 and not cast.follow and cast.s.category != '变化' and cast.first and cast.m.get('resonance', 0) >= 4 and not cast.l.get('_heming_res4_defer'):
            mult = fx.skill_affinity(cast.u, cast.v, cast.s, cast.g.common_field(), commit=False).multiplier
            if mult < 1:
                cast.out['special_force'] = True

    def skill_3497(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        if c.p.skills[0].element == '虫':
            c.field('迷宫', 6)
        else:
            c.field('阴雨', 6, True)
        c.extend_sustain('immune', 6)
        c.sustain('fuying', 6)

    def skill_3495(self, c):
        cnt = c.m.get('resonance', 0)
        c.m['resonance'] = 0
        if cnt > 0 and c.i != c.j:
            c.r['hunt_mark'] = min(8, c.r.get('hunt_mark', 0) + cnt)
        amt = 100 + 20 * cnt
        c.strike(amt)
        c.heal(amt)
        for idx in c.a.bench():
            c.a.members[idx].heal(amt)
        c.extend_sustain('immune', 4)
        if cnt >= 1:
            c.u.modify('feilong_atk', '基础提升', '攻击', 20 + 15 * cnt, 9999)
            c.sustain('feilong_atk_timer', 4)
        if cnt >= 2:
            c.u.change('速度', 1)
            empty = sum(1 for v in c.own if v == 0)
            c.delete(min(3, math.ceil(1 + empty * 0.5)))
        if cnt == 4:
            empty_slots = [idx for idx, v in enumerate(c.own) if idx != c.k and v == 0]
            if empty_slots:
                c.restore(2, slots=empty_slots)

    def skill_3496(self, c):
        prev_res = c.m.get('resonance', 0)
        c.m['resonance'] = min(4, prev_res + 1)
        if not c.follow and prev_res < 4 and c.m['resonance'] >= 4:
            c.l['_heming_res4_defer'] = True
        if not c.follow:
            extra = 1
            if c.g.hurt[c.i] == 0:
                c.u.change('速度', 1)
                if c.u.stages.get('速度', 0) >= 2:
                    c.u.change('速度', mode='reset', force=True)
                    extra = 2
            restart_follow(c.l, c.k, extra)
            c.status('冰冻')
            c.delete(1)
            c.field('阴雨', 3, True)
            for k, v in list(c.u.stages.items()):
                if v < 0:
                    c.u.change(k, mode='invert')
            if c.u.stages.get('攻击', 0) < 2:
                c.u.change('攻击', 1)
        else:
            c.heal(80)
            c.restore(1, exclude=c.k)
            if c.first:
                c.v.modify(f'{c.i}/{c.a.active}/3496', '定额减疗', '全部', 50, 3)
            else:
                c.power += 20

    def skill_3494(self, c):
        c.power += 15 * len(positive(c.u))
        if c.m.get('resonance', 0) >= 3:
            c.field('迷宫', 3)
            c.l['_yangling_after_30'] = True
        if reset(c.v, True):
            c.u.change('速度', mode='reset', force=True)
            if not any(v < 0 for v in c.u.stages.values()):
                c.sustain('negative', 4)
                c.u.immune_down = True
        if c.last is not None:
            c.delete(3, [c.last])

    def skill_3498(self, c):
        pos_atk = max(0, c.u.stages.get('攻击', 0))
        c.power = max(1, c.power - 10 * pos_atk)
        c.strike(40 + 20 * c.m.get('resonance', 0))
        if c.g.fields.weather.active == '阴雨':
            c.heal(min(120, 60 + 10 * c.g.fields.weather.rounds))
        c.l['_guiyi_after'] = True

    def on_cast_after(self, c):
        if c.key == 3494:
            if c.l.pop('_yangling_after_30', False) and c.output > 0:
                c.strike(min(150, c.output * 30 // 100))
            if c.output > 0 and str(c.out.get('relation', '')).startswith('1/'):
                c.l['yangling_eff_up'] = True
        if c.key == 3498 and c.l.pop('_guiyi_after', False):
            if c.v.hp * 10 >= c.v.maximum * 7 and c.g.selected[c.j] is not None:
                c.delete(3, [c.g.selected[c.j]])
            if c.v.hp * 2 >= c.v.maximum:
                c.restore(1, exclude=c.k)
                if c.u.stages.get('攻击', 0) < 2:
                    c.u.change('攻击', 1)
        if c.p.awake and c.p.talent_id == 98:
            if c.l.pop('_heming_res4_used', False):
                c.m['resonance'] = max(1, 3 - max(0, c.u.stages.get('攻击', 0)))
            elif c.output > 0 and str(c.out.get('relation', '')).startswith('1/'):
                c.m['resonance'] = min(4, c.m.get('resonance', 0) + 1)
            c.l.pop('_heming_res4_defer', None)

    def on_post_follow_clear(self, c):
        if not c.follow and c.p.awake and c.p.talent_id == 98 and c.l.pop('_heming_first_restore', False):
            c.restore(1)
        if not c.follow and c.s.category == '变化' and self._has_3497(c.p):
            hunt = c.g.info(1 - c.i)[1].get('local', {}).get('hunt_mark', 0)
            if hunt > 0:
                c.g.heal(c.i, hunt, source='真实回血')

    def on_cast_passive(self, c):
        c.l.pop('_heming_res4_used', None)
        c.l.pop('_heming_res4_defer', None)

    def status_badges(self, game, side, slot, mem):
        res = mem.get('resonance', 0)
        return ['共鸣之势 ' + str(res)] if res else []

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        hunt = game.memory[foe_side][foe_slot].get('local', {}).get('hunt_mark', 0)
        return ['狩猎印记 ' + str(hunt)] if hunt else []
