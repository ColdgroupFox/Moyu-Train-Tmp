"""玄光锦瑶·昭愿插件（无血脉）。"""
from phases import restart_follow
from pets.base import PetPlugin, cleanse


class JinyaoZhaoyuanPlugin(PetPlugin):
    name = '玄光锦瑶·昭愿'
    talent_override = ('无血脉', 0)
    default_skills = (3870, 3871, 3872, 3873)
    skill_pool = (3870, 3871, 3872, 3873)
    self_target_skills = frozenset({3870})
    innate_immunities = frozenset({'睡眠', '迷惑'})
    crest = (
        '#ffb0e6',
        '#9c287b',
        'M24 6c4 0 7 4 7 8 0 6-5 9-7 13-2-4-7-7-7-13 0-4 3-8 7-8Zm-9 24c4-3 14-3 18 0-3 6-15 6-18 0Z',
    )
    skill_tips = {
        '魔力樱桃': '净化回 50%，6 回合免控降伤 30%（克制/暴击威伤概率再-30% 或+60%）；首回合奇偶位召曙光/乐园，期间每回合切非优势场并+1 魔攻或叠盾。',
        '幸运占卜': '连发 4 回合（连续主动小概率自删全 2）；首回合按天气/环境随机触发回血增威/+3 魔攻免负/降敌疗/固伤群删；后续打固伤并随机强化/删 PP。必中。',
        '坩埚预言': '删本招 3 PP，+1 魔攻按场回合增威；未受伤随机追 30% 固伤/延天气 6；场下未满血队友回 100 血并随机±2 双攻。miss 无效。',
        '糖果卜运': '删全 1 回其他 1；独立随机迷惑/恐惧/沉睡；高于敌血多删 1 且随机敌护盾虚弱/删 PP 平血；不高于敌血多回 1 且随机自盾+1 魔攻/回满追固伤。必中。',
    }

    @staticmethod
    def _chance(game, pct=50):
        return game.rng.randrange(100) < pct

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem.get('local', {})
        if loc.get('moli_cherry', -1) >= game.turn:
            w = game.fields.weather.active
            e = game.fields.environment.active
            if w and w != '曙光':
                from extensions214 import cast_ground
                cast_ground(game, side, '曙光', 4, True)
                game.battle.teams[side].front.change('魔攻', 1)
            if e and e != '乐园':
                from extensions214 import cast_ground
                cast_ground(game, side, '乐园', 4, True)
                front = game.battle.teams[side].front
                add = max(0, min(200, front.shield + 60) - front.shield)
                if add > 0:
                    front.give_shield(add, stack=True)

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n > 0 and mem.get('local', {}).get('moli_cherry', -1) >= game.turn:
            n = n * 70 // 100
            is_pwr = getattr(game, '_segment_power', False)
            is_eff_or_crit = getattr(game, '_segment_effective', False) or getattr(game, '_segment_critical', False)
            if is_pwr and is_eff_or_crit:
                if self._chance(game, 50):
                    n = n * 70 // 100
                if self._chance(game, 50):
                    n = n * 160 // 100
        return n, cap

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        loc = owner_mem.get('local', {})
        if loc.get('zhanbu_heal_down_target') == [foe_side, exiting_slot]:
            loc.pop('zhanbu_heal_down_target', None)

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if target_side == 1 - owner_side:
            tgt = mem.get('local', {}).get('zhanbu_heal_down_target')
            if tgt == [target_side, game.battle.teams[target_side].active]:
                return 0, 50, False
        return 0, 0, False

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.s.category != '变化' and cast.l.pop('zhanbu_next_power80', False):
            cast.power += 80

    def skill_3870(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 6)
        c.sustain('moli_cherry', 6)
        if c.k % 2 == 0:
            if not c.field('曙光', 6, True):
                c.field('乐园', 6)
        else:
            if not c.field('乐园', 6):
                c.field('曙光', 6, True)

    def skill_3871(self, c):
        foe_side = 1 - c.i
        foe_sel = c.g.selected[foe_side]
        foe_spec = c.g.info(foe_side)[0]
        if not c.follow:
            if c.l.get('previous_cast') == c.k and self._chance(c.g, 25):
                c.g.change_pp(c.i, -2)
            restart_follow(c.l, c.k, 3)
            c.l['zhanbu_foe_sid'] = foe_spec.skills[foe_sel].sid if foe_sel is not None else None
            if c.g.fields.weather.active:
                if self._chance(c.g, 50):
                    c.heal(80)
                    c.l['zhanbu_next_power80'] = True
                if self._chance(c.g, 25):
                    c.u.change('魔攻', 3)
                    c.extend_sustain('negative', 1)
                    c.u.immune_down = True
            if c.g.fields.environment.active:
                if self._chance(c.g, 50):
                    c.l['zhanbu_heal_down_target'] = [foe_side, c.b.teams[foe_side].active]
                if c.i != c.j and self._chance(c.g, 25):
                    if c.v.hp > 0:
                        c.strike(80)
                    for idx, s in enumerate(c.q.skills):
                        del_pp = s.pp * 30 // 100
                        if del_pp > 0:
                            c.delete(del_pp, [idx])
        else:
            f_rounds = max(c.g.fields.weather.rounds if c.g.fields.weather.active else 0,
                           c.g.fields.environment.rounds if c.g.fields.environment.active else 0)
            if c.i != c.j and c.v.hp > 0:
                c.strike(min(120, 50 + 10 * f_rounds))
            rec_sid = c.l.get('zhanbu_foe_sid')
            if foe_sel is not None and rec_sid is not None and foe_spec.skills[foe_sel].sid == rec_sid:
                if self._chance(c.g, 50):
                    c.u.change('魔攻', 1)
                    if c.i != c.j:
                        c.delete(3, [foe_sel])
                if c.i != c.j and self._chance(c.g, 50):
                    c.v.change('魔攻', 1)
                    if c.l.get('selected') is not None:
                        c.g.change_pp(c.i, -3, slots=[c.l['selected']])

    def skill_3872(self, c):
        if c.i != c.j and c.g.selected[c.j] is not None:
            c.delete(3, [c.g.selected[c.j]])
        c.u.change('魔攻', 1)
        f_rounds = max(c.g.fields.weather.rounds if c.g.fields.weather.active else 0,
                       c.g.fields.environment.rounds if c.g.fields.environment.active else 0)
        c.power += min(165, 15 * f_rounds)
        if c.g.hurt[c.i] == 0:
            if self._chance(c.g, 50):
                c.l['_ganguo_after_fixed'] = True
            if self._chance(c.g, 25) and c.g.fields.weather.active:
                from extensions214 import adjust_board
                adjust_board(c.g, '天气', 6)
        for idx in c.a.bench():
            mate = c.a.members[idx]
            if mate.hp > 0 and mate.hp < mate.maximum:
                mate.heal(100)
                if self._chance(c.g, 50):
                    mate.change('攻击', 2)
                    mate.change('魔攻', 2)
                if self._chance(c.g, 50):
                    mate.change('攻击', -2)
                    mate.change('魔攻', -2)
                break

    def skill_3873(self, c):
        if c.i != c.j:
            c.delete(1)
        c.restore(1, exclude=c.k)
        if c.i != c.j:
            for st, deep in (('迷惑', False), ('恐惧', False), ('睡眠', True)):
                if self._chance(c.g, 50):
                    c.log(st, result=c.g.apply_status(c.j, st, deep=deep, source=c.i))
        foe_u = c.b.teams[1 - c.i].front
        if c.u.hp > foe_u.hp:
            if c.i != c.j:
                c.delete(1)
                if self._chance(c.g, 50) and c.v.hp > 0:
                    c.v.give_shield(60, stack=True)
                    c.r['power_weak'] = {'pct': 30, 'until': 999999, 'source': [c.i, c.a.active], 'perm': True}
                if self._chance(c.g, 25) and c.v.hp > 0:
                    if c.last is not None:
                        c.delete(3, [c.last])
                    if c.v.hp < c.u.hp:
                        c.g.heal(c.j, c.u.hp - c.v.hp)
        else:
            c.restore(1)
            if self._chance(c.g, 50):
                add = max(0, min(200, c.u.shield + 60) - c.u.shield)
                if add > 0:
                    c.u.give_shield(add, stack=True)
                c.u.change('魔攻', 1)
            if self._chance(c.g, 25):
                lost = c.u.maximum - c.u.hp
                gain = c.heal(lost)
                if c.i != c.j and gain > 0 and c.v.hp > 0:
                    c.strike(min(300, gain))

    def on_cast_after(self, c):
        if c.key == 3872 and c.l.pop('_ganguo_after_fixed', False) and c.i != c.j and c.output > 0 and c.v.hp > 0:
            c.strike(min(150, c.output * 30 // 100))

    def status_badges(self, game, side, slot, mem):
        return ['魔力樱桃'] if mem.get('local', {}).get('moli_cherry', -1) >= game.turn else []
