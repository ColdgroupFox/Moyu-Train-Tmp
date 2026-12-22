"""皓月洛神 (pet_id=3381) — 水，无血脉。"""
from math import ceil
from pets.base import PetPlugin, positive, cleanse, reset
from rules28 import WEATHER


class HaoyueLuoshenPlugin(PetPlugin):
    name = '皓月洛神'
    crest = ('水', '洛神', '皓月洛神')
    talent_override = ('无血脉', 0)
    innate_immunities = frozenset({'睡眠', '麻醉', '迷惑'})
    default_skills = (3850, 3851, 1798, 2455)
    skill_pool = (3850, 3851, 1798, 2455, 1255)
    self_target_skills = frozenset({3850})
    independent_skills = {1798: ('效果',), 1255: ('效果',)}

    skill_tips = {
        '月华眷顾': '净化回 50% 血，6 回合免控召阴雨：用变化技后场下回 15% 血（上限 100），上回合变化技接威力技提先手与威力；威力伤降低；阵亡使下只登场净化异常并增疗 20%。',
        '洛水鞭': '冰冻删最近 3 PP，威力后回 35% 威伤，+1 魔攻；我方场下最高血高于敌方时追固伤；先手召阴雨倒置正面，后手按物魔伤+双防并回空变化技。必中。',
        '长吟永慕': '删全 1；有空 PP 技回其他 1 并为最高血队友回全 1，否则先统计全强化等级再重置敌正面并仅波及敌场下最高血单只。miss 仍重置强化与回 PP。',
        '伤逝': '自损 20% 最大精力固伤，冰冻对手。miss 仍受固伤。',
        '鲸涛': '非天气+1 双防回 15%，阴雨追 60 固伤，其他天气波及 15% 威伤；敌无负面删全 1。miss 无效。',
    }

    def on_defend_scale(self, cast):
        if cast.r.get('yuehua_active', -1) >= cast.turn:
            pow_cnt = sum(1 for s in cast.q.skills if s.category != '变化')
            cast.scale = max(0, cast.scale * (100 - (15 + 5 * pow_cnt)) // 100)

    def priority_bonus(self, game, side, pet, mem, skill):
        loc = mem.get('local', {})
        if loc.get('yuehua_active', -1) >= game.turn and skill.category != '变化':
            prev_prio = loc.get('yuehua_prev_status_prio')
            if prev_prio is not None:
                return max(0, ceil((prev_prio - 8) * 0.2))
        return 0

    def on_attack_power(self, cast, hit_power):
        if cast.l.get('yuehua_active', -1) >= cast.turn and cast.s.category != '变化':
            prev_prio = cast.l.get('yuehua_prev_status_prio')
            if prev_prio is not None:
                hit_power += max(0, int(15 * (prev_prio - 8) * 0.2))
        return hit_power

    def on_cast_passive(self, c):
        if c.l.get('yuehua_active', -1) >= c.turn and c.s.category == '变化':
            c.l['yuehua_prev_status_prio'] = c.s.priority
            for idx in c.a.bench():
                m = c.a.members[idx]
                m.heal(min(100, m.maximum * 15 // 100))
        else:
            c.l.pop('yuehua_prev_status_prio', None)

    def on_ko(self, game, side, slot, pet, mem, emit):
        if mem.get('local', {}).get('yuehua_active', -1) >= game.turn:
            game.battle.teams[side].shared['yuehua_next_entry'] = True

    def on_ally_enter(self, game, side, ally_slot, active_slot, old, turn):
        if game.battle.teams[side].shared.pop('yuehua_next_entry', False):
            front = game.battle.teams[side].front
            if '睡眠' in front.ticks:
                front.deep_sleep = False
            front.ticks.clear()
            game.info(side)[1]['local']['yuehua_heal_up'] = True

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side == target_side and mem.get('local', {}).get('yuehua_heal_up'):
            return 20, 0, False
        return 0, 0, False

    def on_skill(self, c, sid):
        if sid == 3850:
            cleanse(c.u)
            c.heal(c.u.maximum * 50 // 100)
            c.extend_sustain('immune', 6)
            c.field('阴雨', 6, True)
            c.sustain('yuehua_active', 6)
        elif sid == 3851:
            c.status('冰冻')
            if c.last is not None:
                c.delete(3, slots=[c.last])
            if c.u.stages.get('魔攻', 0) < 3:
                c.u.change('魔攻', 1)
            if c.first:
                c.field('阴雨', 3, True)
                for k in list(positive(c.v)):
                    c.v.change(k, mode='invert', force=False)
            else:
                if c.g.hurt_power[c.i] > 0:
                    foe_sel = c.g.selected[c.j]
                    if foe_sel is not None:
                        if c.q.skills[foe_sel].category == '物理':
                            c.u.change('防御', 1)
                        elif c.q.skills[foe_sel].category == '魔法':
                            c.u.change('魔防', 1)
                empty_status = [idx for idx, s in enumerate(c.p.skills) if s.category == '变化' and c.own[idx] <= 0]
                if empty_status:
                    c.g.change_pp(c.i, -len(empty_status), slots=[c.k])
                    c.restore(1, slots=empty_status)
        elif sid == 1798:
            hit = c.out['check']['hit']
            if hit:
                c.delete(1)
            if any(pp <= 0 for pp in c.own):
                c.restore(1, exclude=c.k)
                bench = c.a.bench()
                if bench:
                    tgt = max(bench, key=lambda idx: (c.a.members[idx].hp, -idx))
                    c.g.change_pp(c.i, 1, member=tgt)
            else:
                all_stage_lv = sum(abs(v) for v in c.v.stages.values())
                reset(c.v, force=False)
                if hit:
                    foe_bench = c.d.bench()
                    if foe_bench:
                        tgt = max(foe_bench, key=lambda idx: (c.d.members[idx].hp, -idx))
                        c.splash(c.v.maximum * 30 // 100 + 50 * all_stage_lv, targets=[tgt])
        elif sid == 1255:
            from segments import segment
            segment(c.g, c.i, c.u.maximum * 20 // 100, source=c.i, skill_element='冰', enemy_skill=False)
            if c.out['check']['hit']:
                c.status('冰冻')
        elif sid == 2455:
            cf = c.g.common_field()
            if cf not in WEATHER:
                c.u.change('防御', 1)
                c.u.change('魔防', 1)
                c.heal(c.u.maximum * 15 // 100)
            elif cf == '阴雨' and c.v.hp > 0:
                c.strike(60)
            if not any(v < 0 for v in c.v.stages.values()):
                c.delete(1)
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 3851 and c.output > 0:
            c.heal(min(200, c.output * 35 // 100))
            own_b = c.a.bench()
            foe_b = c.d.bench()
            own_max = max((c.a.members[idx].hp for idx in own_b), default=0)
            foe_max = max((c.d.members[idx].hp for idx in foe_b), default=0)
            if own_max > foe_max and c.v.hp > 0:
                c.strike(min(150, own_max * 20 // 100))
        elif c.key == 2455 and c.output > 0:
            cf = c.g.common_field()
            if cf in WEATHER and cf != '阴雨':
                c.splash(c.output * 15 // 100)
