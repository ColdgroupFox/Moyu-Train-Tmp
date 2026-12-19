"""赫斯提亚（2392）宠物插件。"""
from pets.base import PetPlugin, cleanse
from pets.common_skills import SUPPLEMENTAL_META


class HesitiyaPlugin(PetPlugin):
    name = '赫斯提亚'
    talent_override = (0, '')
    default_skills = (1730, 1731, 90037, 90036)
    skill_pool = (1730, 1731, 90037, 90036, 90020, 90039, 90038, 394)
    supplemental_skills = frozenset({90037, 90036, 90020, 90039, 90038, 394})
    extra_skill_meta = SUPPLEMENTAL_META
    self_target_skills = frozenset({1730, 394})
    crest = ('#ff80ab', '#7b1fa2', 'M24 6l8 12h10l-8 10 4 12-14-8-14 8 4-12-8-10h10z')
    skill_tips = {
        '尬舞': '净化免控 4 回合；依双方场下存活雌性宠物数回血并叠加 50% 护盾；换下后替己方场上宠物优先承受伤害直至阵亡。',
        '最炫风': '雄性消耗护盾追固伤，雌性为我方全体雌性+1 魔攻；场上双方同性别且敌场下无异性别必暴。miss 仍触发性别效果。',
    }

    def on_enter_always(self, game, side, old, turn):
        _, mem = game.info(side)
        mem.setdefault('gender', '雌')

    def skill_1730(self, c):
        cleanse(c.u)
        c.extend_sustain('immune', 4)
        c.m.setdefault('gender', '雌')
        fem_cnt = 0
        for s in (0, 1):
            team = c.g.battle.teams[s]
            for idx in team.bench():
                if team.members[idx].hp > 0 and c.g.memory[s][idx].get('gender', '雌') == '雌':
                    fem_cnt += 1
        if fem_cnt > 0:
            c.heal(c.u.maximum * 20 * fem_cnt // 100)
            # 按结算后的回复量含溢出转盾，仍受禁疗和减疗约束。
            gain = c.g.last_heal_effective
            if gain > 0:
                c.u.shield += gain * 50 // 100
        c.m['gawu_cover'] = True
