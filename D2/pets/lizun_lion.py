"""砾尊狂狮插件（血脉：鏖斗）。"""
from phases import restart_follow
from segments import segment
from pets.base import PetPlugin, cleanse, positive


class LizunLionPlugin(PetPlugin):
    name = '砾尊狂狮'
    default_skills = (3225, 3226, 3229, 3230)
    skill_pool = (3225, 3226, 3229, 3230, 3228, 445, 1978, 1442, 3210, 3232)
    self_target_skills = frozenset({445})
    non_inducible_skills = frozenset({3228})
    innate_immunities = frozenset({'束缚', '诅咒'})
    crest = (
        '#e8a948',
        '#592478',
        'M24 4 38 14 42 30 24 44 6 30 10 14ZM24 12 14 24 24 36 34 24Z',
    )
    skill_tips = {
        '絷药援反': '耗半白堕提先手并删最近 PP，威力前自净按斗气回血、召血月/沃土，6 回合免控降 50 任意伤并增双防；后续若 PP 减少 >=5 删全技 PP 全队回血。必中。',
        '连云覆日': '连发 3 回合免负面；首回合自净束缚禁后手回血、5 白堕召沃土；后续转固伤；末回合先手赋白堕并增强下招披甲错戈，后手 +20 斗气+1 魔攻延免负 3 回合。必中。',
        '披甲错戈': '召血月 4 回合删全技 PP 追白堕固伤；打相邻队友 50 伤致死赋游魂 +2 白堕；1 亡友恐惧，2 亡友或增强强制倒置敌正面锁强 3 回合。必中。',
        '凌阵躐敌': '100 斗气召沃土；倒置负面按正面增威追白堕固伤；威力后强置正面删 PP 并波及；击败则返还强化全队回 200 血获白堕与斗气。有相邻亡友必中。',
        '胁天怼灵': '删最近 3 PP；后手诱导（失败按斗气空 PP 追固伤回 PP）并按敌招加威/回血；5 白堕耗 2 禁锢 2 回合；PP 耗尽自损 9999 血回游魂队友精力。对 boss 必 miss。',
    }

    @staticmethod
    def _near_slots(team):
        return [idx for idx in range(len(team.members)) if abs(idx - team.active) == 1]

    def _near_alive(self, team):
        return [idx for idx in self._near_slots(team) if team.members[idx].hp > 0]

    def _near_dead(self, team):
        return [idx for idx in self._near_slots(team) if team.members[idx].hp <= 0]

    @staticmethod
    def _add_baiduo(mem, delta):
        mem['baiduo'] = min(5, max(0, mem.get('baiduo', 0) + delta))

    @staticmethod
    def _add_douqi(mem, delta):
        mem['douqi'] = min(100, max(0, mem.get('douqi', 0) + delta))

    def _damage_near_50(self, game, side, mem):
        team = game.battle.teams[side]
        for idx in self._near_alive(team):
            m = team.members[idx]
            before = m.hp
            m.lose(50)
            if before > 0 and m.hp <= 0:
                game.memory[side][idx]['youhun'] = True
                self._add_baiduo(mem, 2)

    def on_enter(self, game, side, old, turn):
        _, mem = game.info(side)
        loc = mem['local']
        loc['aodou_entry_uses'] = 2
        loc['attacked_foe_slots'] = []

    def on_enter_always(self, game, side, old, turn):
        _, mem = game.info(side)
        mem['local']['prev_total_pp'] = sum(game.pp[side][game.battle.teams[side].active])

    def on_exit(self, game, side, exiting_slot, pet, mem):
        if pet.awake:
            mem['douqi'] = mem.get('douqi', 0) // 2
        if mem.get('local', {}).get('xietian_confined_foe') and game.battle.teams[side].members[exiting_slot].hp > 0:
            game.battle.confined[1 - side] = 0

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        attacked = owner_mem.get('local', {}).get('attacked_foe_slots')
        if attacked and exiting_slot in attacked:
            attacked.remove(exiting_slot)

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem['local']
        loc['zhiyao_round_start_pp'] = sum(game.pp[side][game.battle.teams[side].active])

    def on_duration_tick(self, game, side, pet, mem, key, left_after, slot, emit):
        if key == 'zhiyao_buff':
            loc = mem.get('local', {})
            cur_total = sum(game.pp[side][game.battle.teams[side].active])
            start_total = loc.get('zhiyao_round_start_pp', cur_total)
            if start_total - cur_total >= 5:
                game.change_pp(1 - side, -1)
                amt = 100 + mem.get('douqi', 0) * 20 // 100
                t = game.battle.teams[side]
                if t.front.hp > 0:
                    game.heal(side, amt)
                for idx in t.bench():
                    t.members[idx].heal(amt)
                emit('絷药援反', side)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'pijia_lock_timer':
            target = mem['local'].pop('pijia_lock_target', None)
            if target is not None:
                fs, fslot = target
                ft = game.battle.teams[fs]
                if ft.active == fslot:
                    fl = game.memory[fs][fslot].get('local', {})
                    if fl.pop('pijia_locked', False) and not any(fl.get(k) for k in ('cynthia_locked', 'bore_locked', 'nanyan_locked', 'bubian_locked')):
                        ft.front.locked = False

    def is_immune(self, game, side, pet, mem, status):
        return pet.awake and mem.get('local', {}).get('aodou_entry_uses', 0) > 0

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid == 3225:
            return mem.get('baiduo', 0) // 2
        if skill.sid == 3210 and mem.get('wangling_enhanced'):
            return max(0, 11 - skill.priority)
        return 0

    def foe_priority_adjust(self, game, owner_side, foe_side, skill, prio):
        if game.info(foe_side)[1].get('local', {}).get('aodou_foe_prio_down') == game.turn:
            return prio - 1
        return prio

    def on_defend_params(self, cast):
        if cast.r.get('zhiyao_buff', -1) >= cast.turn:
            return {'def_flat': cast.q.attack * 30 // 100}
        return {}

    def on_attack_params(self, cast):
        if not cast.follow and not cast.s.magic and cast.l.pop('aodou_phys_max_stage', False):
            max_s = max(positive(cast.u).values(), default=0)
            if max_s > cast.u.stages.get('攻击', 0):
                return {'atk_stage_override': max_s}
        return {}

    def on_attack_scale(self, cast):
        if cast.p.awake and not cast.follow:
            near_n = len(self._near_alive(cast.a))
            dq = cast.m.get('douqi', 0)
            pct = 1000 + 100 * near_n + 3 * dq
            if pct != 1000:
                cast.scale = cast.scale * pct // 1000

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n <= 0:
            return n, cap
        loc = mem['local']
        if defender.awake and loc.get('aodou_entry_uses', 0) > 0:
            near_d = len(self._near_dead(game.battle.teams[side]))
            n = max(0, n - (30 + 20 * near_d))
        if loc.get('zhiyao_buff', -1) >= game.turn and n > 0:
            n = max(1, n - 50)
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        if defender.awake and result.get('power_output', 0) > 0:
            near_n = len(self._near_alive(game.battle.teams[side]))
            self._damage_near_50(game, side, mem)
            if near_n > 0:
                self._add_douqi(mem, 10 * near_n)

    def on_strike_post(self, cast, result, power):
        if result.get('knocked_out'):
            if cast.p.awake and cast.i != cast.j:
                self._add_baiduo(cast.m, 2)
            if cast.key == 3230:
                cast.l['_lingzhen_ko'] = True

    def on_check_certain(self, cast, certain):
        if cast.key == 3230 and self._near_dead(cast.a):
            return True
        return certain

    def on_cast_before_script(self, cast, hit):
        if cast.p.awake and not cast.follow:
            if hit and cast.s.targets_enemy and cast.i != cast.j:
                attacked = cast.l.setdefault('attacked_foe_slots', [])
                if cast.d.active not in attacked:
                    attacked.append(cast.d.active)
                    self._add_baiduo(cast.m, 2)
            if cast.s.category == '变化':
                cast.heal(cast.u.maximum * 15 // 100)
                empty_pw = [idx for idx, s in enumerate(cast.p.skills) if s.category != '变化' and cast.own[idx] == 0]
                pp_add = 1
                bd = cast.m.get('baiduo', 0)
                if bd < 2:
                    self._add_baiduo(cast.m, 1)
                elif empty_pw:
                    cast.m['baiduo'] = bd - 1
                    pp_add += 1
                if empty_pw:
                    cast.restore(pp_add, slots=empty_pw)
                if not cast.field('血月', 6, True):
                    cast.b.teams[1 - cast.i].front.modify('aodou_blood_fail_down', '减疗', '全部', 15, 9999)
                if cast.s.targets_enemy:
                    cast.g.info(1 - cast.i)[1]['local']['aodou_foe_prio_down'] = cast.turn + 1
                else:
                    cast.l['aodou_phys_max_stage'] = True

    def on_cast_miss(self, cast):
        if not cast.follow and cast.s.category != '变化' and not cast.s.magic:
            cast.l.pop('aodou_phys_max_stage', None)

    def skill_3225(self, c):
        bd = c.m.get('baiduo', 0)
        spent = bd // 2
        c.m['baiduo'] = bd - spent
        if c.last is not None:
            c.delete(1 + spent, [c.last])
        cleanse(c.u)
        c.heal(200 + 2 * c.m.get('douqi', 0))
        if c.p.awake:
            if not c.field('血月', 6, True):
                c.field('沃土', 6)
        else:
            if not c.field('沃土', 6):
                c.field('血月', 6, True)
        c.extend_sustain('immune', 6)
        c.sustain('zhiyao_buff', 6)
        c.l['zhiyao_round_start_pp'] = sum(c.own)

    def skill_3226(self, c):
        if not c.follow:
            c.sustain('negative', 3)
            c.u.immune_down = True
            cleanse(c.u)
            c.status('束缚')
            if c.first and c.i != c.j:
                c.r['blocked'] = max(c.r.get('blocked', -1), c.turn)
            if c.m.get('baiduo', 0) >= 5:
                c.field('沃土', 6)
            restart_follow(c.l, c.k, 2)
            c.l['lianyun_first_out'] = 0
        else:
            c.power = 0
            near_d = len(self._near_dead(c.a))
            amt = min(200, max(c.l.get('lianyun_first_out', 0), 80 + 50 * near_d))
            c.strike(amt)
            if c.k not in c.l.get('follow', ()):
                if c.first:
                    bd = c.m.get('baiduo', 0)
                    add = 3 if bd == 0 else 2 if bd <= 2 else 1 if bd <= 4 else 0
                    self._add_baiduo(c.m, add)
                    c.l['pijia_uncond'] = True
                else:
                    self._add_douqi(c.m, 20)
                    c.u.change('魔攻', 1)
                    c.sustain('negative', 3)
                    c.u.immune_down = True

    def skill_3229(self, c):
        c.field('血月', 4, True)
        bad_cnt = len(c.v.ticks) + sum(1 for v in c.v.stages.values() if v != 0)
        c.delete(min(3, 1 + bad_cnt // 2))
        bd = c.m.get('baiduo', 0)
        if bd > 0:
            c.strike(30 * bd)
        self._damage_near_50(c.g, c.i, c.m)
        uncond = c.l.pop('pijia_uncond', False)
        near_d = len(self._near_dead(c.a))
        if near_d >= 1 or uncond:
            c.status('恐惧')
        if c.i != c.j and (near_d >= 2 or uncond):
            for k, v in list(c.v.stages.items()):
                if v > 0:
                    c.v.stages[k] = -v
                    c.v.defence['dropped_levels'] = c.v.defence.get('dropped_levels', 0) + 2 * v
            c.v.locked = True
            c.r['pijia_locked'] = True
            c.sustain('pijia_lock_timer', 3)
            c.l['pijia_lock_target'] = [c.j, c.d.active]

    def skill_3230(self, c):
        if c.m.get('douqi', 0) >= 100:
            c.field('沃土', 4)
        for k, v in list(c.u.stages.items()):
            if v < 0:
                c.u.change(k, mode='invert')
        pos_sum = sum(v for v in c.u.stages.values() if v > 0)
        c.power += min(90, 20 * pos_sum)
        c.l['_lingzhen_after'] = True

    def skill_3228(self, c):
        if c.i != c.j and c.last is not None:
            c.delete(3, [c.last])
        foe_sel = c.g.selected[c.j]
        induce_ok = False
        if c.i != c.j and not c.first and c.r.get('cast') is not None and foe_sel is not None and c.enemy[foe_sel] > 0:
            induce_ok = c.g.induce(c.j, foe_sel, 1, defer_pp=True)
        if not induce_ok:
            empty_cnt = sum(1 for v in c.enemy if v == 0)
            c.strike(min(200, c.m.get('douqi', 0) + 100 * empty_cnt))
            other = [(c.own[idx], idx) for idx in range(len(c.p.skills)) if idx != c.k]
            if other:
                _, tgt = min(other)
                c.restore(2, slots=[tgt])
        if c.i != c.j and not c.first and foe_sel is not None:
            rem = c.enemy[foe_sel]
            if c.q.skills[foe_sel].category != '变化':
                c.power += min(50, 10 * rem)
            else:
                heal_amt = min(50, 10 * rem)
                if heal_amt > 0:
                    for idx in self._near_alive(c.a):
                        c.a.members[idx].heal(heal_amt)
        if c.b.confined[1 - c.i] > 0:
            c.b.confined[1 - c.i] = 0
            c.l.pop('xietian_confined_foe', None)
        elif c.m.get('baiduo', 0) >= 5:
            c.m['baiduo'] -= 2
            c.b.confined[1 - c.i] = max(c.b.confined[1 - c.i], 2)
            c.l['xietian_confined_foe'] = True
        if c.own[c.k] == 0:
            c.l['_xietian_suicide'] = True

    def on_cast_after(self, c):
        if c.key == 3226 and not c.follow and c.output > 0:
            c.l['lianyun_first_out'] = c.output
        if c.key == 3230 and c.l.pop('_lingzhen_after', False) and c.output > 0 and c.u.hp > 0:
            bd = c.m.get('baiduo', 0)
            if bd > 0 and c.i != c.j and c.v.hp > 0:
                c.strike(30 * bd)
            saved_pos = positive(c.u)
            dropped = 0
            for k in list(saved_pos):
                row = c.u.change(k, mode='reset', force=True)
                dropped += abs(row['old'] - row['new'])
            if dropped > 0:
                if c.i != c.j and c.last is not None:
                    c.delete(min(5, dropped), [c.last])
                if c.i != c.j:
                    c.splash(min(200, 20 * dropped))
            if c.l.pop('_lingzhen_ko', False):
                for k, v in saved_pos.items():
                    c.u.change(k, v)
                c.heal(200)
                for idx in c.a.bench():
                    c.a.members[idx].heal(200)
                self._add_baiduo(c.m, 2)
                self._add_douqi(c.m, 20)
        if c.key == 3228 and c.l.pop('_xietian_suicide', False):
            if c.u.hp > 0:
                segment(c.g, c.i, 9999, source=c.i, skill_element='恶魔', enemy_skill=False)
                c.g.recover(False, c.i)
            heal_amt = 50 * c.m.get('baiduo', 0)
            if heal_amt > 0:
                for idx in self._near_dead(c.a):
                    if c.g.memory[c.i][idx].get('youhun'):
                        revived = c.a.revive(heal_amt, eligible={idx})
                        if revived is not None:
                            c.g.memory[c.i][idx].pop('youhun', None)

    def on_cast_passive(self, c):
        if c.l.get('aodou_entry_uses', 0) > 0:
            c.l['aodou_entry_uses'] -= 1
        bd = c.m.get('baiduo', 0)
        if bd > 0 and c.u.hp > 0:
            c.g.heal(c.i, bd, source='真实回血')

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('baiduo'):
            out.append('白堕 ' + str(mem['baiduo']))
        if mem.get('douqi'):
            out.append('斗气 ' + str(mem['douqi']))
        return out
