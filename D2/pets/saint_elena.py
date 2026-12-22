"""圣湮伊莱娜插件（4 魔力值·机械系·血脉：噬元械龙）。"""
import affinity
import rules215 as fx
from timing import pressure_cast
from pets.base import PetPlugin, cleanse, cleanse_status, reset

_SPECIAL_BONUS_TYPES = frozenset({'普通', '机械', '光', '神火', '神水', '神草'})
_NO_COUNTER_MARK_TYPES = frozenset({'机械', '普通', '光', '神火', '神水', '神草'})


def _reset_dual_atk(u, v):
    for subj in (u, v):
        for k in ('攻击', '魔攻'):
            if subj.stages.get(k, 0):
                subj.change(k, mode='reset', force=False)


class SaintElenaPlugin(PetPlugin):
    name = '圣湮伊莱娜'
    default_skills = (2433, 2434, 2437, 2435)
    skill_pool = (2433, 2434, 2437, 2436, 2435)
    self_target_skills = frozenset({2433})
    repeat_skills = {2434: 3}
    protected_skills = frozenset({2434})
    innate_immunities = frozenset({'寄生', '诅咒'})
    independent_skills = {}
    crest = (
        '#9cd3f5',
        '#2a4a6e',
        'M24 3 31 15 44 15 34 24 39 39 24 31 9 39 14 24 4 15 17 15ZM24 13A9 9 0 1 0 24 31A9 9 0 1 0 24 13Z',
    )
    skill_tips = {
        '壁立长云': '净化自身，回复 60% 最大精力并召唤铁壁 6 回合（成功则全技能 +1 PP，跳过析界成微）。6 回合免控免负面，受击前先回 40 精力。',
        '析界成微': '必中，首段计入血脉，净化、免控 3 回合，回已损 25%。铁壁且未受先手伤害时回自身 1 PP 并波及四回合，否则回其他技 1 PP。固伤 20 至 200，首段或精力降幅达上限 70% 时取自身已损 30%，其余取对手已损 20%。',
        '沉彩飞光': '必中。恐惧免疫则群删 1 PP。按敌物防与自身物攻 85% 比较增威或追加固伤。先手或锁定视物攻为 1 级，可叠加，后手群删 1 PP。新目标额外消耗 1 PP 持续 3 回合。',
        '天动地坼': '防控 1 回合，删最近技能 2 PP 并按自身异常与双方正面强化群删。铁壁成功回复首格（跳过析界）1 PP 与对应先手值精力，失败回已损 30%。锁定目标减疗 35% 四回合。未命中仅防控和重置双方双攻。',
        '烬灭响绝': '束缚失败永久锁定，成功且有其他异常或负面则斩杀，否则威力后追加已损 30% 固伤。命中才清正面与判驱逐，驱逐最多两次，免驱时禁疗 2 回合、回 30% 精力及全技 1 PP。',
    }

    def _cap_active(self, game, side, defender, mem):
        if not defender.awake:
            return False
        if mem.get('cap_triggers', 0) >= 4 and all(v == 0 for v in game.pp[side][game.battle.teams[side].active]):
            return False
        return True

    def _mark_power_bonus(self, mem, turn):
        attr_cnt = sum(1 for ready in mem.get('attr_marks', {}).values() if ready <= turn)
        counter_cnt = sum(1 for ready in mem.get('counter_marks', {}).values() if ready <= turn)
        return min(120, 20 * attr_cnt + 5 * counter_cnt)

    def _cap_power_bonus(self, mem):
        return min(140, 35 * mem.get('cap_triggers', 0))

    def _record_power_hit_marks(self, cast):
        slot_key = str(cast.d.active)
        hits = cast.l.setdefault('type_hits', {})
        hits[slot_key] = hits.get(slot_key, 0) + 1
        if hits[slot_key] < 3:
            return
        attr_marks = cast.m.setdefault('attr_marks', {})
        counter_marks = cast.m.setdefault('counter_marks', {})
        ready = cast.turn + 1
        for t in cast.v.types:
            attr_marks.setdefault(t, ready)
            if t not in _NO_COUNTER_MARK_TYPES:
                for ct in affinity.CHART[t][0].split():
                    counter_marks.setdefault(ct, ready)

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        # 己方离场由引擎清空 local。敌方离场也结束这次接触，但掠夺和锁定永久保留。
        loc = owner_mem['local']
        loc.pop('type_hits', None)
        for idx, skill in enumerate(owner_pet.skills):
            if skill.sid == 2437:
                loc.get('pressure_tasks', {}).pop(str(idx), None)

    def on_enter(self, game, side, old, turn):
        if old is None:
            return
        pet, mem = game.info(side)
        if not pet.awake:
            return
        sids = [s.sid for s in pet.skills]
        if 2433 in sids and 2436 in sids:
            bili_idx = sids.index(2433)
            if game.pp[side][game.battle.teams[side].active][bili_idx] <= 2:
                mem['local']['tiandong_passive_immune'] = True

    def is_immune(self, game, side, pet, mem, status):
        return bool(mem.get('local', {}).get('tiandong_passive_immune'))

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem['local']
        loc['seg_before_hp'] = game.battle.teams[side].front.hp
        active = self._cap_active(game, side, defender, mem)
        loc['elena_cap_active'] = active
        if active:
            cap = 350 if cap is None else min(cap, 350)
        return n, cap

    def on_segment_pre_hit(self, game, side, defender, mem, pre_events):
        if mem['local'].get('bili', -1) >= game.turn:
            gain = game.heal(side, 40)
            pre_events.append(dict(event='受击前回复', amount=gain))

    def on_segment_cap_keep(self, game, side, defender, mem, plan):
        if mem['local'].get('elena_cap_active'):
            return 1, 350
        return 0, None

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem['local']
        p = game.battle.teams[side].front
        is_enemy_skill = getattr(game, '_segment_enemy_skill', False)
        triggered = loc.pop('elena_cap_active', False) and defender.awake and result.get('after_shield', 0) > 350
        if triggered:
            mem['cap_triggers'] = mem.get('cap_triggers', 0) + 1
            result['elena_cap_triggers'] = mem['cap_triggers']
            if is_enemy_skill:
                pending = loc.pop('pending_cap_heals', 0) + 1
                if p.hp > 0:
                    gain = sum(game.heal(side, 60) for _ in range(pending))
                    result['elena_cap_heal'] = gain
                    result['hp_after_cap_heal'] = p.hp
            else:
                loc['pending_cap_heals'] = loc.get('pending_cap_heals', 0) + 1
                result['elena_cap_heal_deferred'] = True
        elif is_enemy_skill and loc.get('pending_cap_heals', 0) > 0:
            pending = loc.pop('pending_cap_heals', 0)
            if p.hp > 0:
                gain = sum(game.heal(side, 60) for _ in range(pending))
                result['elena_cap_heal'] = gain
                result['hp_after_cap_heal'] = p.hp
        loc.pop('seg_before_hp', None)
        if result.get('hp_loss', 0) > 0:
            loc['hp_reduced_turn'] = game.turn

    def on_check_certain(self, cast, certain):
        if cast.key == 2436 and cast.l.get('hp_reduced_turn') == cast.turn:
            return True
        return certain

    def on_attack_params(self, cast):
        if cast.key == 2437:
            locked = cast.i != cast.j and cast.d.active in cast.m.get('locked_targets', [])
            if locked and cast.first:
                return {'atk_stage_override': 2}
            if locked or cast.first:
                return {'atk_stage_override': 1}
        return {}

    def on_cast_before_script(self, cast, hit):
        cast.l['cast_hit'] = hit
        cast.l.pop('chencai_fixed', None)
        if cast.p.awake and cast.power > 0:
            cast.power += self._mark_power_bonus(cast.m, cast.turn) + self._cap_power_bonus(cast.m)

    def skill_2433(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 60 // 100)
        if c.field('铁壁', 6):
            c.restore(1)
        c.extend_sustain('immune', 6)
        c.extend_sustain('negative', 6)
        c.u.immune_down = True
        c.sustain('bili', 6)

    def skill_2434(self, c):
        if not c.follow:
            lost = c.u.maximum - c.u.hp
            splash = c.g.common_field() == '铁壁' and not c.g.hurt[c.i]
            dmg = max(20, min(200, lost * 30 // 100))
            c.strike(dmg)
            if c.p.awake and c.i != c.j:
                self._record_power_hit_marks(c)
            cleanse(c.u)
            c.extend_sustain('immune', 3)
            c.heal(lost * 25 // 100)
            c.l['xijie_splash'] = splash
            if splash:
                c.restore(1, slots=[c.k], allow_protected=True)
            else:
                c.restore(1, exclude=c.k)
        else:
            delta_loss = c.l.get('xijie_prev_hp', c.u.hp) - c.u.hp
            if delta_loss * 100 < c.u.maximum * 70:
                dmg = max(20, min(200, (c.v.maximum - c.v.hp) * 20 // 100))
            else:
                dmg = max(20, min(200, (c.u.maximum - c.u.hp) * 30 // 100))
            c.strike(dmg)
        if c.l.get('xijie_splash'):
            non_empty = sum(1 for v in c.own if v > 0)
            c.splash(dmg * 75 // 100 + 4 * non_empty)
        c.l['xijie_prev_hp'] = c.u.hp

    def skill_2437(self, c):
        res = c.g.apply_status(c.j, '恐惧', source=c.i)
        c.log('恐惧', result=res)
        if res == '免疫':
            c.delete(1)
        own_atk = fx.stat(c.u, c.p, '攻击')
        foe_def = fx.stat(c.v, c.q, '防御')
        if foe_def * 100 < own_atk * 85:
            c.power += c.v.maximum * 10 // 100
        else:
            c.l['chencai_fixed'] = foe_def * 20 // 100
        if not c.first:
            c.delete(1)
        peers = [c.g.info(jj)[1]['local'] for jj in (0, 1)]
        if str(c.k) not in c.l.get('pressure_tasks', {}):
            pressure_cast(c.l, c.k, [c.j, c.d.active], c.turn, 3, 3, '', True, peers=peers)

    def skill_2436(self, c):
        c.extend_sustain('immune', 1)
        # 最近实际发动的主动槽。先出手时可能仍是上一招，续段不覆盖它。
        if c.i != c.j and c.last is not None:
            c.delete(2, slots=[c.last])
        status_cnt = len(c.u.ticks)
        foe = c.b.teams[1 - c.i].front
        pos_total = sum(v for v in c.u.stages.values() if v > 0) + sum(v for v in foe.stages.values() if v > 0)
        del_pp = status_cnt + (pos_total + 2) // 3
        if del_pp > 0:
            c.delete(del_pp)
        if c.field('铁壁', 5):
            idx = 1 if c.p.skills[0].sid == 2434 else 0
            c.restore(1, slots=[idx])
            c.heal(c.p.skills[idx].priority)
        else:
            c.heal((c.u.maximum - c.u.hp) * 30 // 100)
        if c.i != c.j and c.d.active in c.m.get('locked_targets', []):
            c.v.modify(f'{c.i}/{c.a.active}/2436', '减疗', '全部', 35, 4)
        cleanse_status(c.u)
        _reset_dual_atk(c.u, c.v)

    def _apply_jinmie_bind(self, c, *, on_miss=False):
        res = c.g.apply_status(c.j, '束缚', source=c.i)
        c.log('束缚', result=res)
        if res not in ('已记录', '已保留', '已刷新'):
            if c.i != c.j:
                locked = c.m.setdefault('locked_targets', [])
                if c.d.active not in locked:
                    locked.append(c.d.active)
                    c.log('锁定', target=c.d.active)
            return
        has_neg = any(v < 0 for v in c.v.stages.values())
        has_other_status = any(k != '束缚' for k in c.v.ticks)
        if has_neg or has_other_status:
            c.power = 0
            c.strike(9999)
        elif on_miss:
            c.strike((c.v.maximum - c.v.hp) * 30 // 100)
        else:
            c.jinmie_after_damage = True

    def skill_2435(self, c):
        self._apply_jinmie_bind(c, on_miss=False)
        reset(c.v, False)

    def on_cast_miss(self, cast):
        if cast.key == 2436:
            cast.extend_sustain('immune', 1)
            _reset_dual_atk(cast.u, cast.v)
        elif cast.key == 2435:
            self._apply_jinmie_bind(cast, on_miss=True)

    def on_cast_after(self, c):
        fixed = c.l.pop('chencai_fixed', 0)
        if fixed and c.v.hp:
            c.strike(fixed)
        if getattr(c, 'jinmie_after_damage', False) and c.v.hp:
            c.strike((c.v.maximum - c.v.hp) * 30 // 100)
        if c.key == 2435 and c.i != c.j and c.v.hp > 0:
            if (
                c.m.get('jinmie_expel_tries', 0) < 2
                and c.v.types
                and all(t in c.m.get('attr_marks', {}) for t in c.v.types)
            ):
                c.m['jinmie_expel_tries'] = c.m.get('jinmie_expel_tries', 0) + 1
                res = c.b.expel(c.i, c.j)
                c.out['expel'] = res
                if res.get('immune'):
                    c.r['blocked'] = max(c.r.get('blocked', -1), c.turn + (1 if c.first else 2))
                    c.heal(c.u.maximum * 30 // 100)
                    c.restore(1, allow_protected=True)

    def on_cast_passive(self, c):
        if c.key in (2434, 2437, 2435):
            c.l.pop('tiandong_passive_immune', None)
        if c.s.category != '变化':
            single_cnt = sum(1 for q in c.g.spec[1 - c.i] if len(q.types) == 1)
            n = 20 + 4 * single_cnt
            foe = c.b.teams[1 - c.i].front
            special = bool(_SPECIAL_BONUS_TYPES.intersection(foe.types))
            if c.u.hp > 0:
                c.heal(2 * n if special else n)
            if c.l.get('cast_hit') and c.v.hp > 0:
                c.strike(3 * n if special else 2 * n)
            if c.i != c.j:
                self._record_power_hit_marks(c)

    def status_badges(self, game, side, slot, mem):
        out = []
        attr_cnt = len(mem.get('attr_marks', {}))
        counter_cnt = len(mem.get('counter_marks', {}))
        cap_cnt = mem.get('cap_triggers', 0)
        if attr_cnt:
            out.append(f'属性标记 {attr_cnt}')
        if counter_cnt:
            out.append(f'克制标记 {counter_cnt}')
        if cap_cnt:
            out.append(f'限伤次数 {cap_cnt}')
        if mem.get('local', {}).get('tiandong_passive_immune'):
            out.append('被动免控')
        return out

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        if foe_slot in owner_mem.get('locked_targets', []):
            return ['锁定']
        return []
