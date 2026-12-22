"""赛施尔（2542）宠物插件。"""
import math
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, reset


class SaishierPlugin(PetPlugin):
    name = '赛施尔'
    talent_override = (0, '')
    default_skills = (1952, 1953, 1954, 1955)
    skill_pool = (1952, 1953, 1954, 1955, 1429, 1442)
    self_target_skills = frozenset({1952})
    independent_skills = {1954: ('效果',)}
    crest = ('#7e57c2', '#1a237e', 'M24 6a14 14 0 1 0 10 24A10 10 0 1 1 24 6z')
    skill_tips = {
        '圆月佑': '回 50% 血（召血月失败 80%）回其他 1 PP 降命中闪避；召血月 6 回合免控 4 回合；4 回合每回合 150 盾且受虫武威力伤-70%；空 PP 后用其他技 3 次重置。',
        '半月黯': '净异常恐惧（免疫强重置敌正面并赋己负面）；负面<3 降速删全 2 PP 并波及，>=3 增威删最近半 PP 净负面+1 攻。必中。',
        '新月升': '造 100+30*己阵亡数固伤；有负面再造敌最大精力比例固伤并等量回血后重置负面。miss 仍生效。',
        '暗月绝': '免控 1 回合；敌现血低于阈值造 9999 固伤+1 攻，否则删最近 4 PP；净化自身负面。必中。',
        '天魔解体': '造成（60% 基础物攻+70*正面物攻+55~80 随机数）点固伤并波及 35%，随后自身受到当前精力固伤。必中。',
        '互相伤害': '依已损与异常负面造成固伤后净化自身。必中。',
    }

    def on_round_prepare(self, game, side, pet, mem):
        if remaining_sustain(mem.get('local', {}), 'yuanyue', game.turn) > 0:
            game.battle.teams[side].front.shield = 150

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n > 0 and remaining_sustain(mem.get('local', {}), 'yuanyue', game.turn) > 0:
            ac = getattr(game, '_active_cast', None)
            if ac is not None and getattr(game, '_segment_power', False) and (set(ac.p.types) & {'虫', '武'}):
                n = n * 30 // 100
        return n, cap

    def on_cast_after(self, cast):
        if not cast.follow and cast.key != 1952:
            for idx, s in enumerate(cast.p.skills):
                if s.sid == 1952 and cast.own[idx] <= 0:
                    cnt = cast.l.get('yuanyue_cnt', 0) + 1
                    if cnt >= 3:
                        cast.l['yuanyue_cnt'] = 0
                        cast.restore(1, slots=[idx])
                    else:
                        cast.l['yuanyue_cnt'] = cnt
                    break

    def skill_1952(self, c):
        ok = c.field('血月', 6, True)
        pct = 50 if ok else 80
        c.heal(c.u.maximum * pct // 100)
        c.restore(1, exclude=c.k)
        c.u.change('命中', -1)
        c.u.change('闪避', -1)
        c.extend_sustain('immune', 4)
        c.sustain('yuanyue', 4)
        c.u.shield = 150
        c.l['yuanyue_cnt'] = 0

    def skill_1953(self, c):
        if '睡眠' in c.u.ticks:
            c.u.deep_sleep = False
        c.u.ticks.clear()
        if c.status('恐惧') == '免疫':
            for k in list(c.v.stages):
                if c.v.stages[k] > 0:
                    row = c.v.change(k, mode='reset', force=True)
                    if row['old'] != row['new']:
                        c.u.change(k, -1)
        neg_cnt = sum(1 for v in c.u.stages.values() if v < 0)
        if neg_cnt < 3:
            c.u.change('速度', -1)
            c.delete(2)
            c.splash(50 + 25 * neg_cnt)
        else:
            before_neg = sum(1 for v in c.u.stages.values() if v < 0)
            c.u.cleanse_down(force=True)
            after_neg = sum(1 for v in c.u.stages.values() if v < 0)
            c.power += 30 * max(0, before_neg - after_neg)
            prev = c.r.get('previous_cast')
            if prev is not None:
                c.delete(math.ceil(c.q.skills[prev].pp * 0.5), [prev])
            c.u.change('攻击', 1)

    def skill_1954(self, c):
        dead_allies = sum(1 for idx in c.a.bench() if c.a.members[idx].hp <= 0)
        c.strike(100 + 30 * dead_allies)
        neg_cnt = sum(1 for v in c.u.stages.values() if v < 0)
        if neg_cnt > 0:
            amt = c.v.maximum * (10 + 5 * neg_cnt) // 100
            if amt > 0:
                c.strike(amt)
                c.heal(amt)
            c.u.cleanse_down(force=True)

    def skill_1955(self, c):
        c.extend_sustain('immune', 1)
        neg_cnt = sum(1 for v in c.u.stages.values() if v < 0)
        thresh = min(450, 150 + 50 * neg_cnt)
        if c.v.hp < thresh:
            c.strike(9999)
            c.u.change('攻击', 1)
        else:
            prev = c.r.get('previous_cast')
            if prev is not None:
                c.delete(4, [prev])
        c.u.cleanse_down(force=True)
