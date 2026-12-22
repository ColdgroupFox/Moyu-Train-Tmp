"""路西法（3307）宠物插件。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse


class LuciferPlugin(PetPlugin):
    name = '路西法'
    default_skills = (3669, 3670, 3671, 3672)
    skill_pool = (3669, 3670, 3671, 3672, 1177, 962)
    self_target_skills = frozenset({3669, 3670, 1177})
    repeat_skills = {3670: 3}
    independent_skills = {1177: ('效果',), 962: ('效果',)}
    innate_immunities = frozenset({'诅咒'})
    crest = ('#59427a', '#e6b83c', 'M24 6l8 12-8 6-8-6zM14 26l10 14 10-14-10 4z')
    skill_tips = {
        '堕落晨星': '净化回血，晨星召曙光/堕落召暗黑城 6 回合；免疫异常负面 6 回合，受克制 -25%，主动克制回空 PP；晨星与恶魔互克，堕落攻光必克且减固伤。携带时首登场耗印记获 100% 盾。',
        '腐化蛊惑': '目标为自身（不受致盲）。连续至多 4 回合；首回合记录敌及其技能，后续未使用则+1魔攻追固伤，使用则停止并赋予蛊惑（非抵抗威力变抵抗）、回敌血删全技 2 PP 召暗黑城回他技 2 PP。',
        '炼狱铸权': '按狡黠印记增威；恐惧删本回合 3 PP（曙光加印记且被免多删 1 PP）；堕落必中召血月降敌下招先手；印记 >=1 强化/吸光系血，>=2 追 50% 固伤。',
        '破魔明光': '按狡黠印记降威；诅咒删全技 1 PP，非血月召曙光，蛊惑增伤 20%；晨星必中攻恶魔多删 PP+1 魔攻；堕落击杀不再降威，暗黑城改按恶魔算克制。',
        '深渊魔能': '强化自身 2 级魔攻，回复自身其他技能 1 PP。miss 仍生效。',
        '聚能光照': '威力伤害后强化自身 2 级魔攻。miss 仍提供强化。',
    }

    def _has_3669(self, pet):
        return any(s.sid == 3669 for s in pet.skills)

    def _gain_mark(self, game, side, pet, mem, cnt=1):
        if cnt <= 0:
            return
        cur = mem.get('jiaoxia', 0)
        new_val = min(3, cur + cnt)
        mem['jiaoxia'] = new_val
        if new_val > 0:
            game.heal(side, new_val)
        if self._has_3669(pet) and mem.get('chenxing_state'):
            mem['chenxing_state'] = False
            mem['duoluo_state'] = True

    def on_enter_always(self, game, side, old, turn):
        pet, mem = game.info(side)
        if mem.get('entries', 0) == 1 and self._has_3669(pet):
            mem['chenxing_state'] = True

    def on_enter(self, game, side, old, turn):
        pet, mem = game.info(side)
        if mem.get('entries', 0) == 1:
            mem['jiaoxia'] = 3
            if self._has_3669(pet):
                mem['jiaoxia'] = 0
                mem['chenxing_state'] = True
                front = game.battle.teams[side].front
                front.shield += front.maximum
        else:
            if self._has_3669(pet) and mem.get('duoluo_state') and mem.get('jiaoxia', 0) == 0:
                self._gain_mark(game, side, pet, mem, 1)

    def on_check_certain(self, cast, certain):
        if cast.key == 3671 and cast.m.get('duoluo_state'):
            return True
        if cast.key == 3672 and cast.m.get('chenxing_state'):
            return True
        return certain

    def on_attack_params(self, cast):
        params = {}
        if remaining_sustain(cast.l, 'duoluo_buff', cast.turn) > 0:
            if cast.m.get('chenxing_state') and '恶魔' in cast.v.types:
                params['force_effective'] = True
            elif cast.m.get('duoluo_state') and '光' in cast.v.types:
                params['force_effective'] = True
        if cast.key == 3672 and cast.m.get('duoluo_state') and cast.g.common_field() == '暗黑城':
            if not params.get('force_effective'):
                params['skill_element'] = '恶魔'
        return params

    def on_defend_params(self, cast):
        if (
            remaining_sustain(cast.r, 'duoluo_buff', cast.turn) > 0
            and cast.q.name == '路西法'
            and cast.g.info(cast.j)[1].get('chenxing_state')
            and '恶魔' in cast.u.types
        ):
            return {'force_effective': True}
        return {}

    def on_attack_scale(self, cast):
        if cast.key == 3672 and cast.r.get('guhuo'):
            cast.scale = cast.scale * 120 // 100

    def on_defend_scale(self, cast):
        if cast.q.awake and cast.g.first == cast.j:
            rel = str(cast.out.get('relation', ''))
            if rel in ('1', '1.0'):
                cast.scale = cast.scale * 50 // 100
        if remaining_sustain(cast.r, 'duoluo_buff', cast.turn) > 0:
            if cast.out.get('effective'):
                cast.scale = cast.scale * 75 // 100

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem.get('local', {})
        if fixed > 0 and remaining_sustain(loc, 'duoluo_buff', game.turn) > 0 and mem.get('duoluo_state'):
            red = max(40, 20 + 20 * mem.get('jiaoxia', 0))
            fixed = max(1, fixed - red)
        return main, fixed, cap

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if defender.awake and getattr(game, '_segment_power', False):
            cast = getattr(game, '_active_cast', None)
            rel = str(cast.out.get('relation', '')) if cast is not None else ''
            if rel.startswith('1/'):
                self._gain_mark(game, side, defender, mem, 1)
            if getattr(game, '_segment_effective', False) and n > 100 and mem.get('jiaoxia', 0) > 0:
                mem['jiaoxia'] -= 1
                cap = 100 if cap is None else min(cap, 100)
        return n, cap

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if target_side != owner_side and mem.get('local', {}).get('pomo_heal_down_until', -1) >= game.turn:
            return 0, 40, False
        return 0, 0, False

    def skill_3669(self, c):
        c.protect(6, 50)
        c.sustain('negative', 6)
        c.u.immune_down = True
        c.sustain('duoluo_buff', 6)
        if c.m.get('chenxing_state'):
            c.field('曙光', 6, True)
        elif c.m.get('duoluo_state'):
            c.field('暗黑城', 6, False)

    def skill_3670(self, c):
        foe_side = 1 - c.i
        foe_team = c.b.teams[foe_side]
        foe_front = foe_team.front
        foe_loc = c.g.info(foe_side)[1]['local']
        from segments import segment
        if not c.follow:
            c.l['fuhua_foe'] = [foe_side, foe_team.active]
            c.l['fuhua_skill'] = c.g.selected[foe_side]
            amt = min(200, (c.u.maximum - c.u.hp) * 25 // 100 + 20 * c.m.get('jiaoxia', 0))
            c.heal(amt)
            segment(c.g, foe_side, amt, source=c.i, enemy_skill=False)
        else:
            rec = c.l.get('fuhua_foe')
            if rec != [foe_side, foe_team.active]:
                return
            foe_sel = c.g.selected[foe_side]
            if foe_sel is not None and foe_sel == c.l.get('fuhua_skill'):
                c.l['follow'] = [x for x in c.l.get('follow', ()) if x != c.k]
                foe_loc['guhuo'] = True
                c.g.heal(foe_side, 40 + foe_front.maximum * 30 // 100)
                c.g.change_pp(foe_side, -2)
                c.field('暗黑城', 6, False)
                c.restore(2, exclude=c.k)
            else:
                c.u.change('魔攻', 1)
                dem_light = sum(
                    1 for s_side in (0, 1)
                    for q in c.g.spec[s_side]
                    if '恶魔' in q.types or '光' in q.types
                )
                dead_foe = sum(1 for m in foe_team.members if m.hp <= 0)
                segment(c.g, foe_side, min(150, 40 + 20 * dem_light + 15 * dead_foe), source=c.i, enemy_skill=False)

    def skill_3671(self, c):
        marks = c.m.get('jiaoxia', 0)
        c.power += 20 * marks
        res = c.g.apply_status(c.j, '恐惧', source=c.i)
        c.log('恐惧', result=res)
        del_n = 3
        if c.g.common_field() == '曙光':
            self._gain_mark(c.g, c.i, c.p, c.m, 1)
            if res == '免疫':
                del_n += 1
        foe_sel = c.g.selected[c.j]
        if foe_sel is not None:
            c.delete(del_n, [foe_sel])
        if c.m.get('duoluo_state'):
            c.field('血月', 3, True)
            c.r['lianyu_prio_minus'] = True
        marks = c.m.get('jiaoxia', 0)
        if marks >= 1:
            if c.u.stages.get('魔攻', 0) < 2:
                c.u.change('魔攻', 1)
            if '光' in c.v.types:
                amt = min(120, c.v.maximum * 15 // 100)
                c.strike(amt)
                c.heal(amt)
        if marks >= 2:
            c.l['lianyu_after'] = True

    def skill_3672(self, c):
        if not c.m.get('pomo_no_decay'):
            c.power = max(1, c.power - 20 * c.m.get('jiaoxia', 0))
        c.status('诅咒')
        del_n = 1
        if c.m.get('chenxing_state') and '恶魔' in c.v.types:
            del_n += 1
        c.delete(del_n)
        if c.g.fields.weather.active != '血月':
            c.field('曙光', 3, True)
        if c.m.get('chenxing_state'):
            if '恶魔' in c.v.types:
                c.u.change('魔攻', 1)
            if c.g.fields.environment.active == '暗黑城':
                from extensions214 import clear_board
                clear_board(c.g, '无条件')
                c.u.change('魔攻', 1)
        elif c.m.get('duoluo_state'):
            c.l['pomo_duoluo_ko_check'] = True
            if c.g.common_field() == '暗黑城':
                c.l['pomo_heal_down_until'] = c.turn + 3

    def skill_1177(self, c):
        c.u.change('魔攻', 2)
        c.restore(1, exclude=c.k)

    def skill_962(self, c):
        c.l['juneng_after'] = True

    def on_cast_miss(self, cast):
        if cast.key == 962:
            cast.u.change('魔攻', 2)

    def on_cast_after(self, cast):
        rel = str(cast.out.get('relation', ''))
        if cast.p.awake and rel.startswith('1/'):
            self._gain_mark(cast.g, cast.i, cast.p, cast.m, 1)
        if (
            not cast.follow
            and cast.s.power > 0
            and cast.output > 0
            and remaining_sustain(cast.l, 'duoluo_buff', cast.turn) > 0
            and cast.out.get('effective')
        ):
            empty_slots = [idx for idx, v in enumerate(cast.own) if v <= 0]
            if empty_slots:
                cast.restore(1, slots=empty_slots)
        if cast.l.pop('lianyu_after', False) and cast.output > 0 and cast.v.hp > 0:
            cast.strike(min(150, cast.output * 50 // 100))
        if cast.l.pop('pomo_duoluo_ko_check', False) and cast.i != cast.j and cast.v.hp <= 0:
            cast.m['pomo_no_decay'] = True
        if cast.l.pop('juneng_after', False):
            cast.u.change('魔攻', 2)

    def status_badges(self, game, side, slot, mem):
        badges = []
        jx = mem.get('jiaoxia', 0)
        if jx:
            badges.append(f'狡黠 {jx}')
        if mem.get('chenxing_state'):
            badges.append('晨星')
        elif mem.get('duoluo_state'):
            badges.append('堕落')
        if remaining_sustain(mem.get('local', {}), 'duoluo_buff', game.turn) > 0:
            badges.append('免疫异常')
        return badges

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        if game.info(foe_side)[1].get('local', {}).get('guhuo'):
            return ['蛊惑']
        return []
