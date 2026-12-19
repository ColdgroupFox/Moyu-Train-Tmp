"""幻梦天使（3351）宠物插件。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, positive, reset


class HuanmengTianshiPlugin(PetPlugin):
    name = '幻梦天使'
    talent_override = (0, '')
    default_skills = (3778, 3779, 3780, 1700)
    skill_pool = (3778, 3779, 3780, 1700, 2197, 399)
    independent_skills = {1700: ('效果',)}
    self_target_skills = frozenset({3778})
    repeat_skills = {2197: 2}
    crest = ('#ec6eb2', '#80410b', 'M24 8c6 0 10 4 10 10s-4 14-10 22c-6-8-10-16-10-22s4-10 10-10z')
    skill_tips = {
        '龙吟侔天': '净化回血，免疫异常负面并召乐园 6 回合；受威力伤 -30%（非神系克制且场下有 >1 血队友则 -65% 并转移降低部分的 80%）；先手结算前叠盾 +1 魔攻；阵亡回场下 40% 最大精力。',
        '裂镜幻爪': '诅咒对手，按场下残血队友增威；按敌正面伤队友并追固伤/强重置；龙阵必中追固伤，乐园下次受威力必克且额外 2 回合，其他环境伤队友召龙阵 6 回合。',
        '方仪法则': '迷惑对手，乐园 +50 威；受击删敌最近 2 PP 回龙吟，未受击回首格 1 PP 召乐园 6 回合；场下血 <=300 下招强化/提先手，<=200 自伤 60% 回队友 50%。',
        '幻化重影': 'miss 仍生效。依自身精力比例造成 2 段等额固伤（100~320），回复 15% 最大精力，删敌全技 2 PP 并回己他技 1 PP。',
        '萌龙爆弹': '连续 3 回合发动。miss 无效。',
        '知己知彼': '命中后连续 2 回合发动，次回合必中且威力翻倍但无法主动行动；受控推迟。',
    }

    def on_check_certain(self, cast, certain):
        if cast.key == 3779 and not cast.follow and cast.g.common_field() == '龙阵':
            return True
        return certain

    def on_cast_before_script(self, cast, hit):
        if not hit or cast.follow:
            return
        if remaining_sustain(cast.l, 'longyin', cast.turn) > 0 and cast.first:
            add = min(max(0, 150 - cast.u.shield), cast.u.maximum * 20 // 100)
            if add > 0:
                cast.u.shield += add
            cast.u.change('魔攻', 1)
        if cast.l.pop('fangyi_next', False):
            if cast.s.power > 0:
                cast.u.change('魔攻', 1)

    def priority_bonus(self, game, side, pet, mem, skill):
        if mem['local'].get('fangyi_next') and skill.category == '变化':
            return 2
        return 0

    def on_defend_params(self, cast):
        if cast.r.pop('liejing_next_super', False):
            return {'force_effective': True, 'allow_god_effective': True}
        return {}

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if remaining_sustain(mem['local'], 'longyin', game.turn) > 0 and getattr(game, '_segment_power', False):
            is_eff = getattr(game, '_segment_effective', False)
            el = getattr(game, '_segment_element', '')
            from affinity import GODS
            bench_gt1 = [
                idx for idx in game.battle.teams[side].bench()
                if game.battle.teams[side].members[idx].hp > 1
            ]
            if is_eff and el not in GODS and bench_gt1:
                reduced = n * 65 // 100
                n = n - reduced
                trans = reduced * 80 // 100
                if trans > 0:
                    per = max(1, trans // len(bench_gt1))
                    for idx in bench_gt1:
                        mate = game.battle.teams[side].members[idx]
                        mate.lose(min(max(0, mate.hp - 1), per))
            else:
                n = n * 70 // 100
        return n, cap

    def on_ko(self, game, side, slot, pet, mem, emit):
        if remaining_sustain(mem['local'], 'longyin', game.turn) > 0:
            amt = game.battle.teams[side].front.maximum * 40 // 100
            for idx in game.battle.teams[side].bench():
                game.battle.teams[side].members[idx].heal(amt)

    def _hurt_bench_keep1(self, c, pct):
        for idx in c.a.bench():
            mate = c.a.members[idx]
            loss = min(max(0, mate.hp - 1), mate.maximum * pct // 100)
            if loss > 0:
                mate.lose(loss)

    def skill_3778(self, c):
        c.protect(6, 50)
        c.sustain('negative', 6)
        c.u.immune_down = True
        c.sustain('longyin', 6)
        c.field('乐园', 6, False)

    def skill_3779(self, c):
        if c.follow:
            c.power = 0
            foe_loss = max(c.u.maximum - c.u.hp, c.v.maximum - c.v.hp)
            c.strike(min(120, foe_loss * 20 // 100))
            return
        c.status('诅咒')
        low_cnt = sum(1 for idx in c.a.bench() if c.a.members[idx].hp * 2 <= c.a.members[idx].maximum)
        c.power += 20 * low_cnt
        pos_lv = sum(positive(c.v).values())
        if pos_lv >= 1:
            self._hurt_bench_keep1(c, 15)
            c.strike(min(150, 30 * pos_lv))
        if pos_lv >= 4:
            self._hurt_bench_keep1(c, 10)
            reset(c.v, True)
        env = c.g.fields.environment.active
        if env == '龙阵':
            c.l['liejing_dragon_after'] = True
        elif env == '乐园':
            c.l['liejing_next_super'] = True
            from phases import restart_follow
            restart_follow(c.l, c.k, 2)
        elif env:
            self._hurt_bench_keep1(c, 20)
            c.field('龙阵', 6, False)

    def skill_3780(self, c):
        c.status('迷惑')
        if c.g.common_field() == '乐园':
            c.power += 50
        if c.g.hurt[c.i] > 0:
            if c.last is not None:
                c.delete(2, [c.last])
            for idx, sk in enumerate(c.p.skills):
                if sk.sid == 3778:
                    c.restore(1, slots=[idx])
                    break
        else:
            c.restore(1, slots=[0])
            c.field('乐园', 6, False)
        bench_hp = sum(c.a.members[idx].hp for idx in c.a.bench())
        if bench_hp <= 300:
            c.u.change('速度', 1)
            c.l['fangyi_next'] = True
        if bench_hp <= 200:
            self_dmg = min(max(0, c.u.hp - 1), c.u.maximum * 60 // 100)
            if self_dmg > 0:
                actual = c.u.lose(self_dmg)
                heal_amt = actual * 50 // 100
                if heal_amt > 0:
                    for idx in c.a.bench():
                        c.a.members[idx].heal(heal_amt)

    def skill_1700(self, c):
        ratio = c.u.maximum // max(1, c.u.hp)
        dmg = min(320, 20 + 80 * ratio)
        c.strike(dmg)
        if c.v.hp > 0:
            c.strike(dmg)
        c.heal(c.u.maximum * 15 // 100)
        c.delete(2)
        c.restore(1, exclude=c.k)

    def skill_2197(self, c):
        pass

    def on_cast_after(self, cast):
        if cast.l.pop('liejing_dragon_after', False) and cast.output > 0 and cast.v.hp > 0:
            cast.strike(min(200, cast.output))

    def status_badges(self, game, side, slot, mem):
        badges = []
        if remaining_sustain(mem.get('local', {}), 'longyin', game.turn) > 0:
            badges.append('免疫异常')
        return badges
