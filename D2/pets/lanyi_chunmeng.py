"""蓝漪水灵·醇梦 (pet_id=3391) — 水，无血脉。"""
from math import ceil
from pets.base import PetPlugin, positive, cleanse, reset


class LanyiChunmengPlugin(PetPlugin):
    name = '蓝漪水灵·醇梦'
    crest = ('水', '醇梦', '蓝漪水灵')
    talent_override = ('无血脉', 0)
    innate_immunities = frozenset({'睡眠', '麻醉', '迷惑', '束缚', '寄生'})
    default_skills = (3867, 3866, 3868, 3869)
    protected_skills = frozenset({3867})

    skill_tips = {
        '蓝莓果汁': 'PP 即果汁数（免删）。强消敌正面并打固伤；冰冻（已冰冻驱逐+2 魔攻）；删本回合 PP 再打固伤；按条件消耗果汁，敌 PP 不足则返还。必中。',
        '风味评估': '净化回 40%，5 回合免控召阴雨：减伤并主动用技后追固伤；果汁=0 获 1 份，否则耗尽全果汁按比例额外回血。必中。',
        '果汁调制': '+1 魔攻并全队回血；获 1 份果汁（原为 0 回其他 1 PP）；抓敌威力技打固伤再+1 果汁，变化技敌全体固伤。必中。',
        '口感鉴定': '删全 1；果汁=0 获 1~2 份并回其他 1 PP 净化；果汁>0 耗尽全果汁召阴雨/星云、1 回合免控、增威并删全；击败+4 果汁且本技先手永久升至 10。必中。',
    }

    @staticmethod
    def _juice(c):
        slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 3867), None)
        if slot is None:
            return None, 0, 0
        cur = c.own[slot]
        return slot, cur, max(0, c.p.skills[slot].pp - cur)

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem.get('local', {})
        if loc.get('fengwei_active', -1) >= game.turn and (main > 0 or fixed > 0):
            slot = next((idx for idx, s in enumerate(defender.skills) if s.sid == 3867), None)
            used = max(0, defender.skills[slot].pp - game.pp[side][game.battle.teams[side].active][slot]) if slot is not None else 0
            red = 50 + 10 * used
            if main > 0:
                main = max(1, main - red)
            if fixed > 0:
                fixed = max(1, fixed - red)
        return main, fixed, cap

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid == 3869 and mem.get('kougan_prio_up'):
            return 2
        return 0

    def on_cast_passive(self, c):
        if not c.follow and c.u.hp > 0 and c.i != c.j and c.l.get('fengwei_active', -1) >= c.turn and c.v.hp > 0:
            _, _, used = self._juice(c)
            c.strike(50 + 10 * used)

    def on_skill(self, c, sid):
        import rules215 as fx
        j_slot, cur_j, used_j = self._juice(c)
        if sid == 3867:
            before_j = c.l.get('last_pay_before', cur_j + 1)
            had_pos = bool(positive(c.v))
            extra_cost = int(c.l.get('previous_cast') == c.k)
            if c.i != c.j:
                reset(c.v, force=True)
                dmg1 = min(120, int(fx.ability(c.u, c.p, '魔攻')) * 10 // 100)
                if dmg1 > 0 and c.v.hp > 0:
                    c.strike(dmg1)
                if '冰冻' in c.v.ticks:
                    c.b.expel(c.i, c.j)
                    c.u.change('魔攻', 2)
                else:
                    c.status('冰冻')
                foe_sel = c.g.selected[c.j]
                if foe_sel is not None:
                    c.delete(ceil(1 + 0.6 * cur_j), slots=[foe_sel])
                if dmg1 > 0 and c.v.hp > 0:
                    c.strike(dmg1)
                extra_cost += int(had_pos and (c.v.immune_down or c.v.has_buff('免疫负面', '双免') or c.r.get('negative', -1) >= c.turn))
            if extra_cost > 0 and j_slot is not None:
                c.g.change_pp(c.i, -extra_cost, slots=[j_slot], allow_protected=True)
            if c.i != c.j and j_slot is not None:
                foe_sel = c.g.selected[c.j]
                spent = max(0, before_j - c.own[j_slot])
                if foe_sel is not None and c.g.pp[c.j][c.d.active][foe_sel] < cur_j and spent > 0:
                    c.g.change_pp(c.i, spent, slots=[j_slot], allow_protected=True)
        elif sid == 3866:
            cleanse(c.u)
            heal_pct = 40
            if not c.follow and j_slot is not None:
                if cur_j <= 0:
                    c.g.change_pp(c.i, 1, slots=[j_slot], allow_protected=True)
                else:
                    heal_pct += 5 * cur_j
                    c.g.change_pp(c.i, -cur_j, slots=[j_slot], allow_protected=True)
            c.heal(c.u.maximum * heal_pct // 100)
            c.extend_sustain('immune', 5)
            c.field('阴雨', 5, True)
            c.sustain('fengwei_active', 5)
        elif sid == 3868:
            c.u.change('魔攻', 1)
            amt = (c.u.maximum - c.u.hp) * 20 // 100 + 30 * used_j
            if amt > 0:
                c.heal(amt)
                for idx in c.a.bench():
                    c.a.members[idx].heal(amt)
            if j_slot is not None:
                if cur_j <= 0:
                    c.restore(1, exclude=c.k)
                c.g.change_pp(c.i, 1, slots=[j_slot], allow_protected=True)
            _, cur_j, _ = self._juice(c)
            opp = 1 - c.i
            foe_sel = c.g.selected[opp]
            foe_pet = c.g.info(opp)[0]
            if foe_sel is None or foe_pet.skills[foe_sel].category != '变化':
                if c.i != c.j and c.v.hp > 0:
                    pw = 40 + 30 * cur_j
                    dmg = max(1, (c.p.level * 2 // 5 + 2) * pw * c.p.magic // max(1, c.q.resist) // 50 + 2)
                    c.strike(dmg)
                if j_slot is not None:
                    c.g.change_pp(c.i, 1, slots=[j_slot], allow_protected=True)
            elif c.i != c.j:
                dmg = 20 + 20 * cur_j
                if c.v.hp > 0:
                    c.strike(dmg)
                c.splash(dmg)
        elif sid == 3869:
            if c.i != c.j:
                c.delete(1)
            if cur_j <= 0:
                if j_slot is not None:
                    c.g.change_pp(c.i, 1, slots=[j_slot], allow_protected=True)
                c.restore(1, exclude=c.k)
                before_ticks = len(c.u.ticks)
                before_negs = sum(1 for v in c.u.stages.values() if v < 0)
                cleanse(c.u)
                after_ticks = len(c.u.ticks)
                after_negs = sum(1 for v in c.u.stages.values() if v < 0)
                if after_ticks < before_ticks or after_negs < before_negs:
                    if j_slot is not None:
                        c.g.change_pp(c.i, 1, slots=[j_slot], allow_protected=True)
            else:
                if j_slot is not None:
                    c.g.change_pp(c.i, -cur_j, slots=[j_slot], allow_protected=True)
                foe_types = c.b.teams[1 - c.i].front.types
                if {'草', '龙', '神草'} & set(foe_types):
                    c.field('星云', 4, True)
                else:
                    c.field('阴雨', 4, True)
                c.extend_sustain('immune', 1)
                c.power += 20 * cur_j
                if c.i != c.j and cur_j // 2 > 0:
                    c.delete(cur_j // 2)
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 3869 and c.i != c.j:
            j_slot, _, _ = self._juice(c)
            if c.v.hp <= 0:
                if j_slot is not None:
                    c.g.change_pp(c.i, 4, slots=[j_slot], allow_protected=True)
                c.m['kougan_prio_up'] = True
            elif c.v.hp * 2 <= c.v.maximum and j_slot is not None:
                c.g.change_pp(c.i, 1, slots=[j_slot], allow_protected=True)
