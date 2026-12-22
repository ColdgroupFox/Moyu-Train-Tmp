"""俄尔普斯插件（血脉：羽换宫移）。"""
from extensions214 import notify_board_change
from phases import restart_follow
from rules28 import project
from segments import segment
from pets.base import PetPlugin, cleanse, reset


class OrpheusPlugin(PetPlugin):
    name = '俄尔普斯'
    default_skills = (3452, 3453, 3454, 3456)
    skill_pool = (3452, 3453, 3454, 3456, 3455)
    self_target_skills = frozenset({3452})
    crest = (
        '#c4b2ff',
        '#4c348c',
        'M24 4 36 14 40 28 24 44 8 28 12 14ZM24 12 16 24 24 36 32 24Z',
    )
    skill_tips = {
        '吐羽吟风': '清非迷雾天气，净化回 50%，6 回合免控与固伤 -50；按敌基础攻入移调（+100 盾，受物理额外物防）或转调（+1 魔攻，受魔法额外魔防）。',
        '引商和弦': '3 回合双损，全队回 15% 血并召迷雾 6 回合（成功 -1 速），打固伤；记录敌技按类型降双防或退移调/转调（退状态后手受克制 -60%、回吐羽 PP、敌+1 双攻）。必中。',
        '流徵揄袂': '按记录威力增威，协奏敌 +1 魔攻否则赋音阶；按状态强置敌物攻/魔攻或重置正面；施加混乱诅咒，成功回 PP 并叠本技先手/魔攻，全失败删 PP。必中。',
        '含宫咀韵': '删全技 1 PP 回血，威力后追记录威力 60% 固伤；倒置自身强化，有负面强倒敌正面增威且负魔攻视正，有正面威力后强置追固伤。任一方有强化必中。',
        '刻角明怀': '召铁壁并 +1 魔攻，后手连发 3 回合；额外回合回 20% 损血，第 3 回合起自净再追加 1 回合、净敌强降魔防并追固伤。',
    }

    @staticmethod
    def _exit_mode(local):
        local.pop('orpheus_mode', None)
        local.pop('tuyu_def_bonus', None)
        local.pop('tuyu_md_bonus', None)
        local.pop('tuyu_phys_def', None)
        local.pop('tuyu_mag_def', None)
        durs = local.get('durations', {})
        durs.pop('tuyu_phys_def', None)
        durs.pop('tuyu_mag_def', None)

    @staticmethod
    def _add_scale(game, foe_side, delta):
        foe_mem = game.info(foe_side)[1]
        if foe_mem.get('orpheus_concerto'):
            return 0, False
        foe_loc = foe_mem['local']
        new_val = min(8, foe_loc.get('orpheus_scale', 0) + delta)
        if new_val >= 8:
            foe_loc.pop('orpheus_scale', None)
            foe_mem['orpheus_concerto'] = True
            return 8, True
        foe_loc['orpheus_scale'] = new_val
        return new_val, False

    def on_exit(self, game, side, exiting_slot, pet, mem):
        game.info(1 - side)[1].get('local', {}).pop('orpheus_scale', None)

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid == 3454:
            return mem.get('local', {}).get('liuzhi_prio', 0)
        return 0

    def on_check_certain(self, cast, certain):
        if cast.key == 3456 and (any(cast.u.stages.values()) or any(cast.v.stages.values())):
            return True
        return certain

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if mem['local'].get('tuyu_dr', -1) >= game.turn and fixed > 0:
            fixed = max(0, fixed - 50)
        return main, fixed, cap

    def on_attack_params(self, cast):
        if cast.out.get('_hangong_abs_ma') and cast.u.stages.get('魔攻', 0) < 0:
            return {'atk_stage_override': -cast.u.stages['魔攻']}
        return {}

    def on_defend_params(self, cast):
        mode = cast.r.get('orpheus_mode')
        if mode == '移调' and cast.r.get('tuyu_phys_def', -1) >= cast.turn and not cast.s.magic:
            extra = max(0, cast.r.get('tuyu_def_bonus', 0))
            if extra > 0:
                return {'def_stage_override': min(6, cast.v.stages.get('防御', 0) + extra)}
        elif mode == '转调' and cast.r.get('tuyu_mag_def', -1) >= cast.turn and cast.s.magic:
            extra = max(0, cast.r.get('tuyu_md_bonus', 0))
            if extra > 0:
                return {'def_stage_override': min(6, cast.v.stages.get('魔防', 0) + extra)}
        return {}

    def on_attack_scale(self, cast):
        if cast.p.awake and not cast.follow and cast.n.get('orpheus_concerto'):
            cast.scale = cast.scale * 150 // 100

    def on_defend_scale(self, cast):
        if cast.r.get('yinshang_later_eff_dr') == cast.turn and not cast.first and cast.out.get('effective'):
            cast.scale = cast.scale * 40 // 100

    def skill_3452(self, c):
        old_board = c.g.board
        cleared_any = False
        for side, f in enumerate(c.g.board.sides):
            if f.kind == '天气' and f.name != '迷雾':
                c.g.board = c.g.board.clear('无条件', side)
                c.g.expired = c.g.expired.clear('无条件', side)
                cleared_any = True
        if cleared_any:
            c.g.fields = project(c.g.board)
            notify_board_change(c.g, old_board, 'clear')
        c.protect(6, 50)
        c.sustain('tuyu_dr', 6)
        foe_side = 1 - c.i
        foe_front = c.b.teams[foe_side].front
        foe_pet = c.g.info(foe_side)[0]
        if not c.l.get('orpheus_mode'):
            if foe_pet.attack > foe_pet.magic:
                c.l['orpheus_mode'] = '移调'
                c.u.give_shield(100, stack=True)
                c.l['tuyu_def_bonus'] = max(0, 2 + foe_front.stages.get('攻击', 0))
            else:
                c.l['orpheus_mode'] = '转调'
                c.u.change('魔攻', 1)
                c.l['tuyu_md_bonus'] = max(0, 2 + foe_front.stages.get('魔攻', 0))
        if c.l.get('orpheus_mode') == '移调':
            c.sustain('tuyu_phys_def', 6)
        elif c.l.get('orpheus_mode') == '转调':
            c.sustain('tuyu_mag_def', 6)

    def skill_3453(self, c):
        if c.j != c.i:
            from timing import pressure_cast
            peers = [c.g.info(x)[1]['local'] for x in (0, 1)]
            pressure_cast(c.l, c.k, [c.j, c.d.active], c.turn, 3, 3, '', False, peers=peers)
        amt = c.u.maximum * 15 // 100
        if amt > 0:
            c.heal(amt)
            for idx in c.a.bench():
                c.a.members[idx].heal(amt)
        if c.field('迷雾', 6, True):
            c.u.change('速度', -1)
        c.strike(min(200, 60 + 30 * len(c.v.stages)))
        foe_side = 1 - c.i
        foe_pet = c.g.info(foe_side)[0]
        foe_front = c.b.teams[foe_side].front
        foe_sel = c.g.selected[foe_side]
        if foe_sel is not None:
            fs = foe_pet.skills[foe_sel]
            c.l['yinshang_rec'] = {'sid': fs.sid, 'power': fs.power}
            mode = c.l.get('orpheus_mode')
            exited = False
            if fs.category == '变化':
                c.u.change('防御', -1)
                c.u.change('魔防', -1)
            elif fs.magic and mode == '移调':
                self._exit_mode(c.l)
                exited = True
            elif not fs.magic and mode == '转调':
                self._exit_mode(c.l)
                exited = True
            if exited:
                c.l['yinshang_later_eff_dr'] = c.turn
                slots_3452 = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3452]
                if slots_3452:
                    c.restore(1, slots=slots_3452)
                foe_front.change('攻击', 1)
                foe_front.change('魔攻', 1)

    def skill_3454(self, c):
        rec = c.l.get('yinshang_rec') or {}
        c.power += min(80, rec.get('power', 0) * 50 // 100)
        if c.i != c.j:
            if c.n.get('orpheus_concerto'):
                c.u.change('魔攻', 1)
            else:
                cur = c.r.get('orpheus_scale', 0)
                self._add_scale(c.g, c.j, 2 if cur <= 5 else 1)
        mode = c.l.get('orpheus_mode')
        if mode == '移调':
            if c.v.stages.get('攻击', 0) > 0:
                c.v.change('攻击', mode='reset', force=True)
        elif mode == '转调':
            if c.v.stages.get('魔攻', 0) > 0:
                c.v.change('魔攻', mode='reset', force=True)
        else:
            reset(c.v, False)
        r1 = c.g.apply_status(c.j, '混乱', source=c.i)
        r2 = c.g.apply_status(c.j, '诅咒', source=c.i)
        c.log('混乱', result=r1)
        c.log('诅咒', result=r2)
        ok_cnt = int(r1 in ('已记录', '已刷新')) + int(r2 in ('已记录', '已刷新'))
        if ok_cnt >= 1:
            c.restore(1, exclude=c.k)
            c.l['liuzhi_prio'] = c.l.get('liuzhi_prio', 0) + ok_cnt
        if ok_cnt == 2:
            c.u.change('魔攻', 1)
        elif ok_cnt == 0:
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                del_pp = 4 if c.q.skills[foe_sel].sid == rec.get('sid') else 2
                c.delete(del_pp, [foe_sel])

    def skill_3456(self, c):
        rec = c.l.get('yinshang_rec') or {}
        c.l['_hangong_after_rec'] = rec.get('power', 0)
        changes = c.g.change_pp(c.j, -1)
        deleted = sum(max(0, row['before'] - row['after']) for row in changes.values())
        if deleted > 0:
            c.heal(20 * deleted)
        inv_cnt = 0
        for k in list(c.u.stages):
            row = c.u.change(k, mode='invert', force=False)
            if row['new'] != row['old']:
                inv_cnt += 1
        if inv_cnt > 0:
            if any(v < 0 for v in c.u.stages.values()):
                for k, v in list(c.v.stages.items()):
                    if v > 0:
                        c.v.change(k, mode='invert', force=True)
                foe_neg = sum(-v for v in c.v.stages.values() if v < 0)
                c.power += min(180, 30 * foe_neg)
                c.out['_hangong_abs_ma'] = True
            if any(v > 0 for v in c.u.stages.values()):
                c.l['_hangong_reset_pos_after'] = True

    def skill_3455(self, c):
        if not c.follow:
            cur_env = c.g.fields.environment.rounds if c.g.fields.environment.active else 0
            c.field('铁壁', min(8, cur_env + 2))
            c.u.change('魔攻', 1)
            c.l['kejue_start_turn'] = c.turn
            if not c.first:
                restart_follow(c.l, c.k, 2)
        else:
            cnt = c.turn - c.l.get('kejue_start_turn', c.turn) + 1
            c.heal((c.u.maximum - c.u.hp) * 20 // 100)
            if cnt >= 3:
                if c.u.ticks or any(v < 0 for v in c.u.stages.values()):
                    cleanse(c.u)
                    c.l.setdefault('follow', []).append(c.k)
                if c.i != c.j:
                    bad_cnt = len(c.v.ticks) + sum(1 for v in c.v.stages.values() if v < 0)
                    if bad_cnt > 0:
                        cleanse(c.v)
                        c.v.change('魔防', -1, force=True)
                        c.strike(50 * bad_cnt)

    def on_cast_after(self, c):
        rec_p = c.l.pop('_hangong_after_rec', 0)
        if c.key == 3456 and c.u.hp > 0:
            if rec_p > 0 and c.i != c.j and c.v.hp > 0:
                c.strike(min(150, rec_p * 60 // 100))
            if c.l.pop('_hangong_reset_pos_after', False):
                cnt = reset(c.u, True)
                if c.i != c.j and c.v.hp > 0:
                    c.strike(min(200, 40 * (1 + cnt)))

    def on_cast_passive(self, c):
        foe_side = 1 - c.i
        foe_team = c.b.teams[foe_side]
        if foe_team.front.hp <= 0:
            return
        foe_pet, foe_mem = c.g.info(foe_side)
        foe_loc = foe_mem['local']
        if not foe_mem.get('orpheus_concerto'):
            cur = foe_loc.get('orpheus_scale', 0)
            added = 0
            if cur == 0:
                added += foe_team.active + 1
            if cur + added > 0:
                foe_sel = c.g.selected[foe_side]
                if foe_sel is not None:
                    diff = abs(c.s.priority - foe_pet.skills[foe_sel].priority)
                    if diff == 1:
                        added += 1
                        c.restore(1, slots=[0])
                    elif diff == 0:
                        added += 2
                        c.g.change_pp(foe_side, -1)
                        c.restore(1)
            if added > 0:
                new_val, entered = self._add_scale(c.g, foe_side, added)
                if not entered and new_val > 0:
                    res = segment(c.g, foe_side, 10 * new_val, source=c.i, skill_element=c.s.element, enemy_skill=False)
                    if res.get('output'):
                        c.g.recover(False, foe_side)
                    c.log('羽换宫移固伤', **res)
                    if c.u.hp > 0:
                        c.g.heal(c.i, new_val, source='真实回血')
        elif c.s.targets_enemy and c.i != c.j:
            c.g.change_pp(foe_side, -1)
            non_empty = [idx for idx, v in enumerate(c.own) if idx != c.k and v > 0]
            if non_empty:
                c.restore(1, slots=non_empty)

    def status_badges(self, game, side, slot, mem):
        mode = mem.get('local', {}).get('orpheus_mode')
        return [mode] if mode else []

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        fm = game.memory[foe_side][foe_slot]
        if fm.get('orpheus_concerto'):
            return ['协奏']
        sc = fm.get('local', {}).get('orpheus_scale', 0)
        return ['音阶 ' + str(sc)] if sc else []
