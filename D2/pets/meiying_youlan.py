"""魅影幽兰（2320）宠物插件。"""
from phases import remaining_sustain
from pets.base import PetPlugin


class MeiyingYoulanPlugin(PetPlugin):
    name = '魅影幽兰'
    talent_override = (0, '')
    default_skills = (1583, 1581, 1580, 1582)
    skill_pool = (1583, 1581, 1580, 1582)
    self_target_skills = frozenset({1583})
    repeat_skills = {1580: 4}
    hide_number_skills = frozenset({1582})
    crest = ('#80deea', '#4527a0', 'M24 6c8 8 12 14 12 20a12 12 0 0 1-24 0c0-6 4-12 12-20z')
    skill_tips = {
        '凝霜': '5 回合免异常，每回合回 150 精力，受威力伤-30%，受伤害时冰冻对手。',
        '纯白': '穿透锁强强制重置双方强化并锁定全场 5 回合（提前换下敌方锁强延续）。必中。',
        '雪隐': '连续 5 回合：首回合召冰雹 5 回合，回合内受威力伤-15%，每回合造 1/4~1/6 敌最大精力固伤。对水冰神水及 BOSS 必 miss。',
        '寒冰': '冰冻对手（免疫删上回合 4 PP 并回其他技 1 PP）；若对手已被冰冻，则令敌方下一只登场宠物被冰冻。必中。',
    }

    def on_round_prepare(self, game, side, pet, mem):
        if remaining_sustain(mem.get('local', {}), 'ningshuang', game.turn) > 0 and game.battle.teams[side].front.hp > 0:
            game.heal(side, 150)

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem.get('local', {})
        if main > 0:
            if remaining_sustain(loc, 'ningshuang', game.turn) > 0:
                main = main * 70 // 100
            if remaining_sustain(loc, 'xueyin_dr', game.turn) > 0:
                main = main * 85 // 100
        return main, fixed, cap

    def on_segment_post(self, game, side, defender, mem, result):
        if remaining_sustain(mem.get('local', {}), 'ningshuang', game.turn) > 0 and result.get('output', 0) > 0:
            foe_side = 1 - side
            if game.battle.teams[foe_side].front.hp > 0:
                game.apply_status(foe_side, '冰冻', source=side)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        foe_team = game.battle.teams[1 - side]
        src = f'chunbai_{side}_{exiting_slot}'
        for k, lock in list(foe_team.stage_locks.items()):
            if lock.get('source') == src:
                lock['duration'] = None

    def skill_1583(self, c):
        c.extend_sustain('immune', 5)
        c.sustain('ningshuang', 5)
        c.heal(150)

    def skill_1580(self, c):
        if set(c.v.types) & {'水', '冰', '神水'}:
            return
        if not c.follow:
            c.field('冰雹', 5, True)
            c.sustain('xueyin_dr', 5)
        div = c.g.rng.choice((4, 5, 6))
        c.strike(c.v.maximum // div)

    def skill_1582(self, c):
        if '冰冻' in c.v.ticks:
            c.d.shared['next_entry_status'] = '冰冻'
        elif c.status('冰冻') == '免疫':
            prev = c.r.get('previous_cast')
            if prev is not None:
                c.delete(4, [prev])
            c.restore(1, exclude=c.k)
