"""滟媚迪娜（3142）宠物插件。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse


class YanmeiDinaPlugin(PetPlugin):
    name = '滟媚迪娜'
    default_skills = (3191, 3192, 3193, 1386)
    skill_pool = (3191, 3192, 3193, 1386)
    self_target_skills = frozenset({3191, 1386})
    crest = ('#2b95eb', '#ec6eb2', 'M24 6c8 6 12 14 12 22 0 6-6 12-12 14-6-2-12-8-12-14 0-8 4-16 12-22z')
    skill_tips = {
        '积水成渊': '净化回 50% 血，免疫异常负面召阴雨 5 回合；先手概率闪避后手；主动威力技后删本技 1 PP；首回合 PP=5 下次威力必暴，<=2 回他技 2 PP。',
        '夜涌狂澜': '恐惧、删全技 1 PP、+1 魔攻；威力后若积水成渊 PP=0 则多删全技 1 PP 并 +1 魔攻，否则追 30% 固伤（上限 150）回等额血。必中。',
        '沧溟凌空': '召阴雨 5 回合；依敌基础先手 >=10 回复或删除积水成渊 PP；造成（积水成渊 PP，上限 4）段 80% 护盾固伤（每段上限 50）。',
        '飞燕凌波': '回复我方全体存活宠物 25% 最大精力；按使用前有效 PP 为全队存活强化。',
    }

    def on_defend_scale(self, cast):
        if cast.q.awake and cast.out.get('effective'):
            cast.scale = cast.scale * 70 // 100

    def on_cast_passive(self, cast):
        if cast.p.awake and cast.s.category == '变化' and cast.u.shield < 120:
            cast.u.shield = 120

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem['local']
        if remaining_sustain(loc, 'jishui', game.turn) > 0:
            js_slot = next((idx for idx, s in enumerate(pet.skills) if s.sid == 3191), None)
            if js_slot is not None:
                lost = pet.skills[js_slot].pp - game.pp[side][game.battle.teams[side].active][js_slot]
                if lost > 0 and game.rng.randrange(100) < 10 * lost:
                    loc['later'] = game.turn

    def on_cast_before_script(self, cast, hit):
        if hit and cast.s.power > 0 and cast.l.pop('jishui_next_crit', False):
            cast.force_crit = True

    def on_cast_after(self, cast):
        if not cast.follow and cast.s.power > 0 and remaining_sustain(cast.l, 'jishui', cast.turn) > 0:
            js_slot = next((idx for idx, s in enumerate(cast.p.skills) if s.sid == 3191), None)
            if js_slot is not None:
                cast.g.change_pp(cast.i, -1, slots=[js_slot])
        if cast.l.pop('yeyong_after', False):
            js_slot = next((idx for idx, s in enumerate(cast.p.skills) if s.sid == 3191), None)
            js_pp = cast.own[js_slot] if js_slot is not None else 0
            if js_pp == 0:
                cast.delete(1)
                cast.u.change('魔攻', 1)
            elif cast.output > 0:
                amt = min(150, cast.output * 30 // 100)
                if amt > 0:
                    if cast.v.hp > 0:
                        cast.strike(amt)
                    cast.heal(amt)

    def skill_3191(self, c):
        c.protect(5, 50)
        c.sustain('negative', 5)
        c.u.immune_down = True
        c.sustain('jishui', 5)
        c.field('阴雨', 5, True)
        eff_pp = c.l.get('last_pay_before', c.own[c.k] + 1) - (1 if c.l.get('last_pay_extra') else 0)
        if eff_pp == 5:
            c.l['jishui_next_crit'] = True
        elif eff_pp <= 2:
            c.restore(2, exclude=c.k)

    def skill_3192(self, c):
        c.status('恐惧')
        c.delete(1)
        c.u.change('魔攻', 1)
        c.l['yeyong_after'] = True

    def skill_3193(self, c):
        c.field('阴雨', 5, True)
        js_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 3191), None)
        foe_sel = c.g.selected[c.j]
        if js_slot is not None and foe_sel is not None:
            foe_prio = c.q.skills[foe_sel].priority
            diff = abs(foe_prio - c.s.priority) + 1
            if foe_prio >= c.s.priority:
                c.restore(diff, slots=[js_slot])
            else:
                c.g.change_pp(c.i, -diff, slots=[js_slot])
        if js_slot is not None:
            segs = min(4, c.own[js_slot])
            amt = min(50, c.u.shield * 80 // 100)
            if amt > 0:
                for _ in range(segs):
                    if c.v.hp > 0:
                        c.strike(amt)

    def status_badges(self, game, side, slot, mem):
        badges = []
        if remaining_sustain(mem.get('local', {}), 'jishui', game.turn) > 0:
            badges.append('免疫异常')
        return badges
