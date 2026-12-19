"""玄光锦瑶 (pet_id=3260) — 光/萌，单血脉：憩倚苍筠 (96)。"""
from math import ceil
from pets.base import PetPlugin, positive, cleanse


class XuanguangJinyaoPlugin(PetPlugin):
    name = '玄光锦瑶'
    crest = ('光', '萌', '憩倚苍筠')
    default_skills = (3480, 3481, 3482, 3483)
    skill_pool = default_skills + (3484, 1147, 2499, 1632)
    innate_immunities = frozenset({'睡眠', '迷惑'})
    self_target_skills = frozenset({3480})
    repeat_skills = {3481: 3}

    skill_tips = {
        '玄林曦照': '净化回 50% 血（<=100 血额外+150 盾），免控并召曙光 6 回合；期间按低血队友数减伤（上限 110），回血效果<100% 时威力视+1 魔攻，阵亡为存活队友回血。',
        '绮光散蕤': '连发 4 回合：首回合自损场下 150 血并按实际损血均分敌全体固伤（上限 200）；后续回合按低血队友数与魔攻追固伤，敌用首回合技能则删 2 PP 并+1 魔攻。必中。',
        '茸华锦簇': '迷惑（被免疫恐惧），删全技 1 PP 回其他 1 PP，为最低未满队友回血（满则删量+1 且威力前追溢出固伤）；睡意>清醒非强制重置敌正面，失败自损（不吃玄林减伤）转强制并加固伤。必中。',
        '朱颜似瑶': '按低血队友数增威，睡意<清醒倒置自身负面，+1 魔攻；删最近 3 PP，对敌最高血队友造 120 固伤并吸半血，不足 120 则敌魔防非强制置-1 并补足固伤。miss 无效。',
        '萌态可掬': '为存活队友回 60 血，1 回合免控并赋下只登场队友 100 盾；按双防比虚弱对手 30% 威伤或固伤（立即换下持续至敌换下）；睡意=5 令敌下只上场束缚；睡意=0 且清醒>0 则+1 魔攻且下次主动威力先手+1 威伤+30%。必中。',
    }

    @staticmethod
    def _bench_hp_sum(team):
        return sum(m.hp for idx, m in enumerate(team.members) if idx != team.active and m.hp > 0)

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if not pet.awake or owner_side != target_side:
            return 0, 0, False
        loc = mem.get('local', {})
        aw = loc.get('awake_val', 0)
        sl = loc.get('sleep_val', 0)
        if sl > aw:
            return 25, 0, False
        if sl < aw:
            return 0, 25, False
        return 0, 0, False

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if loc.get('xuanlin_active', -1) >= game.turn and not getattr(game, '_skip_xuanlin_red', False):
            team = game.battle.teams[side]
            low_cnt = sum(1 for idx in team.bench() if team.members[idx].hp * 2 < team.members[idx].maximum)
            red = min(110, 70 + 10 * low_cnt)
            n = max(1, n - red)
        return n, cap

    def on_ko(self, game, side, slot, pet, mem, emit):
        loc = mem.get('local', {})
        if loc.get('xuanlin_active', -1) >= game.turn:
            front = game.battle.teams[side].front
            amt = 120 + 30 * max(0, front.stages.get('魔攻', 0))
            for idx in game.battle.teams[side].bench():
                game.battle.teams[side].members[idx].heal(amt)

    def on_attack_params(self, cast):
        if cast.s.magic and cast.l.get('xuanlin_active', -1) >= cast.turn:
            import pets
            up = 0
            down = cast.g.battle.healing[cast.i].reduction
            immune_down = False
            for owner_side in (cast.i, 1 - cast.i):
                op, om = cast.g.info(owner_side)
                pl = pets.get_plugin(op.name)
                if pl is not None:
                    u, d, imm = pl.on_heal_rate(cast.g, owner_side, cast.i, op, om)
                    up += u
                    down += d
                    immune_down = immune_down or imm
            red = cast.l.get('reduction')
            if red and red[1] >= cast.turn:
                down += red[0]
            down += sum(cast.u.rates('减疗'))
            if immune_down or cast.u.has_buff('免疫减疗'):
                down = 0
            field = cast.g.board.local(cast.i)
            if field == '瘴气':
                rate = 50
            elif field == '乐园':
                rate = 150
            else:
                rate = (100 + up) * max(0, 100 - min(100, down)) // 100
            if rate < 100:
                return {'atk_stage_override': min(6, cast.u.stages.get('魔攻', 0) + 1)}
        return {}

    def priority_bonus(self, game, side, pet, mem, skill):
        if mem.get('local', {}).get('mengtai_next_power_buff') and skill.category != '变化':
            return 1
        return 0

    def on_attack_scale(self, cast):
        if not cast.follow and cast.s.category != '变化' and cast.l.get('mengtai_next_power_buff'):
            cast.scale = cast.scale * 130 // 100

    def on_cast_after(self, c):
        if not c.follow and c.s.category != '变化':
            c.l.pop('mengtai_next_power_buff', None)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        loc = mem.get('local', {})
        tgt = loc.get('mengtai_weak_target')
        if tgt is not None and loc.get('mengtai_cast_turn') == game.turn - 1:
            fs, fslot = tgt
            ft = game.battle.teams[fs]
            if ft.active == fslot:
                floc = game.memory[fs][fslot].get('local', {})
                key = loc.get('mengtai_weak_key')
                if key and key in floc:
                    floc[key]['perm'] = True
                    floc.pop('mengtai_weak_timer', None)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'mengtai_weak_timer':
            loc = mem.get('local', {})
            tgt = loc.pop('mengtai_weak_target', None)
            wkey = loc.pop('mengtai_weak_key', None)
            if tgt is not None and wkey:
                fs, fslot = tgt
                ft = game.battle.teams[fs]
                if ft.active == fslot:
                    floc = game.memory[fs][fslot].get('local', {})
                    w = floc.get(wkey)
                    if w and not w.get('perm'):
                        floc.pop(wkey, None)

    def on_cast_passive(self, c):
        if not c.p.awake or c.u.hp <= 0:
            return
        cur_sum = self._bench_hp_sum(c.a)
        if not c.l.get('qiyi_inited'):
            c.l['qiyi_inited'] = True
            bench_alive = len(c.a.bench())
            init_val = ceil(bench_alive * 0.5)
            c.l['awake_val'] = init_val
            c.l['sleep_val'] = init_val
            c.l['last_bench_hp_sum'] = cur_sum
            if init_val > 0:
                c.g.heal(c.i, init_val, source='真实回血')
        else:
            prev_sum = c.l.get('last_bench_hp_sum', cur_sum)
            c.l['last_bench_hp_sum'] = cur_sum
            old_sl = c.l.get('sleep_val', 0)
            new_sl = old_sl
            if cur_sum < prev_sum:
                new_sl = min(5, old_sl + 1)
            elif cur_sum > prev_sum:
                new_sl = max(0, old_sl - 1)
            if new_sl != old_sl:
                c.l['sleep_val'] = new_sl
                if new_sl > 0:
                    c.g.heal(c.i, new_sl, source='真实回血')

    def on_skill(self, c, sid):
        if sid == 3480:
            low_hp = c.u.hp <= 100
            cleanse(c.u)
            c.heal(c.u.maximum * 50 // 100)
            if low_hp:
                c.u.shield += 150
            c.extend_sustain('immune', 6)
            c.sustain('xuanlin_active', 6)
            c.field('曙光', 6)
        elif sid == 3481:
            foe_side = 1 - c.i
            foe_sel = c.g.selected[foe_side]
            foe_spec = c.g.info(foe_side)[0]
            if not c.follow:
                c.l['qiguang_foe_sid'] = foe_spec.skills[foe_sel].sid if foe_sel is not None else None
                total_lost = 0
                for idx in c.a.bench():
                    m = c.a.members[idx]
                    lost = m.lose(min(max(0, m.hp - 1), 150))
                    total_lost += lost
                foe_alive = sum(1 for m in c.b.teams[foe_side].members if m.hp > 0)
                if c.i != c.j and foe_alive > 0 and total_lost > 0:
                    per = min(200, total_lost // foe_alive)
                    if per > 0:
                        if c.v.hp > 1:
                            from segments import segment
                            segment(c.g, c.j, per, source=c.i, mercy=True)
                        for idx in c.d.bench():
                            m = c.d.members[idx]
                            m.lose(min(max(0, m.hp - 1), per))
            else:
                low_cnt = sum(1 for idx in c.a.bench() if c.a.members[idx].hp * 2 < c.a.members[idx].maximum)
                dmg = 50 + 20 * low_cnt + 10 * max(0, c.u.stages.get('魔攻', 0))
                if c.i != c.j and c.v.hp > 0:
                    c.strike(dmg)
                rec_sid = c.l.get('qiguang_foe_sid')
                if c.i != c.j and foe_sel is not None and rec_sid is not None and foe_spec.skills[foe_sel].sid == rec_sid:
                    c.delete(2, slots=[foe_sel])
                    c.u.change('魔攻', 1)
        elif sid == 3482:
            if c.i != c.j:
                res = c.g.apply_status(c.j, '迷惑', source=c.i)
                c.log('迷惑', result=res)
                if res == '免疫':
                    c.status('恐惧')
            del_all = 1
            c.restore(1, exclude=c.k)
            not_full = [idx for idx in c.a.bench() if c.a.members[idx].hp < c.a.members[idx].maximum]
            if not_full:
                tgt_idx = min(not_full, key=lambda idx: (c.a.members[idx].hp, idx))
                mate = c.a.members[tgt_idx]
                heal_req = min(200, 50 + (c.u.maximum - c.u.hp) * 40 // 100 + 30 * max(0, c.u.stages.get('魔攻', 0)))
                actual = mate.heal(heal_req)
                if mate.hp >= mate.maximum:
                    del_all += 1
                    overflow = max(0, heal_req - actual)
                    if c.i != c.j and c.v.hp > 0:
                        c.strike(50 + overflow * 150 // 100)
            if c.i != c.j:
                c.delete(del_all)
            if c.i != c.j and c.l.get('sleep_val', 0) > c.l.get('awake_val', 0) and c.v.hp > 0:
                foe_pos = positive(c.v)
                pos_cnt = len(foe_pos)
                pos_sum = sum(foe_pos.values())
                self_loss = 0
                if pos_cnt > 0:
                    for k in list(foe_pos):
                        c.v.change(k, mode='reset', force=False)
                    if positive(c.v):
                        raw_self = c.u.maximum * 5 * pos_sum // 100
                        c.g._skip_xuanlin_red = True
                        try:
                            from segments import segment
                            res_self = segment(c.g, c.i, raw_self, source=c.i, mercy=True)
                            self_loss = res_self.get('hp_loss', 0)
                        finally:
                            c.g._skip_xuanlin_red = False
                        for k in list(positive(c.v)):
                            c.v.change(k, mode='reset', force=True, bypass_lock=True)
                dmg = min(150, 30 + 20 * pos_cnt + self_loss)
                if c.v.hp > 0:
                    c.strike(dmg)
        elif sid == 3483:
            low_cnt = sum(1 for idx in c.a.bench() if c.a.members[idx].hp * 2 < c.a.members[idx].maximum)
            c.power += low_cnt
            if c.l.get('sleep_val', 0) < c.l.get('awake_val', 0):
                for k, v in list(c.u.stages.items()):
                    if v < 0:
                        c.u.change(k, mode='invert', force=True, bypass_lock=True)
            c.u.change('魔攻', 1)
            if c.i != c.j:
                if c.last is not None:
                    c.delete(3, slots=[c.last])
                bench = c.d.bench()
                actual_dmg = 0
                if bench:
                    tgt = max(bench, key=lambda idx: (c.d.members[idx].hp, -idx))
                    mate = c.d.members[tgt]
                    actual_dmg = mate.lose(min(max(0, mate.hp - 1), 120))
                healed = c.heal(actual_dmg // 2) if actual_dmg > 0 else 0
                if actual_dmg < 120 and c.v.hp > 0:
                    cur_md = c.v.stages.get('魔防', 0)
                    if cur_md > -1:
                        c.v.change('魔防', -1 - cur_md, force=False)
                    c.strike(max(0, 120 - healed))
        elif sid == 3484:
            for idx in c.a.bench():
                c.a.members[idx].heal(60)
            c.extend_sustain('immune', 1)
            if c.a.shared.get('next_entry_shield', 0) < 100:
                c.a.shared['next_entry_shield'] = c.a.shared.get('next_entry_shield', 0) + 100
            if c.v.hp > 0 and c.j != c.i:
                wkey = 'power_weak' if c.p.defense >= c.p.resist else 'fixed_weak'
                c.r[wkey] = {'pct': 30, 'until': c.turn + 1, 'source': [c.i, c.a.active], 'perm': False}
                c.sustain('mengtai_weak_timer', 1)
                c.l['mengtai_weak_target'] = [c.j, c.d.active]
                c.l['mengtai_weak_key'] = wkey
                c.l['mengtai_cast_turn'] = c.turn
            sl = c.l.get('sleep_val', 0)
            aw = c.l.get('awake_val', 0)
            if sl >= 5:
                c.restore(1, exclude=c.k)
                c.b.teams[1 - c.i].next_status = '束缚'
            elif sl == 0 and aw > 0:
                c.u.change('魔攻', 1)
                c.l['mengtai_next_power_buff'] = True
        else:
            super().on_skill(c, sid)

    def status_badges(self, game, side, slot, mem):
        loc = mem.get('local', {})
        if not loc.get('qiyi_inited'):
            return []
        return [f"清醒 {loc.get('awake_val', 0)}", f"睡意 {loc.get('sleep_val', 0)}"]
