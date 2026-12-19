"""敖潜（pid=2535）宠物插件（水系，血脉：6 激流，被动：免疫恐惧）。"""
from extensions214 import clear_board
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, positive, reset

AOQIAN_SKILL_META = {
    1944: {'skill_id': 1944, 'skill': '碧海承风', 'pp_max': 4, 'priority': 12, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '水系变化', 'hit_hints': '必中'},
    1945: {'skill_id': 1945, 'skill': '坚螯当击', 'pp_max': 12, 'priority': 11, 'power': 120, 'damage_type': 1, 'attack_type': 2, 'kind': '水系物理', 'hit_hints': '必中'},
    1946: {'skill_id': 1946, 'skill': '铁甲扬波', 'pp_max': 4, 'priority': 12, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '水系变化', 'hit_hints': '必中'},
    1947: {'skill_id': 1947, 'skill': '覆浪沉渊', 'pp_max': 8, 'priority': 10, 'power': 100, 'damage_type': 1, 'attack_type': 2, 'kind': '水系物理', 'hit_hints': '必中'},
}


class AoqianPlugin(PetPlugin):
    name = '敖潜'
    talent_override = ('激流', 6)
    innate_immunities = frozenset({'恐惧'})
    default_skills = (1944, 1945, 1946, 1947)
    skill_pool = (1944, 1945, 1946, 1947)
    extra_skill_meta = AOQIAN_SKILL_META
    self_target_skills = frozenset({1944, 1946})
    crest = ('#2f8ee0', '#0d3f73', 'M24 4c10 8 14 18 14 26a14 14 0 0 1-28 0C10 22 14 12 24 4z')
    skill_tips = {
        '碧海承风': '净化自身，4 回合免异免负且全队免驱逐（换下延续至战斗结束）；重置敌正强，4 回合每回合获 25% 护盾（刷新不叠加）；阴雨首回合闪避后手。',
        '覆浪沉渊': '威力前召阴雨 6 回合，恐惧敌并删全技 2 PP（恐惧被免回除本技与碧海外的他技 1 PP）。必中。',
        '坚螯当击': '伤前强制重置自身正强并删敌最近技等项数 PP；清除除阴雨外天气环境并锁无 1 回合；无盾必暴，有盾按已损与护盾提威。必中。',
        '铁甲扬波': '强化自身 1 级双防，回 50% 最大精力，免疫异常 4 回合。',
    }

    def on_attack_scale(self, cast):
        if cast.p.awake and cast.p.talent_id == 6 and cast.s.element == '水':
            cast.scale = cast.scale * 125 // 100

    def on_exit(self, game, side, exiting_slot, pet, mem):
        loc = mem.get('local', {})
        if remaining_sustain(loc, 'bihai_shield', game.turn) > 0:
            game.battle.teams[side].expel_guard(True, duration=None, source=exiting_slot)

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem.get('local', {})
        if remaining_sustain(loc, 'bihai_shield', game.turn) > 0:
            front = game.battle.teams[side].front
            front.shield = front.maximum * 25 // 100

    def on_defend_dodge(self, cast):
        if (
            cast.r.get('bihai_dodge_turn') == cast.turn
            and not cast.first
            and not cast.s.sure
            and cast.i != cast.j
        ):
            return '闪避后手'
        return ''

    def on_skill(self, c, sid):
        if sid == 1944:
            cleanse(c.u)
            c.extend_sustain('immune', 4)
            c.u.immune_down = True
            c.a.expel_guard(True, duration=4, source=c.a.active)
            if c.i != c.j:
                reset(c.v, force=False)
            c.sustain('bihai_shield', 4)
            c.u.shield = c.u.maximum * 25 // 100
            if c.g.fields.weather.active == '阴雨':
                c.l['bihai_dodge_turn'] = c.turn
        elif sid == 1945:
            pos_keys = list(positive(c.u).keys())
            pos_cnt = len(pos_keys)
            for k in pos_keys:
                c.u.change(k, mode='reset', force=True, bypass_lock=True)
            if c.i != c.j and pos_cnt > 0 and c.last is not None:
                c.delete(pos_cnt, slots=[c.last])
            has_other_weather = bool(c.g.fields.weather.active and c.g.fields.weather.active != '阴雨')
            has_env = bool(c.g.fields.environment.active)
            if has_other_weather or has_env:
                cleared = clear_board(c.g, '无条件')
                if cleared:
                    c.field('锁定', 1)
            if c.u.shield <= 0:
                c.out['force_crit'] = True
            else:
                lost_ratio = (c.u.maximum - c.u.hp) / max(1, c.u.maximum)
                shield_ratio = c.u.shield / max(1, c.u.maximum * 0.25)
                c.power = int(120 * (1 + lost_ratio + shield_ratio))
        elif sid == 1946:
            c.u.change('防御', 1)
            c.u.change('魔防', 1)
            c.heal(c.u.maximum * 50 // 100)
            c.extend_sustain('immune', 4)
        elif sid == 1947:
            c.field('阴雨', 6, True)
            if c.i != c.j:
                st = c.status('恐惧')
                c.delete(2)
                if st == '免疫':
                    slots = [
                        idx for idx, s in enumerate(c.p.skills)
                        if s.sid not in (1947, 1944)
                    ]
                    if slots:
                        c.restore(1, slots=slots)
        else:
            super().on_skill(c, sid)
