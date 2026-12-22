"""瑟雷纳斯插件（血脉：魂链）。"""
from dataclasses import replace
import damage_core
import rules215 as fx
from phases import restart_follow
from segments import segment
from pets.base import PetPlugin, cleanse, positive, reset


class SelenasPlugin(PetPlugin):
    name = '瑟雷纳斯'
    default_skills = (3790, 3791, 3792, 3793)
    skill_pool = (3790, 3791, 3792, 3793)
    self_target_skills = frozenset({3790})
    innate_immunities = frozenset({'迷惑', '混乱', '诅咒'})
    crest = (
        '#b399ff',
        '#432371',
        'M24 5c-6 5-10 12-10 20 0 7 4 12 10 15 6-3 10-8 10-15 0-8-4-15-10-20Zm-4 15a2 2 0 1 1 0 4 2 2 0 0 1 0-4Zm8 0a2 2 0 1 1 0 4 2 2 0 0 1 0-4Z',
    )
    skill_tips = {
        '禁制魔典': '唤醒敌阵亡宠为幽魂；净化置 1 魔防，回自身及场下幽魂 50% 血，6 回合免控召迷雾；任伤-80（幽魂场下存活升至 80~100、转负面、转半克制/暴伤）；幽魂阵亡+30% 任伤且视+1 魔攻。',
        '囚魂敛雾': '回 25% 清迷雾；依次中毒/束缚/睡眠至成功（全败降疗 35%）；幽魂在场回其 50% 强倒置正强并驱逐；幽魂不在场倒置后手回血删 3；幽魂阵亡回威力 1+1 魔攻下次威力追 120 威固伤。必中。',
        '驭魂魔咒': '诅咒删最近 2、+1 魔攻追 20% 固伤；幽魂场下存活删 PP+2、加幽魂魔攻、追幽魂 20% 固伤并连发 1 回合波及敌除幽魂全体；幽魂阵亡必中。',
        '汲魂回天': '删全 1 回其他 1；幽魂场下存活增威、倒置幽魂负面删全 PP、清幽魂最多 PP 技回自身空 PP、下次威力伤提升；幽魂阵亡召迷雾 3 回合重置敌正强。',
    }

    @staticmethod
    def _ghost_ref(game, owner_side):
        return game.battle.teams[owner_side].shared.get('soul_ghost')

    def _ghost_state(self, game, owner_side):
        ref = self._ghost_ref(game, owner_side)
        if not ref:
            return None, None, None
        gs, gslot = ref
        gt = game.battle.teams[gs]
        m = gt.members[gslot]
        if m.hp <= 0:
            return 'dead', gs, gslot
        if gt.active == gslot:
            return 'active', gs, gslot
        return 'bench_alive', gs, gslot

    def _flush_neg_transfer(self, game, side):
        front = game.battle.teams[side].front
        drops = front.defence.pop('blocked_neg_drops', None)
        if not drops:
            return
        state, gs, gslot = self._ghost_state(game, side)
        if state == 'bench_alive':
            gm = game.battle.teams[gs].members[gslot]
            for k, delta in drops:
                gm.change(k, delta, force=True)

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem.get('local', {})
        front = game.battle.teams[side].front
        state, _, _ = self._ghost_state(game, side)
        if loc.get('jinzhi_modian', -1) >= game.turn and state == 'bench_alive':
            front.immune_down = True
            front.defence['record_neg_drops'] = True
        else:
            front.defence.pop('record_neg_drops', None)
            front.defence.pop('blocked_neg_drops', None)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        m = game.battle.teams[side].members[exiting_slot]
        m.defence.pop('record_neg_drops', None)
        m.defence.pop('blocked_neg_drops', None)

    def on_cast_reaction(self, cast, hit):
        self._flush_neg_transfer(cast.g, cast.j)

    def on_round_end_team(self, game, side, old_active):
        self._flush_neg_transfer(game, side)

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n <= 0:
            return n, cap
        state, gs, gslot = self._ghost_state(game, side)
        if defender.awake and state == 'active':
            ac = getattr(game, '_active_cast', None)
            if ac is not None and ac.i == gs and ac.j == side:
                n = n * 40 // 100
        loc = mem.get('local', {})
        if loc.get('jinzhi_modian', -1) >= game.turn:
            red = 80
            if state == 'bench_alive':
                gm = game.battle.teams[gs].members[gslot]
                red = min(100, max(80, gm.maximum * 15 // 100))
                if getattr(game, '_segment_power', False) and (getattr(game, '_segment_effective', False) or getattr(game, '_segment_critical', False)):
                    half = n // 2
                    n -= half
                    if half > 0:
                        gm.lose(half)
            n = max(1, n - red)
        return n, cap

    def on_attack_scale(self, cast):
        state, gs, gslot = self._ghost_state(cast.g, cast.i)
        if cast.p.awake and state == 'active' and cast.j == gs and cast.d.active == gslot:
            cast.scale = cast.scale * 160 // 100
        if cast.l.get('jinzhi_modian', -1) >= cast.turn and state == 'dead':
            cast.scale = cast.scale * 130 // 100
        up = cast.l.pop('jihun_next_up_pct', 0)
        if not cast.follow and up > 0:
            cast.scale = cast.scale * (100 + up) // 100

    def on_fixed_scale(self, game, atk_side, def_side, atk_pet, atk_mem, fixed):
        state, gs, gslot = self._ghost_state(game, atk_side)
        ac = getattr(game, '_active_cast', None)
        if atk_pet.awake and state == 'active' and ac is not None and ac.s.category != '变化' and def_side == gs and game.battle.teams[gs].active == gslot:
            fixed = fixed * 160 // 100
        if atk_mem.get('local', {}).get('jinzhi_modian', -1) >= game.turn and state == 'dead':
            fixed = fixed * 130 // 100
        return fixed

    def on_attack_params(self, cast):
        state, gs, gslot = self._ghost_state(cast.g, cast.i)
        params = {}
        if not cast.follow and cast.s.magic and cast.l.get('jinzhi_modian', -1) >= cast.turn and state == 'dead':
            params['atk_stage_override'] = min(6, cast.u.stages.get('魔攻', 0) + 1)
        if cast.key == 3792 and state == 'bench_alive':
            gm = cast.b.teams[gs].members[gslot]
            gpet = cast.g.spec[gs][gslot]
            params['atk_flat'] = min(300, fx.ability(gm, gpet, '魔攻'))
        return params

    def on_check_certain(self, cast, certain):
        if cast.key == 3792:
            state, _, _ = self._ghost_state(cast.g, cast.i)
            if state == 'dead':
                return True
        return certain

    def on_cast_after(self, c):
        if not c.follow and c.s.category != '变化' and c.l.pop('qiuhun_next_fixed', False) and c.i != c.j and c.v.hp > 0:
            state, gs, gslot = self._ghost_state(c.g, c.i)
            if gs is not None:
                gm = c.b.teams[gs].members[gslot]
                gpet = c.g.spec[gs][gslot]
                atk = fx.ability(gm, gpet, '攻击')
                ma = fx.ability(gm, gpet, '魔攻')
                use_magic = ma >= atk
                off = ma if use_magic else atk
                dfn = fx.ability(c.v, c.q, '魔防' if use_magic else '防御')
                el = gpet.types[0] if gpet.types else '幽灵'
                tmp_s = replace(c.s, element=el, magic=use_magic, fixed_formula=False)
                mult = fx.skill_affinity(c.u, c.v, tmp_s, c.g.common_field()).multiplier
                roll = c.g.rng.randint(80, 100)
                trace = damage_core.formula(tmp_s, c.p.level, 120, (off, dfn), mult, roll, False, 100)
                c.strike(trace['result'], skill_element=el)

    def on_cast_passive(self, c):
        if c.follow or not c.p.awake:
            return
        state, gs, gslot = self._ghost_state(c.g, c.i)
        if state == 'active' and c.s.category != '变化' and c.j == gs and c.d.active == gslot:
            c.restore(1)
        elif state == 'bench_alive':
            gm = c.b.teams[gs].members[gslot]
            if c.s.category == '变化':
                gm.heal(min(150, gm.maximum * 20 // 100))
            elif c.u.hp * 2 < c.u.maximum:
                amt = min(120, gm.maximum * 20 // 100)
                loss = gm.lose(min(max(0, gm.hp - 1), amt))
                if loss > 0:
                    c.heal(loss)

    def skill_3790(self, c):
        opp = 1 - c.i
        foe_team = c.b.teams[opp]
        if c.p.awake and not c.a.shared.get('soul_ghost_done'):
            dead_candidates = []
            for idx, m in enumerate(foe_team.members):
                if m.hp <= 0:
                    pp_sum = sum(c.g.pp[opp][idx])
                    dead_candidates.append((pp_sum, idx))
            if dead_candidates:
                dead_candidates.sort(key=lambda x: (x[0], x[1]))
                gslot = dead_candidates[0][1]
                c.a.shared['soul_ghost_done'] = True
                c.a.shared['soul_ghost'] = [opp, gslot]
                gm = foe_team.members[gslot]
                gm.hp = gm.maximum
                gpet = c.g.spec[opp][gslot]
                top_sk = max(range(len(gpet.skills)), key=lambda i: (gpet.skills[i].priority, -i))
                cur_pp = c.g.pp[opp][gslot][top_sk]
                if cur_pp > 0:
                    c.g.change_pp(opp, -cur_pp, slots=[top_sk], member=gslot, allow_protected=True)
                gm.change('攻击', -1, force=True)
                gm.change('魔攻', -1, force=True)
        cleanse(c.u)
        if c.u.stages.get('魔防', 0) < 1:
            c.u.change('魔防', 1 - c.u.stages.get('魔防', 0), force=True)
        amt = c.u.maximum * 50 // 100
        c.heal(amt)
        state, gs, gslot = self._ghost_state(c.g, c.i)
        if state == 'bench_alive':
            c.b.teams[gs].members[gslot].heal(amt)
        c.extend_sustain('immune', 6)
        c.field('迷雾', 6, True)
        c.sustain('jinzhi_modian', 6)
        if state == 'bench_alive':
            c.u.immune_down = True
            c.u.defence['record_neg_drops'] = True

    def skill_3791(self, c):
        c.heal(c.u.maximum * 25 // 100)
        from extensions214 import adjust_board
        adjust_board(c.g, '迷雾', -999)
        if c.i != c.j:
            ok = False
            for st in ('中毒', '束缚', '睡眠'):
                res = c.g.apply_status(c.j, st, source=c.i)
                c.log(st, result=res)
                if res in ('已记录', '已刷新'):
                    ok = True
                    break
            if not ok and c.v.hp > 0:
                until = c.turn + (2 if c.first else 3)
                c.v.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 35, until - c.turn + 1)
        state, gs, gslot = self._ghost_state(c.g, c.i)
        if state == 'active':
            if not c.l.get('qiuhun_expelled'):
                c.l['qiuhun_expelled'] = True
                gm = c.b.teams[gs].members[gslot]
                gm.heal(gm.maximum * 50 // 100)
                for k, v in list(positive(gm).items()):
                    gm.change(k, mode='invert', force=True, bypass_lock=True)
                    c.u.change(k, 1)
                if c.i != c.j and c.d.bench():
                    c.log('驱逐', **c.b.expel(c.i, gs))
        else:
            if c.first and c.i != c.j and c.v.hp > 0:
                c.r['reverse'] = max(c.r.get('reverse', -1), c.turn)
                c.r['reverse_del3_turn'] = max(c.r.get('reverse_del3_turn', -1), c.turn)
        if state == 'dead':
            pwr_slots = [idx for idx, s in enumerate(c.p.skills) if s.category != '变化']
            if pwr_slots:
                c.restore(1, slots=pwr_slots)
            c.u.change('魔攻', 1)
            c.l['qiuhun_next_fixed'] = True

    def skill_3792(self, c):
        state, gs, gslot = self._ghost_state(c.g, c.i)
        if not c.follow:
            if c.i != c.j:
                c.status('诅咒')
                if c.last is not None:
                    c.delete(2 + (2 if state == 'bench_alive' else 0), [c.last])
            c.u.change('魔攻', 1)
            if c.i != c.j and c.v.hp > 0:
                c.strike(min(120, c.u.hp * 20 // 100))
            if state == 'bench_alive':
                gm = c.b.teams[gs].members[gslot]
                if c.i != c.j and c.v.hp > 0:
                    c.strike(min(120, gm.hp * 20 // 100))
                restart_follow(c.l, c.k, 1)
        else:
            if state == 'bench_alive':
                gm = c.b.teams[gs].members[gslot]
                gpet = c.g.spec[gs][gslot]
                adv = max(fx.ability(gm, gpet, '攻击'), fx.ability(gm, gpet, '魔攻'))
                dmg = min(150, adv * 12 // 100)
                if dmg > 0:
                    for idx, m in enumerate(c.b.teams[gs].members):
                        if idx != gslot and m.hp > 0:
                            if idx == c.b.teams[gs].active:
                                if c.i != c.j:
                                    c.strike(dmg)
                            else:
                                m.lose(min(max(0, m.hp - 1), dmg))

    def skill_3793(self, c):
        if c.i != c.j:
            c.delete(1)
        state, gs, gslot = self._ghost_state(c.g, c.i)
        empty_slots = [idx for idx, v in enumerate(c.own) if v == 0]
        c.restore(1, exclude=c.k)
        if state == 'bench_alive':
            gm = c.b.teams[gs].members[gslot]
            c.power += gm.maximum * 20 // 100
            neg_cnt = 0
            for k, v in list(gm.stages.items()):
                if v < 0:
                    gm.change(k, mode='invert', force=True)
                    neg_cnt += 1
            if c.i != c.j and neg_cnt > 0:
                c.delete(min(2, (neg_cnt + 1) // 2))
            if empty_slots:
                gpp = c.g.pp[gs][gslot]
                top_g = max(range(len(gpp)), key=lambda i: (gpp[i], -i))
                if gpp[top_g] > 0:
                    c.g.change_pp(gs, -gpp[top_g], slots=[top_g], member=gslot, allow_protected=True)
                    c.restore(1, slots=empty_slots)
            g_empty = sum(1 for v in c.g.pp[gs][gslot] if v == 0)
            c.l['_jihun_pending_pct'] = 10 + 10 * g_empty
        elif state == 'dead':
            c.field('迷雾', 3, True)
            if c.i != c.j and c.v.hp > 0:
                reset(c.v, force=True, bypass_lock=True)

    def on_post_follow_clear(self, c):
        pending = c.l.pop('_jihun_pending_pct', 0)
        if pending > 0:
            c.l['jihun_next_up_pct'] = pending

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('local', {}).get('jinzhi_modian', -1) >= game.turn:
            out.append('禁制魔典')
        return out

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        ref = self._ghost_ref(game, owner_side)
        if ref == [foe_side, foe_slot]:
            return ['幽魂']
        return []
