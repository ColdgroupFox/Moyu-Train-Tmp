"""苍流（pid=2268）宠物插件（萌/水，血脉：11 野性血脉）。"""
from pets.base import PetPlugin

CANGLIU_SKILL_META = {
    1087: {'skill_id': 1087, 'skill': '灵域风暴', 'pp_max': 10, 'priority': 8, 'power': 100, 'damage_type': 2, 'attack_type': 1, 'kind': '幽灵系魔法', 'hit_hints': '非必中'},
    1111: {'skill_id': 1111, 'skill': '水漾震撼', 'pp_max': 5, 'priority': 10, 'power': 120, 'damage_type': 2, 'attack_type': 1, 'kind': '水系魔法', 'hit_hints': '非必中'},
    1259: {'skill_id': 1259, 'skill': '暗影突袭', 'pp_max': 10, 'priority': 10, 'power': 100, 'damage_type': 1, 'attack_type': 2, 'kind': '毒系物理', 'hit_hints': '非必中'},
    1358: {'skill_id': 1358, 'skill': '强袭', 'pp_max': 10, 'priority': 9, 'power': 100, 'damage_type': 1, 'attack_type': 2, 'kind': '水系物理', 'hit_hints': '非必中'},
}


class CangliuPlugin(PetPlugin):
    name = '苍流'
    talent_override = ('野性血脉', 11)
    default_skills = (1087, 1111, 1259, 1358)
    skill_pool = (1087, 1111, 1259, 1358)
    extra_skill_meta = CANGLIU_SKILL_META
    crest = ('#6aa3f0', '#24417a', 'M24 6c9 8 13 18 13 26a13 13 0 0 1-26 0c0-8 4-18 13-26z')
    skill_tips = {
        '野性血脉': '使用技能后回复自身 60 点精力（按录像血脉开关触发）。',
    }

    def on_cast_after(self, c):
        if c.p.awake and c.p.talent_id == 11 and not c.follow and c.u.hp > 0:
            c.heal(60)

    def on_skill(self, c, sid):
        if sid in CANGLIU_SKILL_META:
            return
        super().on_skill(c, sid)


CangliuPlugin.skill_tips = {**CangliuPlugin.skill_tips,
    '灵域风暴': '游戏描述（移植效果待逐项核实）自身先手时50%概率强化魔攻2级，后手则80%概率强化速度1级。',
    '水漾震撼': '游戏描述（移植效果待逐项核实）让对手进入麻醉状态。',
    '暗影突袭': '游戏描述（移植效果待逐项核实）高命中技能，命中后会使对手中毒。',
    '强袭': '游戏描述（移植效果待逐项核实）解除自身的不利状态发动强袭，会根据对手身上的强化项目数与自身解除的状态数目增加威力。',
}
