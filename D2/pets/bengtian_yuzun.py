"""蹦天御尊 (pet_id=2419) — 神草，无血脉。"""
from pets.base import PetPlugin, cleanse


class BengtianYuzunPlugin(PetPlugin):
    name = '蹦天御尊'
    crest = ('神草', '御尊', '蹦天御尊')
    talent_override = ('无血脉', 0)
    default_skills = (1756, 1758, 1757, 1755)
    skill_pool = (1756, 1758, 1757, 1755, 1759)
    self_target_skills = frozenset({1756})
    non_inducible_skills = frozenset({1757})
    repeat_skills = {1755: 2}
    independent_skills = {1755: ('效果',)}

    skill_tips = {
        '森罗幻界': '净化自身，回复 50% 最大精力与其他技能 1 PP，免疫异常并召唤芬芳环境 5 回合。',
        '千叶缭乱': '获 1 回合必闪，删敌全技 2 PP 并寄生（成功再删 1 PP），按基础魔攻、正面魔攻与敌空 PP 技能数打固伤（上限 500）。必中。',
        '御临天征': '诱导对手 2 回合重复本回合技能；出手前受伤反打 200% 固伤，否则+2 魔攻并回森罗幻界 1 PP。miss 无效。',
        '针刺爆斩': '连发 3 回合：每回合威力前麻醉对手，若自身有异常或负面则打 999 固伤、净化自身并回森罗幻界 1 PP。miss 仍生效。',
    }

    def on_skill(self, c, sid):
        if sid == 1756:
            cleanse(c.u)
            c.heal(c.u.maximum * 50 // 100)
            c.restore(1, exclude=c.k)
            c.extend_sustain('immune', 5)
            c.field('芬芳', 5)
        elif sid == 1758:
            c.sustain('dodge', 1)
            if c.i != c.j:
                c.delete(2)
                res = c.g.apply_status(c.j, '寄生', source=c.i)
                c.log('寄生', result=res)
                if res in ('已记录', '已刷新'):
                    c.delete(1)
            foe_side = 1 - c.i
            empty_cnt = sum(1 for v in c.g.pp[foe_side][c.b.teams[foe_side].active] if v <= 0)
            dmg = min(500, c.p.magic * 20 // 100 + 75 * max(0, c.u.stages.get('魔攻', 0)) + 100 * empty_cnt)
            if c.i != c.j and dmg > 0 and c.v.hp > 0:
                c.strike(dmg)
        elif sid == 1757:
            if c.i != c.j:
                foe_sel = c.g.selected[c.j]
                if foe_sel is not None:
                    c.g.induce(c.j, foe_sel, 2, defer_pp=True)
            lh = c.g.last_hurt[c.i]
            if lh > 0:
                if c.i != c.j and c.v.hp > 0:
                    c.strike(lh * 2)
            else:
                c.u.change('魔攻', 2)
                sl_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 1756), None)
                if sl_slot is not None:
                    c.restore(1, slots=[sl_slot])
        elif sid == 1755:
            if c.i != c.j:
                c.status('麻醉')
            if c.u.ticks or any(v < 0 for v in c.u.stages.values()):
                if c.i != c.j and c.v.hp > 0:
                    c.strike(999)
                cleanse(c.u)
                sl_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 1756), None)
                if sl_slot is not None:
                    c.restore(1, slots=[sl_slot])
        else:
            super().on_skill(c, sid)
