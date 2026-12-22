"""海芙约忒插件（5 魔力值·神水系·双血脉：碧水惊秋 / 凌虚含烟）。"""
from fractions import Fraction
from mechanics import damage
from rules215 import ability
from status_core import remove as remove_status
from timing import pressure_cast
from pets.base import PetPlugin


class HafyotePlugin(PetPlugin):
    name = '海芙约忒'
    default_talent = 46
    default_skills = (3044, 3045, 3016, 3046)
    skill_pool = (3044, 3045, 3016, 3046, 3047)
    self_target_skills = frozenset({3044})
    independent_skills = {3045: ('效果',), 3016: ('效果',)}
    innate_immunities = frozenset({'睡眠', '麻醉', '诅咒'})
    crest = (
        '#29b6f6',
        '#0c4678',
        'M24 4C18 14 10 20 10 29A14 14 0 0 0 38 29C38 20 30 14 24 4ZM24 16C28 22 31 26 31 30A7 7 0 0 1 17 30C17 26 20 22 24 16Z',
    )
    skill_tips = {
        '霞姿月韵': '净化并回复 60% 最大精力，免疫异常并召唤海市蜃楼 6 回合，增强环境固伤并减免自身所受固伤。',
        '渊云点墨': 'miss 仍生效。净化异常并免疫 5 回合，消耗至多 100 怒气回血与每回合首次受击前回复，高消耗追加降防增伤与战意。',
        '叠嶂扶影': '冰冻、召雨及拦截效果必中，威力和记录固伤需命中。连续使用时额外消耗连续次数减 1 点 PP。',
        '天河夜转': '必中。按对手护盾增威，低血固伤吸血或高血回 PP，删敌全技能 PP，半血以下额外回复空 PP 技能。',
        '飞星浮渡': '乘胜状态下必中。召唤海市蜃楼并按怒气增威，回复渊云/扶影 PP，删敌最近技能 PP 并可附加双损与怒气。',
    }

    @staticmethod
    def _rage_cap(pet):
        return 300 if pet.talent == '凌虚含烟' else 200

    @staticmethod
    def _rage_def_cap(mem):
        rage = mem.get('nuqi', 0)
        if rage > 200:
            return 0
        if rage > 100:
            return 1
        if rage > 0:
            return 2
        return None

    def on_enter(self, game, side, old, turn):
        pet, m = game.info(side)
        if pet.awake and m.pop('next_entry_immune', False):
            m['local']['entry_immune'] = True

    def on_exit(self, game, side, exiting_slot, pet, mem):
        if not pet.awake:
            return
        z = mem.get('zhanyi', 0)
        if z > 0:
            mem['next_entry_immune'] = True
            mem['zhanyi'] = max(0, z - 2)

    def is_immune(self, game, side, pet, mem, status):
        return bool(mem.get('local', {}).get('entry_immune') or mem.get('next_entry_immune'))

    def is_skill_immune(self, game, side, pet, mem, status):
        loc = mem.get('local', {})
        return loc.get('fuying_record_turn') == game.turn and game.first == side and getattr(game, '_status_source', None) == 1 - side

    def on_immune_block(self, game, side, pet, mem, status):
        loc = mem.get('local', {})
        src = getattr(game, '_status_source', None)
        if src == 1 - side and loc.get('fuying_record_turn') == game.turn and game.first == side:
            foe_team = game.battle.teams[1 - side]
            if not foe_team.next_status:
                foe_team.next_status = status

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side != target_side and mem.get('local', {}).get('yuanyun', -1) >= game.turn:
            return 0, 20, False
        return 0, 0, False

    def field_damage_override(self, game, owner_side, field_name, target_side, base_loss):
        if field_name == '海市蜃楼':
            _, mem = game.info(owner_side)
            if mem.get('local', {}).get('xiazi', -1) >= game.turn:
                return 75
        return base_loss

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem.get('local', {})
        if fixed > 0 and game.common_field() == '海市蜃楼' and loc.get('xiazi', -1) >= game.turn:
            fixed = max(0, fixed - 50)
        return main, fixed, cap

    def on_segment_pre_hit(self, game, side, defender, mem, pre_events):
        loc = mem.get('local', {})
        if loc.get('yuanyun', -1) >= game.turn and loc.get('yuanyun_pre_heal_turn') != game.turn:
            spent = loc.get('yuanyun_spent', 0)
            loc['yuanyun_pre_heal_turn'] = game.turn
            if spent > 0:
                pre_events.append(dict(event='渊云受击前回复', amount=game.heal(side, spent)))

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        el = getattr(game, '_segment_element', '')
        enemy = getattr(game, '_segment_enemy', False)
        if defender.awake and el != '神水' and (bool(el) or enemy):
            cap = 200 if cap is None else min(cap, 200)
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        if not defender.awake or not result.get('capped'):
            return
        el = getattr(game, '_segment_element', '')
        enemy = getattr(game, '_segment_enemy', False)
        overflow_200 = max(0, result.get('after_shield', 0) - 200)
        if el != '神水' and (bool(el) or enemy) and overflow_200 > 0:
            before = mem.get('nuqi', 0)
            after = min(self._rage_cap(defender), before + overflow_200)
            mem['nuqi'] = after
            if after > before:
                result['nuqi_gain'] = after - before
            if defender.talent == '凌虚含烟':
                mem['zhanyi'] = min(5, mem.get('zhanyi', 0) + 1)

    def on_attack_params(self, cast):
        if cast.p.awake and not cast.follow and cast.s.magic:
            cap = self._rage_def_cap(cast.m)
            if cap is not None:
                return {'def_max_stage': cap}
        return {}

    def on_attack_scale(self, cast):
        if (
            cast.l.get('yuanyun', -1) >= cast.turn
            and cast.l.get('yuanyun_50')
            and cast.i != cast.j
            and not {'神水', '神草'}.intersection(cast.v.types)
        ):
            rage = cast.m.get('nuqi', 0)
            cast.scale = cast.scale * min(12000, 11000 + 5 * rage) // 10000

    def on_check_certain(self, cast, certain):
        if cast.key == 3047 and cast.p.awake and cast.m.get('zhanyi', 0) > 0:
            return True
        return certain

    def on_cast_before_script(self, cast, hit):
        cast.l['cast_start_zhanyi'] = cast.m.get('zhanyi', 0)
        if cast.p.awake and not cast.follow and cast.l['cast_start_zhanyi'] > 0 and cast.s.category != '变化':
            cast.power += min(100, 25 * cast.l['cast_start_zhanyi'])
        if (
            (hit or '效果' in cast.s.independent)
            and cast.l.get('yuanyun', -1) >= cast.turn
            and cast.l.get('yuanyun_50')
            and cast.i != cast.j
            and cast.s.category != '变化'
            and {'神水', '神草'}.intersection(cast.v.types)
        ):
            cur_md = cast.v.stages.get('魔防', 0)
            if cur_md > -1:
                cast.v.change('魔防', -1 - cur_md)

    def on_strike_post(self, cast, result, power):
        if (
            cast.p.awake
            and cast.p.talent == '碧水惊秋'
            and not cast.follow
            and result.get('shield_broken')
        ):
            cast.m['zhanyi'] = min(5, cast.m.get('zhanyi', 0) + 1)

    def on_round_end_team(self, game, side, old):
        t = game.battle.teams[side]
        if not t.front.hp:
            return
        pet, mem = game.info(side)
        if pet.name != self.name:
            return
        loc = mem.get('local', {})
        if loc.get('xiazi', -1) < game.turn:
            return
        xslot = loc.get('xiazi_slot')
        cur_sum = sum(pp for idx, pp in enumerate(game.pp[side][t.active]) if idx != xslot)
        if loc.get('xiazi_cast_turn') == game.turn:
            loc['xiazi_prev_pp'] = cur_sum
            return
        prev_sum = loc.get('xiazi_prev_pp')
        if prev_sum is not None and prev_sum - cur_sum >= 6:
            game.change_pp(side, 1, member=t.active)
            cur_sum = sum(pp for idx, pp in enumerate(game.pp[side][t.active]) if idx != xslot)
        loc['xiazi_prev_pp'] = cur_sum

    def skill_3044(self, c):
        c.protect(6, 60)
        c.field('海市蜃楼', 6)
        c.sustain('xiazi', 6)
        c.l['xiazi_slot'] = c.k
        c.l['xiazi_cast_turn'] = c.turn
        foe = c.b.teams[1 - c.i].front
        if not c.follow and '睡眠' in foe.ticks:
            remove_status(foe, '睡眠')
            foe.deep_sleep = False
            c.restore(2)

    def skill_3045(self, c):
        if '睡眠' in c.u.ticks:
            c.u.deep_sleep = False
        c.u.ticks.clear()
        c.extend_sustain('immune', 5)
        spent = min(100, c.m.get('nuqi', 0))
        c.m['nuqi'] = c.m.get('nuqi', 0) - spent
        c.heal(100 + spent)
        c.sustain('yuanyun', 5)
        c.l['yuanyun_spent'] = spent
        c.l['yuanyun_50'] = spent >= 50
        if spent == 100:
            if c.p.awake:
                c.m['zhanyi'] = min(5, c.m.get('zhanyi', 0) + 2)
            xiazi_slots = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3044]
            if xiazi_slots:
                c.restore(1, slots=xiazi_slots)
            c.delete(2)

    def skill_3016(self, c):
        no_field = c.g.common_field() not in ('阴雨', '海市蜃楼')
        res = c.g.apply_status(c.j, '冰冻', source=c.i)
        c.log('冰冻', result=res)
        failed = res not in ('已记录', '已刷新', '已保留')
        if failed or no_field:
            c.field('阴雨', 3, True)
        if failed and no_field:
            c.l['fuying_record_turn'] = c.turn
        if not c.follow:
            extra = c.l.get('fuying_streak', 0) if c.l.get('previous_cast') == c.k else 0
            c.l['fuying_streak'] = extra + 1
            if extra:
                c.g.change_pp(c.i, -extra, slots=[c.k])
        stored = c.m.pop('fuying_stored', None)
        if stored and c.out['check']['hit']:
            off = ability(c.u, c.p, '魔攻')
            def_cap = self._rage_def_cap(c.m) if c.p.awake else None
            dfn = ability(c.v, c.q, '魔防', max_stage=def_cap)
            roll = c.g.rng.randint(80, 100)
            res = damage(c.p.level, max(1, stored['power']), off, dfn, relation=Fraction(stored['mult']), roll=roll)
            c.strike(res['result'])
        c.r['zero_next_power'] = {
            'side': c.i,
            'slot': c.a.active,
            'record_turn': c.turn,
            'element': '神水',
            'store_key': 'fuying_stored',
        }

    def skill_3046(self, c):
        c.power += min(60, c.v.shield * 30 // 100)
        if c.u.hp <= c.v.hp:
            amt = 60 + c.m.get('nuqi', 0) * 20 // 100
            c.strike(amt)
            c.heal(amt)
        else:
            c.restore(1, exclude=c.k)
        del_amt = 1 + int(c.g.hurt[c.i] > 0)
        if c.p.awake and c.p.talent == '碧水惊秋' and c.l.get('cast_start_zhanyi', 0) >= 4:
            del_amt = min(2, del_amt + 1)
            c.out['bishui_pp_applied'] = True
        c.delete(del_amt)
        if c.u.hp * 2 <= c.u.maximum:
            zero_slots = [idx for idx, pp in enumerate(c.own) if pp == 0]
            if zero_slots:
                c.restore(1, slots=zero_slots)

    def skill_3047(self, c):
        ok = c.field('海市蜃楼', 3)
        c.power += c.m.get('nuqi', 0) * 25 // 100
        target_slots = [idx for idx, s in enumerate(c.p.skills) if s.sid in (3045, 3016)]
        if target_slots:
            c.restore(1 + int(not ok), slots=target_slots)
        if not ok:
            peers = [c.g.info(j)[1]['local'] for j in (0, 1)]
            pressure_cast(c.l, c.k, [c.j, c.d.active], c.turn, 4, 3, '', False, peers=peers)
        bonus_cond = len(target_slots) * (1 + int(not ok)) >= 2
        if c.last is not None:
            c.delete(3 + int(bonus_cond), [c.last])
        if bonus_cond and c.p.awake:
            c.m['nuqi'] = min(self._rage_cap(c.p), c.m.get('nuqi', 0) + 50)

    def on_cast_after(self, c):
        if (
            not c.follow
            and c.p.awake
            and c.l.get('xiazi', -1) >= c.turn
            and c.out.get('base_power', 0) > 0
            and c.v.hp
            and c.i != c.j
        ):
            if c.p.talent == '碧水惊秋':
                dmg = min(120, max(40, c.v.hp * 15 // 100))
            else:
                dmg = min(120, max(40, (c.u.maximum - c.u.hp) * 25 // 100))
            c.strike(dmg)
        if (
            not c.follow
            and c.p.awake
            and c.p.talent == '碧水惊秋'
            and c.s.category != '变化'
            and c.l.get('cast_start_zhanyi', 0) >= 4
            and not c.out.get('bishui_pp_applied')
        ):
            c.delete(1)

    def on_cast_passive(self, c):
        m = c.m
        start_z = c.l.get('cast_start_zhanyi', 0)
        if start_z > 0:
            if c.s.category != '变化':
                m['zhanyi'] = min(5, m.get('zhanyi', 0) + 1)
            else:
                if c.p.talent == '凌虚含烟':
                    heal_amt = min(120, 60 + 15 * m.get('zhanyi', 0))
                    total_ovf = 0
                    for x in c.a.bench():
                        mate = c.a.members[x]
                        total_ovf += max(0, mate.hp + heal_amt - mate.maximum)
                        mate.heal(heal_amt)
                    foe_side = 1 - c.i
                    foe_team = c.b.teams[foe_side]
                    foe_bench = foe_team.bench()
                    if total_ovf > 0 and foe_bench:
                        amt = min(300, total_ovf // len(foe_bench))
                        if c.j == foe_side:
                            c.splash(amt)
                        else:
                            import pets
                            foe_pl = pets.get_plugin(c.g.info(foe_side)[0].name)
                            if not (foe_pl is not None and foe_pl.on_splash_intercept(c, amt)):
                                res = foe_team.bench_damage(amt, reduction=foe_team.front.defence.get('splash_reduction', 0))
                                c.log('波及', **res)
                                for slot, loss in res.get('losses', {}).items():
                                    if slot < len(c.g.spec[foe_side]):
                                        pl = pets.get_plugin(c.g.spec[foe_side][slot].name)
                                        if pl is not None:
                                            pl.on_bench_splash(c.g, foe_side, slot, c.g.spec[foe_side][slot], c.g.memory[foe_side][slot], loss)
                    m['zhanyi'] = max(1, m.get('zhanyi', 0) - 1)
                else:
                    m['zhanyi'] = max(1, m.get('zhanyi', 0) - 2)
        foe = c.b.teams[1 - c.i].front
        if c.p.talent == '碧水惊秋' and foe.hp * 2 <= foe.maximum:
            m['zhanyi'] = min(5, m.get('zhanyi', 0) + 1)
        if c.u.hp and m.get('zhanyi', 0) > 0:
            c.g.heal(c.i, m['zhanyi'], source='真实回血')

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('nuqi'):
            out.append('怒气 ' + str(mem['nuqi']))
        if mem.get('zhanyi'):
            out.append('战意 ' + str(mem['zhanyi']))
        if mem.get('fuying_stored'):
            out.append('扶影')
        if mem.get('local', {}).get('entry_immune'):
            out.append('入场免控')
        return out
