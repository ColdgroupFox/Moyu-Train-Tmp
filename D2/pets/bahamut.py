"""巴哈姆特插件（5 魔力值·武系·双血脉：彻甲 / 寸劲）。"""
from math import ceil
from phases import restart_follow
from pets.base import PetPlugin, positive, cleanse

_SAME_TYPE_ALIAS = {'火': '神火', '水': '神水', '草': '神草'}


class BahamutPlugin(PetPlugin):
    miasma_self_boost = True
    name = '巴哈姆特'
    default_talent = 78
    default_skills = (3267, 3268, 3270, 3269)
    skill_pool = (3267, 3268, 3270, 3269, 3271)
    self_target_skills = frozenset({3267})
    innate_immunities = frozenset({'恐惧', '束缚'})
    crest = (
        '#f2b749',
        '#8c3d10',
        'M24 4 31 15 44 12 37 25 43 38 29 34 24 44 19 34 5 38 11 25 4 12 17 15ZM24 14 18 24 24 34 30 24Z',
    )
    skill_tips = {
        '山止川行': '净化并回复 50% 最大精力，免疫异常并召唤化境 6 回合，屏蔽非武系装备命中/闪避/暴击/抗暴并免疫百分比减疗。',
        '气蕴沧溟': '连续 2~5 回合。首回合按已损精力的 25% 回血，最少 40、最多 150。续段保留实测满血起手的最低回复与追伤。',
        '飞霰流虹': '根据被罡气标记敌宠数提升威力，删敌全技能 PP 并回己其他技能 PP，净化自身并按项数回血，近两次 PP 差≥2 额外删 PP。',
        '腾蛟游龙': '必中。按对手最大精力增威，诅咒并删本回合技能 3PP，威力前倒置负面，威力后回血；溢出则追加多段固伤。',
        '沐日逐光': '必中。山止川行期间先手提升，免疫并反制后手异常，先手额外发动 2 回合，后手按所受先手威力伤害提升威力。',
    }

    @staticmethod
    def _target_layers(mem, foe_slot):
        return mem.get('gangqi_targets', {}).get(str(foe_slot), 0)

    @staticmethod
    def _injected_total(mem):
        return sum(mem.get('gangqi_targets', {}).values())

    @staticmethod
    def _stamped_count(mem):
        return sum(1 for v in mem.get('gangqi_targets', {}).values() if v > 0)

    @staticmethod
    def _same_element(skill_el, foe_types):
        if skill_el in foe_types:
            return True
        alias = _SAME_TYPE_ALIAS.get(skill_el)
        return bool(alias and alias in foe_types)

    def _inject_gangqi(self, cast):
        m = cast.m
        if not cast.p.awake or cast.i == cast.j or m.get('gangqi', 0) <= 0:
            return
        targets = m.setdefault('gangqi_targets', {})
        key = str(cast.d.active)
        cap = 2 if cast.p.talent == '彻甲' else 1
        cur = targets.get(key, 0)
        if cur >= cap:
            return
        # 同系直接打入，不额外推进非同系的二次计数。
        if not self._same_element(cast.s.element, cast.v.types):
            counts = m.setdefault('attack_counts', {})
            counts[key] = (counts.get(key, 0) + 1) % 2
            if counts[key]:
                return
        m['gangqi'] -= 1
        targets[key] = cur + 1
        cast.log('打入罡气', target=cast.d.active, layers=targets[key], left=m['gangqi'])
        if cast.p.talent == '寸劲' and targets[key] >= 1:
            cast.n['crit_damage_mult'] = 50
            cast.n['cunjin'] = {
                'owner': [cast.i, cast.a.active],
                'taken': 20,
                'dealt': 20,
                'vs_taken': 40,
                'vs_dealt': 40,
            }

    def on_enter(self, game, side, old, turn):
        pet, m = game.info(side)
        if not pet.awake:
            return
        if not m.get('gangqi_init'):
            m['gangqi_init'] = True
            m['gangqi'] = 6
            m['gangqi_targets'] = {}
            m['attack_counts'] = {}
        if m.pop('chejia_exit_shield', False) and pet.talent == '彻甲':
            u = game.battle.teams[side].front
            u.give_shield((u.maximum - u.hp) * 30 // 100)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        mem.pop('attack_counts', None)
        if not pet.awake or pet.talent != '彻甲':
            return
        u = game.battle.teams[side].members[exiting_slot]
        if not u.hp:
            return
        foe_slot = game.battle.teams[1 - side].active
        if self._target_layers(mem, foe_slot) >= 2:
            mem['chejia_exit_shield'] = True

    def on_order(self, game, side, first, subject, pet, mem):
        sel = game.selected[side]
        if sel is not None and pet.skills[sel].category != '变化':
            mem.get('local', {}).pop('tengjiao_prio', None)

    def priority_bonus(self, game, side, pet, mem, skill):
        loc = mem.get('local', {})
        bonus = loc.get('tengjiao_prio', 0) if skill.category != '变化' else 0
        if skill.sid == 3271 and loc.get('shanzhi', -1) >= game.turn:
            injected = self._injected_total(mem)
            bonus += min(2, ceil(injected / 2))
        return bonus

    def is_skill_immune(self, game, side, pet, mem, status):
        loc = mem.get('local', {})
        if loc.get('muri_immune_turn') == game.turn and game.first == side and getattr(game, '_status_source', None) == 1 - side:
            return True
        if pet.awake and loc.get('gangqi_immune', -1) >= game.turn:
            return True
        return False

    def on_immune_block(self, game, side, pet, mem, status):
        loc = mem.get('local', {})
        src = getattr(game, '_status_source', None)
        if src == 1 - side and loc.get('muri_immune_turn') == game.turn and game.first == side:
            game.change_pp(side, 1)
            foe_sel = game.selected[1 - side]
            if foe_sel is not None:
                game.change_pp(1 - side, -1, slots=[foe_sel])

    def suppress_gear_stats(self, cast):
        return (
            cast.g.common_field() == '化境'
            and (
                cast.l.get('shanzhi', -1) >= cast.turn
                or cast.r.get('shanzhi', -1) >= cast.turn
            )
        )

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side == target_side:
            up = 5 * mem.get('gangqi', 0) if pet.awake else 0
            imm = mem.get('local', {}).get('shanzhi', -1) >= game.turn
            return up, 0, imm
        if not pet.awake:
            return 0, 0, False
        foe_slot = game.battle.teams[target_side].active
        return 0, 5 * self._target_layers(mem, foe_slot), False

    def on_heal_overflow(self, game, side, pet, mem, overflow_amount, source):
        if not pet.awake or overflow_amount <= 0:
            return
        gangqi = mem.get('gangqi', 0)
        cap = 7 * game.battle.teams[side].front.maximum * gangqi // 100
        if cap <= 0:
            return
        p = game.battle.teams[side].front
        if p.shield < cap:
            p.shield = min(cap, p.shield + overflow_amount)

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if not defender.awake:
            return n, cap
        p = game.battle.teams[side].front
        loc = mem.get('local', {})
        shield_red = 50 if p.shield > 0 else 0
        qiyun = loc.get('qiyun_reduce')
        qiyun_red = qiyun[1] if (qiyun and qiyun[0] == game.turn and getattr(game, '_segment_enemy', False)) else 0
        red = max(shield_red, qiyun_red)
        if red:
            n = n * (100 - red) // 100
        return n, cap

    def on_attack_params(self, cast):
        if cast.p.awake and cast.i != cast.j and self._target_layers(cast.m, cast.d.active) > 0:
            return {'atk_ignore_negative': True, 'ignore_positive': True}
        return {}

    def on_defend_params(self, cast):
        if not cast.q.awake or cast.i == cast.j:
            return {}
        layers = self._target_layers(cast.n, cast.a.active)
        if layers <= 0:
            return {}
        out = {'atk_ignore_positive': True, 'def_ignore_negative': True}
        if cast.q.talent == '彻甲' and layers >= 2:
            out['neutral_attack'] = True
        return out

    def on_attack_scale(self, cast):
        if cast.p.awake and cast.i != cast.j and not cast.follow:
            layers = self._target_layers(cast.m, cast.d.active)
            if layers > 0:
                cast.scale = cast.scale * (100 + 50 * layers) // 100

    def on_check_certain(self, cast, certain):
        if cast.key == 3268 and not cast.follow:
            return True
        if cast.key == 3270 and (
            (cast.i != cast.j and self._target_layers(cast.m, cast.d.active) > 0)
            or self._injected_total(cast.m) >= 5
        ):
            return True
        return certain

    def _try_inject_gangqi(self, cast):
        if getattr(cast, '_gangqi_injected', False):
            return
        if not cast.p.awake or cast.i == cast.j:
            return
        if not cast.follow and cast.s.targets_enemy and cast.v.hp and not getattr(cast, 'gangqi_revived', False):
            cast._gangqi_injected = True
            self._inject_gangqi(cast)

    def on_cast_before_script(self, cast, hit):
        cast._gangqi_injected = False
        pre_layers = self._target_layers(cast.m, cast.d.active) if cast.i != cast.j else 0
        cast.l['pre_foe_layers'] = pre_layers
        if cast.key == 3270 and not cast.follow:
            # 召场检查出招前已有的罡气，本次攻击打入的层数留给后续结算。
            cast.feixian_marked = pre_layers > 0
            prev_pp = cast.m.get('feixian_last_pp')
            cur_pp = cast.own[cast.k]
            cast.l['feixian_delta_ge2'] = prev_pp is not None and (prev_pp - cur_pp) >= 2
            cast.m['feixian_last_pp'] = cur_pp
        if pre_layers and cast.p.awake and cast.s.category != '变化':
            cast.sustain('gangqi_immune', 1)

    def on_strike_post(self, cast, result, power):
        if result.get('substitute') == '假死复活':
            cast.gangqi_revived = True

    def on_post_follow_clear(self, cast):
        # 在技能脚本、伤害、追伤和回复结算之后兜底打入（已打入则跳过）。自动续段只可回收。
        if not cast.p.awake or cast.i == cast.j:
            return
        if cast.v.hp and not getattr(cast, 'gangqi_revived', False):
            self._try_inject_gangqi(cast)
            return
        reclaimed = cast.m.get('gangqi_targets', {}).pop(str(cast.d.active), 0)
        if reclaimed:
            cast.m['gangqi'] = min(6, cast.m.get('gangqi', 0) + reclaimed)
            if cast.n.get('cunjin', {}).get('owner') == [cast.i, cast.a.active]:
                cast.n.pop('cunjin', None)
                cast.n.pop('crit_damage_mult', None)
            cast.log('回收罡气', amount=reclaimed, total=cast.m['gangqi'])

    def skill_3267(self, c):
        c.protect(6, 50)
        c.field('化境', 6)
        c.sustain('shanzhi', 6)

    def skill_3268(self, c):
        if c.first and c.p.awake:
            c.l['qiyun_reduce'] = [c.turn, 10 * c.m.get('gangqi', 0)]
        if not c.follow:
            injected = self._injected_total(c.m)
            total_turns = min(5, 2 + injected)
            if total_turns > 1:
                restart_follow(c.l, c.k, total_turns - 1)
            if '冰' in c.v.types:
                c.status('恐惧')
            elif c.immune('恐惧'):
                c.status('冰冻')
            else:
                c.status(c.g.rng.choice(('冰冻', '恐惧')))
            c.extend_sustain('immune', 4)
            low_hp = c.u.hp * 2 <= c.u.maximum
            c.l['qiyun_low'] = low_hp
            raw = (c.u.maximum - c.u.hp) // 4
            c.heal(min(150, max(40, raw)))
            # 满血开招仍有续段。保留首段下限和固伤取值，续段回复重新计算当时的增疗。
            c.l['qiyun_heal'] = max(40, raw)
            c.l['qiyun_fixed'] = c.g.last_heal_effective if raw < 40 else raw
            if low_hp:
                c.restore(2, exclude=c.k)
            else:
                power_slots = [idx for idx, s in enumerate(c.p.skills) if s.category != '变化']
                if power_slots:
                    target_slot = min(power_slots, key=lambda idx: (c.own[idx], idx))
                    c.restore(2, slots=[target_slot])
        else:
            qheal = c.l.get('qiyun_heal', 0)
            if qheal:
                c.strike(c.l['qiyun_fixed'])
                c.heal(qheal)
            if c.l.get('qiyun_low'):
                injected = self._injected_total(c.m)
                dmg = 20 * injected
                if dmg:
                    targets = c.m.get('gangqi_targets', {})
                    hits = 0
                    if targets.get(str(c.d.active), 0) > 0 and c.v.hp:
                        c.strike(dmg)
                        hits += 1
                    bench_slots = [x for x in c.d.bench() if targets.get(str(x), 0) > 0]
                    if bench_slots:
                        alive_before = {x for x in bench_slots if c.d.members[x].hp > 0}
                        res = c.d.bench_damage(dmg, targets=bench_slots)
                        c.log('定向固伤', **res)
                        hits += len(bench_slots)
                        if c.p.awake:
                            for x in alive_before:
                                if not c.d.members[x].hp:
                                    reclaimed = targets.pop(str(x), 0)
                                    if reclaimed:
                                        c.m['gangqi'] = min(6, c.m.get('gangqi', 0) + reclaimed)
                                        fmem = c.g.memory[c.j][x]
                                        if fmem.get('cunjin', {}).get('owner') == [c.i, c.a.active]:
                                            fmem.pop('cunjin', None)
                                            fmem.pop('crit_damage_mult', None)
                                        c.log('回收罡气', amount=reclaimed, total=c.m['gangqi'])
                    if hits:
                        c.heal(dmg * hits)

    def skill_3270(self, c):
        cur_layers = self._target_layers(c.m, c.d.active) if c.i != c.j else 0
        stamped = self._stamped_count(c.m)
        c.power += min(200, (10 + 35 * cur_layers) * stamped)
        c.delete(1)
        c.restore(1, exclude=c.k)
        if getattr(c, 'feixian_marked', cur_layers > 0):
            c.field('化境', 4)
        status_cnt = len(c.u.ticks)
        neg_cnt = sum(1 for v in c.u.stages.values() if v < 0)
        if status_cnt or neg_cnt:
            cleanse(c.u)
            c.heal(50 * (1 + status_cnt + neg_cnt))
        if c.l.pop('feixian_delta_ge2', False):
            c.delete(1)
            c.g.heal(c.i, 10, source='真实回血')

    def skill_3269(self, c):
        c.power += min(165, c.v.maximum * 10 // 100)
        c.status('诅咒')
        foe_sel = c.g.selected[c.j]
        if foe_sel is not None:
            c.delete(3, [foe_sel])
        for k, n in list(c.u.stages.items()):
            if n < 0:
                c.u.change(k, mode='invert')

    def skill_3271(self, c):
        c.l['muri_immune_turn'] = c.turn
        if not c.follow:
            if c.i != c.j and c.l.get('pre_foe_layers', 0) > 0:
                other_power = [idx for idx, s in enumerate(c.p.skills) if idx != c.k and s.category != '变化']
                if other_power:
                    c.restore(1, slots=other_power)
            if c.first:
                restart_follow(c.l, c.k, 2)
            else:
                c.power += min(180, c.g.hurt_power[c.i] * 35 // 100)

    def on_cast_miss(self, cast):
        if cast.key == 3270 and cast.l.pop('feixian_delta_ge2', False):
            cast.delete(1)
            cast.g.heal(cast.i, 10, source='真实回血')

    def on_cast_after(self, c):
        self._try_inject_gangqi(c)
        layers = self._target_layers(c.m, c.d.active) if c.i != c.j else 0
        if c.key == 3270 and c.out.get('base_power', 0) > 0:
            c.strike(min(200, c.output * 15 // 100 + 35 * layers))
        elif c.key == 3269 and c.out.get('base_power', 0) > 0:
            heal_amt = min(200, c.output * 25 // 100 + 35 * layers)
            c.heal(heal_amt)
            ovf = getattr(c.g, 'last_heal_overflow', 0)
            if ovf > 0 and layers > 0:
                seg_dmg = min(120, ovf // 2 + 35 * layers)
                for _ in range(layers):
                    if not c.v.hp:
                        break
                    c.strike(seg_dmg, bypass=True)
            elif ovf == 0:
                foe_sel = c.g.selected[c.j]
                if foe_sel is not None:
                    c.delete(1, [foe_sel])
            if 0 in c.enemy:
                c.l['tengjiao_prio'] = 1
                c.g.heal(c.i, 10, source='真实回血')
        pre_layers = c.l.get('pre_foe_layers', layers)
        if not c.follow and c.p.awake and c.s.category != '变化' and pre_layers > 0 and c.i != c.j:
            if c.p.talent == '彻甲' and pre_layers >= 2:
                c.heal(40)

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('gangqi'):
            out.append('罡气 ' + str(mem['gangqi']))
        injected = self._injected_total(mem)
        if injected:
            out.append('已打罡气 ' + str(injected))
        if mem.get('chejia_exit_shield'):
            out.append('彻甲蓄盾')
        return out

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        out = []
        layers = self._target_layers(owner_mem, foe_slot)
        if layers:
            out.append('被打入罡气 ' + str(layers))
        if game.memory[foe_side][foe_slot].get('cunjin'):
            out.append('寸劲')
        return out
