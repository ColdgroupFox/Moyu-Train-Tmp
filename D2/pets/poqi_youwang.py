"""破启幽王 (pet_id=2806) — 幽灵，无血脉。"""
from math import ceil
from pets.base import PetPlugin, cleanse, cleanse_status, reset, reset_all


class PoqiYouwangPlugin(PetPlugin):
    name = '破启幽王'
    crest = ('幽灵', '轮回阵', '破启')
    talent_override = ('无血脉', 0)
    default_skills = (2429, 2432, 2430, 2431)
    self_target_skills = frozenset({2429})
    repeat_skills = {2431: 2}

    skill_tips = {
        '轮回阵': '净化并强制重置自身强化，回 75% 基础魔攻血（溢出 30% 加盾上限 400），闪避后手；召迷雾 6 回合（提速 120）；6 回合免控免负全队锁强、每回合加盾、禁双方概率暴击并受致命删全 PP 锁血回 75%。',
        '永夜临': '召迷雾 99 回合（失败 1 回合免控），净化并重置敌正面，删敌全技（上限 4），追固伤加盾；4 层法阵清印强制重置并回全技 2 PP。必中。',
        '凝灵击': '按阵亡队友增威，混乱并赋法阵，波及敌最高血场下并按比例删本回合与上回合 PP；3/4 层回轮回阵 PP 并 4 层全体波及。必中。',
        '堕魂咒': '连发 3 回合：首回合回 30% 魔攻血并诅咒禁敌回血（敌 2 空 PP 追 9999）；每回合队友回血增威；后续 PP 损>=8 视 2 级魔攻否则回血。首回合 miss 仍回血。',
    }

    @staticmethod
    def _add_shield(u, amt):
        if amt > 0:
            u.shield = min(400, u.shield + amt)

    def no_random_crit(self, cast):
        return cast.l.get('lunhui_active', -1) >= cast.turn

    def defend_no_random_crit(self, cast):
        return cast.r.get('lunhui_active', -1) >= cast.turn

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem.get('local', {})
        if loc.get('lunhui_active', -1) >= game.turn:
            foe_side = 1 - side
            cnt = sum(1 for p in game.spec[foe_side] if {'幽灵', '恶魔'} & set(p.types))
            self._add_shield(game.battle.teams[side].front, pet.magic * 10 // 100 + 10 * cnt)
        slot = game.battle.teams[side].active
        cur_sum = sum(game.pp[side][slot])
        loc['poqi_pp_loss'] = max(0, loc.get('poqi_prev_pp_sum', cur_sum) - cur_sum)
        loc['poqi_prev_pp_sum'] = cur_sum

    def on_segment_rescue(self, game, side, defender, mem, saved):
        loc = mem.get('local', {})
        if loc.get('lunhui_active', -1) >= game.turn:
            if loc.get('lunhui_pending_revive'):
                game.battle.teams[side].front.hp = 1
                return True
            slot = game.battle.teams[side].active
            non_empty = sum(1 for pp in game.pp[side][slot] if pp > 0)
            if non_empty >= 3:
                game.battle.teams[side].front.hp = 1
                loc['lunhui_pending_revive'] = True
                saved.append('轮回续命')
                return True
        return False

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.get('local', {})
        if loc.get('lunhui_pending_revive') and getattr(game, '_segment_enemy_skill', False) and result.get('output', 0) > 0:
            front = game.battle.teams[side].front
            if front.hp > 0:
                loc.pop('lunhui_pending_revive', None)
                for idx, s in enumerate(defender.skills):
                    game.change_pp(side, -(s.pp * 75 // 100), slots=[idx])
                game.heal(side, front.maximum * 75 // 100)

    def on_check_certain(self, cast, certain):
        if cast.key == 2431 and cast.follow:
            return True
        return certain

    def on_attack_params(self, cast):
        if cast.key == 2431 and cast.follow and cast.l.get('poqi_pp_loss', 0) >= 8:
            return {'atk_stage_override': 2}
        return {}

    def on_cast_miss(self, c):
        if c.key == 2431 and not c.follow:
            c.heal(c.p.magic * 30 // 100)
            c.l['follow'] = [x for x in c.l.get('follow', []) if x != c.k]

    def on_post_follow_clear(self, c):
        if not c.follow and c.u.hp > 0 and c.l.get('lunhui_active', -1) >= c.turn and c.key in (2430, 2431, 2432):
            c.g.change_pp(c.i, -1, slots=[c.k])

    def on_skill(self, c, sid):
        if sid == 2429:
            cleanse(c.u)
            reset_all(c.u, force=True, bypass_lock=True)
            c.heal(c.p.magic * 75 // 100)
            ov = getattr(c.g, 'last_heal_overflow', 0)
            if ov > 0:
                self._add_shield(c.u, ov * 30 // 100)
            c.l['later'] = max(c.turn, c.l.get('later', -1))
            ok = c.field('迷雾', 6, True)
            c.u.modify('lunhui_spd', '基础提升', '速度', 120, 1 if ok else 6)
            c.extend_sustain('immune', 6)
            c.sustain('negative', 6)
            c.u.immune_down = True
            c.sustain('lunhui_active', 6)
            for k in ('攻击', '魔攻', '防御', '魔防', '速度', '命中', '闪避'):
                c.a.lock_stage(k, duration=6, source=f'{c.i}/{c.a.active}/2429')
        elif sid == 2432:
            if not c.field('迷雾', 99):
                c.extend_sustain('immune', 1)
            hit_4 = False
            if c.i != c.j:
                fz = c.r.get('fazhen', 0) + 1
                hit_4 = fz >= 4
                c.r['fazhen'] = 0 if hit_4 else fz
            cleared_st = cleanse_status(c.u)
            neg_cnt = sum(1 for v in c.u.stages.values() if v < 0)
            c.u.cleanse_down(force=True)
            bad_cnt = cleared_st + neg_cnt
            if bad_cnt > 0:
                c.heal(80 * bad_cnt)
            if c.i != c.j:
                before_pos = sum(v for v in c.v.stages.values() if v > 0)
                reset(c.v, force=hit_4, bypass_lock=hit_4)
                after_pos = sum(v for v in c.v.stages.values() if v > 0)
                cleared_pos = max(0, before_pos - after_pos)
                del_amt = min(4, 1 + bad_cnt + cleared_pos + (1 if hit_4 else 0))
                c.delete(del_amt)
                dmg = min(300, c.v.hp * 25 // 100)
                if dmg > 0 and c.v.hp > 0:
                    c.strike(dmg)
                    if c.u.hp > 0:
                        self._add_shield(c.u, dmg)
            if hit_4:
                c.restore(2)
            if c.l.get('lunhui_active', -1) >= c.turn and c.u.hp > 0:
                alive_foe = sum(1 for m in c.b.teams[1 - c.i].members if m.hp > 0)
                self._add_shield(c.u, c.p.magic * 10 // 100 + 5 * alive_foe)
        elif sid == 2430:
            dead_cnt = sum(1 for m in c.a.members if m.hp <= 0)
            c.power += min(100, 25 * dead_cnt)
            if c.i != c.j:
                c.status('混乱')
                fz = c.r.get('fazhen', 0) + 1
                c.r['fazhen'] = fz
                in_lh = c.l.get('lunhui_active', -1) >= c.turn
                bench_foe = c.d.bench()
                if bench_foe:
                    tgt = max(bench_foe, key=lambda idx: (c.d.members[idx].hp, -idx))
                    mate = c.d.members[tgt]
                    sp_dmg = c.v.maximum * (25 if in_lh else 20) // 100
                    mate.lose(min(max(0, mate.hp - 1), sp_dmg))
                rate = 10 + 5 * fz
                foe_sel = c.g.selected[c.j]
                foe_prev = c.r.get('previous_cast')
                if foe_sel is not None and foe_prev is not None and foe_sel == foe_prev:
                    max_pp = c.q.skills[foe_sel].pp
                    c.delete(min(ceil(max_pp * 0.35), 2 * ceil(max_pp * rate / 100)), slots=[foe_sel])
                else:
                    if foe_sel is not None:
                        c.delete(ceil(c.q.skills[foe_sel].pp * rate / 100), slots=[foe_sel])
                    if foe_prev is not None:
                        c.delete(ceil(c.q.skills[foe_prev].pp * rate / 100), slots=[foe_prev])
                lh_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 2429), None)
                if fz == 3 and lh_slot is not None and c.own[lh_slot] <= 0:
                    c.restore(1, slots=[lh_slot])
                elif fz >= 4:
                    c.r['fazhen'] = 0
                    if lh_slot is not None:
                        c.restore(1, slots=[lh_slot])
                    c.splash(c.v.maximum * 25 // 100)
        elif sid == 2431:
            if not c.follow:
                c.heal(c.p.magic * 30 // 100)
                if c.i != c.j:
                    res = c.g.apply_status(c.j, '诅咒', source=c.i)
                    c.log('诅咒', result=res)
                    if c.first:
                        c.r['blocked'] = max(c.r.get('blocked', -1), c.turn)
                    if res in ('已记录', '已刷新'):
                        foe_empty = sum(1 for pp in c.g.pp[c.j][c.d.active] if pp <= 0)
                        if foe_empty >= 2 and c.v.hp > 0:
                            c.strike(9999)
            else:
                if c.l.get('poqi_pp_loss', 0) < 8:
                    c.heal(c.p.magic * 12 // 100)
            ally_heal = c.p.magic * 12 // 100
            for idx in c.a.bench():
                c.a.members[idx].heal(ally_heal)
            foe_side = 1 - c.i
            foe_u = c.b.teams[foe_side].front
            foe_loc = c.g.info(foe_side)[1].get('local', {})
            c.power += min(120, (foe_u.maximum - foe_u.hp) * 20 // 100)
            if c.l.get('lunhui_active', -1) >= c.turn:
                c.power += 15 * foe_loc.get('fazhen', 0)
        else:
            super().on_skill(c, sid)

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        fz = game.memory[foe_side][foe_slot].get('local', {}).get('fazhen', 0)
        return [f'法阵 {fz}'] if fz > 0 else []
