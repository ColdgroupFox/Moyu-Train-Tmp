"""伊里斯 / 伊莉斯插件（血脉：折射）。"""
import affinity
import rules215 as fx
from phases import restart_follow
from pets.base import PetPlugin, reset


class _RefractionPlugin(PetPlugin):
    default_skills = (3938, 3939, 3940, 3941)
    skill_pool = (3938, 3939, 3940, 3941, 3804, 2280, 2541, 3131)
    skill_tips = {
        '幻彩陆离': '净化回血 50%，6 回合免控并召曙光；期间减伤（70+10*技能属性数）、受非神克制无视敌双攻、非光技增伤 20%。必中。',
        '独步云霓': '删敌全技 1 PP 并回自身其他技 1 PP；敌用变化技追加 2 段固伤；后手召疾风并按受击类型回血/追固伤/再删 PP。必中。',
        '光风绣虹': '无正面魔攻先手 +1；恐惧并删敌本回合技能 3 PP；克制回血否则降魔防；按技能属性数赋下次光追固伤或非光 +1 魔攻。必中。',
        '一啸长空': '敌用变化技删全技 2 PP 并回独步云霓 1 PP；敌同属性或未主动行动回 100 血连发 2 回合（光增威/非光补魔攻）。折射 3 次必中。',
    }

    def on_ally_enter(self, game, side, ally_slot, active_slot, old, turn):
        if ally_slot != active_slot and game.spec[side][ally_slot].awake:
            types = tuple(t for t in game.spec[side][active_slot].types if t not in affinity.GODS)
            if types:
                mem = game.memory[side][ally_slot]
                mem['ally_types'] = sorted(set(mem.get('ally_types', [])).union(types))

    def on_ally_active_cast(self, cast, ally_slot, ally_mem):
        if (
            ally_slot != cast.a.active
            and cast.a.members[ally_slot].hp > 0
            and cast.g.spec[cast.i][ally_slot].awake
            and cast.s.category != '变化'
            and ally_mem.get('refract', 0) < 3
        ):
            rad = ally_mem.get('radiance', 0) + 1
            if rad >= 7:
                ally_mem['radiance'] = 0
                ref = ally_mem.get('refract', 0) + 1
                ally_mem['refract'] = ref
                mate = cast.a.members[ally_slot]
                if ref == 1:
                    mate.change('魔攻', 1)
                elif ref == 2:
                    mate.change('速度', 1)
                elif ref == 3:
                    mate.change('防御', 1)
                    mate.change('魔防', 1)
            else:
                ally_mem['radiance'] = rad

    def on_enter(self, game, side, old, turn):
        pet, m = game.info(side)
        if not pet.awake:
            return
        ref = m.get('refract', 0)
        front = game.battle.teams[side].front
        if ref >= 1 and front.stages.get('魔攻', 0) < 1:
            front.change('魔攻', 1 - front.stages.get('魔攻', 0))
        if ref >= 2 and front.stages.get('速度', 0) < 1:
            front.change('速度', 1 - front.stages.get('速度', 0))
        if ref >= 3:
            if front.stages.get('防御', 0) < 1:
                front.change('防御', 1 - front.stages.get('防御', 0))
            if front.stages.get('魔防', 0) < 1:
                front.change('魔防', 1 - front.stages.get('魔防', 0))

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side == target_side and pet.awake and mem.get('refract', 0) > 0:
            return 5 * mem['refract'], 0, False
        return 0, 0, False

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid == 3940 and game.battle.teams[side].front.stages.get('魔攻', 0) <= 0:
            return 1
        return 0

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if mem['local'].get('huancai', -1) >= game.turn and n > 0:
            diff_els = len({s.element for s in defender.skills})
            n = max(1, n - (70 + 10 * diff_els))
        return n, cap

    def on_defend_params(self, cast):
        if cast.r.get('huancai', -1) >= cast.turn:
            return {'atk_ignore_positive_non_god_eff': True}
        return {}

    def on_attack_scale(self, cast):
        if not cast.follow and cast.l.get('huancai', -1) >= cast.turn and cast.s.element != '光':
            cast.scale = cast.scale * 120 // 100

    def on_check_certain(self, cast, certain):
        if cast.key == 3941 and cast.p.awake and cast.m.get('refract', 0) >= 3:
            return True
        return certain

    def on_cast_before_script(self, cast, hit):
        if cast.p.awake and not cast.follow and cast.power > 0 and cast.m.get('refract', 0) > 0:
            cast.power += 30 * cast.m['refract']

    def on_before_power_hit(self, cast):
        if cast.p.awake and not cast.follow and cast.m.get('refract', 0) >= 1 and cast.s.element == '光' and cast.i != cast.j:
            no_aff = bool(cast.v.defence.get('neutral') or fx.neutral(cast.v, '受方') or fx.neutral(cast.u, '攻方') or cast.v.defence.get('type_immune'))
            if not no_aff:
                from extensions214 import relation_types
                _, def_types = relation_types(cast.u, cast.v, '光')
                if any(affinity.calculate(t, def_types).multiplier > 1 for t in cast.m.get('ally_types', ())):
                    cast.out['special_force'] = True
        if cast.key == 3940 and cast.i != cast.j:
            atk_p = self.on_attack_params(cast)
            foe_p = cast.foe_plugin.on_defend_params(cast) if cast.foe_plugin is not None else {}
            mult = fx.skill_affinity(
                cast.u, cast.v, cast.s, cast.g.common_field(),
                force_neutral=bool(atk_p.get('neutral_attack')),
                force_deny_effective=bool(foe_p.get('deny_effective')),
                force_resist=bool(foe_p.get('force_resist')),
                force=bool(cast.out.get('special_force')),
                commit=False,
            ).multiplier
            if mult <= 1:
                cast.v.change('魔防', -1)

    def skill_3938(self, c):
        c.protect(6, 50)
        c.field('曙光', 6, True)
        c.sustain('huancai', 6)

    def skill_3939(self, c):
        hurt_p = c.g.hurt_power[c.i] > 0
        hurt_f = c.g.hurt_fixed[c.i] > 0
        c.delete(1)
        c.restore(1, exclude=c.k)
        opp = 1 - c.i
        opp_pet, _ = c.g.info(opp)
        foe_sel = c.g.selected[opp]
        if foe_sel is not None and opp_pet.skills[foe_sel].category == '变化':
            amt = min(120, int(fx.ability(c.u, c.p, '魔攻') * 15 // 100))
            c.strike(amt)
            c.strike(amt)
        if not c.first:
            c.field('疾风', 4, True)
            c.l['_dubu_hurt'] = (hurt_p, hurt_f)

    def skill_3940(self, c):
        c.status('恐惧')
        if c.g.selected[c.j] is not None:
            c.delete(3, [c.g.selected[c.j]])
        diff_els = len({s.element for s in c.p.skills})
        c.l['_guangfeng_set'] = 'light' if diff_els <= 2 else 'nonlight'

    def skill_3941(self, c):
        if not c.follow:
            opp = 1 - c.i
            opp_pet, opp_mem = c.g.info(opp)
            cur_sel = c.g.selected[opp]
            if cur_sel is not None and opp_pet.skills[cur_sel].category == '变化':
                c.delete(2)
                slots = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3939]
                if slots:
                    c.restore(1, slots=slots)
            prev_sel = opp_mem['local'].get('previous_cast')
            same_el = cur_sel is not None and prev_sel is not None and opp_pet.skills[cur_sel].element == opp_pet.skills[prev_sel].element
            no_act = cur_sel is None or (not c.first and opp_mem['local'].get('cast') is None)
            if same_el or no_act:
                c.heal(100)
                restart_follow(c.l, c.k, 2)
        else:
            own_sel = c.g.selected[c.i]
            if own_sel is not None:
                if c.p.skills[own_sel].element == '光':
                    ally_cnt = sum(len(c.g.spec[c.i][x].types) for x in c.a.bench())
                    c.power += 5 * ally_cnt
                elif c.u.stages.get('魔攻', 0) < 1:
                    c.u.change('魔攻', 1 - c.u.stages.get('魔攻', 0))

    def on_cast_after(self, c):
        if c.key == 3939:
            hurt_p, hurt_f = c.l.pop('_dubu_hurt', (False, False))
            if hurt_p and c.output > 0:
                c.heal(min(120, c.output * 30 // 100))
            if hurt_f and c.output > 0:
                c.strike(min(120, c.output * 30 // 100))
            if hurt_p and hurt_f:
                c.delete(1)
        if c.key == 3940 and c.out.get('effective') and c.output > 0:
            c.heal(min(150, c.output * 30 // 100))
        if not c.follow:
            if c.s.element == '光' and c.l.pop('guangfeng_next_light', False):
                ally_cnt = sum(len(c.g.spec[c.i][x].types) for x in c.a.bench())
                if c.i != c.j and ally_cnt > 0:
                    c.strike(15 * ally_cnt)
            elif c.s.element != '光' and c.l.pop('guangfeng_next_nonlight', False):
                c.u.change('魔攻', 1)
            mode = c.l.pop('_guangfeng_set', '')
            if mode == 'light':
                c.l['guangfeng_next_light'] = True
            elif mode == 'nonlight':
                c.l['guangfeng_next_nonlight'] = True

    def on_cast_miss(self, cast):
        if not cast.follow:
            if cast.s.element == '光':
                cast.l.pop('guangfeng_next_light', None)
            else:
                cast.l.pop('guangfeng_next_nonlight', None)

    def on_cast_passive(self, c):
        if c.m.get('refract', 0) >= 1 and c.s.element == '光' and c.i != c.j and c.out['check']['hit'] and c.v.hp > 0:
            reset(c.v, True)
        rad = c.m.get('radiance', 0)
        if rad > 0:
            c.g.heal(c.i, rad, source='真实回血')

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('radiance'):
            out.append('光彩 ' + str(mem['radiance']))
        if mem.get('refract'):
            out.append('折射 ' + str(mem['refract']))
        return out


class IrisPlugin(_RefractionPlugin):
    name = '伊里斯'
    crest = (
        '#ffe58f',
        '#c4871a',
        'M24 4 30 17 44 19 33 28 36 42 24 35 12 42 15 28 4 19 18 17Z',
    )


class ElisPlugin(_RefractionPlugin):
    name = '伊莉斯'
    crest = (
        '#ff9ed2',
        '#3d7fe8',
        'M24 5 33 16 44 24 33 32 24 43 15 32 4 24 15 16Z',
    )
