"""福熙水灵（2798）宠物插件。"""
from pets.lanyi_shuiling import _ShuilingBase


class FuxiShuilingPlugin(_ShuilingBase):
    name = '福熙水灵'
    store_sid = 2419
    charge_sids = (2420, 2421, 2422)
    heal_splash_cleanse = True
    heal_splash_self_pct = (20, 30)
    default_skills = (2419, 2420, 2421, 2422)
    skill_pool = (2419, 2420, 2421, 2422)
    self_target_skills = frozenset({2419})
    protected_skills = frozenset({2419})
    own_restore_exception_skills = frozenset({2419})
    crest = ('#ff80ab', '#4fc3f7', 'M24 6c-7 10-12 17-12 24a12 12 0 0 0 24 0c0-7-5-14-12-24z')
    skill_tips = {
        '福盈门': '召星云 6 回合，4 回合免控且每次受伤<=30%；依储能层数（至少 1）+魔攻、回血、>=3 层回其他 1 PP 并清空储能。',
        '阖家欢': '净化自身，依储能（8*(5-n)% / 4*(5-n)%）对敌场下波及、回己 20% 血（受先手伤 30%）与队友精力（未受先手伤+50%）；0 层额外回全技与 1 层储能。必中。',
        '春满枝': '依储能删敌全技 PP；已睡眠则驱逐对手，否则催眠（免疫非强重置并追固伤，成功+1 魔攻速度）。必中。',
        '步青云': '依储能与速度等级增减威，对非电/草/龙召阴雨 6 回合；敌已睡眠则+1 魔攻速度、回满储能并免控 3 回合。必中。',
    }

    def skill_2419(self, c):
        self._do_store(c)

    def skill_2420(self, c):
        self._do_heal_splash(c)

    def skill_2421(self, c):
        self._do_sleep_expel(c)

    def skill_2422(self, c):
        self._do_rain_hit(c)
