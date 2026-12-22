"""拂影游侠插件（血脉：阴阳制化）。"""
from pets.base import PetPlugin, cleanse


class FuyingRangerPlugin(PetPlugin):
    name = '拂影游侠'
    default_skills = (3836, 3837, 3838, 3839)
    skill_pool = (3836, 3837, 3838, 3839)
    innate_immunities = frozenset({'迷惑', '束缚', '中毒', '剧毒'})
    crest = (
        '#c2f0c2',
        '#2d6a4f',
        'M24 6a18 18 0 1 0 0 36 18 18 0 0 0 0-36Zm0 4a7 7 0 0 1 0 14 7 7 0 0 0 0 14 14 14 0 0 1 0-28Z',
    )
    skill_tips = {
        '五行通变': '净化回 50%，7 回合免控召化境；降任伤 25%+5%*阴阳差；阳盛无视正双防，阴盛降暴伤 50%。必中。',
        '乾坤倒转': '倒置负面回阴阳和*40 血；阳盛下次威力+30，阴盛下次威力后追 120 固伤（必中）；先手遇敌威力技交换基础威力至换下或重换。',
        '生克乘侮': '删本招 3 PP，未受伤交换属性至任一方换下（已换属性必中）；敌血低于自身必暴；奇/偶位波及/抬血 15%（上限 80）。miss 无效。',
        '晦明相依': '按阴阳和增威，诅咒删全 1，低于 1 攻置 1；已换属性多删 1 回其他 1，已换威力追差值武系物理伤固伤；追阳*50 固伤回阴*50 血；奇召化境/偶清天气。必中。',
    }

    @staticmethod
    def _yy(mem):
        return mem.get('yang', 0), mem.get('yin', 0)

    def _sync_yang_immune(self, game, side, pet, mem):
        if pet.awake:
            yang, yin = self._yy(mem)
            if yang > yin:
                game.battle.teams[side].front.immune_down = True
            elif mem.get('local', {}).get('negative', -1) < game.turn:
                game.battle.teams[side].front.immune_down = False

    def on_enter_always(self, game, side, old, turn):
        pet, mem = game.info(side)
        self._sync_yang_immune(game, side, pet, mem)

    def on_round_prepare(self, game, side, pet, mem):
        self._sync_yang_immune(game, side, pet, mem)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        loc = mem.get('local', {})
        loc.pop('power_swap', None)
        loc.pop('type_swap', None)
        foe_loc = game.info(1 - side)[1].get('local', {})
        foe_loc.pop('type_swap_foe', None)

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        loc = owner_mem.get('local', {})
        loc.pop('type_swap', None)
        game.info(foe_side)[1].get('local', {}).pop('type_swap_foe', None)

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if target_side == owner_side and pet.awake:
            yang, yin = self._yy(mem)
            if yin > yang:
                return 25, 0, False
        return 0, 0, False

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n > 0 and mem.get('local', {}).get('wuxing', -1) >= game.turn:
            yang, yin = self._yy(mem)
            dr = 25 + 5 * abs(yang - yin)
            n = n * (100 - dr) // 100
        return n, cap

    def defend_crit_mult(self, cast):
        if cast.r.get('wuxing', -1) >= cast.turn:
            yang, yin = self._yy(cast.n)
            if yin > yang:
                return 50
        return 100

    def on_attack_params(self, cast):
        params = {}
        yang, yin = self._yy(cast.m)
        if cast.l.get('wuxing', -1) >= cast.turn and yang > yin:
            params['ignore_positive'] = True
        if cast.l.get('type_swap'):
            if cast.key == 3838 and cast.v.types:
                params['skill_element'] = cast.v.types[0]
            params['foe_def_types'] = ('普通',)
        return params

    def on_attack_power(self, cast, hit_power):
        ps = cast.l.get('power_swap')
        if cast.key == 3837 and ps and ps.get('signed_diff') is not None:
            hit_power = max(1, hit_power + ps['signed_diff'])
        if not cast.follow and cast.l.pop('_qiankun_up30_go', False):
            hit_power += 30
        return hit_power

    def on_defend_power(self, cast, hit_power):
        ps = cast.r.get('power_swap')
        if ps and cast.s.sid == ps.get('foe_sid') and cast.s.category != '变化':
            hit_power = max(1, hit_power - ps['signed_diff'])
        return hit_power

    def on_check_certain(self, cast, certain):
        if cast.key == 3838 and cast.l.get('type_swap'):
            return True
        return certain

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.s.category != '变化':
            if cast.l.pop('qiankun_next_up30', False):
                cast.l['_qiankun_up30_go'] = True
            if cast.l.pop('qiankun_next_fixed120', False):
                cast.l['_qiankun_fixed120_go'] = True

    def skill_3836(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 7)
        c.field('化境', 7)
        c.sustain('wuxing', 7)

    def skill_3837(self, c):
        for k, v in list(c.u.stages.items()):
            if v < 0:
                c.u.change(k, mode='invert', force=True)
        yang, yin = self._yy(c.m)
        c.heal(40 * (yang + yin))
        if yang > yin:
            c.l['qiankun_next_up30'] = True
        elif yin > yang:
            c.l['qiankun_next_fixed120'] = True
        foe_sel = c.g.selected[c.j]
        if c.first and foe_sel is not None and c.q.skills[foe_sel].category != '变化':
            foe_sk = c.q.skills[foe_sel]
            c.l['power_swap'] = {
                'foe_sid': foe_sk.sid,
                'foe_base': foe_sk.power,
                'signed_diff': foe_sk.power - 50,
                'diff': abs(foe_sk.power - 50),
            }

    def skill_3838(self, c):
        if c.g.selected[c.j] is not None:
            c.delete(3, [c.g.selected[c.j]])
        if c.g.hurt[c.i] == 0:
            c.l['type_swap'] = True
        if c.v.hp < c.u.hp:
            c.out['force_crit'] = True
        if c.p.awake:
            c.l['_shengke_after'] = True

    def skill_3839(self, c):
        yang, yin = self._yy(c.m)
        c.power += 20 * (yang + yin)
        c.status('诅咒')
        c.delete(1 + int(bool(c.l.get('type_swap'))))
        if c.l.get('type_swap'):
            c.restore(1, exclude=c.k)
        atk = c.u.stages.get('攻击', 0)
        if atk < 1:
            c.u.change('攻击', 1 - atk, force=True)
        ps = c.l.get('power_swap')
        if ps and ps.get('diff', 0) > 0 and c.v.hp > 0:
            import damage_core, rules215 as fx
            from dataclasses import replace
            tmp_s = replace(c.s, element='武', magic=False, fixed_formula=False)
            mult = fx.skill_affinity(c.u, c.v, tmp_s, c.g.common_field()).multiplier
            off = fx.ability(c.u, c.p, '攻击')
            dfn = fx.ability(c.v, c.q, '防御')
            roll = c.g.rng.randint(80, 100)
            trace = damage_core.formula(tmp_s, c.p.level, ps['diff'], (off, dfn), mult, roll, False, 100)
            c.strike(trace['result'])
        if yang > 0 and c.v.hp > 0:
            c.strike(50 * yang)
        if yin > 0:
            c.heal(50 * yin)
        if c.p.awake:
            if c.k % 2 == 0:
                c.field('化境', 4)
            else:
                from extensions214 import adjust_board
                adjust_board(c.g, '天气', -999)

    def on_cast_miss(self, cast):
        if cast.key == 3837:
            yang, yin = self._yy(cast.m)
            if yang > yin:
                cast.l['qiankun_next_up30'] = True
            elif yin > yang:
                cast.l['qiankun_next_fixed120'] = True

    def on_cast_after(self, c):
        if c.l.pop('_qiankun_fixed120_go', False) and c.v.hp > 0:
            c.strike(120)
        if c.key == 3838 and c.l.pop('_shengke_after', False) and c.output > 0:
            amt = min(80, c.output * 15 // 100)
            if amt > 0:
                if c.k % 2 == 0:
                    c.splash(amt)
                else:
                    for idx in c.a.bench():
                        c.a.members[idx].heal(amt)

    def on_cast_passive(self, c):
        if c.follow or not c.p.awake:
            return
        yang, yin = self._yy(c.m)
        if yang > 0 and yang == yin:
            consumed = yang
            c.m['yang'] = 0
            c.m['yin'] = 0
            c.heal(80 * consumed)
            c.restore(1)
            for k in ('攻击', '魔攻'):
                if c.v.stages.get(k, 0) > 0:
                    c.v.change(k, mode='reset', force=True)
            if consumed >= 2:
                c.u.change('攻击', 1)
                c.l['swap_priority_turn'] = c.turn + 1
        if c.k % 2 == 0:
            c.m['yang'] = min(2, c.m.get('yang', 0) + 1)
        else:
            c.m['yin'] = min(2, c.m.get('yin', 0) + 1)
        self._sync_yang_immune(c.g, c.i, c.p, c.m)

    def status_badges(self, game, side, slot, mem):
        out = []
        yang, yin = self._yy(mem)
        if yang:
            out.append(f'阳 {yang}')
        if yin:
            out.append(f'阴 {yin}')
        loc = mem.get('local', {})
        if loc.get('wuxing', -1) >= game.turn:
            out.append('五行通变')
        if loc.get('type_swap'):
            out.append('属性交换')
        if loc.get('power_swap'):
            out.append('威力交换')
        return out
