"""墨菲斯插件。"""
from dataclasses import replace
from math import ceil
import affinity
import damage_core
import rules215 as fx
from mechanics import pp_change
from pets.base import PetPlugin, positive, reset


class MorpheusPlugin(PetPlugin):
    name = '墨菲斯'
    default_skills = (3748, 3744, 3746, 3747)
    skill_pool = (3748, 3744, 3745, 3746, 3747)
    self_target_skills = frozenset({3748, 3744})
    protected_skills = frozenset({3748})
    own_restore_exception_skills = frozenset({3748})
    innate_immunities = frozenset({'睡眠'})
    crest = (
        '#739edb',
        '#313f73',
        'M7 17 30 5 21 17 42 12 36 22 16 30 19 23 6 28ZM8 39 33 26 40 31 29 32 15 43Z',
    )
    skill_tips = {
        '雕龙入画魂': '消耗本技能全部 PP 释放储能，回复队友精力，按储能量追加 PP 回复。',
        '丹青描风骨': '净化回血，6 回合免疫异常；按着色数量格挡伤害，受非致命克制伤前全队回血，阵亡回写生队友 PP。',
        '飞白晕墨痕': '束缚成功下次威力 +50%；写生队友存在时打属性无视强化固伤；按对手属性是否记录回丹青 PP 追固伤或回储能。',
        '砚海渡云笺': '储能提升威力，攻击新目标时全队回血，按着色数量波及。',
        '毫素展松风': '场上有空 PP 技能时必中并召唤陨石。删除最近技能 PP 并重置正面强化。',
    }

    @staticmethod
    def _diaolong_slot(pet):
        return next((idx for idx, s in enumerate(pet.skills) if s.sid == 3748), None)

    def on_enter(self, game, side, old, turn):
        a = game.battle.teams[side]
        pet, m = game.info(side)
        if pet.awake and old is not None and a.members[old].hp:
            m['sketch'] = old

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if mem['local'].get('paint', -1) >= game.turn:
            n = max(1, n - 60 - 10 * len(mem.get('colors', [])))
        return n, cap

    def on_segment_pre_hit(self, game, side, defender, mem, pre_events):
        if mem.get('local', {}).get('paint', -1) >= game.turn and getattr(game, '_segment_effective', False):
            p = game.battle.teams[side].front
            pending_n = getattr(game, '_segment_pending_n', 0)
            if 0 < pending_n < p.hp + p.shield:
                amt = min(100, pending_n * 15 // 100)
                if amt > 0:
                    gained = game.heal(side, amt)
                    for k in game.battle.teams[side].bench():
                        game.battle.teams[side].members[k].heal(amt)
                    pre_events.append(dict(event='丹青克制前回复', amount=gained))

    def on_ko(self, game, side, slot, pet, mem, emit):
        if mem.get('local', {}).get('paint', -1) >= game.turn:
            sketch = mem.get('sketch')
            cnt = len(mem.get('colors', []))
            if sketch is not None and cnt > 0 and game.battle.teams[side].members[sketch].hp > 0:
                game.change_pp(side, cnt, member=sketch)

    def on_team_attack_scale(self, game, side, slot, mem, atk_pet, def_pet, skill):
        if game.spec[side][slot].awake and mem.get('sketch') == game.battle.teams[side].active and game.battle.teams[1 - side].active in mem.get('colors', []):
            return 120
        return 100

    def on_attack_scale(self, cast):
        if not cast.follow and cast.l.get('feibai_power_up'):
            cast.scale = cast.scale * 150 // 100

    def on_check_certain(self, cast, certain):
        foe_pp = cast.g.pp[1 - cast.i][cast.b.teams[1 - cast.i].active]
        if cast.key == 3747 and (0 in cast.own or 0 in foe_pp):
            return True
        return certain

    def skill_3748(self, c):
        c.heal(150 + 30 * len(c.colored))
        energy = max(0, c.l.get('last_pay_before', c.own[c.k] + 1) - int(c.l.get('last_pay_extra', False)))
        if c.own[c.k] > 0:
            c.g.change_pp(c.i, -c.own[c.k], slots=[c.k], allow_protected=True)
        c.restore(1, exclude=c.k)
        bench = c.a.bench()
        for x in bench:
            c.a.members[x].heal(c.u.maximum // 5)
        if bench and energy >= 3:
            k = min(bench, key=lambda x: (c.a.members[x].maximum, x))
            for slot, s in enumerate(c.g.spec[c.i][k].skills):
                c.restore(ceil(s.pp / 4), slots=[slot], member=k)
            mate = c.a.members[k]
            mate.change('攻击', 1)
            mate.change('攻击', -1)
        if energy >= 5 and c.m.get('sketch') in bench:
            k = c.m['sketch']
            for slot, s in enumerate(c.g.spec[c.i][k].skills):
                c.restore(ceil(s.pp * 15 / 100), slots=[slot], member=k)
            mate = c.a.members[k]
            mate.change('闪避', 1)
            mate.change('闪避', -1)

    def skill_3744(self, c):
        c.protect(6, 50)
        c.sustain('paint', 6)

    def skill_3745(self, c):
        res = c.g.apply_status(c.j, '束缚', source=c.i)
        c.log('束缚', result=res)
        if res in ('已记录', '已保留', '已刷新'):
            c.l['feibai_power_up'] = True
        slot_3748 = self._diaolong_slot(c.p)
        energy = c.own[slot_3748] if slot_3748 is not None else 0
        sketch = c.m.get('sketch')
        if sketch is not None and c.a.members[sketch].hp > 0:
            sk_pet = c.g.spec[c.i][sketch]
            use_magic = sk_pet.magic > sk_pet.attack
            off = sk_pet.magic if use_magic else sk_pet.attack
            dfn = c.q.resist if use_magic else c.q.defense
            p_val = 80 + 15 * energy
            tmp_s = replace(c.s, element=sk_pet.types[0], magic=use_magic, fixed_formula=False)
            aff = fx.skill_affinity(c.u, c.v, tmp_s, c.g.common_field())
            roll = c.g.rng.randint(80, 100)
            trace = damage_core.formula(tmp_s, sk_pet.level, p_val, (off, dfn), aff.multiplier, roll, False, 100)
            c.strike(min(200, trace['result']), skill_element=sk_pet.types[0])
        recorded = set(c.m.get('color_types', []))
        foe_types = c.b.teams[1 - c.i].front.types
        if foe_types and all(t in recorded for t in foe_types):
            danqing = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3744]
            if danqing:
                c.restore(2, slots=danqing)
            total_cnt = sum(19 if t in affinity.GODS else len(affinity.CHART[t][0].split()) for t in foe_types)
            c.l['feibai_next_fixed'] = min(150, 20 * total_cnt)
        elif slot_3748 is not None:
            c.restore(1, slots=[slot_3748], own=True)

    def skill_3746(self, c):
        slot_3748 = self._diaolong_slot(c.p)
        energy = c.own[slot_3748] if slot_3748 is not None else 0
        c.power += 10 * energy
        yanhai_targets = c.m.setdefault('yanhai_targets', [])
        if c.i != c.j and c.d.active not in yanhai_targets:
            yanhai_targets.append(c.d.active)
            c.extend_sustain('immune', 3)
            c.heal(c.u.maximum // 4)
            for x in c.a.bench():
                c.a.members[x].heal(c.u.maximum // 4)
        foe_team = c.b.teams[1 - c.i]
        for x in c.colored.copy():
            if not foe_team.members[x].hp:
                c.colored.remove(x)
                if slot_3748 is not None:
                    c.restore(1, slots=[slot_3748], own=True)
                c.l['erase'] = True
        if c.l.get('erase'):
            c.delete(2)
        c.sustain('guard', 1)
        if c.i != c.j:
            c.splash(30 * len(c.colored))

    def skill_3747(self, c):
        foe_pp = c.g.pp[1 - c.i][c.b.teams[1 - c.i].active]
        if 0 in c.own or 0 in foe_pp:
            c.field('陨石', 3, True)
        slot_3748 = self._diaolong_slot(c.p)
        energy = c.own[slot_3748] if slot_3748 is not None else 0
        n = ceil(3 * energy / 10)
        if c.last is not None:
            c.delete(2 + n, [c.last])
        if c.u.stages.get('魔攻', 0) <= 1:
            c.u.change('魔攻', n - c.u.stages.get('魔攻', 0))
        reset(c.v, False)
        if positive(c.v) and slot_3748 is not None:
            c.restore(1, slots=[slot_3748], own=True)

    def on_cast_after(self, c):
        if not c.follow and c.s.category != '变化':
            c.l.pop('feibai_power_up', None)
            dmg = c.l.pop('feibai_next_fixed', 0)
            if dmg > 0 and c.v.hp > 0:
                c.strike(dmg)

    def on_cast_miss(self, cast):
        if not cast.follow and cast.s.category != '变化':
            cast.l.pop('feibai_power_up', None)
            cast.l.pop('feibai_next_fixed', None)

    def status_badges(self, game, side, slot, mem):
        return ['着色 ' + str(len(mem['colors']))] if mem.get('colors') else []

    def on_cast_passive(self, c):
        if c.s.targets_enemy and c.i != c.j:
            if c.d.active not in c.colored and len(c.colored) < 3:
                c.colored.append(c.d.active)
                ct = c.m.setdefault('color_types', [])
                for t in c.v.types:
                    if t not in ct:
                        ct.append(t)
            if c.d.active in c.colored:
                slot_3748 = self._diaolong_slot(c.p)
                if slot_3748 is not None:
                    c.restore(1, slots=[slot_3748], own=True)
        for x in c.a.bench():
            c.a.members[x].heal(80)
        if len(c.colored) > 0 and c.u.hp > 0:
            c.g.heal(c.i, len(c.colored), source='真实回血')

    def on_cast_ko_ally(self, cast, ally_slot, ally_mem):
        if cast.i != cast.j and cast.g.spec[cast.i][ally_slot].awake and ally_mem.get('sketch') == cast.a.active and cast.a.members[ally_slot].hp:
            slot_3748 = self._diaolong_slot(cast.g.spec[cast.i][ally_slot])
            if slot_3748 is not None:
                cast.restore(1, slots=[slot_3748], member=ally_slot, own=True)
