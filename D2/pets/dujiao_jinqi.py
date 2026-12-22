"""独角金颀插件（血脉：灵曜）。"""
from dataclasses import replace
import damage_core
import rules215 as fx
import status_core
from extensions214 import cast_ground
from phases import restart_follow, remaining_sustain
from pets.base import PetPlugin, cleanse, reset


class DujiaoJinqiPlugin(PetPlugin):
    name = '独角金颀'
    default_skills = (3735, 3736, 3737, 3738)
    skill_pool = (3735, 3736, 3737, 3738, 2280)
    self_target_skills = frozenset({3735})
    independent_skills = {3736: ('效果',)}
    innate_immunities = frozenset({'烧伤', '中毒', '剧毒', '寄生', '诅咒'})
    crest = (
        '#98f5b1',
        '#2d7a47',
        'M24 4l4 14 10-6-6 12 10 8-14 2-4 10-4-10-14-2 10-8-6-12 10 6Z',
    )
    skill_tips = {
        '幻境隐耀': '净化回 50%，6 回合免控召芬芳；任伤-40（非芬芳翻倍）；<=50% 血受任伤耗灵力等额回血叠 100 盾；受威伤随机挂掉血异常；非芬芳每回合+100 灵力。',
        '花影寻仙': '沉睡非强消正面（成功加魔攻）；低血+100 灵力 1 回合必闪，否则回威力 1 打 30% 固伤；按灵力回血打无属性固伤；非芬芳叠 100 盾，非芬芳其他环境召芬芳 6 回合。效果固伤必中。',
        '翠海流虹': '删全 1 净自身（成功非强-1 魔防）；有盾必中先手+1 置<=1 魔攻；敌异常>=1 打 25% 固伤回群壑 1，>=2 净敌回全 1；芬芳+1 魔攻打抵抗必暴，他环境转芬芳多删 1。',
        '群壑倏暝': '回其他 1，无场或非芬芳删最近 3；满血召沃土 3 回合+100 灵力，不满+25% 威伤；受伤+1 魔攻，未受伤连发 2 额外回合按灵力增威。必中。',
    }

    @staticmethod
    def _add_lingli(front, mem, delta, awake):
        if delta <= 0:
            return
        add = min(200, delta)
        cur = mem.get('lingli', 0)
        new = cur + add
        if new > 700:
            overflow = new - 700
            mem['lingli'] = 700
            if awake and front.hp > 0:
                sh_add = max(0, min(200, front.shield + overflow) - front.shield)
                if sh_add > 0:
                    front.give_shield(sh_add, stack=True)
        else:
            mem['lingli'] = new

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem.get('local', {})
        if loc.get('lingyao_neg_until_pwr'):
            game.battle.teams[side].front.immune_down = True
        if remaining_sustain(loc, 'huanjing', game.turn) > 0 and game.fields.environment.active != '芬芳':
            self._add_lingli(game.battle.teams[side].front, mem, 100, pet.awake)

    def on_board_change(self, game, side, pet, mem, old_board, new_board, reason):
        if not pet.awake or reason != 'cast':
            return
        ac = getattr(game, '_active_cast', None)
        if ac is None or ac.i != side:
            return
        old_env = old_board.sides[side].name if old_board.sides[side].kind == '环境' else ''
        new_env = new_board.sides[side].name if new_board.sides[side].kind == '环境' else ''
        if old_env != '芬芳' and new_env == '芬芳':
            mem['local']['lingyao_neg_until_pwr'] = True
            mem['local']['lingyao_next_pwr_fixed'] = True
            game.battle.teams[side].front.immune_down = True

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid == 3737 and game.battle.teams[side].front.shield > 0:
            return 1
        return 0

    def on_check_certain(self, cast, certain):
        if cast.key == 3737 and cast.u.shield > 0:
            return True
        return certain

    def on_attack_scale(self, cast):
        if cast.key == 3738 and cast.out.pop('_qunhe_dmg25', False):
            cast.scale = cast.scale * 125 // 100

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n > 0 and mem.get('local', {}).get('huanjing', -1) >= game.turn:
            red = 40 if game.fields.environment.active == '芬芳' else 80
            n = max(1, n - red)
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.get('local', {})
        if loc.get('huanjing', -1) >= game.turn:
            front = game.battle.teams[side].front
            if front.hp > 0 and front.hp * 2 <= front.maximum and mem.get('lingli', 0) > 0:
                want = min(front.maximum - front.hp, mem['lingli'])
                if want > 0:
                    mem['lingli'] -= want
                    game.heal(side, want)
                    add = max(0, min(200, front.shield + 100) - front.shield)
                    if add > 0:
                        front.give_shield(add, stack=True)
            if getattr(game, '_segment_power', False) and result.get('power_output', 0) > 0:
                foe_side = 1 - side
                if game.battle.teams[foe_side].front.hp > 0:
                    st = game.rng.choice(['烧伤', '中毒', '剧毒', '寄生', '诅咒'])
                    game.apply_status(foe_side, st, source=side)

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.s.category != '变化' and (hit or '威力' in cast.s.independent):
            if cast.l.pop('lingyao_neg_until_pwr', False):
                if cast.l.get('negative', -1) < cast.turn:
                    cast.u.immune_down = False
            if cast.l.pop('lingyao_next_pwr_fixed', False):
                cast.l['_lingyao_fixed_el'] = cast.s.element

    def on_cast_after(self, c):
        if c.p.awake and c.output > 0:
            amt = c.output * 30 // 100
            if c.g.fields.environment.active == '芬芳':
                amt *= 2
            self._add_lingli(c.u, c.m, amt, True)
        el = c.l.pop('_lingyao_fixed_el', None)
        if el and c.v.hp > 0:
            off = fx.ability(c.u, c.p, '魔攻')
            dfn = fx.ability(c.v, c.q, '魔防')
            tmp_s = replace(c.s, element=el, magic=True, fixed_formula=False)
            mult = fx.skill_affinity(c.u, c.v, tmp_s, c.g.common_field()).multiplier
            roll = c.g.rng.randint(80, 100)
            trace = damage_core.formula(tmp_s, c.p.level, 100, (off, dfn), mult, roll, False, 100)
            c.strike(min(200, trace['result']), skill_element=el)

    def skill_3735(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 6)
        c.field('芬芳', 6)
        c.sustain('huanjing', 6)

    def skill_3736(self, c):
        res = c.g.apply_status(c.j, '睡眠', deep=True, source=c.i)
        c.log('沉睡', result=res)
        max_dropped = 0
        for k in list(c.v.stages):
            if c.v.stages[k] > 0:
                row = c.v.change(k, mode='reset', force=False)
                if row['new'] != row['old']:
                    max_dropped = max(max_dropped, abs(row['old'] - row['new']))
        if max_dropped > 0:
            c.u.change('魔攻', max_dropped // 2)
        if c.u.hp < c.v.hp:
            self._add_lingli(c.u, c.m, 100, c.p.awake)
            c.sustain('dodge', 1)
        else:
            pwr_slots = [idx for idx, s in enumerate(c.p.skills) if s.category != '变化']
            if pwr_slots:
                c.restore(1, slots=pwr_slots)
            if c.v.hp > 0:
                c.strike(min(200, c.u.hp * 30 // 100))
        ll = c.m.get('lingli', 0)
        c.heal(60 + ll * 20 // 100)
        if c.v.hp > 0:
            off = fx.ability(c.u, c.p, '魔攻')
            dfn = fx.ability(c.v, c.q, '魔防')
            tmp_s = replace(c.s, element='普通', magic=True, fixed_formula=False)
            trace = damage_core.formula(tmp_s, c.p.level, 40 + ll * 20 // 100, (off, dfn), 1, 100, False, 100)
            c.strike(min(200, trace['result']))
        env = c.g.fields.environment.active
        if env != '芬芳':
            add = max(0, min(200, c.u.shield + 100) - c.u.shield)
            if add > 0:
                c.u.give_shield(add, stack=True)
            if env:
                c.field('芬芳', 6)

    def skill_3737(self, c):
        c.delete(1)
        had_bad = bool(c.u.ticks) or any(v < 0 for v in c.u.stages.values())
        if had_bad:
            cleanse(c.u)
            if c.v.hp > 0:
                c.v.change('魔防', -1, force=False)
        if c.u.shield > 0 and c.u.stages.get('魔攻', 0) < 1:
            c.u.change('魔攻', 1)
        st_cnt = len(c.v.ticks)
        if st_cnt >= 1:
            if c.v.hp > 0:
                c.strike(min(200, c.v.maximum * 25 // 100))
            s3738 = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3738]
            if s3738:
                c.restore(1, slots=s3738)
        if st_cnt >= 2:
            if '睡眠' in c.v.ticks:
                c.v.deep_sleep = False
            c.v.ticks.clear()
            c.restore(1)
        env = c.g.fields.environment.active
        if env == '芬芳':
            c.u.change('魔攻', 1)
            from affinity import calculate as calc_aff
            if any(calc_aff('草', (t,)).multiplier < 1 for t in c.v.types):
                c.out['force_crit'] = True
        elif env:
            rounds = c.g.fields.environment.rounds
            c.field('芬芳', rounds)
            c.delete(1)

    def skill_3738(self, c):
        if not c.follow:
            c.restore(1, exclude=c.k)
            if c.g.fields.environment.active != '芬芳' and c.last is not None:
                c.delete(3, [c.last])
            if c.u.hp >= c.u.maximum:
                c.field('沃土', 3)
                self._add_lingli(c.u, c.m, 100, c.p.awake)
            else:
                c.out['_qunhe_dmg25'] = True
            if c.g.hurt[c.i] > 0:
                c.u.change('魔攻', 1)
            else:
                restart_follow(c.l, c.k, 2)
        else:
            c.power += min(60, c.m.get('lingli', 0) * 15 // 100)

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('lingli'):
            out.append(f"灵力 {mem['lingli']}")
        if mem.get('local', {}).get('huanjing', -1) >= game.turn:
            out.append('幻境隐耀')
        return out
