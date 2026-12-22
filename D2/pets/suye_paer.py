"""溯夜帕尔 (pet_id=2811) — 恶魔，无血脉。"""
from pets.base import PetPlugin, cleanse
import rules215 as fx


class SuyePaerPlugin(PetPlugin):
    name = '溯夜帕尔'
    crest = ('恶魔', '猎血', '帕尔')
    talent_override = ('无血脉', 0)
    default_skills = (2447, 2448, 1992, 1994)
    skill_pool = default_skills + (1132,)
    self_target_skills = frozenset({2447})
    independent_skills = {2448: ('效果',)}

    skill_tips = {
        '才华': '净化并刷新 150 护盾，回 35% 血（对手觉醒任意血脉翻倍）；首回合召血月（失败暗黑城）6 回合；6 回合免控免负且护盾被击破删敌最近使用技能 2 PP。',
        '儒雅': '算强魔攻低于敌则按自身算强双防 10% 增威；按敌猎血标记追固伤（>=60）、1 层+1 魔防、2 层低血获 1 回合必闪并受威伤删全 1 PP。miss 仍生效。',
    }

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.get('local', {})
        if loc.get('caihua_active', -1) >= game.turn and result.get('shield_broken'):
            foe_side = 1 - side
            foe_sel = game.selected[foe_side]
            if foe_sel is None:
                foe_sel = game.info(foe_side)[1].get('local', {}).get('last')
            if foe_sel is not None:
                game.change_pp(foe_side, -2, slots=[foe_sel])
        if loc.get('ruya_retaliate_turn') == game.turn and getattr(game, '_segment_power', False) and result.get('power_output', 0) > 0:
            game.change_pp(1 - side, -1)

    def on_skill(self, c, sid):
        if sid == 2447:
            cleanse(c.u)
            c.u.shield = 150
            opp_awake = c.g.info(1 - c.i)[0].awake
            pct = 70 if opp_awake else 35
            c.heal(c.u.maximum * pct // 100)
            if not c.follow and not c.field('血月', 6):
                c.field('暗黑城', 6)
            c.extend_sustain('immune', 6)
            c.sustain('negative', 6)
            c.u.immune_down = True
            c.sustain('caihua_active', 6)
        elif sid == 2448:
            if fx.ability(c.u, c.p, '魔攻') < fx.ability(c.v, c.q, '魔攻'):
                both_def = int(fx.ability(c.u, c.p, '防御')) + int(fx.ability(c.u, c.p, '魔防'))
                c.power += both_def * 10 // 100
            bh = c.r.get('blood_hunt', 0)
            if bh > 0 and c.v.hp > 0:
                alive_cnt = sum(1 for m in c.a.members if m.hp > 0) + sum(1 for m in c.d.members if m.hp > 0)
                c.strike(max(60, 15 * alive_cnt))
            if bh == 1:
                c.u.change('魔防', 1)
            elif bh == 2 and c.u.hp * 10 < c.u.maximum * 3:
                c.sustain('dodge', 1)
                c.l['ruya_retaliate_turn'] = c.turn
        else:
            super().on_skill(c, sid)

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        bh = game.memory[foe_side][foe_slot].get('local', {}).get('blood_hunt', 0)
        return [f'猎血 {bh}'] if bh > 0 else []
