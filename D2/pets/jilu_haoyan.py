"""吉禄豪炎 (pet_id=3036) — 火，单血脉：引火乘风 (18)。"""
from fractions import Fraction
from math import ceil
from pets.base import PetPlugin, cleanse, reset
from affinity import calculate as calc_aff


class _HaoyanBasePlugin(PetPlugin):
    innate_immunities = frozenset({'冰冻', '麻醉', '迷惑', '寄生', '诅咒'})
    _will_sid = 0
    _blaze_sid = 0
    _spark_sid = 0
    _star_sid = 0
    _will_odd_heal = 30
    _spark_heal_red_base = 20
    _star_foe_heal_pct = 100

    @staticmethod
    def _total_marks(game, foe_side):
        return sum(1 for m in game.memory[foe_side] if m.get('haoyan_mark'))

    @classmethod
    def _apply_haoyan_mark(cls, game, owner_side):
        foe_side = 1 - owner_side
        foe_team = game.battle.teams[foe_side]
        alive = [idx for idx, m in enumerate(foe_team.members) if m.hp > 0]
        unmarked_alive = [idx for idx in alive if not game.memory[foe_side][idx].get('haoyan_mark')]
        if len(alive) >= 4 and len(unmarked_alive) <= 1:
            for idx in range(len(foe_team.members)):
                game.memory[foe_side][idx].pop('haoyan_mark', None)
            own_pet, _ = game.info(owner_side)
            for idx, s in enumerate(own_pet.skills):
                if s.sid == cls._will_sid:
                    game.change_pp(owner_side, 2, slots=[idx], allow_protected=True)
            return
        active = foe_team.active
        if foe_team.members[active].hp > 0 and not game.memory[foe_side][active].get('haoyan_mark'):
            game.memory[foe_side][active]['haoyan_mark'] = 1
        elif unmarked_alive:
            pick = game.rng.choice(unmarked_alive)
            game.memory[foe_side][pick]['haoyan_mark'] = 1

    def on_cast_before_script(self, cast, hit):
        cast._haoyan_blood_done = False

    def on_before_power_hit(self, cast):
        if cast.p.awake and not cast.follow and not getattr(cast, '_haoyan_blood_done', False):
            cast._haoyan_blood_done = True
            self._apply_haoyan_mark(cast.g, cast.i)

    def on_defend_scale(self, cast):
        if cast.r.get('haoyan_odd_red', -1) >= cast.turn:
            el = cast.out.get('relation_element', '')
            if el in ('水', '土', '石'):
                cast.scale = cast.scale * 70 // 100

    def on_check_certain(self, cast, certain):
        if cast.key == self._spark_sid and cast.g.common_field() == '暴晒':
            return True
        return certain

    def on_attack_params(self, cast):
        if cast.key == self._spark_sid and cast.g.common_field() == '暴晒':
            return {'ignore_positive': True}
        return {}

    def on_cast_miss(self, c):
        if c.key == self._spark_sid:
            cleanse(c.u)

    def on_skill(self, c, sid):
        opp = 1 - c.i
        marks = self._total_marks(c.g, opp)
        if sid == self._will_sid:
            cnt = c.m.get('haoyan_will_count', 0) + 1
            c.m['haoyan_will_count'] = cnt
            cleanse(c.u)
            c.heal(c.u.maximum * (40 + 10 * marks) // 100)
            if not c.field('暴晒', 5) and c.p.awake:
                self._apply_haoyan_mark(c.g, c.i)
            if cnt % 2 == 1:
                c.heal(self._will_odd_heal)
                c.extend_sustain('immune', 3)
                c.sustain('haoyan_odd_red', 3)
            else:
                c.l.pop('haoyan_odd_red', None)
                c.l.get('durations', {}).pop('haoyan_odd_red', None)
                c.l['convert_later'] = c.turn
                c.extend_sustain('immune', 5)
                for idx, s in enumerate(c.p.skills):
                    if idx != c.k:
                        c.restore(ceil(s.pp * 0.3), slots=[idx])
        elif sid == self._blaze_sid:
            if not c.follow:
                c.g.change_pp(c.i, -1, slots=[c.k])
                res = c.g.apply_status(c.j, '烧伤', source=c.i)
                c.log('烧伤', result=res)
                reset(c.v, force=False)
                if res in ('已记录', '已刷新'):
                    for idx, s in enumerate(c.q.skills):
                        c.delete(ceil(s.pp * 0.3), slots=[idx])
                    c.restore(2, slots=[c.k])
                empty_cnt = sum(1 for pp in c.own if pp <= 0)
                if c.g.hurt[c.i] > 0:
                    amt = c.q.resist * 24 // 100 + 12 * empty_cnt + 8 * marks
                else:
                    amt = c.q.resist * 18 // 100 + 10 * empty_cnt + 5 * marks
                    c.delete(1)
                    c.restore(1, exclude=c.k)
                if c.v.hp > 0:
                    c.strike(amt)
                c.heal(amt // 2)
                will_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == self._will_sid), None)
                if will_slot is not None and c.own[will_slot] <= 0:
                    c.extend_sustain('immune', 2)
            else:
                empty_cnt = sum(1 for pp in c.own if pp <= 0)
                amt = c.q.resist * 18 // 100 + 10 * empty_cnt + 5 * marks
                if c.v.hp > 0:
                    c.strike(amt)
                c.heal(amt // 2)
        elif sid == self._spark_sid:
            cleanse(c.u)
            sun = c.g.common_field() == '暴晒'
            if c.last is not None:
                c.delete(2 if sun else 3, slots=[c.last])
            c.v.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', self._spark_heal_red_base + 5 * marks, 3)
            cnt = c.m.get('haoyan_will_count', 0)
            if cnt > 0 and cnt % 2 == 0 and c.g.last_hurt[c.i] > 0 and c.v.hp > 0:
                c.strike(c.g.last_hurt[c.i] * (70 + 15 * marks) // 100)
            if sum(1 for m in c.d.members if m.hp > 0) <= 3:
                c.v.change('魔防', -1, force=False)
        elif sid == self._star_sid:
            cur_ma = c.u.stages.get('魔攻', 0)
            if cur_ma != 0:
                c.u.change('魔攻', -cur_ma, force=True)
            if c.v.shield > 0 and c.v.hp < c.v.maximum:
                amt = min(c.v.shield, c.v.maximum - c.v.hp)
                if amt > 0:
                    c.strike(amt)
                    c.g.heal(c.j, amt * self._star_foe_heal_pct // 100)
            if sum(1 for m in c.d.members if m.hp > 0) <= 3:
                cf = c.g.common_field()
                if cf and cf != '暴晒':
                    from extensions214 import clear_board
                    if clear_board(c.g, '同类非锁定'):
                        c.delete(1)
            if c.g.common_field() != '暴晒':
                c.power += c.v.hp * 10 // 100
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.p.awake and not c.follow and not getattr(c, '_haoyan_blood_done', False):
            c._haoyan_blood_done = True
            self._apply_haoyan_mark(c.g, c.i)
        opp = 1 - c.i
        marks = self._total_marks(c.g, opp)
        if sid := c.key:
            if sid == self._spark_sid and c.output > 0:
                for idx in c.d.bench():
                    if c.g.memory[c.j][idx].get('haoyan_mark'):
                        m = c.d.members[idx]
                        m.lose(min(max(0, m.hp - 1), c.output))
            elif sid == self._star_sid and c.output > 0:
                sun = c.g.common_field() == '暴晒'
                foe_has_special = any(
                    t in ('水', '土', '石') or t.startswith('神')
                    for pet in c.g.spec[c.j] for t in pet.types
                )
                heal_pct = 80 if (sun and not foe_has_special) else 50
                c.heal(c.output * heal_pct // 100)
                if c.v.hp > 0:
                    dmg = 60 + c.output * min(60, 25 + 8 * marks) // 100
                    if sun and foe_has_special:
                        dmg += 30
                    c.strike(dmg)

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        return ['豪炎之印'] if game.memory[foe_side][foe_slot].get('haoyan_mark') else []


class JiluHaoyanPlugin(_HaoyanBasePlugin):
    name = '吉禄豪炎'
    crest = ('火', '豪炎', '引火乘风')
    _will_sid = 2897
    _blaze_sid = 2899
    _spark_sid = 2898
    _star_sid = 2900
    _will_odd_heal = 40
    _spark_heal_red_base = 25
    _star_foe_heal_pct = 80
    default_skills = (2897, 2898, 2899, 2900)
    skill_pool = default_skills
    self_target_skills = frozenset({2897})
    protected_skills = frozenset({2897})
    repeat_skills = {2899: 2}
    independent_skills = {2899: ('效果',)}

    skill_tips = {
        '除岁余辉': '净化回血并召暴晒 5 回合（失败再触发血脉）；奇数次降非神系克制威伤 3 回合，偶数次 5 回合免控、后手伤害转回血并按比例回复其他技能 PP。',
        '东风意绪': '净化自身负面，删最近 2 PP（非暴晒 3 PP）并降敌回血，暴晒必中无视正面魔防；除岁余辉偶数次时追受击反伤；波及带印敌方场下。',
        '火树燔动': '连发 3 回合：首回合烧伤（成功按比例删敌全 PP）并依是否受伤吸取敌基础魔防固伤；后续回合吸取固伤并回血。miss 仍生效。',
        '锦里九枝': '威力前重置自身魔攻，转化敌护盾为精力；敌<=3 人清非暴晒场地删全 1 PP；威力后回血并按豪炎之印追固伤。必中。',
    }
