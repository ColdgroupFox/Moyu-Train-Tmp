"""岩鳞蜥蜴侠（3299）宠物插件。"""
from phases import remaining_sustain, restart_follow
from pets.base import PetPlugin, cleanse, positive, reset, is_negative_immune


class YanlinXiyiPlugin(PetPlugin):
    name = '岩鳞蜥蜴侠'
    default_skills = (3647, 3648, 3649, 1916)
    skill_pool = (3647, 3648, 3649, 1916, 2475, 3297, 185)
    independent_skills = {2475: ('效果',)}
    self_target_skills = frozenset({185})
    repeat_skills = {3648: 2}
    crest = ('#9c8b70', '#5c4e3a', 'M24 6l12 8-4 18-8 8-8-8-4-18z')
    skill_tips = {
        '狩猎本能': '净化，物攻 >=2 强降半数；威伤随敌已损精力提升（上限 120）；回血 250~350 并回场下；免疫异常 6 回合受威伤 -25%；觉醒记受击总伤且每回合首受击 -1 速、变化技清盾；未觉醒记威伤且免负面、陨石下变化固伤 +20%。必中。',
        '穿林箭': '连续 3 回合，物理技视敌物防 -20%；每回合追 15% 敌最大+10*强化项数固伤并回等额血；首回合召陨石中毒删 PP 并免疫反弹后手固伤；后续 PP 减少 >=4 回主动技 1 PP 并波及 90；末回合清负面或 +1 双防。必中。',
        '射石饮羽': '陨石必中。回他技 1 PP，+1 物攻追固伤回血；依敌恐惧/负面抗性删 PP/降双攻/获 1 回合必闪；依敌先手值删 PP 或 +1 物攻降敌回复 80%；联动狩猎记录值。',
        '因势而动': '清除场上天气环境，成功 +1 物攻；清天气删全技 2 PP，清环境威力后追 20% 剩余精力固伤。必中。',
        '搏虻之势': '无负面降 1 速（miss 仍生效）；先手波及 10% 基础物攻；后手追固伤（上限 150）删全技 1 PP。',
        '予夺生杀': '恐惧并按回合数增威；低血斩杀 999 回全技 1 PP 并删最靠前阵亡队友全 PP 永久增强；否则追固伤回血。',
        '神秘力量': '免疫异常与负面 4 回合，回合内造成的威力伤害提升 50%。',
    }

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if defender.awake and fixed > 0:
            fixed = fixed * 50 // 100
        if (
            not getattr(game, '_in_chuanlin_reflect', False)
            and remaining_sustain(mem['local'], 'chuanlin_reflect', game.turn) > 0
            and fixed > 0
            and getattr(game, 'first', None) == side
            and getattr(game, '_segment_enemy', False)
        ):
            ref = fixed
            fixed = 0
            game._in_chuanlin_reflect = True
            try:
                from segments import segment
                segment(game, 1 - side, ref, source=side, enemy_skill=False)
            finally:
                game._in_chuanlin_reflect = False
        return main, fixed, cap

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if remaining_sustain(loc, 'shoulie', game.turn) > 0 and getattr(game, '_segment_power', False) and n > 0:
            n = n * 75 // 100
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.get('local', {})
        ref = loc.pop('chuanlin_reflect_amt', 0)
        if ref > 0:
            from segments import segment
            segment(game, 1 - side, ref, source=side, enemy_skill=False)
        if remaining_sustain(loc, 'shoulie', game.turn) > 0 and defender.awake:
            if result.get('output', 0) > 0 or result.get('shield_before', 0) > result.get('shield', 0):
                if loc.get('shoulie_spd_turn') != game.turn:
                    loc['shoulie_spd_turn'] = game.turn
                    game.battle.teams[side].front.change('速度', -1)
                loc['shoulie_turn_hurt'] = loc.get('shoulie_turn_hurt', 0) + result.get('output', 0)

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem['local']
        cur_sum = sum(game.pp[side][game.battle.teams[side].active])
        loc['pp_prev_sum'] = loc.get('pp_cur_sum', cur_sum)
        loc['pp_cur_sum'] = cur_sum
        loc.pop('shoulie_turn_hurt', None)

    def on_round_end_team(self, game, side, old):
        pet, mem = game.info(side)
        loc = mem.get('local', {})
        if loc.pop('shoulie_record_turn', False) and pet.awake:
            val = loc.get('shoulie_turn_hurt', 0)
            mem['shoulie_rec'] = min(120, val)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'shoulie':
            mem['shoulie_rec'] = 0

    def on_attack_params(self, cast):
        if remaining_sustain(cast.l, 'chuanlin', cast.turn) > 0 and not cast.s.magic and cast.s.power > 0:
            return {'foe_def_pct': 80}
        return {}

    def on_attack_scale(self, cast):
        if remaining_sustain(cast.l, 'shenmi', cast.turn) > 0 and cast.s.power > 0:
            cast.scale = cast.scale * 150 // 100

    def on_fixed_scale(self, game, source, target, pet, mem, amount):
        if (
            not pet.awake
            and mem.get('local', {}).get('shoulie_unawake_used')
            and game.common_field() == '陨石'
            and source != target
        ):
            cast = getattr(game, '_active_cast', None)
            if cast is not None and not cast.follow and cast.s.category == '变化':
                return amount * 120 // 100
        return amount

    def on_check_certain(self, cast, certain):
        if cast.key == 3649 and cast.g.common_field() == '陨石':
            return True
        return certain

    def on_cast_before_script(self, cast, hit):
        if not hit:
            return
        if not cast.follow and cast.m.get('shoulie_awake_used') and cast.s.category == '变化':
            cast.v.shield = 0

    def skill_3647(self, c):
        cleanse(c.u)
        atk_lv = c.u.stages.get('攻击', 0)
        drop = 0
        if atk_lv >= 2:
            drop = atk_lv // 2
            c.u.change('攻击', -drop, force=True)
        new_p = min(120, 80 * (c.v.maximum + (c.v.maximum - c.v.hp)) // max(1, c.v.maximum))
        c.power += max(0, new_p - 80)
        c.l['shoulie_after'] = True
        c.l['shoulie_drop'] = drop
        c.extend_sustain('immune', 6)
        c.sustain('shoulie', 6)
        if c.p.awake:
            c.m['shoulie_awake_used'] = True
            c.l['shoulie_record_turn'] = True
        else:
            c.l['shoulie_unawake_used'] = True
            c.sustain('negative', 6)
            c.u.immune_down = True

    def skill_3648(self, c):
        c.sustain('chuanlin', 3)
        items = sum(1 for v in c.u.stages.values() if v != 0)
        amt = min(150, c.v.maximum * 15 // 100 + 10 * items)
        c.strike(amt)
        c.heal(amt)
        if not c.follow:
            c.field('陨石', 3, True)
            c.status('中毒')
            neg_lv = sum(-v for v in c.u.stages.values() if v < 0)
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                c.delete(min(5, 2 + neg_lv), [foe_sel])
            c.sustain('chuanlin_reflect', 1)
        else:
            if c.l.get('pp_prev_sum', sum(c.own)) - sum(c.own) >= 4:
                act_slot = c.g.selected[c.i]
                if act_slot is not None:
                    c.restore(1, slots=[act_slot])
                c.splash(90)
            if c.k not in c.l.get('follow', ()):
                neg_lv = sum(-v for v in c.u.stages.values() if v < 0)
                if neg_lv > 0:
                    c.u.cleanse_down(force=True)
                else:
                    c.u.change('防御', 1)
                    c.u.change('魔防', 1)

    def skill_3649(self, c):
        c.restore(1, exclude=c.k)
        c.u.change('攻击', 1)
        atk_st = c.u.stages.get('攻击', 0)
        atk_val = c.p.attack * (2 + atk_st) // 2 if atk_st >= 0 else c.p.attack * 2 // (2 - atk_st)
        dmg = atk_val * 18 // 100 + c.g.rng.randint(10, 25)
        c.strike(dmg)
        neg_lv = sum(-v for v in c.u.stages.values() if v < 0)
        heal_pct = min(60, 30 + 10 * neg_lv)
        c.heal(dmg * heal_pct // 100)
        imm_fear = c.g.immune(c.j, '恐惧')
        imm_neg = is_negative_immune(c.v, c.r, c.turn)
        if imm_fear:
            c.delete(1)
        if imm_neg:
            drop_lv = max(1, neg_lv)
            c.v.change('攻击', -drop_lv, force=True)
            c.v.change('魔攻', -drop_lv, force=True)
        if imm_fear and imm_neg:
            c.sustain('dodge', 1)
        foe_sel = c.g.selected[c.j]
        if foe_sel is not None:
            foe_prio = c.q.skills[foe_sel].priority
            if foe_prio >= 9:
                c.delete(2 if foe_prio >= 11 else 1, [foe_sel])
            else:
                c.u.change('攻击', 1)
                c.v.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 80, 1 if c.first else 2)
        rec = c.m.get('shoulie_rec', 0)
        if rec > 0:
            c.strike(rec)
            c.u.shield = rec

    def skill_1916(self, c):
        w = c.g.fields.weather.active
        e = c.g.fields.environment.active
        from extensions214 import clear_board
        if w or e:
            clear_board(c.g, '无条件')
            c.u.change('攻击', 1)
            if w:
                c.delete(2)
            if e:
                c.l['yinshi_env_after'] = True

    def skill_2475(self, c):
        if not any(v < 0 for v in c.u.stages.values()):
            c.u.change('速度', -1, force=False)
        if not c.out['check']['hit']:
            return
        if c.first:
            c.splash(c.p.attack * 10 // 100)
        else:
            from rules215 import speed
            diff = abs(speed(c.u, c.p) - speed(c.v, c.q))
            c.strike(min(150, 40 + diff * 40 // 100))
            c.delete(1)

    def skill_3297(self, c):
        c.status('恐惧')
        c.power += 2 * c.turn
        dead_cnt = sum(1 for m in c.a.members if m.hp <= 0)
        thresh = min(300, 150 + 50 * dead_cnt)
        if c.v.hp <= thresh:
            c.strike(999)
            c.restore(1)
            for idx, m in enumerate(c.a.members):
                if m.hp <= 0 and sum(c.g.pp[c.i][idx]) > 0:
                    for s_idx in range(len(c.g.pp[c.i][idx])):
                        c.g.pp[c.i][idx][s_idx] = 0
                    c.m['yuduo_enhanced'] = c.m.get('yuduo_enhanced', 0) + 1
                    break
        else:
            amt = min(200, 120 + c.u.shield)
            c.strike(amt)
            c.heal(amt)
        if c.m.get('yuduo_enhanced', 0) > 0:
            if c.last is not None:
                c.delete(1 + c.m['yuduo_enhanced'], [c.last])
            reset(c.v, True)

    def skill_185(self, c):
        c.extend_sustain('immune', 4)
        c.sustain('negative', 4)
        c.u.immune_down = True
        c.sustain('shenmi', 4)

    def on_cast_after(self, cast):
        if cast.l.pop('shoulie_after', False):
            heal_amt = max(250, min(350, 420 - cast.output))
            cast.heal(heal_amt)
            drop = cast.l.pop('shoulie_drop', 0)
            if drop > 0:
                for idx in cast.a.bench():
                    cast.a.members[idx].heal(80 * drop)
            if not cast.p.awake:
                cast.m['shoulie_rec'] = min(144, cast.output)
        if cast.l.pop('yinshi_env_after', False) and cast.v.hp > 0:
            cast.strike(cast.v.hp * 20 // 100)

    def status_badges(self, game, side, slot, mem):
        badges = []
        rec = mem.get('shoulie_rec', 0)
        if rec:
            badges.append(f'狩猎记录 {rec}')
        if mem.get('yuduo_enhanced', 0):
            badges.append('予夺增强')
        if remaining_sustain(mem.get('local', {}), 'shoulie', game.turn) > 0:
            badges.append('免疫异常')
        return badges
