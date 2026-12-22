"""汐纱水王插件（血脉：清露晨流）。"""
from math import ceil
import rules215 as fx
from pets.base import PetPlugin, cleanse, positive, reset, is_negative_immune


class WaterKingPlugin(PetPlugin):
    name = '汐纱水王'
    default_skills = (2245, 2248, 2246, 2247)
    skill_pool = (2245, 2248, 2246, 2247)
    self_target_skills = frozenset({2245})
    protected_skills = frozenset({2245})
    independent_skills = {2248: ('效果',), 2247: ('效果',)}
    innate_immunities = frozenset({'睡眠', '麻醉', '迷惑', '束缚', '烧伤', '寄生', '诅咒'})
    crest = (
        '#4cc4ff',
        '#10549e',
        'M24 6c-6 9-11 16-11 22a11 11 0 0 0 22 0c0-6-5-13-11-22Zm0 10c3 5 6 9 6 12a6 6 0 0 1-12 0c0-3 3-7 6-12Z',
    )
    skill_tips = {
        '碧天清晓': '储能免删；按储能与我方异常负面项数回血并净化全队，召阴雨 6 回合免控 4 回合且 4 回合受任意伤-80；满储能按项数为受净化者回 PP 并清空储能。',
        '灵渊移星': '冰冻对手（免疫则为下只登场宠提供可叠至 30% 最大精力的护盾）；无正面强化回 1 储能；非冰雹+1 魔攻。miss 仍生效。',
        '湍玉漱石': '降 1 魔防（失败加删 1 PP，对手有正强多删变化 1 PP，免负威力后追固伤），按储能删敌全技 PP 并增威，全队回血。必中。',
        '烟波长静': '80% 已损固伤；非强制重置双方正强（成功删最近技 PP 并回储能，失败强降 1 级并回最高血队友 50% 血与全技 1 PP）；缺冰/睡抗性各回非储能技能 1 PP，并分别追减疗/下只额外耗 PP。受伤必中。',
    }
    NO_ALLY_RESTORE_IDS = (1605, 1827, 1871)

    @staticmethod
    def _energy_slot(pet):
        for idx, s in enumerate(pet.skills):
            if s.sid == 2245:
                return idx
        return None

    def _energy(self, game, side, pet, member=None):
        slot = self._energy_slot(pet)
        if slot is None:
            return 0
        idx = game.battle.teams[side].active if member is None else member
        return game.pp[side][idx][slot]

    def _gain_energy(self, game, side, pet, delta):
        slot = self._energy_slot(pet)
        if slot is not None and delta > 0:
            game.change_pp(side, delta, slots=[slot], allow_protected=True)

    def on_cast_before_script(self, cast, hit):
        if not cast.p.awake or cast.follow or cast.key == 2245:
            return
        lv = self._energy(cast.g, cast.i, cast.p)
        if lv < 3:
            max_def = max(fx.stat(cast.u, cast.p, '防御'), fx.stat(cast.u, cast.p, '魔防'))
            amt = max(0, 120 - max_def * 10 // 100)
            if amt > 0:
                if cast.u.hp > 0:
                    cast.heal(amt)
                for idx in cast.a.bench():
                    cast.a.members[idx].heal(amt)
        else:
            if cast.s.category != '变化' and hit and cast.i != cast.j and cast.v.hp > 0:
                cast.strike(20 * lv - 30)
        self._gain_energy(cast.g, cast.i, cast.p, 1)

    def on_check_certain(self, cast, certain):
        if cast.key == 2247 and cast.g.hurt[cast.i] > 0:
            return True
        return certain

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n > 0 and mem['local'].get('bitian_flat80', -1) >= game.turn:
            n = max(1, n - 80)
        return n, cap

    def skill_2245(self, c):
        before_pp = c.l.get('last_pay_before', c.own[c.k] + 1)
        layers = max(1, before_pp - 1) if c.l.get('last_pay_extra') else before_pp
        distinct_statuses = set()
        distinct_negs = set()
        cleansed_slots = []
        for idx, mate in enumerate(c.a.members):
            if mate.hp <= 0:
                continue
            distinct_statuses.update(mate.ticks.keys())
            distinct_negs.update(k for k, v in mate.stages.items() if v < 0)
        bad_cnt = min(4, len(distinct_statuses) + len(distinct_negs))
        c.heal(c.u.maximum * (20 + 10 * layers + 5 * bad_cnt) // 100)
        for idx, mate in enumerate(c.a.members):
            if mate.hp > 0:
                before_ticks = len(mate.ticks)
                before_negs = sum(1 for v in mate.stages.values() if v < 0)
                cleanse(mate)
                after_ticks = len(mate.ticks)
                after_negs = sum(1 for v in mate.stages.values() if v < 0)
                if after_ticks < before_ticks or after_negs < before_negs:
                    cleansed_slots.append(idx)
        c.field('阴雨', 6, True)
        c.extend_sustain('immune', 4)
        c.sustain('bitian_flat80', 4)
        if not c.follow:
            if layers >= 3:
                c.restore(1, exclude=c.k)
            if layers == 4 and bad_cnt > 1:
                pct = 10 * (bad_cnt - 1)
                for idx in cleansed_slots:
                    pet_obj = c.g.spec[c.i][idx]
                    for sk_i, sk in enumerate(pet_obj.skills):
                        if idx != c.a.active and sk.sid in self.NO_ALLY_RESTORE_IDS:
                            continue
                        add_pp = ceil(sk.pp * pct / 100)
                        if add_pp > 0:
                            c.g.change_pp(c.i, add_pp, slots=[sk_i], member=idx)
        cur_pp = c.own[c.k]
        if cur_pp > 0:
            c.g.change_pp(c.i, -cur_pp, slots=[c.k], allow_protected=True)

    def skill_2248(self, c):
        if c.i != c.j:
            res = c.g.apply_status(c.j, '冰冻', source=c.i)
            c.log('冰冻', result=res)
            if res == '免疫':
                layers = self._energy(c.g, c.i, c.p)
                add_sh = c.u.maximum * (10 + 3 * (4 - layers)) // 100
                cap = c.u.maximum * 30 // 100
                c.a.shared['next_entry_shield'] = min(cap, c.a.shared.get('next_entry_shield', 0) + add_sh)
        if not positive(c.u):
            self._gain_energy(c.g, c.i, c.p, 1)
        if c.g.fields.weather.active != '冰雹':
            c.u.change('魔攻', 1)

    def skill_2246(self, c):
        layers = self._energy(c.g, c.i, c.p)
        if c.i != c.j and c.v.hp > 0:
            foe_had_pos = bool(positive(c.v))
            if c.v.stages.get('魔防', 0) <= -2:
                debuff_failed = True
            else:
                row = c.v.change('魔防', -1, force=False)
                debuff_failed = row['new'] == row['old']
            del_pp = (layers + 1) // 2 + (1 if debuff_failed else 0)
            if del_pp > 0:
                c.delete(del_pp)
            if foe_had_pos:
                status_slots = [idx for idx, sk in enumerate(c.q.skills) if sk.category == '变化']
                if status_slots:
                    c.delete(1, status_slots)
            if is_negative_immune(c.v, c.r, c.turn):
                c.l['_tuanyu_after_fixed'] = True
        c.power += 15 * layers
        heal_amt = fx.stat(c.u, c.p, '魔攻') * 20 // 100
        if heal_amt > 0:
            c.heal(heal_amt)
            for idx in c.a.bench():
                c.a.members[idx].heal(heal_amt)

    def skill_2247(self, c):
        layers = self._energy(c.g, c.i, c.p)
        if c.out['check']['hit']:
            if c.i != c.j:
                dmg = min(400, (c.u.maximum - c.u.hp) * 80 // 100)
                c.strike(dmg)
            own_c = reset(c.u, force=False)
            if c.i != c.j:
                foe_had_pos = bool(positive(c.v))
                foe_c = reset(c.v, force=False)
                if (not foe_had_pos) or foe_c > 0:
                    tot = own_c + foe_c
                    if c.last is not None:
                        del_pp = min(4, 2 + ceil(layers * 0.5) + ceil(tot * 0.5))
                        c.delete(del_pp, [c.last])
                    gain = ceil(tot * 0.5)
                    if gain > 0:
                        self._gain_energy(c.g, c.i, c.p, gain)
                else:
                    for k in list(positive(c.v)):
                        c.v.change(k, -1, force=True)
                    bench = c.a.bench()
                    if bench:
                        target = max(bench, key=lambda idx: (c.a.members[idx].hp, -idx))
                        mate = c.a.members[target]
                        mate.heal(mate.maximum * 50 // 100)
                        mate_pet = c.g.spec[c.i][target]
                        slots = [i for i, sk in enumerate(mate_pet.skills) if sk.sid not in self.NO_ALLY_RESTORE_IDS]
                        if slots:
                            c.g.change_pp(c.i, 1, slots=slots, member=target)
            elif own_c > 0:
                self._gain_energy(c.g, c.i, c.p, ceil(own_c * 0.5))
        else:
            own_c = reset(c.u, force=False)
            if own_c > 0:
                self._gain_energy(c.g, c.i, c.p, ceil(own_c * 0.5))
        opp = 1 - c.i
        # 每缺一种抗性独立回一次，烟波本格参与，储能另走专门结算。
        if not c.g.immune(opp, '冰冻'):
            c.restore(1, exclude_ids=(2245,))
            until = c.turn + (3 if c.first else 4)
            c.b.teams[opp].front.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 50, until - c.turn + 1)
        if not c.g.immune(opp, '睡眠'):
            c.restore(1, exclude_ids=(2245,))
            c.b.teams[opp].shared['next_entry_extra_pp'] = True

    def on_cast_after(self, cast):
        if cast.l.pop('_tuanyu_after_fixed', False) and cast.i != cast.j and cast.v.hp > 0:
            amt = (cast.v.maximum - cast.v.hp) * 20 // 100
            if amt > 0:
                cast.strike(amt)

    def status_badges(self, game, side, slot, mem):
        badges = []
        pet = game.spec[side][slot]
        lv = self._energy(game, side, pet, member=slot)
        if lv > 0:
            badges.append(f'储能 {lv}')
        loc = mem.get('local', {})
        if loc.get('bitian_flat80', -1) >= game.turn:
            badges.append('清晓减伤')
        sh = game.battle.teams[side].shared.get('next_entry_shield', 0)
        if sh > 0:
            badges.append(f'下场护盾 {sh}')
        return badges
