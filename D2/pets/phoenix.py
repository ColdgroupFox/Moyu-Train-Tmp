"""乾镜双凤插件（血脉：镜影涅槃）。"""
from math import ceil
from pets.base import PetPlugin, cleanse, cleanse_status, reset, reset_all


class PhoenixPlugin(PetPlugin):
    name = '乾镜双凤'
    default_skills = (2564, 2567, 2566, 2565)
    skill_pool = (2564, 2567, 2566, 2565)
    self_target_skills = frozenset({2564})
    independent_skills = {2564: ('效果',), 2566: ('效果',), 2565: ('效果',)}
    innate_immunities = frozenset({'混乱', '束缚', '烧伤', '寄生', '中毒', '剧毒', '诅咒'})
    crest = (
        '#ff9d5c',
        '#3db8ff',
        'M24 4c-4 8-12 12-12 22a12 12 0 0 0 24 0c0-10-8-14-12-22Zm-4 20 4-8 4 8-4 8Z',
    )
    skill_tips = {
        '鸾凤舞镜': '净化回 50%+50*强化绝对值总和（上限 1000），闪后手，6 回合免控免负召星云并每回合打正面强化固伤；低于 20% 血额外储等量镜影。miss 仍生效。',
        '威凤一羽': '非强制消正面按阵亡数增威；威力后追固伤、波及、回血；按敌最大 PP 总和删全技 PP；任意天气先手降敌后手威伤 50% 且 2 回合免暴。必中。',
        '麟出凤鸣': '+1 魔攻，威力后追固伤回血（天气低血提至 50%）；敌连用同技删全技 2，否则删本回合与上回合各 20% 最大 PP。后手必中，miss 仅加魔攻删 PP。',
        '昏镜重明': '恐惧（被免下回合回其他 1 PP），连用回其他 1 PP；召暴晒 5 回合视敌双防-10%；无除魔攻强化+1 双防回血，有负面强置打固伤并 2 回合限伤；同宠连用建链接。miss 仍生效。',
    }

    @classmethod
    def _get_mirror(cls, game, side, mem=None):
        shared = game.battle.teams[side].shared
        if 'phoenix_mirror' in shared:
            return shared['phoenix_mirror']
        return mem.get('mirror', 0) if mem is not None else 0

    @classmethod
    def _set_mirror(cls, game, side, val):
        game.battle.teams[side].shared['phoenix_mirror'] = val
        for idx, pet in enumerate(game.spec[side]):
            if pet.name == cls.name:
                game.memory[side][idx]['mirror'] = val

    @classmethod
    def _get_revives(cls, game, side, mem=None):
        shared = game.battle.teams[side].shared
        if 'phoenix_revives' in shared:
            return shared['phoenix_revives']
        return mem.get('mirror_revives', 0) if mem is not None else 0

    @classmethod
    def _set_revives(cls, game, side, val):
        game.battle.teams[side].shared['phoenix_revives'] = val
        for idx, pet in enumerate(game.spec[side]):
            if pet.name == cls.name:
                game.memory[side][idx]['mirror_revives'] = val

    @classmethod
    def _add_mirror(cls, game, side, front, delta):
        if delta > 0:
            new_val = min(front.maximum, cls._get_mirror(game, side) + delta)
            cls._set_mirror(game, side, new_val)

    def on_enter(self, game, side, old, turn):
        pet, _ = game.info(side)
        if pet.awake and old is not None and getattr(game, '_active_switch', False):
            self._add_mirror(game, side, game.battle.teams[side].front, 30)

    def on_use_item(self, game, side, pet, mem):
        if pet.awake:
            self._add_mirror(game, side, game.battle.teams[side].front, 30)

    def on_heal_overflow(self, game, side, pet, mem, overflow_amount, source):
        if pet.awake and source == '技能' and overflow_amount > 0:
            self._add_mirror(game, side, game.battle.teams[side].front, overflow_amount)

    def on_round_prepare(self, game, side, pet, mem):
        pass

    def on_duration_tick(self, game, side, pet, mem, key, left_after, slot, emit):
        if key == 'luanfeng':
            foe_front = game.battle.teams[1 - side].front
            if game.battle.teams[side].front.hp > 0 and foe_front.hp > 0:
                pos_levels = sum(v for v in game.battle.teams[side].front.stages.values() if v > 0)
                from segments import segment
                res = segment(game, 1 - side, 25 + 5 * pos_levels, source=side, skill_element='冰', enemy_skill=True)
                if res.get('output'):
                    game.recover(True, 1 - side)
                emit('鸾凤固伤', side, detail=res)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'hunjing_next_restore' and game.battle.teams[side].front.hp > 0:
            excl = next((idx for idx, s in enumerate(pet.skills) if s.sid == 2565), None)
            game.change_pp(side, 1, exclude=excl)

    def on_defend_params(self, cast):
        if cast.q.awake:
            rev = self._get_revives(cast.g, cast.j, cast.n)
            if rev > 0:
                return {'def_pct': max(10, 100 - 10 * rev)}
        return {}

    def on_attack_params(self, cast):
        if cast.l.get('hunjing_def_down', -1) >= cast.turn:
            return {'foe_def_pct': 90}
        return {}

    def on_attack_scale(self, cast):
        if cast.l.get('luanfeng', -1) >= cast.turn:
            own_pids = [p.pid for p in cast.g.spec[cast.i]]
            foe_pids = [p.pid for p in cast.g.spec[1 - cast.i]]
            pairs = sum(min(own_pids.count(pid), foe_pids.count(pid)) for pid in set(own_pids))
            own_m = cast.b.teams[cast.i].members
            foe_m = cast.b.teams[1 - cast.i].members
            same_alive = sum(1 for a, b in zip(own_m, foe_m) if a.hp > 0 and b.hp > 0)
            cnt = min(pairs, same_alive)
            if cnt > 0:
                cast.scale = cast.scale * (100 + 5 * cnt) // 100

    def on_defend_scale(self, cast):
        if cast.r.get('weifeng_later_half') == cast.turn and not cast.first:
            cast.scale = cast.scale * 50 // 100

    def defend_no_random_crit(self, cast):
        return cast.r.get('weifeng_no_crit', -1) >= cast.turn

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem['local']
        if loc.get('hunjing_cap_until', -1) >= game.turn:
            hc = loc.get('hunjing_cap', 9999)
            cap = hc if cap is None else min(cap, hc)
        if (defender.awake and n > 0 and getattr(game, '_segment_enemy', False)
                and loc.get('luanfeng', -1) < game.turn):
            if (all(v == 0 for v in game.pp[side][game.battle.teams[side].active])
                    and self._get_mirror(game, side, mem) > 0
                    and self._get_revives(game, side, mem) < 3):
                front = game.battle.teams[side].front
                n = max(999, front.hp + front.shield)
                cap = None
                loc['_mirror_force_turn'] = game.turn
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem['local']
        force_turn = loc.pop('_mirror_force_turn', None)
        if (loc.get('mirror_pending_revive')
                and getattr(game, '_segment_enemy_skill', False)
                and result.get('output', 0) > 0):
            front = game.battle.teams[side].front
            if front.hp > 0:
                loc.pop('mirror_pending_revive', None)
                mirror = self._get_mirror(game, side, mem)
                rev = self._get_revives(game, side, mem)
                if rev < 3:
                    self._set_mirror(game, side, 0)
                    self._set_revives(game, side, rev + 1)
                    if mirror > 0:
                        game.heal(side, mirror, source='复活')
                    cleanse_status(front)
                    if rev == 0:
                        game.change_pp(side, 2)
                    elif rev == 1:
                        game.change_pp(side, 1)
                    if force_turn == game.turn:
                        loc['invincible'] = game.turn

    def on_segment_rescue(self, game, side, defender, mem, saved):
        if not defender.awake:
            return False
        loc = mem['local']
        if loc.get('mirror_pending_revive'):
            game.battle.teams[side].front.hp = 1
            return True
        mirror = self._get_mirror(game, side, mem)
        rev = self._get_revives(game, side, mem)
        if mirror > 0 and rev < 3:
            game.battle.teams[side].front.hp = 1
            loc['mirror_pending_revive'] = True
            saved.append('镜影复生')
            return True
        return False

    def skill_2564(self, c):
        low20 = c.u.hp * 5 < c.u.maximum
        cleanse(c.u)
        foe_stages = c.b.teams[1 - c.i].front.stages
        abs_sum = sum(abs(v) for v in c.u.stages.values()) + sum(abs(v) for v in foe_stages.values())
        gain = c.heal(min(1000, c.u.maximum * 50 // 100 + 50 * abs_sum))
        if low20 and gain > 0 and c.p.awake:
            self._add_mirror(c.g, c.i, c.u, gain)
        c.l['later'] = max(c.turn, c.l.get('later', 0))
        c.extend_sustain('immune', 6)
        c.sustain('negative', 6)
        c.u.immune_down = True
        c.field('星云', 6, True)
        c.sustain('luanfeng', 6)
        if c.i != c.j and c.v.hp > 0:
            pos_levels = sum(v for v in c.u.stages.values() if v > 0)
            c.strike(25 + 5 * pos_levels)

    def skill_2567(self, c):
        if c.i != c.j:
            reset(c.v, False)
        dead_all = sum(1 for t in c.b.teams for m in t.members if m.hp <= 0)
        c.power += 5 * dead_all
        if c.i != c.j:
            max_sum = sum(s.pp for s in c.q.skills)
            if max_sum > 35:
                for idx, s in enumerate(c.q.skills):
                    c.delete(min(4, ceil(s.pp * 0.2)), [idx])
            else:
                has_2565 = any(s.sid == 2565 for s in c.p.skills)
                c.delete(2 if has_2565 else 1)
        if c.g.common_field():
            if c.first:
                c.l['weifeng_later_half'] = c.turn
            c.sustain('weifeng_no_crit', 2)
        c.l['_weifeng_after'] = True

    def skill_2566(self, c):
        if c.u.stages.get('魔攻', 0) < 3:
            c.u.change('魔攻', 1)
        foe_sel = c.g.selected[c.j]
        foe_prev = c.r.get('previous_cast')
        same_skill = foe_sel is not None and foe_prev is not None and foe_sel == foe_prev
        has_both = any(s.sid == 2565 for s in c.p.skills) and any(s.sid == 2567 for s in c.p.skills)
        if same_skill:
            if c.i != c.j:
                c.delete(2)
        elif has_both:
            if c.i != c.j:
                targets = [x for x in (foe_sel, foe_prev) if x is not None]
                for idx in set(targets):
                    c.delete(min(4, ceil(c.q.skills[idx].pp * 0.2)), [idx])
        elif c.i != c.j:
            c.l['_linchu_check_non_eff_del'] = True
        if c.out['check']['hit']:
            c.l['_linchu_after'] = True

    def on_check_certain(self, cast, certain):
        if cast.key == 2566 and not cast.first:
            return True
        return certain

    def skill_2565(self, c):
        if c.i != c.j:
            res = c.g.apply_status(c.j, '恐惧', source=c.i)
            c.log('恐惧', result=res)
            if res == '免疫':
                c.sustain('hunjing_next_restore', 1)
        if c.l.get('previous_cast') == c.k:
            c.restore(1, exclude=c.k)
        c.field('暴晒', 5, True)
        c.sustain('hunjing_def_down', 5)
        has_other = any(v != 0 for k, v in c.u.stages.items() if k != '魔攻')
        if not has_other:
            c.u.change('防御', 1)
            c.u.change('魔防', 1)
            team_hp = sum(c.a.members[idx].hp for idx in c.a.bench())
            c.heal(team_hp * 5 // 100)
        if any(v < 0 for v in c.u.stages.values()):
            abs_sum = reset_all(c.u, force=True, bypass_lock=True)
            dmg = min(400, max((c.u.maximum - c.u.hp) * (30 + 10 * abs_sum) // 100, 80 * abs_sum))
            if c.i != c.j and c.v.hp > 0 and dmg > 0:
                c.strike(dmg)
            c.l['hunjing_cap'] = c.u.maximum * max(15, 40 - 10 * abs_sum) // 100
            c.sustain('hunjing_cap_until', 2)
        if c.i != c.j and c.l.get('previous_cast') == c.k and c.l.get('hunjing_last_foe') == [c.j, c.d.active]:
            foe_pid = c.q.pid
            ally_slot = next((idx for idx, p in enumerate(c.g.spec[c.i]) if p.pid == foe_pid and c.a.members[idx].hp > 0), None)
            if ally_slot is not None:
                new_pair = [[c.i, ally_slot], [c.j, c.d.active]]
                if getattr(c.g, 'link_pair', None) != new_pair:
                    c.g.link_pair = new_pair
                    c.g.heal(c.i, 10, source='真实回血')
                    if not c.m.get('hunjing_first_link'):
                        c.m['hunjing_first_link'] = True
                        c.restore(1)
        if c.i != c.j:
            c.l['hunjing_last_foe'] = [c.j, c.d.active]

    def on_cast_after(self, c):
        if c.key == 2567 and c.l.pop('_weifeng_after', False):
            if c.i != c.j and c.v.hp > 0:
                c.strike(min(150, (c.u.maximum - c.u.hp) * 20 // 100))
            if c.output > 0:
                if c.i != c.j:
                    c.splash(min(150, c.output * 20 // 100))
                if c.u.hp > 0:
                    c.heal(c.output * 30 // 100)
        if c.key == 2566:
            if c.l.pop('_linchu_check_non_eff_del', False) and c.i != c.j and not (c.out.get('effective') and c.output > 0):
                targets = [x for x in (c.g.selected[c.j], c.r.get('previous_cast')) if x is not None]
                for idx in set(targets):
                    c.delete(min(4, ceil(c.q.skills[idx].pp * 0.2)), [idx])
            if c.l.pop('_linchu_after', False):
                if c.i != c.j and c.v.hp > 0:
                    c.strike(min(120, (c.v.maximum - c.v.hp) * 20 // 100))
                if c.output > 0 and c.u.hp > 0:
                    pct = 50 if (c.g.common_field() and c.u.hp * 10 < c.u.maximum * 3) else 30
                    c.heal(c.output * pct // 100)

    def on_cast_passive(self, c):
        if not c.follow and c.u.hp > 0:
            self._add_mirror(c.g, c.i, c.u, 30)

    def status_badges(self, game, side, slot, mem):
        out = []
        mirror = self._get_mirror(game, side, mem)
        rev = self._get_revives(game, side, mem)
        if mirror:
            out.append('镜影 ' + str(mirror))
        if rev:
            out.append('复生 ' + str(rev) + '/3')
        if mem.get('local', {}).get('luanfeng', -1) >= game.turn:
            out.append('鸾凤')
        return out
