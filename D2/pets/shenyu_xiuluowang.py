"""神煜修罗王（2791）宠物插件（血脉：22 原焰）。"""
import math
import rules215 as fx
import status_core
from phases import remaining_sustain
from pets.base import PetPlugin, reset, is_negative_immune


class ShenyuXiuluowangPlugin(PetPlugin):
    name = '神煜修罗王'
    default_skills = (2393, 2394, 2395, 2396)
    skill_pool = (2393, 2394, 2395, 2396)
    self_target_skills = frozenset({2394})
    repeat_skills = {2396: 2}
    independent_skills = {2395: ('效果',)}
    protected_skills = frozenset({2393, 2394})
    own_restore_exception_skills = frozenset({2393, 2394})
    crest = ('#ff5722', '#b71c1c', 'M24 4l10 14-4 22H18L14 18z')
    skill_tips = {
        '镇狱之力': '终止并回无边业火 PP；护盾转血；依原焰增威回 40% 召暴晒 5 回合；免控并减敌双攻等级；锁敌全体强化。必中且 PP 免删。',
        '无边业火': '终止并回镇狱之力 PP；召暴晒 5 回合（失败焰刃额外+1 攻）回血；免控 5 回合，每回合刷新护盾。PP 免删。',
        '焰刃': '护盾转血；依原焰增威、非强重置敌正面、倒置负物攻后+1/+2 物攻；删敌上回合与本回合技能 PP。miss 仍生效。',
        '哀鸣四起': '连续 3 回合敌全体固伤；前 2 回合净化删回 PP 并驱逐对手；末回合回 300% 固伤与全技 1 PP。必中。',
    }

    def on_enter(self, game, side, old, turn):
        pet, mem = game.info(side)
        if turn > 0 and pet.awake and pet.talent_id == 22:
            foe_side = 1 - side
            foe_pet, _ = game.info(foe_side)
            foe_front = game.battle.teams[foe_side].front
            cnt = 0
            if pet.attack > foe_pet.defense:
                cnt += 1
            if game.battle.teams[foe_side].immune or foe_front.defence.get('self_expel_immune'):
                cnt += 1
            if not is_negative_immune(foe_front, game.info(foe_side)[1].get('local'), game.turn):
                cnt += 1
            mem.setdefault('local', {})['yuanyan'] = cnt

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem.get('local', {})
        if remaining_sustain(loc, 'wubian', game.turn) > 0:
            yy = loc.get('yuanyan', 0)
            foe_side = 1 - side
            foe_pet, _ = game.info(foe_side)
            foe_front = game.battle.teams[foe_side].front
            foe_atk = max(int(fx.ability(foe_front, foe_pet, '攻击')), int(fx.ability(foe_front, foe_pet, '魔攻')))
            game.battle.teams[side].front.shield = foe_atk * 15 // 100 + 15 * yy

    def is_skill_immune(self, game, side, pet, mem, status):
        if remaining_sustain(mem.get('local', {}), 'zhenyu', game.turn) > 0:
            return status in status_core.CONTROL
        return False

    def on_defend_params(self, cast):
        if remaining_sustain(cast.r, 'zhenyu', cast.turn) > 0:
            atk_stat = '魔攻' if cast.s.magic else '攻击'
            foe_lv = cast.u.stages.get(atk_stat, 0)
            own_abs = abs(cast.v.stages.get(atk_stat, 0))
            return {'atk_stage_override': max(-6, foe_lv - own_abs)}
        return {}

    def on_exit(self, game, side, exiting_slot, pet, mem):
        foe_team = game.battle.teams[1 - side]
        for k, lock in list(foe_team.stage_locks.items()):
            if lock.get('source') == 'zhenyu':
                lock['duration'] = None

    def status_badges(self, game, side, slot, mem):
        yy = mem.get('local', {}).get('yuanyan', 0)
        return [f'原焰 {yy}'] if yy > 0 else []

    @staticmethod
    def _shield_to_hp(c):
        if c.v.shield > 0 and c.v.hp < c.v.maximum:
            amt = min(c.v.shield, c.v.maximum - c.v.hp)
            c.strike(amt)
            c.v.heal(amt)

    def skill_2393(self, c):
        c.l.get('durations', {}).pop('wubian', None)
        c.l.pop('wubian', None)
        if any(pp > 0 for i, pp in enumerate(c.own) if i != c.k):
            for idx, s in enumerate(c.p.skills):
                if s.sid == 2394:
                    c.g.change_pp(c.i, 1, slots=[idx], allow_protected=True)
        self._shield_to_hp(c)
        yy = c.l.get('yuanyan', 0)
        c.power += c.v.hp * 2 * yy // 100
        c.heal(c.u.maximum * 40 // 100)
        sun_ok = c.field('暴晒', 5, True)
        dur = 2 + yy
        c.sustain('zhenyu', dur)
        if not sun_ok or c.d.immune or c.v.defence.get('self_expel_immune'):
            c.sustain('negative', dur)
            c.u.immune_down = True
        if not c.g.immune(c.j, '烧伤'):
            for st in ('攻击', '防御', '魔攻', '魔防', '速度', '命中', '闪避'):
                c.d.lock_stage(st, duration=dur, source='zhenyu')

    def skill_2394(self, c):
        c.l.get('durations', {}).pop('zhenyu', None)
        c.l.pop('zhenyu', None)
        if any(pp > 0 for i, pp in enumerate(c.own) if i != c.k):
            for idx, s in enumerate(c.p.skills):
                if s.sid == 2393:
                    c.g.change_pp(c.i, 1, slots=[idx], allow_protected=True)
        yy = c.l.get('yuanyan', 0)
        if not c.field('暴晒', 5, True):
            c.sustain('wubian_yanren', 5)
        c.heal(c.u.maximum * (40 + 10 * yy) // 100)
        c.extend_sustain('immune', 5)
        c.sustain('wubian', 5)
        foe_atk = max(int(fx.ability(c.v, c.q, '攻击')), int(fx.ability(c.v, c.q, '魔攻')))
        c.u.shield = foe_atk * 15 // 100 + 15 * yy

    def skill_2395(self, c):
        self._shield_to_hp(c)
        yy = c.l.get('yuanyan', 0)
        c.power += c.v.hp * 2 * yy // 100
        reset(c.v, force=False)
        if c.u.stages.get('攻击', 0) < 0:
            c.u.change('攻击', mode='invert', force=True)
        add = 2 if remaining_sustain(c.l, 'wubian_yanren', c.turn) > 0 else 1
        if c.u.stages.get('攻击', 0) < 4:
            c.u.change('攻击', min(add, 4 - c.u.stages.get('攻击', 0)))
        del_n = math.ceil(1 + 0.5 * yy)
        prev = c.r.get('previous_cast')
        cur = c.g.selected[c.j]
        if prev is not None:
            c.delete(del_n, [prev])
        if cur is not None:
            c.delete(del_n, [cur])

    def skill_2396(self, c):
        if not c.follow:
            c.l['aiming_step'] = 1
        else:
            c.l['aiming_step'] = c.l.get('aiming_step', 1) + 1
        step = c.l['aiming_step']
        yy = c.l.get('yuanyan', 0)
        dmg = c.q.defense * 10 // 100 + 8 * yy
        if dmg > 0:
            c.strike(dmg)
            c.splash(dmg)
        if step <= 2:
            bad = len(c.u.ticks) + sum(1 for v in c.u.stages.values() if v < 0)
            if bad > 0:
                from pets.base import cleanse
                cleanse(c.u)
                c.delete(bad)
                c.restore(bad)
            should_expel = (step == 1 and not c.g.immune(c.j, '烧伤')) or (
                step == 2 and c.g.common_field() != '暴晒' and not is_negative_immune(c.v, c.r, c.turn)
            )
            if should_expel:
                res = c.b.expel(c.i, c.j)
                if res.get('immune'):
                    c.delete(1)
                    c.sustain('dodge', 1)
        else:
            if dmg > 0:
                c.heal(dmg * 3)
            c.restore(1)
