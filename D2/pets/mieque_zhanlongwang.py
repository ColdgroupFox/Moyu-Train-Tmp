"""灭却战龙王（2290）宠物插件。"""
from pets.base import PetPlugin, positive


class MiequeZhanlongwangPlugin(PetPlugin):
    name = '灭却战龙王'
    talent_override = (0, '')
    default_skills = (1585, 1586, 1587, 1588)
    skill_pool = (1585, 1586, 1587, 1588, 1589)
    self_target_skills = frozenset({1586})
    crest = ('#ff7043', '#4e342e', 'M24 4l12 12-4 22H16L12 16z')
    skill_tips = {
        '御龙斩击': '敌现血低于阈值必中且取消威力造 999 固伤回 30% 血，否则威力前追 100 固伤。',
        '龙鳞战甲': '净化回 50% 血，4 回合免控免负，2 回合受威力伤 100% 反伤。',
        '灭却战吼': '依自身血量比例：>50% 恐惧；26%~50% 恐惧免疫则驱逐；<25% 取消威力造 999 固伤并+2 物攻。必中。',
        '横扫千军': '非强降敌 1 物防；敌血低于阈值取消威力造 999 固伤与 111 波及。必中。',
        '魂噬龙息': '敌血低于阈值必中造 999 固伤回首格 2 PP；否则删最近 4 PP。',
    }

    def on_check_certain(self, cast, certain):
        if cast.key == 1585:
            thresh = min(600, 150 + 50 * sum(positive(cast.v).values()))
            if cast.v.hp < thresh:
                return True
        elif cast.key == 1589:
            empty = sum(1 for x in cast.enemy if x <= 0)
            if cast.v.hp < 200 + 100 * empty:
                return True
        return certain

    def skill_1585(self, c):
        thresh = min(600, 150 + 50 * sum(positive(c.v).values()))
        if c.v.hp < thresh:
            c.strike(999)
            if c.v.hp <= 0:
                c.power = 0
                c.heal(c.u.maximum * 30 // 100)
        else:
            c.strike(100)

    def skill_1587(self, c):
        if c.u.hp * 4 < c.u.maximum:
            c.power = 0
            c.strike(999)
            c.u.change('攻击', 2)
        elif c.u.hp * 2 <= c.u.maximum:
            if c.status('恐惧') == '免疫':
                c.b.expel(c.i, c.j)
        else:
            c.status('恐惧')

    def skill_1588(self, c):
        c.v.change('防御', -1, force=False)
        thresh = 175 + 50 * max(0, c.u.stages.get('攻击', 0))
        if c.v.hp < thresh:
            c.strike(999)
            if c.v.hp <= 0:
                c.power = 0
                c.splash(111)

    def skill_1589(self, c):
        empty = sum(1 for x in c.enemy if x <= 0)
        if c.v.hp < 200 + 100 * empty:
            c.strike(999)
            if c.v.hp <= 0:
                c.power = 0
                c.restore(2, slots=[0])
        else:
            prev = c.r.get('previous_cast')
            if prev is not None:
                c.delete(4, [prev])
