"""豪炎战神 (pet_id=2402) — 火，单血脉：引火乘风 (18)。"""
from pets.jilu_haoyan import _HaoyanBasePlugin


class HaoyanZhanshenPlugin(_HaoyanBasePlugin):
    name = '豪炎战神'
    crest = ('火', '战神', '引火乘风')
    _will_sid = 2254
    _blaze_sid = 2256
    _spark_sid = 2255
    _star_sid = 2257
    _will_odd_heal = 30
    _spark_heal_red_base = 20
    _star_foe_heal_pct = 100
    default_skills = (2254, 2255, 2256, 2257)
    skill_pool = default_skills
    self_target_skills = frozenset({2254})
    protected_skills = frozenset({2254})
    repeat_skills = {2256: 2}
    independent_skills = {2256: ('效果',)}

    skill_tips = {
        '豪炎意志': '净化回血并召暴晒 5 回合（失败再触发血脉）；奇数次降非神系克制威伤 3 回合，偶数次 5 回合免控、后手伤害转回血并按比例回复其他技能 PP。',
        '星火燎原': '净化自身负面，删最近 2 PP（非暴晒 3 PP）并降敌回血，暴晒必中无视正面魔防；豪炎意志偶数次时追受击反伤；波及带印敌方场下。',
        '炽焰涤魂': '连发 3 回合：首回合烧伤（成功按比例删敌全 PP）并依是否受伤吸取敌基础魔防固伤；后续回合吸取固伤并回血。miss 仍生效。',
        '飞星流火': '威力前重置自身魔攻，转化敌护盾为精力；敌<=3 人清非暴晒场地删全 1 PP；威力后回血并按豪炎之印追固伤。必中。',
    }
