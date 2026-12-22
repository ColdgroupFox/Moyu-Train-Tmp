"""泷景插件。"""
from dataclasses import replace
from math import ceil
import damage_core
import rules215 as fx
from operations import indirect_reactions
from segments import segment
from pets.base import PetPlugin, positive


class LongjingPlugin(PetPlugin):
    name = '泷景'
    default_skills = (3846, 3848, 3849, 1357)
    skill_pool = (3846, 3847, 3848, 3849, 1357)
    self_target_skills = frozenset({3846})
    crest = (
        '#3fd8ce',
        '#06768b',
        'M24 4Q2 28 12 38Q26 51 40 31Q24 40 18 31Q14 24 24 4ZM27 15Q26 26 22 29Q34 35 42 16Q36 20 27 15Z',
    )
    skill_tips = {
        '云腴显露': '净化并回复一半最大精力，召唤阴雨并获得限伤。灵能增强保护效果。',
        '黛山拾翠': '1 回合免控、回血并沉睡删 PP，按灵能与回血差打草系无视强化固伤；有灵能受击蓄盾，无灵能清灵露驱逐或删 PP 增伤。',
        '碧云引风': '提升自身物攻，按灵能追加固伤。对手有空 PP 技能时尝试驱逐。',
        '甘茗涤虑': '威力吸血并删除敌方 PP，提升下次变化技能先手。',
        '恩怨': '先手按敌方当前精力、后手按己方已损精力追加固伤。',
    }

    def priority_bonus(self, game, side, pet, mem, skill):
        loc = mem.get('local', {})
        return (ceil(loc.get('energy', 0) / 2) if pet.awake else 0) if skill.category != '变化' else loc.get('quick', 0)

    @staticmethod
    def _sync_rain_immune(game, side, mem):
        loc = mem.get('local', {})
        front = game.battle.teams[side].front
        if loc.get('rain', -1) >= game.turn and loc.get('energy', 0) >= 2:
            front.immune_down = True
            loc['rain_immune_down'] = True
        elif loc.pop('rain_immune_down', False):
            if loc.get('negative', -1) < game.turn:
                front.immune_down = False

    def on_round_prepare(self, game, side, pet, mem):
        self._sync_rain_immune(game, side, mem)

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        local = mem['local']
        if local.get('rain', -1) >= game.turn:
            p = game.battle.teams[side].front
            new_cap = p.maximum * (50 - 5 * local.get('energy', 0)) // 100
            cap = new_cap if cap is None else min(cap, new_cap)
            if fixed >= 200:
                fixed = fixed * 30 // 100
        return main, fixed, cap

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side == target_side and pet.awake:
            foe_mem = game.info(1 - owner_side)[1]
            if foe_mem.get('bud'):
                dew = foe_mem.get('local', {}).get('dew', 0)
                return 5 * (4 - dew), 0, False
        return 0, 0, False

    def on_attack_params(self, cast):
        params = {}
        if cast.key == 3849:
            if cast.energy >= 2:
                params['ignore_positive'] = True
            if cast.energy >= 3:
                params['skill_element'] = '神草'
        return params

    def on_check_certain(self, cast, certain):
        if cast.key == 3848 and cast.first:
            return True
        return certain

    def on_attack_scale(self, cast):
        if cast.l.get('biyun_dmg_up'):
            cast.scale = cast.scale * 115 // 100

    def on_fixed_scale(self, game, source, target, pet, mem, amount):
        if mem.get('local', {}).get('biyun_dmg_up') and source != target:
            return amount * 115 // 100
        return amount

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.s.category == '变化':
            cast.l['quick'] = 0
        if cast.p.awake and cast.energy:
            if cast.power:
                cast.power += 20 * cast.energy
            elif cast.first:
                cast.l.update(reflect=1, reflect_turn=cast.turn, reflect_energy=cast.energy)

    def _consume_energy_use(self, game, side, mem):
        loc = mem['local']
        if not loc.get('energy'):
            return
        loc['uses'] = loc.get('uses', 0) + 1
        if loc['uses'] >= 4:
            loc.update(energy=0, uses=0)
            game.heal(side, 100)
            game.change_pp(side, 2)
        self._sync_rain_immune(game, side, mem)

    def on_power_hit_reflect(self, cast, n, result):
        if (
            cast.i != cast.j
            and not cast.first
            and cast.q.awake
            and result.get('power_output')
            and cast.r.get('reflect_turn') == cast.turn
            and cast.r.pop('reflect', 0)
        ):
            e = cast.r.pop('reflect_energy', cast.r.get('energy', 0))
            loss = segment(cast.g, cast.i, min(120, n * (30 + 10 * e) // 100), source=cast.j, skill_element='水', enemy_skill=False)
            cast.log('灵能反伤', **loss)
            indirect_reactions(cast.g, cast.i, loss, lambda event, side, **kw: cast.log(event, side=side, **kw))
            self._consume_energy_use(cast.g, cast.j, cast.g.info(cast.j)[1])

    def skill_3846(self, c):
        c.protect(6, 50)
        c.field('阴雨', 6, True)
        c.sustain('rain', 6)
        c.g.activate_rain_pressure(c.i)
        c.strike(min(200, 30 + c.v.hp // 5))
        gain = c.l.pop('next_heal', 0)
        if gain > 0:
            c.heal(gain)
            for x in c.a.bench():
                c.a.members[x].heal(gain)
        c.l['next_heal'] = 20 * c.energy
        if c.energy >= 2:
            c.u.immune_down = True
            c.sustain('negative', 6)
        self._sync_rain_immune(c.g, c.i, c.m)

    def skill_3847(self, c):
        c.extend_sustain('immune', 1)
        actual_heal = c.heal(50 * c.energy) if c.energy else 0
        res = c.g.apply_status(c.j, '睡眠', True, source=c.i)
        c.log('沉睡', result=res)
        if c.last is not None:
            c.delete(3, [c.last])
        p_val = 100 * c.energy - max(0, actual_heal)
        if p_val > 0:
            off = fx.stat(c.u, c.p, '攻击')
            dfn = fx.stat(c.v, c.q, '防御')
            tmp_s = replace(c.s, element='草', magic=False, fixed_formula=False)
            aff = fx.skill_affinity(c.u, c.v, tmp_s, c.g.common_field())
            roll = c.g.rng.randint(80, 100)
            trace = damage_core.formula(tmp_s, c.p.level, p_val, (off, dfn), aff.multiplier, roll, False, 100)
            c.strike(trace['result'], skill_element='草')
        if c.energy > 0:
            if c.g.hurt[c.i] == 0:
                if c.u.shield < 150:
                    c.u.shield = min(150, c.u.shield + 80)
                self._consume_energy_use(c.g, c.i, c.m)
        elif c.i != c.j and c.r.get('dew', 0) > 0 and not c.l.get('daishan_expelled'):
            c.r.pop('dew', None)
            c.l['daishan_expelled'] = True
            exp_res = c.b.expel(c.i, c.j)
            c.out['expel'] = exp_res
            if exp_res.get('reason'):
                c.delete(2)
            else:
                c.restore(1, exclude=c.k)

    def skill_3848(self, c):
        if c.u.stages.get('攻击', 0) < 1:
            c.u.change('攻击', 1 - c.u.stages.get('攻击', 0))
        for _ in range(1 + int(sum(positive(c.v).values()) >= 2)):
            c.strike((40 if c.first else 30) * c.energy)
        if c.u.shield:
            c.u.shield = 0
            c.field('阴雨', 4, True)
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                c.delete(2, [foe_sel])
        if c.i != c.j and 0 in c.enemy and not c.l.get('expelled'):
            c.l['expelled'] = True
            exp_res = c.b.expel(c.i, c.j)
            c.out['expel'] = exp_res
            if exp_res.get('reason'):
                c.l['biyun_dmg_up'] = True
        if not c.first:
            for p in (c.b.teams[0].front, c.b.teams[1].front):
                p.modify(f'{c.i}/{c.a.active}/3848', '减疗', '全部', 25, 3)

    def skill_3849(self, c):
        c.l['quick'] = 1
        if c.energy:
            c.restore(1, exclude=c.k)

    def skill_1357(self, c):
        c.strike(min(200, c.v.hp * 35 // 100) if c.first else 50 + 13 * (c.u.maximum - c.u.hp) // 10)

    def on_cast_after(self, c):
        if c.key == 3849:
            actual_heal = c.heal(min(150, c.output // 2))
            eff_heal = getattr(getattr(c, 'g', None), 'last_heal_effective', actual_heal)
            if eff_heal <= 80:
                if c.u.shield < 150:
                    c.u.shield = min(150, c.u.shield + 60)
                c.delete(2)
            else:
                c.delete(1)

    def status_badges(self, game, side, slot, mem):
        loc = mem.get('local', {})
        out = []
        if loc.get('dew'):
            out.append('灵露 ' + str(loc['dew']))
        if loc.get('energy'):
            out.append('灵能 ' + str(loc['energy']))
        if mem.get('bud'):
            out.append('灵芽')
        return out

    def on_cast_passive(self, c):
        l, m = c.l, c.m
        if c.s.category == '变化' and not m.get('seeded'):
            m['seeded'] = True
            foe_team = c.b.teams[1 - c.i]
            for x, p in enumerate(foe_team.members):
                if p.hp:
                    c.g.memory[1 - c.i][x]['bud'] = True
        if c.energy:
            if c.s.category != '变化':
                self._consume_energy_use(c.g, c.i, c.m)
        elif c.s.category != '变化' and c.i != c.j and c.r.get('dew'):
            l['energy'] = 4 - c.r.pop('dew')
            c.g.activate_rain_pressure(c.i)
            self._sync_rain_immune(c.g, c.i, m)
