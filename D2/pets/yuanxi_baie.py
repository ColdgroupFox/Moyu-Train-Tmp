"""元夕白鄂（2604）宠物插件。"""
from phases import remaining_sustain
from segments import segment
from pets.xishengshou_baie import _BaieBase


class YuanxiBaiePlugin(_BaieBase):
    name = '元夕白鄂'
    talent_override = (0, '')
    default_skills = (2088, 1732, 1733, 1734)
    skill_pool = (2088, 1732, 1733, 1734, 1650, 1438, 1285, 1448, 1447)
    self_target_skills = frozenset({1732, 1734, 1650, 1285})
    repeat_skills = {1448: 2}
    crest = ('#ff7043', '#4e342e', 'M24 6l10 12-4 18H18L14 18z')
    skill_tips = {
        '夕过境迁': '恐惧（免疫回 30% 血）；召暴晒 6 回合后识别天气环境（暴晒删最近 4 PP，瘴气回队友 20% 血）；金铠破阵回合内 2 回合受威力伤 100% 反伤（含护盾抵消）。必中。',
        '白羽虎啸': '净化+2 攻，6 回合免控免负召瘴气；金铠破阵回合内降敌 1 物防。',
        '战伐杀戮': '剧毒（免疫删全 2 并波及）；金铠破阵回合内非强重置敌正面。必中。',
        '金铠破阵': '吸场下最多血队友至 1 血回己并获 1.5 倍护盾；2 回合内受主动威力伤烧伤对手（免疫回自身其他技 1 PP，每回合最多 1 次）。',
        '残焰幻影': '吸场下队友各 150 血获护盾（2 回合清），2 回合受威伤烧伤对手。',
        '虚弱无力': '删敌全技 25% PP，虚弱 40% 威伤 3 回合。miss 无效。',
        '不灭之炎': '+1 物攻，后续 5 次威伤-50%，5 回合免异常。',
        '狂乱': '连续 3 回合造成 20% 物攻+10~25 固伤。必中。',
        '暴动': '每有 1 只半血以下队友+40 威力。miss 无效。',
    }

    def on_power_hit_reflect(self, cast, n, result):
        super().on_power_hit_reflect(cast, n, result)
        ref_dmg = result.get('power_output', 0) + result.get('absorbed', 0)
        if remaining_sustain(cast.r, 'xiguo_reflect', cast.turn) > 0 and ref_dmg > 0:
            if cast.u.hp > 0:
                segment(cast.g, cast.i, ref_dmg, source=cast.j, enemy_skill=False)

    def skill_2088(self, c):
        if c.status('恐惧') == '免疫':
            c.heal(c.u.maximum * 30 // 100)
        c.field('暴晒', 6, True)
        cf = c.g.common_field()
        if cf == '暴晒':
            prev = c.r.get('previous_cast')
            if prev is not None:
                c.delete(4, [prev])
        elif cf == '瘴气':
            amt = c.u.maximum * 20 // 100
            for idx, m in enumerate(c.a.members):
                if idx != c.a.active and m.hp > 0:
                    m.heal(amt)
        if remaining_sustain(c.l, 'jinkai', c.turn) > 0:
            c.sustain('xiguo_reflect', 2)
