"""钢铁加鲁鲁兽 (pet_id=3116) — 机械/冰，单血脉：友情 (50)。"""
from pets.base import PetPlugin, positive, cleanse, reset


class MetalGarurumonPlugin(PetPlugin):
    name = '钢铁加鲁鲁兽'
    crest = ('机械', '冰', '友情')
    default_skills = (3112, 3113, 3115, 3116)
    skill_pool = default_skills + (3114, 3110, 3111)
    self_target_skills = frozenset({3112})

    skill_tips = {
        '钢铁守护': '净化回 60% 血，6 回合免控并召铁壁环境；回合内击败对手获 6 枚导弹与 1 枚加鲁鲁战斧导弹。',
        '加鲁鲁战斧': '按敌已损精力比例增威；耗 2 导弹回 120 血并限制敌威伤上限 5 回合（换下失效）；持有战斧导弹时必中，耗 1 枚使本次威伤翻倍并删最近 4 PP。miss 无效。',
        '慈悲交错冷库': '按 1/2/3 循环耗导弹，仍有导弹再耗 2 枚删全 2 PP 并威力前追固伤；按实耗导弹数增威并将威力伤害等分为对应段数。必中。',
        '鲍尔迪吹息': '令对手 4 回合内主动用技后受 80 固伤（换下失效）；回其他技 1 PP，非强制重置敌正面并-1 物防（未能回复慈悲交错冷库则强制）。必中。',
        '绝对冷冻气': '召冰雹 6 回合并冰冻（免疫追固伤吸等量血且 5 回合降敌固伤 50）；回加鲁鲁战斧 1 PP（失败则 6 回合降敌任意伤 90）。必中。',
        '凯撒锐爪': '威力前+1 双防（上限 3）并对敌全体追（50+30*己正面等级，上限 200）固伤；任意天气下增威（上限 50）。必中。',
        '妖狐火焰': '威力前赋 1 层火焰标记：1 层烧伤（免疫追 30% 威伤固伤）；2 层倒置正面必暴删上回合 2 PP；3 层驱逐并回 200 血清标记。miss 无效。',
    }

    @staticmethod
    def _consume_missiles(mem, amount, *, count_skill=True):
        cur = mem.get('missiles', 0)
        spent = min(cur, amount)
        if spent <= 0:
            return 0
        mem['missiles'] = cur - spent
        if count_skill:
            acc = mem.get('missile_spent_acc', 0) + spent
            gain, rem = divmod(acc, 7)
            mem['missile_spent_acc'] = rem
            if gain > 0:
                mem['axe_missiles'] = min(3, mem.get('axe_missiles', 0) + gain)
        return spent

    def on_enter(self, game, side, old, turn):
        _, mem = game.info(side)
        if not mem.get('garuru_inited'):
            mem['garuru_inited'] = True
            mem['missiles'] = 30
            mem['axe_missiles'] = 1

    def on_round_end_team(self, game, side, old):
        for idx, m in enumerate(game.battle.teams[side].members):
            if idx != game.battle.teams[side].active and m.hp > 0:
                sp = game.spec[side][idx]
                if sp.name == self.name and sp.awake:
                    mem = game.memory[side][idx]
                    mem['missiles'] = min(30, mem.get('missiles', 0) + 3)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        foe_loc = game.info(1 - side)[1]['local']
        for k in ('garuru_power_cap', 'garuru_fixed_down', 'garuru_any_down', 'baoldi_burn_until'):
            foe_loc.pop(k, None)

    def on_status_intercept(self, game, side, pet, mem, status):
        if pet.awake and mem.get('missiles', 0) >= 5:
            self._consume_missiles(mem, 5, count_skill=False)
            return True
        return False

    def on_cast_passive(self, c):
        if not c.p.awake or c.u.hp <= 0:
            return
        ms = c.m.get('missiles', 0)
        ax = c.m.get('axe_missiles', 0)
        if ms > 0:
            c.g.heal(c.i, ms, source='真实回血')
        if ax > 0 and c.u.hp > 0:
            c.g.heal(c.i, ax, source='真实回血')

    def on_cast_before_script(self, cast, hit):
        if not cast.follow:
            cast.l['_foe_alive_before'] = (cast.i != cast.j and cast.v.hp > 0)

    def on_check_certain(self, cast, certain):
        if cast.key == 3113 and cast.m.get('axe_missiles', 0) > 0:
            return True
        return certain

    def on_attack_params(self, cast):
        if cast.key == 3115:
            segs = cast.l.get('cibei_segs', 1)
            if segs > 1:
                return {'split_segments': segs}
        return {}

    def on_attack_scale(self, cast):
        if cast.key == 3113 and cast.l.pop('axe_double_dmg', False):
            cast.scale = cast.scale * 2

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        foe_side = 1 - side
        foe_loc = game.info(foe_side)[1]['local']
        if main > 0:
            wcap = foe_loc.get('garuru_power_cap')
            if wcap and wcap[1] >= game.turn:
                main = min(main, wcap[0])
        if fixed > 0:
            fd = foe_loc.get('garuru_fixed_down')
            if fd and fd[1] >= game.turn:
                fixed = max(0, fixed - fd[0])
        ad = foe_loc.get('garuru_any_down')
        if ad and ad[1] >= game.turn:
            if main > 0:
                main = max(1, main - ad[0])
            elif fixed > 0:
                fixed = max(1, fixed - ad[0])
        return main, fixed, cap

    def on_foe_active_cast(self, cast, hit, owner_side):
        if cast.l.get('baoldi_burn_until', -1) >= cast.turn and cast.u.hp > 0:
            from segments import segment
            segment(cast.g, cast.i, 80, source=owner_side)

    def on_skill(self, c, sid):
        if sid == 3112:
            cleanse(c.u)
            c.heal(c.u.maximum * 60 // 100)
            c.extend_sustain('immune', 6)
            c.sustain('steel_guard', 6)
            c.field('铁壁', 6)
        elif sid == 3113:
            if c.v.maximum > 0:
                c.power = 120 * (c.v.maximum + (c.v.maximum - c.v.hp)) // c.v.maximum
            if self._consume_missiles(c.m, 2) == 2:
                c.heal(120)
                cap_val = max(1, 250 - 5 * c.m.get('missiles', 0))
                c.r['garuru_power_cap'] = [cap_val, c.turn + 4]
            if c.m.get('axe_missiles', 0) > 0:
                c.m['axe_missiles'] -= 1
                c.l['axe_double_dmg'] = True
                if c.last is not None:
                    c.delete(4, slots=[c.last])
        elif sid == 3115:
            step = c.m.get('cibei_cycle', 0)
            need = (step % 3) + 1
            c.m['cibei_cycle'] = step + 1
            spent = self._consume_missiles(c.m, need)
            if spent > 0 and c.m.get('missiles', 0) > 0:
                extra_spent = self._consume_missiles(c.m, 2)
                spent += extra_spent
                c.delete(2)
                if c.v.hp > 0:
                    c.strike(min(120, c.v.hp * 15 // 100))
            c.power += 30 * spent
            c.l['cibei_segs'] = max(1, spent)
        elif sid == 3116:
            c.r['baoldi_burn_until'] = c.turn + 3
            changes = c.restore(1, exclude=c.k) or {}
            cibei_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 3115), None)
            force = cibei_slot is None or changes.get(cibei_slot, 0) <= 0
            reset(c.v, force=force)
            c.v.change('防御', -1, force=force)
        elif sid == 3114:
            c.field('冰雹', 6)
            res = c.g.apply_status(c.j, '冰冻', source=c.i)
            c.log('冰冻', result=res)
            if res == '免疫' and c.v.hp > 0:
                dmg = min(200, c.v.maximum * 20 // 100)
                c.strike(dmg)
                c.heal(dmg)
                axe_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 3113), None)
                restored = (c.restore(1, slots=[axe_slot]) or {}).get(axe_slot, 0) if axe_slot is not None else 0
                if restored <= 0:
                    c.r.pop('garuru_fixed_down', None)
                    c.r['garuru_any_down'] = [90, c.turn + 5]
                else:
                    c.r['garuru_fixed_down'] = [50, c.turn + 4]
            else:
                axe_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 3113), None)
                if axe_slot is not None:
                    c.restore(1, slots=[axe_slot])
        elif sid == 3110:
            for st in ('防御', '魔防'):
                if c.u.stages.get(st, 0) < 3:
                    c.u.change(st, 1)
            pos_sum = sum(positive(c.u).values())
            dmg = min(200, 50 + 30 * pos_sum)
            if c.v.hp > 0:
                c.strike(dmg)
            c.splash(dmg)
            from rules28 import WEATHER, ENV
            cf = c.g.common_field()
            if cf in WEATHER or cf in ENV:
                c.power += min(50, 25 * pos_sum)
        elif sid == 3111:
            fm = c.r.get('flame_mark', 0) + 1
            c.r['flame_mark'] = fm
            if fm == 1:
                res = c.g.apply_status(c.j, '烧伤', source=c.i)
                c.log('烧伤', result=res)
                if res == '免疫':
                    c.l['flame_1_after'] = True
            elif fm == 2:
                for k, v in list(c.v.stages.items()):
                    if v > 0:
                        c.v.change(k, -2 * v, force=False)
                c.out['force_crit'] = True
                prev = c.r.get('previous_cast')
                if prev is not None:
                    c.delete(2, slots=[prev])
            elif fm >= 3:
                c.l['flame_3_after'] = True

    def on_post_follow_clear(self, c):
        if not c.follow and c.l.pop('_foe_alive_before', False) and c.v.hp <= 0:
            if c.l.get('steel_guard', -1) >= c.turn:
                c.m['missiles'] = min(30, c.m.get('missiles', 0) + 6)
                c.m['axe_missiles'] = min(3, c.m.get('axe_missiles', 0) + 1)

    def on_cast_after(self, c):
        if c.key == 3111:
            if c.l.pop('flame_1_after', False) and c.output > 0 and c.v.hp > 0:
                c.strike(c.output * 30 // 100)
            if c.l.pop('flame_3_after', False):
                if c.v.hp > 0 and c.j != c.i:
                    c.log('驱逐', **c.b.expel(c.i, c.j))
                c.heal(200)
                c.r['flame_mark'] = 0

    def status_badges(self, game, side, slot, mem):
        badges = []
        if mem.get('missiles', 0) > 0:
            badges.append(f"导弹 {mem['missiles']}")
        if mem.get('axe_missiles', 0) > 0:
            badges.append(f"战斧 {mem['axe_missiles']}")
        return badges

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        fm = game.memory[foe_side][foe_slot].get('local', {}).get('flame_mark', 0)
        return [f'火焰标记 {fm}'] if fm > 0 else []
