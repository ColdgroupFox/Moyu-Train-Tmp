"""耆望磁鹿（pid=3187）宠物插件（武/电，血脉：56 武力）。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse

QIWANG_SKILL_META = {
    2610: {'skill_id': 2610, 'skill': '武器专精', 'pp_max': 11, 'priority': 8, 'power': 120, 'damage_type': 1, 'attack_type': 2, 'kind': '武系物理', 'hit_hints': '非必中·有未命中说明'},
    3303: {'skill_id': 3303, 'skill': '导体感应', 'pp_max': 6, 'priority': 14, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '武系变化', 'hit_hints': '必中'},
    3304: {'skill_id': 3304, 'skill': '超磁凝缩', 'pp_max': 10, 'priority': 10, 'power': None, 'damage_type': 3, 'attack_type': 2, 'kind': '电系变化', 'hit_hints': '必中'},
    3305: {'skill_id': 3305, 'skill': '袒臂挥拳', 'pp_max': 10, 'priority': 9, 'power': 100, 'damage_type': 1, 'attack_type': 2, 'kind': '武系物理', 'hit_hints': '非必中·有未命中说明'},
}


class QiwangCiluPlugin(PetPlugin):
    name = '耆望磁鹿'
    talent_override = ('武力', 56)
    default_skills = (3303, 3304, 3305, 2610)
    skill_pool = (3303, 3304, 3305, 2610)
    extra_skill_meta = QIWANG_SKILL_META
    self_target_skills = frozenset({3303})
    repeat_skills = {3304: 1}
    crest = ('#d4a238', '#6b470c', 'M24 4l12 10-4 26H16L12 14z')
    skill_tips = {
        '武力': '武系技能威力伤害提升 25%（按录像血脉开关触发）。',
        '导体感应': '净化回 300+20*武系队友数，免异免负召化境 4+武系队友数（上限 8），期间受威力伤降 28+8*武系队友数。',
        '超磁凝缩': '连发 2 回合造 50+10% 敌现血（上限 100）固伤；首回合置双防与物攻为 1、环境麻醉、天气恐惧；末回合回他技 1 PP 并按首回合环境/天气追加。必中。',
        '袒臂挥拳': '伤前全队固伤 12*(正强项数+双方武系技总数)；按上回合敌技类型获 15% 减伤或降敌 20% 回血。',
        '武器专精': '敌有正面双攻则强置自身正攻与敌双攻；+1 物攻降敌回血；克制删全 1 否则追其他威力技段伤。',
    }

    def on_attack_scale(self, cast):
        if cast.p.awake and cast.p.talent_id == 56 and cast.s.element == '武':
            cast.scale = cast.scale * 125 // 100

    def on_defend_dodge(self, cast):
        if cast.r.get('dodge', -1) >= cast.turn and not cast.s.sure and cast.i != cast.j:
            return '必闪'
        return ''

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem.get('local', {})
        if main > 0 and remaining_sustain(loc, 'daoti', game.turn) > 0:
            ally_w = sum(1 for pt in game.spec[side] if '武' in pt.types and pt.name != self.name)
            main = max(1, main - (28 + 8 * ally_w))
        if main > 0 and remaining_sustain(loc, 'tanbi_red', game.turn) > 0:
            main = max(1, main * 85 // 100)
        return main, fixed, cap

    def on_skill(self, c, sid):
        if sid == 3303:
            cleanse(c.u)
            ally_w = sum(1 for idx, pt in enumerate(c.g.spec[c.i]) if idx != c.a.active and '武' in pt.types)
            c.heal(300 + 20 * ally_w)
            c.extend_sustain('immune', 4)
            c.u.immune_down = True
            turns = min(8, 4 + ally_w)
            c.field('化境', turns, True)
            c.sustain('daoti', turns)
        elif sid == 3304:
            if c.i != c.j:
                c.strike(min(100, 50 + c.v.hp * 10 // 100))
            if not c.follow:
                has_env = bool(c.g.fields.environment.active)
                has_w = bool(c.g.fields.weather.active)
                c.l['chaoci_env'] = has_env
                c.l['chaoci_w'] = has_w
                for st in ('攻击', '防御', '魔防'):
                    cur = c.u.stages.get(st, 0)
                    if cur != 1:
                        c.u.change(st, 1 - cur, force=False)
                if c.i != c.j:
                    if has_env:
                        c.status('麻醉')
                    if has_w:
                        c.status('恐惧')
            else:
                c.restore(1, exclude=c.k)
                if c.l.pop('chaoci_env', False):
                    w_slots = [idx for idx, s in enumerate(c.p.skills) if s.element == '武']
                    if w_slots:
                        c.restore(1, slots=w_slots)
                    c.l['dodge'] = max(c.l.get('dodge', -1), c.turn)
                if c.l.pop('chaoci_w', False):
                    p_slots = [idx for idx, s in enumerate(c.p.skills) if s.power > 0]
                    if p_slots:
                        c.restore(1, slots=p_slots)
                    non_e = sum(1 for s in c.p.skills if s.element != '电') + sum(1 for s in c.q.skills if s.element != '电')
                    c.u.shield = 30 * non_e
        elif sid == 3305:
            pos_cnt = sum(1 for v in c.u.stages.values() if v > 0)
            w_cnt = sum(1 for s in c.p.skills if s.element == '武') + sum(1 for s in c.q.skills if s.element == '武')
            dmg = 12 * (pos_cnt + w_cnt)
            if c.i != c.j and dmg > 0:
                c.strike(dmg)
                c.splash(dmg)
            prev_foe = c.r.get('previous_cast')
            if prev_foe is not None and prev_foe < len(c.q.skills):
                if c.q.skills[prev_foe].power > 0:
                    c.sustain('tanbi_red', 2)
                else:
                    c.v.modify(f'{c.i}/{c.a.active}/3305', '比例减疗', '全部', 20, 2)
        elif sid == 2610:
            if c.i != c.j and (c.v.stages.get('攻击', 0) > 0 or c.v.stages.get('魔攻', 0) > 0):
                if c.u.stages.get('攻击', 0) > 0:
                    c.u.change('攻击', mode='reset', force=True, bypass_lock=True)
                for st in ('攻击', '魔攻'):
                    if c.v.stages.get(st, 0) != 0:
                        c.v.change(st, mode='reset', force=True, bypass_lock=True)
            c.u.change('攻击', 1)
            stat_cnt = sum(1 for s in c.p.skills if s.power <= 0)
            if c.i != c.j and stat_cnt > 0:
                c.v.modify(f'{c.i}/{c.a.active}/2610', '比例减疗', '全部', min(100, 15 * stat_cnt), 3)
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 2610 and c.i != c.j and c.v.hp > 0:
            from fractions import Fraction
            rel = Fraction(c.out.get('relation', '1'))
            if rel > 1:
                c.delete(1)
            else:
                for idx, s in enumerate(c.p.skills):
                    if idx != c.k and s.power > 0 and c.v.hp > 0:
                        c.strike(s.power)
