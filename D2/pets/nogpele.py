"""诺格佩勒插件（4 魔力值·神火系·单血脉：王权不落）。"""
from __future__ import annotations

import damage_core
import pp_core
import rules215 as fx
from operations import notify
from phases import restart_follow
from pets.base import PetPlugin, cleanse


class NogpelePlugin(PetPlugin):
    name = '诺格佩勒'
    default_talent = 34
    default_skills = (2682, 2683, 2684, 2685)
    skill_pool = (2682, 2683, 2684, 2685, 2686)
    self_target_skills = frozenset({2682})
    independent_skills = {2683: ('效果',)}
    repeat_skills = {2683: 1}
    protected_skills = frozenset({2682})
    innate_immunities = frozenset({'诅咒'})
    crest = (
        '#ff7b47',
        '#8c1d18',
        'M24 3L30 14L41 11L35 22L43 32L30 31L24 44L18 31L5 32L13 22L7 11L18 14ZM24 14L28 24L24 33L20 24Z',
    )
    skill_tips = {
        '乾明四至': '免疫异常并召唤风林火山 6 回合，回合内强化非神火减伤；首回合净化并按理智值回血、回其他技 PP，之后回满理智（连用 3 次清空）。',
        '羲庭伏波': '连续 2 回合（首回合无环境则 3 回合），miss 仍生效；首回合增威、新目标回血免控/旧目标诅咒；魔攻高于物攻按魔攻算；波及高血队友并免疫后手异常；逐回合重置敌强化并召风林火山/暴晒。',
        '若木凰仪': '必中。召唤暴晒 6 回合，上回合非变化技则恐惧对手（免疫回 PP，狂暴回全技）；按双方技能类型同异删 6 PP 固伤回血或降疗，变化技致盲 3 次、威力技降伤。',
        '绛明天墟': '物攻更高必中并删全技 1 PP；净化并强制重置自身强化、降敌物防（圣光锁强不算失败），失败召风林火山 3 回合并额外删 PP/增威/必暴；狂暴下威力吸血。',
        '金灯烛夜': '魔攻更高必中、删全技 1 PP 并魔攻上限提至 3；净化异常负面成功获 1 回合必闪并提魔攻；敌免负面时追固伤并删全技 1 PP；狂暴下威力吸血。',
    }

    @staticmethod
    def _mark_enhanced_field(c, name):
        if c.routed:
            c.g.enhanced_fields[c.i] = name
        else:
            c.g.enhanced_fields = [name, name]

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
        return pet.awake and self._sanity(game, side, pet, slot) == 0

    def is_immune(self, game, side, pet, mem, status):
        return self._sanity(game, side, pet, game.battle.teams[side].active) == 0

    def is_skill_immune(self, game, side, pet, mem, status):
        loc = mem.get('local', {})
        return (
            loc.get('xiting_later_immune') == game.turn
            and game.first == side
            and getattr(game, '_status_source', None) == 1 - side
        )

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if defender.awake and main > 0:
            el = getattr(game, '_segment_element', '')
            if el and el != '神火':
                sv = self._sanity(game, side, defender, game.battle.teams[side].active)
                red = 40 + 15 * sv if mem.get('local', {}).get('qianming_boost', -1) >= game.turn else 40
                main = max(0, main - red)
        return main, fixed, cap

    def on_segment_rescue(self, game, side, defender, mem, saved):
        if not defender.awake or mem.get('revived'):
            return False
        mem['revived'] = True
        team = game.battle.teams[side]
        p = team.front
        p.hp = p.maximum
        mem['local']['invincible'] = game.turn
        idx = self._sanity_slot(defender)
        if idx is not None:
            target_pp = min(4, p.maximum % 10)
            cur = game.pp[side][team.active][idx]
            if target_pp != cur:
                game.change_pp(side, target_pp - cur, slots=[idx], member=team.active, allow_protected=True, ignore_half=True)
        return True

    def on_cast_before_script(self, cast, hit):
        if cast.p.awake and cast.s.sid != 2682:
            idx = self._sanity_slot(cast.p)
            if idx is not None and cast.own[idx] > 0:
                cast.g.change_pp(cast.i, -1, slots=[idx], allow_protected=True)

    def on_attack_params(self, cast):
        params = {}
        if (
            cast.p.awake
            and cast.s.element == '火'
            and (self._is_berserk(cast.g, cast.i, cast.p, cast.a.active) or cast.m.get('revived'))
        ):
            params['skill_element'] = '神火'
        if cast.s.sid == 2683 and cast.p.magic > cast.p.attack:
            params['force_magic'] = True
        return params

    def on_check_certain(self, cast, certain):
        if cast.s.sid == 2685 and cast.p.attack > cast.p.magic:
            return True
        if cast.s.sid == 2686 and cast.p.magic > cast.p.attack:
            return True
        return certain

    def skill_2682(self, c):
        c.extend_sustain('immune', 6)
        if c.field('风林火山', 6) and c.p.awake:
            self._mark_enhanced_field(c, '风林火山')
        c.sustain('qianming_boost', 6)
        cleanse(c.u)
        s_val = max(0, c.l.get('last_pay_before', c.own[c.k] + 1) - int(c.l.get('last_pay_extra', False)))
        streak = (c.l.get('qianming_streak', 0) + 1) if c.l.get('previous_cast') == c.k else 1
        c.l['qianming_streak'] = streak

        pct = max(10, 80 - 20 * s_val)
        amt = c.u.maximum * pct // 100
        if s_val >= 3:
            amt += (c.u.maximum - c.u.hp) * 25 // 100
        c.heal(amt)

        if s_val <= 2:
            c.restore(1, exclude=c.k)
        if s_val <= 1:
            power_slots = [idx for idx, s in enumerate(c.p.skills) if s.category != '变化']
            if power_slots:
                target = min(power_slots, key=lambda idx: (c.own[idx], idx))
                c.restore(1, slots=[target])
                c.g.heal(c.i, c.p.skills[target].priority, source='真实回血')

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
                c.heal(c.u.maximum * 30 // 100)
                c.extend_sustain('immune', 2)
            else:
                c.status('诅咒')
            for k in ('攻击', '魔攻'):
                if c.v.stages.get(k, 0) > 0:
                    c.v.change(k, mode='reset', force=False)
        elif step == 2:
            if c.field('风林火山', 5) and c.p.awake:
                self._mark_enhanced_field(c, '风林火山')
            for k, v in list(c.v.stages.items()):
                if k not in ('攻击', '魔攻') and v > 0:
                    c.v.change(k, mode='reset', force=False)
        else:
            if c.field('暴晒', 5) and c.p.awake:
                self._mark_enhanced_field(c, '暴晒')
            for k, v in list(c.v.stages.items()):
                if v < 0:
                    c.v.change(k, mode='reset', force=False)

    def skill_2684(self, c):
        if c.field('暴晒', 6) and c.p.awake:
            self._mark_enhanced_field(c, '暴晒')
        prev = c.l.get('previous_cast')
        prev_skill = c.p.skills[prev] if prev is not None else None
        if prev_skill is None or prev_skill.category != '变化':
            res = c.g.apply_status(c.j, '恐惧', source=c.i)
            c.log('恐惧', result=res)
            if res == '免疫':
                if self._is_berserk(c.g, c.i, c.p, c.a.active):
                    c.restore(1)
                else:
                    if any(idx != c.k and c.own[idx] == 0 for idx in range(len(c.own))):
                        c.restore(1, exclude=c.k)
                    else:
                        for idx, s in enumerate(c.p.skills):
                            if idx != c.k and not pp_core.protected_slot(s.sid, idx, c.u.defence) and c.own[idx] < s.pp:
                                c.restore(2, slots=[idx])
                                break

        foe_slot = c.g.selected[c.j]
        if foe_slot is not None:
            foe_is_status = c.q.skills[foe_slot].category == '变化'
            if prev_skill is not None:
                if (prev_skill.category == '变化') == foe_is_status:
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

        st_cnt = len(c.u.ticks)
        if '睡眠' in c.u.ticks:
            c.u.deep_sleep = False
        c.u.ticks.clear()
        atk_abs = abs(c.u.stages.get('攻击', 0)) + abs(c.u.stages.get('魔攻', 0))
        other_abs = sum(abs(v) for k, v in c.u.stages.items() if k not in ('攻击', '魔攻'))
        for k in list(c.u.stages):
            c.u.change(k, mode='reset', force=True)

        cleanse_ok = (st_cnt > 0 or atk_abs + other_abs > 0)
        if cleanse_ok:
            if del_total < 2:
                c.delete(1)
                del_total += 1
            drop_n = min(3, max(1, st_cnt + atk_abs + 2 * other_abs))
        else:
            foe_pos = sum(v for v in c.v.stages.values() if v > 0)
            drop_n = min(3, max(1, foe_pos))

        row = c.v.change('防御', -drop_n, force=False)
        holy_locked = (row['reason'] == '锁强' and '防御' in c.v.holy_locks)
        failed = (row['new'] == row['old']) and not holy_locked
        if failed:
            if c.field('风林火山', 3) and c.p.awake:
                self._mark_enhanced_field(c, '风林火山')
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
        st_cnt = len(c.u.ticks)
        neg_sum = sum(-v for v in c.u.stages.values() if v < 0)
        cleanse(c.u)
        if st_cnt + neg_sum > 0:
            c.sustain('dodge', 1)
            c.u.change('魔攻', st_cnt + neg_sum, cap_stage=cap)
        c.l['jindeng_foe_imm_neg'] = bool(c.v.immune_down or c.v.has_buff('免疫负面', '双免'))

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
            if pet.awake and sv == 0:
                badges.append('狂暴')
        if mem.get('revived'):
            badges.append('复生')
        return badges


PLUGIN = NogpelePlugin()
