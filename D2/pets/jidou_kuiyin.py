"""激斗奎因（3167）宠物插件。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, reset


class JidouKuiyinPlugin(PetPlugin):
    name = '激斗奎因'
    default_skills = (3251, 3252, 3253, 3185)
    skill_pool = (3251, 3252, 3253, 1213, 3185)
    self_target_skills = frozenset({3251})
    protected_skills = frozenset({3251})
    repeat_skills = {3252: 2}
    crest = ('#38b55d', '#68d47a', 'M12 10l12 6 12-6v16l-12 12-12-12z')
    skill_tips = {
        '炮弹装载': '每次上场首次用回满本技 PP；净化，回血并 +1 物攻，免疫异常负面召芬芳 5 回合；期间主动用其他变化技回本技 1 PP 且 1 回合受伤 -15%；用机炮类技删本技 1 PP。PP 免删仅限特定效果回复。',
        '精准连击': '连续 3 回合；每回合按双方速度等级差（向上取整，至少 1 段）及对手强化项数打多段固伤（40*项数，上限 120）；首回合恐惧并回炮弹装载 PP；后续除炮弹装载外 PP 减少 >=6 删最近 2 PP 回炮弹装载 1 PP。miss 无效。',
        '炮无虚发': '降敌 1 速回除炮弹装载与本技外其余技能 1 PP；威力前清空炮弹装载 PP 并按清空数叠加增威、多段固伤、强重置、强降物防、波及 150、+2 物攻回全技 2 PP。必中。',
        '洞察打击': '删除对手最近使用技能 5 PP。必中。',
        '朽化': '连续 3 回合；首回合沉睡对手，末回合召芬芳 3 回合；每回合非强制降敌随机 1 项强化 1 级；魔攻高于物攻时按魔攻魔防结算。miss 无效。',
    }

    def on_cast_passive(self, cast):
        if cast.p.awake:
            cast.heal(60)

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem['local']
        pao_slot = next((idx for idx, s in enumerate(pet.skills) if s.sid == 3251), None)
        cur_other_sum = sum(
            v for idx, v in enumerate(game.pp[side][game.battle.teams[side].active])
            if idx != pao_slot
        )
        loc['other_pp_prev_sum'] = loc.get('other_pp_cur_sum', cur_other_sum)
        loc['other_pp_cur_sum'] = cur_other_sum

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if mem.get('local', {}).get('pao_red_until', -1) >= game.turn and n > 0:
            n = n * 85 // 100
        return n, cap

    def on_cast_after(self, cast):
        if cast.follow:
            return
        if remaining_sustain(cast.l, 'paodan', cast.turn) > 0:
            pao_slot = next((idx for idx, s in enumerate(cast.p.skills) if s.sid == 3251), None)
            if pao_slot is not None:
                if cast.s.category == '变化' and cast.key != 3251:
                    cast.restore(1, slots=[pao_slot], allow_protected=True)
                    cast.l['pao_red_until'] = cast.turn + 1
                if cast.s.name in ('种子机枪', 'M125机枪', 'F088重炮', 'M128散弹'):
                    cast.g.change_pp(cast.i, -1, slots=[pao_slot], allow_protected=True)

    def on_attack_params(self, cast):
        if cast.key == 3185:
            atk_st = cast.u.stages.get('攻击', 0)
            ma_st = cast.u.stages.get('魔攻', 0)
            eff_atk = cast.p.attack * (2 + atk_st) // 2 if atk_st >= 0 else cast.p.attack * 2 // (2 - atk_st)
            eff_ma = cast.p.magic * (2 + ma_st) // 2 if ma_st >= 0 else cast.p.magic * 2 // (2 - ma_st)
            if eff_ma > eff_atk:
                return {'force_magic': True}
        return {}

    def skill_3251(self, c):
        if not c.l.get('pao_first_used'):
            c.l['pao_first_used'] = True
            c.restore(c.s.pp, slots=[c.k], allow_protected=True)
        streak = (c.l.get('pao_streak', 0) + 1) if c.l.get('previous_cast') == c.k else 1
        c.l['pao_streak'] = streak
        pct = max(0, 50 - 5 * streak)
        cleanse(c.u)
        c.heal(c.u.maximum * pct // 100)
        c.u.change('攻击', 1)
        c.extend_sustain('immune', 5)
        c.sustain('negative', 5)
        c.u.immune_down = True
        c.sustain('paodan', 5)
        c.field('芬芳', 5, False)

    def skill_3252(self, c):
        foe_items = sum(1 for v in c.v.stages.values() if v != 0)
        amt = min(120, 40 * foe_items)
        if amt > 0:
            segs = max(1, (abs(c.u.stages.get('速度', 0) - c.v.stages.get('速度', 0)) + 1) // 2)
            for _ in range(segs):
                if c.v.hp > 0:
                    c.strike(amt)
        pao_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 3251), None)
        if not c.follow:
            c.status('恐惧')
            if pao_slot is not None:
                foe_items = sum(1 for v in c.v.stages.values() if v != 0)
                if foe_items > 0:
                    c.restore(foe_items, slots=[pao_slot], allow_protected=True)
        else:
            if c.l.get('other_pp_prev_sum', 0) - c.l.get('other_pp_cur_sum', 0) >= 6:
                if c.last is not None:
                    c.delete(2, [c.last])
                if pao_slot is not None:
                    c.restore(1, slots=[pao_slot], allow_protected=True)

    def skill_3253(self, c):
        c.v.change('速度', -1, force=False)
        other_skills = [idx for idx, s in enumerate(c.p.skills) if idx != c.k and s.sid != 3251]
        if other_skills:
            c.restore(1, slots=other_skills)
        pao_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 3251), None)
        cleared = 0
        if pao_slot is not None and c.own[pao_slot] > 0:
            cleared = c.own[pao_slot]
            c.g.change_pp(c.i, -cleared, slots=[pao_slot], allow_protected=True)
        if cleared >= 1:
            c.power += 10 * cleared
            segs = cleared // 2
            amt = min(100, c.v.maximum * 10 // 100)
            for _ in range(segs):
                if c.v.hp > 0:
                    c.strike(amt)
        if cleared >= 2:
            reset(c.v, True)
        if cleared >= 3:
            c.v.change('防御', -1, force=True)
        if cleared >= 4:
            c.splash(150)
        if cleared >= 5:
            c.u.change('攻击', 2)
            c.restore(2)

    def status_badges(self, game, side, slot, mem):
        badges = []
        if remaining_sustain(mem.get('local', {}), 'paodan', game.turn) > 0:
            badges.append('免疫异常')
        return badges
