"""破东风孔明插件（血脉：神机）。"""
from math import ceil
import rules215 as fx
from extensions214 import clear_board
from phases import restart_follow
from pets.base import PetPlugin, cleanse, reset


class KongmingPlugin(PetPlugin):
    name = '破东风孔明'
    default_skills = (3726, 3727, 3728, 3729)
    skill_pool = (3726, 3727, 3728, 3729, 1324, 1537)
    self_target_skills = frozenset({3726, 1324})
    crest = (
        '#ffb870',
        '#9c3b14',
        'M10 30c6-12 22-12 28 0l-14 8Zm14-20v12',
    )
    skill_tips = {
        '借风': '净化回 60%，6 回合免控（有天气召暴晒并额外免负 6 回合）；降固伤 30%，威力技按妙算增威；退场有天气下只首招先手+1。',
        '空城': '若其他技有<=6 非空 PP 技则清空并+魔攻，下次改为受伤回满/未伤回半该技 PP；沉睡；有空 PP 回借风 1、追固伤并删全 PP。必中。',
        '观星': '按空 PP 增威；非强消正强（3 妙算改强倒置）；删本招 2（招不同+2 否则免负 1）；回 80 血后<=50% 清非暴晒/龙阵并回最少 PP 技 1。miss 无效。',
        '谋算': '连发 4 回合；首回合烧伤（成功挂 15% 易伤至换下）、受伤必中追反伤抬血/未伤删全 1 回非空 1、删本 1 召暴晒 3（失败+1 魔攻）；后续打固伤。',
    }

    def on_exit(self, game, side, exiting_slot, pet, mem):
        if mem.get('local', {}).get('jiefeng', -1) >= game.turn and game.fields.weather.active:
            game.battle.teams[side].shared['next_entry_prio_bonus'] = 1

    def on_defend_params(self, cast):
        if cast.q.awake:
            ms = cast.n.get('miaosuan', 0)
            if ms > 0:
                return {'def_pct': 100 + 15 + 15 * ms}
        return {}

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if fixed > 0 and mem.get('local', {}).get('jiefeng', -1) >= game.turn:
            fixed = fixed * 70 // 100
        return main, fixed, cap

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.s.category != '变化' and cast.l.get('jiefeng', -1) >= cast.turn:
            ms = cast.m.get('miaosuan', 0)
            if ms > 0:
                cast.power += min(40, 15 * ms)

    def on_attack_scale(self, cast):
        if not cast.follow and cast.p.awake and cast.out.get('effective') and cast.m.get('miaosuan', 0) >= 2:
            cast.m['miaosuan'] -= 1
            cast.scale = cast.scale * 125 // 100

    def on_check_certain(self, cast, certain):
        if cast.key == 3729 and not cast.follow and cast.g.hurt[cast.i] > 0:
            return True
        return certain

    def on_cast_passive(self, c):
        if c.follow:
            return
        opp = 1 - c.i
        foe_slot = c.b.teams[opp].active
        cur_pp = sum(c.g.pp[opp][foe_slot])
        prev_ref = c.l.get('shenji_foe_pp')
        if prev_ref and prev_ref[0] == [opp, foe_slot] and cur_pp - prev_ref[1] >= 2:
            c.heal(50)
            c.restore(1)
        c.l['shenji_foe_pp'] = [[opp, foe_slot], cur_pp]
        if c.g.hurt[c.i] == 0:
            c.m['miaosuan'] = min(3, c.m.get('miaosuan', 0) + 1)
        ms = c.m.get('miaosuan', 0)
        if ms > 0 and c.u.hp > 0:
            c.g.heal(c.i, ms, source='真实回血')

    def skill_3726(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 60 // 100)
        c.extend_sustain('immune', 6)
        if c.g.fields.weather.active:
            c.field('暴晒', 6, True)
            c.extend_sustain('negative', 6)
            c.u.immune_down = True
        c.sustain('jiefeng', 6)

    def skill_3727(self, c):
        if c.l.pop('kongcheng_next_restore', False):
            slot = c.l.pop('kongcheng_saved_slot', None)
            if slot is not None and c.p.skills[slot].category != '变化':
                max_pp = c.p.skills[slot].pp
                if c.g.hurt[c.i] > 0:
                    c.restore(max_pp, slots=[slot])
                else:
                    del_amt = c.l.get('kongcheng_deleted', 0)
                    if del_amt // 2 > 0:
                        c.restore(del_amt // 2, slots=[slot])
        else:
            for idx, v in enumerate(c.own):
                if idx != c.k and c.p.skills[idx].category != '变化' and 0 < v <= 6:
                    changes = c.g.change_pp(c.i, -v, slots=[idx])
                    actual = sum(max(0, -r['actual']) for r in changes.values())
                    if actual > 0:
                        c.u.change('魔攻', ceil(actual * 0.5))
                        c.l['kongcheng_next_restore'] = True
                        c.l['kongcheng_saved_slot'] = idx
                        c.l['kongcheng_deleted'] = actual
                    break
        res = c.g.apply_status(c.j, '睡眠', deep=True, source=c.i)
        c.log('沉睡', result=res)
        empty_cnt = sum(1 for v in c.own if v == 0)
        if empty_cnt > 0:
            s3726 = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3726]
            if s3726:
                c.restore(1, slots=s3726)
            if c.v.hp > 0:
                c.strike(min(150, 40 + 30 * empty_cnt))
            c.delete(ceil(empty_cnt * 0.5))

    def skill_3728(self, c):
        empty_cnt = sum(1 for v in c.own if v == 0)
        c.power += 25 * empty_cnt
        if c.m.get('miaosuan', 0) >= 3:
            for k, v in list(c.v.stages.items()):
                if v > 0:
                    c.v.change(k, mode='invert', force=True)
        else:
            reset(c.v, force=False)
        foe_sel = c.g.selected[c.j]
        foe_prev = c.r.get('previous_cast')
        diff = foe_sel is not None and foe_prev is not None and foe_sel != foe_prev
        if foe_sel is not None:
            c.delete(4 if diff else 2, [foe_sel])
        if not diff:
            c.extend_sustain('negative', 1)
            c.u.immune_down = True
        c.heal(80)
        if c.u.hp * 2 <= c.u.maximum:
            w = c.g.fields.weather.active
            e = c.g.fields.environment.active
            if (w and w != '暴晒') or (e and e != '龙阵'):
                if clear_board(c.g, '一致且非指定非锁', exclude=('暴晒', '龙阵')):
                    min_slot = min(range(len(c.own)), key=lambda i: (c.own[i], i))
                    c.restore(1, slots=[min_slot])

    def skill_3729(self, c):
        if not c.follow:
            c.l['mousuan_target'] = [c.j, c.d.active]
            restart_follow(c.l, c.k, 3)
            res = c.g.apply_status(c.j, '烧伤', source=c.i)
            c.log('烧伤', result=res)
            if res in ('已记录', '已刷新') and c.v.hp > 0:
                c.r['vuln_pct'] = max(c.r.get('vuln_pct', 0), 15)
            lh = c.g.hurt[c.i]
            if lh > 0:
                amt = min(150, lh * 50 // 100)
                if amt > 0:
                    if c.v.hp > 0:
                        c.strike(amt)
                    for idx in c.a.bench():
                        c.a.members[idx].heal(amt)
            else:
                c.delete(1)
                non_empty = [idx for idx, v in enumerate(c.own) if v > 0]
                if non_empty:
                    c.restore(1, slots=non_empty)
            c.g.change_pp(c.i, -1, slots=[c.k])
            if not c.field('暴晒', 3, True):
                c.u.change('魔攻', 1)
        else:
            c.power = 0
            eff_ma = fx.ability(c.u, c.p, '魔攻')
            dmg = min(120, eff_ma * 8 // 100)
            if c.own[c.k] > 6:
                c.g.change_pp(c.i, -1, slots=[c.k])
                dmg = dmg * 120 // 100
                c.heal(min(80, (c.u.maximum - c.u.hp) * 20 // 100))
            if c.i != c.j and c.l.get('mousuan_target') != [c.j, c.d.active]:
                c.delete(1)
            if c.v.hp > 0 and dmg > 0:
                c.strike(dmg)

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('miaosuan'):
            out.append(f"妙算 {mem['miaosuan']}")
        if mem.get('local', {}).get('jiefeng', -1) >= game.turn:
            out.append('借风')
        return out

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        if game.memory[foe_side][foe_slot].get('local', {}).get('vuln_pct'):
            return ['易伤']
        return []
