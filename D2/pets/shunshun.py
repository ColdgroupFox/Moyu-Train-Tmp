"""普之舜舜 (pet_id=2297) 与 禁之舜舜 (pet_id=2717) — 普通，无血脉。"""
from pets.base import PetPlugin


_SHUNSHUN_EXTRA_META = {
    90001: {
        'skill_id': 90001,
        'skill': '发牌',
        'pp_max': 10,
        'priority': 9,
        'power': 100,
        'damage_type': 2,
        'attack_type': 2,
        'kind': '幽灵系魔法',
        'hit_hints': '非必中',
    },
    90002: {
        'skill_id': 90002,
        'skill': '守护之力',
        'pp_max': 25,
        'priority': 12,
        'power': None,
        'damage_type': 3,
        'attack_type': 1,
        'kind': '普通系变化',
        'hit_hints': '常规',
    },
    90003: {
        'skill_id': 90003,
        'skill': '神圣庇护',
        'pp_max': 3,
        'priority': 12,
        'power': None,
        'damage_type': 3,
        'attack_type': 1,
        'kind': '普通系变化',
        'hit_hints': '常规',
    },
}


class _ShunshunBasePlugin(PetPlugin):
    talent_override = ('无血脉', 0)
    default_skills = (90003, 1342, 1410, 1369)
    skill_pool = (90003, 1342, 1410, 1369, 90001, 90002)
    supplemental_skills = frozenset({90003, 1342, 1410, 1369, 90001, 90002})
    extra_skill_meta = _SHUNSHUN_EXTRA_META
    self_target_skills = frozenset({90003, 90002, 1369})
    independent_skills = {1410: ('效果',)}


class PuzhiShunshunPlugin(_ShunshunBasePlugin):
    name = '普之舜舜'
    crest = ('普通', '舜舜', '普之舜舜')


class JinzhiShunshunPlugin(_ShunshunBasePlugin):
    name = '禁之舜舜'
    crest = ('普通', '舜舜', '禁之舜舜')
