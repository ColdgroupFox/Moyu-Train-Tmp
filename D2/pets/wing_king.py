"""凌羽圣翼王插件（无血脉）。"""
import rules215 as fx
import status_core
from phases import restart_follow
from rules28 import project
from pets.base import PetPlugin, cleanse, cleanse_status, reset


class WingKingPlugin(PetPlugin):
    name = '凌羽圣翼王'
    talent_override = ('无血脉', 0)
    default_skills = (2570, 2573, 2571, 2572)
    skill_pool = (2570, 2573, 2571, 2572, 1565, 1611, 2483)
    self_target_skills = frozenset({2570})
    independent_skills = {
        2573: ('效果',),
        2572: ('效果',),
        1565: ('效果',),
        1611: ('效果',),
    }
    crest = (
        '#9ee6ff',
        '#2f6aa8',
        'M6 34C14 18 24 8 42 6 34 18 28 24 22 30l8 4-14 8-4-8Z',
    )
    skill_tips = {
        '行空驭气': '净异常与负魔攻，先回先手之和再回 50% 血，6 回合免控召疾风；限伤 220/200 并每回合首伤前回 80/100 血（溢出则威力增伤 20%~35%）。',
        '重明万方': '混乱（成功回其他 3 删敌全 3；失败致盲 3 次）；删异常+负面 PP 净异常打盾+50 固伤回血免控 4 回合；敌用记录技降自身 1 攻；敌不免控则降自身闪避/速度。miss 仍生效。',
        '虹起烟霄': '+1 魔攻（负魔攻改为-1 且视为正）；删全技 1 PP（非疾风清天气+1 删且免后手威，无场+20 威）；未受伤降闪避/速度波及，受伤自回并抬血。必中。',
        '驰光绝景': '先手群删群回 1；后手连发 2 额外回合。后手首段及续段回行空驭气 1 PP，先手续段另回上回合主动技能（本招除外）。',
        '化羽归尘': '反弹后手免控 1 回合；有异常负面且敌用技-1 速清空敌 PP；无负有>=3 正强降半并回本技 1 PP。miss 仍生效。',
        '羽刃旋风': '按我方场下不同属性数删全技 2 PP 重置敌正面（>=4 强制，>=7 全体固伤）；我方不同属性数>=敌方时必中。miss 仍生效。',
    }

    @staticmethod
    def _has_skill(pet, sid):
        return any(s.sid == sid for s in getattr(pet, 'skills', ()))

    def on_round_prepare(self, game, side, pet, mem):
        mem['local'].pop('wing_pre_heal_turn', None)

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem['local']
        if loc.get('xingkong', -1) >= game.turn:
            xk_cap = loc.get('xingkong_cap', 220)
            cap = xk_cap if cap is None else min(cap, xk_cap)
        return n, cap

    def on_segment_pre_hit(self, game, side, defender, mem, pre_events):
        loc = mem['local']
        if loc.get('xingkong', -1) >= game.turn and loc.get('wing_pre_heal_turn') != game.turn:
            if self._has_skill(defender, 2483):
                front = game.battle.teams[side].front
                pending = getattr(game, '_segment_pending_n', 0)
                if max(0, pending - front.shield) <= loc.get('xingkong_cap', 220):
                    return
            loc['wing_pre_heal_turn'] = game.turn
            amt = loc.get('xingkong_heal', 80)
            pre_events.append(dict(event='受击前回复', amount=game.heal(side, amt)))

    def on_attack_scale(self, cast):
        up = cast.l.get('xingkong_dmg_up', 0)
        if up > 0 and cast.l.get('xingkong', -1) >= cast.turn:
            cast.scale = cast.scale * (100 + up) // 100

    def on_defend_scale(self, cast):
        if cast.r.get('zhongming', -1) >= cast.turn and not self._has_skill(cast.q, 2570):
            neg_cnt = sum(1 for v in cast.v.stages.values() if v < 0)
            red = min(50, 33 + 5 * neg_cnt)
            cast.scale = cast.scale * (100 - red) // 100

    def on_attack_params(self, cast):
        if cast.key == 2571:
            ma = cast.u.stages.get('魔攻', 0)
            if ma < 0:
                return {'atk_stage_override': -ma}
        return {}

    def on_check_certain(self, cast, certain):
        if cast.key == 1611:
            opp = 1 - cast.i
            own_t = {t for idx in cast.a.bench() for t in cast.g.spec[cast.i][idx].types}
            foe_t = {t for idx in cast.b.teams[opp].bench() for t in cast.g.spec[opp][idx].types}
            if len(own_t) >= len(foe_t):
                return True
        return certain

    def on_foe_active_cast(self, cast, hit, owner_side):
        rec = cast.l.get('zhongming_rec')
        if rec and rec[1] < cast.turn <= rec[2] and cast.s.sid == rec[0]:
            owner_t = cast.b.teams[owner_side]
            if owner_t.front.hp > 0:
                owner_t.front.change('攻击', -1)

    def _restore_filtered(self, c, n, slots=None):
        exclude_ids = (2483, 1565)
        c.g.change_pp(c.i, n, slots=slots, exclude_ids=exclude_ids)

    @staticmethod
    def start_xingkong(local, slot, turn):
        from phases import remaining_sustain, sustain
        if remaining_sustain(local, 'immune', turn) < 6:
            sustain(local, 'immune', 6, slot, turn)
        sustain(local, 'xingkong', 6, slot, turn)

    def skill_2570(self, c):
        had_neg = any(v < 0 for v in c.u.stages.values())
        cleanse_status(c.u)
        if c.u.stages.get('魔攻', 0) < 0:
            c.u.change('魔攻', mode='reset', force=True)
        pre_hp = c.u.hp
        half_max = c.u.maximum * 50 // 100
        ov_50 = max(0, pre_hp + half_max - c.u.maximum)
        prio_sum = sum(s.priority for s in c.p.skills)
        c.heal(prio_sum)
        c.heal(half_max)
        self.start_xingkong(c.l, c.k, c.turn)
        c.field('疾风', 6, True)
        if had_neg or ov_50 == 0:
            c.l['xingkong_cap'] = 200
            c.l['xingkong_heal'] = 100
        else:
            c.l['xingkong_cap'] = 220
            c.l['xingkong_heal'] = 80
        c.l['xingkong_dmg_up'] = max(20, 70 * ov_50 // c.u.maximum) if ov_50 > 0 else 0

    def skill_2573(self, c):
        slot_del = {}
        if c.i != c.j:
            res = c.g.apply_status(c.j, '混乱', source=c.i)
            c.log('混乱', result=res)
            if res in ('已记录', '已刷新'):
                self._restore_filtered(c, 3, slots=[idx for idx in range(len(c.own)) if idx != c.k])
                changes = c.g.change_pp(c.j, -3)
                slot_del = {k: max(0, -r['actual']) for k, r in changes.items()}
            elif c.g.selected[c.j] is not None:
                b = c.n.setdefault('blind', {})
                k = str(c.g.selected[c.j])
                b[k] = 3
        bad = len(c.u.ticks) + sum(1 for v in c.u.stages.values() if v < 0)
        if bad > 0 and c.i != c.j:
            for idx in range(len(c.q.skills)):
                rem = max(0, 5 - slot_del.get(idx, 0))
                amt = min(bad, rem)
                if amt > 0:
                    c.delete(amt, [idx])
        cleanse_status(c.u)
        foe_front = c.b.teams[1 - c.i].front
        if not self._has_skill(c.p, 2570):
            raw_add = foe_front.shield + 50
            if c.u.shield < 300:
                add = min(300 - c.u.shield, raw_add)
                if add > 0:
                    c.u.give_shield(add, stack=True)
        if c.i != c.j and c.v.hp > 0:
            c.strike(c.v.shield + 50)
        if not self._has_skill(c.p, 2570):
            c.heal(min(400, c.u.maximum * 50 // 100))
        else:
            c.heal(c.u.maximum * 30 // 100)
        c.extend_sustain('immune', 4)
        c.sustain('zhongming', 4)
        opp = 1 - c.i
        if c.i != c.j and c.g.selected[c.j] is not None:
            c.r['zhongming_rec'] = [c.q.skills[c.g.selected[c.j]].sid, c.turn, c.turn + 3]
        if any(not c.g.immune(opp, st) for st in status_core.KNOWN):
            c.u.change('速度' if self._has_skill(c.p, 1565) else '闪避', -1)

    def skill_2571(self, c):
        ma = c.u.stages.get('魔攻', 0)
        if ma < 0:
            if ma > -3:
                c.u.change('魔攻', -1)
        elif ma < 4:
            c.u.change('魔攻', 1)
        w = c.g.fields.weather.active
        del_pp = 1
        if w and w != '疾风':
            old_board = c.g.board
            for idx in (0, 1):
                if c.g.board.sides[idx].kind == '天气':
                    c.g.board = c.g.board.clear('无条件', idx)
                    c.g.expired = c.g.expired.clear('无条件', idx)
            c.g.fields = project(c.g.board)
            from extensions214 import notify_board_change
            notify_board_change(c.g, old_board, 'clear')
            del_pp += 1
            if c.first:
                c.l['no_power'] = c.turn
        elif (not w) or c.g.fields.environment.active:
            c.power += 20
        if c.i != c.j:
            c.delete(del_pp)
        base_ma = fx.stat(c.u, c.p, '魔攻')
        if c.g.hurt[c.i] == 0:
            c.u.change('速度' if self._has_skill(c.p, 1565) else '闪避', -1)
            if c.i != c.j:
                bench = c.d.bench()
                if bench:
                    tgt = max(bench, key=lambda idx: (c.d.members[idx].hp, -idx))
                    amt = base_ma * 30 // 100
                    if amt > 0:
                        c.log('波及', **c.d.bench_damage(amt, targets=[tgt]))
        else:
            c.heal(base_ma * 16 // 100)
            bench = c.a.bench()
            if bench:
                tgt = min(bench, key=lambda idx: (c.a.members[idx].hp, idx))
                c.a.members[tgt].heal(base_ma * 40 // 100)

    def skill_2572(self, c):
        stage_cnt = sum(1 for v in c.u.stages.values() if v != 0)
        xingkong = [idx for idx, s in enumerate(c.p.skills) if s.sid == 2570]
        if not c.follow:
            if c.first:
                if not c.out['check']['hit']:
                    return
                c.out['force_crit'] = True
                c.u.immune_down = True
                if c.i != c.j:
                    c.delete(1)
                self._restore_filtered(c, 1)
                if c.u.stages.get('魔攻', 0) <= 0:
                    c.l['later'] = max(c.turn, c.l.get('later', 0))
                    c.l['_chiguang_all_after'] = True
            else:
                c.power += 10
                restart_follow(c.l, c.k, 2)
                cnt = min(3, 1 + stage_cnt)
                if c.i != c.j and c.last is not None:
                    c.delete(cnt, [c.last])
                if xingkong:
                    self._restore_filtered(c, 1, slots=xingkong)
        else:
            if c.first:
                c.out['force_crit'] = True
                if not c.out['check']['hit']:
                    return
                cnt = min(3, 2 + stage_cnt)
                if c.i != c.j and c.last is not None:
                    c.delete(cnt, [c.last])
                last_slot = c.l.get('previous_cast')
                if last_slot is not None and last_slot != c.k:
                    self._restore_filtered(c, 1, slots=[last_slot])
            else:
                c.power += 10
                cnt = min(3, 1 + stage_cnt)
                if c.i != c.j and c.last is not None:
                    c.delete(cnt, [c.last])
            if xingkong:
                self._restore_filtered(c, 1, slots=xingkong)

    def skill_1565(self, c):
        c.l['bounce'] = c.turn
        c.extend_sustain('immune', 1)
        opp = 1 - c.i
        if (c.u.ticks or any(v < 0 for v in c.u.stages.values())) and c.g.selected[opp] is not None:
            c.u.change('速度', -1)
            if c.i != c.j:
                c.delete(999, [c.g.selected[c.j]])
        if not any(v < 0 for v in c.u.stages.values()) and any(v >= 3 for v in c.u.stages.values()):
            for k, v in list(c.u.stages.items()):
                if v > 0:
                    c.u.change(k, -((v + 1) // 2), force=True)
            c.restore(1, slots=[c.k])

    def skill_1611(self, c):
        own_types = len({t for idx in c.a.bench() for t in c.g.spec[c.i][idx].types})
        if own_types >= 1 and c.i != c.j:
            c.delete(2)
            dropped = reset(c.v, force=own_types >= 4)
            if own_types >= 7 and dropped > 0:
                amt = min(240, 40 * dropped)
                if c.v.hp > 0:
                    c.strike(amt)
                c.splash(amt)

    def on_cast_after(self, c):
        if c.key == 2572 and c.l.pop('_chiguang_all_after', False) and c.output > 0 and c.i != c.j:
            amt = c.output * 50 // 100
            if c.v.hp > 0:
                c.strike(amt)
            c.splash(amt)

    def status_badges(self, game, side, slot, mem):
        out = []
        loc = mem.get('local', {})
        if loc.get('xingkong', -1) >= game.turn:
            out.append('行空')
        if loc.get('zhongming', -1) >= game.turn:
            out.append('重明')
        return out
