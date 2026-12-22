"""审判者霜刺插件（血脉：审判剑气）。"""
import rules215 as fx
from phases import restart_follow
from segments import segment
from pets.base import PetPlugin, cleanse, positive, reset


class FrostThornPlugin(PetPlugin):
    name = '审判者霜刺'
    default_skills = (4002, 4003, 4004, 4005)
    skill_pool = (4002, 4003, 4004, 4005)
    self_target_skills = frozenset({4002})
    crest = (
        '#fff3a8',
        '#b8860b',
        'M24 4 28 20 40 24 28 28 24 44 20 28 8 24 20 20Z',
    )
    skill_tips = {
        '易气澄心': '净化回 50% 血；先手受后手固伤时在单方无标记且另一方>=2 层时转换剑气与剑意并触发 100 固伤或回血；对手阵亡清剑气且下回合重选伪防控。',
        '剑意裁芒': '打物防固伤再对敌全体带剑气宠打固伤等量吸血；转移敌阵亡队友剑气追固伤；4 回合内持剑意负面减半、对手持剑气减疗。必中。',
        '镇煞折锐': '连发>=2 回合；首回合删敌 3 PP 回血、<=1 攻+1 攻，敌>=12 速额外 1 回合召曙光回全技 1 PP；持剑气追固伤、持剑意强消正强；第 3 回合补较少标记。持剑意必中。',
        '霜锋净域': '恐惧删全 1 回其他 1（双标记删 PP+1 且追物攻固伤）；剑意<=剑气回 60 血 1 回合必闪，否则清环境。必中。',
    }

    @staticmethod
    def _has_4002(pet):
        return any(s.sid == 4002 for s in getattr(pet, 'skills', ()))

    @staticmethod
    def _total_jianqi(game, foe_side):
        return sum(m.get('jianqi', 0) for m in game.memory[foe_side])

    def _add_jianqi(self, game, foe_side, foe_slot, delta, awake):
        if delta <= 0:
            return
        total = self._total_jianqi(game, foe_side)
        if total >= 6 and awake:
            foe_t = game.battle.teams[foe_side]
            for idx, m in enumerate(foe_t.members):
                if idx != foe_slot and m.hp > 0 and game.memory[foe_side][idx].get('jianqi', 0) > 0:
                    if game.memory[foe_side][foe_slot].get('jianqi', 0) >= 6:
                        break
                    game.memory[foe_side][idx]['jianqi'] -= 1
                    game.memory[foe_side][foe_slot]['jianqi'] = game.memory[foe_side][foe_slot].get('jianqi', 0) + 1
        elif total < 6:
            add = min(delta, 6 - total)
            game.memory[foe_side][foe_slot]['jianqi'] = game.memory[foe_side][foe_slot].get('jianqi', 0) + add

    @staticmethod
    def _sync_neg_half(game, side, mem):
        front = game.battle.teams[side].front
        loc = mem.get('local', {})
        if loc.get('jianyicm_4', -1) >= game.turn and loc.get('jianyi', 0) > 0:
            front.modify('jianyicm_neg_half', '强化减效负向', '全部', 50, 9999)
        else:
            front.modifiers.pop('jianyicm_neg_half', None)

    def on_round_prepare(self, game, side, pet, mem):
        self._sync_neg_half(game, side, mem)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        game.battle.teams[side].members[exiting_slot].modifiers.pop('jianyicm_neg_half', None)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'jianyicm_4':
            self._sync_neg_half(game, side, mem)

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        if game.battle.teams[foe_side].members[exiting_slot].hp <= 0 and self._has_4002(owner_pet):
            game.memory[foe_side][exiting_slot]['jianqi'] = 0
            owner_mem['local']['first_skill_reset_turn'] = game.turn + 1

    def on_strike_post(self, cast, result, power):
        if cast.i != cast.j and cast.v.hp <= 0 and self._has_4002(cast.p):
            cast.n['jianqi'] = 0
            cast.l['first_skill_reset_turn'] = cast.turn + 1

    def on_check_certain(self, cast, certain):
        if cast.key == 4004 and cast.l.get('jianyi', 0) > 0:
            return True
        return certain

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if defender.awake and n > 0 and loc.get('jianqi_dr_until', -1) >= game.turn:
            dr = min(50, 30 + 5 * loc.get('jianyi', 0))
            n = n * (100 - dr) // 100
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.get('local', {})
        if (loc.get('yiqi_counter_turn') == game.turn
                and loc.get('yiqi_converted_turn') != game.turn
                and result.get('fixed_output', 0) > 0
                and getattr(game, '_segment_enemy_skill', False)
                and game.first == side):
            foe_side = 1 - side
            foe_slot = game.battle.teams[foe_side].active
            foe_mem = game.memory[foe_side][foe_slot]
            foe_jq = foe_mem.get('jianqi', 0)
            own_jy = loc.get('jianyi', 0)
            if foe_jq == 0 and own_jy >= 2:
                loc['yiqi_converted_turn'] = game.turn
                loc['jianyi'] = own_jy - 1
                self._add_jianqi(game, foe_side, foe_slot, 1, defender.awake)
                if game.battle.teams[foe_side].front.hp > 0:
                    segment(game, foe_side, 100, source=side, skill_element='光', enemy_skill=False)
                    game.recover(False, foe_side)
            elif own_jy == 0 and foe_jq >= 2:
                loc['yiqi_converted_turn'] = game.turn
                foe_mem['jianqi'] = foe_jq - 1
                loc['jianyi'] = 1
                if game.battle.teams[side].front.hp > 0:
                    game.heal(side, 100)
            self._sync_neg_half(game, side, mem)

    def on_heal_mods(self, game, owner_side, target_side, pet, mem):
        if target_side == 1 - owner_side and mem.get('local', {}).get('jianyicm_4', -1) >= game.turn:
            jq = game.info(target_side)[1].get('jianqi', 0)
            if jq > 0:
                return -(20 + 10 * jq), 100
        return 0, 100

    def on_cast_before_script(self, cast, hit):
        if cast.follow:
            return
        reset_turn = cast.l.pop('first_skill_reset_turn', None)
        if cast.l.get('first_skill_slot') is None or reset_turn == cast.turn:
            cast.l['first_skill_slot'] = cast.k
            if cast.p.awake:
                foe_front = cast.b.teams[1 - cast.i].front
                amt = 1 + sum(v for v in foe_front.stages.values() if v > 0)
                if cast.s.category != '变化':
                    self._add_jianqi(cast.g, 1 - cast.i, cast.b.teams[1 - cast.i].active, amt, True)
                else:
                    cast.l['jianyi'] = min(6, cast.l.get('jianyi', 0) + amt)
                    self._sync_neg_half(cast.g, cast.i, cast.m)
        if cast.p.awake and cast.k == cast.l.get('first_skill_slot'):
            cast.extend_sustain('immune', 5)
            cast.sustain('jianqi_dr_until', 5)
        if cast.p.awake:
            if cast.s.category != '变化':
                jq = cast.g.info(1 - cast.i)[1].get('jianqi', 0)
                if jq > 0:
                    cast.power += 20 + 10 * jq
                    cast.l['_jq_atk_up'] = True

    def on_cast_passive(self, cast):
        if cast.l.pop('_jq_atk_up', False) and cast.u.hp > 0:
            cast.u.change('攻击', 1)
        if not cast.follow and cast.p.awake and cast.s.category == '变化' and cast.l.get('jianyi', 0) > 0:
            cast.field('曙光', 4, True)

    def skill_4002(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        if c.first:
            c.l['yiqi_counter_turn'] = c.turn

    def skill_4003(self, c):
        if c.i != c.j:
            if c.v.hp > 0:
                base_def = fx.stat(c.v, c.q, '防御')
                c.strike(60 + base_def * 25 // 100)
            total_dmg = 0
            for idx, m in enumerate(c.d.members):
                jq = c.g.memory[c.j][idx].get('jianqi', 0)
                if jq > 0 and m.hp > 0:
                    dmg = 40 + 20 * jq
                    if idx == c.d.active:
                        res = segment(c.g, c.j, dmg, source=c.i, skill_element='光', enemy_skill=True)
                        c.g.recover(True, c.j)
                        c.log('固伤', **res)
                        total_dmg += res.get('output', 0)
                        if c.v.hp <= 0 and self._has_4002(c.p):
                            c.n['jianqi'] = 0
                            c.l['first_skill_reset_turn'] = c.turn + 1
                    else:
                        res = c.d.bench_damage(dmg, targets=[idx])
                        c.log('波及', **res)
                        total_dmg += res.get('losses', {}).get(idx, 0)
            if total_dmg > 0 and c.u.hp > 0:
                c.heal(total_dmg)
            if c.v.hp > 0:
                transferred = 0
                for idx, m in enumerate(c.d.members):
                    if idx != c.d.active and m.hp <= 0:
                        jq = c.g.memory[c.j][idx].get('jianqi', 0)
                        if jq > 0:
                            c.g.memory[c.j][idx]['jianqi'] = 0
                            cur_jq = c.n.get('jianqi', 0)
                            add = min(jq, 6 - cur_jq)
                            c.n['jianqi'] = cur_jq + add
                            transferred += add
                if transferred > 0:
                    c.strike(80 + 30 * transferred)
        c.sustain('jianyicm_4', 4)
        self._sync_neg_half(c.g, c.i, c.m)

    def skill_4004(self, c):
        foe_side = 1 - c.i
        foe_sel = c.g.selected[foe_side]
        foe_spec, foe_mem = c.g.info(foe_side)
        if not c.follow:
            c.l['zhensha_step'] = 1
            extra_turn = False
            if foe_sel is not None and foe_spec.skills[foe_sel].priority >= 12:
                extra_turn = True
            restart_follow(c.l, c.k, 2 if extra_turn else 1)
            c.l['zhensha_extra'] = extra_turn
            if c.i != c.j and foe_sel is not None:
                c.delete(3, [foe_sel])
            c.heal(80 + 10 * c.l.get('jianyi', 0))
            if c.u.stages.get('攻击', 0) <= 1:
                c.u.change('攻击', 1)
            if extra_turn:
                c.field('曙光', 4, True)
                c.restore(1)
            if c.i != c.j:
                jq = foe_mem.get('jianqi', 0)
                if jq > 0 and c.v.hp > 0:
                    c.strike(min(150, 60 + 20 * jq))
                if c.l.get('jianyi', 0) > 0 and c.v.hp > 0:
                    reset(c.v, force=True, bypass_lock=True)
        else:
            step = c.l.get('zhensha_step', 1) + 1
            c.l['zhensha_step'] = step
            c.power += 15 * (step - 1)
            if step == 3 and c.l.get('zhensha_extra'):
                jy = c.l.get('jianyi', 0)
                jq = foe_mem.get('jianqi', 0)
                if jy <= jq:
                    c.l['jianyi'] = min(6, jy + 1)
                    self._sync_neg_half(c.g, c.i, c.m)
                elif c.i != c.j and c.v.hp > 0:
                    self._add_jianqi(c.g, foe_side, c.b.teams[foe_side].active, 1, c.p.awake)

    def skill_4005(self, c):
        foe_jq = c.g.info(1 - c.i)[1].get('jianqi', 0)
        has_jy = c.l.get('jianyi', 0) > 0
        has_jq = foe_jq > 0
        if c.i != c.j:
            c.status('恐惧')
            c.delete(2 if (has_jy and has_jq) else 1)
        c.restore(1, exclude=c.k)
        if c.i != c.j and has_jy and has_jq and c.v.hp > 0:
            eff_atk = fx.ability(c.u, c.p, '攻击')
            c.strike(eff_atk * 10 // 100)
        # all.json / 官方原帖：自身[剑意]层数<=对手[剑气]层数时回复 60 精力并获 1 回合必闪，否则清环境。
        if c.l.get('jianyi', 0) <= foe_jq:
            c.heal(60)
            c.sustain('dodge', 1)
        else:
            from extensions214 import adjust_board
            adjust_board(c.g, '环境', -999)

    def status_badges(self, game, side, slot, mem):
        out = []
        loc = mem.get('local', {})
        if loc.get('jianyi'):
            out.append(f"剑意 {loc['jianyi']}")
        if loc.get('jianqi_dr_until', -1) >= game.turn:
            out.append('伪防控')
        return out

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        jq = game.memory[foe_side][foe_slot].get('jianqi', 0)
        return [f'剑气 {jq}'] if jq > 0 else []
