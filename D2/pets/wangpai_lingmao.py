"""王牌灵猫（2887）宠物插件。"""
import math
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, reset, try_induce


class WangpaiLingmaoPlugin(PetPlugin):
    name = '王牌灵猫'
    talent_override = (0, '')
    innate_immunities = frozenset({'睡眠', '麻醉', '迷惑', '诅咒'})
    default_skills = (2548, 2549, 2550, 1213)
    skill_pool = (2548, 2549, 2550, 1213, 1153)
    self_target_skills = frozenset({2548})
    non_inducible_skills = frozenset({2549})
    crest = ('#74c69d', '#2d6a4f', 'M16 10l8-4 8 4 6 12-14 18-14-18 6-12z')
    skill_tips = {
        '王牌投手': '净化回 40% 血，6 回合免控且受威伤视作无属性；首回合免后手威伤并召芬芳 6 回合（失败回血提升至 60% 并穿透锁强重置敌正面）。',
        '好球': '诱导下回合重复本回合技能，免控 1 回合；依敌最近技能为威力/变化分别+1 攻减伤 30%（敌换下失效）或非强制重置删最近 2 PP。miss 仍免控。',
        '完封': '后手依敌连用同技及受伤情况删 PP、按类型相同/不同回 PP 回血并提升威力。必中。',
        '洞察打击': '删除对手最近使用技能 5 PP。必中。',
        '幻想编织': '催眠对手，被免疫则回复自身 20% 最大精力。miss 无效。',
    }

    def on_defend_params(self, cast):
        if remaining_sustain(cast.r, 'wangpai_noattr', cast.turn) > 0:
            return {'neutral_attack': True}
        return {}

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if main > 0 and mem.get('local', {}).get('wangpai_immune_later_turn') == game.turn:
            if getattr(game, 'first', None) != side:
                main = 0
        return main, fixed, cap

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if n > 0 and remaining_sustain(loc, 'haoqiu_red', game.turn) > 0:
            tgt = loc.get('haoqiu_target')
            foe_cur = [1 - side, game.battle.teams[1 - side].active]
            if tgt is None or tgt == foe_cur:
                ac = getattr(game, '_active_cast', None)
                if ac is not None and ac.s.power > 0:
                    n = n * 70 // 100
        return n, cap

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        loc = owner_mem.get('local', {})
        if loc.get('haoqiu_target') == [foe_side, exiting_slot]:
            loc.pop('haoqiu_red', None)
            loc.get('durations', {}).pop('haoqiu_red', None)
            loc.pop('haoqiu_target', None)

    def on_segment_post(self, game, side, defender, mem, result):
        if result.get('output', 0) > 0:
            mem.setdefault('local', {})['took_dmg_turn'] = game.turn

    def on_cast_miss(self, cast):
        if cast.key == 2549:
            cast.extend_sustain('immune', 1)

    def skill_2548(self, c):
        cleanse(c.u)
        c.extend_sustain('immune', 6)
        c.sustain('wangpai_noattr', 6)
        c.l['wangpai_immune_later_turn'] = c.turn
        if c.field('芬芳', 6, True):
            c.heal(c.u.maximum * 40 // 100)
        else:
            c.heal(c.u.maximum * 60 // 100)
            reset(c.v, force=True, rule='穿透锁强')

    def skill_2549(self, c):
        c.extend_sustain('immune', 1)
        try_induce(c, 1)
        prev = c.r.get('previous_cast')
        if prev is not None:
            if c.q.skills[prev].power > 0:
                c.u.change('攻击', 1)
                c.sustain('haoqiu_red', 3)
                c.l['haoqiu_target'] = [c.j, c.d.active]
            else:
                reset(c.v, force=False)
                c.delete(2, [prev])

    def skill_2550(self, c):
        if c.first:
            return
        cur = c.g.selected[c.j]
        prev = c.r.get('previous_cast')
        before_pp = list(c.enemy)
        same_move = (cur is not None and prev is not None and cur == prev)
        if same_move:
            if c.l.get('took_dmg_turn') == c.turn:
                c.u.change('攻击', 1)
                c.delete(math.ceil(c.q.skills[cur].pp * 0.6), [cur])
            else:
                for idx, sk in enumerate(c.q.skills):
                    c.delete(math.ceil(sk.pp * 0.25), [idx])
        if cur is not None and prev is not None:
            cur_is_pw = c.q.skills[cur].power > 0
            prev_is_pw = c.q.skills[prev].power > 0
            if cur_is_pw == prev_is_pw:
                c.restore(1, exclude=c.k)
                c.heal(c.u.maximum * 15 // 100)
            else:
                c.restore(1, slots=[0])
        if same_move:
            actual_del = sum(max(0, b - a) for b, a in zip(before_pp, c.enemy))
            c.power = 150 + 20 * actual_del
