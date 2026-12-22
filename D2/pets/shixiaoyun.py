"""史小韵 (pet_id=2908) — 石/草，单血脉：名留青史 (28)。"""
from fractions import Fraction
from pets.base import PetPlugin, cleanse, reset, is_negative_immune
import rules215 as fx


class ShixiaoyunPlugin(PetPlugin):
    name = '史小韵'
    crest = ('石', '草', '名留青史')
    default_skills = (2590, 2591, 2592, 2593)
    skill_pool = default_skills + (1401, 1194, 344)
    innate_immunities = frozenset({'睡眠', '混乱'})
    self_target_skills = frozenset({2590})

    skill_tips = {
        '千古绝唱': '净化按双方威力技数回血，5 回合免控召陨石（失败延至 6 回合且减伤保底 30）；次回合起自身变化 PP 减少时回 200 血并按敌是否换宠删 PP(失败+1)/回 PP；减伤随受击次数递减。',
        '鸿篇细作': '追 80 固伤吸等量血并召芬芳(场下草系数，至少 2)；催眠束缚（均中追 999，否则强制重置敌双攻或删全回其他）；强制重置己方强化并净化负面，全队锁强 3 回合并加固伤与回血。己血低必中。',
        '墨笔流芳': '按敌不计强化双防差绝对值*0.2 增威（上限 95）删最近 2 PP；非陨石必中并追固伤；下次在场威力技无属性且威力前敌魔防置-2（免疫则己魔攻置 1 回本技 1 PP）。',
        '积羽沉舟': '先手反转敌回血，后手为存活队友回 150 血；威力伤害上限为自身基础魔攻 40%，按减免量删全 2 PP 必暴或波及回血；被抵抗删敌本回合 3 PP 并闪避后手。',
    }

    def on_segment_post(self, game, side, defender, mem, result):
        if defender.awake and result.get('output', 0) > 0:
            loc = mem.setdefault('local', {})
            loc['sxy_hit_cnt'] = loc.get('sxy_hit_cnt', 0) + 1
            if getattr(game, '_segment_effective', False):
                loc['sxy_hit_cnt'] += 1

    def on_defend_scale(self, cast):
        if cast.q.awake:
            hits = cast.r.get('sxy_hit_cnt', 0)
            red = min(35, 5 + 5 * hits)
            if any(v < 0 for v in cast.v.stages.values()):
                red += 5
            cast.scale = max(0, cast.scale * (100 - red) // 100)

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if loc.get('qiangu_active', -1) >= game.turn:
            hits = loc.get('sxy_hit_cnt', 0)
            red = max(30, 80 - 20 * hits) if loc.get('qiangu_fail_bonus') else max(0, 80 - 20 * hits)
            if red > 0:
                n = max(1, n - red)
        return n, cap

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem.get('local', {})
        if loc.get('qiangu_active', -1) >= game.turn and loc.get('qiangu_cast_turn', -1) < game.turn:
            slot = game.battle.teams[side].active
            cur_status_pp = sum(game.pp[side][slot][idx] for idx, s in enumerate(pet.skills) if s.category == '变化')
            prev_status_pp = loc.get('qiangu_prev_status_pp', cur_status_pp)
            loc['qiangu_prev_status_pp'] = cur_status_pp
            foe_side = 1 - side
            foe_pet, _ = game.info(foe_side)
            foe_slot = game.battle.teams[foe_side].active
            cur_foe_status_pp = sum(game.pp[foe_side][foe_slot][idx] for idx, s in enumerate(foe_pet.skills) if s.category == '变化')
            prev_foe_status_pp = loc.get('qiangu_prev_foe_status_pp', cur_foe_status_pp)
            loc['qiangu_prev_foe_status_pp'] = cur_foe_status_pp
            prev_foe_pid = loc.get('qiangu_prev_foe_pid', foe_pet.pid)
            loc['qiangu_prev_foe_pid'] = foe_pet.pid
            if cur_status_pp < prev_status_pp and game.battle.teams[side].front.hp > 0:
                game.heal(side, 200)
                if foe_pet.pid != prev_foe_pid:
                    max_slot = max(range(len(foe_pet.skills)), key=lambda idx: (game.pp[foe_side][foe_slot][idx], -idx))
                    game.change_pp(foe_side, -3, slots=[max_slot])
                    min_slot = min(range(len(pet.skills)), key=lambda idx: (game.pp[side][slot][idx], idx))
                    game.change_pp(side, 3, slots=[min_slot])
                elif cur_foe_status_pp >= prev_foe_status_pp:
                    foe_last = game.info(foe_side)[1]['local'].get('last')
                    if foe_last is not None:
                        del_amt = 3 if loc.get('qiangu_fail_bonus') else 2
                        game.change_pp(foe_side, -del_amt, slots=[foe_last])

    def on_check_certain(self, cast, certain):
        if cast.key == 2591 and cast.u.hp < cast.v.hp:
            return True
        if cast.key == 2592 and cast.g.common_field() != '陨石':
            return True
        return certain

    def on_attack_power(self, cast, hit_power):
        if cast.p.awake and not cast.follow and cast.s.category != '变化':
            foe_prev = cast.r.get('last')
            if foe_prev is None:
                foe_prev = cast.r.get('previous_cast')
            if foe_prev is not None and cast.q.skills[foe_prev].category == '变化':
                hit_power += cast.q.resist * 12 // 100
        return hit_power

    def on_attack_params(self, cast):
        params = {}
        if cast.s.category != '变化':
            if cast.l.pop('mobi_next_power', False):
                params['neutral_attack'] = True
                cast.l['_mobi_apply_md'] = True
            if cast.l.pop('jiyu_next_crit', False):
                cast.out['force_crit'] = True
        if cast.key == 2593:
            params['power_output_cap'] = cast.p.magic * 40 // 100
        return params

    def on_cast_before_script(self, cast, hit):
        if cast.p.awake and not cast.follow and cast.s.category != '变化':
            foe_prev = cast.r.get('last')
            if foe_prev is None:
                foe_prev = cast.r.get('previous_cast')
            if foe_prev is not None and cast.q.skills[foe_prev].category == '变化':
                cast.extend_sustain('immune', 1)

    def on_before_power_hit(self, cast):
        if cast.l.pop('_mobi_apply_md', False):
            cur_md = cast.v.stages.get('魔防', 0)
            if is_negative_immune(cast.v, cast.r, cast.turn):
                cur_ma = cast.u.stages.get('魔攻', 0)
                if cur_ma != 1:
                    cast.u.change('魔攻', 1 - cur_ma, force=True)
                for idx, s in enumerate(cast.p.skills):
                    if s.sid == 2592:
                        cast.restore(1, slots=[idx])
            elif cur_md != -2:
                cast.v.change('魔防', -2 - cur_md, force=False)

    def on_skill(self, c, sid):
        if sid == 2590:
            cleanse(c.u)
            opp = 1 - c.i
            foe_pet, _ = c.g.info(opp)
            pow_cnt = sum(1 for s in c.p.skills if s.category != '变化') + sum(1 for s in foe_pet.skills if s.category != '变化')
            c.heal(100 * pow_cnt)
            ok = c.field('陨石', 5)
            dur = 5 if ok else 6
            c.extend_sustain('immune', dur)
            c.sustain('qiangu_active', dur)
            c.l['qiangu_fail_bonus'] = not ok
            c.l['qiangu_cast_turn'] = c.turn
            c.l['qiangu_prev_status_pp'] = sum(c.own[idx] for idx, s in enumerate(c.p.skills) if s.category == '变化')
            foe_slot = c.g.battle.teams[opp].active
            c.l['qiangu_prev_foe_status_pp'] = sum(c.g.pp[opp][foe_slot][idx] for idx, s in enumerate(foe_pet.skills) if s.category == '变化')
            c.l['qiangu_prev_foe_pid'] = foe_pet.pid
        elif sid == 2591:
            dmg = 80
            grass_cnt = sum(1 for idx in range(len(c.a.members)) if idx != c.a.active and '草' in c.g.spec[c.i][idx].types)
            c.field('芬芳', max(2, grass_cnt))
            r1 = c.g.apply_status(c.j, '睡眠', source=c.i)
            c.log('睡眠', result=r1)
            r2 = c.g.apply_status(c.j, '束缚', source=c.i)
            c.log('束缚', result=r2)
            if r1 != '免疫' and r2 != '免疫' and c.v.hp > 0:
                c.strike(999)
            else:
                had_atk = any(c.v.stages.get(k, 0) != 0 for k in ('攻击', '魔攻'))
                if had_atk:
                    for k in ('攻击', '魔攻'):
                        if c.v.stages.get(k, 0) != 0:
                            c.v.change(k, mode='reset', force=True, bypass_lock=True)
                else:
                    c.delete(1)
                    c.restore(1, exclude=c.k)
            reset_cnt = 0
            for k in list(c.u.stages):
                if not (k == '魔攻' and c.u.stages[k] > 0):
                    c.u.change(k, mode='reset', force=True, bypass_lock=True)
                    reset_cnt += 1
            ticks_cnt = len(c.u.ticks)
            if ticks_cnt > 0:
                cleanse(c.u)
            if reset_cnt > 0:
                c.u.change('闪避', -1, force=True, bypass_lock=True)
                c.delete(1)
            if ticks_cnt > 0:
                c.u.change('速度', -1, force=True, bypass_lock=True)
                c.restore(1, exclude=c.k)
            if reset_cnt > 0 or ticks_cnt > 0:
                for k in ('攻击', '魔攻', '防御', '魔防', '速度', '命中', '闪避'):
                    c.a.lock_stage(k, duration=3, source=f'{c.i}/{c.a.active}/2591')
                dmg += 60 * (reset_cnt + ticks_cnt)
            if c.v.hp > 0:
                c.strike(dmg)
            c.heal(dmg)
        elif sid == 2592:
            c.power += min(95, abs(c.q.defense - c.q.resist) * 20 // 100)
            if c.last is not None:
                c.delete(2, slots=[c.last])
            if c.g.common_field() != '陨石' and c.v.hp > 0:
                dmg = max(0, c.v.hp * 35 // 100 - abs(c.q.defense - c.q.resist) * 70 // 100)
                if dmg > 0:
                    c.strike(dmg)
            c.l['mobi_next_power'] = True
        elif sid == 2593:
            if c.first:
                c.r['reverse'] = max(c.r.get('reverse', -1), c.turn)
            else:
                for idx in c.a.bench():
                    c.a.members[idx].heal(150)
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 2593:
            red = c.out.get('power_cap_reduced', 0)
            if red > 0:
                if red * 100 > c.p.magic * 15:
                    c.delete(2)
                    c.l['jiyu_next_crit'] = True
                else:
                    c.u.change('闪避', -1, force=False)
                    c.splash(60 + red)
                    c.heal(60 + red)
            if Fraction(c.out.get('relation', '1')) < 1 and c.v.hp > 0:
                if c.g.selected[c.j] is not None:
                    c.delete(3, slots=[c.g.selected[c.j]])
                c.l['later'] = max(c.turn, c.l.get('later', -1))
