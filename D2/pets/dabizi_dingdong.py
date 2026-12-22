"""大鼻子叮咚 (pet_id=3400) — 机械/萌，单血脉：守誓者 (125)。"""
from affinity import calculate as calc_aff
from phases import restart_follow
from pets.base import PetPlugin, cleanse, reset


class DabiziDingdongPlugin(PetPlugin):
    name = '大鼻子叮咚'
    crest = ('机械', '萌', '守誓者')
    innate_immunities = frozenset({'睡眠', '迷惑', '束缚', '诅咒'})
    default_skills = (3890, 3891, 3892, 3893)
    self_target_skills = frozenset({3890})

    skill_tips = {
        '梦呓回响': '净化回 50% 血，6 回合免控召乐园：每次任意伤降 60~100 点，先手威力前物攻<1 置 1。',
        '褪色笑颜': '恐惧并删最近 PP，打 50% 基础速度固伤（半血下回 40% 已损）；下回合先手方+1 双攻；获 1 回合必闪，非乐园下次威力先手+2。必中。',
        '嬉戏零落': '按零落增威（狂暴召乐园），降敌物防（敌正双攻>=2 强消正面并再降）；基础速>=敌删本回合 PP 并威伤回血，否则 2 回合双防提升。miss 无效。',
        '空铃守誓': '回其他 1 PP；先手删全 PP、后手增威；下回合敌用不同类型技则+1 物攻并额外发动 1 回合追固伤。必中。',
    }

    def is_immune(self, game, side, pet, mem, status):
        if pet.awake and mem.get('dingdong_berserk'):
            return True
        return False

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        if owner_pet.awake and game.battle.teams[foe_side].members[exiting_slot].hp > 0:
            loc = owner_mem.setdefault('local', {})
            loc['lingluo'] = min(4, loc.get('lingluo', 0) + 1)

    def on_foe_active_cast(self, cast, hit, owner_side):
        pet, mem = cast.g.info(owner_side)
        loc = mem.setdefault('local', {})
        if pet.awake and any(calc_aff(cast.s.element, (t,)).multiplier > 1 for t in pet.types):
            loc['lingluo'] = min(4, loc.get('lingluo', 0) + 1)
        if loc.get('tuishe_atk_turn') == cast.turn and cast.first:
            cast.u.change('攻击', 1)
            cast.u.change('魔攻', 1)
        rec_cat = loc.pop('kongling_rec_cat', None)
        if rec_cat and (cast.s.category == '变化') != (rec_cat == '变化'):
            loc['kongling_trigger'] = True

    def on_stages_changed(self, game, side, pet, mem, old_own, new_own, old_foe, new_foe):
        if pet.awake:
            ac = getattr(game, '_active_cast', None)
            if (
                ac is not None
                and not ac.follow
                and ac.i == 1 - side
                and any(new_foe.get(k, 0) > old_foe.get(k, 0) for k in ('攻击', '魔攻'))
            ):
                loc = mem.setdefault('local', {})
                loc['lingluo'] = min(4, loc.get('lingluo', 0) + 1)

    def on_expelled(self, game, side, slot, pet, mem):
        if pet.awake:
            mem['dingdong_berserk'] = True

    def on_bench_splash(self, game, side, slot, pet, mem, loss):
        if pet.awake:
            mem['dingdong_berserk'] = True

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem.get('local', {})
        if loc.get('mengyi_active', -1) >= game.turn and (main > 0 or fixed > 0):
            foe_pet = game.info(1 - side)[0]
            red = 60 + (20 if mem.get('dingdong_berserk') else 0) + max(0, defender.speed - foe_pet.speed)
            red = min(100, red)
            if main > 0:
                main = max(1, main - red)
            if fixed > 0:
                fixed = max(1, fixed - red)
        return main, fixed, cap

    def on_attack_scale(self, cast):
        if cast.p.awake and cast.m.get('dingdong_berserk'):
            cast.scale = cast.scale * 120 // 100

    def on_defend_params(self, cast):
        params = {}
        if cast.q.awake and cast.n.get('dingdong_berserk') and cast.r.get('lingluo', 0) >= 2:
            params['atk_ignore_positive'] = True
        if cast.r.get('xixi_def_up', -1) >= cast.turn:
            params['def_flat'] = cast.q.speed * 15 // 100
        return params

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.category != '变化' and mem.get('local', {}).get('tuishe_next_prio'):
            return 2
        return 0

    def on_cast_passive(self, c):
        if not getattr(c, 'follow', False) and c.p.awake:
            ll = c.l.get('lingluo', 0)
            if ll > 0:
                c.g.heal(c.i, 15 * ll, source='真实回血')
        if c.s.category != '变化':
            c.l.pop('tuishe_next_prio', None)

    def on_skill(self, c, sid):
        ll = c.l.get('lingluo', 0)
        if c.l.get('mengyi_active', -1) >= c.turn and c.s.category != '变化' and c.first:
            if c.u.stages.get('攻击', 0) < 1:
                c.u.change('攻击', 1 - c.u.stages.get('攻击', 0), force=True)
        if sid == 3890:
            cleanse(c.u)
            c.heal(c.u.maximum * 50 // 100)
            c.extend_sustain('immune', 6)
            c.field('乐园', 6)
            c.sustain('mengyi_active', 6)
        elif sid == 3891:
            c.status('恐惧')
            if c.last is not None:
                c.delete(min(5, c.q.skills[c.last].pp * 20 // 100), slots=[c.last])
            if c.v.hp > 0:
                c.strike(c.p.speed * 50 // 100)
            if c.u.hp * 2 <= c.u.maximum:
                c.heal(min(200, (c.u.maximum - c.u.hp) * 40 // 100))
            c.l['tuishe_atk_turn'] = c.turn + 1
            c.sustain('dodge', 1)
            if c.g.common_field() != '乐园':
                c.l['tuishe_next_prio'] = True
        elif sid == 3892:
            c.power += 10 * ll
            if c.m.get('dingdong_berserk'):
                c.field('乐园', 3)
            foe_atk_sum = max(0, c.v.stages.get('攻击', 0)) + max(0, c.v.stages.get('魔攻', 0))
            if foe_atk_sum >= 2:
                reset(c.v, force=True)
                c.v.change('防御', -2, force=False)
            else:
                c.v.change('防御', -1, force=False)
            if c.p.speed >= c.q.speed:
                foe_sel = c.g.selected[c.j]
                if foe_sel is not None:
                    c.delete(min(5, c.q.skills[foe_sel].pp * 20 // 100), slots=[foe_sel])
            else:
                c.sustain('xixi_def_up', 2)
        elif sid == 3893:
            if c.follow:
                if c.v.hp > 0:
                    c.strike(30 + 30 * ll)
                return
            c.restore(1, exclude=c.k)
            if c.first:
                for idx, s in enumerate(c.q.skills):
                    c.delete(min(5, s.pp * 25 // 100), slots=[idx])
            else:
                c.power += c.p.speed * 30 // 100
            if c.l.pop('kongling_trigger', False):
                c.u.change('攻击', 1)
                restart_follow(c.l, c.k, 1)
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                c.l['kongling_rec_cat'] = c.q.skills[foe_sel].category
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 3892 and c.output > 0 and c.p.speed >= c.q.speed:
            c.heal(min(120, c.output * 30 // 100))

    def status_badges(self, game, side, slot, mem):
        badges = []
        ll = mem.get('local', {}).get('lingluo', 0)
        if ll > 0:
            badges.append(f'零落 {ll}')
        if mem.get('dingdong_berserk'):
            badges.append('狂暴')
        return badges
