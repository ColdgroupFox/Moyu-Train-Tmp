"""柴可司机 (pet_id=2060) — 萌，无血脉。"""
from pets.base import PetPlugin
from pets.common_skills import SUPPLEMENTAL_META


class ChaikeSijiPlugin(PetPlugin):
    name = '柴可司机'
    crest = ('萌', '司机', '柴可司机')
    talent_override = ('无血脉', 0)
    default_skills = (1369, 399, 90021, 90020)
    skill_pool = (1369, 399, 90021, 90020, 90022, 394, 90023)
    supplemental_skills = frozenset({399, 90021, 90020, 90022, 394, 90023})
    extra_skill_meta = SUPPLEMENTAL_META
    self_target_skills = frozenset({1369, 394})
