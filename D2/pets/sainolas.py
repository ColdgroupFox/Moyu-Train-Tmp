"""赛诺拉斯插件（血脉：暗影回溯）。"""
from extensions214 import cast_ground, clear_board
import status_core
from phases import restart_follow
from pets.base import PetPlugin, positive, reset, reset_all


class SainolasPlugin(PetPlugin):
    name = '赛诺拉斯'
    default_skills = (3678, 3680, 3681, 3682)
    skill_pool = (3678, 3679, 3680, 3681, 3682)
    self_target_skills = frozenset({3678})
    innate_immunities = frozenset({'冰冻', '束缚'})
    crest = (
        '#7e6fa8',
        '#2c224a',
        'M24 4 36 14 42 28 32 42 16 42 6 28 12 14ZM24 12 16 24 24 36 32 24Z',
    )
    skill_tips = {
        '啸月呼星': '净化回血，首回合无天气环境将攻防魔防 <1 置 1 并锁定无场地 6 回合；6 回合免控、减固伤、增威力、降敌威及克制回血；携带时受暴伤 -50%，持湮影增威且降强后减伤并永久叠物攻。',
        '砺爪撕乌': '持湮影必中；诅咒删全技 PP，补攻/受伤补双防；新对手强制置命中 1/2 级并记录强化；敌正面 >=2 追固伤，>=3 强置正面并回其他威力技 PP。',
        '暝行掠辰': '按敌正面级数连发 2~4 回合；首回合恐惧，敌有正面物防则下招无视正面物防否则增威；末回合回 50 血回 PP 并按记录一致追固伤/不一致删 PP。',
        '湮影坍缩': '按敌正面增威并删最近 PP；回其他技 PP 且净化已有与后手异常（成功 +1 攻防魔防）；威力后半血以下重置自身强化追固伤并等量回血。必中。',
        '暮云伺隙': '2 回合免控回啸月 PP，打 20% 计入被动物攻的固伤等量回血并挂双损直至换下；场地 >=4 回合删 PP 并清场锁定；将已记录敌强化置回；重置自身 4 回合威力后按有无场地波及或固伤吸血。必中。',
    }

    @staticmethod
    def _has_3678(pet):
        return any(s.sid == 3678 for s in getattr(pet, 'skills', ()))

    def _sync_drops(self, game, side, pet, mem):
        front = game.battle.teams[side].front
        total_drops = front.defence.get('dropped_levels', 0)
        seen = mem['local'].get('seen_drops', 0)
        if total_drops > seen:
            delta = total_drops - seen
            mem['local']['seen_drops'] = total_drops
            if self._has_3678(pet) and mem.get('yanying', 0) > 0:
                mem['atk_bonus'] = min(300, mem.get('atk_bonus', 0) + 20 * delta)
                if mem['local'].get('drop_dr_used_turn') != game.turn:
                    mem['local']['drop_dr_armed_turn'] = game.turn

    def on_enter_always(self, game, side, old, turn):
        _, m = game.info(side)
        m['local']['seen_drops'] = game.battle.teams[side].front.defence.get('dropped_levels', 0)
        m['local'].pop('lizhua_rec', None)

    def on_enter(self, game, side, old, turn):
        pet, m = game.info(side)
        if not (pet.awake and self._has_3678(pet)):
            return
        if 'rewind_left' not in m:
            m['rewind_left'] = 3
        if old is not None:
            if turn > game.turn:
                front = game.battle.teams[side].front
                m['local']['non_lead_enter'] = game.turn
                m['local']['rewind_snap'] = {'hp': front.hp, 'stages': dict(front.stages)}
                m['local']['rewind_recorded'] = True
                m['local']['rewound_this_stay'] = False
            else:
                m['local']['non_lead_enter'] = turn
                m['local']['rewind_recorded'] = False
                m['local']['rewound_this_stay'] = False

    def on_round_end_team(self, game, side, old):
        pet, m = game.info(side)
        if pet.name != self.name:
            return
        self._sync_drops(game, side, pet, m)
        if not (pet.awake and self._has_3678(pet)):
            return
        loc = m.get('local', {})
        if loc.get('non_lead_enter') == game.turn and not loc.get('rewind_recorded'):
            front = game.battle.teams[side].front
            loc['rewind_snap'] = {'hp': front.hp, 'stages': dict(front.stages)}
            loc['rewind_recorded'] = True

    def defend_crit_mult(self, cast):
        return 50 if self._has_3678(cast.q) else 100

    def on_defend_power(self, cast, hit_power):
        if cast.r.get('xiaoyue', -1) >= cast.turn:
            pos = sum(positive(cast.u).values())
            red = min(70, max(40, 20 * pos))
            return max(10, hit_power - red)
        return hit_power

    def on_attack_params(self, cast):
        params = {}
        if not cast.follow and not cast.s.magic and cast.l.pop('mingxing_ignore_def', False):
            params['ignore_positive'] = True
        if self._has_3678(cast.p) and cast.m.get('yanying', 0) > 0:
            bonus = cast.m.get('atk_bonus', 0)
            if bonus > 0:
                params['atk_flat'] = bonus
        return params

    def on_attack_scale(self, cast):
        if cast.l.get('xiaoyue', -1) >= cast.turn:
            has_field = bool(cast.g.common_field())
            cast.scale = cast.scale * (135 if has_field else 120) // 100

    def on_check_certain(self, cast, certain):
        if cast.key == 3680 and cast.m.get('yanying', 0) > 0:
            return True
        return certain

    def is_skill_immune(self, game, side, pet, mem, status):
        loc = mem.get('local', {})
        return (
            loc.get('yanying_later_immune') == game.turn
            and getattr(game, 'first', None) == side
            and getattr(game, '_status_source', None) == 1 - side
        )

    def on_immune_block(self, game, side, pet, mem, status):
        loc = mem['local']
        if (
            loc.get('yanying_later_immune') == game.turn
            and getattr(game, 'first', None) == side
            and getattr(game, '_status_source', None) == 1 - side
            and loc.get('yanying_buff_turn') != game.turn
        ):
            loc['yanying_buff_turn'] = game.turn
            front = game.battle.teams[side].front
            for k in ('攻击', '防御', '魔防'):
                front.change(k, 1)

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem['local']
        if loc.get('xiaoyue', -1) >= game.turn and fixed > 0:
            red = 80 if game.common_field() else 60
            fixed = max(0, fixed - red)
        self._sync_drops(game, side, defender, mem)
        if main > 0 and loc.get('drop_dr_armed_turn') == game.turn and loc.get('drop_dr_used_turn') != game.turn:
            loc['drop_dr_used_turn'] = game.turn
            main = main * 70 // 100
        return main, fixed, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem['local']
        if (
            loc.get('xiaoyue', -1) >= game.turn
            and result.get('power_output', 0) > 0
            and getattr(game, '_segment_effective', False)
            and game.battle.teams[side].front.hp > 0
        ):
            game.heal(side, min(120, result['power_output'] * 25 // 100))

    def on_stages_changed(self, game, side, pet, mem, old_own, new_own, old_foe, new_foe):
        self._sync_drops(game, side, pet, mem)

    def on_cast_before_script(self, cast, hit):
        self._sync_drops(cast.g, cast.i, cast.p, cast.m)
        if not cast.follow and cast.p.awake and self._has_3678(cast.p):
            loc = cast.l
            enter_t = loc.get('non_lead_enter')
            if enter_t is not None:
                elapsed = cast.turn - enter_t
                if elapsed == 3 and not loc.get('enter_t3_done'):
                    loc['enter_t3_done'] = True
                    for k in ('攻击', '防御', '魔防'):
                        cast.u.change(k, 1)
                elif elapsed == 4 and not loc.get('rewound_this_stay') and cast.m.get('rewind_left', 0) > 0:
                    loc['rewound_this_stay'] = True
                    cast.m['rewind_left'] -= 1
                    cast.m['yanying'] = cast.m.get('yanying', 0) + 1
                    cast.restore(1)
                    snap = loc.get('rewind_snap')
                    if snap:
                        target_hp = max(0, min(cast.u.maximum, snap['hp']))
                        foe_loc = cast.g.info(1 - cast.i)[1].get('local', {})
                        blocked = (
                            cast.l.get('blocked', -1) >= cast.turn
                            or cast.g.battle.healing[cast.i].blocked
                            or bool(cast.l.get('both_no_heal'))
                            or bool(foe_loc.get('both_no_heal'))
                        )
                        if target_hp > cast.u.hp and not blocked:
                            cast.u.hp = target_hp
                        elif target_hp < cast.u.hp:
                            cast.u.hp = target_hp
                        cast.u.stages = dict(snap['stages'])
                    foe_side = 1 - cast.i
                    if cast.j == foe_side:
                        cast.splash(150)
                    else:
                        foe_team = cast.b.teams[foe_side]
                        cast.log('波及', **foe_team.bench_damage(150, reduction=foe_team.front.defence.get('splash_reduction', 0)))
        if not cast.follow and self._has_3678(cast.p) and cast.s.category != '变化' and cast.m.get('yanying', 0) > 0:
            cast.power += 30 * cast.m['yanying']

    def skill_3678(self, c):
        from pets.base import cleanse
        cleanse(c.u)
        c.heal(300 + 40 * c.m.get('yanying', 0))
        if not c.g.common_field():
            for k in ('攻击', '防御', '魔防'):
                if c.u.stages.get(k, 0) < 1:
                    c.u.change(k, 1 - c.u.stages.get(k, 0))
            c.field('锁定', 6)
        c.extend_sustain('immune', 6)
        c.sustain('xiaoyue', 6)

    def skill_3680(self, c):
        c.status('诅咒')
        del_pp = 1
        if c.u.stages.get('攻击', 0) < 1:
            c.u.change('攻击', 1 - c.u.stages.get('攻击', 0))
        if c.g.hurt[c.i] > 0:
            for k in ('防御', '魔防'):
                if c.u.stages.get(k, 0) < 1:
                    c.u.change(k, 1 - c.u.stages.get(k, 0))
        rec = c.l.get('lizhua_rec')
        if c.j != c.i and (rec is None or rec.get('slot') != c.d.active):
            lv = 2 if c.m.get('yanying', 0) >= 2 else 1
            old_h = c.v.stages.get('命中', 0)
            c.v.stages['命中'] = lv
            if lv < old_h:
                c.v.defence['dropped_levels'] = c.v.defence.get('dropped_levels', 0) + (old_h - lv)
            c.l['lizhua_rec'] = {'slot': c.d.active, 'stages': dict(c.v.stages)}
        pos_stages = positive(c.v)
        pos_cnt = len(pos_stages)
        pos_sum = sum(pos_stages.values())
        if pos_cnt >= 2:
            c.strike(min(150, 30 + 30 * pos_sum))
        if pos_cnt >= 3:
            reset(c.v, True)
            del_pp += 1
            slots = [idx for idx, s in enumerate(c.p.skills) if idx != c.k and s.category != '变化']
            if slots:
                c.restore(1, slots=slots)
        c.delete(del_pp)

    def skill_3681(self, c):
        if not c.follow:
            pos_sum = sum(positive(c.v).values())
            total_turns = min(4, 2 + pos_sum // 2)
            restart_follow(c.l, c.k, total_turns - 1)
            c.l['mingxing_bonus'] = 0
            c.status('恐惧')
            if c.v.stages.get('防御', 0) > 0:
                c.l['_mingxing_ignore_pending'] = True
            else:
                c.l['mingxing_bonus'] = 15
        else:
            c.power += c.l.get('mingxing_bonus', 0)
            if c.k not in c.l.get('follow', ()):
                c.heal(50)
                c.restore(1, exclude=c.k)
                rec = c.l.get('lizhua_rec')
                if c.j != c.i and rec is not None and rec.get('slot') == c.d.active:
                    if dict(c.v.stages) == rec['stages']:
                        c.strike(min(150, 30 * len(positive(c.v))))
                    elif c.g.selected[c.j] is not None:
                        c.delete(2, [c.g.selected[c.j]])

    def skill_3682(self, c):
        pos_sum = sum(positive(c.v).values())
        c.power += min(80, 20 * pos_sum)
        if c.last is not None:
            c.delete(min(5, 3 + pos_sum), [c.last])
        c.restore(1, exclude=c.k)
        if c.u.defence.get('no_cleanse_dot'):
            removed = [k for k in c.u.ticks if k not in status_core.DOT]
            had_ticks = bool(removed)
            for k in removed:
                c.u.ticks.pop(k, None)
            if '睡眠' not in c.u.ticks:
                c.u.deep_sleep = False
        else:
            had_ticks = bool(c.u.ticks)
            if had_ticks:
                if '睡眠' in c.u.ticks:
                    c.u.deep_sleep = False
                c.u.ticks.clear()
        if had_ticks:
            if c.l.get('yanying_buff_turn') != c.turn:
                c.l['yanying_buff_turn'] = c.turn
                for k in ('攻击', '防御', '魔防'):
                    c.u.change(k, 1)
        c.l['yanying_later_immune'] = c.turn
        c.l['_yanying_after'] = True

    def skill_3679(self, c):
        c.extend_sustain('immune', 2)
        slots_3678 = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3678]
        if slots_3678:
            c.restore(1, slots=slots_3678)
        atk_val = c.p.attack + (c.m.get('atk_bonus', 0) if self._has_3678(c.p) and c.m.get('yanying', 0) > 0 else 0)
        amt = atk_val * 20 // 100
        if amt > 0:
            c.strike(amt)
            c.heal(amt)
        if c.j != c.i:
            from timing import pressure_cast
            peers = [c.g.info(x)[1]['local'] for x in (0, 1)]
            pressure_cast(c.l, c.k, [c.j, c.d.active], c.turn, 999, 3, '', False, peers=peers)
            c.l['pressure_tasks'][str(c.k)]['clear_on_caster_exit'] = True
        max_rounds = max(
            c.g.fields.weather.rounds if c.g.fields.weather.active else 0,
            c.g.fields.environment.rounds if c.g.fields.environment.active else 0,
        )
        if max_rounds >= 4:
            if c.g.selected[c.j] is not None:
                c.delete(3, [c.g.selected[c.j]])
            clear_board(c.g, '无条件')
            c.field('锁定', 3)
        rec = c.l.get('lizhua_rec')
        if c.j != c.i and rec is not None and rec.get('slot') == c.d.active:
            c.v.stages = dict(rec['stages'])
            slots_3680 = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3680]
            if slots_3680:
                c.restore(1, slots=slots_3680)
        dropped = reset_all(c.u, force=False)
        c.sustain('muyun_follow', 4)
        c.l['muyun_dropped'] = dropped

    def on_cast_after(self, c):
        if c.key == 3681 and not c.follow and c.l.pop('_mingxing_ignore_pending', False):
            c.l['mingxing_ignore_def'] = True
        if c.key == 3682 and c.l.pop('_yanying_after', False) and c.u.hp > 0 and c.u.hp * 2 < c.u.maximum:
            total = reset_all(c.u, force=False)
            amt = min(200, 60 + 30 * total)
            c.strike(amt)
            c.heal(amt)
        if not c.follow and c.s.category != '变化' and c.u.hp > 0 and c.l.get('muyun_follow', -1) >= c.turn:
            dropped = c.l.get('muyun_dropped', 0)
            if c.g.common_field():
                sp = min(150, 40 + 10 * dropped)
                if c.j != c.i:
                    c.splash(sp)
                else:
                    foe_side = 1 - c.i
                    foe_team = c.b.teams[foe_side]
                    res = foe_team.bench_damage(sp, reduction=foe_team.front.defence.get('splash_reduction', 0))
                    c.log('波及', **res)
                    import pets
                    for slot, loss in res.get('losses', {}).items():
                        if loss > 0 and slot < len(c.g.spec[foe_side]):
                            fpl = pets.get_plugin(c.g.spec[foe_side][slot].name)
                            if fpl is not None:
                                fpl.on_bench_splash(c.g, foe_side, slot, c.g.spec[foe_side][slot], c.g.memory[foe_side][slot], loss)
            elif c.j != c.i:
                amt = min(150, c.v.maximum * (10 + 2 * dropped) // 100)
                c.strike(amt)
                c.heal(amt)

    def on_post_follow_clear(self, c):
        self._sync_drops(c.g, c.i, c.p, c.m)

    def on_cast_passive(self, c):
        self._sync_drops(c.g, c.i, c.p, c.m)
        yy = c.m.get('yanying', 0)
        if self._has_3678(c.p) and yy > 0:
            c.g.heal(c.i, yy, source='真实回血')

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('yanying'):
            out.append('湮影 ' + str(mem['yanying']))
        if mem.get('rewind_left'):
            out.append('回溯 ' + str(mem['rewind_left']))
        if mem.get('atk_bonus'):
            out.append('物攻+' + str(mem['atk_bonus']))
        return out
