"""赑瑞玄龟插件（血脉：鬻财）。"""
from dataclasses import replace
from math import ceil
import damage_core
import rules215 as fx
import status_core
from extensions214 import adjust_board
from phases import restart_follow
from segments import segment
from pets.base import PetPlugin, positive, reset_all


class XuanguiPlugin(PetPlugin):
    name = '赑瑞玄龟'
    default_skills = (3807, 3808, 3805, 3809)
    skill_pool = (3807, 3808, 3805, 3806, 3809)
    self_target_skills = frozenset({3807})
    protected_skills = frozenset({3807})
    innate_immunities = frozenset({'冰冻'})
    crest = (
        '#68c77f',
        '#6b5d44',
        'M24 5 39 14 42 29 31 42 17 42 6 29 9 14ZM24 12 14 20 17 34 31 34 34 20Z',
    )
    skill_tips = {
        '济寿散蚨': '净化异常与除速度外负面，回血并 6 回合免控与召陨石、受任意伤降 25%（半血以下 40%）；携带时芬芳增威伤、陨石增固伤、行动后按敌青蚨回血、阵亡追固伤。PP 仅可被鬻财回收回复。',
        '结桂伫芳': '半血以下获盾，删最近 2 PP 并按敌青蚨打固伤（4 层追等量固伤+回威力 PP+场下回 80）；先手升敌 1 速，后手缩环境增威、非陨石召陨石并赋下招追石系公式固伤。必中。',
        '甘棠瑶草': '首回合命中按速度差 >=2 连发 4 回合回 50 血（否则 2 回合）；速度低增威，先手自降速/后手升敌速；后续取消威力、先手必中、降自身速度、速度低追固伤；末回合召芬芳 6 回合。',
        '阴阳众莫': '敌青蚨 >=2 必中；按敌青蚨增威，删全技 1 PP；威力前强置自身强化（>=1 降敌物防失败召陨石升敌速，>=3 删 PP +1）。',
        '离舟疏影': '威力前物攻 <1 置 1，恐惧并删最近 3 PP；半血以下追 60 固伤并回 60 血；敌正面速度或青蚨 >=3 时强置敌强化并自降速、威力后追 50% 固伤。必中。',
    }

    @staticmethod
    def _has_3807(pet):
        return any(s.sid == 3807 for s in getattr(pet, 'skills', ()))

    def on_defend_params(self, cast):
        if cast.q.awake:
            foe_sel = cast.g.selected[cast.j]
            used_status = (
                cast.r.get('yucai_status_turn') == cast.turn
                or (foe_sel is not None and cast.q.skills[foe_sel].category == '变化')
            )
            if used_status:
                return {'atk_ignore_positive_high': True}
        return {}

    def on_attack_params(self, cast):
        if cast.p.awake and not cast.s.magic:
            cnt = cast.m.get('reclaim_count', 0)
            if cnt > 0:
                return {'atk_flat': cast.u.maximum * (10 * cnt) // 100}
        return {}

    def on_attack_scale(self, cast):
        if cast.g.common_field() == '芬芳' and self._has_3807(cast.p):
            cnt = cast.m.get('reclaim_count', 0)
            cast.scale = cast.scale * (130 + 5 * cnt) // 100

    def on_defend_scale(self, cast):
        if cast.i != cast.j and cast.g.common_field() == '芬芳' and self._has_3807(cast.q):
            cnt = cast.n.get('reclaim_count', 0)
            cast.scale = cast.scale * (130 + 5 * cnt) // 100

    def on_segment_fixed_bonus(self, game, owner_side, target_side, owner_pet, owner_mem, fixed):
        if fixed > 0 and game.battle.teams[owner_side].front.hp > 0 and game.common_field() == '陨石' and self._has_3807(owner_pet):
            return fixed + 30 + 5 * owner_mem.get('reclaim_count', 0)
        return fixed

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if mem['local'].get('jishou_dr', -1) >= game.turn and n > 0:
            p = game.battle.teams[side].front
            pct = 60 if p.hp * 2 <= p.maximum else 75
            n = n * pct // 100
        return n, cap

    def on_check_certain(self, cast, certain):
        if cast.key == 3805 and cast.follow and cast.first:
            return True
        if cast.key == 3806 and cast.g.info(1 - cast.i)[1].get('qingfu', 0) >= 2:
            return True
        return certain

    def on_ko(self, game, side, slot, pet, mem, emit):
        if not self._has_3807(pet):
            return
        foe_side = 1 - side
        if game.battle.teams[foe_side].front.hp > 0:
            cnt = mem.get('reclaim_count', 0)
            amt = game.battle.teams[side].members[slot].maximum * (15 + 5 * cnt) // 100
            res = segment(game, foe_side, amt, source=side, skill_element='石', enemy_skill=False)
            emit('济寿散蚨阵亡固伤', side, detail=res)

    def skill_3807(self, c):
        if c.u.defence.get('no_cleanse_dot'):
            for st in [k for k in c.u.ticks if k not in status_core.DOT]:
                c.u.ticks.pop(st, None)
            if '睡眠' not in c.u.ticks:
                c.u.deep_sleep = False
        else:
            if '睡眠' in c.u.ticks:
                c.u.deep_sleep = False
            c.u.ticks.clear()
        has_pos_half = bool(c.u.rates('强化减效正向', '全部'))
        for k in list(c.u.stages):
            if k != '速度' and c.u.stages[k] < 0:
                if has_pos_half:
                    c.u.change(k, -c.u.stages[k], force=True)
                else:
                    c.u.change(k, mode='reset', force=True)
        cnt = c.m.get('reclaim_count', 0)
        c.heal(c.u.maximum * 40 // 100 + 50 * cnt)
        c.extend_sustain('immune', 6)
        c.field('陨石', 6, True)
        c.sustain('jishou_dr', 6)
        if c.p.awake and not c.m.get('qingfu_inited'):
            c.m['qingfu_inited'] = True
            foe_side = 1 - c.i
            for idx, m in enumerate(c.g.battle.teams[foe_side].members):
                if m.hp > 0:
                    fm = c.g.memory[foe_side][idx]
                    fm['qingfu'] = min(4, fm.get('qingfu', 0) + 2)

    def skill_3808(self, c):
        if c.u.hp * 2 <= c.u.maximum:
            gain_sh = min(150, (c.u.maximum - c.u.hp) * 20 // 100)
            if gain_sh > 0 and c.u.shield < 300:
                c.u.shield = min(300, c.u.shield + gain_sh)
        if c.last is not None:
            c.delete(2, [c.last])
        qf = c.g.info(1 - c.i)[1].get('qingfu', 0)
        dmg = 80 + 15 * qf
        c.strike(dmg)
        if qf >= 4:
            c.strike(dmg)
            power_slots = [idx for idx, s in enumerate(c.p.skills) if s.category != '变化']
            if power_slots:
                c.restore(1, slots=power_slots)
            for idx in c.a.bench():
                c.a.members[idx].heal(80)
        if c.first:
            c.v.change('速度', 1)
        else:
            env = c.g.fields.environment
            if env.active:
                old_left = env.rounds
                adjust_board(c.g, '环境', -3)
                new_left = c.g.fields.environment.rounds if c.g.fields.environment.active == env.active else 0
                reduced = max(0, old_left - new_left)
                if reduced > 0:
                    c.l['jiegui_power_up'] = 20 * reduced
            w = c.g.fields.weather.active
            if w and w != '陨石':
                c.field('陨石', 3, True)
                c.l['jiegui_next_fixed'] = True

    def skill_3805(self, c):
        foe_side = 1 - c.i
        foe_pet, _ = c.g.info(foe_side)
        foe_front = c.b.teams[foe_side].front
        my_spd = fx.speed(c.u, c.p)
        foe_spd = fx.speed(foe_front, foe_pet)
        if not c.follow:
            if my_spd < foe_spd:
                c.power += min(180, (foe_spd - my_spd) * 20 // 100)
            if c.first:
                c.u.change('速度', -1)
            else:
                c.v.change('速度', 1)
            s_diff = abs(c.u.stages.get('速度', 0) - foe_front.stages.get('速度', 0))
            if s_diff >= 2:
                c.heal(50)
                restart_follow(c.l, c.k, 3)
            else:
                restart_follow(c.l, c.k, 1)
        else:
            c.power = 0
            c.u.change('速度', -1)
            my_spd = fx.speed(c.u, c.p)
            if my_spd < foe_spd:
                c.strike(min(200, (foe_spd - my_spd) * 40 // 100))
            if c.k not in c.l.get('follow', ()):
                c.field('芬芳', 6)

    def skill_3806(self, c):
        c.power += 15 * c.g.info(1 - c.i)[1].get('qingfu', 0)
        del_pp = 1
        total_self = sum(abs(v) for v in c.u.stages.values())
        if total_self >= 1:
            reset_all(c.u, force=True)
            drop = min(3, ceil(total_self / 2))
            ch = c.v.change('防御', -drop)
            if ch['new'] == ch['old']:
                c.field('陨石', 3, True)
                c.v.change('速度', 1)
            if total_self >= 3:
                del_pp += 1
        c.delete(del_pp)

    def skill_3809(self, c):
        if c.u.stages.get('攻击', 0) < 1:
            c.u.change('攻击', 1 - c.u.stages.get('攻击', 0))
        c.status('恐惧')
        if c.last is not None:
            c.delete(3, [c.last])
        if c.u.hp * 2 <= c.u.maximum:
            c.strike(60)
            c.heal(60)
        if c.v.stages.get('速度', 0) > 0 or c.g.info(1 - c.i)[1].get('qingfu', 0) >= 3:
            pos_sum = sum(positive(c.v).values())
            reset_all(c.v, force=True)
            if pos_sum > 0:
                c.u.change('速度', -pos_sum)
            c.l['_lizhou_after'] = True

    def on_cast_before_script(self, cast, hit):
        if cast.p.awake and not cast.follow and cast.s.category == '变化':
            cast.l['yucai_status_turn'] = cast.turn
        if not cast.follow and cast.s.category != '变化' and cast.power > 0:
            up = cast.l.pop('jiegui_power_up', 0)
            if up > 0:
                cast.power += up

    def on_cast_after(self, c):
        if c.key == 3809 and c.l.pop('_lizhou_after', False) and c.output > 0:
            c.strike(min(150, c.output * 50 // 100))
        if not c.follow and c.s.category != '变化' and c.l.pop('jiegui_next_fixed', False):
            tmp_s = replace(c.s, element='石', magic=False, fixed_formula=False)
            off = c.u.maximum
            dfn = fx.ability(c.v, c.q, '防御')
            aff = fx.skill_affinity(c.u, c.v, tmp_s, c.g.common_field())
            roll = c.g.rng.randint(80, 100)
            trace = damage_core.formula(tmp_s, c.p.level, 70, (off, dfn), aff.multiplier, roll, False, 100)
            c.strike(trace['result'], skill_element='石')

    def on_cast_miss(self, cast):
        if not cast.follow and cast.s.category != '变化':
            cast.l.pop('jiegui_next_fixed', None)

    def on_post_follow_clear(self, c):
        if c.follow:
            return
        # 鬻财先回收，济寿散蚨的携带回复读取回收后的层数。
        # 结桂伫芳是变化技，四层只触发本招奖励，不能同时触发血脉回收。
        if (c.p.awake and c.s.category != '变化' and c.i != c.j and c.s.targets_enemy
                and c.out['check']['hit'] and c.n.get('qingfu', 0) >= 4):
            c.n['qingfu'] = 1
            cnt = min(6, c.m.get('reclaim_count', 0) + 1)
            c.m['reclaim_count'] = cnt
            if c.u.shield < 300:
                c.u.shield = min(300, c.u.shield + c.u.maximum * 20 // 100)
            c.restore(2, allow_protected=True)
            cur = c.u.stages.get('速度', 0)
            c.u.change('速度', -cnt - cur, force=True)
        if self._has_3807(c.p) and c.u.hp > 0:
            foe_qf = c.g.info(1 - c.i)[1].get('qingfu', 0)
            if foe_qf > 0:
                c.heal(20 * foe_qf)

    def status_badges(self, game, side, slot, mem):
        cnt = mem.get('reclaim_count', 0)
        return ['回收青蚨 ' + str(cnt)] if cnt else []

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        qf = game.memory[foe_side][foe_slot].get('qingfu', 0)
        return ['青蚨 ' + str(qf)] if qf else []
