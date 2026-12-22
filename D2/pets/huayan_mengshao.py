"""华魇萌少 (pet_id=3297) — 萌/幽灵，单血脉：游灵 (104)。"""
from math import ceil
from pets.base import PetPlugin, positive, cleanse, reset_all
from phases import restart_follow
import damage_core


class HuayanMengshaoPlugin(PetPlugin):
    name = '华魇萌少'
    crest = ('萌', '幽灵', '游灵')
    default_skills = (3642, 3640, 3639, 3641)
    skill_pool = default_skills + (2365, 1786, 399, 1451, 2502, 394, 405)
    innate_immunities = frozenset({'迷惑', '混乱', '束缚'})
    protected_skills = frozenset({3642})
    own_restore_exception_skills = frozenset({3642})

    skill_tips = {
        '游灵惊魂': '加威力与回血，召迷雾 3 回合删敌本回合 PP（游灵<=1 强制倒置正面、删量+1 并回本技 1 PP）；连用删自身 1 PP；威力后追 40 固伤（3 游灵再追一段）。携带时首登获 3 游灵、受异常耗 1 游灵永久免疫、减伤限伤、主动魔攻上限 2（4 威技为 3）、行动后真实回血。',
        '织梦迷魂': '1 回合免负、迷惑并召乐园 4 回合（失败增耗 1 PP），+1 魔攻（未受伤+1 魔防），威力后按正面项数回其他技 1 PP 或复制敌正面，追（40+15*双方正面等级，上限 150）固伤；游灵耗尽删最近 3 PP 回 80 血。miss 无效。',
        '幽影沉吟': '造成 max(10% 敌场下已损和, 25% 敌当前精力, 上限 150) 固伤并回等量血（乐园再追一段）；无天气受后手威伤反 30% 固伤，否则清并锁无天气 3 回合；敌本回合技能 PP<=50% 删 2 PP 回其他 1 PP；下回合主动用变化技令敌后手回血反转。miss 无效。',
        '华光缚灵': '束缚并删全技 1 PP，强制重置自身除魔攻外正面并造成无属性魔法公式固伤；<200 则 +1 魔攻魔防且 3 回合闪避敌本回合技能；>=200 对敌全体追溢出固伤、再删全技 1 PP 并额外发动 3 回合（每回合 80 固伤，额外回合 miss 仍生效）。',
    }

    @staticmethod
    def _has_youling(pet):
        return any(s.sid == 3642 for s in pet.skills)

    @staticmethod
    def _count_cats(pet):
        n_pow = sum(1 for s in pet.skills if s.category != '变化')
        n_st = sum(1 for s in pet.skills if s.category == '变化')
        return n_pow, n_st

    def on_enter_always(self, game, side, old, turn):
        pet, mem = game.info(side)
        if not self._has_youling(pet):
            return
        if not mem.get('youling_inited'):
            mem['youling_inited'] = True
            mem['youling'] = 3
        elif mem.get('youling', 0) <= 0:
            mem['youling'] = 1

    def is_immune(self, game, side, pet, mem, status):
        return game.board.local(side) == '迷雾'

    def is_skill_immune(self, game, side, pet, mem, status):
        if not self._has_youling(pet):
            return False
        return status in mem.get('perm_immune_statuses', ())

    def on_status_intercept(self, game, side, pet, mem, status):
        if not self._has_youling(pet):
            return False
        perm = mem.setdefault('perm_immune_statuses', [])
        if status not in perm and mem.get('youling', 0) > 0:
            mem['youling'] -= 1
            perm.append(status)
            return True
        return False

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if not self._has_youling(defender):
            return n, cap
        yl = mem.get('youling', 0)
        n = max(1, n - (50 + 10 * yl))
        if getattr(game, '_segment_effective', False):
            front = game.battle.teams[side].front
            eff_cap = front.maximum * (60 - 5 * yl) // 100
            cap = eff_cap if cap is None else min(cap, eff_cap)
        return n, cap

    def on_segment_rescue(self, game, side, defender, mem, saved):
        if not defender.awake or mem.get('youling_lethal_used'):
            return False
        mem['youling_lethal_used'] = True
        game.battle.teams[side].front.hp = 1
        saved.append('游灵锁血')
        return True

    def on_segment_post(self, game, side, defender, mem, result):
        if result.get('substitute') == '游灵锁血':
            front = game.battle.teams[side].front
            if front.hp > 0:
                game.heal(side, front.maximum * 50 // 100)

    def _ensure_stance(self, cast):
        if not cast.p.awake or cast.follow:
            return cast.l.get('youling_stance')
        if 'youling_stance' not in cast.l:
            cast.l['youling_stance'] = 'power' if cast.s.category != '变化' else 'status'
        return cast.l['youling_stance']

    def on_check_certain(self, cast, certain):
        if not cast.p.awake:
            return certain
        stance = self._ensure_stance(cast)
        if stance == 'power' and cast.s.category != '变化':
            return True
        if stance == 'status' and cast.s.category == '变化':
            return True
        return certain

    def no_random_crit(self, cast):
        return cast.p.awake and cast.l.get('youling_stance') == 'power' and cast.key != 2365

    def on_attack_scale(self, cast):
        if not cast.p.awake:
            return
        stance = cast.l.get('youling_stance')
        n_pow, n_st = self._count_cats(cast.p)
        if stance == 'power' and not cast.follow and cast.s.category != '变化':
            cast.scale = cast.scale * (115 + 5 * n_pow) // 100
        elif stance == 'status':
            cast.scale = cast.scale * max(0, 80 - 10 * n_st) // 100

    def on_fixed_scale(self, game, source, target, pet, mem, amount):
        if not pet.awake:
            return amount
        loc = mem.get('local', {})
        stance = loc.get('youling_stance')
        n_pow, n_st = self._count_cats(pet)
        if stance == 'power':
            return amount * max(0, 80 - 10 * n_pow) // 100
        if stance == 'status':
            ac = getattr(game, '_active_cast', None)
            if ac is not None and ac.i == source and not ac.follow and ac.s.category == '变化':
                return amount * (115 + 5 * n_st) // 100
        return amount

    def on_stages_changed(self, game, side, pet, mem, old_own, new_own, old_foe, new_foe):
        if not pet.awake:
            return
        loc = mem.get('local', {})
        stance = loc.get('youling_stance')
        if stance == 'power' and loc.get('youling_drop_turn') != game.turn:
            dropped = any(new_own.get(k, 0) < old_own.get(k, 0) for k in set(old_own) | set(new_own))
            if dropped:
                loc['youling_drop_turn'] = game.turn
                foe_front = game.battle.teams[1 - side].front
                if foe_front.hp > 0:
                    foe_front.change('魔防', -1, force=False)
        elif stance == 'status' and loc.get('youling_foe_up_turn') != game.turn:
            foe_up = any(new_foe.get(k, 0) > old_foe.get(k, 0) for k in set(old_foe) | set(new_foe))
            if foe_up:
                loc['youling_foe_up_turn'] = game.turn
                own_front = game.battle.teams[side].front
                if own_front.hp > 0:
                    own_front.change('魔攻', 1)

    def on_cannot_act(self, game, side, pet, mem):
        if pet.awake:
            mem.setdefault('local', {})['youling_empower_next'] = True

    def _begin_empower(self, cast):
        if not cast.p.awake or '_emp_active' in cast.l:
            return
        if cast.l.pop('youling_empower_next', False):
            if cast.s.category != '变化':
                cast.l['_emp_active'] = ('power', None)
            else:
                cast.l['_emp_active'] = ('status', dict(cast.u.stages))

    def _cap_ma(self, cast):
        if not self._has_youling(cast.p) or cast.follow:
            return
        n_pow, _ = self._count_cats(cast.p)
        cap = 3 if n_pow == 4 else 2
        start_ma = cast.l.get('_cast_start_ma', 0)
        limit = max(cap, start_ma)
        cur = cast.u.stages.get('魔攻', 0)
        if cur > limit:
            cast.u.change('魔攻', limit - cur, force=True, bypass_lock=True)

    def on_cast_before_script(self, cast, hit):
        self._ensure_stance(cast)
        cast.l['_cast_start_ma'] = cast.u.stages.get('魔攻', 0)
        self._begin_empower(cast)
        if not cast.follow and cast.l.pop('youying_next_reverse_turn', -1) == cast.turn and cast.s.category == '变化' and cast.first and cast.i != cast.j:
            cast.r['reverse'] = max(cast.r.get('reverse', -1), cast.turn)

    def on_before_power_hit(self, cast):
        self._cap_ma(cast)

    def on_cast_after(self, c):
        self._cap_ma(c)
        emp = c.l.pop('_emp_active', None)
        if emp and c.u.hp > 0:
            kind, before = emp
            if kind == 'power':
                for k, v in list(c.u.stages.items()):
                    if v < 0:
                        c.u.change(k, -v, force=True)
                c.u.change('魔攻', 1)
                self._cap_ma(c)
            elif kind == 'status':
                for k, now_v in list(c.u.stages.items()):
                    prev_v = before.get(k, 0)
                    if now_v > prev_v and now_v > 0:
                        c.u.change(k, now_v - max(0, prev_v))
                self._cap_ma(c)

    def on_post_follow_clear(self, c):
        if not c.follow and self._has_youling(c.p) and c.u.hp > 0:
            yl = c.m.get('youling', 0)
            if yl > 0:
                c.g.heal(c.i, yl, source='真实回血')

    def on_power_hit_reflect(self, cast, n, result):
        if cast.j != cast.i and not cast.first and result.get('power_output', 0) > 0:
            if cast.r.get('youying_reflect_turn') == cast.turn and cast.u.hp > 0:
                dmg = n * 30 // 100
                if dmg > 0:
                    from segments import segment
                    segment(cast.g, cast.i, dmg, source=cast.j, enemy_skill=False)

    def on_cast_miss(self, c):
        if c.key == 3641 and c.follow and c.i != c.j and c.v.hp > 0:
            c.strike(80)

    def on_skill(self, c, sid):
        self._begin_empower(c)
        if sid == 3642:
            yl = c.m.get('youling', 0)
            c.power += 20 * yl
            c.heal(c.u.maximum * (20 + 10 * yl) // 100)
            c.field('迷雾', 3, True)
            if yl <= 1:
                if c.i != c.j:
                    for k, v in list(c.v.stages.items()):
                        if v > 0:
                            c.v.change(k, mode='invert', force=True, bypass_lock=True)
                    neg_items = sum(1 for v in c.v.stages.values() if v < 0)
                    del_amt = 3 + min(3, 1 + neg_items // 2)
                else:
                    del_amt = 3
                c.restore(1, slots=[c.k], own=True)
            else:
                del_amt = 3
            if c.i != c.j and c.g.selected[c.j] is not None:
                c.delete(del_amt, slots=[c.g.selected[c.j]])
            if c.l.get('previous_cast') == c.k:
                c.g.change_pp(c.i, -1, slots=[c.k], allow_protected=True)
            c.l['youling_3642_segs'] = ceil(yl * 0.5)
        elif sid == 3640:
            c.sustain('negative', 1)
            c.u.immune_down = True
            if c.i != c.j:
                c.status('迷惑')
            if not c.field('乐园', 4) and c.i != c.j:
                from timing import pressure_cast
                peers = [c.g.info(x)[1]['local'] for x in (0, 1)]
                pressure_cast(c.l, c.k, [c.j, c.d.active], c.turn, 4, 3, '', False, peers=peers)
            if c.u.stages.get('魔攻', 0) < 2:
                c.u.change('魔攻', 1)
            if c.g.hurt[c.i] == 0:
                c.u.change('魔防', 1)
            c.l['zhimeng_post'] = True
        elif sid == 3639:
            if c.i != c.j:
                bench_loss = sum(m.maximum - m.hp for m in c.d.members if m.hp > 0 and m is not c.v)
                dmg = min(150, max(bench_loss * 10 // 100, c.v.hp * 25 // 100))
                if dmg > 0:
                    c.strike(dmg)
                    if c.u.hp > 0:
                        c.heal(dmg)
                    if c.g.common_field() == '乐园' and c.v.hp > 0:
                        c.strike(dmg)
            from rules28 import ENV
            cur_f = c.g.common_field()
            if not cur_f:
                c.l['youying_reflect_turn'] = c.turn
            elif cur_f in ENV:
                from extensions214 import clear_board
                clear_board(c.g, '无条件')
                c.field('锁定', 3)
            if c.i != c.j:
                foe_sel = c.g.selected[c.j]
                if foe_sel is not None:
                    max_pp = c.q.skills[foe_sel].pp
                    foe_pp = c.g.pp[c.j][c.d.active][foe_sel]
                    if foe_pp * 2 <= max_pp:
                        c.delete(2, slots=[foe_sel])
                        c.restore(1, exclude=c.k)
            c.l['youying_next_reverse_turn'] = c.turn + 1
            if c.m.get('youling', 0) <= 0:
                c.m['youling'] = 1
                if c.i != c.j:
                    c.delete(2)
        elif sid == 3641:
            if c.follow:
                if c.i != c.j and c.v.hp > 0:
                    c.strike(80)
                return
            if c.i != c.j:
                c.status('束缚')
                c.delete(1)
            reset_levels = 0
            for k in list(c.u.stages):
                if k != '魔攻' and c.u.stages[k] > 0:
                    row = c.u.change(k, mode='reset', force=True, bypass_lock=True)
                    reset_levels += abs(row['old'] - row['new'])
            dmg_out = 0
            if c.i != c.j:
                pwr = min(160, 100 + reset_levels * 20)
                stats = damage_core.inputs(c.s, c.p, c.q, c.u, c.v, use_magic=True)
                raw = damage_core.formula(c.s, c.p.level, pwr, stats, 1, 100)['result']
                c.strike(raw)
                dmg_out = c.out['events'][-1].get('output', 0) if c.out.get('events') else 0
            if dmg_out < 200:
                c.u.change('魔攻', 1)
                c.u.change('魔防', 1)
                if c.i != c.j:
                    foe_sel = c.g.selected[c.j]
                    if foe_sel is not None:
                        c.l.setdefault('dodge_foe_slots', {})[str(foe_sel)] = c.turn + (2 if c.first else 3)
            else:
                if c.i != c.j and c.v.hp > 0:
                    extra = min(100, dmg_out - 150)
                    if extra > 0:
                        c.strike(extra)
                        c.splash(extra)
                if c.i != c.j:
                    c.delete(1)
                restart_follow(c.l, c.k, 3)
        else:
            super().on_skill(c, sid)

    def on_strike_post(self, c, result, power):
        if not power or c.i == c.j:
            return
        if c.key == 3642 and c.v.hp > 0:
            segs = c.l.pop('youling_3642_segs', 0)
            for _ in range(segs):
                if c.v.hp > 0:
                    c.strike(40)
        elif c.key == 3640 and c.l.pop('zhimeng_post', False):
            if c.v.hp > 0:
                own_pos = positive(c.u)
                foe_pos = positive(c.v)
                if len(foe_pos) < len(own_pos):
                    c.restore(1, exclude=c.k)
                else:
                    for k in list(c.u.stages):
                        if k != '魔攻' and c.u.stages[k] > 0:
                            c.u.change(k, mode='reset', force=True, bypass_lock=True)
                    for k, v in foe_pos.items():
                        cur = c.u.stages.get(k, 0)
                        if k != '魔攻':
                            if cur != v:
                                c.u.change(k, v - cur, force=True)
                        elif v > cur:
                            c.u.change(k, v - cur, force=True)
                total_pos = sum(positive(c.u).values()) + sum(positive(c.v).values())
                c.strike(min(150, 40 + 15 * total_pos))
            if c.m.get('youling', 0) <= 0:
                if c.v.hp > 0 and c.last is not None:
                    c.delete(3, slots=[c.last])
                if c.u.hp > 0:
                    c.heal(80)

    def status_badges(self, game, side, slot, mem):
        badges = []
        yl = mem.get('youling', 0)
        if yl > 0:
            badges.append(f'游灵 {yl}')
        st = mem.get('local', {}).get('youling_stance')
        if st == 'power':
            badges.append('游灵·威')
        elif st == 'status':
            badges.append('游灵·变')
        return badges
