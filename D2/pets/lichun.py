"""立春 (pet_id=2344) — 草/水，无血脉。"""
from pets.base import PetPlugin, cleanse
from pets.common_skills import SUPPLEMENTAL_META


class LichunPlugin(PetPlugin):
    name = '立春'
    crest = ('草', '水', '立春')
    talent_override = ('无血脉', 0)
    default_skills = (1710, 1711, 90031, 90030)
    skill_pool = (1710, 1711, 90031, 90030, 1153, 1326, 90035, 90032, 90033, 90034, 90024)
    supplemental_skills = frozenset({90031, 90030, 1153, 1326, 90035, 90032, 90033, 90034, 90024})
    extra_skill_meta = SUPPLEMENTAL_META
    self_target_skills = frozenset({1710, 1711, 90031, 90035, 90032, 90033})

    skill_tips = {
        '万物复苏': '为我方场下一名阵亡队友（靠左优先）回复 10% 该队友最大精力并净化其异常与负面。',
    }

    def on_skill(self, c, sid):
        if sid == 1711:
            dead = [idx for idx, m in enumerate(c.a.members) if idx != c.a.active and m.hp <= 0]
            if dead:
                mate = c.a.members[dead[0]]
                mate.hp = min(mate.maximum, max(1, mate.maximum * 10 // 100))
                cleanse(mate)
                c.log('复活', slot=dead[0], hp=mate.hp)
        else:
            super().on_skill(c, sid)
