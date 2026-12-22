"""革凡普王插件（血脉：革凡成圣）。"""
import rules215 as fx
from extensions214 import clear_board
from phases import restart_follow
from pets.base import PetPlugin, cleanse, positive, reset


class NormalKingPlugin(PetPlugin):
    name = '革凡普王'
    default_skills = (2228, 2231, 2229, 2230)
    skill_pool = (2227, 2228, 2231, 2229, 2230)
    self_target_skills = frozenset({2227, 2228})
    independent_skills = {2230: ('效果',)}
    crest = (
        '#cbd5e1',
        '#475569',
        'M24 6 36 16 24 42 12 16Zm0 7-6 5 6 14 6-14Z',
    )
    skill_tips = {
        '怀霜临云': '终止燕侠高志；净化回 50% 血，6 回合免控免负，每回合刷新护盾（上限 300），威伤+35% 且含光擘影/分蛟落雁先手+1。',
        '燕侠高志': '终止怀霜临云；净化回 50% 已损+75*普通系宠数，6 回合免控；血脉删 PP+1 且受到威力伤害固定降低。',
        '霄练飞雪': '连续 4 回合造成已损固伤与波及；首回合恐惧并使对手后手回复转伤害，5 回合受威力伤视作无属性且破茧杀戮固伤减半。必中。',
        '含光擘影': '无视正面物防清场（成功 1 回合必闪）；无空 PP+100 威否则多段固伤；PP 总数<15 回其他 1 PP；按怀霜/燕侠分支追加效果。必中。',
        '分蛟落雁': '按双方强化项数增威，伤后重置敌正面；无强化时 4 回合全队防踢（提前换下延续至战斗结束，有强化再用取消）；按怀霜/燕侠追加效果。miss 仍重置。',
    }

    @staticmethod
    def _slot_of(pet, sid):
        for idx, s in enumerate(pet.skills):
            if s.sid == sid:
                return idx
        return None

    @staticmethod
    def _cancel_key(local, key):
        local.get('durations', {}).pop(key, None)
        local.pop(key, None)

    @staticmethod
    def _cancel_from_slot(local, key, slot):
        if slot is None:
            return
        dur = local.get('durations', {}).get(key)
        if dur and dur[0] == slot:
            local['durations'].pop(key, None)
            local.pop(key, None)

    @staticmethod
    def _hs_shield(game, side):
        foe_front = game.battle.teams[1 - side].front
        foe_pos = len(positive(foe_front))
        dead_total = sum(
            1 for s in (0, 1) for m in game.battle.teams[s].members if m.hp <= 0
        )
        return min(300, 100 * (1 + foe_pos) + 10 * dead_total)

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem['local']
        if loc.get('huaishuang', -1) >= game.turn:
            game.battle.teams[side].front.shield = self._hs_shield(game, side)

    def priority_bonus(self, game, side, pet, mem, skill):
        if mem.get('local', {}).get('huaishuang', -1) >= game.turn and skill.sid in (2229, 2230):
            return 1
        return 0

    def on_attack_scale(self, cast):
        if cast.l.get('huaishuang', -1) >= cast.turn:
            cast.scale = cast.scale * 135 // 100

    def on_attack_params(self, cast):
        if cast.key == 2229:
            return {'ignore_positive': True}
        return {}

    def on_defend_params(self, cast):
        if cast.r.get('xiaolian_noattr', -1) >= cast.turn:
            return {'neutral_attack': True}
        return {}

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem['local']
        if loc.get('yanxia', -1) >= game.turn and main > 0:
            active = game.battle.teams[side].active
            norm_allies = sum(1 for idx, p in enumerate(game.spec[side]) if idx != active and '普通' in p.types)
            main = max(0, main - min(120, 60 + 20 * norm_allies))
        if loc.get('xiaolian_noattr', -1) >= game.turn and fixed > 0:
            ac = getattr(game, '_active_cast', None)
            if ac is not None and ac.s.name == '破茧杀戮':
                fixed = fixed // 2
        return main, fixed, cap

    def on_cast_passive(self, cast):
        if not cast.p.awake or cast.u.hp <= 0 or cast.i == cast.j:
            return
        is_status = cast.s.category == '变化'
        slots = [
            idx for idx, sk in enumerate(cast.q.skills)
            if (sk.category == '变化') == is_status
        ]
        if slots:
            del_pp = 1 + (1 if cast.l.get('yanxia', -1) >= cast.turn else 0)
            cast.delete(del_pp, slots)

    def skill_2227(self, c):
        self._cancel_key(c.l, 'yanxia')
        self._cancel_from_slot(c.l, 'immune', self._slot_of(c.p, 2228))
        c.protect(6, 50)
        c.sustain('negative', 6)
        c.u.immune_down = True
        c.sustain('huaishuang', 6)
        c.u.shield = self._hs_shield(c.g, c.i)

    def skill_2228(self, c):
        self._cancel_key(c.l, 'huaishuang')
        hs_slot = self._slot_of(c.p, 2227)
        self._cancel_from_slot(c.l, 'negative', hs_slot)
        self._cancel_from_slot(c.l, 'immune', hs_slot)
        if c.l.get('negative', -1) < c.turn:
            c.u.immune_down = False
        cleanse(c.u)
        norm_cnt = sum(1 for p in c.g.spec[c.i] if '普通' in p.types)
        c.heal((c.u.maximum - c.u.hp) * 50 // 100 + 75 * norm_cnt)
        c.extend_sustain('immune', 6)
        c.sustain('yanxia', 6)

    def skill_2231(self, c):
        if not c.follow:
            restart_follow(c.l, c.k, 3)
            if c.i != c.j:
                res = c.g.apply_status(c.j, '恐惧', source=c.i)
                c.log('恐惧', result=res)
                if res not in ('已记录', '已刷新') and c.first:
                    c.r['reverse'] = max(c.r.get('reverse', -1), c.turn)
            c.sustain('xiaolian_noattr', 5)
        if c.i != c.j:
            c.strike((c.v.maximum - c.v.hp) * 20 // 100)
            base_atk = fx.stat(c.u, c.p, '攻击')
            pos_atk = max(0, c.u.stages.get('攻击', 0))
            c.splash(base_atk * 5 // 100 + 15 * (1 + pos_atk))

    def skill_2229(self, c):
        cleared = clear_board(c.g, '同类非锁定')
        if cleared:
            c.sustain('dodge', 1)
        total_pp = sum(c.own)
        opp = 1 - c.i
        foe_pp = c.g.pp[opp][c.b.teams[opp].active]
        empty_cnt = sum(v == 0 for v in c.own) + sum(v == 0 for v in foe_pp)
        if empty_cnt == 0:
            c.power += 100
        else:
            c.l['_hanguang_hits'] = min(4, 1 + empty_cnt)
        if total_pp < 15:
            c.restore(1, exclude=c.k)
        if c.l.get('huaishuang', -1) >= c.turn:
            c.power += (c.u.maximum - c.u.hp) * 30 // 100
            reset_cnt = 0
            for k in ('攻击', '魔攻'):
                if c.u.stages.get(k, 0) != 0:
                    row = c.u.change(k, mode='reset', force=True, bypass_lock=True)
                    if row['new'] != row['old']:
                        reset_cnt += 1
            if reset_cnt > 0 and c.i != c.j:
                c.delete(reset_cnt)
            if cleared and c.own[c.k] > 0:
                c.restore(1, slots=[c.k])
        if c.l.get('yanxia', -1) >= c.turn:
            cur_atk = c.u.stages.get('攻击', 0)
            if cur_atk != 1:
                c.u.change('攻击', 1 - cur_atk, force=True, bypass_lock=True)
            c.l['_hanguang_yx'] = total_pp >= 15

    def skill_2230(self, c):
        in_hs = c.l.get('huaishuang', -1) >= c.turn
        in_yx = c.l.get('yanxia', -1) >= c.turn
        if not c.out['check']['hit']:
            if c.i != c.j:
                reset(c.v, force=in_yx)
            return
        foe_stages = c.b.teams[1 - c.i].front.stages
        stage_cnt = sum(1 for v in c.u.stages.values() if v != 0) + sum(
            1 for v in foe_stages.values() if v != 0
        )
        c.power += 25 * stage_cnt
        has_own_stage = any(v != 0 for v in c.u.stages.values())
        if not has_own_stage:
            c.a.expel_guard(True, 4, source=c.a.active)
        else:
            c.a.expel_guard(False)
        c.l['_fenjiao_hit'] = True

    def on_cast_after(self, cast):
        if cast.key == 2229:
            hits = cast.l.pop('_hanguang_hits', 0)
            if hits > 0 and cast.i != cast.j and cast.v.hp > 0:
                no_foe_stage = not any(v != 0 for v in cast.v.stages.values())
                per = cast.v.maximum * (12 if no_foe_stage else 8) // 100
                for _ in range(hits):
                    if cast.v.hp <= 0:
                        break
                    cast.strike(per)
            yx_flag = cast.l.pop('_hanguang_yx', None)
            if yx_flag is not None and cast.u.hp > 0:
                if cast.output > 0:
                    cast.heal(cast.output * 30 // 100)
                if yx_flag:
                    other_slots = [i for i in range(len(cast.own)) if i != cast.k]
                    if other_slots:
                        min_slot = min(other_slots, key=lambda i: (cast.own[i], i))
                        cast.restore(2, slots=[min_slot])
        elif cast.key == 2230 and cast.l.pop('_fenjiao_hit', False):
            in_hs = cast.l.get('huaishuang', -1) >= cast.turn
            in_yx = cast.l.get('yanxia', -1) >= cast.turn
            if cast.i != cast.j and cast.v.hp > 0:
                reset(cast.v, force=in_yx)
            if in_hs:
                if cast.i != cast.j:
                    cast.delete(1)
                amt = 80 + cast.u.shield * 50 // 100
                if cast.i != cast.j and cast.v.hp > 0:
                    cast.strike(amt)
                if cast.u.hp > 0:
                    cast.heal(amt)
                    cast.u.shield = 0
            if in_yx:
                if cast.i != cast.j:
                    pwr_slots = [idx for idx, sk in enumerate(cast.q.skills) if sk.category != '变化']
                    if pwr_slots:
                        cast.delete(1, pwr_slots)
                alive_norm = sum(1 for idx in cast.a.bench() if '普通' in cast.g.spec[cast.i][idx].types)
                heal_amt = min(300, 120 + 80 * alive_norm)
                if cast.u.hp > 0:
                    cast.heal(heal_amt)
                bench = cast.a.bench()
                if bench:
                    target = min(bench, key=lambda idx: (cast.a.members[idx].hp, idx))
                    cast.a.members[target].heal(heal_amt)

    def status_badges(self, game, side, slot, mem):
        badges = []
        loc = mem.get('local', {})
        if loc.get('huaishuang', -1) >= game.turn:
            badges.append('怀霜临云')
        if loc.get('yanxia', -1) >= game.turn:
            badges.append('燕侠高志')
        if loc.get('xiaolian_noattr', -1) >= game.turn:
            badges.append('无属性')
        return badges
