"""权天使·肆意（2985）宠物插件。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, positive, reset, is_negative_immune


class QuantianshiSiyiPlugin(PetPlugin):
    name = '权天使·肆意'
    talent_override = (0, '')
    default_skills = (2732, 2733, 2734, 2735)
    skill_pool = (2732, 2733, 2734, 2735, 2753)
    self_target_skills = frozenset({2732})
    repeat_skills = {2733: 2}
    independent_skills = {2733: ('效果',)}
    crest = ('#ffd866', '#b8860b', 'M24 6l5 12h13l-10 8 4 12-12-8-12 8 4-12L6 18h13z')
    skill_tips = {
        '青霄松风': '净化回 50% 血，8 回合免控免负召曙光；期间威伤+20%、免概率暴击、受任意伤-30%。',
        '飞宇云浮': '连续 3 回合：首回合净+1 魔攻并先手反弹/后手降魔防；后续回血；青霄松风 PP 耗尽时额外免控 3 回合并追固伤。miss 仍生效。',
        '神意凌风': '迷惑（免疫删全 1 PP）；打恶魔必暴否则为队友回 30% 威伤；曙光波及 30% 威伤；青霄松风耗尽直接删全 2 PP。必中。',
        '乘风万里': '强重置敌正面并按青霄松风 PP 增威（无正面回其他技 PP）；威后追 20%/曙光 25% 敌已损固伤；青霄松风耗尽删本回合 3 PP。必中。',
        '平地花式': '烧伤对手，免疫时若物防可降则 100 固伤降 2 物防，否则 200 固伤删全 2 PP。必中。',
    }

    @staticmethod
    def _2732_exhausted(c, missing_counts_as_exhausted=True):
        for idx, s in enumerate(c.p.skills):
            if s.sid == 2732:
                return c.own[idx] <= 0
        return missing_counts_as_exhausted

    def on_attack_scale(self, cast):
        if remaining_sustain(cast.l, 'qingxiao', cast.turn) > 0:
            cast.scale = cast.scale * 120 // 100

    def defend_no_random_crit(self, cast):
        return remaining_sustain(cast.r, 'qingxiao', cast.turn) > 0

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if remaining_sustain(mem.get('local', {}), 'qingxiao', game.turn) > 0 and n > 0:
            n = n * 70 // 100
        return n, cap

    def on_cast_after(self, cast):
        if cast.l.pop('shenyi_after', False) and cast.output > 0:
            amt = cast.output * 30 // 100
            if amt > 0:
                if cast.l.pop('shenyi_heal_allies', False):
                    for idx, m in enumerate(cast.a.members):
                        if idx != cast.a.active and m.hp > 0:
                            m.heal(amt)
                if cast.g.common_field() == '曙光':
                    cast.splash(amt)
        if cast.l.pop('chengfeng_after', False) and cast.v.hp > 0:
            lost = cast.v.maximum - cast.v.hp
            if cast.g.common_field() == '曙光':
                amt = lost * 25 // 100
            else:
                amt = lost * 20 // 100
            if amt > 0:
                cast.strike(amt)

    def skill_2732(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 8)
        c.sustain('negative', 8)
        c.u.immune_down = True
        c.sustain('qingxiao', 8)
        c.field('曙光', 8, True)

    def skill_2733(self, c):
        if not c.follow:
            c.l['feiyu_step'] = 1
        else:
            c.l['feiyu_step'] = c.l.get('feiyu_step', 1) + 1
        step = c.l['feiyu_step']
        ex = self._2732_exhausted(c, missing_counts_as_exhausted=True)
        if step == 1:
            cleanse(c.u)
            if c.u.stages.get('魔攻', 0) < 3:
                c.u.change('魔攻', 1)
            if c.first:
                c.l['bounce'] = c.turn
            else:
                c.v.change('魔防', -1, force=False)
            if ex:
                c.extend_sustain('immune', 3)
                c.sustain('negative', 3)
                c.u.immune_down = True
        elif step == 2:
            pct = 20 if ex else 15
            c.heal((c.u.maximum - c.u.hp) * pct // 100)
            if ex:
                dual = sum(1 for pet in c.g.spec[c.i] if len(pet.types) >= 2)
                c.strike(min(90, 30 * dual))
        else:
            pct = 25 if ex else 20
            c.heal((c.u.maximum - c.u.hp) * pct // 100)
            if ex:
                single = sum(1 for pet in c.g.spec[c.i] if len(pet.types) == 1)
                c.strike(min(90, 30 * single))

    def skill_2734(self, c):
        ex = self._2732_exhausted(c, missing_counts_as_exhausted=False)
        res = c.status('迷惑')
        if ex:
            c.delete(2)
        elif res == '免疫':
            c.delete(1)
        if '恶魔' in c.v.types:
            c.out['force_crit'] = True
        else:
            c.l['shenyi_heal_allies'] = True
        c.l['shenyi_after'] = True

    def skill_2735(self, c):
        had_pos = bool(positive(c.v))
        reset(c.v, force=True)
        pp_2732 = next((c.own[idx] for idx, s in enumerate(c.p.skills) if s.sid == 2732), 0)
        c.power += 20 * pp_2732
        if not had_pos:
            c.restore(1, exclude_ids=(2733,))
        if self._2732_exhausted(c, missing_counts_as_exhausted=True):
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                c.delete(3, [foe_sel])
        c.l['chengfeng_after'] = True

    def skill_2753(self, c):
        if c.status('烧伤') == '免疫':
            immune_neg = is_negative_immune(c.v, c.r, c.turn)
            if immune_neg:
                c.strike(200)
                c.delete(2)
            else:
                c.strike(100)
                c.v.change('防御', -2, force=False)
