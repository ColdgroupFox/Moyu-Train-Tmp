"""伊西希斯插件（血脉：盈亏流转）。"""
import affinity
import status_core
from audit import Fields
from dataclasses import replace
from extensions214 import clear_board
from phases import restart_follow
from pets.base import PetPlugin, cleanse


class IsisPlugin(PetPlugin):
    name = '伊西希斯'
    default_skills = (3378, 3379, 3382, 3381)
    skill_pool = (3378, 3379, 3380, 3382, 3381, 614)
    self_target_skills = frozenset({3378})
    innate_immunities = frozenset({'寄生'})
    crest = (
        '#9be6ff',
        '#2d599e',
        'M24 4a18 18 0 1 0 14 30A14 14 0 1 1 24 4Z',
    )
    skill_tips = {
        '雪域誓约': '净化回 50%+50*净化项并按项回全技 PP；置 5 层望月召冰雹 7 回合，减威伤 25%，首受克制耗望月降 30 威，受控耗望月转非控异常。',
        '擎琼引雪': '冰冻删全技 PP，有异常负面无视正面魔防，低血降敌回血 50；耗 1 望月召冰雹，<=2 威翻倍追固伤，<=1 多删 PP 并下回合降回血 100。必中。',
        '云行月涌': '删本回合 3 PP 回首格 2 PP，按异常负面追固伤；不低于敌血自损 15% 血增威；回血系数 <=80% 追损血固伤全队回血，<=70% 清盾自净回 PP。有异常必中。',
        '霜华绽放': '按敌血增威，全队回 15% 血，下招威力先手 +1；有望月清场耗 1 层回上回合 2 PP；先手降敌固伤，后手降自身 10% 回血。必中。',
        '素晖疗魂': '1 回合免控并回损血，按 (200%-回血系数) 为敌回血且溢出波及；系数 <=80% 回威力 PP 追多段固伤，<=70% 删 PP 限威伤 120 赋下招额外魔攻；最后重置系数为 100%。必中。',
    }

    @staticmethod
    def _spend_wangyue(game, side, mem, n=1):
        cur = mem.get('wangyue', 0)
        if cur <= 0:
            return 0
        new_val = max(0, cur - n)
        mem['wangyue'] = new_val
        if new_val > 0 and game.battle.teams[side].front.hp > 0:
            game.heal(side, new_val, source='真实回血')
        return new_val

    @staticmethod
    def _heal_coeff(game, side):
        import pets
        p = game.battle.teams[side].front
        h = game.battle.healing[side]
        l = game.info(side)[1]['local']
        extra_up = 0
        extra_down = l['reduction'][0] if l.get('reduction', [0, -1])[1] >= game.turn else 0
        immune_down = False
        for owner_side in (side, 1 - side):
            op, om = game.info(owner_side)
            pl = pets.get_plugin(op.name)
            if pl is not None:
                u, d, imm = pl.on_heal_rate(game, owner_side, side, op, om)
                extra_up += u
                extra_down += d
                immune_down = immune_down or imm
        if hasattr(game, 'spec') and hasattr(game, 'memory'):
            for owner_side in (side, 1 - side):
                for slot, (op, om) in enumerate(zip(game.spec[owner_side], game.memory[owner_side])):
                    pl = pets.get_plugin(op.name)
                    if pl is not None:
                        u, d, imm = pl.on_team_heal_rate(game, owner_side, slot, side, op, om)
                        extra_up += u
                        extra_down += d
                        immune_down = immune_down or imm
        up = sum(p.rates('增疗')) + extra_up
        down = 0 if (immune_down or p.has_buff('免疫减疗')) else h.reduction + sum(p.rates('减疗')) + extra_down
        return (100 + up) * max(0, 100 - down) // 100

    def on_enter(self, game, side, old, turn):
        game.battle.teams[side].front.defence['status_convert'] = True

    def on_exit(self, game, side, exiting_slot, pet, mem):
        game.battle.teams[side].members[exiting_slot].defence.pop('status_convert', None)
        if pet.awake:
            mem['wangyue'] = 2 if game.fields.weather.active == '冰雹' else 0

    def is_immune(self, game, side, pet, mem, status):
        front = game.battle.teams[side].front
        return pet.awake and status in status_core.CONTROL and (mem.get('wangyue', 0) > 0 or bool(front.ticks))

    def is_skill_immune(self, game, side, pet, mem, status):
        loc = mem.get('local', {})
        return (
            loc.get('xueyu', -1) >= game.turn
            and mem.get('wangyue', 0) > 0
            and loc.get('xueyu_status_turn') != game.turn
            and status in status_core.CONTROL
        )

    def on_immune_block(self, game, side, pet, mem, status):
        loc = mem['local']
        if (
            loc.get('xueyu', -1) >= game.turn
            and mem.get('wangyue', 0) > 0
            and loc.get('xueyu_status_turn') != game.turn
            and status in status_core.CONTROL
        ):
            loc['xueyu_status_turn'] = game.turn
            self._spend_wangyue(game, side, mem, 1)
            front = game.battle.teams[side].front
            cands = [k for k in ('烧伤', '中毒', '剧毒', '诅咒') if k not in front.ticks]
            if cands:
                Fields().add_status(front, game.rng.choice(cands))

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side == target_side:
            down = mem.get('local', {}).get('isis_heal_down', 0)
            if down > 0:
                return 0, down, False
        return 0, 0, False

    def on_defend_power(self, cast, hit_power):
        if (
            cast.i != cast.j
            and cast.r.get('xueyu', -1) >= cast.turn
            and cast.n.get('wangyue', 0) > 0
            and cast.r.get('xueyu_eff_turn') != cast.turn
            and affinity.calculate(cast.s.element, ('冰',)).multiplier > 1
        ):
            cast.r['xueyu_eff_turn'] = cast.turn
            self._spend_wangyue(cast.g, cast.j, cast.n, 1)
            return max(10, hit_power - 30)
        return hit_power

    def on_defend_scale(self, cast):
        if cast.r.get('xueyu', -1) >= cast.turn:
            cast.scale = cast.scale * 75 // 100

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem['local']
        if loc.get('shuanghua_fixed_down') == game.turn and fixed > 0 and getattr(game, '_segment_enemy', False):
            fixed = max(0, fixed - (30 + 10 * loc.get('shuanghua_wy', 0)))
        return main, fixed, cap

    def on_round_prepare(self, game, side, pet, mem):
        foe_loc = game.info(1 - side)[1].get('local', {})
        if foe_loc.pop('qingqiong_next_100_turn', None) == game.turn:
            game.battle.teams[1 - side].front.modify(f'{side}/{game.battle.teams[side].active}/3379_100', '定额减疗', '全部', 100, 1)

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem['local']
        if loc.get('suhui_foe_cap_turn') == game.turn and getattr(game, '_segment_enemy', False) and getattr(game, '_segment_power', False) and getattr(game, 'first', None) == side:
            cap = 120 if cap is None else min(cap, 120)
        return n, cap

    def on_segment_rescue(self, game, side, defender, mem, saved):
        if defender.awake and not mem.get('isis_revived'):
            mem['isis_revived'] = True
            front = game.battle.teams[side].front
            front.hp = min(front.maximum, 200 + 50 * mem.get('wangyue', 0))
            Fields().add_status(front, '诅咒')
            saved.append('假死复活')
            return True
        return False

    def on_fixed_scale(self, game, source, target, pet, mem, amount):
        if pet.awake and mem.get('isis_revived') and source != target and amount > 0:
            return amount + 30
        return amount

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.category != '变化' and mem.get('local', {}).get('shuanghua_next_prio'):
            return 1
        return 0

    def on_attack_params(self, cast):
        params = {}
        if cast.key == 3379 and (cast.u.ticks or any(v < 0 for v in cast.u.stages.values())):
            params['ignore_positive'] = True
        ma_bonus = cast.out.get('_suhui_ma_bonus', 0)
        if ma_bonus > 0:
            params['atk_stage_override'] = min(6, cast.u.stages.get('魔攻', 0) + ma_bonus)
        return params

    def on_check_certain(self, cast, certain):
        if cast.key == 3380 and cast.u.ticks:
            return True
        return certain

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.s.category != '变化':
            cast.l.pop('shuanghua_next_prio', None)
            ma_b = cast.l.pop('suhui_next_ma_bonus', 0)
            if ma_b > 0:
                cast.out['_suhui_ma_bonus'] = ma_b
            if cast.p.awake:
                bad_n = len(cast.u.ticks) + sum(1 for v in cast.u.stages.values() if v < 0)
                cast.power += min(80, 30 * bad_n) + 40 * min(3, cast.l.get('isis_no_moon_cnt', 0))

    def skill_3378(self, c):
        before_st = len(c.u.ticks)
        before_neg = sum(1 for v in c.u.stages.values() if v < 0)
        cleanse(c.u)
        cleared_st = max(0, before_st - len(c.u.ticks))
        cleared_neg = max(0, before_neg - sum(1 for v in c.u.stages.values() if v < 0))
        c.heal(min(500, c.u.maximum * 50 // 100 + 50 * (cleared_st + cleared_neg)))
        # d26-4 雪域誓约：有净化目标即触发，成功净化的异常项数决定额外回复。
        if before_st or before_neg:
            c.restore(min(3, 1 + cleared_st))
        c.m['wangyue'] = 5
        c.field('冰雹', 7, True)
        c.sustain('xueyu', 7)

    def skill_3379(self, c):
        c.status('冰冻')
        del_pp = 1
        if c.u.hp < c.v.hp:
            c.v.modify(f'{c.i}/{c.a.active}/3379_50', '定额减疗', '全部', 50, 3)
        left = c.m.get('wangyue', 0)
        if left > 0:
            left = self._spend_wangyue(c.g, c.i, c.m, 1)
            c.field('冰雹', max(1, left), True)
            if left <= 2:
                c.power *= 2
                c.l['_qingqiong_after'] = True
            if left <= 1:
                del_pp += 1
                if c.i != c.j:
                    c.r['qingqiong_next_100_turn'] = c.turn + 1
        c.delete(del_pp)

    def skill_3380(self, c):
        if c.i != c.j and c.g.selected[c.j] is not None:
            c.delete(3, [c.g.selected[c.j]])
        c.restore(2, slots=[0])
        own_bad = len(c.u.ticks) + sum(1 for v in c.u.stages.values() if v < 0)
        foe_bad = len(c.v.ticks) + sum(1 for v in c.v.stages.values() if v < 0)
        c.strike(min(150, 40 + 25 * (own_bad + foe_bad)))
        if c.u.hp >= c.v.hp and c.u.hp > 1:
            from segments import segment
            self_req = min(max(0, c.u.hp - 1), c.u.hp * 15 // 100)
            self_res = segment(c.g, c.i, self_req, source=c.i, skill_element='冰', enemy_skill=False) if self_req > 0 else {}
            self_dmg = self_res.get('output', 0)
            if self_dmg > 0:
                c.g.recover(False, c.i)
                c.power += c.power * min(80, self_dmg * 8 // 10) // 100
        coeff = self._heal_coeff(c.g, c.i)
        if coeff <= 80:
            lost = c.u.maximum - c.u.hp
            c.strike(lost * 40 // 100)
            heal_amt = lost * 30 // 100
            if heal_amt > 0:
                c.heal(heal_amt)
                for idx in c.a.bench():
                    c.a.members[idx].heal(heal_amt)
        if coeff <= 70:
            c.v.shield = 0
            if c.u.ticks or any(v < 0 for v in c.u.stages.values()):
                cleanse(c.u)
                c.restore(1)

    def skill_3382(self, c):
        c.power += min(120, c.b.teams[1 - c.i].front.hp * 10 // 100)
        heal_amt = c.u.maximum * 15 // 100
        if heal_amt > 0:
            c.heal(heal_amt)
            for idx in c.a.bench():
                c.a.members[idx].heal(heal_amt)
        c.l['shuanghua_next_prio'] = True
        if c.m.get('wangyue', 0) > 0 and clear_board(c.g, '非双指定或双锁'):
            self._spend_wangyue(c.g, c.i, c.m, 1)
            prev_slot = c.l.get('previous_cast')
            if prev_slot is not None:
                c.restore(2, slots=[prev_slot])
        if c.first:
            c.l['shuanghua_fixed_down'] = c.turn
            c.l['shuanghua_wy'] = c.m.get('wangyue', 0)
        elif c.p.awake:
            c.l['isis_heal_down'] = min(50, c.l.get('isis_heal_down', 0) + 10)

    def skill_3381(self, c):
        c.extend_sustain('immune', 1)
        coeff = self._heal_coeff(c.g, c.i)
        gain = c.heal(min(200, (c.u.maximum - c.u.hp) * 40 // 100))
        foe_side = 1 - c.i
        foe_team = c.b.teams[foe_side]
        if gain > 0 and c.i != c.j and foe_team.front.hp > 0:
            foe_req = gain * max(0, 200 - coeff) // 100
            c.g.heal(foe_side, foe_req)
            overflow = getattr(c.g, 'last_heal_overflow', 0)
            if overflow > 0:
                c.splash(overflow)
        if coeff <= 80:
            slots = [idx for idx, s in enumerate(c.p.skills) if s.category != '变化']
            if slots:
                c.restore(1, slots=slots)
            segs = min(3, 1 + len(c.u.ticks) + sum(1 for v in c.u.stages.values() if v < 0))
            amt = min(150, c.v.maximum * 20 // 100)
            for _ in range(segs):
                if c.v.hp > 0:
                    c.strike(amt)
        if coeff <= 70:
            c.delete(2)
            if c.first:
                c.l['suhui_foe_cap_turn'] = c.turn
            low_bench = sum(1 for idx in foe_team.bench() if foe_team.members[idx].hp * 2 < foe_team.members[idx].maximum)
            c.l['suhui_next_ma_bonus'] = 1 + low_bench
        c.l.pop('isis_heal_down', None)
        c.l.pop('reduction', None)
        for mk in [k for k, v in list(c.u.modifiers.items()) if v[0] in ('增疗', '减疗')]:
            c.u.modifiers.pop(mk, None)
        c.g.battle.healing[c.i] = replace(c.g.battle.healing[c.i], reduction=0)

    def on_cast_after(self, c):
        if c.key == 3379 and c.l.pop('_qingqiong_after', False) and c.v.hp > 0:
            c.strike(min(150, 50 + (c.v.maximum - c.v.hp) * 15 // 100))
        if c.p.awake and not c.follow and c.s.category != '变化' and c.output > 0:
            if c.m.get('wangyue', 0) <= 0:
                c.l['isis_no_moon_cnt'] = min(3, c.l.get('isis_no_moon_cnt', 0) + 1)
            cnt = c.l.get('isis_no_moon_cnt', 0)
            if c.i != c.j and c.v.hp > 0 and c.u.hp > 0:
                c.strike(40 + 10 * cnt)
            c.l['isis_heal_down'] = min(50, c.l.get('isis_heal_down', 0) + 10)

    def status_badges(self, game, side, slot, mem):
        out = []
        wy = mem.get('wangyue', 0)
        if wy:
            out.append('望月 ' + str(wy))
        if mem.get('isis_revived'):
            out.append('盈亏复生')
        return out
