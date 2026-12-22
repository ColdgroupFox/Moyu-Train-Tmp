"""戟叶蓼插件（血脉：迅捷）。"""
from dataclasses import replace
from math import ceil
import damage_core
import rules215 as fx
from extensions214 import adjust_board
from phases import restart_follow
from pets.base import PetPlugin


class JiyeliaoPlugin(PetPlugin):
    name = '戟叶蓼'
    default_skills = (3643, 3644, 3645, 3646)
    skill_pool = (3643, 3644, 3645, 3646, 2809, 1313, 1753, 2006)
    self_target_skills = frozenset({3643})
    CUILING_NAMES = frozenset({'戟叶蓼', '桃夭', '荷裳仙灵', '绿藤协灵', '橙阳庆灵'})
    innate_immunities = frozenset({'中毒', '剧毒'})
    crest = (
        '#fff0a6',
        '#8c6d1f',
        'M24 4v40M14 14l10-10 10 10M12 24h24M16 32l8-6 8 6',
    )
    skill_tips = {
        '隐刺': '净化异常与除速度外负面，回 45%+30% 速度血，有天气召曙光，6 回合免控；提升双防、降固伤、受主动威力伤反伤；带隐刺迅捷+100 速（未觉醒-100），首格首次用后换下先手 12。',
        '祛毒': '清环境（成功删全 1+1 隐刺，瘴气再+1）；回血打等量固伤；敌魔法技 2 回合按物攻物防结算，物理技下两次威力+50% 敌基础威；按先手差升/降速；后手回其他 1；打毒系追固伤必闪。必中。',
        '裂戟': '曙光+1 隐刺否则+1 攻召曙光 3 回合；删全 1 回血（同先手+1）；按速度与半血差增威或追固伤；<50% 血重置速强回血。必中。',
        '理气': '删最近 3 +1 攻，净异常再+1 攻；重置速强回前 N 技 1 PP 并连发；按场下萃灵队友数追固伤、增威、全队回血并-1 物防。',
    }

    @staticmethod
    def _has_3643(pet):
        return any(s.sid == 3643 for s in getattr(pet, 'skills', ()))

    def _sync_speed_mod(self, game, side, pet, mem):
        front = game.battle.teams[side].front
        if self._has_3643(pet):
            delta = 100 if pet.awake else -100
        elif pet.awake:
            delta = 30
        else:
            delta = 0
        if delta:
            front.modify('xunjie_spd', '提升速度', '全部', delta, 9999)
        else:
            front.modifiers.pop('xunjie_spd', None)

    def on_enter_always(self, game, side, old, turn):
        pet, mem = game.info(side)
        self._sync_speed_mod(game, side, pet, mem)

    def on_round_prepare(self, game, side, pet, mem):
        self._sync_speed_mod(game, side, pet, mem)

    def on_defend_params(self, cast):
        if cast.r.get('yinci', -1) >= cast.turn:
            spd = fx.speed(cast.v, cast.q)
            bonus = min(300, max(100, cast.v.maximum * 50 // 100 - spd * 40 // 100))
            return {'def_flat': bonus}
        return {}

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if fixed > 0 and mem.get('local', {}).get('yinci', -1) >= game.turn:
            spd = fx.speed(game.battle.teams[side].front, defender)
            red = min(100, spd * 20 // 100)
            fixed = max(0, fixed - red)
        return main, fixed, cap

    def on_power_hit_reflect(self, cast, n, result):
        if cast.r.get('yinci', -1) >= cast.turn and cast.i != cast.j:
            po = result.get('power_output', 0)
            if po > 0 and cast.u.hp > 0:
                is_phys = not cast.s.magic
                has_spd_stage = cast.v.stages.get('速度', 0) != 0
                if is_phys or has_spd_stage:
                    yc = cast.n.get('yinci_layers', 0)
                    amt = min(150, n * (40 + 15 * yc) // 100)
                    if amt > 0:
                        from segments import segment
                        loss = segment(cast.g, cast.i, amt, source=cast.j, skill_element='普通', enemy_skill=False)
                        cast.log('隐刺反伤', **loss)
                        cast.g.recover(False, cast.i)

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.s.category != '变化':
            q_cnt = cast.l.get('qudu_phys_bonus_cnt', 0)
            if q_cnt > 0:
                cast.l['qudu_phys_bonus_cnt'] = q_cnt - 1
                cast.power += cast.l.get('qudu_phys_bonus_amt', 0)

    @classmethod
    def _cuiling_bench(cls, game, side):
        return [
            idx for idx in game.battle.teams[side].bench()
            if game.spec[side][idx].name in cls.CUILING_NAMES
        ]

    def on_check_certain(self, cast, certain):
        if cast.key == 3646 and len(self._cuiling_bench(cast.g, cast.i)) >= 3:
            return True
        return certain

    def skill_3643(self, c):
        if '睡眠' in c.u.ticks:
            c.u.deep_sleep = False
        c.u.ticks.clear()
        for k in list(c.u.stages):
            if k != '速度' and c.u.stages[k] < 0:
                c.u.change(k, mode='reset', force=True)
        spd = fx.speed(c.u, c.p)
        c.heal(min(500, c.u.maximum * 45 // 100 + spd * 30 // 100))
        if c.g.fields.weather.active:
            c.field('曙光', 6, True)
        c.extend_sustain('immune', 6)
        c.sustain('yinci', 6)
        if c.p.awake and c.k == 0 and not c.m.get('yinci_switch12'):
            c.m['yinci_switch12'] = True
            c.m['switch_priority'] = 12

    def skill_3644(self, c):
        env_name = c.g.fields.environment.active
        if env_name:
            changed = adjust_board(c.g, '环境', -999)
            if changed:
                bonus = 1 if env_name == '瘴气' else 0
                c.delete(1 + bonus)
                c.m['yinci_layers'] = min(4, c.m.get('yinci_layers', 0) + 1 + bonus)
        yc = c.m.get('yinci_layers', 0)
        amt = 80 + 25 * yc
        c.heal(amt)
        if c.v.hp > 0:
            c.strike(amt)
        foe_sel = c.g.selected[c.j]
        if foe_sel is not None:
            foe_sk = c.q.skills[foe_sel]
            if foe_sk.category != '变化':
                if foe_sk.magic:
                    c.r.setdefault('qudu_phys_slots', {})[str(foe_sel)] = c.turn + 2
                else:
                    c.l['qudu_phys_bonus_cnt'] = 2
                    c.l['qudu_phys_bonus_amt'] = foe_sk.power * 50 // 100
        if foe_sel is not None:
            diff = abs(c.s.priority - c.q.skills[foe_sel].priority)
            step = 1 + diff // 2
            c.u.change('速度', step if c.p.awake else -step)
        if not c.first:
            c.restore(1, exclude=c.k)
        if '毒' in c.v.types and c.v.hp > 0:
            c.strike(min(200, c.v.maximum * 15 // 100))
            c.sustain('dodge', 1)

    def skill_3645(self, c):
        if c.g.fields.weather.active == '曙光':
            c.m['yinci_layers'] = min(4, c.m.get('yinci_layers', 0) + 1)
        else:
            c.u.change('攻击', 1)
            c.field('曙光', 3, True)
        foe_sel = c.g.selected[c.j]
        same_prio = foe_sel is not None and c.s.priority == c.q.skills[foe_sel].priority
        c.delete(2 if same_prio else 1)
        spd = fx.speed(c.u, c.p)
        c.heal(min(150, 10 + spd * 15 // 100))
        if same_prio:
            c.restore(1)
        half_hp = c.u.maximum * 50 // 100
        if spd >= half_hp:
            c.power += min(120, (spd - half_hp) * 30 // 100)
        elif c.v.hp > 0:
            c.strike(min(200, (half_hp - spd) * 60 // 100))
        if c.u.hp * 2 < c.u.maximum and c.u.stages.get('速度', 0) != 0:
            row = c.u.change('速度', mode='reset', force=True)
            lv = abs(row['old'] - row['new'])
            if lv > 0:
                c.heal(min(200, 50 * lv))

    def on_attack_params(self, cast):
        if cast.key == 3646:
            el = cast.l.pop('_liqi_elem', None)
            if el:
                return {'skill_element': el}
        return {}

    def skill_3646(self, c):
        c.l.pop('_liqi_elem', None)
        if not c.follow:
            if c.last is not None:
                c.delete(3, [c.last])
            c.u.change('攻击', 1)
            if c.u.ticks:
                if '睡眠' in c.u.ticks:
                    c.u.deep_sleep = False
                c.u.ticks.clear()
                c.u.change('攻击', 1)
            if c.u.stages.get('速度', 0) != 0:
                row = c.u.change('速度', mode='reset', force=True)
                lv = abs(row['old'] - row['new'])
                if lv > 0:
                    c.restore(1, slots=list(range(min(4, lv))))
                    extra = ceil(lv * 0.5)
                    if extra > 0:
                        restart_follow(c.l, c.k, extra)
        cuiling = self._cuiling_bench(c.g, c.i)
        if len(cuiling) >= 1 and c.v.hp > 0:
            ally_slot = c.g.rng.choice(cuiling)
            ally_m = c.a.members[ally_slot]
            ally_p = c.g.spec[c.i][ally_slot]
            atk = fx.ability(ally_m, ally_p, '攻击')
            ma = fx.ability(ally_m, ally_p, '魔攻')
            use_magic = ma > atk
            off = ma if use_magic else atk
            dfn = fx.ability(c.v, c.q, '魔防' if use_magic else '防御')
            el = ally_p.types[0] if ally_p.types else '普通'
            c.l['_liqi_elem'] = el
            tmp_s = replace(c.s, element=el, magic=use_magic, fixed_formula=False)
            mult = fx.skill_affinity(c.u, c.v, tmp_s, c.g.common_field()).multiplier
            roll = c.g.rng.randint(80, 100)
            trace = damage_core.formula(tmp_s, c.p.level, 100, (off, dfn), mult, roll, False, 100)
            c.strike(trace['result'], skill_element=el)
        if len(cuiling) >= 3:
            c.power += 50
            c.heal(150)
            for idx in cuiling:
                c.a.members[idx].heal(150)
            c.l['_liqi_after_def'] = True

    def on_cast_after(self, c):
        if c.key == 3646 and c.l.pop('_liqi_after_def', False) and c.v.hp > 0:
            c.v.change('防御', -1, force=False)

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('yinci_layers'):
            out.append(f"隐刺 {mem['yinci_layers']}")
        return out
