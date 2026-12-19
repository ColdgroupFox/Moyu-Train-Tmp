"""星耀独角兽（2348）宠物插件（血脉：12 寒冰护甲）。"""
from pets.base import PetPlugin, cleanse, reset


class XingyaoDujiaoshouPlugin(PetPlugin):
    name = '星耀独角兽'
    default_skills = (1679, 1680, 1681, 1355)
    skill_pool = (1679, 1680, 1681, 1355)
    self_target_skills = frozenset({1679})
    crest = ('#80d8ff', '#4527a0', 'M24 4l6 14 14 4-14 4-6 14-6-14-14-4 14-4z')
    skill_tips = {
        '圣耀星翼': '净化回 50% 血，4 回合免异常，召唤梦境 6 回合，回复其他技能 2 PP。',
        '冰火之歌': '我方全体存活回 30% 血并冰冻对手（免疫对敌全体造 20% 敌最大固伤并己回等量血）。miss 无效。',
        '疾风角剑': '威力前非强重置敌正面，敌免负面必暴；令后手受到的伤害变为等量回复精力。必中。',
        '鹰眼术': '删除对手最近使用技能 10 PP。必中。',
    }

    def foe_priority_adjust(self, game, owner_side, foe_side, skill, prio):
        foe_loc = game.info(foe_side)[1].get('local', {})
        foe_pet = game.info(foe_side)[0]
        slot = next((idx for idx, s in enumerate(foe_pet.skills) if s is skill), None)
        if slot is not None and foe_loc.get('hanbing_prio_minus2', {}).get(str(slot)):
            return prio - 2
        return prio

    def on_foe_active_cast(self, cast, hit, owner_side):
        cast.l.get('hanbing_prio_minus2', {}).pop(str(cast.k), None)

    def on_power_hit_reflect(self, cast, n, result):
        if cast.q.awake and cast.q.talent_id == 12 and result.get('power_output', 0) > 0:
            if cast.u.hp > 0 and cast.g.rng.randint(1, 100) <= 50:
                cast.g.apply_status(cast.i, '冰冻', source=cast.j)
            if cast.s.element in ('水', '神水'):
                cast.l.setdefault('hanbing_to_ice', {})[str(cast.k)] = True
            else:
                cast.l.setdefault('hanbing_prio_minus2', {})[str(cast.k)] = True

    def skill_1679(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 4)
        c.field('梦境', 6, True)
        c.restore(2, exclude=c.k)

    def skill_1680(self, c):
        amt = c.u.maximum * 30 // 100
        c.heal(amt)
        for idx, m in enumerate(c.a.members):
            if idx != c.a.active and m.hp > 0:
                m.heal(amt)
        if c.status('冰冻') == '免疫':
            dmg = c.v.maximum * 20 // 100
            if dmg > 0:
                c.strike(dmg)
                c.splash(dmg)
                c.heal(dmg)

    def skill_1681(self, c):
        reset(c.v, force=False)
        if c.v.immune_down:
            c.out['force_crit'] = True
        c.l['convert_later'] = c.turn
