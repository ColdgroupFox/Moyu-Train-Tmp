"""火云邪神（2579）宠物插件（血脉：21 毛发尽失）。"""
import math
import rules215 as fx
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, reset_all


class HuoyunXieshenPlugin(PetPlugin):
    name = '火云邪神'
    default_skills = (2345, 2343, 2344, 2346)
    skill_pool = (2345, 2343, 2344, 2346)
    self_target_skills = frozenset({2343})
    repeat_skills = {2345: 1}
    independent_skills = {2345: ('效果',), 2344: ('效果',)}
    crest = ('#ff7043', '#37474f', 'M24 6c8 6 12 14 10 22-4 8-16 8-20 0C12 20 16 12 24 6z')
    skill_tips = {
        '赤云绯雾': '连续 2 回合：首回合净异常免睡冰恐 2 回合（成功闪避），依敌最近技先手回 PP 删 PP 或+敌命中回本技；末回合回 35% 血。miss 仍生效。',
        '丹成体筑': '净化回 35% 血，5 回合免异常、视作无属性、不触发概率暴击；获盾 2 回合；上回合未用赤云绯雾则 1 回合必闪。',
        '丹能初现': '召陨石（失败+1 魔攻）增威；依次触发恐惧/束缚/降魔防/删全技 1 PP/固伤满 2 项；先手双防+10%，后手获争先标记。miss 仍触发除控制外效果。',
        '朱红烈焰': '造固伤增威；召暴晒 6 回合（成功非强重置删最近 2 PP，失败强重置；重置失败删全技 PP）。必中。',
    }

    def on_enter(self, game, side, old, turn):
        pet, mem = game.info(side)
        if turn > 0 and pet.awake and pet.talent_id == 21:
            mem.setdefault('local', {})['maofa_immune'] = True

    def is_immune(self, game, side, pet, mem, status):
        return bool(mem.get('local', {}).get('maofa_immune'))

    def on_cast_passive(self, cast):
        if not cast.follow and cast.p.awake and cast.p.talent_id == 21:
            items = sum(1 for v in cast.u.stages.values() if v != 0)
            if items > 0:
                reset_all(cast.u, force=True)
                cast.g.change_pp(1 - cast.i, -items)
        if not cast.follow and cast.key in (2343, 2344, 2345, 2346):
            cast.l.pop('maofa_immune', None)

    def on_cast_after(self, cast):
        if not cast.follow and cast.key in (2343, 2344, 2345, 2346):
            cast.l.pop('maofa_immune', None)

    def on_defend_params(self, cast):
        out = {}
        if remaining_sustain(cast.r, 'dancheng', cast.turn) > 0:
            out['neutral_attack'] = True
        if cast.r.get('danneng_phys_def_turn') == cast.turn:
            out['def_pct'] = 110
        return out

    def no_random_crit(self, cast):
        return remaining_sustain(cast.l, 'dancheng', cast.turn) > 0

    def on_check_certain(self, cast, certain):
        if cast.key == 2344 and cast.l.get('zhengxian'):
            return True
        return certain

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if mem.get('local', {}).get('zhengxian') and getattr(game, 'first', None) != side:
            if main > 0:
                main = max(0, main - 30)
            if fixed > 0:
                fixed = max(0, fixed - 30)
        return main, fixed, cap

    def order_force(self, game, side, own_base_prio, foe_base_prio, own_skill, foe_skill):
        if own_skill is None or foe_skill is None:
            return 0
        pet, mem = game.info(side)
        if not mem.get('local', {}).get('zhengxian'):
            return 0
        common = game.common_field()
        if common == '梦境':
            return 0
        own_fp = game.final_priority(side, own_skill) + int(common == '迷雾' and own_skill.element == '幽灵')
        foe_fp = game.final_priority(1 - side, foe_skill) + int(common == '迷雾' and foe_skill.element == '幽灵')
        if own_fp != foe_fp:
            return 0
        foe_pet, _ = game.info(1 - side)
        if common == '疾风' and (('翼' in pet.types) != ('翼' in foe_pet.types)):
            return 0
        from turn_core import speed_for_order
        env = game.fields.environment.active
        own_spd = speed_for_order(game.battle.teams[side].front, pet, env)
        foe_spd = speed_for_order(game.battle.teams[1 - side].front, foe_pet, env)
        if own_spd < foe_spd:
            mem['local'].pop('zhengxian', None)
            return 1
        return 0

    def status_badges(self, game, side, slot, mem):
        return ['争先'] if mem.get('local', {}).get('zhengxian') else []

    def _chiyun_lost_pp(self, c):
        for idx, s in enumerate(c.p.skills):
            if s.sid == 2345:
                return max(0, s.pp - c.own[idx])
        return 0

    def skill_2345(self, c):
        if not c.follow:
            had_st = bool(c.u.ticks)
            if '睡眠' in c.u.ticks:
                c.u.deep_sleep = False
            c.u.ticks.clear()
            for st in ('睡眠', '冰冻', '恐惧'):
                c.l.setdefault('partial', {})[st] = max(c.l.get('partial', {}).get(st, -1), c.turn + 1)
            if had_st:
                c.sustain('dodge', 1)
            prev = c.r.get('previous_cast')
            if prev is not None:
                sk = c.q.skills[prev]
                if sk.priority > 8:
                    c.restore(1, exclude=c.k)
                    if sk.power > 0:
                        c.delete(min(4, sk.priority - 8), [prev])
                    else:
                        c.delete(math.ceil((sk.priority - 7) / 3))
                else:
                    c.v.change('命中', 1)
                    c.restore(1, slots=[c.k])
        else:
            c.heal(c.u.maximum * 35 // 100)

    def skill_2343(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 35 // 100)
        c.extend_sustain('immune', 5)
        c.sustain('dancheng', 5)
        c.u.shield = 150 + 15 * self._chiyun_lost_pp(c)
        c.sustain('canyan_shield_clear', 2)
        prev_own = c.l.get('previous_cast')
        if prev_own is None or c.p.skills[prev_own].sid != 2345:
            c.sustain('dodge', 1)

    def skill_2344(self, c):
        if not c.field('陨石', 5, True):
            c.u.change('魔攻', 1)
        c.power += 5 * self._chiyun_lost_pp(c)
        hit = c.out.get('check', {}).get('hit', True)
        cnt = 0
        if hit:
            if c.status('恐惧') not in ('免疫', '已有'):
                cnt += 1
            if cnt < 2 and c.status('束缚') not in ('免疫', '已有'):
                cnt += 1
        if cnt < 2:
            row = c.v.change('魔防', -1, force=False)
            if row['old'] != row['new']:
                cnt += 1
        if cnt < 2:
            before_pp = list(c.enemy)
            c.delete(1)
            if any(a < b for a, b in zip(c.enemy, before_pp)):
                cnt += 1
        if cnt < 2:
            c.strike((c.v.maximum - c.v.hp) * 20 // 100)
        if c.first:
            c.l['danneng_phys_def_turn'] = c.turn
        else:
            c.l['zhengxian'] = True

    def skill_2346(self, c):
        items = sum(1 for v in c.v.stages.values() if v != 0)
        abs_sum = sum(abs(v) for v in c.v.stages.values())
        empty_pp = sum(1 for x in c.enemy if x <= 0)
        c.strike(min(240, 40 + 50 * items))
        c.power += min(240, 18 * abs_sum + 30 * empty_pp)
        sun_ok = c.field('暴晒', 6, True)
        had_any = items > 0
        dropped = reset_all(c.v, force=not sun_ok)
        if sun_ok and dropped > 0:
            prev = c.r.get('previous_cast')
            if prev is not None:
                c.delete(2, [prev])
        elif had_any and dropped == 0:
            c.delete(items)
