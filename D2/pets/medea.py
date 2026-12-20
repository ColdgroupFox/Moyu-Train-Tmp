"""美狄亚插件（4 魔力值·毒系·无血脉）。"""
from __future__ import annotations

import math
import pp_core
from segments import segment
from pets.base import PetPlugin, cleanse, reset


class MedeaPlugin(PetPlugin):
    name = '美狄亚'
    talent_override = ('无血脉', 0)
    default_skills = (2646, 2647, 2648, 2649)
    skill_pool = (2646, 2647, 2648, 2649, 1442, 1357)
    self_target_skills = frozenset({2646})
    protected_skills = frozenset({2647})
    innate_immunities = frozenset({'睡眠', '诅咒', '束缚'})
    crest = (
        '#a855f7',
        '#4c1d95',
        'M24 4C16 10 10 18 10 27C10 35 16 42 24 44C32 42 38 35 38 27C38 18 32 10 24 4ZM24 14L29 24L24 35L19 24Z',
    )
    skill_tips = {
        '黯月凝风': '净化并回复 60% 最大精力（上限 600），免疫异常负面并召瘴气 6 回合；波及敌队友并回复己方存活队友；6 回合内按自身双防高低转换受击物魔攻防。',
        '怅语别吟': '必中且免删。净化回血并 3 回合免控降固伤 40；先手下只护盾、后手删 4 PP 固伤；扣费后剩 2 PP 选精力上限最低的存活队友，剩 1/0 PP 选当前精力最低者，按 PP 衰减回复；首次非满 PP 激活全队 12% 减伤或增伤。',
        '远信遗音': '阵亡不少于对手必中，miss 仅跳过固伤与按阵亡删 PP。清空我方阵亡队友非免删 PP 删敌并回自身 PP、波及且叠反噬，达上限自爆并失效。',
        '鸩羽长锋': '自身血不高于对手必中，miss 仍按敌血量比例触发；按毒系与阵亡数增威、按敌剩余血比例调整威力；按敌缺少睡恐冰抗性删 PP 增伤；反噬达上限先打 180 再自爆。',
    }

    @classmethod
    def _get_fanshi(cls, game, side, mem=None):
        shared = game.battle.teams[side].shared
        if 'medea_fanshi' in shared:
            return shared['medea_fanshi']
        return mem.get('fanshi', 0) if mem is not None else 0

    @classmethod
    def _set_fanshi(cls, game, side, val):
        game.battle.teams[side].shared['medea_fanshi'] = val
        for idx, pet in enumerate(game.spec[side]):
            if pet.name == cls.name:
                game.memory[side][idx]['fanshi'] = val

    def on_ko(self, game, side, slot, pet, mem, emit):
        self._set_fanshi(game, side, 0)

    def on_defend_params(self, cast):
        if cast.r.get('anyue_swap', -1) >= cast.turn:
            mode = cast.r.get('anyue_mode')
            if mode == 'mag_to_phys' and cast.s.magic:
                return {'force_magic': False}
            if mode == 'phys_to_mag' and not cast.s.magic:
                return {'force_magic': True}
        return {}

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if fixed > 0 and mem.get('local', {}).get('changyu_fixed_red', -1) >= game.turn:
            fixed = max(0, fixed - 40)
        return main, fixed, cap

    def on_team_attack_scale(self, game, side, slot, mem, atk_pet, def_pet, skill):
        return 112 if mem.get('team_aura') == 'atk_up_12' else 100

    def on_team_defend_scale(self, game, side, slot, mem, atk_pet, def_pet, skill):
        return 88 if mem.get('team_aura') == 'def_down_12' else 100

    def on_check_certain(self, cast, certain):
        if cast.s.sid == 2648:
            own_dead = sum(1 for m in cast.a.members if not m.hp)
            foe_dead = sum(1 for m in cast.d.members if not m.hp)
            if own_dead >= foe_dead:
                return True
        elif cast.s.sid == 2649:
            if cast.u.hp <= cast.v.hp:
                return True
        return certain

    def on_attack_scale(self, cast):
        if cast.s.sid == 2649:
            miss_res = cast.l.pop('medea_2649_missing', 0)
            if miss_res > 0:
                cast.scale = cast.scale * (3 + miss_res) // 3

    @staticmethod
    def _should_explode(c):
        stacks = MedeaPlugin._get_fanshi(c.g, c.i, c.m)
        total_dead = sum(1 for t in c.b.teams for m in t.members if not m.hp)
        return stacks >= 6 or (stacks > 0 and stacks >= total_dead)

    def skill_2646(self, c):
        cleanse(c.u)
        c.heal(min(600, c.u.maximum * 60 // 100))
        c.extend_sustain('immune', 6)
        c.extend_sustain('negative', 6)
        c.u.immune_down = True
        c.field('瘴气', 6)
        low_cnt = sum(
            1 for idx, m in enumerate(c.a.members)
            if idx != c.a.active and 0 < m.hp and m.hp * 100 < m.maximum * 35
        )
        if low_cnt > 0:
            c.splash(50 * low_cnt)
        bench_heal = c.p.magic * 35 // 100
        for k in c.a.bench():
            c.a.members[k].heal(bench_heal)
        c.sustain('anyue_swap', 6)
        if c.p.defense >= c.p.resist:
            c.l['anyue_mode'] = 'mag_to_phys'
            c.g.heal(c.i, 1, source='真实回血')
        else:
            c.l['anyue_mode'] = 'phys_to_mag'
            segment(c.g, c.i, 1, source=c.i)

    def skill_2647(self, c):
        cleanse(c.u)
        want = min(300, max(150, (c.u.maximum - c.u.hp) * 50 // 100))
        c.heal(want)
        healed = getattr(c.g, 'last_heal_effective', 0)
        c.extend_sustain('immune', 3)
        c.sustain('changyu_fixed_red', 3)

        if c.first:
            c.a.shared['changyu_next_shield'] = min(240, healed)
        else:
            if c.g.selected[c.j] is not None:
                c.delete(4, [c.g.selected[c.j]])
            if healed > 0:
                c.strike(healed)

        eff_before = max(0, c.l.get('last_pay_before', c.own[c.k] + 1) - int(c.l.get('last_pay_extra', False)))
        lost_pp = max(0, c.s.pp - eff_before)

        bench = c.a.bench()
        if bench:
            # 选人按本次实付后的余额，不能用技能发动前的名义 PP。
            remaining = (c.l['last_pay_before'] - c.l['last_pay_spent']
                         if 'last_pay_before' in c.l and 'last_pay_spent' in c.l else c.own[c.k])
            if remaining == 2:
                target = min(bench, key=lambda idx: (c.a.members[idx].maximum, idx))
            else:
                target = min(bench, key=lambda idx: (c.a.members[idx].hp, idx))
            hp_pct = max(0, 100 - 25 * lost_pp)
            pp_pct = max(0, 35 - 5 * lost_pp)
            mate = c.a.members[target]
            mate.heal(mate.maximum * hp_pct // 100)
            for x, s in enumerate(c.g.spec[c.i][target].skills):
                gain_pp = math.ceil(s.pp * pp_pct / 100)
                if gain_pp > 0:
                    c.g.change_pp(c.i, gain_pp, slots=[x], member=target)
            mate.change('攻击', 1)
            mate.change('攻击', -1)

        if not c.m.get('changyu_used'):
            c.m['changyu_used'] = True
            if lost_pp > 0:
                from team_auras import grant
                auras = c.g.team_auras[c.i]
                if c.p.defense >= c.p.resist:
                    if auras.get('def') is None:
                        grant(c, 'def', '美狄亚:怅语别吟')
                        c.m['team_aura'] = 'def_down_12'
                        c.g.heal(c.i, 12, source='真实回血')
                else:
                    if auras.get('atk') is None:
                        grant(c, 'atk', '美狄亚:怅语别吟')
                        c.m['team_aura'] = 'atk_up_12'
                        c.strike(12)

    def _exec_2648(self, c, hit):
        del_budget = 3
        own_dead = sum(1 for m in c.a.members if not m.hp)
        total_dead = sum(1 for t in c.b.teams for m in t.members if not m.hp)
        if hit:
            n1 = min(2, math.ceil(total_dead * 0.25)) if total_dead > 0 else 0
            d1 = min(del_budget, n1)
            if d1 > 0:
                c.delete(d1)
                del_budget -= d1
            c.strike((c.u.maximum - c.u.hp) * 35 // 100)
            empty_pp = sum(1 for v in c.own if v == 0)
            lh = getattr(c.g, 'last_hurt', [0, 0])[c.i]
            c.strike(lh * 40 // 100 + 25 * empty_pp)

        heal_bench = min(c.u.maximum * 50 // 100, c.p.magic * (20 + 10 * own_dead) // 100)
        for k in c.a.bench():
            c.a.members[k].heal(heal_bench)

        best = None
        for idx, mate in enumerate(c.a.members):
            if mate.hp:
                continue
            non_prot = [
                x for x, s in enumerate(c.g.spec[c.i][idx].skills)
                if not pp_core.protected_slot(s.sid, x, mate.defence)
            ]
            if not non_prot:
                continue
            rem = sum(c.g.pp[c.i][idx][x] for x in non_prot)
            tot = sum(c.g.spec[c.i][idx].skills[x].pp for x in non_prot)
            if rem > 0 and (best is None or rem > best[0]):
                best = (rem, tot, idx, non_prot)

        if best is not None:
            rem, tot, idx, non_prot = best
            c.g.change_pp(c.i, -99, slots=non_prot, member=idx)
            extra_del = 2 if rem * 5 > tot else 1
            extra_rec = 2 if rem * 5 > tot else 1
            d2 = min(del_budget, extra_del)
            if d2 > 0:
                c.delete(d2)
                del_budget -= d2
            c.restore(extra_rec, exclude_ids=(2648, 2647))
            if rem * 2 > tot:
                s2647 = [x for x, s in enumerate(c.p.skills) if s.sid == 2647]
                if s2647:
                    c.restore(1, slots=s2647, allow_protected=True)
            c.splash(c.p.magic * min(30, 10 + 10 * own_dead) // 100)
            gain = 3 if rem * 2 > tot else 2 if rem * 5 > tot else 1
            self._set_fanshi(c.g, c.i, self._get_fanshi(c.g, c.i, c.m) + gain)
            c.g.heal(c.i, gain, source='真实回血')

    def skill_2648(self, c):
        if self._should_explode(c):
            segment(c.g, c.i, 1314, source=c.i, enemy_skill=False)
            return
        self._exec_2648(c, hit=True)

    def skill_2649(self, c):
        if self._should_explode(c):
            c.l['medea_2649_explode'] = True
            return
        poison_cnt = sum(1 for side in (0, 1) for q in c.g.spec[side] if '毒' in q.types)
        total_dead = sum(1 for t in c.b.teams for m in t.members if not m.hp)
        cnt = min(7, poison_cnt + total_dead)
        base = 180 + 20 * cnt
        c.power = max(base * 70 // 100, base * c.v.hp // c.v.maximum)
        if c.u.stages.get('魔攻', 0) > 1:
            c.u.change('魔攻', 1 - c.u.stages['魔攻'], force=True)
        # 2649 命中时独立尝试剧毒，保留原有抗性计数与伤后分支。
        c.status('剧毒')
        missing = sum(1 for st in ('睡眠', '恐惧', '冰冻') if not c.immune(st))
        if missing > 0:
            if c.g.selected[c.j] is not None:
                c.delete(2 * missing, [c.g.selected[c.j]])
            c.l['medea_2649_missing'] = missing

    def _apply_2649_hp_branch(self, c):
        if c.v.hp <= 0:
            return
        if c.v.hp * 100 > c.v.maximum * 75:
            c.delete(2)
        elif c.v.hp * 100 > c.v.maximum * 30:
            reset(c.v, True)
        else:
            if c.first:
                c.r['reverse'] = max(c.r.get('reverse', -1), c.turn)

    def on_cast_after(self, c):
        if c.s.sid == 2649:
            if c.l.pop('medea_2649_explode', False):
                segment(c.g, c.i, 1314, source=c.i, enemy_skill=False)
                return
            self._apply_2649_hp_branch(c)

    def on_cast_miss(self, c):
        if c.s.sid == 2648:
            if self._should_explode(c):
                segment(c.g, c.i, 1314, source=c.i, enemy_skill=False)
                return
            self._exec_2648(c, hit=False)
        elif c.s.sid == 2649:
            if self._should_explode(c):
                segment(c.g, c.i, 1314, source=c.i, enemy_skill=False)
                return
            self._apply_2649_hp_branch(c)

    def status_badges(self, game, side, slot, mem):
        badges = []
        fs = self._get_fanshi(game, side, mem)
        if fs > 0:
            badges.append(f'反噬x{fs}')
        if mem.get('local', {}).get('anyue_swap', -1) >= game.turn:
            badges.append('物魔转换')
        if mem.get('team_aura') == 'def_down_12':
            badges.append('群体减伤')
        elif mem.get('team_aura') == 'atk_up_12':
            badges.append('群体增伤')
        return badges


PLUGIN = MedeaPlugin()
