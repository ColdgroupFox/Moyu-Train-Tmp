"""圣灵草王 (pet_id=2449) — 草，无血脉。"""
from pets.base import PetPlugin, positive, cleanse
from pets.common_skills import SUPPLEMENTAL_META


_RESIST_GRASS = frozenset({'火', '草', '毒', '翼', '虫', '龙', '机械', '神火', '神草'})


class ShenglingCaowangPlugin(PetPlugin):
    name = '圣灵草王'
    crest = ('草', '圣灵', '圣灵草王')
    talent_override = ('无血脉', 0)
    default_skills = (1877, 90028, 90029, 1880)
    skill_pool = (1877, 90028, 90029, 1880, 90026, 90025, 90024, 90027)
    supplemental_skills = frozenset({90028, 90029, 90026, 90025, 90024, 90027})
    extra_skill_meta = SUPPLEMENTAL_META
    self_target_skills = frozenset({1877})
    independent_skills = {1880: ('效果',)}

    skill_tips = {
        '自然之友': '净化回 40% 血，6 回合免控免负面并召芬芳；首回合存活草系队友>=3 则 5 回合全队减威力伤 25%（换下延续至结束），有阵亡草系队友则 2 回合限伤。',
        '召唤草灵': '删敌全技 2 PP，先手对抵抗草系获 1 回合必闪；恐惧（被免回其他 1 PP 并+1 魔攻上限 3）；按草系队友与正面强化增威，威力后强制重置除魔攻外正面。miss 仍生效。',
    }

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if loc.get('ziran_cap', -1) >= game.turn:
            cval = loc.get('ziran_cap_val')
            if cval is not None:
                cap = cval if cap is None else min(cap, cval)
        return n, cap

    def on_team_defend_scale(self, game, side, slot, mem, atk_pet, def_pet, skill):
        red = mem.get('ziran_team_red')
        if red and (red.get('perm') or red.get('until', -1) >= game.turn):
            return 75
        return 100

    def on_exit(self, game, side, exiting_slot, pet, mem):
        red = mem.get('ziran_team_red')
        if red and red.get('until', -1) >= game.turn:
            red['perm'] = True
        foe_team = game.battle.teams[1 - side]
        for k in list(foe_team.stage_locks):
            if foe_team.stage_locks[k].get('source') == 'caozhishouhu':
                foe_team.lock_stage(k, remove=True)

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        foe_team = game.battle.teams[foe_side]
        for k in list(foe_team.stage_locks):
            if foe_team.stage_locks[k].get('source') == 'caozhishouhu':
                foe_team.lock_stage(k, remove=True)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'ziran_team_red_timer':
            red = mem.get('ziran_team_red')
            if red and not red.get('perm'):
                mem.pop('ziran_team_red', None)
                from team_auras import update
                update(game, side, game.battle.teams[side].active, 'def', '圣灵草王:自然之友', expired=True)

    def on_skill(self, c, sid):
        if sid == 1877:
            cleanse(c.u)
            c.heal(c.u.maximum * 40 // 100)
            c.extend_sustain('immune', 6)
            c.sustain('negative', 6)
            c.u.immune_down = True
            c.field('芬芳', 6)
            if not c.follow:
                alive_grass = sum(1 for idx in c.a.bench() if '草' in c.g.spec[c.i][idx].types)
                if alive_grass >= 3:
                    from team_auras import grant
                    permanent = c.m.get('ziran_team_red', {}).get('perm', False)
                    c.m['ziran_team_red'] = {'until': c.turn + 5, 'perm': permanent}
                    c.sustain('ziran_team_red_timer', 5)
                    grant(c, 'def', '圣灵草王:自然之友')
                dead_grass = sum(
                    1 for idx, m in enumerate(c.a.members)
                    if idx != c.a.active and m.hp <= 0 and '草' in c.g.spec[c.i][idx].types
                )
                if dead_grass > 0:
                    c.l['ziran_cap_val'] = max(1, c.u.maximum // (1 + dead_grass))
                    c.sustain('ziran_cap', 2)
        elif sid == 1880:
            foe_types = c.b.teams[1 - c.i].front.types
            if c.i != c.j:
                c.delete(2)
            if c.first and (_RESIST_GRASS & set(foe_types)):
                c.sustain('dodge', 1)
            if c.i != c.j:
                res = c.g.apply_status(c.j, '恐惧', source=c.i)
                c.log('恐惧', result=res)
                if res == '免疫':
                    dead_allies = sum(1 for idx, m in enumerate(c.a.members) if idx != c.a.active and m.hp <= 0)
                    ex_ids = (1877,) if dead_allies >= 3 else ()
                    c.restore(1, exclude=c.k, exclude_ids=ex_ids)
                    if c.u.stages.get('魔攻', 0) < 3:
                        c.u.change('魔攻', 1)
            alive_grass = sum(1 for idx in c.a.bench() if '草' in c.g.spec[c.i][idx].types)
            pos = positive(c.u)
            pos_items = len(pos)
            max_pos = max(pos.values(), default=0)
            c.power += 25 * alive_grass + 20 * pos_items + 15 * max_pos
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 1880 and c.u.hp > 0:
            for k in list(positive(c.u)):
                if k != '魔攻':
                    c.u.change(k, mode='reset', force=True, bypass_lock=True)
