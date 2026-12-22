"""混沌石王插件（无血脉）。"""
import rules215 as fx
from phases import restart_follow
from segments import segment
from pets.base import PetPlugin, cleanse, cleanse_status, positive, reset


class ChaosStonePlugin(PetPlugin):
    name = '混沌石王'
    talent_override = ('无血脉', 0)
    default_skills = (1838, 1839, 1840, 1842)
    skill_pool = (1838, 1839, 1840, 1842, 1841, 1725)
    supplemental_skills = frozenset({1725})
    self_target_skills = frozenset({1838, 1839})
    protected_skills = frozenset({1838, 1839})
    independent_skills = {1840: ('效果',)}
    crest = (
        '#b89c78',
        '#4f4030',
        'M24 5 39 15 35 37 24 43 13 37 9 15Zm0 8-7 6 7 15 7-15Z',
    )
    skill_tips = {
        '磐岩坚壁': '终止裂石摧坚；净化后速度>-3 非强制置-3，回 30% 血，召陨石 6 回合免控 5 回合且受任伤<=150；首回合裂石空 PP 回 1 PP，否则刷满护盾 2 回合后清除（每次在场限 1 次）。',
        '裂石摧坚': '终止磐岩坚壁；净异常倒置负面后速度<3 置 3，回 1/3 血，免控免负 5 回合，威伤+30% 且破云/孤壑先手+2；首回合磐岩空 PP 回 1 PP，否则 2 回合反伤 100% 威力伤。',
        '金石鸣音': '连发 3 回合，首回合恐惧；防御删全技 1 全队回血、攻击按正强增威；有碎岩删全技 1，无碎岩非强制-1 防（失败或 miss 下次必中+20 威，不可连续）。',
        '孤壑分疆': '按双方速度差绝对值*50%+40 打固伤（慢于敌追 60）；挂碎岩 3 回合（非石系额外耗 1 PP，随敌换下清除）；防御强置敌正强并删 PP（上限 3），攻击按正负强绝对值追固伤。必中。',
        '破云穿空': '防御-1 速；先手+1 攻，后手追 50% 已损固伤回全技 1 PP；陨石天气对敌最高血场下宠等额波及，否则删敌最近技 2 PP。必中。',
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
    def _is_attack_stance(loc, turn):
        return loc.get('lieshi', -1) >= turn

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid in (1841, 1842) and self._is_attack_stance(mem.get('local', {}), game.turn):
            return 2
        return 0

    def on_attack_scale(self, cast):
        if self._is_attack_stance(cast.l, cast.turn):
            cast.scale = cast.scale * 130 // 100

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if mem.get('local', {}).get('panyan', -1) >= game.turn:
            cap = 150 if cap is None else min(cap, 150)
        return n, cap

    def on_power_hit_reflect(self, cast, n, result):
        if cast.r.get('lieshi_reflect', -1) >= cast.turn and cast.i != cast.j:
            po = result.get('power_output', 0)
            if po > 0 and cast.u.hp > 0:
                loss = segment(cast.g, cast.i, n, source=cast.j, skill_element='石', enemy_skill=False)
                cast.log('裂石反伤', **loss)
                if loss.get('output'):
                    cast.g.recover(False, cast.i)

    def on_check_certain(self, cast, certain):
        if cast.key == 1840 and cast.l.get('jinshi_next_sure'):
            return True
        return certain

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'panyan_shield_clear':
            game.battle.teams[side].front.shield = 0
        elif key == 'suiyan_clear':
            tgt = mem.get('local', {}).pop('suiyan_target', None)
            if tgt is not None:
                fs, fslot = tgt
                ft = game.battle.teams[fs]
                if ft.active == fslot:
                    floc = game.memory[fs][fslot].get('local', {})
                    floc.pop('suiyan_mark', None)
                    floc['pressure'] = [row for row in floc.get('pressure', ()) if row != (2, '石')]

    def skill_1838(self, c):
        self._cancel_key(c.l, 'lieshi')
        self._cancel_key(c.l, 'lieshi_reflect')
        ls_slot = self._slot_of(c.p, 1839)
        self._cancel_from_slot(c.l, 'negative', ls_slot)
        self._cancel_from_slot(c.l, 'immune', ls_slot)
        if c.l.get('negative', -1) < c.turn:
            c.u.immune_down = False
        cleanse(c.u)
        spd = c.u.stages.get('速度', 0)
        if spd > -3:
            c.u.change('速度', -3 - spd, force=False)
        c.heal(c.u.maximum * 30 // 100)
        c.field('陨石', 6, True)
        c.extend_sustain('immune', 5)
        c.sustain('panyan', 5)
        if not c.follow:
            if ls_slot is not None and c.own[ls_slot] == 0:
                if any(v > 0 for v in c.own):
                    c.g.change_pp(c.i, 1, slots=[ls_slot], allow_protected=True)
            elif ls_slot is not None and c.own[ls_slot] > 0 and not c.l.get('panyan_shield_used'):
                c.l['panyan_shield_used'] = True
                c.u.shield = c.u.maximum
                c.sustain('panyan_shield_clear', 2)

    def skill_1839(self, c):
        self._cancel_key(c.l, 'panyan')
        self._cancel_key(c.l, 'panyan_shield_clear')
        py_slot = self._slot_of(c.p, 1838)
        self._cancel_from_slot(c.l, 'immune', py_slot)
        cleanse_status(c.u)
        for k, v in list(c.u.stages.items()):
            if v < 0:
                c.u.change(k, mode='invert', force=True)
        spd = c.u.stages.get('速度', 0)
        if spd < 3:
            c.u.change('速度', 3 - spd, force=True)
        c.heal(c.u.maximum // 3)
        c.extend_sustain('immune', 5)
        c.sustain('negative', 5)
        c.u.immune_down = True
        c.sustain('lieshi', 5)
        if not c.follow:
            if py_slot is not None and c.own[py_slot] == 0:
                if any(v > 0 for v in c.own):
                    c.g.change_pp(c.i, 1, slots=[py_slot], allow_protected=True)
            elif py_slot is not None and c.own[py_slot] > 0 and not c.l.get('lieshi_reflect_used'):
                c.l['lieshi_reflect_used'] = True
                c.sustain('lieshi_reflect', 2)

    def skill_1840(self, c):
        if not c.follow:
            restart_follow(c.l, c.k, 2)
        if c.l.pop('jinshi_next_sure', False):
            c.power += 20
        has_rock = bool(c.g.info(1 - c.i)[1]['local'].get('suiyan_mark'))
        if not c.out['check']['hit']:
            if not self._is_attack_stance(c.l, c.turn):
                neg_sum = sum(-v for v in c.u.stages.values() if v < 0)
                heal_amt = max(60, 30 * neg_sum)
                c.heal(heal_amt)
                for idx in c.a.bench():
                    c.a.members[idx].heal(heal_amt)
            if has_rock:
                if c.i != c.j:
                    c.delete(1)
                c.l.pop('jinshi_fail_last', None)
            else:
                if not c.l.get('jinshi_fail_last'):
                    c.l['jinshi_next_sure'] = True
                    c.l['jinshi_fail_last'] = True
                else:
                    c.l['jinshi_fail_last'] = False
            return
        if not c.follow and c.i != c.j:
            c.status('恐惧')
        if self._is_attack_stance(c.l, c.turn):
            pos_cnt = len(positive(c.u))
            c.power += 25 * pos_cnt
        else:
            if c.i != c.j:
                c.delete(1)
            neg_sum = sum(-v for v in c.u.stages.values() if v < 0)
            heal_amt = max(60, 30 * neg_sum)
            c.heal(heal_amt)
            for idx in c.a.bench():
                c.a.members[idx].heal(heal_amt)
        if has_rock:
            if c.i != c.j:
                c.delete(1)
            c.l.pop('jinshi_fail_last', None)
        elif c.i != c.j:
            row = c.v.change('防御', -1, force=False)
            if row['new'] == row['old']:
                if not c.l.get('jinshi_fail_last'):
                    c.l['jinshi_next_sure'] = True
                    c.l['jinshi_fail_last'] = True
                else:
                    c.l['jinshi_fail_last'] = False
            else:
                c.l['jinshi_fail_last'] = False

    def skill_1842(self, c):
        own_spd = fx.speed(c.u, c.p)
        foe_spd = fx.speed(c.v, c.q)
        if c.i != c.j and c.v.hp > 0:
            c.strike(abs(own_spd - foe_spd) * 50 // 100 + 40)
            if own_spd < foe_spd and c.v.hp > 0:
                c.strike(60)
        if c.i != c.j and c.v.hp > 0:
            c.r['suiyan_mark'] = True
            plist = c.r.setdefault('pressure', [])
            if (2, '石') not in plist:
                plist.append((2, '石'))
            c.sustain('suiyan_clear', 3)
            c.l['suiyan_target'] = [c.j, c.d.active]
        if self._is_attack_stance(c.l, c.turn):
            abs_sum = sum(abs(v) for v in c.u.stages.values())
            if abs_sum > 0 and c.i != c.j and c.v.hp > 0:
                c.strike(min(180, 30 * abs_sum))
        elif c.i != c.j:
            dropped = 0
            if c.v.hp > 0:
                for k in list(positive(c.v)):
                    row = c.v.change(k, mode='reset', force=True, bypass_lock=True)
                    dropped += abs(row['old'] - row['new'])
            if dropped > 0:
                c.delete(min(3, dropped))

    def skill_1841(self, c):
        if not self._is_attack_stance(c.l, c.turn):
            c.l['_poyun_def_slow'] = True
        if c.first:
            c.u.change('攻击', 1)
        else:
            if c.i != c.j and c.v.hp > 0:
                c.strike((c.u.maximum - c.u.hp) * 50 // 100)
            if c.own[c.k] > 0:
                c.restore(1)
        if c.g.fields.weather.active == '陨石':
            c.l['_poyun_meteor_splash'] = True
        elif c.i != c.j and c.last is not None:
            c.delete(2, [c.last])

    def on_cast_after(self, c):
        if c.key == 1841 and c.l.pop('_poyun_meteor_splash', False) and c.i != c.j and c.output > 0:
            bench = c.d.bench()
            if bench:
                tgt = max(bench, key=lambda idx: (c.d.members[idx].hp, -idx))
                c.log('波及', **c.d.bench_damage(min(240, c.output), targets=[tgt]))
        if c.key == 1841 and c.l.pop('_poyun_def_slow', False) and c.u.hp > 0:
            c.u.change('速度', -1, force=False)

    def status_badges(self, game, side, slot, mem):
        loc = mem.get('local', {})
        return ['攻击姿态' if self._is_attack_stance(loc, game.turn) else '防御姿态']

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        if game.memory[foe_side][foe_slot].get('local', {}).get('suiyan_mark'):
            return ['碎岩']
        return []
