"""魔神武王（pid=2531）宠物插件（武/恶魔，无血脉）。"""
import rules215 as fx
from phases import remaining_sustain, restart_follow
from pets.base import PetPlugin, cleanse_status

MOSHEN_SKILL_META = {
    1427: {'skill_id': 1427, 'skill': '破茧杀戮', 'pp_max': 20, 'priority': 8, 'power': None, 'damage_type': 3, 'attack_type': 2, 'kind': '武系变化', 'hit_hints': '非必中·有未命中说明'},
    1486: {'skill_id': 1486, 'skill': '突袭', 'pp_max': 15, 'priority': 9, 'power': 110, 'damage_type': 1, 'attack_type': 2, 'kind': '武系物理', 'hit_hints': '非必中·有未命中说明'},
    # 注：d26-8.html:5979 原文为 PP4；replay_p13_metadata.json 记录为 PP5，本插件按原文 PP4 配置。
    1908: {'skill_id': 1908, 'skill': '魔神现世', 'pp_max': 5, 'priority': 15, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '恶魔系变化', 'hit_hints': '必中'},
    1909: {'skill_id': 1909, 'skill': '魔刃噬魂', 'pp_max': 10, 'priority': 11, 'power': 100, 'damage_type': 1, 'attack_type': 2, 'kind': '武系物理', 'hit_hints': '必中'},
}


class MoshenWuwangPlugin(PetPlugin):
    name = '魔神武王'
    talent_override = ('无血脉', 0)
    default_skills = (1908, 1909, 1427, 1486)
    skill_pool = (1908, 1909, 1427, 1486)
    extra_skill_meta = MOSHEN_SKILL_META
    self_target_skills = frozenset({1908})
    repeat_skills = {1909: 2}
    crest = ('#c43a4a', '#4a1220', 'M24 4l14 14-8 22H18L10 18z')
    skill_tips = {
        '魔神现世': '净化异常回 30% 最大精力，免疫异常并召血月 5 回合，期间每回合倒置负面。',
        '魔刃噬魂': '连发 3 回合：每回合造 15%（血月 20%）敌最大精力固伤并等额回血、受威力伤降 20%（血月 30%）；首回合恐惧被免获 1 回合必闪，后续取消威力伤，化境额外发动 1 回合。必中。',
        '破茧杀戮': '造成 65%*强化物攻 + 20~40 固伤（普通系翻倍）并重置敌正面物攻与物防（非强制）。miss 无效。',
        '突袭': '威力前 +1 物攻，50% 概率额外 +1 速度。miss 仍提供强化。',
    }

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem.get('local', {})
        if remaining_sustain(loc, 'moshen_xianshi', game.turn) > 0:
            front = game.battle.teams[side].front
            for k, v in list(front.stages.items()):
                if v < 0:
                    front.change(k, mode='invert')

    def on_defend_scale(self, cast):
        red = cast.r.get('moren_red', 0)
        if red > 0 and cast.r.get('moren_red_turn') == cast.turn:
            cast.scale = cast.scale * (100 - red) // 100

    def on_defend_dodge(self, cast):
        if cast.r.get('dodge', -1) >= cast.turn and not cast.s.sure and cast.i != cast.j:
            return '必闪'
        return ''

    def _apply_1486_buff(self, c):
        c.u.change('攻击', 1)
        if c.g.rng.randint(1, 100) <= 50:
            c.u.change('速度', 1)

    def on_cast_miss(self, c):
        if c.key == 1486:
            self._apply_1486_buff(c)

    def on_skill(self, c, sid):
        if sid == 1908:
            cleanse_status(c.u)
            c.heal(c.u.maximum * 30 // 100)
            c.extend_sustain('immune', 5)
            c.field('血月', 5, True)
            c.sustain('moshen_xianshi', 5)
        elif sid == 1909:
            if not c.follow:
                is_blood = (c.g.fields.weather.active == '血月')
                is_huajing = (c.g.common_field() == '化境')
                c.l['moren_pct'] = 20 if is_blood else 15
                c.l['moren_red'] = 30 if is_blood else 20
                if is_huajing:
                    restart_follow(c.l, c.k, 3)
                if c.i != c.j and c.status('恐惧') == '免疫':
                    c.l['dodge'] = max(c.l.get('dodge', -1), c.turn)
            else:
                c.power = 0
            c.l['moren_red_turn'] = c.turn
            if c.i != c.j and c.v.hp > 0:
                pct = c.l.get('moren_pct', 15)
                dmg = c.v.maximum * pct // 100
                if dmg > 0:
                    c.strike(dmg)
                    c.heal(dmg)
        elif sid == 1427:
            if c.i != c.j:
                atk_val = int(fx.ability(c.u, c.p, '攻击'))
                dmg = atk_val * 65 // 100 + c.g.rng.randint(20, 40)
                if '普通' in c.v.types:
                    dmg *= 2
                c.strike(dmg)
                for st in ('攻击', '防御'):
                    if c.v.stages.get(st, 0) > 0:
                        c.v.change(st, mode='reset', force=False)
        elif sid == 1486:
            self._apply_1486_buff(c)
        else:
            super().on_skill(c, sid)
