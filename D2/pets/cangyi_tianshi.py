"""苍翼天使（2235）宠物插件。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse


class CangyiTianshiPlugin(PetPlugin):
    name = '苍翼天使'
    talent_override = (0, '')
    default_skills = (3798, 3799, 3800, 963)
    skill_pool = (3798, 3799, 3800, 963, 1455, 1401, 1400)
    self_target_skills = frozenset({3798})
    repeat_skills = {963: 1}
    crest = ('#ffd54f', '#29b6f6', 'M24 4l6 12h12l-10 8 4 12-12-8-12 8 4-12L6 16h12z')
    skill_tips = {
        '钟灵': '净化回 200 血（毓秀加钟灵点数）免控免负召曙光 6 回合；未毓秀限伤至 50% 血并下回合进毓秀；毓秀后免伤并获 50% 钟灵（上限 650）。',
        '明目': '依钟灵增威；非强降双防（失败本回合威伤+15%）；依上回合为物理/魔法回 PP 或删 PP 锁强；毓秀获 1 回合必闪。必中。',
        '龙吟': '依现血增威，删自身魔法技各 1 PP 并依删除量+1 魔攻/回 200 追固伤/下招威+30；有空 PP 技回 1 PP 并删敌全 1 PP。必中。',
        '光影斩杀': '连续 2 回合，首回合+1 物攻并 1 回合受威力伤-30%。miss 仍触发。',
        '寒冰裁决': '虚弱对手 25% 威力伤害 3 回合。必中。',
        '绝境祷言': '依自身血量删敌全技 PP、增威并全队回血。miss 仍生效。',
        '忏悔': '依敌正面造固伤重置正面并虚弱对手。必中。',
    }

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem.get('local', {})
        if loc.get('yuxiu_next_turn') == game.turn:
            mem['yuxiu'] = True

    def on_attack_power(self, cast, hit_power):
        if not cast.follow and cast.l.pop('longyin_next_pw30', False):
            return hit_power + 30
        return hit_power

    def on_attack_scale(self, cast):
        if cast.l.get('mingmu_boost_turn') == cast.turn:
            cast.scale = cast.scale * 115 // 100

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if n > 0 and remaining_sustain(loc, 'zhongling_def', game.turn) > 0:
            if not mem.get('yuxiu'):
                front = game.battle.teams[side].front
                min_hp = (front.maximum + 1) // 2
                allow = max(0, front.hp - min_hp)
                if n >= allow:
                    n = allow
                    loc['yuxiu_next_turn'] = game.turn + 1
            elif mem.get('zhongling', 0) < 650:
                add = n * 50 // 100
                mem['zhongling'] = min(650, mem.get('zhongling', 0) + add)
                n = 0
        return n, cap

    def on_cast_after(self, cast):
        if not cast.follow and remaining_sustain(cast.l, 'zhongling_def', cast.turn) > 0:
            if cast.m.get('zhongling', 0) >= 650 and cast.s.targets_enemy and cast.v.hp > 0:
                cast.strike(120)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        opp_loc = game.info(1 - side)[1].get('local', {})
        pw = opp_loc.get('power_weak')
        if pw and pw.get('owner') == (side, exiting_slot):
            pw['perm'] = True
        foe_team = game.battle.teams[1 - side]
        src = f'mingmu_{side}_{exiting_slot}'
        for k, lock in list(foe_team.stage_locks.items()):
            if lock.get('source') == src:
                lock['duration'] = None

    def status_badges(self, game, side, slot, mem):
        badges = []
        if mem.get('yuxiu'):
            badges.append('毓秀')
        zl = mem.get('zhongling', 0)
        if zl > 0:
            badges.append(f'钟灵 {zl}')
        return badges

    def skill_3798(self, c):
        cleanse(c.u)
        zl = c.m.get('zhongling', 0) if c.m.get('yuxiu') else 0
        c.heal(200 + zl)
        c.extend_sustain('immune', 6)
        c.sustain('negative', 6)
        c.u.immune_down = True
        c.sustain('zhongling_def', 6)
        c.field('曙光', 6, True)

    def skill_3799(self, c):
        c.power += c.m.get('zhongling', 0) * 15 // 100
        r1 = c.v.change('防御', -1, force=False)
        r2 = c.v.change('魔防', -1, force=False)
        if r1['old'] == r1['new'] or r2['old'] == r2['new']:
            c.l['mingmu_boost_turn'] = c.turn
        prev = c.l.get('previous_cast')
        if prev is not None and c.p.skills[prev].power > 0:
            if not c.p.skills[prev].magic:
                if c.own[prev] <= 0:
                    last_foe = c.r.get('previous_cast')
                    if last_foe is not None:
                        c.delete(4, [last_foe])
                    c.heal(150)
                c.restore(2, slots=[prev])
                c.d.stage_locks.clear()
            else:
                c.g.change_pp(c.i, -2, slots=[prev])
                c.v.change('魔防', -1, force=False)
                src = f'mingmu_{c.i}_{c.a.active}'
                for st in ('攻击', '防御', '魔攻', '魔防', '速度', '命中', '闪避'):
                    c.d.lock_stage(st, duration=1, source=src)
        else:
            c.d.stage_locks.clear()
        if c.m.get('yuxiu'):
            c.sustain('dodge', 1)

    def skill_3800(self, c):
        c.power += c.u.hp * 15 // 100
        mag_slots = [idx for idx, s in enumerate(c.p.skills) if s.magic]
        before = sum(c.own[idx] for idx in mag_slots)
        if mag_slots:
            c.g.change_pp(c.i, -1, slots=mag_slots)
        after = sum(c.own[idx] for idx in mag_slots)
        del_cnt = max(0, before - after)
        if del_cnt >= 1:
            c.u.change('魔攻', 1)
        if del_cnt >= 2:
            c.heal(200)
            c.strike(min(120, c.u.hp * 20 // 100))
        if del_cnt >= 3:
            c.l['longyin_next_pw30'] = True
        empty = [idx for idx, pp in enumerate(c.own) if pp <= 0]
        if empty:
            c.restore(1, slots=empty)
            c.delete(1)
