"""荷裳仙灵 (pet_id=3368) — 水/草，单血脉：守壁术 (58)。"""
from phases import restart_follow
from pets.base import PetPlugin, cleanse, reset_all


class HeshangXianlingPlugin(PetPlugin):
    name = '荷裳仙灵'
    crest = ('水', '草', '守壁术')
    default_skills = (3820, 3821, 3822, 2725)
    skill_pool = (3820, 3821, 3822, 2725, 3316, 1632, 1310, 1921)
    self_target_skills = frozenset({3820, 3821})

    skill_tips = {
        '玉立碧荷': '净化回 50% 血，6 回合免控召阴雨：非芬芳威伤降 25%，破盾回队友 15% 血，每回合按荷露回血（3 露转莲花法宝+2 魔攻）；持法宝增疗 50% 且血脉盾升至 180。',
        '水佩风裳': '回 30% 已损并免非掉血异常，净化对手获荷露吸 PP；先手按敌技类型获露或耗露删 PP；持法宝额外发动 2 回合固伤并召芬芳。',
        '雨浥红蕖': '迷惑删全 1 回其他 1，转移异常负面；敌先手低于记录值删 PP+1 且+1 魔攻；持法宝追固伤并为场下最高基础魔攻队友+1 魔攻。必中。',
        '仙萃之杖': '非强制重置敌正负面删本回合 PP；芬芳回队友并波及，否则+1 魔攻追固伤；用后 PP<=5 为空 PP 技回 2 PP。必中。',
        '缘梦初醒': '删全 1 且 2 回合免控；净化双方，净化自身召梦境降敌魔防，净化对手额外发动 1~4 回合回血回 PP。必中。',
    }

    _NON_DOTS = frozenset({'睡眠', '冰冻', '恐惧', '麻醉', '迷惑', '混乱', '束缚'})

    def is_immune(self, game, side, pet, mem, status):
        if (
            mem.get('local', {}).get('shuip_imm_turn') == game.turn
            and status in self._NON_DOTS
            and getattr(game, 'first', None) == side
            and getattr(game, '_status_source', 1 - side) == 1 - side
        ):
            return True
        return False

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        owner_mem.get('local', {}).pop('shuip_rec_prio', None)

    def on_defend_scale(self, cast):
        if cast.q.awake and cast.out.get('effective'):
            cast.scale = cast.scale * 70 // 100
        if cast.r.get('yuli_active', -1) >= cast.turn and cast.g.common_field() != '芬芳':
            cast.scale = cast.scale * 75 // 100

    def on_cast_passive(self, c):
        if c.p.awake and c.s.category == '变化':
            target_sh = 180 if c.m.get('lotus_relic') else 120
            if c.u.shield < target_sh:
                c.u.shield = target_sh

    def on_segment_post(self, game, side, defender, mem, result):
        if result.get('shield_broken') and mem.get('local', {}).get('yuli_active', -1) >= game.turn:
            team = game.battle.teams[side]
            amt = team.front.maximum * 15 // 100
            for idx in team.bench():
                team.members[idx].heal(amt)

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side == target_side and mem.get('lotus_relic'):
            return 50, 0, False
        return 0, 0, False

    def on_duration_tick(self, game, side, pet, mem, key, left_after, slot, emit):
        if key == 'yuli_active':
            self._tick_yuli(game, side, mem)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'yuli_active':
            self._tick_yuli(game, side, mem)

    @staticmethod
    def _tick_yuli(game, side, mem):
        front = game.battle.teams[side].front
        if front.hp <= 0:
            return
        dew = mem.get('lotus_dew', 0)
        if dew > 0:
            game.heal(side, 20 * dew)
        if dew >= 3 and not mem.get('lotus_relic'):
            mem['lotus_dew'] = 0
            mem['lotus_relic'] = 1
            front.change('魔攻', 2)

    def on_skill(self, c, sid):
        opp = 1 - c.i
        if sid == 3820:
            cleanse(c.u)
            c.heal(c.u.maximum * 50 // 100)
            c.extend_sustain('immune', 6)
            c.field('阴雨', 6, True)
            c.sustain('yuli_active', 6)
        elif sid == 3821:
            if c.follow:
                pw = 120
                roll = c.g.rng.randint(80, 100)
                dmg = max(1, ((c.p.level * 2 // 5 + 2) * pw * c.p.magic // max(1, c.q.resist) // 50 + 2) * roll // 100)
                if c.v.hp > 0:
                    c.strike(dmg)
                c.field('芬芳', 6)
                return
            c.heal((c.u.maximum - c.u.hp) * 30 // 100)
            c.l['shuip_imm_turn'] = c.turn
            foe_sel = c.g.selected[opp]
            foe_pet = c.g.info(opp)[0]
            if foe_sel is not None:
                c.l['shuip_rec_prio'] = foe_pet.skills[foe_sel].priority
            foe_front = c.g.battle.teams[opp].front
            cleared = len(foe_front.ticks) + sum(1 for v in foe_front.stages.values() if v < 0)
            if cleared > 0:
                cleanse(foe_front)
                c.m['lotus_dew'] = min(3, c.m.get('lotus_dew', 0) + cleared)
                c.g.change_pp(opp, -1)
                c.restore(1)
            if c.first and foe_sel is not None:
                if foe_pet.skills[foe_sel].category == '变化':
                    c.m['lotus_dew'] = min(3, c.m.get('lotus_dew', 0) + 1)
                    c.l['convert_later'] = c.turn
                elif c.m.get('lotus_dew', 0) > 0:
                    c.m['lotus_dew'] -= 1
                    c.g.change_pp(opp, -3, slots=[foe_sel])
            if c.m.get('lotus_relic'):
                restart_follow(c.l, c.k, 2)
        elif sid == 3822:
            c.status('迷惑')
            c.delete(1)
            c.restore(1, exclude=c.k)
            own_ticks = list(c.u.ticks)
            own_negs = [(k, v) for k, v in c.u.stages.items() if v < 0]
            cleanse(c.u)
            if c.v.hp > 0:
                for st in own_ticks:
                    c.g.apply_status(c.j, st, source=c.i)
                for k, v in own_negs:
                    c.v.change(k, v, force=False)
            foe_sel = c.g.selected[c.j]
            rec_prio = c.l.get('shuip_rec_prio')
            if foe_sel is not None and rec_prio is not None and c.q.skills[foe_sel].priority < rec_prio:
                c.delete(1)
                c.u.change('魔攻', 1)
        elif sid == 2725:
            dropped = reset_all(c.v, force=False)
            if dropped > 0 and c.g.selected[c.j] is not None:
                c.delete(min(3, dropped), slots=[c.g.selected[c.j]])
            if c.g.common_field() == '芬芳':
                for idx in c.a.bench():
                    c.a.members[idx].heal(100)
                c.splash(30 * len(c.a.bench()))
            else:
                if c.u.stages.get('魔攻', 0) < 3:
                    c.u.change('魔攻', 1)
                dead_cnt = sum(1 for m in c.a.members if m.hp <= 0)
                dmg = max(20 * len(c.a.bench()), 30 * dead_cnt)
                if dmg > 0 and c.v.hp > 0:
                    c.strike(dmg)
            if c.own[c.k] <= 5:
                empty = [idx for idx, pp in enumerate(c.own) if pp <= 0]
                if empty:
                    c.restore(2, slots=empty)
        elif sid == 3316:
            if c.follow:
                c.heal(c.u.maximum * 15 // 100)
                c.restore(1, slots=[c.k])
                return
            c.delete(1)
            c.extend_sustain('immune', 2)
            own_bad = len(c.u.ticks) + sum(1 for v in c.u.stages.values() if v < 0)
            if own_bad > 0:
                cleanse(c.u)
                c.field('梦境', 3)
                c.v.change('魔防', -own_bad, force=False)
            foe_bad = len(c.v.ticks) + sum(1 for v in c.v.stages.values() if v < 0)
            if foe_bad > 0:
                cleanse(c.v)
                restart_follow(c.l, c.k, min(4, 1 + foe_bad))
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 3822 and c.m.get('lotus_relic') and c.output > 0:
            if c.v.hp > 0:
                c.strike(min(150, c.output * 25 // 100))
            bench = c.a.bench()
            if bench:
                tgt = max(bench, key=lambda idx: (c.g.spec[c.i][idx].magic, -idx))
                c.a.members[tgt].change('魔攻', 1)

    def status_badges(self, game, side, slot, mem):
        badges = []
        dew = mem.get('lotus_dew', 0)
        if dew > 0:
            badges.append(f'荷露 {dew}')
        if mem.get('lotus_relic'):
            badges.append('莲花法宝')
        return badges
