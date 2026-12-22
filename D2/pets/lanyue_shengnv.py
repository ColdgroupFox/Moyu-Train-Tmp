"""揽月圣女（2675）宠物插件。"""
import damage_core
from phases import remaining_sustain
from pets.base import PetPlugin, reset


class LanyueShengnvPlugin(PetPlugin):
    name = '揽月圣女'
    talent_override = (0, '')
    innate_immunities = frozenset({'睡眠', '恐惧', '冰冻', '麻醉', '迷惑', '混乱', '束缚'})
    default_skills = (2152, 2151, 2150, 1480)
    skill_pool = (2152, 2151, 2150, 1480, 1481)
    independent_skills = {2152: ('效果',), 2151: ('效果',)}
    crest = ('#ffab40', '#d84315', 'M24 6a14 14 0 1 0 10 24A11 11 0 1 1 24 6z')
    skill_tips = {
        '月影圣火': '恐惧（免疫随机场下物攻>魔攻队友+1 物攻）；降敌回复 50% 5 回合；5 回合受威伤-30%；叠 2 层飞天（满 9 层+30 威）。miss 仍生效。',
        '幻火月象': '烧伤（免疫降己攻并按异常负面回血）；非 9 层闪避后手；以场下最高物攻打无属性固伤；回空 PP 技（有天气回其他全技）；叠 2 层飞天。miss 仍生效。',
        '九天揽月': '受伤非强重置敌正面并删全 1，未受伤必定克制（对神系无效）；威后回 50% 威伤（满 9 层再追 50% 固伤）；叠 1 层飞天。必中。',
        '笨鸟先飞': '按异常负面数增威，造成伤害后净化自身。miss 仍净化。',
        '浴火重生': '召暴晒 6 回合回 40% 血，未受伤再回 60% 血与全技 3 PP。',
    }

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n > 0 and remaining_sustain(mem.get('local', {}), 'yueying_red', game.turn) > 0:
            ac = getattr(game, '_active_cast', None)
            if ac is not None and ac.s.power > 0:
                n = n * 70 // 100
        return n, cap

    def on_attack_params(self, cast):
        if cast.l.pop('jiutian_force_eff', False):
            return {'force_effective': True, 'allow_god_effective': False}
        return {}

    def on_cast_after(self, cast):
        if cast.l.pop('jiutian_after', False) and cast.output > 0:
            amt = cast.output * 50 // 100
            if amt > 0:
                cast.heal(amt)
                if cast.m.get('feitian', 0) >= 9 and cast.v.hp > 0:
                    cast.strike(amt)

    def status_badges(self, game, side, slot, mem):
        ft = mem.get('feitian', 0)
        return [f'飞天 {ft}'] if ft > 0 else []

    def skill_2152(self, c):
        if c.status('恐惧') == '免疫':
            cands = [
                idx for idx in c.a.bench()
                if c.a.members[idx].hp > 0 and c.g.spec[c.i][idx].attack > c.g.spec[c.i][idx].magic
            ]
            if cands:
                tgt = c.g.rng.choice(cands)
                c.a.members[tgt].change('攻击', 1)
        c.v.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 50, 5)
        c.sustain('yueying_red', 5)
        ft = c.m.get('feitian', 0)
        if ft >= 9:
            c.power += 30
        c.m['feitian'] = min(9, ft + 2)

    def skill_2151(self, c):
        ft = c.m.get('feitian', 0)
        if c.status('烧伤') == '免疫':
            c.u.change('攻击', -2 if ft >= 9 else -1)
            bad = len(c.u.ticks) + sum(1 for v in c.u.stages.values() if v < 0)
            c.heal(min(300, 80 * bad))
        if ft < 9:
            c.sustain('later', 1)
        pw = 150 if ft >= 9 else 120
        bench_atk = [
            (c.g.spec[c.i][idx].attack, idx)
            for idx in range(len(c.a.members))
            if idx != c.a.active
        ]
        if bench_atk:
            _, best_idx = max(bench_atk, key=lambda x: (x[0], -x[1]))
            atk_pet = c.g.spec[c.i][best_idx]
            atk_sub = c.a.members[best_idx]
        else:
            atk_pet = c.p
            atk_sub = c.u
        stats = damage_core.inputs(c.s, atk_pet, c.q, atk_sub, c.v, use_magic=False)
        dmg = damage_core.formula(c.s, atk_pet.level, pw, stats, 1, 85)['result']
        if dmg > 0:
            c.strike(dmg)
        if c.g.common_field():
            c.restore(1, exclude=c.k)
        else:
            empty = [idx for idx, pp in enumerate(c.own) if pp <= 0]
            if empty:
                c.restore(1, slots=empty)
        c.m['feitian'] = min(9, ft + 2)

    def skill_2150(self, c):
        if c.g.hurt[c.i] > 0:
            reset(c.v, force=False)
            c.delete(1)
        else:
            c.l['jiutian_force_eff'] = True
        c.l['jiutian_after'] = True
        ft = c.m.get('feitian', 0)
        c.m['feitian'] = min(9, ft + 1)
