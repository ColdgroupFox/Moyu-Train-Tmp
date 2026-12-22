"""立夏（2335）宠物插件。"""
from phases import restart_follow
from pets.base import PetPlugin
import rules215 as fx


class LixiaPlugin(PetPlugin):
    name = '立夏'
    talent_override = (0, '')
    default_skills = (1636, 1637)
    skill_pool = (1636, 1637)
    self_target_skills = frozenset({1636})
    crest = ('#f48fb1', '#4fc3f7', 'M24 6c6 8 10 14 10 20a10 10 0 0 1-20 0c0-6 4-12 10-20z')
    skill_tips = {
        '南柯一梦': '召梦境 6 回合非强降 2 速；2 回合后若仍为梦境则回 50% 血、其他技 2 PP 并+2 魔防。',
        '镜花水月': '未被催眠则催眠（梦境下延迟至下回合催眠）；已被催眠则先造 60% 计算强化物防固伤再解睡。miss 无效。',
    }

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'nanke_dream' and game.common_field() == '梦境':
            front = game.battle.teams[side].front
            if front.hp > 0:
                game.heal(side, front.maximum * 50 // 100)
                game.change_pp(side, 2, exclude=slot)
                front.change('魔防', 2)

    def skill_1637(self, c):
        if c.follow:
            if c.l.pop('jinghua_delay', False):
                c.status('睡眠')
            return
        if '睡眠' in c.v.ticks:
            c.strike(int(fx.ability(c.u, c.p, '防御')) * 60 // 100)
            if c.v.hp > 0:
                c.v.ticks.pop('睡眠', None)
                c.v.deep_sleep = False
        elif c.g.common_field() == '梦境':
            c.l['jinghua_delay'] = True
            restart_follow(c.l, c.k, 1)
        else:
            c.status('睡眠')
