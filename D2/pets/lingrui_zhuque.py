"""灵瑞朱雀 (pet_id=3031) — 火/翼，单血脉：雀羽朱印 (40)。"""
from pets.base import PetPlugin, positive, cleanse, reset
from rules28 import ENV


class LingruiZhuquePlugin(PetPlugin):
    name = '灵瑞朱雀'
    crest = ('火', '翼', '雀羽朱印')
    default_skills = (2891, 2892, 2893, 2894)
    self_target_skills = frozenset({2891})
    protected_skills = frozenset({2891})
    independent_skills = {2892: ('效果',), 2894: ('效果',)}

    skill_tips = {
        '南陆祺光': '净化全队异常，连用递减回血；5 回合免控、降队友波及 30% 并限伤（最低 120）；首回合回本技 PP（首用回满），防控每回合耗 1 PP 获 1 层火羽并回血。PP 免疫删除。',
        '丹羽燎空': '召暴晒 6 回合，全体存活回血并回其他技 1 PP；火羽转敌天火并回南陆祺光等额 PP，命中追固伤；攻击新目标删全 1 PP。非连用同技必中。',
        '鹑火伏辰': '暴晒追固伤否则增威；删全 PP 并重置双方正面（有天火强制且增威），威力后追固伤获等量护盾并清天火；血脉强化且总印>=5 视为神火系。必中。',
        '珠星垂影': '恐惧删上回合 PP，命中致盲 3 次并召疾风（失败+1 魔攻）；+1 魔攻；总印>=5 必中免负并回非南陆技能 1 PP；血脉强化增威 30。',
    }

    def on_enter(self, game, side, old, turn):
        _, mem = game.info(side)
        dead_cnt = sum(1 for m in game.battle.teams[side].members if m.hp <= 0)
        if not mem.get('zhuque_entered'):
            mem['zhuque_entered'] = True
            mem['last_entry_dead'] = dead_cnt
        else:
            prev_dead = mem.get('last_entry_dead', 0)
            if dead_cnt > prev_dead:
                loc = mem.setdefault('local', {})
                loc['zhuque_empowered'] = True
                loc['zhuque_dead_diff'] = min(3, dead_cnt - prev_dead)
            mem['last_entry_dead'] = dead_cnt

    def on_exit(self, game, side, exiting_slot, pet, mem):
        game.battle.teams[side].members[exiting_slot].defence.pop('splash_reduction', None)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'nanlu_active':
            game.battle.teams[side].front.defence.pop('splash_reduction', None)

    def on_duration_tick(self, game, side, pet, mem, key, left_after, slot, emit):
        if key == 'nanlu_active':
            self._tick_nanlu(game, side, pet, mem)

    def _tick_nanlu(self, game, side, pet, mem):
        nanlu_slot = next((idx for idx, s in enumerate(pet.skills) if s.sid == 2891), None)
        if nanlu_slot is None:
            return
        cur_pp = game.pp[side][game.battle.teams[side].active][nanlu_slot]
        if cur_pp > 0:
            game.change_pp(side, -1, slots=[nanlu_slot], allow_protected=True)
            ff = min(5, mem.get('fire_feather', 0) + 1)
            mem['fire_feather'] = ff
            game.heal(side, 10 * ff)

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if loc.get('nanlu_active', -1) >= game.turn:
            ff = mem.get('fire_feather', 0)
            dead_fw = sum(
                1 for idx, m in enumerate(game.battle.teams[side].members)
                if m.hp <= 0 and {'火', '翼'} & set(game.spec[side][idx].types)
            )
            lim = max(120, 200 - 10 * ff + 10 * dead_fw)
            cap = lim if cap is None else min(cap, lim)
        return n, cap

    def on_attack_power(self, cast, hit_power):
        if cast.p.awake and cast.l.get('zhuque_empowered'):
            hit_power += 10 * cast.l.get('zhuque_dead_diff', 0)
        return hit_power

    def on_attack_params(self, cast):
        if cast.key == 2893 and cast.p.awake and cast.l.get('zhuque_empowered'):
            total_marks = cast.m.get('fire_feather', 0) + cast.n.get('sky_fire', 0)
            if total_marks >= 5:
                return {'skill_element': '神火'}
        return {}

    def on_check_certain(self, cast, certain):
        if cast.key == 2892:
            if cast.r.get('previous_selected') != cast.g.selected[cast.j]:
                return True
        elif cast.key == 2894:
            if cast.m.get('fire_feather', 0) + cast.n.get('sky_fire', 0) >= 5:
                return True
        return certain

    def on_cast_passive(self, c):
        if not c.p.awake:
            return
        if c.s.targets_enemy and c.key != 2891:
            nanlu_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 2891), None)
            if nanlu_slot is not None:
                ff = c.m.get('fire_feather', 0)
                if c.own[nanlu_slot] + ff < 5:
                    c.delete(1)
                    c.g.change_pp(c.i, 1, slots=[nanlu_slot], allow_protected=True)
                    c.restore(1, slots=[c.k])
        if c.s.category != '变化' and c.g.common_field() in ENV and c.u.hp > 0:
            heal_amt = max(0, 50 - 10 * c.m.get('fire_feather', 0))
            if heal_amt > 0:
                c.heal(heal_amt)

    def on_skill(self, c, sid):
        ff = c.m.get('fire_feather', 0)
        sf = c.n.get('sky_fire', 0)
        if sid == 2891:
            for m in c.a.members:
                if m.hp > 0:
                    if '睡眠' in m.ticks:
                        m.deep_sleep = False
                    m.ticks.clear()
            streak = c.l.get('nanlu_streak', 0) if c.l.get('previous_cast') == c.k else 0
            c.l['nanlu_streak'] = streak + 1
            c.heal(max(180, 330 - 50 * streak))
            c.extend_sustain('immune', 5)
            c.sustain('nanlu_active', 5)
            c.u.defence['splash_reduction'] = 30
            if not c.m.get('nanlu_first_used'):
                c.m['nanlu_first_used'] = True
                c.g.change_pp(c.i, c.s.pp - c.own[c.k], slots=[c.k], allow_protected=True)
            else:
                c.g.change_pp(c.i, 1, slots=[c.k], allow_protected=True)
            self._tick_nanlu(c.g, c.i, c.p, c.m)
        elif sid == 2892:
            c.field('暴晒', 6)
            heal_amt = min(300, (c.u.maximum - c.u.hp) * 30 // 100 + 30 * ff)
            for m in c.a.members:
                if m.hp > 0:
                    m.heal(heal_amt)
            others = [idx for idx, s in enumerate(c.p.skills) if s.sid not in (2891, 2892)]
            if others:
                c.restore(1, slots=others)
            if ff > 0:
                c.m['fire_feather'] = 0
                c.n['sky_fire'] = min(5, sf + ff)
                nanlu_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 2891), None)
                if nanlu_slot is not None:
                    c.g.change_pp(c.i, ff, slots=[nanlu_slot], allow_protected=True)
            if c.out.get('check', {}).get('hit') and c.v.hp > 0:
                sf_pets = sum(1 for m in c.g.memory[c.j] if m.get('sky_fire', 0) > 0)
                sf_sum = sum(m.get('sky_fire', 0) for m in c.g.memory[c.j])
                c.strike(min(200, c.v.hp * 15 // 100 + 15 * sf_pets + 5 * sf_sum))
            if not c.n.get('zhuque_seen'):
                c.n['zhuque_seen'] = True
                c.delete(1)
        elif sid == 2893:
            if c.g.common_field() == '暴晒':
                if not c.g.immune(c.j, '烧伤') and c.v.hp > 0:
                    c.strike(c.v.hp // 8)
            else:
                fw_cnt = sum(1 for idx in c.a.bench() if {'火', '翼'} & set(c.g.spec[c.i][idx].types))
                c.power += 10 * fw_cnt
            c.delete(2 if sf > 0 else 1)
            if sf > 0:
                c.power += 10 * sf
            if c.p.awake and c.l.get('zhuque_empowered') and ff + sf >= 5:
                pass  # handled in on_attack_params
        elif sid == 2894:
            c.status('恐惧')
            prev_slot = c.r.get('previous_cast')
            if prev_slot is not None:
                c.delete(3 + sf, slots=[prev_slot])
            pos_sum = sum(positive(c.u).values())
            if pos_sum > 0:
                c.power += max(0, 40 - 10 * pos_sum)
            if c.u.stages.get('魔攻', 0) < 1:
                c.u.change('魔攻', 1)
            if c.out.get('check', {}).get('hit'):
                old_blind = c.r.pop('zhuxing_blind_slot', None)
                if old_blind is not None:
                    c.n.get('blind', {}).pop(old_blind, None)
                foe_sel = c.g.selected[c.j]
                if foe_sel is not None:
                    c.n.setdefault('blind', {})[str(foe_sel)] = 3
                    c.r['zhuxing_blind_slot'] = str(foe_sel)
                if not c.field('疾风', 1) and c.u.stages.get('魔攻', 0) < 2:
                    c.u.change('魔攻', 1)
            if ff + sf >= 5:
                c.sustain('negative', 1)
                c.u.immune_down = True
                non_nanlu = [idx for idx, s in enumerate(c.p.skills) if s.sid != 2891]
                if any(c.own[idx] > 0 for idx in non_nanlu):
                    c.restore(1, slots=non_nanlu)
                if c.p.awake and c.l.get('zhuque_empowered'):
                    c.power += 30
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 2893 and c.v.hp > 0:
            sf = c.n.get('sky_fire', 0)
            force = sf > 0
            before_levels = sum(positive(c.u).values()) + sum(positive(c.v).values())
            reset(c.u, force=force)
            reset(c.v, force=force)
            after_levels = sum(positive(c.u).values()) + sum(positive(c.v).values())
            cleared_levels = max(0, before_levels - after_levels)
            dmg = min(150, 40 + 10 * sf + 20 * cleared_levels)
            c.strike(dmg)
            c.u.shield = dmg
            c.n['sky_fire'] = 0

    def status_badges(self, game, side, slot, mem):
        ff = mem.get('fire_feather', 0)
        return [f'火羽 {ff}'] if ff > 0 else []

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        sf = game.memory[foe_side][foe_slot].get('sky_fire', 0)
        return [f'天火 {sf}'] if sf > 0 else []
