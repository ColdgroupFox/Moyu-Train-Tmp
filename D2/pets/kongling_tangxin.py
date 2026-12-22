"""空灵糖心（3257）宠物插件。"""
from phases import remaining_sustain, restart_follow
from pets.base import PetPlugin, cleanse, reset_all


class KonglingTangxinPlugin(PetPlugin):
    name = '空灵糖心'
    default_talent = 55
    default_skills = (3473, 3474, 3475, 3186)
    skill_pool = (3473, 3474, 3475, 3186, 1444)
    self_target_skills = frozenset({3473})
    crest = ('#6e58c7', '#38b55d', 'M24 6c8 4 14 12 14 22 0 8-6 14-14 14S10 36 10 28c0-10 6-18 14-22z')
    skill_tips = {
        '幽糖幻影': '净化回 50% 血，无糖果时获全技最大 PP 之和颗糖果；免疫异常负面召迷雾 5 回合，期间固伤减 80（留 1）、受任意伤失 2 糖果、上回合 PP 减少 >=2 失等量糖果回邻友。',
        '甜圈怒吼': '召芬芳 4 回合，按炸弹糖增威（上限 120），烧伤并波及（上限 160）；敌连用同技删本回合 2 PP 获盾，否则 +1 物攻（上限 3）强倒置敌正面。必中。',
        '糖糖轰炸': '非芬芳必中。出手前受击失半数糖果；删敌全技 1 PP 回他技 1 PP，威力后回血（非芬芳 +40%）；降敌 1 物防（非芬芳强制）；芬芳追固伤；敌用威力技额外 1 回合。',
        '涤瑕': '按敌负面等级增威（上限 80）；芬芳回他技 1 PP；敌免疫负面则 +1 物攻；威力后净化双方并按净化项数删敌全技 PP（上限 3）。必中。',
        '一发入魂': '无正面双攻双防则威力前 +1 物攻；有则按正面双攻双防总等级 *60 增威并在威力后强制重置自身正面双攻双防。miss 无效。',
    }

    def _bomb_candy(self, pet, mem):
        total_pp = sum(s.pp for s in pet.skills)
        return max(0, total_pp - mem['local'].get('candy', 0))

    def on_enter(self, game, side, old, turn):
        pet, mem = game.info(side)
        if pet.talent_id == 55:
            front = game.battle.teams[side].front
            foe_front = game.battle.teams[1 - side].front
            reset_all(front, True)
            for k, v in foe_front.stages.items():
                if v != 0:
                    front.change(k, v, force=True)

    def is_immune(self, game, side, pet, mem, status):
        if pet.talent_id != 71:
            return False
        elem_cnt = len({s.element for s in pet.skills})
        order = ('恐惧', '冰冻', '睡眠', '迷惑')
        return status in order[:elem_cnt]

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem['local']
        cur_pp = list(game.pp[side][game.battle.teams[side].active])
        prev_pp = loc.get('pp_prev_turn')
        loc['pp_prev_turn'] = cur_pp
        if remaining_sustain(loc, 'youtang', game.turn) > 0 and prev_pp:
            prev_sel = loc.get('previous_selected')
            if prev_sel is not None and prev_sel < len(cur_pp):
                diff = prev_pp[prev_sel] - cur_pp[prev_sel]
                if diff >= 2 and loc.get('candy', 0) > 0:
                    lost = min(loc['candy'], diff)
                    loc['candy'] -= lost
                    heal_amt = min(200, 50 * diff)
                    active = game.battle.teams[side].active
                    for idx in game.battle.teams[side].bench():
                        if abs(idx - active) == 1:
                            game.battle.teams[side].members[idx].heal(heal_amt)

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if remaining_sustain(mem.get('local', {}), 'youtang', game.turn) > 0 and fixed > 0:
            fixed = max(1, fixed - 80)
        return main, fixed, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.get('local', {})
        if remaining_sustain(loc, 'youtang', game.turn) > 0 and result.get('output', 0) > 0:
            loc['candy'] = max(0, loc.get('candy', 0) - 2)

    def on_check_certain(self, cast, certain):
        if cast.key == 3475 and cast.g.common_field() != '芬芳':
            return True
        return certain

    def skill_3473(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        if c.l.get('candy', 0) == 0:
            c.l['candy'] = sum(s.pp for s in c.p.skills)
            c.heal(c.l['candy'])
        c.extend_sustain('immune', 5)
        c.sustain('negative', 5)
        c.u.immune_down = True
        c.sustain('youtang', 5)
        c.field('迷雾', 5, True)

    def skill_3474(self, c):
        c.field('芬芳', 4, False)
        c.power += min(120, 7 * self._bomb_candy(c.p, c.m))
        c.status('烧伤')
        ghost_cnt = sum(1 for s_side in (0, 1) for q in c.g.spec[s_side] if '幽灵' in q.types)
        if ghost_cnt > 0:
            c.splash(min(160, 20 * ghost_cnt))
        foe_sel = c.g.selected[c.j]
        if foe_sel is not None and foe_sel == c.r.get('previous_selected'):
            c.delete(2, [foe_sel])
            c.u.shield = 20 * c.q.skills[foe_sel].pp
        else:
            if c.u.stages.get('攻击', 0) < 3:
                c.u.change('攻击', 1)
            for k, v in list(c.v.stages.items()):
                if v > 0:
                    c.v.change(k, mode='invert', force=True)

    def skill_3475(self, c):
        if c.follow:
            c.power += min(100, 8 * self._bomb_candy(c.p, c.m))
            non_ghost = sum(1 for s_side in (0, 1) for q in c.g.spec[s_side] if '幽灵' not in q.types)
            if non_ghost > 0:
                c.splash(min(150, 25 * non_ghost))
            return
        if c.g.hurt[c.i] > 0:
            c.l['candy'] = c.l.get('candy', 0) - c.l.get('candy', 0) // 2
        c.delete(1)
        c.restore(1, exclude=c.k)
        is_aroma = c.g.common_field() == '芬芳'
        c.v.change('防御', -1, force=not is_aroma)
        if is_aroma:
            env_rounds = c.g.fields.environment.rounds
            c.strike(min(180, 45 * env_rounds))
        c.l['tangtang_after'] = not is_aroma
        c.l['tangtang_heal'] = True
        foe_sel = c.g.selected[c.j]
        if foe_sel is not None and c.q.skills[foe_sel].power > 0:
            restart_follow(c.l, c.k, 1)

    def skill_1444(self, c):
        keys = ('攻击', '魔攻', '防御', '魔防')
        pos_lv = sum(max(0, c.u.stages.get(k, 0)) for k in keys)
        if pos_lv == 0:
            c.u.change('攻击', 1)
        else:
            c.power += 60 * pos_lv
            c.l['yifa_reset_after'] = True

    def on_cast_after(self, cast):
        if cast.l.pop('tangtang_heal', False):
            non_aroma = cast.l.pop('tangtang_after', False)
            amt = min(150, cast.u.maximum * 10 // 100 + cast.output * 50 // 100)
            if non_aroma:
                amt = amt * 140 // 100
            cast.heal(amt)
        if cast.l.pop('yifa_reset_after', False):
            for k in ('攻击', '魔攻', '防御', '魔防'):
                if cast.u.stages.get(k, 0) > 0:
                    cast.u.change(k, mode='reset', force=True)

    def status_badges(self, game, side, slot, mem):
        badges = []
        cd = mem.get('local', {}).get('candy', 0)
        if cd:
            badges.append(f'糖果 {cd}')
        if remaining_sustain(mem.get('local', {}), 'youtang', game.turn) > 0:
            badges.append('免疫异常')
        return badges
