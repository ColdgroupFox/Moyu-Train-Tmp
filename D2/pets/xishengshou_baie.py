"""西圣兽白鄂（2330）宠物插件及白鄂共享基类。"""
from phases import remaining_sustain
from pets.base import PetPlugin


class _BaieBase(PetPlugin):
    def on_power_hit_reflect(self, cast, n, result):
        if (
            not cast.follow
            and cast.i != cast.j
            and remaining_sustain(cast.r, 'jinkai_burn', cast.turn) > 0
            and cast.r.get('jinkai_burn_trig_turn') != cast.turn
            and (result.get('power_output', 0) > 0 or result.get('absorbed', 0) > 0)
        ):
            cast.r['jinkai_burn_trig_turn'] = cast.turn
            res_b = cast.g.apply_status(cast.i, '烧伤', source=cast.j)
            if res_b == '免疫':
                jk_slot = next((idx for idx, s in enumerate(cast.q.skills) if s.sid == 1734), None)
                cast.g.change_pp(cast.j, 1, exclude=jk_slot)


class XishengshouBaiePlugin(_BaieBase):
    name = '西圣兽白鄂'
    talent_override = (0, '')
    default_skills = (1732, 1733, 1734, 1650)
    skill_pool = (1732, 1733, 1734, 1438, 1650, 1285, 1448, 1447)
    self_target_skills = frozenset({1732, 1734, 1650, 1285})
    repeat_skills = {1448: 2}
    crest = ('#ff8a65', '#4a148c', 'M24 6l10 12-4 18H18L14 18z')
    skill_tips = {
        '白羽虎啸': '净化+2 攻，6 回合免控免负召瘴气；金铠破阵回合内降敌 1 物防。',
        '战伐杀戮': '剧毒（免疫删全 2 并波及）；金铠破阵回合内非强重置敌正面。必中。',
        '金铠破阵': '吸场下最多血队友至 1 血回己并获 1.5 倍护盾；2 回合内受主动威力伤烧伤对手（免疫回自身其他技 1 PP，每回合最多 1 次）。',
        '虚弱无力': '删敌全技 25% PP，虚弱 40% 威伤 3 回合。miss 无效。',
        '残焰幻影': '吸场下队友各 150 血获护盾（2 回合清），2 回合受威伤烧伤对手。',
        '不灭之炎': '+1 物攻，后续 5 次威伤-50%，5 回合免异常。',
        '狂乱': '连续 3 回合造成 20% 物攻+10~25 固伤。必中。',
        '暴动': '每有 1 只半血以下队友+40 威力。miss 无效。',
    }
