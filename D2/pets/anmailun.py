"""安麦伦插件（三血脉：88 毒绞 / 66 嗜血 / 55 强化模仿）。"""
from math import ceil
import status_core
from extensions214 import clear_board
from phases import restart_follow
from segments import segment
from pets.base import PetPlugin, cleanse, reset_all


class AnmailunPlugin(PetPlugin):
    name = '安麦伦'
    default_talent = 88
    default_skills = (3402, 3405, 3404, 3410)
    skill_pool = (3402, 3405, 3404, 3410, 3403)
    self_target_skills = frozenset({3402})
    protected_skills = frozenset({3402})
    crest = (
        '#d4a259',
        '#6e3b94',
        'M24 4 38 14 42 30 24 44 6 30 10 14ZM24 12 15 26 24 38 33 26Z',
    )
    skill_tips = {
        '瀚海重波': '净化回 60%（连用递减、3 次清 PP），PP 置 1，1 回合固伤减半；6 回合免控免负面召沃土，降威伤减暴伤，土系追固伤并重算砂金；携带时场地变动 +1 砂金，行动后回血同步 PP。',
        '平川开垒': '清未清过天气环境（成功 +1 攻否则删 PP）并按次数增威；按砂金追固伤免控、回 PP +1 攻/速、5 层必暴且后手受威力伤反击 40% 固伤。必中。',
        '嘶风振碛': '按砂金增威，4 层先手 +1，5 层召沃土；恐惧回血倒置负面再 +1；按理论减半结算无视物防/降疗/下招先手 +1/敌正面减半，威力后群删 1 PP，按理论降级数加算，最多 2 PP。必中。',
        '络月羁金': '自损 20% 血回队友等量血并增威，3 砂金耗半追多段固伤并清场地；有场波及，无场清空敌阵亡最多 PP 队友并按占比赋砂金增物攻或不被抵抗。3 砂金必中。',
        '浊云蜃影': '连发 3 回合打固伤回血降固伤；首回合回 25% 血闪后手免后手异常，3 砂金耗半 3 回合闪敌本回合技；场地未变固伤 +40%，末回合按血/PP 耗砂金回血回 PP。必中。',
    }

    @staticmethod
    def _has_3402(pet):
        return any(s.sid == 3402 for s in getattr(pet, 'skills', ()))

    @staticmethod
    def _add_shajin(mem, delta=1):
        mem['shajin'] = min(5, max(0, mem.get('shajin', 0) + delta))

    def on_enter(self, game, side, old, turn):
        pet, mem = game.info(side)
        loc = mem['local']
        front = game.battle.teams[side].front
        if pet.talent_id == 88:
            if game.common_field():
                loc['dujiao_immune'] = True
                self._add_shajin(mem, 1)
            else:
                front.change('攻击', 1)
                front.change('速度', 1)
        elif pet.talent_id == 55:
            reset_all(front, force=True)
            front.stages = dict(game.battle.teams[1 - side].front.stages)

    def is_immune(self, game, side, pet, mem, status):
        return pet.awake and pet.talent_id == 88 and bool(mem.get('local', {}).get('dujiao_immune'))

    def on_board_change(self, game, side, pet, mem, old_board, new_board, reason):
        if self._has_3402(pet):
            for idx in (0, 1):
                og, ng = old_board.sides[idx], new_board.sides[idx]
                if og.name != ng.name and (og.kind in ('天气', '环境') or ng.kind in ('天气', '环境')):
                    # 瀚海重波按一次天气环境变化计层，双方镜像槽只代表同一次事件。
                    self._add_shajin(mem, 1)
                    break

    def priority_bonus(self, game, side, pet, mem, skill):
        bonus = 0
        if skill.sid == 3404 and mem.get('shajin', 0) >= 4:
            bonus += 1
        if skill.category != '变化' and mem.get('local', {}).get('sifeng_next_prio'):
            bonus += 1
        if skill.sid == 3404:
            bonus = min(max(0, 11 - skill.priority), bonus)
        return bonus

    def is_skill_immune(self, game, side, pet, mem, status):
        loc = mem.get('local', {})
        return loc.get('zhuoyun_later_immune') == game.turn and getattr(game, 'first', None) == side and getattr(game, '_status_source', None) == 1 - side

    def defend_crit_mult(self, cast):
        return 80 if cast.r.get('hanhai', -1) >= cast.turn else 100

    def on_defend_scale(self, cast):
        if cast.r.get('hanhai', -1) >= cast.turn:
            idx = next((i for i, s in enumerate(cast.q.skills) if s.sid == 3402), None)
            pp = cast.g.pp[cast.j][cast.d.active][idx] if idx is not None else 0
            red = min(40, 20 + 5 * pp)
            cast.scale = cast.scale * (100 - red) // 100

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem['local']
        if loc.get('hanhai_fixed_half', -1) >= game.turn and fixed > 0:
            fixed = fixed * 50 // 100
        if loc.get('zhuoyun_fixed_down', -1) >= game.turn and fixed > 0:
            fixed = max(0, fixed - 40)
        return main, fixed, cap

    def on_segment_post(self, game, side, defender, mem, result):
        if defender.awake and defender.talent_id == 66 and result.get('fixed_output', 0) >= 100 and game.battle.teams[side].front.hp > 0:
            game.battle.teams[side].front.change('攻击', 1)

    def on_power_hit_reflect(self, cast, n, result):
        if cast.i != cast.j and cast.r.get('pingchuan_reflect_turn') == cast.turn and not cast.first and result.get('power_output', 0) > 0 and cast.u.hp > 0:
            amt = n * 40 // 100
            if amt > 0:
                from segments import segment
                loss = segment(cast.g, cast.i, amt, source=cast.j, skill_element='土', enemy_skill=False)
                if loss.get('output'):
                    cast.g.recover(False, cast.i)
                cast.log('平川反伤', **loss)

    def on_attack_params(self, cast):
        params = {}
        if cast.out.get('_sifeng_ignore_def'):
            params['ignore_positive'] = True
        if not cast.follow and cast.l.get('luoyue_atk1', -1) >= cast.turn:
            cur_atk = cast.u.stages.get('攻击', 0)
            if cur_atk < 6:
                params['atk_stage_override'] = cur_atk + 1
        if cast.l.get('luoyue_no_resist', -1) >= cast.turn:
            params['cancel_resist'] = True
        return params

    def on_check_certain(self, cast, certain):
        if cast.key == 3410 and cast.m.get('shajin', 0) >= 3:
            return True
        return certain

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.s.category != '变化':
            if cast.p.awake and cast.p.talent_id == 66:
                up = cast.l.pop('shixue_next_power', 0)
                if up > 0:
                    cast.power += up
            cast.l.pop('sifeng_next_prio', None)
            if hit and cast.s.element == '土' and cast.l.get('hanhai', -1) >= cast.turn and cast.m.get('shajin', 0) >= 5:
                # 威力前取层数，瀚海的强化和回费在追加固伤后结算。
                cast.hanhai_full = True

    def on_before_power_hit(self, cast):
        if not cast.follow and cast.s.category != '变化' and cast.s.element == '土' and cast.l.get('hanhai', -1) >= cast.turn and cast.m.get('shajin', 0) >= 5:
            cast.hanhai_full = True

    def skill_3402(self, c):
        streak = (c.l.get('hanhai_streak', 0) + 1) if c.l.get('previous_cast') == c.k else 1
        c.l['hanhai_streak'] = streak
        cleanse(c.u)
        pct = max(0, 60 - 10 * (streak - 1))
        if pct > 0:
            c.heal(c.u.maximum * pct // 100)
        if streak >= 3:
            c.g.change_pp(c.i, -c.own[c.k], slots=[c.k], allow_protected=True)
            c.l['hanhai_streak'] = 0
        elif c.own[c.k] != 1:
            c.g.change_pp(c.i, 1 - c.own[c.k], slots=[c.k], allow_protected=True)
        c.sustain('hanhai_fixed_half', 1)
        c.extend_sustain('immune', 6)
        c.sustain('negative', 6)
        c.u.immune_down = True
        c.field('沃土', 6)
        c.sustain('hanhai', 6)

    def skill_3405(self, c):
        cleared = c.l.setdefault('pingchuan_cleared', [])
        cur_f = c.g.common_field()
        cleared_ok = False
        if cur_f and cur_f not in cleared:
            if clear_board(c.g, '非双指定或双锁'):
                cleared.append(cur_f)
                cleared_ok = True
        c.power += min(180, 25 * len(cleared))
        if cleared_ok:
            c.u.change('攻击', 1)
        elif c.i != c.j and c.g.selected[c.j] is not None:
            c.delete(3, [c.g.selected[c.j]])
        sj = c.m.get('shajin', 0)
        if sj >= 1:
            c.strike(40 + 20 * sj)
            c.extend_sustain('immune', 1)
        if sj >= 3:
            c.restore(1, exclude=c.k)
            c.u.change('攻击' if c.g.common_field() else '速度', 1)
        if sj >= 5:
            c.out['force_crit'] = True
            c.l['pingchuan_reflect_turn'] = c.turn

    def skill_3404(self, c):
        sj = c.m.get('shajin', 0)
        c.power += 20 * sj
        if sj >= 5:
            c.field('沃土', 3)
        c.status('恐惧')
        pos_sum = sum(v for v in c.u.stages.values() if v > 0)
        c.heal(min(150, 40 + 20 * pos_sum))
        for k, v in list(c.u.stages.items()):
            if v < 0:
                row = c.u.change(k, mode='invert')
                if row['new'] > 0:
                    c.u.change(k, 1)
        theo_drops = {k: v // 2 for k, v in c.u.stages.items() if v >= 2}
        if theo_drops:
            c.l['_sifeng_theo_total'] = sum(theo_drops.values())
            atk_drop = max(theo_drops.get('攻击', 0), theo_drops.get('魔攻', 0))
            if atk_drop > 0:
                c.out['_sifeng_ignore_def'] = True
                if c.first:
                    red = min(90, 30 * atk_drop)
                    c.v.modify(f'{c.i}/{c.a.active}/3404', '定额减疗', '全部', red, 1)
            if theo_drops.get('速度', 0) > 0:
                c.l['_sifeng_next_prio_pending'] = True
            if c.i != c.j:
                for k, v in list(c.v.stages.items()):
                    if v >= 2:
                        c.v.change(k, -(v // 2), force=True)
        c.l['_sifeng_after_halve'] = True

    def skill_3410(self, c):
        sj = c.m.get('shajin', 0)
        self_req = min(max(0, c.u.hp - 1), c.u.hp * 20 // 100)
        self_loss = 0
        if self_req > 0 and c.u.hp > 1:
            self_res = segment(c.g, c.i, self_req, source=c.i, skill_element='毒', enemy_skill=False)
            self_loss = self_res.get('output', 0)
            if self_loss > 0:
                c.g.recover(False, c.i)
        if self_loss > 0:
            for idx in c.a.bench():
                c.a.members[idx].heal(self_loss)
            c.power += min(150, self_loss)
            c.l['_shixue_pending'] = min(100, self_loss * 30 // 100)
        will_spend = sj >= 3
        purified_ally = False
        for idx in c.a.bench():
            mate = c.a.members[idx]
            if mate.defence.get('no_cleanse_dot'):
                for st in [k for k in mate.ticks if k not in status_core.DOT]:
                    mate.ticks.pop(st, None)
                    purified_ally = True
                if '睡眠' not in mate.ticks:
                    mate.deep_sleep = False
            elif mate.ticks:
                if '睡眠' in mate.ticks:
                    mate.deep_sleep = False
                mate.ticks.clear()
                purified_ally = True
        if purified_ally or will_spend:
            clear_board(c.g, '非双指定或双锁')
        if will_spend:
            spent = (sj + 1) // 2
            c.m['shajin'] = max(0, c.m.get('shajin', 0) - spent)
            c.l['_luoyue_spent'] = spent
        if c.g.common_field():
            if c.i != c.j:
                rounds = (c.g.fields.weather.rounds if c.g.fields.weather.active else 0) or (c.g.fields.environment.rounds if c.g.fields.environment.active else 0)
                c.splash(min(80, 10 * rounds))
        else:
            import pp_core
            foe_side = 1 - c.i
            foe_team = c.b.teams[foe_side]
            dead_bench = [idx for idx, m in enumerate(foe_team.members) if idx != foe_team.active and m.hp <= 0]
            if dead_bench:
                def _pp_pair(idx):
                    defence = foe_team.members[idx].defence
                    cur_s = 0
                    max_s = 0
                    for si, sk in enumerate(c.g.spec[foe_side][idx].skills):
                        if not pp_core.protected_slot(sk.sid, si, defence):
                            cur_s += c.g.pp[foe_side][idx][si]
                            max_s += sk.pp
                    return cur_s, max_s
                tgt = max(dead_bench, key=lambda idx: (_pp_pair(idx)[0], -idx))
                cur_sum, max_sum = _pp_pair(tgt)
                if cur_sum > 0:
                    c.g.change_pp(foe_side, -999, member=tgt, allow_protected=False)
                if max_sum > 0:
                    if cur_sum * 2 >= max_sum:
                        self._add_shajin(c.m, 2)
                        c.strike(60)
                        c.sustain('luoyue_atk1', 4)
                    elif cur_sum * 5 >= max_sum:
                        self._add_shajin(c.m, 1)
                        c.strike(40)
                        c.sustain('luoyue_no_resist', 4)

    def skill_3403(self, c):
        if not c.follow:
            c.l['zhuoyun_lost_snap'] = c.u.maximum - c.u.hp
            c.l['zhuoyun_field_snap'] = c.g.common_field()
            c.l['zhuoyun_start_turn'] = c.turn
            restart_follow(c.l, c.k, 2)
            c.heal(min(300, c.u.maximum * 25 // 100))
            c.l['later'] = max(c.turn, c.l.get('later', 0))
            c.l['zhuoyun_later_immune'] = c.turn
            sj = c.m.get('shajin', 0)
            if sj >= 3:
                c.m['shajin'] = sj - 1
                foe_sel = c.g.selected[1 - c.i]
                if foe_sel is not None:
                    c.l.setdefault('dodge_foe_slots', {})[str(foe_sel)] = c.turn + (2 if c.first else 3)
        step = c.turn - c.l.get('zhuoyun_start_turn', c.turn) + 1
        is_last = c.follow and c.k not in c.l.get('follow', ())
        amt = min(120, 60 + c.l.get('zhuoyun_lost_snap', 0) * 10 // 100)
        cur_f = c.g.common_field()
        if step >= 2:
            if cur_f and cur_f == c.l.get('zhuoyun_field_snap'):
                amt = amt * 140 // 100
            elif is_last:
                self._add_shajin(c.m, 1)
        c.l['zhuoyun_field_snap'] = cur_f
        c.strike(amt)
        rounds = (c.g.fields.weather.rounds if c.g.fields.weather.active else 0) or (c.g.fields.environment.rounds if c.g.fields.environment.active else 0)
        if rounds > 0:
            c.heal(min(150, 10 * rounds))
        c.sustain('zhuoyun_fixed_down', 1)
        if is_last:
            if c.u.hp <= 200 and c.m.get('shajin', 0) > 1:
                c.m['shajin'] -= 1
                c.heal(c.u.maximum * 20 // 100)
            own_sel = c.g.selected[c.i]
            if (
                own_sel is not None
                and c.p.skills[own_sel].category != '变化'
                and c.p.skills[own_sel].name not in ('山崩', '山崩地裂')
                and c.own[own_sel] <= c.p.skills[own_sel].pp // 2
                and c.m.get('shajin', 0) > 1
            ):
                c.m['shajin'] -= 1
                c.restore(2, slots=[own_sel])

    def on_cast_after(self, c):
        if not c.follow and c.s.category != '变化' and c.s.element == '土' and c.l.get('hanhai', -1) >= c.turn and c.output > 0:
            if c.i != c.j and c.v.hp > 0:
                c.strike(40 + 10 * c.m.get('shajin', 0))
        if c.key == 3404 and c.l.pop('_sifeng_after_halve', False):
            theo_total = c.l.pop('_sifeng_theo_total', 0)
            for k, v in list(c.u.stages.items()):
                if v >= 2:
                    c.u.change(k, -(v // 2), force=True)
            c.delete(min(2, 1 + theo_total // 2))
            if c.l.pop('_sifeng_next_prio_pending', False):
                c.l['sifeng_next_prio'] = True
        if getattr(c, 'hanhai_full', False):
            c.u.change('攻击', 1)
            # 3402 的“其他技能”包含主动土系招式，独立于 3405 自身的回费。
            c.restore(1, slots=[i for i, sk in enumerate(c.p.skills) if sk.sid != 3402])
            if c.output > 0 or not c.v.hp:
                c.m['shajin'] = max(0, ceil(1 + c.u.stages.get('攻击', 0) * 0.5))
        if c.key == 3410:
            spent = c.l.pop('_luoyue_spent', 0)
            if spent > 0 and c.output > 0 and c.v.hp > 0:
                seg_amt = min(120, c.output * 20 // 100)
                for _ in range(spent):
                    if c.v.hp > 0:
                        c.strike(seg_amt)
            shixue = c.l.pop('_shixue_pending', 0)
            if shixue > 0 and c.p.awake and c.p.talent_id == 66:
                c.l['shixue_next_power'] = shixue

    def on_post_follow_clear(self, c):
        if not c.follow and self._has_3402(c.p) and c.u.hp > 0:
            sj = c.m.get('shajin', 0)
            if sj > 0:
                c.g.heal(c.i, sj, source='真实回血')
            if c.key != 3402:
                idx = next((i for i, s in enumerate(c.p.skills) if s.sid == 3402), None)
                if idx is not None:
                    target_pp = min(c.p.skills[idx].pp, sj)
                    delta = target_pp - c.own[idx]
                    if delta:
                        c.g.change_pp(c.i, delta, slots=[idx], allow_protected=True)

    def on_cast_passive(self, c):
        if c.p.talent_id == 88:
            c.l.pop('dujiao_immune', None)
        elif c.p.talent_id == 66 and not c.s.magic and c.output > 0 and c.u.stages.get('攻击', 0) > 1:
            c.u.change('攻击', -1)

    def status_badges(self, game, side, slot, mem):
        out = []
        sj = mem.get('shajin', 0)
        if sj:
            out.append('砂金 ' + str(sj))
        if mem.get('local', {}).get('hanhai', -1) >= game.turn:
            out.append('瀚海减伤')
        return out
