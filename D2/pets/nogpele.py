"""诺格佩勒插件（4 魔力值·神火系·单血脉：王权不落）。"""
from __future__ import annotations

import damage_core
import status_core
import rules215 as fx
from phases import restart_follow
from pets.base import PetPlugin, cleanse, cleanse_status, is_negative_immune


class NogpelePlugin(PetPlugin):
    name = '诺格佩勒'
    default_talent = 34
    default_skills = (2682, 2683, 2684, 2685)
    skill_pool = (2682, 2683, 2684, 2685, 2686)
    self_target_skills = frozenset({2682})
    independent_skills = {2683: ('效果',)}
    repeat_skills = {2683: 1}
    protected_skills = frozenset({2682})
    crest = (
        '#ff7b47',
        '#8c1d18',
        'M24 3L30 14L41 11L35 22L43 32L30 31L24 44L18 31L5 32L13 22L7 11L18 14ZM24 14L28 24L24 33L20 24Z',
    )
    skill_tips = {
        '乾明四至': '免疫异常并召唤风林火山 6 回合，回合内强化非神火减伤；首回合净化并按理智值回血、回其他技 PP，之后回满理智（连用 3 次清空）。',
        '羲庭伏波': '连续 2 回合，首回合无环境则 3 回合。首段按较高双攻（相等取物攻），续段改另一攻。新目标净化、回血免控，旧目标诅咒。未命中不阻断续段。',
        '若木凰仪': '必中。恐惧免疫时按排除本招和乾明后的首格及非首格余量回费，狂暴额外回本招。相同类型删 6 PP 并吸血，否则减疗。变化技逐格致盲，威力技降伤至任一方退场。',
        '绛明天墟': '物攻更高必中并删全技 1 PP；净化并强制重置自身强化、降敌物防（圣光锁强不算失败），失败召风林火山 3 回合并额外删 PP/增威/必暴；狂暴下威力吸血。',
        '金灯烛夜': '魔攻更高必中、删全技 1 PP 并魔攻上限提至 3；净化异常负面成功获 1 回合必闪并提魔攻；敌免负面时追固伤并删全技 1 PP；狂暴下威力吸血。',
    }

    def on_board_change(self, game, side, pet, mem, old_board, new_board, reason):
        # 只标记本次实际召出的场地，不追认入场前已有的天气或环境。
        if reason != 'cast' or not pet.awake or not game.battle.teams[side].front.hp:
            return
        for i, field in enumerate(new_board.sides):
            if field != old_board.sides[i] and field.name in ('暴晒', '风林火山'):
                game.enhanced_fields[i] = field.name

    def on_exit(self, game, side, exiting_slot, pet, mem):
        foe = game.info(1 - side)[1]['local']
        foe.pop('ruomu_down', None)

    @staticmethod
    def _sanity_slot(pet):
        for idx, s in enumerate(pet.skills):
            if s.sid == 2682:
                return idx
        return None

    def _sanity(self, game, side, pet, slot):
        idx = self._sanity_slot(pet)
        if idx is None:
            return 4
        return game.pp[side][slot][idx]

    def _is_berserk(self, game, side, pet, slot):
        return self._sanity(game, side, pet, slot) == 0

    def is_skill_immune(self, game, side, pet, mem, status):
        if status == '诅咒' and self._sanity_slot(pet) is not None:
            return True
        loc = mem.get('local', {})
        return self._is_berserk(game, side, pet, game.battle.teams[side].active) or (
            loc.get('xiting_later_immune') == game.turn
            and game.first == side
            and getattr(game, '_status_source', None) == 1 - side
        )

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        boosted = mem['local'].get('qianming_boost', -1) >= game.turn
        if not (defender.awake or boosted):
            return main, fixed, cap
        red = 40
        if boosted:
            red += 15 * self._sanity(game, side, defender, game.battle.teams[side].active)
        # 一个伤害段只扣一次。神火仅豁免威力部分，合并的固定部分仍可减免。
        if getattr(game, '_segment_element', '') != '神火':
            used = min(main, red)
            main -= used
            red -= used
        fixed = max(0, fixed - red)
        return main, fixed, cap

    def on_segment_rescue(self, game, side, defender, mem, saved):
        if not defender.awake or mem.get('revived'):
            return False
        mem['revived'] = True
        team = game.battle.teams[side]
        p = team.front
        for status in status_core.CONTROL:
            status_core.remove(p, status)
        p.deep_sleep = False
        p.hp = p.maximum
        mem['local']['invincible'] = game.turn
        idx = self._sanity_slot(defender)
        if idx is not None:
            target_pp = min(4, p.maximum % 10)
            cur = game.pp[side][team.active][idx]
            if target_pp != cur:
                game.change_pp(side, target_pp - cur, slots=[idx], member=team.active, allow_protected=True, ignore_half=True)
        return True

    def on_post_follow_clear(self, cast):
        if not cast.follow and cast.s.sid != 2682:
            idx = self._sanity_slot(cast.p)
            if idx is not None and cast.own[idx] > 0:
                cast.g.change_pp(cast.i, -1, slots=[idx], allow_protected=True)

    def on_attack_params(self, cast):
        params = {}
        if (
            cast.p.awake
            and cast.s.element != '神火'
            and (self._is_berserk(cast.g, cast.i, cast.p, cast.a.active) or cast.m.get('revived'))
        ):
            params['skill_element'] = '神火'
        if cast.s.sid == 2683:
            params['force_magic'] = (cast.p.magic > cast.p.attack) != cast.follow
        return params

    def on_check_certain(self, cast, certain):
        if cast.s.sid == 2685 and cast.p.attack > cast.p.magic:
            return True
        if cast.s.sid == 2686 and cast.p.magic > cast.p.attack:
            return True
        return certain

    def skill_2682(self, c):
        cleanse(c.u)
        remaining = c.own[c.k]
        streak = (c.l.get('qianming_streak', 0) + 1) if c.l.get('previous_cast') == c.k else 1
        c.l['qianming_streak'] = streak

        pct = max(10, 20 * (3 - remaining))
        amt = c.u.maximum * pct // 100
        if remaining >= 2:
            amt += (c.u.maximum - c.u.hp) * 25 // 100
        c.heal(amt)

        if remaining <= 1:
            c.restore(1, exclude=c.k)
        if remaining == 0:
            power_slots = [idx for idx, s in enumerate(c.p.skills) if s.category != '变化']
            if power_slots:
                target = min(power_slots, key=lambda idx: (c.own[idx], idx))
                c.restore(1, slots=[target])
                c.g.heal(c.i, c.p.skills[target].priority, source='真实回血')

        c.extend_sustain('immune', 6)
        c.sustain('qianming_boost', 6)
        c.field('风林火山', 6)
        if streak >= 3:
            if c.own[c.k] > 0:
                c.g.change_pp(c.i, -c.own[c.k], slots=[c.k], allow_protected=True)
            c.l['qianming_streak'] = 0
        else:
            need = c.s.pp - c.own[c.k]
            if need > 0:
                c.restore(need, slots=[c.k], allow_protected=True, ignore_half=True)

    def skill_2683(self, c):
        if not c.follow:
            step = 1
            c.l['xiting_step'] = 1
            if not c.g.fields.environment.active:
                restart_follow(c.l, c.k, 2)
        else:
            step = c.l.get('xiting_step', 1) + 1
            c.l['xiting_step'] = step

        c.l['xiting_later_immune'] = c.turn

        if step == 1:
            pos_atk = max(0, c.u.stages.get('攻击', 0)) + max(0, c.u.stages.get('魔攻', 0))
            sv = self._sanity(c.g, c.i, c.p, c.a.active)
            c.power += max(0, 40 - 10 * sv - 10 * pos_atk)
            targets = c.m.setdefault('xiting_targets', [])
            if c.i != c.j and c.d.active not in targets:
                targets.append(c.d.active)
                cleanse_status(c.u)
                c.heal(c.u.maximum * 30 // 100)
                c.extend_sustain('immune', 2)
            else:
                c.status('诅咒')
            for k in ('攻击', '魔攻'):
                if c.v.stages.get(k, 0) > 0:
                    c.v.change(k, mode='reset', force=False)
        elif step == 2:
            for k, v in list(c.v.stages.items()):
                if k not in ('攻击', '魔攻') and v > 0:
                    c.v.change(k, mode='reset', force=False)
            c.field('风林火山', 5)
        else:
            for k, v in list(c.v.stages.items()):
                if v < 0:
                    c.v.change(k, mode='reset', force=False)
            c.field('暴晒', 5)

    def skill_2684(self, c):
        c.field('暴晒', 6)
        prev = c.l.get('previous_cast')
        prev_skill = c.p.skills[prev] if prev is not None else None
        if prev_skill is None or prev_skill.category != '变化':
            res = c.g.apply_status(c.j, '恐惧', source=c.i)
            c.log('恐惧', result=res)
            if res == '免疫':
                slots = [i for i, s in enumerate(c.p.skills) if s.sid not in (2682, 2684)]
                if any(c.own[i] == 0 for i in slots[1:]):
                    c.restore(1, slots=slots)
                elif slots:
                    c.restore(2, slots=slots[:1])
            if self._is_berserk(c.g, c.i, c.p, c.a.active):
                c.restore(1, slots=[c.k])

        foe_slot = c.g.selected[c.j]
        if foe_slot is not None:
            foe_is_status = c.q.skills[foe_slot].category == '变化'
            if prev_skill is not None and (prev_skill.category == '变化') == foe_is_status:
                changes = c.g.change_pp(c.j, -6, slots=[foe_slot])
                removed = -changes.get(foe_slot, {}).get('actual', 0)
                if removed > 0:
                    c.strike(35 * removed)
                    c.heal(35 * removed)
            else:
                c.v.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 25, 3)
            if foe_is_status:
                blind = c.n.setdefault('blind', {})
                blind_self = c.n.setdefault('blind_self_slots', {})
                for idx, s in enumerate(c.q.skills):
                    if s.category == '变化':
                        blind[str(idx)] = 3
                        blind_self[str(idx)] = 3
            else:
                neg_depth = max((abs(v) for v in c.u.stages.values() if v < 0), default=0)
                sv = self._sanity(c.g, c.i, c.p, c.a.active)
                pct = min(40, max(0, 40 + 10 * neg_depth - 10 * sv))
                c.r.setdefault('ruomu_down', {})[str(foe_slot)] = (pct, c.turn + 2)

    def skill_2685(self, c):
        del_total = 0
        if c.p.attack > c.p.magic:
            c.delete(1)
            del_total += 1

        weight = cleanse_status(c.u)
        for k, level in list(c.u.stages.items()):
            if c.u.locked or k in c.u.locks or k in c.u.holy_locks:
                continue
            row = c.u.change(k, mode='reset', force=True)
            if level and not row['new']:
                weight += abs(level) * (1 if k in ('攻击', '魔攻') else 2)
        if weight:
            c.delete(1)
            del_total += 1
        foe_pos = sum(v for v in c.v.stages.values() if v > 0)
        drop_n = min(3, max(1, weight, foe_pos))

        row = c.v.change('防御', -drop_n, force=False)
        holy_locked = (row['reason'] == '锁强' and '防御' in c.v.holy_locks)
        failed = (row['new'] == row['old']) and not holy_locked
        if failed:
            c.field('风林火山', 3)
            if del_total < 2:
                c.delete(1)
                del_total += 1
            if drop_n == 1:
                c.power += 10
            elif drop_n >= 2:
                c.out['force_crit'] = True

    def skill_2686(self, c):
        mag_higher = c.p.magic > c.p.attack
        cap = 3 if mag_higher else 1
        if mag_higher:
            c.delete(1)
        bonus = cleanse_status(c.u)
        bonus += sum(max(0, row['new'] - row['old']) for row in c.u.cleanse_down(force=True))
        if c.u.stages.get('魔攻', 0) < cap:
            c.u.change('魔攻', 1, cap_stage=cap)
        if bonus:
            c.sustain('dodge', 1)
            if c.u.stages.get('魔攻', 0) < 3:
                c.u.change('魔攻', bonus, cap_stage=3)
        c.l['jindeng_foe_imm_neg'] = is_negative_immune(c.v, c.r, c.turn)

    def on_cast_after(self, c):
        sid = c.s.sid
        if sid == 2683 and c.output > 0:
            amt = min(50, c.output)
            targets = [x for x in c.d.bench() if c.d.members[x].hp * 100 > c.d.members[x].maximum * 60]
            if targets:
                c.splash(amt, targets=targets)
        elif sid in (2685, 2686):
            if self._is_berserk(c.g, c.i, c.p, c.a.active) and c.output > 0:
                c.heal(min(180, c.output * 35 // 100))
            if sid == 2686 and c.l.pop('jindeng_foe_imm_neg', False) and c.v.hp > 0:
                from rules28 import field_damage
                stats = damage_core.inputs(c.s, c.p, c.q, c.u, c.v, use_magic=True)
                aff = fx.skill_affinity(c.u, c.v, c.s, c.g.common_field())
                trace = damage_core.formula(c.s, c.p.level, 20, stats, aff.multiplier, 100, False, 100)
                dmg = field_damage(
                    trace['result'], c.g.common_field(), '神火', c.u, c.v,
                    physical=False, effective=aff.multiplier > 1, first=c.first,
                )
                c.strike(dmg, skill_element='神火')
                c.delete(1)

    def status_badges(self, game, side, slot, mem):
        badges = []
        pet = game.spec[side][slot]
        if self._sanity_slot(pet) is not None:
            sv = self._sanity(game, side, pet, slot)
            badges.append(f'理智x{sv}')
            if sv == 0:
                badges.append('狂暴')
        if mem.get('revived'):
            badges.append('复生')
        return badges


PLUGIN = NogpelePlugin()
