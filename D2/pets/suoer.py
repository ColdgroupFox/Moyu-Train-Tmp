"""娑儿（3109）宠物插件。"""
import math
import status_core
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, positive, reset


class SuoerPlugin(PetPlugin):
    name = '娑儿'
    talent_override = (0, '')
    default_skills = (3069, 3070, 3071, 3072)
    skill_pool = (3069, 3070, 3071, 3072, 1442, 344)
    self_target_skills = frozenset({3069, 3070})
    crest = ('#9c56d9', '#3b7a57', 'M24 6c6 8 10 14 10 20a10 10 0 0 1-20 0c0-6 4-12 10-20z')
    skill_tips = {
        '瘴满雾': '终止萌生枝；回 60% 血，5 回合免控召瘴气；受控改获烧伤（已有转诅咒）且异常伤留 1 血；减任意伤；对敌正面翻倍；变化技必中。',
        '萌生枝': '终止瘴满雾；净化回 60% 血，5 回合免所有异常召芬芳；受控-1 魔攻；减任意伤；回复+10%。',
        '琪花瑶草': '按现血增威，魔攻视同最低负面等级（上限 3）；威力前召芬芳 3 回合并删敌全技 PP；全队存活回血后净化并回其他技 1 PP。必中。',
        '毒草灵苗': '按已损增威，魔攻视同敌最高正面等级（上限 3）；半血以下获护盾；束缚删上回合 2 PP 回其他毒技 1 PP 并波及；威力前净化（净化异常成功强重置敌正面）。miss 无效。',
        '互相伤害': '依已损与异常负面造成固伤后净化自身。必中。',
        '叶之风暴': '威力伤害后非强制降低自身 2 级魔攻。miss 无效。',
    }

    def on_round_prepare(self, game, side, pet, mem):
        front = game.battle.teams[side].front
        front.defence['dot_keep_1'] = remaining_sustain(mem.get('local', {}), 'zhangmanwu', game.turn) > 0

    def is_skill_immune(self, game, side, pet, mem, status):
        if remaining_sustain(mem.get('local', {}), 'zhangmanwu', game.turn) > 0:
            return status in status_core.CONTROL
        return False

    def on_immune_block(self, game, side, pet, mem, status):
        loc = mem.get('local', {})
        front = game.battle.teams[side].front
        if status in status_core.CONTROL:
            if remaining_sustain(loc, 'zhangmanwu', game.turn) > 0:
                if '烧伤' in front.ticks:
                    front.ticks.pop('烧伤', None)
                    front.ticks['诅咒'] = 0
                else:
                    front.ticks['烧伤'] = 0
            elif remaining_sustain(loc, 'mengsheng', game.turn) > 0:
                front.change('魔攻', -1)

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if n <= 0:
            return n, cap
        front = game.battle.teams[side].front
        if remaining_sustain(loc, 'zhangmanwu', game.turn) > 0:
            foe_front = game.battle.teams[1 - side].front
            pct = min(80, 10 + 20 * len(front.ticks) + 15 * sum(positive(foe_front).values()))
            n = n * (100 - pct) // 100
        elif remaining_sustain(loc, 'mengsheng', game.turn) > 0:
            neg_sum = sum(-v for v in front.stages.values() if v < 0)
            non_grass = sum(1 for s in defender.skills if s.element != '草')
            red = min(80, 10 + 20 * neg_sum + 30 * non_grass)
            n = max(0, n - red)
        return n, cap

    def on_check_certain(self, cast, certain):
        if remaining_sustain(cast.l, 'zhangmanwu', cast.turn) > 0 and cast.s.category == '变化':
            return True
        return certain

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side == target_side and remaining_sustain(mem.get('local', {}), 'mengsheng', game.turn) > 0:
            return 10, 0, False
        return 0, 0, False

    def on_attack_params(self, cast):
        if cast.key == 3071:
            return {'atk_stage_override': cast.l.get('qihua_atk_stage', 0)}
        if cast.key == 3072:
            return {'atk_stage_override': cast.l.get('ducao_atk_stage', 0)}
        return {}

    def on_cast_before_script(self, cast, hit):
        if hit and cast.i != cast.j and remaining_sustain(cast.l, 'zhangmanwu', cast.turn) > 0:
            cast.l['_zmw_foe_stages'] = dict(cast.v.stages)

    def on_cast_after(self, cast):
        old_foe = cast.l.pop('_zmw_foe_stages', None)
        if old_foe is not None and cast.i != cast.j and cast.v.hp > 0 and remaining_sustain(cast.l, 'zhangmanwu', cast.turn) > 0:
            for k, new_v in list(cast.v.stages.items()):
                old_v = old_foe.get(k, 0)
                if new_v > old_v and new_v > 0:
                    delta = new_v - old_v
                    cast.v.change(k, delta)

    def skill_3069(self, c):
        c.l.get('durations', {}).pop('mengsheng', None)
        c.l.pop('mengsheng', None)
        c.heal(c.u.maximum * 60 // 100)
        c.sustain('zhangmanwu', 5)
        c.u.defence['dot_keep_1'] = True
        c.field('瘴气', 5, True)

    def skill_3070(self, c):
        c.l.get('durations', {}).pop('zhangmanwu', None)
        c.l.pop('zhangmanwu', None)
        c.u.defence.pop('dot_keep_1', None)
        cleanse(c.u)
        c.heal(c.u.maximum * 60 // 100)
        c.extend_sustain('immune', 5)
        c.sustain('mengsheng', 5)
        c.field('芬芳', 5, True)

    def skill_3071(self, c):
        c.power += c.u.hp * 20 // 100
        c.l['qihua_atk_stage'] = min(3, max((abs(v) for v in c.u.stages.values() if v < 0), default=0))
        c.field('芬芳', 3, True)
        neg_sum = sum(-v for v in c.u.stages.values() if v < 0)
        c.delete(min(3, math.ceil(1 + 0.2 * neg_sum)))
        heal_amt = c.p.magic * 10 // 100
        if heal_amt > 0:
            c.heal(heal_amt)
            for idx, m in enumerate(c.a.members):
                if idx != c.a.active and m.hp > 0:
                    m.heal(heal_amt)
        cleanse(c.u)
        c.restore(1, exclude=c.k)

    def skill_3072(self, c):
        c.power += (c.u.maximum - c.u.hp) * 20 // 100
        c.l['ducao_atk_stage'] = min(3, max((v for v in c.v.stages.values() if v > 0), default=0))
        if c.u.hp * 2 <= c.u.maximum:
            c.u.shield = min(120, (c.u.maximum - c.u.hp) * 30 // 100)
        c.status('束缚')
        prev = c.r.get('previous_cast')
        if prev is not None:
            c.delete(2, [prev])
        poison_slots = [idx for idx, s in enumerate(c.p.skills) if s.element == '毒' and idx != c.k]
        if poison_slots:
            c.restore(1, slots=poison_slots)
        c.splash(c.p.magic * 10 // 100)
        before_ticks = len(c.u.ticks)
        cleanse(c.u)
        if before_ticks > 0 and len(c.u.ticks) < before_ticks:
            reset(c.v, force=True)
