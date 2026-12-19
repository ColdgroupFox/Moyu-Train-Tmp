"""炜煌雷诺 (pet_id=3225) — 火，单血脉：炎脉链 (87)。"""
from pets.base import PetPlugin, cleanse
from phases import restart_follow


class WeihuangLeinuoPlugin(PetPlugin):
    name = '炜煌雷诺'
    crest = ('火', '炎脉链', '赤焱')
    default_skills = (3398, 3399, 3400, 3401)
    self_target_skills = frozenset({3398})

    skill_tips = {
        '煌荧灼天': '净化回 60% 血，相邻队友命中+1 再-1；免控并召暴晒 6 回合；期间受相邻不同属性伤降 20%；觉醒后后手受相邻同属性技伤删敌威力 1 PP，受克制召暴晒 3 回合。',
        '霞阳突': '按技能槽位降先手、按相邻不同属性数增威并回其他 1 PP；烧伤（成功永久提升敌受火威伤 15%）；暴晒下必中且强制重置敌正面；阴雨/陨石/沃土/海市连发 3 回合追固伤。',
        '聚点阳炎': '令对手受相邻同属性威力伤+20% 直至换下；2 回合免控，按物攻回血并造等量固伤（上限 200）；敌无焱印赋 1 层，否则 3 回合闪避敌本回合技能。必中。',
        '赤焱环': '恐惧（免疫则按相邻属性数置自身物攻）；赋 1 层焱印，满 2 层清印删全技 PP 并追近两次威力伤和 50% 固伤；敌与我方队友同属性增威 30 回其他威力 1 PP；同编号相邻先手+2 且先手回 60 血。必中。',
    }

    @staticmethod
    def _adj_info(game, side):
        team = game.battle.teams[side]
        types = set()
        pids = set()
        for idx in (team.active - 1, team.active + 1):
            if 0 <= idx < len(team.members):
                mate = game.spec[side][idx]
                types.update(mate.types)
                pids.add(mate.pid)
        return types, pids

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        el = getattr(game, '_segment_element', '')
        if not el or not getattr(game, '_segment_enemy_skill', False):
            return n, cap
        adj_types, _ = self._adj_info(game, side)
        if defender.awake and el in adj_types:
            n = n * 60 // 100
        if mem.get('local', {}).get('huangying_active', -1) >= game.turn and el not in adj_types:
            n = n * 80 // 100
        return n, cap

    def on_attack_scale(self, cast):
        if cast.p.awake:
            adj_types, _ = self._adj_info(cast.g, cast.i)
            bonus = max(15, 40 - 10 * len(adj_types))
            cast.scale = cast.scale * (100 + bonus) // 100

    def on_segment_post(self, game, side, defender, mem, result):
        if defender.awake and getattr(game, '_segment_effective', False) and result.get('power_output', 0) > 0:
            adj_types, _ = self._adj_info(game, side)
            splash_dmg = 40 + 15 * len(adj_types)
            foe_side = 1 - side
            game.battle.teams[foe_side].bench_damage(splash_dmg)

    def on_foe_active_cast(self, cast, hit, owner_side):
        pet, mem = cast.g.info(owner_side)
        if not pet.awake or mem.get('local', {}).get('huangying_active', -1) < cast.turn:
            return
        if not cast.first:
            return
        adj_types, _ = self._adj_info(cast.g, owner_side)
        if cast.g.hurt[owner_side] > 0 and cast.s.element in adj_types:
            power_slots = [idx for idx, s in enumerate(cast.p.skills) if s.category != '变化']
            if power_slots:
                cast.g.change_pp(cast.i, -1, slots=power_slots)
        if cast.out.get('effective') and cast.g.hurt_power[owner_side] > 0:
            from extensions214 import cast_ground
            cast_ground(cast.g, owner_side, '暴晒', 3, False, None)

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid == 3399:
            slot_idx = next((idx for idx, s in enumerate(pet.skills) if s.sid == 3399), 0)
            return -(1 + slot_idx + 1)
        if skill.sid == 3401:
            _, adj_pids = self._adj_info(game, side)
            foe_pet = game.info(1 - side)[0]
            if foe_pet.pid in adj_pids:
                return 2
        return 0

    def on_check_certain(self, cast, certain):
        if cast.key == 3399 and cast.g.common_field() == '暴晒':
            return True
        return certain

    def on_skill(self, c, sid):
        adj_types, adj_pids = self._adj_info(c.g, c.i)
        if sid == 3398:
            cleanse(c.u)
            c.heal(c.u.maximum * 60 // 100)
            for idx in (c.a.active - 1, c.a.active + 1):
                if 0 <= idx < len(c.a.members) and c.a.members[idx].hp > 0:
                    c.a.members[idx].change('命中', 1)
                    c.a.members[idx].change('命中', -1)
            c.extend_sustain('immune', 6)
            c.sustain('huangying_active', 6)
            c.field('暴晒', 6)
        elif sid == 3399:
            if not c.follow:
                c.power += 15 * len(adj_types)
                c.restore(1, exclude=c.k)
                res = c.g.apply_status(c.j, '烧伤', source=c.i)
                c.log('烧伤', result=res)
                if res in ('已记录', '已刷新'):
                    ev = c.n.setdefault('elem_power_vuln', {})
                    ev['火'] = max(ev.get('火', 0), 15)
                sun = c.g.common_field() == '暴晒'
                for k in list(c.v.stages):
                    if c.v.stages[k] > 0:
                        c.v.change(k, mode='reset', force=sun)
                if c.g.common_field() in ('阴雨', '陨石', '沃土', '海市蜃楼'):
                    restart_follow(c.l, c.k, 2)
            else:
                if c.v.hp > 0:
                    c.strike(min(120, (c.v.maximum - c.v.hp) * 20 // 100))
        elif sid == 3400:
            ev = c.r.setdefault('elem_power_vuln', {})
            for el in adj_types:
                ev[el] = max(ev.get(el, 0), 20)
            c.extend_sustain('immune', 2)
            amt = min(200, c.p.attack * 20 // 100 + 20 * max(0, c.u.stages.get('攻击', 0)))
            c.heal(amt)
            if c.v.hp > 0:
                c.strike(amt)
            if c.r.get('yanyin', 0) == 0:
                c.r['yanyin'] = 1
            else:
                foe_sel = c.g.selected[c.j]
                if foe_sel is not None:
                    c.l.setdefault('dodge_foe_slots', {})[str(foe_sel)] = c.turn + (2 if c.first else 3)
        elif sid == 3401:
            res = c.g.apply_status(c.j, '恐惧', source=c.i)
            c.log('恐惧', result=res)
            if res == '免疫':
                target_atk = 3 - (len(adj_types) + 1) // 2
                cur_atk = c.u.stages.get('攻击', 0)
                if cur_atk != target_atk:
                    c.u.change('攻击', target_atk - cur_atk, force=False)
            all_team_types = {t for idx, pet in enumerate(c.g.spec[c.i]) if idx != c.a.active for t in pet.types}
            if set(c.v.types) & all_team_types:
                c.power += 30
                other_pow = [idx for idx, s in enumerate(c.p.skills) if idx != c.k and s.category != '变化']
                if other_pow:
                    c.restore(1, slots=other_pow)
            if c.q.pid in adj_pids and c.first:
                c.heal(60)

    def on_cast_after(self, c):
        if c.key == 3401:
            recent = c.m.setdefault('chiyan_recent', [])
            recent.append(c.output)
            if len(recent) > 2:
                recent.pop(0)
            if c.v.hp > 0:
                yy = c.r.get('yanyin', 0) + 1
                if yy >= 2:
                    c.r['yanyin'] = 0
                    adj_types, _ = self._adj_info(c.g, c.i)
                    del_amt = (len(adj_types) + 1) // 2
                    if del_amt > 0:
                        c.delete(del_amt)
                    dmg = sum(recent) * 50 // 100
                    if dmg > 0:
                        c.strike(dmg)
                else:
                    c.r['yanyin'] = yy

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        yy = game.memory[foe_side][foe_slot].get('local', {}).get('yanyin', 0)
        return [f'焱印 {yy}'] if yy > 0 else []
