"""艾克斯菲特插件（血脉：数据演算）。"""
from conditions import matches_field
from rules28 import project
import rules215 as fx
from phases import restart_follow, remaining_sustain, shorten_sustain, sustain
from pets.base import PetPlugin, cleanse, positive, reset


class ExfettPlugin(PetPlugin):
    name = '艾克斯菲特'
    default_skills = (3915, 3916, 3917, 3918)
    skill_pool = (3915, 3916, 3917, 3918, 3919)
    self_target_skills = frozenset({3915})
    crest = (
        '#5cd6ff',
        '#1b4f8c',
        'M24 4 40 14V34L24 44 8 34V14ZM24 12 15 24 24 36 33 24Z',
    )
    skill_tips = {
        '思维跳跃': '净化并按 120 EV 项数增加回血、防控与雷暴时长；防控期减伤 35%，倒数第二回合回损血并赋下招追固伤，末回合双攻+1回全技 PP 并额外 2 回合免控与 150 限伤。持有演算不被抵抗。',
        '算力负载': '恐惧并回 12% 血追等量固伤，缩短思维跳跃 1 回合；无条件触发迭代跃升 EV 效果，非雷暴召雷暴；按演算层数删 PP 强制减半敌正面、蓄盾并增强迭代跃升。必中。',
        '迭代跃升': '删敌本回合技能 3 PP，先手召雷暴；按敌劣势防补自身对应攻至 1 级；按 120 EV 项触发回血固伤/无视双防/重置双攻/闪避后手；被增强时回 50 血并追加 1 回合。必中。',
        '结构转换': '将自身正面全转为敌劣势防对应攻；按演算层数追加回合，当回合主动威力 <=200 转物理固伤；末回合回 20% 损血并增强迭代跃升；威力后获 25% 护盾。',
        '算法优化': '按敌威力技/连用同技增威追固伤，删全技 PP（先手+1）；按 1/2/3 演算叠加回血增威、清环境、召雷暴并耗 2 演算追加 1 回合。必中。',
    }

    @staticmethod
    def _ev_tier(pet, idx):
        if not pet.awake:
            return 0
        ev = getattr(pet, 'ev', (0, 0, 0, 0, 0, 0))
        val = ev[idx] if idx < len(ev) else 0
        return 2 if val >= 252 else 1 if val >= 120 else 0

    @staticmethod
    def _ev_120_count(pet):
        if not pet.awake:
            return 0
        ev = getattr(pet, 'ev', (0, 0, 0, 0, 0, 0))
        return sum(1 for v in ev[:6] if v >= 120)

    @staticmethod
    def _adv_magic(u, pet):
        return fx.ability(u, pet, '魔攻') > fx.ability(u, pet, '攻击')

    def on_heal_mods(self, game, owner_side, target_side, pet, mem):
        if owner_side == target_side and pet.awake:
            return 40 * self._ev_tier(pet, 0), 100
        return 0, 100

    def on_attack_power(self, cast, hit_power):
        if not cast.p.awake:
            return hit_power
        if not cast.s.magic:
            return hit_power + 25 * self._ev_tier(cast.p, 1)
        return hit_power + 25 * self._ev_tier(cast.p, 3)

    def on_defend_power(self, cast, hit_power):
        if not cast.q.awake:
            return hit_power
        if not cast.s.magic:
            return max(1, hit_power - 15 * self._ev_tier(cast.q, 2))
        return max(1, hit_power - 15 * self._ev_tier(cast.q, 4))

    def priority_bonus(self, game, side, pet, mem, skill):
        if pet.awake and skill.category != '变化':
            return self._ev_tier(pet, 5)
        return 0

    def on_attack_params(self, cast):
        params = {}
        eff_magic = cast.s.magic
        if cast.key == 3918 and cast.follow and self.is_power_to_fixed(cast):
            params['force_magic'] = False
            eff_magic = False
        elif cast.p.awake and not cast.follow and cast.s.category != '变化':
            adv = self._adv_magic(cast.u, cast.p)
            if cast.s.magic != adv:
                params['force_magic'] = adv
                eff_magic = adv
                cast.l['_calc_gain_pending'] = True
            else:
                cast.l['_calc_gain_pending'] = False
        if not cast.follow and any(s.sid == 3915 for s in cast.p.skills) and cast.m.get('calc', 0) > 0:
            params['cancel_resist'] = True
        if (not eff_magic and cast.out.get('_ignore_pos_def')) or (eff_magic and cast.out.get('_ignore_pos_md')):
            params['ignore_positive'] = True
        return params

    def is_power_to_fixed(self, cast):
        if cast.key == 3918 and cast.follow:
            rec = cast.l.get('turn_active_power_out')
            return bool(rec and rec[0] == cast.turn and rec[1] <= 200)
        return False

    def _fire_siwei_penultimate(self, game, side, loc):
        loc['siwei_penultimate_done'] = True
        p = game.battle.teams[side].front
        if p.hp > 0:
            game.heal(side, min(200, (p.maximum - p.hp) * 40 // 100))
            loc['siwei_next_fixed'] = True

    def _fire_siwei_final(self, game, side, loc, slot, expired=False):
        loc['siwei_final_done'] = True
        p = game.battle.teams[side].front
        if p.hp > 0:
            p.change('攻击', 1)
            p.change('魔攻', 1)
            game.change_pp(side, 1)
            if expired:
                if remaining_sustain(loc, 'immune', game.turn) < 2:
                    sustain(loc, 'immune', 2, slot, game.turn)
                sustain(loc, 'siwei_cap_150', 2, slot, game.turn)
                loc['siwei_dr_off'] = True
            else:
                if remaining_sustain(loc, 'immune', game.turn) < 3:
                    sustain(loc, 'immune', 3, slot, game.turn)
                loc['siwei_pending_cap150'] = True
                loc['siwei_dr_off'] = False

    def on_duration_tick(self, game, side, pet, mem, key, left_after, slot, emit):
        if key != 'siwei_jump':
            return
        loc = mem['local']
        if left_after == 2 and not loc.get('siwei_penultimate_done'):
            self._fire_siwei_penultimate(game, side, loc)
        elif left_after == 1 and not loc.get('siwei_final_done'):
            self._fire_siwei_final(game, side, loc, slot, expired=False)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key != 'siwei_jump':
            return
        loc = mem['local']
        if not loc.get('siwei_final_done'):
            self._fire_siwei_final(game, side, loc, slot, expired=True)
        elif loc.pop('siwei_pending_cap150', False):
            sustain(loc, 'siwei_cap_150', 2, slot, game.turn)
            loc['siwei_dr_off'] = True

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem['local']
        if loc.get('siwei_jump', -1) >= game.turn and not loc.get('siwei_dr_off'):
            n = n * 65 // 100
        if loc.get('siwei_cap_150', -1) >= game.turn:
            cap = 150 if cap is None else min(cap, 150)
        return n, cap

    def skill_3915(self, c):
        ev_cnt = self._ev_120_count(c.p)
        dur = 2 + ev_cnt
        cleanse(c.u)
        c.heal(180 + 50 * ev_cnt)
        c.extend_sustain('immune', dur)
        c.field('雷暴', dur)
        c.sustain('siwei_jump', dur)
        c.l.update(siwei_penultimate_done=False, siwei_final_done=False, siwei_pending_cap150=False, siwei_dr_off=False, siwei_slot=c.k)
        if dur == 2:
            self._fire_siwei_penultimate(c.g, c.i, c.l)

    def skill_3916(self, c):
        c.status('恐惧')
        c.heal(c.u.maximum * 12 // 100)
        # 游戏描述：回复自身精力与思维跳跃1PP，与首格血脉及末回合全回分开。
        slots = [i for i, skill in enumerate(c.p.skills) if skill.sid == 3915]
        if slots:
            c.restore(1, slots=slots)
        if not c.l.get('siwei_final_done') and remaining_sustain(c.l, 'siwei_jump', c.turn) >= 1:
            shorten_sustain(c.l, 'siwei_jump', c.turn, 1)
            imm = c.l.get('durations', {}).get('immune')
            if imm is not None and imm[0] == c.l.get('siwei_slot'):
                shorten_sustain(c.l, 'immune', c.turn, 1)
        c.l['diedai_all_ev'] = True
        if c.g.common_field() != '雷暴':
            c.field('雷暴', 4)
        calc = c.m.get('calc', 0)
        if calc >= 1:
            if c.last is not None:
                c.delete(2, [c.last])
            for k, val in list(positive(c.v).items()):
                c.v.change(k, -((val + 1) // 2), force=True)
        if calc >= 2:
            c.m['calc'] = calc - 2
            if c.u.shield < 300:
                c.u.shield = min(300, c.u.shield + 80)
            c.l['diedai_enhanced'] = True

    def _apply_diedai_ev_effects(self, c, force_all):
        if not c.p.awake:
            return
        if force_all or self._ev_tier(c.p, 0) >= 1:
            amt = min(150, 30 + c.v.hp * 15 // 100)
            c.strike(amt)
            c.heal(amt)
        if force_all or self._ev_tier(c.p, 1) >= 1:
            c.out['_ignore_pos_def'] = True
        if force_all or self._ev_tier(c.p, 3) >= 1:
            c.out['_ignore_pos_md'] = True
        if force_all or self._ev_tier(c.p, 2) >= 1:
            if c.v.stages.get('攻击', 0) > 0:
                c.v.change('攻击', mode='reset', force=True)
        if force_all or self._ev_tier(c.p, 4) >= 1:
            if c.v.stages.get('魔攻', 0) > 0:
                c.v.change('魔攻', mode='reset', force=True)
        if force_all or self._ev_tier(c.p, 5) >= 1:
            c.l['later'] = max(c.turn, c.l.get('later', 0))

    def skill_3917(self, c):
        if not c.follow:
            if c.g.selected[c.j] is not None:
                c.delete(3, [c.g.selected[c.j]])
            if c.first:
                c.field('雷暴', 3)
            weak_atk = '攻击' if fx.ability(c.v, c.q, '防御') <= fx.ability(c.v, c.q, '魔防') else '魔攻'
            if c.u.stages.get(weak_atk, 0) < 1:
                c.u.change(weak_atk, 1 - c.u.stages.get(weak_atk, 0))
            if c.p.awake:
                if self._ev_tier(c.p, 1) >= 1:
                    c.power += 30
                if self._ev_tier(c.p, 3) >= 1:
                    c.power += 30
            self._apply_diedai_ev_effects(c, force_all=bool(c.l.pop('diedai_all_ev', False)))
            if c.l.pop('diedai_enhanced', False):
                c.heal(50)
                restart_follow(c.l, c.k, 1)
        else:
            self._apply_diedai_ev_effects(c, force_all=False)

    def skill_3918(self, c):
        if not c.follow:
            target_atk = '攻击' if fx.ability(c.v, c.q, '防御') <= fx.ability(c.v, c.q, '魔防') else '魔攻'
            gain = 0
            for k, val in list(positive(c.u).items()):
                if k != target_atk:
                    c.u.change(k, mode='reset', force=True)
                    gain += val
            if gain > 0:
                c.u.change(target_atk, gain)
            calc = c.m.get('calc', 0)
            if calc >= 1:
                restart_follow(c.l, c.k, calc)
        else:
            if c.k not in c.l.get('follow', ()):
                c.heal((c.u.maximum - c.u.hp) * 20 // 100)
                c.l['diedai_enhanced'] = True

    def skill_3919(self, c):
        if not c.follow:
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None and c.q.skills[foe_sel].category != '变化':
                foe_base = c.q.skills[foe_sel].power
                if foe_sel == c.r.get('previous_selected'):
                    c.power += min(70, foe_base)
                    c.l['_suanfa_after_fixed'] = True
                else:
                    c.power += min(70, foe_base * 40 // 100)
            c.delete(1 + int(c.first))
            calc = c.m.get('calc', 0)
            if calc >= 1:
                gain = c.heal(50)
                if gain > 0:
                    c.power += min(140, gain)
            if calc >= 2:
                old_board = c.g.board
                for side, field in enumerate(c.g.board.sides):
                    if field.kind == '环境':
                        c.g.board = c.g.board.clear('无条件', side)
                        c.g.expired = c.g.expired.clear('无条件', side)
                c.g.fields = project(c.g.board)
                from extensions214 import notify_board_change
                notify_board_change(c.g, old_board, 'clear')
            if calc == 3:
                c.field('雷暴', 6)
                c.m['calc'] = calc - 2
                restart_follow(c.l, c.k, 1)
        else:
            c.delete(1)
            for k in ('攻击', '魔攻'):
                if c.u.stages.get(k, 0) < 1:
                    c.u.change(k, 1 - c.u.stages.get(k, 0))

    def on_strike_post(self, cast, result, power):
        if power and not cast.follow:
            cast.l['turn_active_power_out'] = (cast.turn, result.get('power_output', 0))

    def on_cast_after(self, c):
        if not c.follow and c.s.category != '变化':
            if c.l.get('turn_active_power_out', (None, 0))[0] != c.turn:
                c.l['turn_active_power_out'] = (c.turn, 0)
        if not c.follow and c.s.category != '变化' and c.l.pop('siwei_next_fixed', False):
            if c.output > 0:
                c.strike(min(200, c.output * 50 // 100))
        if c.key == 3918 and not c.follow and c.output > 0:
            if c.u.shield < 300:
                c.u.shield = min(300, c.u.shield + c.output * 25 // 100)
        if c.key == 3919 and not c.follow and c.l.pop('_suanfa_after_fixed', False) and c.output > 0:
            c.strike(min(150, c.output * 25 // 100))

    def on_cast_miss(self, cast):
        if not cast.follow and cast.s.category != '变化':
            cast.l.pop('siwei_next_fixed', None)

    def on_cast_passive(self, c):
        pending = c.l.pop('_calc_gain_pending', None)
        if pending is None and c.s.category != '变化':
            pending = c.s.magic != self._adv_magic(c.u, c.p)
        if pending:
            c.m['calc'] = min(3, c.m.get('calc', 0) + 1)
        if c.k == 0 and c.s.element in ('电', '机械'):
            c.restore(1, exclude=0)
        calc = c.m.get('calc', 0)
        if calc > 0:
            c.g.heal(c.i, calc, source='真实回血')

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('calc'):
            out.append('演算 ' + str(mem['calc']))
        if mem.get('local', {}).get('siwei_jump', -1) >= game.turn:
            out.append('思维跳跃')
        return out
