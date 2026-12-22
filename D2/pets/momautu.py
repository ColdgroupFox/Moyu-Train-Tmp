"""谟玛乌图插件（血脉：衡平法则）。"""
from extensions214 import clear_board, cast_ground, adjust_board
import status_core
from phases import restart_follow
from segments import segment
from pets.base import PetPlugin, cleanse, positive, reset_all


class MomautuPlugin(PetPlugin):
    name = '谟玛乌图'
    default_skills = (3117, 3118, 3119, 3120)
    skill_pool = (3117, 3118, 3119, 3120, 1768, 2209)
    self_target_skills = frozenset({3117})
    protected_skills = frozenset({3117, 3118})
    independent_skills = {3120: ('效果',)}
    taishan_heal_pct = 20
    crest = (
        '#ffe580',
        '#8a5d1c',
        'M24 4v40M10 14h28M10 14l-5 12h10ZM38 14l-5 12h10ZM14 40h20',
    )
    skill_tips = {
        '断狱': '净化异常回 35%，免控召沃土 5 回合；首次使用禁敌本回合技回 PP 5 回合（尝试回复为己回血）；为慎刑回/清 PP 并终止慎刑免负面。免删仅慎刑/血脉可回。',
        '慎刑': '净化 4 回合免控免负；按敌已损精力增威并回 50% 威伤血（连用减半）；召/替/延曙光并删敌全技 PP；为断狱回/清 PP。必中免删。',
        '还仇': '低血必中；恐惧删全技 PP，按双方血差增威；借敌正面双攻/自身负面双防；有负净负，受伤回还仇晓谕 PP 且低血回至等血，否则自损 50% 威伤删全技 PP；未连用下回合先手-1。',
        '晓谕': '连发 2 回合；首回合记环境强置自身视物攻回 100% 威伤血；后续同型增威连发、异型清场锁定；连用偶数次驱逐对手，累计 3 次进入失稳（受先手攻击被驱逐）。miss 仍生效。',
    }

    @staticmethod
    def _slot_of(pet, sid):
        return next((idx for idx, s in enumerate(getattr(pet, 'skills', ())) if s.sid == sid), None)

    def _pp_pair(self, game, side, slot, pet):
        s1 = self._slot_of(pet, 3117)
        s2 = self._slot_of(pet, 3118)
        pp1 = game.pp[side][slot][s1] if s1 is not None else 3
        pp2 = game.pp[side][slot][s2] if s2 is not None else 3
        return pp1, pp2

    def _cycle_pp(self, game, side, slot, pet, target_sid, check_others=True):
        t_idx = self._slot_of(pet, target_sid)
        if t_idx is None:
            return
        pp_row = game.pp[side][slot]
        if check_others and not any(v > 0 for i, v in enumerate(pp_row) if i != t_idx):
            return
        max_pp = pet.skills[t_idx].pp
        if pp_row[t_idx] >= max_pp:
            game.change_pp(side, -max_pp, slots=[t_idx], member=slot, allow_protected=True)
        else:
            game.change_pp(side, 1, slots=[t_idx], member=slot, allow_protected=True)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        foe_loc = game.info(1 - side)[1].get('local', {})
        foe_loc.pop('no_restore_slots', None)
        foe_loc.pop('no_restore_owner', None)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'duanyu_no_restore':
            foe_loc = game.info(1 - side)[1].get('local', {})
            foe_loc.pop('no_restore_slots', None)
            foe_loc.pop('no_restore_owner', None)

    def is_pressure_immune(self, game, side, pet, mem, skill):
        return bool(pet.awake and skill.sid in (3117, 3118))

    def on_no_restore_attempt(self, game, blocked_side, blocked_slot, skill_slot, owner_side):
        owner_team = game.battle.teams[owner_side]
        front = owner_team.front
        if front.hp <= 0:
            return
        if not any(v > 0 for v in game.pp[owner_side][owner_team.active]):
            return
        rem_pp = game.pp[blocked_side][blocked_slot][skill_slot]
        pct = min(60, 5 * rem_pp)
        if pct > 0:
            game.heal(owner_side, (front.maximum - front.hp) * pct // 100)

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid == 3119 and mem.get('local', {}).get('huanchou_prio_down_turn') == game.turn:
            return -1
        return 0

    def on_check_certain(self, cast, certain):
        if cast.key == 3119 and cast.u.hp < cast.v.hp:
            return True
        return certain

    def on_attack_params(self, cast):
        params = {}
        if cast.key == 3119 and cast.i != cast.j:
            foe_pos = max((cast.v.stages.get(k, 0) for k in ('攻击', '魔攻')), default=0)
            if foe_pos > 0 and foe_pos > cast.u.stages.get('攻击', 0):
                params['atk_stage_override'] = foe_pos
            own_neg = cast.out.get('_huanchou_own_neg', 0)
            if own_neg < 0 and own_neg < cast.v.stages.get('防御', 0):
                params['def_stage_override'] = own_neg
        if cast.key == 3120 and not cast.follow and '_xiaoyu_atk' in cast.out:
            params['atk_stage_override'] = cast.out['_xiaoyu_atk']
        return params

    def on_attack_scale(self, cast):
        if cast.p.awake and not cast.follow:
            pp1, pp2 = self._pp_pair(cast.g, cast.i, cast.a.active, cast.p)
            if pp1 is not None and pp1 == pp2:
                cast.scale = cast.scale * 150 // 100

    def on_defend_scale(self, cast):
        if cast.q.awake and not str(cast.out.get('relation', '')).startswith('1/'):
            pp1, pp2 = self._pp_pair(cast.g, cast.j, cast.d.active, cast.q)
            if pp1 is not None and pp2 is not None:
                red = max(0, 50 - 10 * abs(pp1 - pp2))
                if red > 0:
                    cast.scale = cast.scale * (100 - red) // 100

    def on_cast_reaction(self, cast, hit):
        if cast.n.get('unstable') and cast.first and hit and cast.s.category != '变化' and cast.i != cast.j and cast.v.hp > 0:
            cast.log('驱逐', **cast.b.expel(cast.i, cast.j))

    def skill_3117(self, c):
        if c.u.defence.get('no_cleanse_dot'):
            for st in [k for k in c.u.ticks if k not in status_core.DOT]:
                c.u.ticks.pop(st, None)
            if '睡眠' not in c.u.ticks:
                c.u.deep_sleep = False
        else:
            if '睡眠' in c.u.ticks:
                c.u.deep_sleep = False
            c.u.ticks.clear()
        c.heal(c.u.maximum * 35 // 100)
        c.extend_sustain('immune', 5)
        c.field('沃土', 5)
        if not c.l.get('duanyu_used'):
            c.l['duanyu_used'] = True
            foe_side = 1 - c.i
            foe_sel = c.g.selected[foe_side]
            if foe_sel is not None:
                foe_loc = c.g.info(foe_side)[1]['local']
                foe_loc.setdefault('no_restore_slots', [])
                if foe_sel not in foe_loc['no_restore_slots']:
                    foe_loc['no_restore_slots'].append(foe_sel)
                foe_loc['no_restore_owner'] = c.i
                c.sustain('duanyu_no_restore', 5)
        self._cycle_pp(c.g, c.i, c.a.active, c.p, 3118, check_others=True)
        c.l.pop('negative', None)
        c.l.get('durations', {}).pop('negative', None)
        c.u.immune_down = False

    def skill_3118(self, c):
        cleanse(c.u)
        c.extend_sustain('immune', 4)
        c.sustain('negative', 4)
        c.u.immune_down = True
        c.heal(c.u.maximum * 25 // 100)
        foe_front = c.b.teams[1 - c.i].front
        c.power = 120 * (foe_front.maximum + (foe_front.maximum - foe_front.hp)) // max(1, foe_front.maximum)
        w = c.g.fields.weather
        if not w.active and not c.g.fields.environment.active:
            c.field('曙光', 3, True)
        elif w.active and w.active != '曙光':
            cast_ground(c.g, c.i, '曙光', w.rounds, c.first, force=True)
        elif w.active == '曙光':
            adjust_board(c.g, '曙光', 2)
        sg_r = c.g.fields.weather.rounds if c.g.fields.weather.active == '曙光' else 0
        if sg_r >= 3:
            c.delete(min(3, sg_r // 3))
        c.l['_shenxing_after'] = True

    def skill_3119(self, c):
        c.status('恐惧')
        has_neg = any(v < 0 for v in c.u.stages.values())
        was_hurt = c.g.hurt[c.i] > 0
        c.delete(1 + int(has_neg) + int(was_hurt))
        foe_front = c.b.teams[1 - c.i].front
        c.power += min(135, abs(c.u.hp - foe_front.hp) * 50 // 100)
        c.out['_huanchou_own_neg'] = min((c.u.stages.get(k, 0) for k in ('防御', '魔防')), default=0)
        if has_neg:
            c.u.cleanse_down(force=True)
        if was_hurt:
            if c.own[c.k] > 0:
                c.restore(1, slots=[c.k])
            slots_3120 = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3120]
            if slots_3120:
                c.restore(1, slots=slots_3120)
            if c.u.hp < foe_front.hp:
                c.heal(foe_front.hp - c.u.hp)
        elif not has_neg:
            c.l['_huanchou_self_dmg'] = True
        if c.g.fields.environment.active and c.l.get('previous_cast') != c.k:
            c.l['huanchou_prio_down_turn'] = c.turn + 1

    def skill_3120(self, c):
        if not c.follow:
            c.l['xiaoyu_env'] = c.g.fields.environment.active
            c.l['xiaoyu_start_turn'] = c.turn
            restart_follow(c.l, c.k, 1)
            cnt = reset_all(c.u, force=True)
            c.out['_xiaoyu_atk'] = min(6, cnt)
            streak = (c.l.get('xiaoyu_streak', 0) + 1) if c.l.get('previous_cast') == c.k else 1
            c.l['xiaoyu_streak'] = streak
            if streak % 2 == 0 and c.i != c.j:
                c.log('驱逐', **c.b.expel(c.i, c.j))
                c.m['xiaoyu_expel_cnt'] = c.m.get('xiaoyu_expel_cnt', 0) + 1
                if c.m['xiaoyu_expel_cnt'] >= 3:
                    c.m['unstable'] = True
            c.l['_xiaoyu_first_after'] = True
        else:
            step = c.turn - c.l.get('xiaoyu_start_turn', c.turn) + 1
            opp = 1 - c.i
            opp_pet = c.g.info(opp)[0]
            own_sel = c.g.selected[c.i]
            foe_sel = c.g.selected[opp]
            same_type = own_sel is not None and foe_sel is not None and (c.p.skills[own_sel].category == '变化') == (opp_pet.skills[foe_sel].category == '变化')
            if same_type:
                c.power += min(75, 25 * step)
                c.l.setdefault('follow', []).append(c.k)
            else:
                rec_env = c.l.get('xiaoyu_env', '')
                if rec_env and c.g.fields.environment.active == rec_env:
                    if clear_board(c.g, '非双指定或双锁'):
                        c.field('锁定', step)
                if step >= 3:
                    c.delete(1)
                    c.restore(2, slots=[c.k])

    def on_cast_after(self, c):
        if c.key == 3118 and c.l.pop('_shenxing_after', False):
            if c.l.get('previous_cast') != c.k and c.output > 0 and c.u.hp > 0:
                c.heal(min(300, c.output * 50 // 100))
            self._cycle_pp(c.g, c.i, c.a.active, c.p, 3117, check_others=True)
        if c.key == 3119 and c.l.pop('_huanchou_self_dmg', False):
            if c.output > 0 and c.u.hp > 1:
                self_req = min(max(0, c.u.hp - 1), c.output * 50 // 100)
                if self_req > 0:
                    res = segment(c.g, c.i, self_req, source=c.i, skill_element='土', enemy_skill=False)
                    if res.get('output'):
                        c.g.recover(False, c.i)
            c.restore(-1)
        if c.key == 3120 and c.l.pop('_xiaoyu_first_after', False) and c.output > 0 and c.u.hp > 0:
            c.heal(c.output)

    def on_cast_passive(self, c):
        if c.s.element == '土' and c.key != 3117:
            self._cycle_pp(c.g, c.i, c.a.active, c.p, 3117, check_others=False)
        elif c.s.element == '光' and c.key != 3118:
            self._cycle_pp(c.g, c.i, c.a.active, c.p, 3118, check_others=False)

    def status_badges(self, game, side, slot, mem):
        return ['失稳'] if mem.get('unstable') else []
