"""雪莉再生机插件（血脉：陨石亲和）。"""
from dataclasses import replace
from math import ceil
import damage_core
import rules215 as fx
from phases import restart_follow
from timing import pressure_cast
from pets.base import PetPlugin, cleanse, reset, reset_all


class ShellyPlugin(PetPlugin):
    name = '雪莉再生机'
    default_skills = (2622, 2623, 2624, 2625)
    skill_pool = (2622, 2623, 2624, 2625, 1284, 962, 500)
    self_target_skills = frozenset({2622, 1284, 500})
    independent_skills = {2623: ('效果',), 2625: ('效果',)}
    innate_immunities = frozenset({'睡眠', '冰冻', '恐惧', '麻醉', '迷惑', '混乱', '束缚'})
    crest = (
        '#9fd8ff',
        '#3a618c',
        'M24 4l12 10 4 18-16 12-16-12 4-18Zm0 10a8 8 0 1 0 0 16 8 8 0 0 0 0-16Z',
    )
    skill_tips = {
        'A101再生': '清空陨石结晶进入暴走并免控免负，回其他技 PP、回血、降固伤、威力+25%并召铁壁（失败回 1 结晶），清除护盾。',
        '吹星落雨': '净负魔攻+1 魔攻删敌 PP；节能挂 4 回合双损；暴走强置 1 魔攻追固伤；狂暴波及并全队回血或回 100 血再删 PP。',
        '金玉之锻': '连发 2 回合；首回合打魔攻固伤强置全强化锁魔攻，次回合重获魔攻打固伤；节能回血、暴走加攻、狂暴删 PP。必中。',
        '翳月沉雾': '敌睡/冰/恐则 999 固伤回全技 2 PP；重置敌正面；节能+1 魔攻束缚（被免虚弱敌 40% 换下延续）；暴走诅咒（失败固伤回血降敌疗）；狂暴恐惧（被免删 3 PP）。',
    }

    @staticmethod
    def _slot_2622(pet):
        return next((idx for idx, s in enumerate(getattr(pet, 'skills', ())) if s.sid == 2622), None)

    def _crystal(self, game, side, slot, pet):
        idx = self._slot_2622(pet)
        return game.pp[side][slot][idx] if idx is not None else 0

    @staticmethod
    def _is_overdrive(loc, turn):
        return loc.get('shelly_overdrive', -1) >= turn

    def on_enter_always(self, game, side, old, turn):
        pet, mem = game.info(side)
        loc = mem['local']
        loc['shelly_first_use'] = True
        idx = self._slot_2622(pet)
        loc['prev_other_pp'] = sum(v for i, v in enumerate(game.pp[side][game.battle.teams[side].active]) if i != idx)

    def on_enter(self, game, side, old, turn):
        pet, mem = game.info(side)
        if not pet.awake:
            return
        front = game.battle.teams[side].front
        cr = self._crystal(game, side, game.battle.teams[side].active, pet)
        sh = max(0, front.maximum * max(0, 60 - 10 * cr) // 100 - front.hp)
        if sh > 0:
            front.give_shield(sh, stack=True)

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem['local']
        idx = self._slot_2622(pet)
        cur = sum(v for i, v in enumerate(game.pp[side][game.battle.teams[side].active]) if i != idx)
        prev = loc.get('prev_other_pp', cur)
        loc['shelly_pp_loss'] = max(0, prev - cur)
        loc['prev_other_pp'] = cur

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'yiyue_weak_timer':
            target = mem['local'].pop('yiyue_weak_target', None)
            if target is not None:
                fs, fslot = target
                ft = game.battle.teams[fs]
                if ft.active == fslot:
                    game.memory[fs][fslot].get('local', {}).pop('yiyue_weak', None)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        loc = mem.get('local', {})
        if loc.get('yiyue_weak_timer', -1) >= game.turn:
            target = loc.get('yiyue_weak_target')
            if target is not None:
                fs, fslot = target
                ft = game.battle.teams[fs]
                if ft.active == fslot:
                    yw = game.memory[fs][fslot].get('local', {}).get('yiyue_weak')
                    if yw and yw[1] >= game.turn:
                        yw[1] = 999999

    def on_defend_scale(self, cast):
        if cast.q.awake:
            cr = self._crystal(cast.g, cast.j, cast.d.active, cast.q)
            red = min(100, 20 + 15 * cr)
            cast.scale = cast.scale * (100 - red) // 100

    def on_attack_scale(self, cast):
        if cast.l.get('shelly_atk_up', -1) >= cast.turn:
            cast.scale = cast.scale * 125 // 100

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem['local']
        if loc.get('shelly_fixed_until', -1) >= game.turn and fixed > 0:
            dr = loc.get('shelly_fixed_dr', 30)
            fixed = max(0, fixed * (100 - dr) // 100)
        return main, fixed, cap

    def on_check_certain(self, cast, certain):
        cr = self._crystal(cast.g, cast.i, cast.a.active, cast.p)
        if cast.key == 2623 and (self._is_overdrive(cast.l, cast.turn) or cr == 0):
            return True
        if cast.key == 2625 and cr == 0:
            return True
        return certain

    def skill_2622(self, c):
        cleared = max(0, c.own[c.k] + c.l.get('last_pay_spent', 1) - int(bool(c.l.get('last_pay_extra'))))
        if c.own[c.k] > 0:
            c.g.change_pp(c.i, -c.own[c.k], slots=[c.k])
        dur = 2 + cleared
        c.sustain('shelly_overdrive', dur)
        c.extend_sustain('immune', dur)
        c.extend_sustain('negative', dur)
        c.u.immune_down = True
        cleanse(c.u)
        c.heal(c.u.maximum * (20 + 20 * cleared) // 100)
        if cleared > 0:
            c.restore(cleared, exclude=c.k)
        c.l['shelly_fixed_dr'] = min(100, 30 + 20 * cleared)
        c.sustain('shelly_fixed_until', dur)
        c.sustain('shelly_atk_up', dur)
        if not c.field('铁壁', 6):
            c.restore(1, slots=[c.k])
        if c.p.awake:
            c.u.shield = 0

    def skill_2623(self, c):
        hit = c.out['check']['hit']
        cr = self._crystal(c.g, c.i, c.a.active, c.p)
        overdrive = self._is_overdrive(c.l, c.turn)
        berserk = cr == 0
        if c.u.stages.get('魔攻', 0) < 0:
            c.u.change('魔攻', mode='reset', force=True)
        c.u.change('魔攻', 1)
        if c.i != c.j:
            c.delete(max(1, cr))
            if not overdrive and hit:
                peers = [c.g.info(x)[1]['local'] for x in (0, 1)]
                pressure_cast(c.l, c.k, [c.j, c.d.active], c.turn, 4, 3, '', False, peers=peers)
        extra_dmg = 0
        if overdrive and c.u.stages.get('魔攻', 0) > 1:
            drop = c.u.stages['魔攻'] - 1
            row = c.u.change('魔攻', -drop, force=True, bypass_lock=True)
            actual_drop = max(0, row['old'] - row['new'])
            if actual_drop > 0 and c.i != c.j and c.v.hp > 0:
                off = fx.ability(c.u, c.p, '魔攻')
                dfn = fx.ability(c.v, c.q, '魔防')
                tmp_s = replace(c.s, element='普通', magic=True, fixed_formula=False)
                roll = c.g.rng.randint(80, 100)
                trace = damage_core.formula(tmp_s, c.p.level, 55 * actual_drop, (off, dfn), 1, roll, False, 100)
                extra_dmg = trace['result']
                c.strike(extra_dmg)
        if berserk:
            if extra_dmg > 0:
                amt = min(200, extra_dmg)
                if c.i != c.j:
                    c.splash(amt)
                if c.u.hp > 0:
                    c.heal(amt)
                for idx in c.a.bench():
                    c.a.members[idx].heal(amt)
            else:
                if c.u.hp > 0:
                    c.heal(100)
                if c.i != c.j:
                    c.delete(1)

    def _decay_md(self, c, amt):
        opp = 1 - c.i
        foe_pet = c.g.info(opp)[0]
        foe_subj = c.b.teams[opp].front
        base_md = fx.stat(foe_subj, foe_pet, '魔防')
        if base_md > 480:
            amt = amt * 480 // base_md
        return amt

    def skill_2624(self, c):
        overdrive = self._is_overdrive(c.l, c.turn)
        cr = self._crystal(c.g, c.i, c.a.active, c.p)
        if not overdrive:
            c.heal(100)
        if not c.follow:
            restart_follow(c.l, c.k, 1)
            c.l['jinyu_first_overdrive'] = overdrive
            ma = abs(c.u.stages.get('魔攻', 0))
            eff_ma = fx.boosted(fx.stat(c.u, c.p, '魔攻'), ma)
            dmg = self._decay_md(c, eff_ma * 16 // 100 + c.g.rng.randint(12, 25))
            if c.i != c.j and c.v.hp > 0 and dmg > 0:
                c.strike(dmg)
            if overdrive:
                c.u.change('魔攻', 1)
            c.l['jinyu_reset_ma'] = abs(c.u.stages.get('魔攻', 0))
            c.l['jinyu_reset_other'] = sum(abs(v) for k, v in c.u.stages.items() if k != '魔攻')
            reset_all(c.u, force=True, bypass_lock=True)
            c.a.lock_stage('魔攻', duration=1 if c.first else 2, source='金玉之锻')
        else:
            gain = min(4, ceil(c.l.get('jinyu_reset_ma', 0) * 0.5 + c.l.get('jinyu_reset_other', 0)))
            actual_gain = 0
            own_jinyu_lock = c.a.stage_locks.get('魔攻', {}).get('source') == '金玉之锻'
            if gain > 0:
                row = c.u.change('魔攻', gain, bypass_lock=own_jinyu_lock)
                actual_gain = max(0, row['new'] - row['old'])
            if not c.l.get('jinyu_first_overdrive') and overdrive:
                c.u.change('魔攻', 1, bypass_lock=own_jinyu_lock)
            base_ma = fx.stat(c.u, c.p, '魔攻')
            dmg = self._decay_md(c, base_ma * 16 // 100 + c.g.rng.randint(12, 25) + 20 * actual_gain)
            if c.i != c.j and c.v.hp > 0 and dmg > 0:
                c.strike(dmg)
            if cr == 0 and c.i != c.j and c.last is not None:
                c.delete(min(4, 2 + actual_gain), [c.last])

    def skill_2625(self, c):
        hit = c.out['check']['hit']
        cr = self._crystal(c.g, c.i, c.a.active, c.p)
        overdrive = self._is_overdrive(c.l, c.turn)
        if c.i != c.j and any(st in c.v.ticks for st in ('睡眠', '冰冻', '恐惧')):
            c.power = 0
            if c.v.hp > 0:
                c.strike(999)
            c.restore(2)
        if c.i != c.j and c.v.hp > 0:
            reset(c.v, force=not c.g.fields.environment.active)
        if hit and c.i != c.j and c.v.hp > 0:
            if not overdrive:
                if c.u.stages.get('魔攻', 0) < 0:
                    c.u.change('魔攻', mode='reset', force=True)
                c.u.change('魔攻', 1)
                res = c.g.apply_status(c.j, '束缚', source=c.i)
                c.log('束缚', result=res)
                if res in ('已记录', '已刷新'):
                    c.l['_yiyue_atk_after'] = True
                elif res == '免疫':
                    until = c.turn + (2 if c.first else 3)
                    c.r['yiyue_weak'] = [40, until, c.i, c.a.active]
                    c.sustain('yiyue_weak_timer', 3)
                    c.l['yiyue_weak_target'] = [c.j, c.d.active]
            else:
                res = c.g.apply_status(c.j, '诅咒', source=c.i)
                c.log('诅咒', result=res)
                if res not in ('已记录', '已刷新'):
                    amt = c.v.maximum * 15 // 100
                    if amt > 0 and c.v.hp > 0:
                        c.strike(amt)
                        c.heal(amt)
                    until = c.turn + (2 if c.first else 3)
                    c.v.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 25, until - c.turn + 1)
        if cr == 0 and c.i != c.j and c.v.hp > 0:
            res = c.g.apply_status(c.j, '恐惧', source=c.i)
            c.log('恐惧', result=res)
            if res == '免疫' and c.last is not None:
                c.delete(3, [c.last])

    def on_cast_after(self, c):
        if c.key == 2625 and c.l.pop('_yiyue_atk_after', False):
            if (c.output > 0 or getattr(c, 'fixed_loss', 0) > 0) and c.u.hp > 0:
                c.u.change('魔攻', 1)

    def on_cast_passive(self, c):
        if not c.follow and c.u.hp > 0:
            first_use = c.l.pop('shelly_first_use', False)
            if c.key != 2622:
                idx = self._slot_2622(c.p)
                if idx is not None:
                    max_pp = c.p.skills[idx].pp
                    if first_use:
                        if c.own[idx] < max_pp:
                            c.g.change_pp(c.i, max_pp - c.own[idx], slots=[idx])
                    elif c.own[idx] == 0:
                        cur_other = sum(v for i, v in enumerate(c.own) if i != idx)
                        prev_other = c.l.get('prev_other_pp', cur_other)
                        pp_loss = max(c.l.get('shelly_pp_loss', 0), prev_other - cur_other)
                        add = 1 + int(pp_loss > 4)
                        c.g.change_pp(c.i, add, slots=[idx])

    def status_badges(self, game, side, slot, mem):
        out = []
        loc = mem.get('local', {})
        out.append('暴走' if self._is_overdrive(loc, game.turn) else '节能')
        cr = self._crystal(game, side, slot, game.spec[side][slot])
        if cr == 0:
            out.append('狂暴')
        else:
            out.append('结晶 ' + str(cr))
        return out
