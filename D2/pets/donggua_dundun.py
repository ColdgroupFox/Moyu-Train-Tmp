"""冬瓜吨吨（2881）宠物插件。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, positive


class DongguaDundunPlugin(PetPlugin):
    name = '冬瓜吨吨'
    talent_override = (0, '')
    default_skills = (3766, 3767, 2165, 1725)
    skill_pool = (3766, 3767, 2165, 1725, 1440)
    self_target_skills = frozenset({3766})
    crest = ('#80b918', '#55a630', 'M24 6c9 0 14 7 14 18s-5 18-14 18-14-7-14-18S15 6 24 6z')
    skill_tips = {
        '瓜田石阵': '净化回 60*双方威力技数，5 回合免控免负召芬芳；先手降敌后手伤，后手必中降敌物防；非芬芳其他技先手+1 并召陨石。',
        '饭瓜流弹': '恐惧（免疫按敌最大 PP 增威）；有天气+1 攻获盾（被先手技打破删该技 2 PP）；抵抗追固伤（上限 150）、克制按双方全强化绝对值和波及。miss 无效。',
        '千鸟穿空': '删全技（不同正面项数，上限 2）PP；芬芳+50 威回其他 1 PP，非芬芳天气翻倍。miss 无效。',
        '爆裂碎击': '降 1 物防混乱并虚弱 50% 威伤 3 回合；陨石波及 30%。miss 无效。',
        '船锚风暴': '连续 3 回合每回合造成 20% 物攻+10~25 固伤。必中。',
    }

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid != 3766 and remaining_sustain(mem.get('local', {}), 'guatian', game.turn) > 0 and game.common_field() != '芬芳':
            return 1
        return 0

    def on_round_prepare(self, game, side, pet, mem):
        left = remaining_sustain(mem.get('local', {}), 'guatian', game.turn)
        if left > 0 and game.common_field() not in ('芬芳', '陨石'):
            from extensions214 import cast_ground
            cast_ground(game, side, '陨石', 1 + left, True)

    def on_board_change(self, game, side, pet, mem, old_board, new_board, reason):
        left = remaining_sustain(mem.get('local', {}), 'guatian', game.turn)
        if left > 0 and game.common_field() not in ('芬芳', '陨石'):
            from extensions214 import cast_ground
            cast_ground(game, side, '陨石', 1 + left, True)

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.get('local', {})
        if loc.get('fangua_shield_watch') and result.get('shield_broken'):
            loc['fangua_shield_watch'] = False
            if (
                result.get('enemy')
                and getattr(game, '_segment_enemy_skill', False)
                and getattr(game, 'first', None) == 1 - side
            ):
                foe_sel = game.selected[1 - side]
                if foe_sel is not None:
                    game.change_pp(1 - side, -2, slots=[foe_sel])

    def on_order(self, game, side, first, subject, pet, mem):
        loc = mem.setdefault('local', {})
        if remaining_sustain(loc, 'guatian', game.turn) > 0:
            if first:
                foe_sel = game.selected[1 - side]
                foe_pp = game.info(1 - side)[0].skills[foe_sel].pp if foe_sel is not None else 0
                loc['guatian_later_red_turn'] = game.turn
                loc['guatian_later_red_pct'] = 2 * foe_pp
            else:
                loc['guatian_sure_turn'] = game.turn
                game.battle.teams[1 - side].front.change('防御', -1, force=False)

    def on_check_certain(self, cast, certain):
        if cast.l.get('guatian_sure_turn') == cast.turn:
            return True
        return certain

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if n > 0 and loc.get('guatian_later_red_turn') == game.turn and getattr(game, 'first', None) == side:
            pct = loc.get('guatian_later_red_pct', 0)
            n = max(0, n * (100 - pct) // 100)
        return n, cap

    def on_cast_after(self, cast):
        if cast.l.pop('fangua_after', False):
            rel = cast.out.get('relation', '1')
            from fractions import Fraction
            r = Fraction(rel)
            if r < 1 and cast.v.hp > 0:
                cast.strike(min(150, 80 + cast.u.shield))
            elif r > 1:
                stage_abs = sum(abs(v) for v in cast.u.stages.values()) + sum(abs(v) for v in cast.v.stages.values())
                bench_alive = sum(1 for idx, m in enumerate(cast.d.members) if idx != cast.d.active and m.hp > 0)
                cast.splash(5 * stage_abs + 10 * bench_alive)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        opp_loc = game.info(1 - side)[1].get('local', {})
        pw = opp_loc.get('power_weak')
        if pw and pw.get('owner') == (side, exiting_slot):
            pw['perm'] = True

    def skill_3766(self, c):
        cleanse(c.u)
        pw_cnt = sum(1 for s in c.p.skills if s.power > 0) + sum(1 for s in c.q.skills if s.power > 0)
        c.heal(60 * pw_cnt)
        c.extend_sustain('immune', 5)
        c.sustain('negative', 5)
        c.u.immune_down = True
        c.sustain('guatian', 5)
        c.field('芬芳', 5, True)

    def skill_3767(self, c):
        if c.status('恐惧') == '免疫':
            foe_sel = c.g.selected[c.j]
            foe_pp = c.q.skills[foe_sel].pp if foe_sel is not None else 0
            c.power += 5 * foe_pp
        if c.g.common_field():
            c.u.change('攻击', 1)
            pos_lv = sum(positive(c.u).values())
            c.u.shield = min(200, 100 + 30 * pos_lv)
            c.l['fangua_shield_watch'] = True
        c.l['fangua_after'] = True
