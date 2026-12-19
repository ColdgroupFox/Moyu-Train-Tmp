"""青琼灵犬（pid=2718）宠物插件（火系，无血脉）。"""
from pets.base import PetPlugin

QINGQIONG_SKILL_META = {
    303: {'skill_id': 303, 'skill': '烈焰冲锋', 'pp_max': 15, 'priority': 8, 'power': 120, 'damage_type': 1, 'attack_type': 2, 'kind': '火系物理', 'hit_hints': '非必中'},
    434: {'skill_id': 434, 'skill': '狂咬', 'pp_max': 25, 'priority': 8, 'power': 60, 'damage_type': 1, 'attack_type': 2, 'kind': '恶魔系物理', 'hit_hints': '非必中'},
    893: {'skill_id': 893, 'skill': '狂焰切裂', 'pp_max': 5, 'priority': 8, 'power': 100, 'damage_type': 2, 'attack_type': 1, 'kind': '火系魔法', 'hit_hints': '非必中'},
    2275: {'skill_id': 2275, 'skill': '青琼异火', 'pp_max': 8, 'priority': 10, 'power': 100, 'damage_type': 1, 'attack_type': 2, 'kind': '火系物理', 'hit_hints': '非必中·有未命中说明'},
}


class QingqiongLingquanPlugin(PetPlugin):
    name = '青琼灵犬'
    talent_override = ('无血脉', 0)
    default_skills = (2275, 303, 434, 893)
    skill_pool = (2275, 303, 434, 893)
    extra_skill_meta = QINGQIONG_SKILL_META
    repeat_skills = {2275: 2}
    crest = ('#f07c2b', '#7d2608', 'M24 5l11 17-11 21L13 22z')
    skill_tips = {
        '青琼异火': '连发 3 回合（敌最大精力>自身必中）：首回合烧伤（被免后续+50威）；后续敌maxHP>1.5倍+1攻；次回合烧伤恐惧且按血差回 30%（上限 300）；末回合有异常必暴否则回 30% 威力伤。',
    }

    def on_check_certain(self, cast, certain):
        if cast.key == 2275 and cast.v.maximum > cast.u.maximum:
            return True
        return certain

    def on_cast_after(self, c):
        if c.key == 2275 and c.follow and c.k not in c.l.get('follow', ()) and not c.v.ticks and c.output > 0:
            c.heal(c.output * 30 // 100)

    def on_skill(self, c, sid):
        if sid == 2275:
            if not c.follow:
                c.l['qingqiong_boost'] = (c.i != c.j and c.status('烧伤') == '免疫')
            else:
                if c.l.get('qingqiong_boost'):
                    c.power += 50
                if c.v.maximum * 2 > c.u.maximum * 3:
                    c.u.change('攻击', 1)
                if c.k in c.l.get('follow', ()):
                    if '烧伤' in c.v.ticks:
                        c.status('恐惧')
                    if c.v.hp > c.u.hp:
                        c.heal(min(300, (c.v.hp - c.u.hp) * 30 // 100))
                else:
                    if c.v.ticks:
                        c.out['force_crit'] = True
        elif sid in (303, 434, 893):
            return
        else:
            super().on_skill(c, sid)


QingqiongLingquanPlugin.skill_tips = {**QingqiongLingquanPlugin.skill_tips,
    '烈焰冲锋': '游戏描述（移植效果待逐项核实）10%概率烧伤对手，同时自己也会受到轻微伤害。',
    '狂咬': '游戏描述（移植效果待逐项核实）30%概率闪避对手后手非必中技能。',
    '狂焰切裂': '游戏描述（移植效果待逐项核实）给对手造成一定的伤害。',
}
