"""战斗暴龙兽 (pet_id=3103) — 龙/火，单血脉：勇气 (49)。"""
from fractions import Fraction
from math import ceil
from pets.base import PetPlugin, cleanse, reset, reset_all
from phases import restart_follow
import damage_core


class WarGreymonPlugin(PetPlugin):
    name = '战斗暴龙兽'
    crest = ('龙', '火', '勇气')
    default_skills = (3037, 3038, 3039, 3040)
    skill_pool = default_skills + (3034, 3035, 3036)
    self_target_skills = frozenset({3037})
    repeat_skills = {3038: 2}

    skill_tips = {
        '勇气之盾': '净化回 50% 血并免疫本回合后手任意伤，5 回合免控免负并召龙阵；后续回合减伤（上限 100），若其余 PP 全为 0 则自损 30% 当前精力并回其他技 1 PP。',
        '龙兽克星': '连发 3 回合：龙阵回 50 血否则 1 回合+50 威力；首回合 3 回合免控并恐惧（免疫先手倒置敌回血、后手吸差值），重置自身强化并在下回合回 PP。必中。',
        '盖亚能量炮': '召暴晒 3 回合删全 1 PP（失败删 2 回其他 1）；威力后非强制重置敌正面（失败回血），叠余威（被抵抗+2，克制波及）并追固伤。miss 无效。',
        '战斗龙卷风': '净化并召龙阵 3 回合（成功闪避后手，失败-1 敌物防、半血以上强制）；威力后追固伤并令敌下回合增耗 1 PP。必中。',
        '三叉戟臂': '按（1+敌异常与负面项数，上限 3）连发：先手获 50 护盾，后手回 50 血。miss 无效。',
        '究极破坏炮': '混乱对手，被免疫则降敌 20% 回血 3 回合并重置正面（无正面则-1 双防），己血低于敌血时强制。miss 无效。',
        '巨角撞击': '威力前混乱并-1 物防，失败时若携带小型/超级火焰则对敌全体造成 60/90 威力火系魔法公式固伤。miss 无效。',
    }

    def on_segment_post(self, game, side, defender, mem, result):
        if not defender.awake:
            return
        front = game.battle.teams[side].front
        if 0 < front.hp and front.hp * 10 < front.maximum * 3:
            for st in ('攻击', '魔攻', '防御', '魔防'):
                cur = front.stages.get(st, 0)
                if cur < 1:
                    front.change(st, 1 - cur, force=True)

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem.get('local', {})
        if loc.get('courage_shield', -1) >= game.turn and loc.get('courage_cast_turn', -1) < game.turn:
            slot = game.battle.teams[side].active
            pps = game.pp[side][slot]
            shield_idx = next((idx for idx, s in enumerate(pet.skills) if s.sid == 3037), None)
            if shield_idx is not None and all(pps[idx] <= 0 for idx in range(len(pps)) if idx != shield_idx):
                front = game.battle.teams[side].front
                if front.hp > 1:
                    from segments import segment
                    segment(game, side, front.hp * 30 // 100, source=side)
                game.change_pp(side, 1, exclude=shield_idx)

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem.get('local', {})
        if loc.get('courage_shield', -1) >= game.turn:
            if loc.get('courage_cast_turn') == game.turn and getattr(game, 'first', None) == side:
                total = main + fixed
                if total > 0:
                    loc['courage_blocked_sum'] = loc.get('courage_blocked_sum', 0) + total
                return 0, 0, cap
        return main, fixed, cap

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if loc.get('courage_shield', -1) >= game.turn and loc.get('courage_cast_turn', -1) < game.turn:
            red = min(100, 50 + loc.get('courage_blocked_sum', 0) * 20 // 100)
            n = max(0, n - red)
        return n, cap

    def on_attack_power(self, cast, hit_power):
        if cast.l.get('dragon_slayer_pwr_until', -1) >= cast.turn:
            return hit_power + 50
        return hit_power

    def on_cast_before_script(self, cast, hit):
        if not cast.follow:
            pp_gain = cast.l.pop('dragon_slayer_next_pp', 0)
            if pp_gain > 0:
                cast.restore(pp_gain, slots=[cast.k])

    def on_skill(self, c, sid):
        if sid == 3037:
            cleanse(c.u)
            c.heal(c.u.maximum * 50 // 100)
            c.extend_sustain('immune', 5)
            c.extend_sustain('negative', 5)
            c.u.immune_down = True
            c.sustain('courage_shield', 5)
            c.l['courage_cast_turn'] = c.turn
            c.l['courage_blocked_sum'] = 0
            c.field('龙阵', 5)
        elif sid == 3038:
            if c.g.common_field() == '龙阵':
                c.heal(50)
            else:
                c.l['dragon_slayer_pwr_until'] = c.turn + 1
            if not c.follow:
                c.extend_sustain('immune', 3)
                res = c.g.apply_status(c.j, '恐惧', source=c.i)
                c.log('恐惧', result=res)
                if res == '免疫':
                    if c.first:
                        c.r['reverse'] = max(c.r.get('reverse', -1), c.turn)
                    elif c.u.hp < c.v.hp:
                        diff = min(200, c.v.hp - c.u.hp)
                        c.heal(diff)
                        c.strike(diff)
                before_cnt = len(c.u.stages)
                reset_all(c.u, force=False)
                if before_cnt > 0 and not c.u.stages:
                    c.l['dragon_slayer_next_pp'] = (before_cnt + 1) // 2
        elif sid == 3039:
            if c.field('暴晒', 3):
                c.delete(1)
            else:
                c.delete(2)
                c.restore(1, exclude=c.k)
        elif sid == 3040:
            cleanse(c.u)
            if c.field('龙阵', 3):
                c.l['later'] = max(c.turn, c.l.get('later', -1))
            else:
                c.v.change('防御', -1, force=(c.v.hp * 2 > c.v.maximum))
        elif sid == 3034:
            if not c.follow:
                extra = min(2, len(c.v.ticks) + sum(1 for v in c.v.stages.values() if v < 0))
                if extra > 0:
                    restart_follow(c.l, c.k, extra)
            if c.first:
                c.u.shield = 50
            else:
                c.heal(50)
        elif sid == 3035:
            res = c.g.apply_status(c.j, '混乱', source=c.i)
            c.log('混乱', result=res)
            if res == '免疫':
                c.v.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 20, 3)
                force = c.u.hp < c.v.hp
                if any(v > 0 for v in c.v.stages.values()):
                    reset(c.v, force=force)
                else:
                    c.v.change('防御', -1, force=force)
                    c.v.change('魔防', -1, force=force)
        elif sid == 3036:
            res = c.g.apply_status(c.j, '混乱', source=c.i)
            c.log('混乱', result=res)
            ch = c.v.change('防御', -1, force=False)
            if res == '免疫' or ch['new'] == ch['old']:
                skill_names = {s.name for s in c.p.skills}
                pwr = 90 if '超级火焰' in skill_names else (60 if '小型火焰' in skill_names else 0)
                if pwr > 0 and c.v.hp > 0:
                    from dataclasses import replace as _dc_replace
                    fire_sk = _dc_replace(c.s, element='火', magic=True)
                    from affinity import calculate as calc_aff
                    mult = calc_aff('火', c.v.types).multiplier
                    stats = damage_core.inputs(fire_sk, c.p, c.q, c.u, c.v, use_magic=True)
                    dmg = damage_core.formula(fire_sk, c.p.level, pwr, stats, mult, 100)['result']
                    c.strike(dmg)
                    c.splash(dmg)
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 3039 and c.v.hp > 0:
            had_pos = any(v > 0 for v in c.v.stages.values())
            reset(c.v, force=False)
            if had_pos and any(v > 0 for v in c.v.stages.values()):
                c.heal(c.u.maximum * 10 // 100 + c.output * 15 // 100)
            c.m['gaia_stacks'] = c.m.get('gaia_stacks', 0) + 1
            rel = Fraction(c.out.get('relation', '1'))
            if rel < 1:
                c.m['gaia_stacks'] += 1
            elif rel > 1 and c.output > 0:
                c.splash(min(100, c.output * 30 // 100))
            stacks = c.m['gaia_stacks']
            dmg = min(c.v.maximum * 20 // 100, 50 + c.v.maximum * 2 * stacks // 100)
            c.strike(dmg)
        elif c.key == 3040 and c.v.hp > 0:
            c.strike(min(150, 40 + (c.v.maximum - c.v.hp) * 20 // 100))
            from timing import pressure_cast
            peers = [c.g.info(x)[1]['local'] for x in (0, 1)]
            pressure_cast(c.l, c.k, [c.j, c.d.active], c.turn, 1, 3, '', False, peers=peers)

    def status_badges(self, game, side, slot, mem):
        gs = mem.get('gaia_stacks', 0)
        return [f'余威 {gs}'] if gs > 0 else []
