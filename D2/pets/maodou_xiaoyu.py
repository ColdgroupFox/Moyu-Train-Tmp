"""帽兜小玉插件（无血脉）。"""
from dataclasses import replace
import damage_core
import rules215 as fx
from phases import restart_follow
from pets.base import PetPlugin, cleanse


class MaodouXiaoyuPlugin(PetPlugin):
    name = '帽兜小玉'
    talent_override = ('无血脉', 0)
    default_skills = (3983, 3984, 3985, 3986)
    skill_pool = (3983, 3984, 3985, 3986)
    self_target_skills = frozenset({3983})
    crest = (
        '#b8ebff',
        '#2c6e91',
        'M12 28c0-9 5-18 12-22 7 4 12 13 12 22l-4 4H16Zm6-4a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm12 0a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z',
    )
    skill_tips = {
        '时尚搭配': '净化回 50%，6 回合免控召冰雹；任伤-80（先手威伤额外-30、后手固伤额外-30）；帽子降疗 20%、衣裳正强减半、鞋子先手-1；首次配饰删全 1 回全 1。',
        '配顶帽子': '先手连发 3 回合配帽子，冰冻并强制正强减半（穿齐 3 样下次首回合改为强制倒置）；每回合净化并打服饰固伤等额回血；末回合闪后手。必中。',
        '换件衣裳': '穿衣裳按服饰数增威；删最近技 30% 最大 PP（不足 3 回自身其他威力 1 PP）；未受伤-1 魔防（>=2 宠穿衣裳变强制）。必中。',
        '穿双鞋子': '后手+1 魔攻穿鞋子；删全 1 回其他 1（有负强多删 1）；追服饰固伤，3 服饰召冰雹；<=50% 血追 20% 最大精力固伤并等额回血。miss 无效。',
    }

    @staticmethod
    def _has_3983(pet):
        return any(s.sid == 3983 for s in getattr(pet, 'skills', ()))

    def _sync_foe_clothes_mod(self, game, owner_side, owner_mem):
        foe_side = 1 - owner_side
        foe_front = game.battle.teams[foe_side].front
        foe_clothes = game.info(foe_side)[1].get('maodou_clothes', ())
        if owner_mem.get('local', {}).get('shishang', -1) >= game.turn and '衣裳' in foe_clothes:
            foe_front.modify('maodou_clothes_pos_half', '强化减效正向', '全部', 50, 9999)
        else:
            foe_front.modifiers.pop('maodou_clothes_pos_half', None)

    def _equip(self, c, item):
        if c.v.hp <= 0 or c.j == c.i:
            return
        clothes = c.n.setdefault('maodou_clothes', [])
        first_ever = len(clothes) == 0
        if item not in clothes:
            clothes.append(item)
            if first_ever and self._has_3983(c.p):
                c.delete(1)
                c.restore(1)
        self._sync_foe_clothes_mod(c.g, c.i, c.m)

    def on_round_prepare(self, game, side, pet, mem):
        self._sync_foe_clothes_mod(game, side, mem)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        game.battle.teams[1 - side].front.modifiers.pop('maodou_clothes_pos_half', None)

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        game.battle.teams[foe_side].members[exiting_slot].modifiers.pop('maodou_clothes_pos_half', None)
        self._sync_foe_clothes_mod(game, owner_side, owner_mem)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'shishang':
            self._sync_foe_clothes_mod(game, side, mem)

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if mem.get('local', {}).get('shishang', -1) >= game.turn:
            if game.first == side and main > 0:
                main = max(0, main - 30)
            elif game.first != side and fixed > 0:
                fixed = max(0, fixed - 30)
        return main, fixed, cap

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n > 0 and mem.get('local', {}).get('shishang', -1) >= game.turn:
            n = max(0, n - 80)
        return n, cap

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if target_side == 1 - owner_side and mem.get('local', {}).get('shishang', -1) >= game.turn:
            if '帽子' in game.info(target_side)[1].get('maodou_clothes', ()):
                return 0, 20, False
        return 0, 0, False

    def foe_priority_adjust(self, game, owner_side, foe_side, skill, value):
        owner_mem = game.info(owner_side)[1]
        if owner_mem.get('local', {}).get('shishang', -1) >= game.turn:
            if '鞋子' in game.info(foe_side)[1].get('maodou_clothes', ()):
                return value - 1
        return value

    def skill_3983(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 6)
        c.field('冰雹', 6, True)
        c.sustain('shishang', 6)
        self._sync_foe_clothes_mod(c.g, c.i, c.m)

    def on_strike_post(self, c, result, power):
        if not power and c.l.get('_peiding_tracking'):
            c.l['_peiding_actual_dmg'] = result.get('hp_loss', 0)

    def skill_3984(self, c):
        if not c.follow:
            c.l['peiding_step'] = 1
            total_steps = 3 if c.first else 1
            c.l['peiding_total'] = total_steps
            if total_steps > 1:
                restart_follow(c.l, c.k, total_steps - 1)
            if c.i != c.j:
                if c.first:
                    self._equip(c, '帽子')
                c.status('冰冻')
                invert = bool(c.l.pop('peiding_next_invert', False))
                for k, v in list(c.v.stages.items()):
                    if v > 0:
                        if invert:
                            c.v.change(k, mode='invert', force=True, bypass_lock=True)
                        else:
                            c.v.change(k, -(v - v // 2), force=True, bypass_lock=True)
        else:
            c.l['peiding_step'] = c.l.get('peiding_step', 1) + 1
        cleanse(c.u)
        foe_side = 1 - c.i
        total_clothes = sum(len(m.get('maodou_clothes', ())) for m in c.g.memory[foe_side])
        if c.i != c.j and c.v.hp > 0:
            tmp_s = replace(c.s, element='冰', magic=True, fixed_formula=False)
            mult = fx.skill_affinity(c.u, c.v, tmp_s, c.g.common_field()).multiplier
            off = fx.ability(c.u, c.p, '魔攻')
            dfn = fx.ability(c.v, c.q, '魔防')
            roll = c.g.rng.randint(80, 100)
            trace = damage_core.formula(tmp_s, c.p.level, 50 + 10 * total_clothes, (off, dfn), mult, roll, False, 100)
            c.l['_peiding_tracking'] = True
            c.l['_peiding_actual_dmg'] = 0
            try:
                c.strike(trace['result'], skill_element='冰')
            finally:
                c.l.pop('_peiding_tracking', None)
            actual_dmg = c.l.pop('_peiding_actual_dmg', 0)
            if actual_dmg > 0 and c.u.hp > 0:
                c.heal(actual_dmg)
        if c.l.get('peiding_step', 1) == c.l.get('peiding_total', 1):
            c.l['later'] = max(c.turn, c.l.get('later', 0))
            if c.i != c.j and len(c.g.info(foe_side)[1].get('maodou_clothes', ())) >= 3:
                c.l['peiding_next_invert'] = True

    def skill_3985(self, c):
        foe_side = 1 - c.i
        foe_mem = c.g.info(foe_side)[1]
        if c.i != c.j:
            self._equip(c, '衣裳')
        foe_cnt = len(foe_mem.get('maodou_clothes', ()))
        foe_active = c.b.teams[foe_side].active
        bench_cnt = sum(len(m.get('maodou_clothes', ())) for idx, m in enumerate(c.g.memory[foe_side]) if idx != foe_active)
        c.power += 20 * foe_cnt + 10 * bench_cnt
        actual = 0
        if c.i != c.j and c.last is not None:
            want = (c.q.skills[c.last].pp * 30 + 99) // 100
            changes = c.g.change_pp(c.j, -want, slots=[c.last])
            actual = sum(max(0, -r['actual']) for r in changes.values())
        if actual < 3:
            pwr_slots = [idx for idx, s in enumerate(c.p.skills) if s.category != '变化' and idx != c.k]
            if pwr_slots:
                c.restore(1, slots=pwr_slots)
        if c.i != c.j and c.g.hurt[c.i] == 0 and c.v.hp > 0:
            yishang_pets = sum(1 for m in c.g.memory[foe_side] if '衣裳' in m.get('maodou_clothes', ()))
            c.v.change('魔防', -1, force=yishang_pets >= 2)

    def skill_3986(self, c):
        foe_side = 1 - c.i
        foe_front = c.b.teams[foe_side].front
        foe_mem = c.g.info(foe_side)[1]
        if not c.first:
            c.u.change('魔攻', 1)
            if c.i != c.j:
                self._equip(c, '鞋子')
        if c.i != c.j:
            has_neg = any(v < 0 for v in foe_front.stages.values())
            c.delete(2 if has_neg else 1)
        c.restore(1, exclude=c.k)
        foe_cnt = len(foe_mem.get('maodou_clothes', ()))
        if c.i != c.j and c.v.hp > 0:
            c.strike(40 + 30 * foe_cnt)
        if foe_cnt >= 3:
            c.field('冰雹', 6, True)
        if c.i != c.j and c.u.hp * 2 <= c.u.maximum and c.v.hp > 0:
            amt = c.u.maximum * 20 // 100
            c.strike(amt)
            if c.u.hp > 0:
                c.heal(amt)

    def status_badges(self, game, side, slot, mem):
        return ['时尚搭配'] if mem.get('local', {}).get('shishang', -1) >= game.turn else []

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        return list(game.memory[foe_side][foe_slot].get('maodou_clothes', ()))
