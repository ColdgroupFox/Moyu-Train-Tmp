"""煌明火王插件（血脉：墟）。"""
from math import ceil
import rules215 as fx
from extensions214 import adjust_board, clear_board
from pets.base import PetPlugin, cleanse, reset, is_negative_immune


class HuangmingPlugin(PetPlugin):
    name = '煌明火王'
    default_skills = (2672, 2674, 2675, 2673)
    skill_pool = (2672, 2674, 2675, 2673, 2690, 1102)
    self_target_skills = frozenset({2672})
    protected_skills = frozenset({2690})
    independent_skills = {2675: ('效果',), 2690: ('效果',)}
    skill_base_accuracy = {1102: 120}
    crest = (
        '#ff6b2b',
        '#8c180c',
        'M24 4c3 8 10 12 10 21a10 10 0 0 1-20 0c0-5 2-9 5-12 0 4 2 6 4 7-1-5 0-10 1-16Z',
    )
    skill_tips = {
        '覆云摇岳': '净化回 60%，6 回合免控召暴晒，每回合净负并按负面项数降敌回血 20%~50%。',
        '庸惟虚灭': '缩短天气环境（先手 3/后手 2）；有场删本回合 PP 打多段固伤，无场删全技 2 PP 追固伤并 4 回合非火系双损；无盾按敌先手获盾。必中。',
        '折锐摧矜': '删全技 1 PP，按负面增威净负+1 魔攻；烧伤（原恐惧追 999 固伤，被免-1 物攻）；虚弱敌并可换下延续；先手追固伤全队回血，后手回其他 1 PP。墟<=6 必中，miss 仍生效。',
        '气焰凌天': '全局首次强消正面；恐惧（被免非强消且离场清正强）；打魔防固伤；未带天照时删全技 1 回其他 1、回血并按火系队友增威。必中。',
        '煌明天照': 'PP 视火光免删；回血烧伤（被免 4 回合威力提升 15% 损血）；删 PP 打盾伤；无盾获盾/有盾回 PP；双方非神系中性；清空火光烧伤成功补 1 层。miss 仍生效。',
        '焚天强袭': '非强制重置敌正面（命中与闪避除外）并删全技 2 PP。基础命中 >100%。',
    }

    @staticmethod
    def _add_xuzhiqi(mem, delta):
        mem['xuzhiqi'] = min(10, max(0, mem.get('xuzhiqi', 0) + delta))

    def on_enter(self, game, side, old, turn):
        pet, mem = game.info(side)
        if old is None:
            mem['xuzhiqi'] = 6
            mem['xu_splash_gain'] = 0
        xq = mem.get('xuzhiqi', 0)
        if xq > 0:
            front = game.battle.teams[side].front
            amt = min(200, (front.maximum - front.hp) * 10 * xq // 100)
            if amt > 0:
                front.give_shield(amt, stack=True)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        if pet.awake:
            mem['xuzhiqi'] = 0
            mem['xu_splash_gain'] = 0
        foe_loc = game.info(1 - side)[1].get('local', {})
        if foe_loc.get('tianzhao_neutral_until', -1) >= game.turn:
            foe_loc.pop('tianzhao_neutral_until', None)
        own_loc = mem.get('local', {})
        if own_loc.get('tianzhao_neutral_until', -1) >= game.turn:
            own_loc.pop('tianzhao_neutral_until', None)
        if own_loc.get('zherui_weak_timer', -1) >= game.turn:
            target = own_loc.get('zherui_weak_target')
            if target is not None:
                fs, fslot = target
                ft = game.battle.teams[fs]
                if ft.active == fslot:
                    zw = game.memory[fs][fslot].get('local', {}).get('zherui_weak')
                    if zw and zw[1] >= game.turn:
                        zw[1] = 999999

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        loc = owner_mem.get('local', {})
        loc.pop('tianzhao_neutral_until', None)
        loc.get('durations', {}).pop('tianzhao_neutral_until', None)

    def on_round_end_team(self, game, side, old):
        t = game.battle.teams[side]
        for idx, (pet, mem) in enumerate(zip(game.spec[side], game.memory[side])):
            if idx != t.active and t.members[idx].hp > 0 and pet.name == self.name and pet.awake:
                self._add_xuzhiqi(mem, 1)

    def on_bench_splash(self, game, side, slot, pet, mem, loss):
        if pet.awake and mem.get('xu_splash_gain', 0) < 4:
            mem['xu_splash_gain'] = mem.get('xu_splash_gain', 0) + 1
            self._add_xuzhiqi(mem, 1)

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem['local']
        if loc.get('fuyun', -1) >= game.turn:
            front = game.battle.teams[side].front
            neg_cnt = sum(1 for v in front.stages.values() if v < 0)
            loc['fuyun_foe_down'] = min(50, 20 + 10 * neg_cnt)
            front.cleanse_down(force=True)

    def is_immune(self, game, side, pet, mem, status):
        return pet.awake and mem.get('xuzhiqi', 0) > 0

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if target_side == 1 - owner_side:
            loc = mem.get('local', {})
            if loc.get('fuyun', -1) >= game.turn and loc.get('fuyun_foe_down', 0) > 0:
                return 0, loc['fuyun_foe_down'], False
        return 0, 0, False

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if defender.awake and mem.get('xuzhiqi', 0) > 0:
            new_cap = max(110, game.battle.teams[side].front.hp * 25 // 100)
            cap = new_cap if cap is None else min(cap, new_cap)
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        if not defender.awake:
            return
        loc = mem['local']
        if result.get('shield_broken') and result.get('enemy'):
            foe_side = 1 - side
            foe_t = game.battle.teams[foe_side]
            foe_pet, foe_mem = game.info(foe_side)
            foe_last = foe_mem.get('local', {}).get('last')
            if foe_last is not None:
                pp_max = foe_pet.skills[foe_last].pp
            else:
                ac = getattr(game, '_active_cast', None)
                pp_max = ac.s.pp if (ac is not None and ac.i == foe_side) else 10
            amt = min(80, 8 * pp_max)
            if amt > 0:
                if foe_t.front.hp > 0:
                    from segments import segment
                    segment(game, foe_side, amt, source=side, skill_element='火', enemy_skill=False)
                bench = foe_t.bench()
                if bench:
                    tgt = max(bench, key=lambda idx: (foe_t.members[idx].hp, -idx))
                    foe_t.members[tgt].lose(min(max(0, foe_t.members[tgt].hp - 1), amt))
        if result.get('capped') and result.get('cap_source') == '专属' and mem.get('xuzhiqi', 0) > 0 and loc.get('xu_cap_turn') != game.turn:
            loc['xu_cap_turn'] = game.turn
            mem['xuzhiqi'] = max(0, mem['xuzhiqi'] - 2)
            if mem['xuzhiqi'] > 0 and game.battle.teams[side].front.hp > 0:
                game.heal(side, mem['xuzhiqi'], source='真实回血')

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'zherui_weak_timer':
            target = mem['local'].pop('zherui_weak_target', None)
            if target is not None:
                fs, fslot = target
                ft = game.battle.teams[fs]
                if ft.active == fslot:
                    game.memory[fs][fslot].get('local', {}).pop('zherui_weak', None)

    def on_attack_params(self, cast):
        params = {}
        gods = ('神火', '神水', '神草')
        if (cast.l.get('tianzhao_neutral_until', -1) >= cast.turn or cast.r.get('tianzhao_neutral_until', -1) >= cast.turn) and cast.s.element not in gods:
            params['neutral_attack'] = True
        if cast.l.get('tianzhao_dmg_until', -1) >= cast.turn:
            bonus = (cast.u.maximum - cast.u.hp) * 15 // 100
            if bonus > 0:
                params['power_flat_bonus'] = bonus
        return params

    def on_defend_params(self, cast):
        gods = ('神火', '神水', '神草')
        if cast.r.get('tianzhao_neutral_until', -1) >= cast.turn and cast.s.element not in gods:
            return {'neutral_attack': True}
        return {}

    def on_check_certain(self, cast, certain):
        if cast.key == 2675 and cast.m.get('xuzhiqi', 0) <= 6:
            return True
        return certain

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.s.category != '变化' and cast.l.get('qiyan_buff_until', -1) >= cast.turn:
            fa = cast.l.get('qiyan_fire_allies', 0)
            foe_stages = cast.b.teams[1 - cast.i].front.stages
            abs_sum = sum(abs(v) for v in cast.u.stages.values()) + sum(abs(v) for v in foe_stages.values())
            cast.power += 15 + 5 * fa + 5 * abs_sum

    def skill_2672(self, c):
        neg_cnt = sum(1 for v in c.u.stages.values() if v < 0)
        c.l['fuyun_foe_down'] = min(50, 20 + 10 * neg_cnt)
        cleanse(c.u)
        c.heal(c.u.maximum * 60 // 100)
        c.extend_sustain('immune', 6)
        c.field('暴晒', 6, True)
        c.sustain('fuyun', 6)

    def skill_2674(self, c):
        step = 3 if c.first else 2
        if c.g.common_field():
            adjust_board(c.g, '全部', -step)
        cf = c.g.common_field()
        if cf:
            r = max(c.g.fields.weather.rounds if c.g.fields.weather.active else 0,
                    c.g.fields.environment.rounds if c.g.fields.environment.active else 0)
            if c.i != c.j:
                if c.g.selected[c.j] is not None:
                    c.delete(min(4, 2 + r * 4 // 10), [c.g.selected[c.j]])
                neg_sum = sum(-v for v in c.u.stages.values() if v < 0)
                pct = min(12, 8 + 2 * neg_sum)
                amt = c.v.maximum * pct // 100
                for _ in range(min(2, r)):
                    if c.v.hp > 0:
                        c.strike(amt)
        else:
            if c.i != c.j:
                c.delete(2)
                if c.v.hp > 0:
                    c.strike(min(110, (c.v.maximum - c.v.hp) * 20 // 100))
            c.sustain('yongwei_nonfire_until', 4)
        if not c.first and c.u.stages.get('攻击', 0) > -2:
            c.u.change('攻击', -1)
        opp = 1 - c.i
        foe_pet, foe_mem = c.g.info(opp)
        foe_last = foe_mem['local'].get('last')
        if c.u.shield == 0 and foe_last is not None:
            c.u.give_shield(10 * foe_pet.skills[foe_last].priority, stack=True)

    def skill_2675(self, c):
        if c.i != c.j:
            c.delete(1)
        neg_sum = sum(-v for v in c.u.stages.values() if v < 0)
        if neg_sum > 0:
            c.power += 15 * (1 + neg_sum)
            c.u.cleanse_down(force=True)
        if c.u.stages.get('魔攻', 0) < 3:
            c.u.change('魔攻', 1)
        if c.i != c.j:
            was_fear = '恐惧' in c.v.ticks
            res = c.g.apply_status(c.j, '烧伤', source=c.i)
            c.log('烧伤', result=res)
            if res in ('已记录', '已刷新'):
                if was_fear and c.v.hp > 0:
                    c.strike(999)
            else:
                c.u.change('攻击', -1)
            pct = min(40, 5 * c.m.get('xuzhiqi', 0))
            if pct > 0:
                c.r['zherui_weak'] = [pct, c.turn + 1]
                c.sustain('zherui_weak_timer', 1)
                c.l['zherui_weak_target'] = [c.j, c.d.active]
        if c.first:
            c.l['_zherui_first_after'] = True
        else:
            c.restore(1, exclude=c.k)

    def skill_2673(self, c):
        if c.i != c.j:
            has_pos = any(v > 0 for v in c.v.stages.values())
            foe_imm_down = is_negative_immune(c.v, c.r, c.turn)
            if not c.m.get('qiyan_first_reset') and has_pos and foe_imm_down:
                c.m['qiyan_first_reset'] = True
                reset(c.v, True)
            res = c.g.apply_status(c.j, '恐惧', source=c.i)
            c.log('恐惧', result=res)
            if res == '免疫':
                reset(c.v, False)
                if any(v > 0 for v in c.v.stages.values()) and foe_imm_down:
                    c.r['lose_pos_on_exit'] = True
            if c.v.hp > 0:
                base_md = fx.stat(c.v, c.q, '魔防')
                pos_md = max(0, c.v.stages.get('魔防', 0))
                c.strike(base_md * 20 // 100 + 10 * pos_md)
        if not any(s.sid == 2690 for s in c.p.skills):
            if c.i != c.j:
                c.delete(1)
            c.restore(1, exclude=c.k)
            fire_allies = sum(1 for idx in c.a.bench() if '火' in c.g.spec[c.i][idx].types)
            c.heal(min(100, 60 + 20 * fire_allies))
            rounds = min(5, 3 + fire_allies)
            c.l['qiyan_fire_allies'] = fire_allies
            c.sustain('qiyan_buff_until', rounds)

    def skill_2690(self, c):
        hg = max(0, c.l.get('last_pay_before', c.own[c.k] + 1) - int(bool(c.l.get('last_pay_extra'))))
        pct = max(0, 31 - c.m.get('xuzhiqi', 0))
        c.heal(c.u.maximum * pct // 100)
        res = ''
        if c.i != c.j:
            res = c.g.apply_status(c.j, '烧伤', source=c.i)
            c.log('烧伤', result=res)
            if res not in ('已记录', '已刷新'):
                c.sustain('tianzhao_dmg_until', 4)
            if c.g.selected[c.j] is not None:
                c.delete(min(3, 1 + hg), [c.g.selected[c.j]])
            if c.v.hp > 0:
                c.strike(min(100, 50 + c.u.shield * 30 // 100))
        if c.u.shield == 0:
            if hg > 0:
                c.u.give_shield(min(150, 50 * hg), stack=True)
        elif hg // 2 > 0 and any(v > 0 for idx, v in enumerate(c.own) if idx != c.k):
            c.restore(hg // 2, exclude=c.k)
        if hg > 0:
            dur = ceil(hg * 0.7)
            c.heal(dur)
            c.sustain('tianzhao_neutral_until', dur)
        c.g.change_pp(c.i, -c.own[c.k], slots=[c.k], allow_protected=True)
        if res in ('已记录', '已刷新'):
            c.g.change_pp(c.i, 1, slots=[c.k], allow_protected=True)

    def skill_1102(self, c):
        if c.i != c.j:
            for k in list(c.v.stages):
                if k not in ('命中', '闪避') and c.v.stages[k] > 0:
                    c.v.change(k, mode='reset', force=False)
            c.delete(2)

    def on_cast_after(self, c):
        if c.key == 2675 and c.l.pop('_zherui_first_after', False) and c.i != c.j and c.v.hp > 0:
            amt = min(80, (c.v.maximum - c.v.hp) * 20 // 100)
            if amt > 0:
                c.strike(amt)
                if c.u.hp > 0:
                    c.heal(amt)
                for idx in c.a.bench():
                    c.a.members[idx].heal(amt)

    def on_cast_passive(self, c):
        if c.u.hp > 0 and c.s.category != '变化' and not (c.out.get('effective') and c.output > 0):
            slots_2690 = [idx for idx, s in enumerate(c.p.skills) if s.sid == 2690]
            if slots_2690 and c.own[slots_2690[0]] < c.p.skills[slots_2690[0]].pp:
                c.g.change_pp(c.i, 1, slots=slots_2690, allow_protected=True)

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('xuzhiqi'):
            out.append('墟之气 ' + str(mem['xuzhiqi']))
        pet = game.spec[side][slot]
        idx = next((i for i, s in enumerate(pet.skills) if s.sid == 2690), None)
        if idx is not None and game.pp[side][slot][idx] > 0:
            out.append('火光 ' + str(game.pp[side][slot][idx]))
        return out
