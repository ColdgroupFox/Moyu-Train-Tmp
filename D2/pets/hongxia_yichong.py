"""虹霞翼虫（3141）宠物插件。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, reset


class HongxiaYichongPlugin(PetPlugin):
    name = '虹霞翼虫'
    talent_override = (0, '')
    default_skills = (3187, 3188, 3189, 3190)
    skill_pool = (3187, 3188, 3189, 3190, 1397)
    self_target_skills = frozenset({3187})
    repeat_skills = {3188: 3}
    crest = ('#88b836', '#65b7e8', 'M24 6l10 10-4 18-6 6-6-6-4-18z')
    skill_tips = {
        '虹裳蜉羽': '净化回 350 血，免疫异常负面 5 回合，受伤 -25%；先手 +1 物攻/后手 +1 速度（上限 4）；受 >200 伤叠 80 盾（上限 160）；清场地全队场下回血回满 PP。',
        '凌波弄影': '连续 4 回合免控；首回合催眠净化（已有起舞先清并闪避后手）；前 3 回合固伤回血、删敌最多 PP 技并回己其他最少 PP 技、加下回合先手；第 4 回合清起舞驱逐自身赋下只队友护盾。必中。',
        '跳珠撼玉': '凌波回合增威终止凌波清起舞并免后手异常，否则强重置敌正面双攻；威力后追固伤（先手波及 30% 威伤上限 60，后手回首格 2 PP）；敌睡眠必暴。必中。',
        '应律和鸣': '按起舞增威；删全技 1 PP；依对手上回合与本回合技能类型追无属性物理固伤（上限 120/240）或删变化/威力技 PP。miss 无效。',
        '扫尾': '伤害后非强制降敌 1 物防，实际威力随自身已损精力提升。miss 无效。',
    }

    def priority_bonus(self, game, side, pet, mem, skill):
        if mem['local'].get('lingbo_prio_turn') == game.turn:
            return mem['local'].get('lingbo_prio_bonus', 0)
        return 0

    def is_skill_immune(self, game, side, pet, mem, status):
        if mem['local'].get('tiaozhu_immune_turn') == game.turn and getattr(game, 'first', None) == side and getattr(game, '_status_source', None) == 1 - side:
            return True
        return False

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if remaining_sustain(mem.get('local', {}), 'hongshang', game.turn) > 0 and n > 0:
            n = n * 75 // 100
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        if remaining_sustain(mem.get('local', {}), 'hongshang', game.turn) > 0 and result.get('output', 0) > 200:
            front = game.battle.teams[side].front
            add = min(max(0, 160 - front.shield), 80)
            if add > 0:
                front.shield += add

    def on_cast_after(self, cast):
        if not cast.follow and remaining_sustain(cast.l, 'hongshang', cast.turn) > 0:
            if cast.first:
                if cast.u.stages.get('攻击', 0) < 4:
                    cast.u.change('攻击', 1)
            else:
                if cast.u.stages.get('速度', 0) < 4:
                    cast.u.change('速度', 1)
        if cast.l.pop('tiaozhu_after', False):
            if cast.first:
                amt = max(30, min(60, 30 * max(0, cast.u.stages.get('攻击', 0))))
                if cast.v.hp > 0:
                    cast.strike(amt)
                if cast.output > 0:
                    cast.splash(min(60, cast.output * 30 // 100))
            else:
                cast.restore(2, slots=[0])
                amt = max(60, min(120, 30 * (max(0, cast.u.stages.get('攻击', 0)) + max(0, cast.u.stages.get('速度', 0)))))
                if cast.v.hp > 0:
                    cast.strike(amt)
        if cast.l.pop('saowei_after', False) and cast.output > 0 and cast.v.hp > 0:
            cast.v.change('防御', -1, force=False)

    def skill_3187(self, c):
        cleanse(c.u)
        c.heal(350)
        c.extend_sustain('immune', 5)
        c.sustain('negative', 5)
        c.u.immune_down = True
        c.sustain('hongshang', 5)
        if c.g.fields.weather.active or c.g.fields.environment.active:
            from extensions214 import clear_board
            clear_board(c.g, '无条件')
            heal_amt = 10 * (c.s.priority + c.l.get('qiwu', 0))
            for idx in c.a.bench():
                c.a.members[idx].heal(heal_amt)
            c.restore(c.s.pp, slots=[c.k])
        streak = (c.l.get('hongshang_streak', 0) + 1) if c.l.get('previous_cast') == c.k else 0
        c.l['hongshang_streak'] = streak
        if streak > 0:
            c.g.change_pp(c.i, -streak, slots=[c.k])

    def skill_3188(self, c):
        if c.follow and c.l.get('lingbo_terminated'):
            return
        if not c.follow:
            c.l.pop('lingbo_terminated', None)
            if c.l.get('qiwu', 0) > 0:
                c.l['qiwu'] = 0
                c.sustain('later', 1)
            c.l['lingbo_step'] = 1
            c.extend_sustain('immune', 4)
            c.sustain('lingbo', 4)
            c.status('睡眠')
            c.u.ticks.clear()
        else:
            c.l['lingbo_step'] = c.l.get('lingbo_step', 1) + 1
        step = c.l['lingbo_step']
        if step <= 3:
            c.l['qiwu'] = min(3, c.l.get('qiwu', 0) + 1)
            qiwu = c.l['qiwu']
            amt = min(150, c.p.speed * 20 // 100 + 20 * qiwu)
            c.strike(amt)
            c.heal(amt)
            del_n = max(0, 3 - qiwu)
            if del_n > 0:
                import pp_core
                valid_foe = [idx for idx in range(len(c.enemy)) if not pp_core.protected_slot(c.q.skills[idx].sid, idx, c.v.defence)]
                if valid_foe:
                    tgt_foe = max(valid_foe, key=lambda idx: (c.enemy[idx], -idx))
                    c.delete(del_n, [tgt_foe])
                other_own = [idx for idx in range(len(c.own)) if idx != c.k]
                if other_own:
                    tgt_own = min(other_own, key=lambda idx: (c.own[idx], idx))
                    c.restore(del_n, slots=[tgt_own])
            c.l['lingbo_prio_turn'] = c.turn + 1
            c.l['lingbo_prio_bonus'] = qiwu
            c.heal(qiwu)
        else:
            c.l['qiwu'] = 0
            c.l['lingbo_expel'] = True

    def on_round_end_team(self, game, side, old):
        if game.info(side)[1].get('local', {}).pop('lingbo_expel', False):
            alive_cnt = len(game.battle.teams[side].bench())
            game.battle.teams[side].shared['next_entry_shield'] = game.battle.teams[side].shared.get('next_entry_shield', 0) + 50 * alive_cnt
            game.battle.expel(side, side)

    def skill_3189(self, c):
        if remaining_sustain(c.l, 'lingbo', c.turn) > 0:
            qiwu = c.l.get('qiwu', 0)
            c.power += 15 * max(0, 4 - qiwu)
            c.l['lingbo_terminated'] = True
            c.l['qiwu'] = 0
            c.l.get('durations', {}).pop('lingbo', None)
            c.l['tiaozhu_immune_turn'] = c.turn
        else:
            c.v.change('攻击', mode='reset', force=True)
            c.v.change('魔攻', mode='reset', force=True)
        if '睡眠' in c.v.ticks:
            c.force_crit = True
        c.l['tiaozhu_after'] = True

    def skill_3190(self, c):
        qiwu = c.l.get('qiwu', 0)
        if qiwu > 0:
            c.power += 15 * qiwu
        c.delete(1)
        prev_foe = c.r.get('previous_cast')
        cur_foe = c.g.selected[c.j]
        if prev_foe is not None:
            prev_sk = c.q.skills[prev_foe]
            if prev_sk.power > 0:
                from mechanics import damage
                from rules215 import ability
                eff_pow = max(1, prev_sk.power // 2)
                atk_val = ability(c.u, c.p, '攻击')
                def_val = ability(c.v, c.q, '防御')
                dmg = damage(c.p.level, eff_pow, atk_val, def_val, relation='1', roll=100)['result']
                if cur_foe is not None and c.q.skills[cur_foe].power > 0:
                    dmg = min(240, dmg * 2)
                else:
                    dmg = min(120, dmg)
                c.strike(dmg)
            else:
                st_slots = [idx for idx, s in enumerate(c.q.skills) if s.category == '变化']
                if st_slots:
                    c.delete(1, st_slots)
                if cur_foe is not None and c.q.skills[cur_foe].category == '变化':
                    pw_slots = [idx for idx, s in enumerate(c.q.skills) if s.power > 0]
                    if pw_slots:
                        c.delete(1, pw_slots)

    def skill_1397(self, c):
        c.l['saowei_after'] = True
        new_p = 100 * (c.u.maximum + (c.u.maximum - c.u.hp) * 15 // 10) // max(1, c.u.maximum)
        c.power += max(0, new_p - 100)

    def status_badges(self, game, side, slot, mem):
        badges = []
        qiwu = mem.get('local', {}).get('qiwu', 0)
        if qiwu > 0:
            badges.append(f'起舞 {qiwu}')
        if remaining_sustain(mem.get('local', {}), 'hongshang', game.turn) > 0:
            badges.append('免疫异常')
        return badges
