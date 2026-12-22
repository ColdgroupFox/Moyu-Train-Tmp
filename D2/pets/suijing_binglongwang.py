"""碎镜冰龙王（3447）宠物插件（冰系，血脉：霜契）。"""
from dataclasses import replace
from fractions import Fraction
import math
import affinity
import mechanics
import rules215 as fx
from extensions214 import adjust_board
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, positive, reset_all
from pets.common_skills import SUPPLEMENTAL_META


class SuijingBinglongwangPlugin(PetPlugin):
    name = '碎镜冰龙王'
    talent_override = ('霜契', 9901)
    default_skills = (90050, 90052, 90053, 90054)
    skill_pool = (90050, 90051, 90052, 90053, 90054, 90055, 90056, 90057, 90058, 90059, 90060)
    supplemental_skills = frozenset(skill_pool)
    extra_skill_meta = SUPPLEMENTAL_META
    self_target_skills = frozenset({90050})
    repeat_skills = {90052: 2}
    crest = ('#4fc3f7', '#01579b', 'M24 3l12 11-4 23H16L12 14z')
    skill_tips = {
        '冰霜映魄': '净化回 50% 血，6 回合免异常召冰雹，固伤-70、降克制威并限制敌强化在 ±2 级内；携带时首格回他技 1 PP、获正强叠霜契、使用威力技按每层霜契回 10 精力、非天气额外叠 2 霜契。',
        '碎琼乱玉': '冰冻净化追固伤；获[冰霜]保下次登场不消霜契；记敌威力技下次追冰系魔固伤；霜契>=6 为空 PP 冰系队友回全技 1 PP；血<=200 获 2 霜契回他技 1 PP。必中。',
        '裂镜封川': '连续 3 回合删全技 PP（先手+1/后手减环境 3 回合）；非冰雹首回合依魔攻增威，后续回合造公式固伤，末回合下威技先手+1、+1 魔攻并重置冰系队友强化叠魔攻。必中。',
        '断岳凝天': '依霜契增威；敌不免疫冰冻/被抵抗各+2 霜契；非裂镜回合删本技 3 PP 并令其后续 3 次 miss；强降敌>1 级正面至 1 级叠霜契；>=6 追固伤，>12 消超额删本回合技与回己方首格各 1 PP。必中。',
        '衔溟缀凇': '有 3 名冰系队友必中。非强降 1 魔防（失败+1 魔攻）；先手回他技 1 PP；下次裂镜封川额外+1 霜契；非裂镜回合删全 1；按存活冰系队友造无属性固伤或全阵亡+2 霜契。',
    }

    @staticmethod
    def _add_shuangqi(mem, delta):
        mem['shuangqi'] = min(15, max(0, mem.get('shuangqi', 0) + delta))

    @staticmethod
    def _ice_allies(game, side, self_slot):
        return sum(
            1 for idx, pt in enumerate(game.spec[side])
            if idx != self_slot and '冰' in pt.types
        )

    @staticmethod
    def _eff_magic(pet, front, loc):
        return int(mechanics.boosted(pet.magic + loc.get('shuangqi_ma_flat', 0), front.stages.get('魔攻', 0)))

    @staticmethod
    def _has_yingpo(pet):
        return any(s.sid == 90050 for s in pet.skills)

    @staticmethod
    def _apply_foe_stage_cap(game, side, loc):
        foe_front = game.battle.teams[1 - side].front
        if loc.get('bingshuang_yingpo', -1) >= game.turn:
            # 283 楼将此项列为防控期效果，不要求登场霜契层数。
            cap = 2
            foe_front.defence['stage_abs_cap'] = cap
            for k, v in list(foe_front.stages.items()):
                if abs(v) > cap:
                    target = cap if v > 0 else -cap
                    foe_front.change(k, target - v, force=False)
            return
        foe_front.defence.pop('stage_abs_cap', None)

    def on_ally_active_cast(self, cast, ally_slot, ally_mem):
        if ally_slot == cast.a.active or cast.g.battle.teams[cast.i].members[ally_slot].hp <= 0:
            return
        ally_pet = cast.g.spec[cast.i][ally_slot]
        if not ally_pet.awake:
            return
        if '冰' in cast.p.types and not cast.follow and cast.s.power > 0 and cast.s.element == '冰':
            gain = math.ceil(self._ice_allies(cast.g, cast.i, ally_slot) * 0.5)
            if gain > 0:
                self._add_shuangqi(ally_mem, gain)

    def on_enter(self, game, side, old, turn):
        pet, mem = game.info(side)
        if not pet.awake:
            return
        if old is None and not mem.get('shuangqi_first_entered'):
            mem['shuangqi_first_entered'] = True
            self._add_shuangqi(mem, 6)
        cur = mem.get('shuangqi', 0)
        loc = mem.setdefault('local', {})
        loc['shuangqi_enter'] = cur
        front = game.battle.teams[side].front
        if cur >= 1:
            front.give_shield(min(180, 15 * cur))
            loc['shuangqi_def_flat'] = min(320, 80 + 20 * cur)
        if cur >= 6:
            front.defence['self_expel_immune'] = True
            loc['shuangqi_ma_flat'] = min(320, 80 + 20 * cur)
        if cur >= 12:
            loc['shuangqi_heal20'] = True
            loc['shuangqi_follow_ice'] = True
        if mem.get('bingshuang', 0) > 0:
            mem['bingshuang'] -= 1
        else:
            mem['shuangqi'] = max(0, cur - 12)
        loc['_pos_snap'] = {k: max(0, v) for k, v in front.stages.items()}

    def _sync_pos_gain(self, game, side, pet, mem):
        if not self._has_yingpo(pet):
            return
        front = game.battle.teams[side].front
        loc = mem.setdefault('local', {})
        cur = {k: max(0, v) for k, v in front.stages.items()}
        snap = loc.get('_pos_snap')
        if snap is None:
            loc['_pos_snap'] = cur
            return
        gained = sum(max(0, cur.get(k, 0) - snap.get(k, 0)) for k in cur)
        if gained > 0:
            self._add_shuangqi(mem, gained)
        loc['_pos_snap'] = cur

    def on_foe_enter(self, game, owner_side, foe_side, entering_slot, owner_pet, owner_mem):
        self._apply_foe_stage_cap(game, owner_side, owner_mem.get('local', {}))

    def on_exit(self, game, side, exiting_slot, pet, mem):
        game.battle.teams[side].members[exiting_slot].defence.pop('self_expel_immune', None)
        game.battle.teams[1 - side].front.defence.pop('stage_abs_cap', None)

    def on_ko(self, game, side, slot, pet, mem, emit):
        game.battle.teams[1 - side].front.defence.pop('stage_abs_cap', None)

    def on_round_prepare(self, game, side, pet, mem):
        self._apply_foe_stage_cap(game, side, mem.get('local', {}))

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        game.battle.teams[foe_side].members[exiting_slot].defence.pop('stage_abs_cap', None)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'bingshuang_yingpo':
            game.battle.teams[1 - side].front.defence.pop('stage_abs_cap', None)

    def on_attack_params(self, cast):
        ma = cast.l.get('shuangqi_ma_flat', 0)
        return {'atk_flat': ma} if ma > 0 else {}

    def on_defend_params(self, cast):
        res = {}
        df = cast.r.get('shuangqi_def_flat', 0)
        if df > 0:
            res['def_flat'] = df
        if cast.follow and cast.r.get('shuangqi_follow_ice'):
            res['skill_element'] = '冰'
        return res

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side == target_side and mem.get('local', {}).get('shuangqi_heal20'):
            return 20, 0, False
        return 0, 0, False

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if fixed > 0 and mem.get('local', {}).get('bingshuang_yingpo', -1) >= game.turn:
            fixed = max(0, fixed - 70)
        return main, fixed, cap

    def on_defend_power(self, cast, hit_power):
        if hit_power > 0 and cast.r.get('bingshuang_yingpo', -1) >= cast.turn:
            if affinity.calculate(cast.s.element, cast.v.types).multiplier > 1:
                red = min(40, 10 * self._ice_allies(cast.g, cast.j, cast.d.active))
                if red > 0:
                    return max(1, hit_power - red)
        return hit_power

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.s.power > 0:
            cast.l.pop('liejing_next_prio', None)
            if self._has_yingpo(cast.p) and not cast.g.fields.weather.active:
                self._add_shuangqi(cast.m, 2)

    def on_post_follow_clear(self, cast):
        # 冰霜映魄的两项被动在主动招式结算后生效，反弹导致的删 PP 先发生。
        if cast.follow or not cast.u.hp or not self._has_yingpo(cast.p):
            return
        if cast.k == 0:
            cast.restore(1, exclude=cast.k)
        if cast.s.power > 0:
            amt = 10 * cast.m.get('shuangqi', 0)
            if amt:
                cast.heal(amt)

    def on_stages_changed(self, game, side, pet, mem, old_own, new_own, old_foe, new_foe):
        self._sync_pos_gain(game, side, pet, mem)

    def priority_bonus(self, game, side, pet, mem, skill):
        if mem.get('local', {}).get('liejing_next_prio') and skill.power > 0:
            return 1
        return 0

    def on_foe_active_cast(self, cast, hit, owner_side):
        owner_mem = cast.g.info(owner_side)[1]
        if owner_mem.get('local', {}).get('suiqiong_watch_turn') == cast.turn and not cast.follow and cast.s.power > 0:
            owner_mem['suiqiong_rec_power'] = cast.s.power

    def on_check_certain(self, cast, certain):
        if cast.key == 90054 and self._ice_allies(cast.g, cast.i, cast.a.active) >= 3:
            return True
        return certain

    def status_badges(self, game, side, slot, mem):
        badges = []
        sq = mem.get('shuangqi', 0)
        if sq:
            badges.append(f'霜契 {sq}')
        if mem.get('bingshuang', 0) > 0:
            badges.append('冰霜')
        return badges

    def on_cast_after(self, cast):
        if cast.l.pop('duanyue_after', False):
            rel = Fraction(cast.out.get('relation', '1'))
            if rel < 1:
                self._add_shuangqi(cast.m, 2)
            if cast.v.hp > 0:
                dropped = 0
                for k, v in list(cast.v.stages.items()):
                    if v > 1:
                        row = cast.v.change(k, 1 - v, force=True)
                        dropped += max(0, row['old'] - row['new'])
                if dropped > 0:
                    self._add_shuangqi(cast.m, dropped)
            sq = cast.m.get('shuangqi', 0)
            if sq >= 6 and cast.v.hp > 0:
                cast.strike(min(150, 30 + 10 * sq))
            if sq > 12:
                cast.m['shuangqi'] = 12
                foe_sel = cast.g.selected[cast.j]
                if foe_sel is not None:
                    cast.delete(1, [foe_sel])
                cast.restore(1, slots=[0])

    def skill_90050(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 6)
        c.field('冰雹', 6, True)
        c.sustain('bingshuang_yingpo', 6)
        self._apply_foe_stage_cap(c.g, c.i, c.l)

    def skill_90051(self, c):
        c.status('冰冻')
        before_t = len(c.u.ticks)
        before_neg = sum(-v for v in c.u.stages.values() if v < 0)
        cleanse(c.u)
        cleaned_sum = max(0, before_t - len(c.u.ticks)) + max(0, before_neg - sum(-v for v in c.u.stages.values() if v < 0))
        c.strike(min(300, (c.u.maximum - c.u.hp) * 50 // 100 + 80 * cleaned_sum))

        if c.m.get('bingshuang', 0) > 0:
            self._add_shuangqi(c.m, 1)
        c.m['bingshuang'] = 1

        rec_p = c.m.pop('suiqiong_rec_power', 0)
        if rec_p > 0 and c.v.hp > 0:
            ma = self._eff_magic(c.p, c.u, c.l)
            md = max(1, int(fx.ability(c.v, c.q, '魔防')))
            tmp_s = replace(c.s, element='冰', magic=True, fixed_formula=False)
            rel = str(fx.skill_affinity(c.u, c.v, tmp_s, c.g.common_field(), commit=False).multiplier)
            dmg = mechanics.damage(100, rec_p, ma, md, relation=rel, roll=c.g.rng.randint(80, 100))['result']
            if dmg > 0:
                c.strike(dmg)

        c.l['suiqiong_watch_turn'] = c.turn
        if not c.first and c.i != c.j and c.r.get('cast') is not None and c.g.selected[c.j] is not None:
            foe_sk = c.q.skills[c.g.selected[c.j]]
            if foe_sk.power > 0:
                c.m['suiqiong_rec_power'] = foe_sk.power

        ice_empty = [
            idx for idx in c.a.bench()
            if c.a.members[idx].hp > 0 and '冰' in c.g.spec[c.i][idx].types and any(pp <= 0 for pp in c.g.pp[c.i][idx])
        ]
        if c.m.get('shuangqi', 0) >= 6 and ice_empty:
            c.restore(1)
            c.u.change('魔攻', 1)
            self._sync_pos_gain(c.g, c.i, c.p, c.m)
            for idx in ice_empty:
                if c.m.get('shuangqi', 0) < 4:
                    break
                c.m['shuangqi'] -= 4
                c.g.change_pp(c.i, 1, member=idx)

        if c.u.hp <= 200:
            self._add_shuangqi(c.m, 2)
            c.restore(1, exclude=c.k)

    def skill_90052(self, c):
        if c.l.pop('xianming_bonus_sq', False):
            self._add_shuangqi(c.m, 1)
        c.delete(2 if c.first else 1)
        if not c.first and c.g.fields.environment.active:
            adjust_board(c.g, '环境', -3)
        ma = self._eff_magic(c.p, c.u, c.l)
        if not c.follow:
            if c.g.fields.weather.active != '冰雹':
                c.power += min(100, ma * 5 // 100)
        else:
            c.power = 0
            c.strike(min(200, c.v.maximum * 10 // 100 + ma * 5 // 100))
            if c.k not in c.l.get('follow', ()):
                c.l['liejing_next_prio'] = True
                c.u.change('魔攻', 1)
                reset_items = 0
                for idx in c.a.bench():
                    if c.a.members[idx].hp > 0 and '冰' in c.g.spec[c.i][idx].types:
                        reset_items += sum(1 for v in c.a.members[idx].stages.values() if v != 0)
                        reset_all(c.a.members[idx], force=True)
                if reset_items > 0:
                    c.u.change('魔攻', min(3, math.ceil(reset_items * 0.5)))
                self._sync_pos_gain(c.g, c.i, c.p, c.m)

    def skill_90053(self, c):
        c.power += min(120, 10 * c.m.get('shuangqi', 0))
        if not c.g.immune(c.j, '冰冻'):
            self._add_shuangqi(c.m, 2)
        in_liejing = any(c.p.skills[k].sid == 90052 for k in c.l.get('follow', ()))
        if not in_liejing:
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                c.delete(3, [foe_sel])
                c.n.setdefault('blind', {})[str(foe_sel)] = 3
        c.l['duanyue_after'] = True

    def skill_90054(self, c):
        row = c.v.change('魔防', -1, force=False)
        if row['old'] == row['new']:
            c.u.change('魔攻', 1)
            self._sync_pos_gain(c.g, c.i, c.p, c.m)
        if c.first:
            c.restore(1, exclude=c.k)
        c.l['xianming_bonus_sq'] = True
        in_liejing = any(c.p.skills[k].sid == 90052 for k in c.l.get('follow', ()))
        if not in_liejing:
            c.delete(1)
        ice_bench = [idx for idx in range(len(c.a.members)) if idx != c.a.active and '冰' in c.g.spec[c.i][idx].types]
        alive_ice = [idx for idx in ice_bench if c.a.members[idx].hp > 0]
        if alive_ice:
            pick = c.g.rng.choice(alive_ice)
            ally_pet = c.g.spec[c.i][pick]
            ally_subj = c.a.members[pick]
            use_atk = ally_pet.attack >= ally_pet.magic
            atk_val = fx.ability(ally_subj, ally_pet, '攻击' if use_atk else '魔攻')
            foe_def = max(1, fx.ability(c.v, c.q, '防御' if use_atk else '魔防'))
            pwr = 50 + 10 * len(ice_bench)
            dmg = mechanics.damage(100, pwr, atk_val, foe_def, relation='1', roll=c.g.rng.randint(80, 100))['result']
            if dmg > 0:
                c.strike(dmg, skill_element='无')
        elif ice_bench:
            self._add_shuangqi(c.m, 2)
