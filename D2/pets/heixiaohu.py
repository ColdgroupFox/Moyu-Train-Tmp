"""黑小虎（3261）宠物插件。"""
from phases import remaining_sustain, restart_follow
from pets.base import PetPlugin, cleanse, positive


class HeixiaohuPlugin(PetPlugin):
    name = '黑小虎'
    default_skills = (3485, 3486, 3487, 3488)
    skill_pool = (3485, 3486, 3487, 3488)
    repeat_skills = {3487: 3}
    crest = ('#59427a', '#9a4fd4', 'M24 6l12 10-4 18-8 8-8-8-4-18z')
    skill_tips = {
        '吸星大法': '威力前净化、回 40% 血、追 20% 敌当前血固伤（上限 150）并刷新等额盾；免疫异常负面召血月 5 回合，期间主动威力技击杀获 2 功力回血回全技 1 PP；回血 +2%*功力%，受威力降敌威。必中。',
        '天魔乱舞': '恐惧，召血月获 1 功力（失败再 +1）；删敌最近 3 PP，血不低于敌 +1 物攻；敌连用同技多删 1 PP、自伤 15% 血并额外 1 回合。必中。',
        '黑虎掏心': '连续 4 回合；每回合 +1 功力打 40+5*功力固伤并回等额血；首回合自伤 20% 血回威力技 1 PP 记敌槽位，后续敌未换槽 +1 功力否则删最近 1 PP。必中。',
        '黑心煞掌': '功力 >=10 必中，miss 仅 +1 功力。增威并剧毒、删全技 1 PP、追固伤；>=6 召瘴气 6 回合，>=10 强倒置敌正面双方自伤，=12 必暴多删 PP 回全技 1 PP；结算后消耗功力。',
    }

    def _add_gongli(self, mem, cnt):
        mem['gongli'] = min(12, mem.get('gongli', 0) + cnt)

    def _self_hurt(self, c, amt):
        from segments import segment
        res = segment(c.g, c.i, amt, source=c.i, enemy_skill=False)
        loss = res.get('hp_loss', 0)
        if c.p.awake and loss > 0:
            c.l['shixue_next_pow'] = min(100, loss * 30 // 100)
        return loss

    def on_segment_post(self, game, side, defender, mem, result):
        if defender.awake and result.get('fixed_loss', 0) > 100:
            game.battle.teams[side].front.change('攻击', 1)

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if target_side == owner_side and remaining_sustain(mem.get('local', {}), 'xixing', game.turn) > 0:
            return 2 * mem.get('gongli', 0), 0, False
        return 0, 0, False

    def on_defend_power(self, cast, hit_power):
        if remaining_sustain(cast.r, 'xixing', cast.turn) > 0:
            gl = cast.g.info(cast.j)[1].get('gongli', 0)
            hit_power = max(1, hit_power - (20 + 5 * gl))
        return hit_power

    def on_check_certain(self, cast, certain):
        if cast.key == 3488 and cast.m.get('gongli', 0) >= 10:
            return True
        return certain

    def on_cast_before_script(self, cast, hit):
        if not hit or cast.follow:
            return
        if cast.p.awake and cast.s.power > 0:
            bonus = cast.l.pop('shixue_next_pow', 0)
            if bonus > 0:
                cast.power += bonus

    def on_cast_passive(self, cast):
        if cast.p.awake and not cast.s.magic and cast.s.power > 0 and cast.output > 0:
            if cast.u.stages.get('攻击', 0) > 1:
                cast.u.change('攻击', -1, force=False)

    def skill_3485(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 40 // 100)
        amt = min(150, c.v.hp * 20 // 100)
        if amt > 0:
            c.strike(amt)
            c.u.shield = amt
        c.extend_sustain('immune', 5)
        c.sustain('negative', 5)
        c.u.immune_down = True
        c.sustain('xixing', 5)
        c.field('血月', 5, True)

    def skill_3486(self, c):
        if c.follow:
            c.l['tianmo_extra_after'] = True
            return
        c.status('恐惧')
        ok = c.field('血月', 5, True)
        self._add_gongli(c.m, 1 if ok else 2)
        foe_sel = c.g.selected[c.j]
        same_type = False
        if foe_sel is not None:
            prev_foe_sel = c.r.get('previous_selected')
            if prev_foe_sel is not None:
                same_type = (c.q.skills[foe_sel].category == '变化') == (c.q.skills[prev_foe_sel].category == '变化')
            c.delete(4 if same_type else 3, [foe_sel])
        if c.u.hp >= c.v.hp:
            c.u.change('攻击', 1)
        if same_type:
            self._self_hurt(c, c.u.maximum * 15 // 100)
            restart_follow(c.l, c.k, 1)

    def skill_3487(self, c):
        self._add_gongli(c.m, 1)
        amt = 40 + 5 * c.m.get('gongli', 0)
        c.strike(amt)
        c.heal(amt)
        if not c.follow:
            self._self_hurt(c, c.u.maximum * 20 // 100)
            pw_slots = [idx for idx, s in enumerate(c.p.skills) if s.power > 0]
            if pw_slots:
                c.restore(1, slots=pw_slots)
            c.l['taoxin_foe_slot'] = c.d.active
        else:
            if c.d.active == c.l.get('taoxin_foe_slot'):
                self._add_gongli(c.m, 1)
            elif c.last is not None:
                c.delete(1, [c.last])

    def skill_3488(self, c):
        gl = c.m.get('gongli', 0)
        c.power += min(130, 15 * gl)
        c.status('剧毒')
        c.delete(2 if gl == 12 else 1)
        c.strike(30 + 10 * gl)
        if gl >= 6:
            c.field('瘴气', 6, False)
        if gl >= 10:
            for k, v in list(positive(c.v).items()):
                c.v.change(k, mode='invert', force=True)
            c.strike(min(150, c.v.maximum * 15 // 100))
            self._self_hurt(c, min(150, c.u.maximum * 15 // 100))
        if gl == 12:
            c.force_crit = True
            c.restore(1)
            c.m['gongli'] = 0
        else:
            c.m['gongli'] = gl - (gl + 1) // 2

    def on_cast_miss(self, cast):
        if cast.key == 3488:
            self._add_gongli(cast.m, 1)

    def on_cast_after(self, cast):
        if (
            not cast.follow
            and cast.s.power > 0
            and cast.v.hp <= 0
            and remaining_sustain(cast.l, 'xixing', cast.turn) > 0
        ):
            cast.g.info(cast.i)[1]['gongli'] = min(12, cast.m.get('gongli', 0) + 2)
            cast.heal(min(200, cast.u.maximum * 30 // 100))
            cast.restore(1)
        if cast.l.pop('tianmo_extra_after', False) and cast.m.get('gongli', 0) >= 10:
            self._add_gongli(cast.m, 1)
            cast.u.change('防御', 1)
            cast.v.change('防御', 1)

    def status_badges(self, game, side, slot, mem):
        badges = []
        gl = mem.get('gongli', 0)
        if gl:
            badges.append(f'功力 {gl}')
        if remaining_sustain(mem.get('local', {}), 'xixing', game.turn) > 0:
            badges.append('免疫异常')
        return badges
