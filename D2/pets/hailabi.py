"""海拉比（pid=2532）宠物插件（水系，无血脉）。"""
from pets.base import PetPlugin, reset

HAILABI_SKILL_META = {
    318: {'skill_id': 318, 'skill': '螃蟹拳', 'pp_max': 10, 'priority': 8, 'power': 90, 'damage_type': 1, 'attack_type': 2, 'kind': '水系物理', 'hit_hints': '非必中'},
    1183: {'skill_id': 1183, 'skill': '蔚蓝龙息', 'pp_max': 5, 'priority': 9, 'power': 100, 'damage_type': 2, 'attack_type': 1, 'kind': '龙系魔法', 'hit_hints': '非必中'},
    1721: {'skill_id': 1721, 'skill': '龙渊降临', 'pp_max': 6, 'priority': 10, 'power': 100, 'damage_type': 2, 'attack_type': 2, 'kind': '龙系魔法', 'hit_hints': '非必中·有未命中说明'},
    1903: {'skill_id': 1903, 'skill': '潮汐之怒', 'pp_max': 10, 'priority': 10, 'power': 80, 'damage_type': 2, 'attack_type': 1, 'kind': '水系魔法', 'hit_hints': '非必中·有未命中说明'},
}


class HailabiPlugin(PetPlugin):
    name = '海拉比'
    talent_override = ('无血脉', 0)
    default_skills = (1721, 1903, 318, 1183)
    skill_pool = (1721, 1903, 318, 1183)
    extra_skill_meta = HAILABI_SKILL_META
    repeat_skills = {1903: 1}
    crest = ('#38a8e8', '#104970', 'M24 5l13 19-13 19L11 24z')
    skill_tips = {
        '龙渊降临': '伤前非强制重置敌正强并恐惧；失败或无正强删全 1 PP，恐惧被免 +2 魔攻。miss 无效。',
        '潮汐之怒': '连发 2 回合：首回合锁敌全队强化 2 回合；末回合伤前追 30% 护盾固伤，无盾且阴雨威力后等额回血。miss 仍触发固伤与锁强。',
    }

    def _chaoxi_pre(self, c):
        if c.i == c.j:
            return
        if not c.follow:
            for k in ('攻击', '魔攻', '防御', '魔防', '速度', '命中', '闪避'):
                c.d.lock_stage(k, duration=2, source=f'{c.i}/{c.a.active}/1903')
        else:
            if c.u.shield > 0:
                c.strike(c.u.shield * 30 // 100)

    def on_cast_miss(self, c):
        if c.key == 1903:
            self._chaoxi_pre(c)

    def on_cast_after(self, c):
        if c.key == 1903 and c.follow and c.u.shield <= 0 and c.g.fields.weather.active == '阴雨' and c.output > 0:
            c.heal(c.output)

    def on_skill(self, c, sid):
        if sid == 1721:
            if c.i != c.j:
                had_pos = any(v > 0 for v in c.v.stages.values())
                dropped = reset(c.v, force=False)
                if not had_pos or dropped == 0:
                    c.delete(1)
                if c.status('恐惧') == '免疫':
                    c.u.change('魔攻', 2)
        elif sid == 1903:
            self._chaoxi_pre(c)
        elif sid in (318, 1183):
            return
        else:
            super().on_skill(c, sid)


HailabiPlugin.skill_tips = {**HailabiPlugin.skill_tips,
    '螃蟹拳': '游戏描述（移植效果待逐项核实）提高自己的暴击率。',
    '蔚蓝龙息': '游戏描述（移植效果待逐项核实）含有闪电与霹雳的龙息，有几率麻醉对手。',
}
