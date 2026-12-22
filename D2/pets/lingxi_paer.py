"""灵息帕尔 (pet_id=2528) — 恶魔，无血脉。"""
from pets.base import PetPlugin, cleanse


class LingxiPaerPlugin(PetPlugin):
    name = '灵息帕尔'
    crest = ('恶魔', '灵息', '灵息帕尔')
    talent_override = ('无血脉', 0)
    default_skills = (1993, 1992, 1994, 1991)
    skill_pool = (1993, 1992, 1994, 1991, 1132)
    self_target_skills = frozenset({1993, 1132})

    skill_tips = {
        '古堡回响': '净化自身，5 回合免疫异常与负面；无天气环境回 80% 血，否则回 50% 血并首回合在任意天气召血月 6 回合、任意环境召暗黑城 6 回合。',
    }

    def on_skill(self, c, sid):
        if sid == 1993:
            cleanse(c.u)
            c.extend_sustain('immune', 5)
            c.sustain('negative', 5)
            c.u.immune_down = True
            w_name = c.g.fields.weather.active
            e_name = c.g.fields.environment.active
            has_w = bool(w_name) and w_name != '锁定'
            has_e = bool(e_name) and e_name != '锁定'
            locked_empty = (not has_w and not has_e) or any(
                s.kind == '锁定' and s.left > 0 for s in c.g.board.sides
            )
            if locked_empty and not has_w and not has_e:
                c.heal(c.u.maximum * 80 // 100)
            else:
                c.heal(c.u.maximum * 50 // 100)
                if not c.follow:
                    if has_w:
                        c.field('血月', 6, True)
                    if has_e:
                        c.field('暗黑城', 6)
        else:
            super().on_skill(c, sid)

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        lv = game.memory[foe_side][foe_slot].get('local', {}).get('blood_hunt', 0)
        return [f'猎血 {lv}'] if lv > 0 else []
