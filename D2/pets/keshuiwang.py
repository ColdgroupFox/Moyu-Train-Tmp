"""瞌睡王（pid=113）宠物插件（普通系，无血脉）。"""
from pets.base import PetPlugin

KESHUIWANG_SKILL_META = {
    167: {'skill_id': 167, 'skill': '肘击', 'pp_max': 10, 'priority': 8, 'power': 100, 'damage_type': 1, 'attack_type': 2, 'kind': '武系物理', 'hit_hints': '非必中·有未命中说明'},
    392: {'skill_id': 392, 'skill': '魔法盾', 'pp_max': 20, 'priority': 8, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '萌系变化', 'hit_hints': '非必中'},
    442: {'skill_id': 442, 'skill': '小丑礼物', 'pp_max': 10, 'priority': 8, 'power': 50, 'damage_type': 1, 'attack_type': 1, 'kind': '恶魔系物理', 'hit_hints': '非必中'},
    630: {'skill_id': 630, 'skill': '被四整除', 'pp_max': 10, 'priority': 1, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '普通系变化', 'hit_hints': '非必中'},
}


class KeshuiwangPlugin(PetPlugin):
    name = '瞌睡王'
    talent_override = ('无血脉', 0)
    default_skills = (167, 392, 442, 630)
    skill_pool = (167, 392, 442, 630)
    extra_skill_meta = KESHUIWANG_SKILL_META
    crest = ('#c4c4c4', '#5c5c5c', 'M10 14h28v20H10z')
    skill_tips = {
        '肘击': '降低自身 1 级速度。miss 无效。',
    }

    def on_skill(self, c, sid):
        if sid == 167:
            c.u.change('速度', -1)
        elif sid in (392, 442, 630):
            return
        else:
            super().on_skill(c, sid)


KeshuiwangPlugin.skill_tips = {**KeshuiwangPlugin.skill_tips,
    '魔法盾': '游戏描述（移植效果待逐项核实）强化自身2级魔防。',
    '小丑礼物': '游戏描述（移植效果待逐项核实）给对手造成一定伤害。',
    '被四整除': '游戏描述（移植效果待逐项核实）如果受到的伤害值可以被四整除，则HP恢复满。',
}
