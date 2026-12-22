"""梅花德尔勒（2982）宠物插件。"""
from segments import segment
from pets.base import PetPlugin, cleanse, reset_all
from pets.common_skills import SUPPLEMENTAL_META


class MeihuaDeerlePlugin(PetPlugin):
    name = '梅花德尔勒'
    talent_override = (0, '')
    default_skills = (2714, 2715, 1735, 90040)
    skill_pool = (2714, 2715, 1735, 90040, 90030, 90047, 90044, 90046, 90045, 90043)
    supplemental_skills = frozenset({90040, 90030, 90047, 90044, 90046, 90045, 90043})
    extra_skill_meta = SUPPLEMENTAL_META
    self_target_skills = frozenset({2714, 90046})
    crest = ('#64c466', '#2e7d32', 'M24 6l6 10h10l-8 8 3 12-11-6-11 6 3-12-8-8h10z')
    skill_tips = {
        '绅士剑舞': '净化回 50% 血，5 回合免控免负召芬芳；期间主动用技若剩余 PP>=10 则额外损 25% 剩余 PP（上限 4）追 25*损耗固伤，否则下一次受伤减半。',
        '王牌突刺': '麻醉对手（免疫删最近技 3 PP，成功非强制重置正负面）；先手+1 物攻（上限 3），后手回其他技 1 PP。miss 无效。',
        '自然之力': '依用前 PP 奇偶强化双攻/双防，为场下血最低存活队友回 30% 血与全技 1 PP；有阵亡队友额外+魔攻。',
    }

    def on_cast_before_script(self, cast, hit):
        if not cast.follow:
            cast.l.pop('shenshi_half_active', None)

    def on_cast_after(self, cast):
        if not cast.follow and cast.u.hp > 0 and cast.l.get('shenshi', -1) >= cast.turn:
            rem = cast.own[cast.k]
            if rem >= 10:
                cost = min(4, (rem * 25 + 99) // 100)
                before = cast.own[cast.k]
                cast.g.change_pp(cast.i, -cost, slots=[cast.k])
                actual = before - cast.own[cast.k]
                if actual > 0:
                    foe_side = 1 - cast.i
                    if cast.g.battle.teams[foe_side].front.hp > 0:
                        res = segment(cast.g, foe_side, 25 * actual, source=cast.i, enemy_skill=True)
                        if res.get('output'):
                            cast.g.recover(True, foe_side)
            else:
                cast.l['shenshi_half_active'] = True

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n > 0 and mem.get('local', {}).pop('shenshi_half_active', False):
            n = n * 50 // 100
        return n, cap

    def skill_2714(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 5)
        c.sustain('negative', 5)
        c.u.immune_down = True
        c.sustain('shenshi', 5)
        c.field('芬芳', 5, True)

    def skill_2715(self, c):
        if c.i != c.j:
            if c.status('麻醉') == '免疫':
                if c.last is not None:
                    c.delete(3, [c.last])
            else:
                reset_all(c.v, force=False)
        if c.first:
            if c.u.stages.get('攻击', 0) < 3:
                c.u.change('攻击', 1)
        else:
            c.restore(1, exclude=c.k)
