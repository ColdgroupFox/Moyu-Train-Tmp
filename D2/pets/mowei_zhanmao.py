"""极丶魔尾战猫（2588）宠物插件。"""
from phases import restart_follow
from pets.base import PetPlugin, cleanse
from pets.common_skills import SUPPLEMENTAL_META


class MoweiZhanmaoPlugin(PetPlugin):
    name = '极丶魔尾战猫'
    talent_override = (0, '')
    default_skills = (2004, 2006, 2005, 1394)
    skill_pool = (2004, 2006, 2005, 1394, 90042, 90040, 1516, 90041)
    supplemental_skills = frozenset({1394, 90042, 90040, 1516, 90041})
    extra_skill_meta = SUPPLEMENTAL_META
    self_target_skills = frozenset({2004})
    independent_skills = {2005: ('效果',)}
    crest = ('#ff8a65', '#4e342e', 'M24 6l10 12-4 20H18l-4-20z')
    skill_tips = {
        '魔尾焰': '净化回 35% 血，5 回合免异常并召唤化境环境。',
        '云铃彻': '诅咒对手（成功非强重置敌正面删最近 4 PP，威力前造 25% 敌最大固伤回等量血；免疫 3 回合威力伤+35%）。miss 仍生效。',
        '引风舞': '基础物攻高于对手则一回合 3 段威力伤害；否则连续 3 回合发动，首回合+1 物攻。miss 仍生效。',
    }

    def on_cast_after(self, cast):
        if cast.l.pop('yin_3hits', False) and cast.out.get('check', {}).get('hit'):
            for _ in range(2):
                if cast.u.hp > 0 and cast.v.hp > 0:
                    cast.power_hit(cast.power)

    def skill_2004(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 35 // 100)
        c.extend_sustain('immune', 5)
        c.field('化境', 5, True)

    def skill_2005(self, c):
        if not c.follow:
            if c.p.attack > c.g.info(1 - c.i)[0].attack:
                c.l['yin_3hits'] = True
            else:
                c.u.change('攻击', 1)
                restart_follow(c.l, c.k, 2)
