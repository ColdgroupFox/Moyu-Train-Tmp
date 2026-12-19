"""希柯莉插件（血脉：共舞）。"""
from dataclasses import replace
from math import ceil
import damage_core
import rules215 as fx
from phases import restart_follow
from pets.base import PetPlugin, cleanse, positive, reset


class XikeliPlugin(PetPlugin):
    name = '希柯莉'
    default_skills = (3615, 3616, 3618, 3619)
    skill_pool = (3615, 3616, 3617, 3618, 3619, 1632)
    self_target_skills = frozenset({3615})
    protected_skills = frozenset({3615})
    crest = (
        '#f598d2',
        '#47a8e8',
        'M24 4 32 16 44 20 34 29 38 43 24 35 10 43 14 29 4 20 16 16Z',
    )
    skill_tips = {
        '妙舞凝睇': '净化回 50%，6 回合免控召疾风、基础速 +100、减伤及克制限伤；PP=1/2 切裁虹/烬羽之姿，攻敌同目标 3 次或活体退场赋舞伴；上场 PP=0 免控 2 回合。',
        '旋裳卷星': '2 回合免控，自身及己舞伴回 20% 血，按敌优势攻打公式固伤；先手反转负面；先手差 <=1 +1 魔攻否则删 PP；己舞伴分敌半数正面、敌舞伴异常则驱逐。',
        '莲步生花': '威力前非魔攻正面转魔攻、威力后重置魔攻；触发重置则连发并末回合返还魔攻，否则删上回合 PP +1 魔攻。',
        '裁虹箑影': '恐惧删 PP 置敌双攻 -1；己舞伴打公式固伤并净化倒置负面；裁虹下有己舞伴增威。必中。',
        '烬羽谢幕': '删最近 3 PP，按双舞伴增威；倒置负面降魔防；敌舞伴打公式固伤；烬羽 +1 魔攻。必中。',
    }

    @staticmethod
    def _slot_3615(pet):
        return next((idx for idx, s in enumerate(getattr(pet, 'skills', ())) if s.sid == 3615), None)

    def _pp_3615(self, game, side, slot, pet):
        idx = self._slot_3615(pet)
        return game.pp[side][slot][idx] if idx is not None else 0

    def _stance(self, pp):
        return '裁虹' if pp == 1 else '烬羽' if pp == 2 else ''

    @staticmethod
    def _alive_partners(game, side, mem):
        cnt = 0
        ap = mem.get('ally_partner')
        if ap is not None and ap != game.battle.teams[side].active and game.battle.teams[side].members[ap].hp > 0:
            cnt += 1
        fp = mem.get('foe_partner')
        if fp is not None and game.battle.teams[1 - side].members[fp].hp > 0:
            cnt += 1
        return cnt

    @staticmethod
    def _formula_partner_fixed(c, src_subj, src_pet, tgt_subj, tgt_pet, power, cap=180, boost_pct=100):
        ma = fx.ability(src_subj, src_pet, '魔攻')
        atk = fx.ability(src_subj, src_pet, '攻击')
        use_magic = ma >= atk
        off = ma if use_magic else atk
        dfn = fx.ability(tgt_subj, tgt_pet, '魔防' if use_magic else '防御')
        tmp_s = replace(c.s, element=src_pet.types[0], magic=use_magic, fixed_formula=False)
        aff = fx.skill_affinity(src_subj, tgt_subj, tmp_s, c.g.common_field())
        roll = c.g.rng.randint(80, 100)
        trace = damage_core.formula(tmp_s, src_pet.level, power, (off, dfn), aff.multiplier, roll, False, 100)
        return min(cap, trace['result']) * boost_pct // 100

    def on_enter_always(self, game, side, old, turn):
        pet, mem = game.info(side)
        idx = self._slot_3615(pet)
        if idx is not None and game.pp[side][game.battle.teams[side].active][idx] == 0:
            from phases import sustain
            sustain(mem['local'], 'immune', 2, idx, turn)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        pp = self._pp_3615(game, side, exiting_slot, pet)
        stance = self._stance(pp)
        if self._slot_3615(pet) is not None and game.battle.teams[side].members[exiting_slot].hp > 0:
            mem['ally_partner'] = game.battle.teams[side].active
        if pet.awake:
            ap = mem.get('ally_partner')
            if ap is not None and game.battle.teams[side].members[ap].hp > 0:
                if stance == '裁虹':
                    game.battle.teams[side].members[ap].give_shield(100, stack=True)
                elif stance == '烬羽':
                    game.memory[side][ap]['xikeli_power_20'] = True

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        owner_mem.get('local', {}).get('foe_hit_cnt', {}).pop(str(exiting_slot), None)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'miaowu':
            game.battle.teams[side].front.modifiers.pop('miaowu_base_spd', None)

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if mem['local'].get('miaowu', -1) >= game.turn and n > 0:
            p = game.battle.teams[side].front
            n = max(0, n - (70 + 20 * self._alive_partners(game, side, mem)))
            if getattr(game, '_segment_effective', False) and n > p.maximum * 50 // 100:
                new_cap = p.maximum * 30 // 100
                cap = new_cap if cap is None else min(cap, new_cap)
        return n, cap

    def on_attack_scale(self, cast):
        if cast.l.get('miaowu', -1) >= cast.turn:
            pp = self._pp_3615(cast.g, cast.i, cast.a.active, cast.p)
            if self._stance(pp) == '烬羽':
                cast.scale = cast.scale * 120 // 100

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.l.get('miaowu', -1) >= cast.turn and cast.s.targets_enemy and cast.i != cast.j:
            pp = self._pp_3615(cast.g, cast.i, cast.a.active, cast.p)
            if self._stance(pp) == '裁虹':
                cast.field('疾风', 3, True)

    def on_ally_active_cast(self, cast, ally_slot, ally_mem):
        if (
            ally_slot != cast.a.active
            and cast.a.members[ally_slot].hp > 0
            and cast.g.spec[cast.i][ally_slot].awake
            and ally_mem.get('ally_partner') == cast.a.active
            and cast.s.category != '变化'
        ):
            xk_pet = cast.g.spec[cast.i][ally_slot]
            idx = self._slot_3615(xk_pet)
            if idx is not None:
                pp = cast.g.pp[cast.i][ally_slot][idx]
                if pp > 0:
                    cast.strike(60 + 10 * pp)
                    cast.g.change_pp(cast.i, -1, slots=[idx], member=ally_slot, allow_protected=True)
                else:
                    cast.g.change_pp(cast.i, 2, slots=[idx], member=ally_slot, allow_protected=True)
                    cast.g.change_pp(cast.i, 1, exclude=idx, member=ally_slot)
                    mate = cast.a.members[ally_slot]
                    if mate.stages.get('魔攻', 0) < 3:
                        mate.change('魔攻', 1)

    def skill_3615(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 6)
        c.field('疾风', 6, True)
        c.sustain('miaowu', 6)
        c.u.modify('miaowu_base_spd', '基础提升', '速度', 100, 9999)
        streak = (c.l.get('miaowu_streak', 0) + 1) if c.l.get('previous_cast') == c.k else 1
        c.l['miaowu_streak'] = streak
        if streak >= 3:
            c.g.change_pp(c.i, -c.own[c.k], slots=[c.k], allow_protected=True)
        else:
            last_d = c.m.get('last_dance')
            target_pp = 1 if last_d == 3618 else 2 if last_d == 3619 else min(2, c.own[c.k] + 1)
            delta = target_pp - c.own[c.k]
            if delta:
                c.g.change_pp(c.i, delta, slots=[c.k], allow_protected=True)

    def skill_3616(self, c):
        c.extend_sustain('immune', 2)
        heal_amt = c.u.maximum * 20 // 100
        c.heal(heal_amt)
        ap = c.m.get('ally_partner')
        if ap is not None and ap in c.a.bench():
            c.a.members[ap].heal(heal_amt)
        c.strike(self._formula_partner_fixed(c, c.v, c.q, c.v, c.q, 120, 180), skill_element=c.q.types[0])
        if c.first:
            c.u.modify('xuan_rev', '强化反转负向', '全部', 1, 1)
        foe_sel = c.g.selected[c.j]
        if foe_sel is not None and abs(c.s.priority - c.q.skills[foe_sel].priority) <= 1:
            c.u.change('魔攻', 1)
        elif foe_sel is not None:
            c.delete(ceil(c.q.skills[foe_sel].pp * 25 / 100), [foe_sel])
        if ap is not None and ap in c.a.bench() and not c.l.get('xuan_steal_used'):
            gains = {k: v // 2 for k, v in positive(c.v).items() if v // 2 > 0}
            if reset(c.v, True) > 0:
                c.l['xuan_steal_used'] = True
                for k, v in gains.items():
                    c.u.change(k, v)
                    c.a.members[ap].change(k, v)
        if c.i != c.j and c.m.get('foe_partner') == c.d.active and not c.l.get('xuan_expel_used'):
            if c.v.ticks or any(v < 0 for v in c.v.stages.values()):
                c.l['xuan_expel_used'] = True
                c.b.expel(c.i, c.j)

    def skill_3617(self, c):
        if not c.follow:
            gain = 0
            for k in list(positive(c.u)):
                if k != '魔攻':
                    row = c.u.change(k, mode='reset', force=False)
                    gain += abs(row['old'] - row['new'])
            if gain > 0:
                c.u.change('魔攻', gain)
            c.l['_lianbu_first_after'] = True
        else:
            own_sel = c.l.get('cast')
            if own_sel is None:
                own_sel = c.g.selected[c.i]
            foe_sel = c.g.selected[c.j]
            if own_sel is not None and foe_sel is not None:
                if c.p.skills[own_sel].sid == 3619:
                    c.power += min(60, c.q.skills[foe_sel].power * 40 // 100)
                elif c.p.skills[own_sel].sid == 3618:
                    c.strike(8 * c.q.skills[foe_sel].priority)
            ma_lv = c.l.get('lianbu_reset_ma', 0)
            if ma_lv >= 3:
                if foe_sel is not None:
                    c.delete(2, [foe_sel])
                c.heal(20 * ma_lv)
            else:
                if c.last is not None:
                    c.delete(3, [c.last])
                c.u.change('魔攻', 1)
            if c.k not in c.l.get('follow', ()) and ma_lv > 0:
                c.u.change('魔攻', ma_lv)

    def skill_3618(self, c):
        c.m['last_dance'] = 3618
        c.status('恐惧')
        c.delete(1 + int(bool(c.l.get('caihong_extra_del'))))
        for k in ('攻击', '魔攻'):
            cur = c.v.stages.get(k, 0)
            if cur > -1:
                c.v.stages[k] = -1
                c.v.defence['dropped_levels'] = c.v.defence.get('dropped_levels', 0) + (cur - (-1))
        ap = c.m.get('ally_partner')
        if ap is not None and ap in c.a.bench():
            mate = c.a.members[ap]
            mate_pet = c.g.spec[c.i][ap]
            c.strike(self._formula_partner_fixed(c, mate, mate_pet, c.v, c.q, 100, 180), skill_element=mate_pet.types[0])
            had_ticks = bool(mate.ticks)
            if '睡眠' in mate.ticks:
                mate.deep_sleep = False
            mate.ticks.clear()
            inv_ok = False
            for k, v in list(mate.stages.items()):
                if v < 0:
                    row = mate.change(k, mode='invert')
                    if row['new'] != row['old']:
                        inv_ok = True
            if had_ticks or inv_ok:
                c.l['caihong_extra_del'] = True
            if self._stance(self._pp_3615(c.g, c.i, c.a.active, c.p)) == '裁虹':
                c.power += min(80, 20 + 20 * len(positive(mate)))

    def skill_3619(self, c):
        c.m['last_dance'] = 3619
        if c.last is not None:
            c.delete(3, [c.last])
        c.power += 40 * self._alive_partners(c.g, c.i, c.m)
        inv = False
        for k, v in list(c.u.stages.items()):
            if v < 0:
                row = c.u.change(k, mode='invert')
                if row['new'] != row['old']:
                    inv = True
        if inv:
            c.v.change('魔防', -1)
        foe_side = 1 - c.i
        foe_team = c.b.teams[foe_side]
        fp = c.m.get('foe_partner')
        if fp is not None and fp in foe_team.bench():
            f_mate = foe_team.members[fp]
            f_pet = c.g.spec[foe_side][fp]
            stance = self._stance(self._pp_3615(c.g, c.i, c.a.active, c.p))
            boost = 130 if (stance == '烬羽' and positive(f_mate)) else 100
            c.strike(self._formula_partner_fixed(c, f_mate, f_pet, c.v, c.q, 100, 180, boost), skill_element=f_pet.types[0])
        if self._stance(self._pp_3615(c.g, c.i, c.a.active, c.p)) == '烬羽' and c.u.stages.get('魔攻', 0) < 3:
            c.u.change('魔攻', 1)

    def on_cast_after(self, c):
        if c.key == 3617 and c.l.pop('_lianbu_first_after', False):
            reset_ma = 0
            if c.u.stages.get('魔攻', 0) > 0:
                row = c.u.change('魔攻', mode='reset', force=False)
                reset_ma = abs(row['old'] - row['new'])
            if reset_ma > 0:
                c.l['lianbu_reset_ma'] = reset_ma
                extra = min(4, reset_ma)
                restart_follow(c.l, c.k, extra)
            else:
                if c.r.get('previous_selected') is not None:
                    c.delete(3, [c.r['previous_selected']])
                c.u.change('魔攻', 1)

    def on_post_follow_clear(self, c):
        if not c.follow and self._slot_3615(c.p) is not None and c.i != c.j and c.s.targets_enemy:
            cnt = c.l.get('foe_hit_cnt', {}).get(str(c.d.active), 0) + 1
            if cnt >= 3:
                c.l.setdefault('foe_hit_cnt', {})[str(c.d.active)] = 0
                c.m['foe_partner'] = c.d.active
                c.v.change('命中', 1)
            else:
                c.l.setdefault('foe_hit_cnt', {})[str(c.d.active)] = cnt

    def on_cast_passive(self, c):
        idx = self._slot_3615(c.p)
        if idx is not None and c.key != 3615:
            pp = c.own[idx]
            if pp > 0:
                c.heal(50)
            else:
                target_pp = 1 if idx == 0 else 2
                c.g.change_pp(c.i, target_pp, slots=[idx], allow_protected=True)

    def status_badges(self, game, side, slot, mem):
        pp = self._pp_3615(game, side, slot, game.spec[side][slot])
        st = self._stance(pp)
        return [st + '之姿'] if st else []
