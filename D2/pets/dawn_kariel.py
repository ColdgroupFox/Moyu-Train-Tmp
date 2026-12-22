"""破晓凯瑞尔插件（4 魔力值·光系·无血脉·双形态：常态 / 觉醒形态）。"""
from extensions214 import clear_board
from pets.base import PetPlugin, cleanse, reset_all


class DawnKarielPlugin(PetPlugin):
    name = '破晓凯瑞尔'
    talent_override = ('无血脉', 0)
    default_skills = (2104, 2103, 2106, 2105)
    skill_pool = (2104, 2103, 2106, 2105)
    self_target_skills = frozenset({2104})
    protected_skills = frozenset({2104})
    independent_skills = {2103: ('效果',), 2106: ('效果',)}
    repeat_skills = {2103: 4, 2106: 2}
    confusion_immune_skills = frozenset({2106})
    hide_number_skills = frozenset({2103})
    crest = (
        '#ffe57f',
        '#9c680e',
        'M24 3 29 16 43 14 33 25 40 39 27 33 24 45 21 33 8 39 15 25 5 14 19 16ZM24 14A10 10 0 1 0 24 34A10 10 0 1 0 24 14Z',
    )
    skill_tips = {
        '曦光霁曙': '清除天气环境、净化并重置自身强化、回满精力并重置其他技能 PP、1 回合免疫威力伤害并进入觉醒形态（免疫异常与负面，灼霞先手+3）。本技能 PP 免疫删除且不可回复。',
        '云涛晓雾': '主动使用退出觉醒形态。首回合闪避后手非必中技能，净化回血并召唤曙光 6 回合、免疫异常 5 回合；连续 5 回合按实时形态获得 120 护盾与固伤吸血（非觉醒）或回血回 PP（觉醒）。miss 仍生效。',
        '灼霞': '连续 3 回合按实时形态发动。常态首段诅咒并召曙光，群删 PP。觉醒每段置防，首段恐惧，续段按强化项数造成固伤并回复两倍。未命中提示不阻止效果。',
        '流辉': '必中。常态倒置自身负面、加物攻，伤后清除敌强化。觉醒清场、必暴、倒置正面、群删 PP，回复威力伤害的 25% 并减免威力伤害 30% 一回合。',
    }

    def on_enter_always(self, game, side, old, turn):
        if game.info(side)[1].get('dawn_awake'):
            game.battle.teams[side].front.immune_down = True

    def on_round_prepare(self, game, side, pet, mem):
        if mem.get('dawn_awake'):
            game.battle.teams[side].front.immune_down = True

    def is_skill_immune(self, game, side, pet, mem, status):
        return bool(mem.get('dawn_awake'))

    def on_check_certain(self, cast, certain):
        # 两招的效果独立于命中提示。普通必闪、翠芽后手闪避不显示 miss；
        # 恶魔典籍与精灵竖琴实际发动的后手闪避仍保留 miss 事件。
        if cast.key not in self.independent_skills:
            return certain
        if not cast.first and cast.r.get('later', -1) >= cast.turn:
            if cast.r.get('report_later_miss_turn') == cast.turn or cast.r.get('shalu_counter_turn') == cast.turn:
                return certain
            return True
        return True

    def priority_bonus(self, game, side, pet, mem, skill):
        return 3 if skill.sid == 2106 and mem.get('dawn_awake') else 0

    def skill_2104(self, c):
        only = c.i if c.routed else None
        if clear_board(c.g, '无条件', only):
            c.log('清场')
        if '睡眠' in c.u.ticks:
            c.u.deep_sleep = False
        c.u.ticks.clear()
        for k in list(c.u.stages):
            c.u.change(k, mode='reset', force=True, bypass_lock=True)
        c.heal(c.u.maximum)
        for idx, s in enumerate(c.p.skills):
            if idx != c.k and c.own[idx] < s.pp:
                c.restore(s.pp - c.own[idx], slots=[idx])
        c.sustain('no_power', 1)
        c.m['dawn_awake'] = True
        c.u.immune_down = True
        c.log('形态切换', form='觉醒')

    def skill_2103(self, c):
        if not c.follow:
            # 游戏内 2103 首回合闪避后手非必中，必中优先由 Move.cast 判定。
            c.l['later'] = max(c.turn, c.l.get('later', -1))
            if c.m.get('dawn_awake'):
                c.m['dawn_awake'] = False
                c.u.immune_down = bool(c.l.get('negative', 0) > c.turn)
                c.log('形态切换', form='常态')
            cleanse(c.u)
            pct = 25 if c.u.shield > 0 else 40
            c.heal(c.u.maximum * pct // 100)
            ok = c.field('曙光', 6, True)
            c.l['yuntao_weather_fail'] = not ok
            c.extend_sustain('immune', 5)
            c.u.give_shield(120, stack=False)
            return

        c.u.give_shield(120, stack=False)
        if c.m.get('dawn_awake'):
            c.heal(c.u.maximum * 20 // 100)
            c.restore(1, exclude_ids=(2104,))
        else:
            rate = 15 if c.l.get('yuntao_weather_fail') else 10
            dmg = c.v.maximum * rate // 100
            c.strike(dmg)
            c.heal(dmg)

    def skill_2106(self, c):
        # C1 实锤：曙光天气下使用灼霞会刷新曙光天气回合（endR 11->12, left=6）
        if not c.m.get('dawn_awake'):
            if not c.follow:
                res = c.g.apply_status(c.j, '诅咒', source=c.i)
                c.log('诅咒', result=res)
                c.l['zhuoxia_cursed'] = res in ('已记录', '已保留', '已刷新')
                c.field('曙光', 6, True)
                if not c.l['zhuoxia_cursed']:
                    c.restore(1, exclude=c.k, exclude_ids=(2104,))
                c.delete(2)
            else:
                c.delete(1 + int(bool(c.l.get('zhuoxia_cursed'))))
            return

        if not c.follow:
            c.l['zhuoxia_cursed'] = False
            res = c.g.apply_status(c.j, '恐惧', source=c.i)
            c.log('恐惧', result=res)
            if res == '免疫':
                liuhui = [idx for idx, s in enumerate(c.p.skills) if s.sid == 2105]
                if liuhui:
                    c.restore(1, slots=liuhui)
        cur_def = c.v.stages.get('防御', 0)
        if cur_def < 1:
            c.v.change('防御', 1 - cur_def)
        if not c.follow:
            return
        items = sum(1 for v in c.v.stages.values() if v != 0)
        dmg = 15 * (1 + items)
        c.strike(dmg)
        c.heal(2 * dmg)

    def skill_2105(self, c):
        if not c.m.get('dawn_awake'):
            for k, n in list(c.u.stages.items()):
                if n < 0:
                    c.u.change(k, mode='invert')
            if c.u.stages.get('攻击', 0) < 2:
                c.u.change('攻击', 1, cap_stage=2)
            has_stages = any(v != 0 for v in c.v.stages.values())
            dmg = c.v.maximum * (8 if has_stages else 18) // 100
            c.strike(dmg)
            return

        only = c.i if c.routed else None
        cleared = bool(clear_board(c.g, '无条件', only))
        if cleared:
            c.log('清场')
        for k in list(c.u.stages):
            c.u.change(k, mode='reset', force=True, bypass_lock=True)
        for k, n in list(c.v.stages.items()):
            if n > 0:
                c.v.change(k, mode='invert', force=True, bypass_lock=True)
        empty_pp = sum(1 for v in c.own if v == 0)
        neg_levels = sum(-n for k, n in c.v.stages.items() if k != '防御' and n < 0)
        c.power += 55 + 30 * empty_pp + 70 * min(6, neg_levels)
        c.out['force_crit'] = True
        has_neg = any(n < 0 for n in c.v.stages.values())
        c.liuhui_delete = 1 + int(cleared or has_neg)

    def on_cast_after(self, c):
        if c.key != 2105:
            return
        if not c.m.get('dawn_awake'):
            reset_all(c.v, force=False)
            return
        if c.output > 0:
            c.heal(c.output // 4)
        c.sustain('liuhui_reduce', 1)
        c.delete(c.liuhui_delete)

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if mem['local'].get('liuhui_reduce', -1) >= game.turn:
            main = main * 70 // 100
        return main, fixed, cap

    def status_badges(self, game, side, slot, mem):
        return ['觉醒形态'] if mem.get('dawn_awake') else []
