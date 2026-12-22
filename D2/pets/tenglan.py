"""螣岚 (pet_id=3277) — 恶魔/毒，单血脉：链灵引 (101)。"""
from math import ceil
from pets.base import PetPlugin, positive, cleanse, reset, reset_all
from phases import restart_follow


class TenglanPlugin(PetPlugin):
    name = '螣岚'
    crest = ('恶魔', '毒', '链灵引')
    default_skills = (3598, 3599, 3600, 3601)
    skill_pool = default_skills + (3602, 3210, 1466, 1809, 1284)
    repeat_skills = {3599: 2}

    skill_tips = {
        '永夜生': '威力前净化回 50% 血并为低 PP 威力技回 1 PP，召血月（失败瘴气）6 回合；6 回合免控并按 1~3 / 4~6 号位减伤。必中。',
        '暗殒灭': '连发 3 回合：首回合必中，次回合先手+1，恐惧吸取（上限 150），>=3 灵引回其他 1 PP 并挂威力易伤及引爆灵引，清敌场下灵引波及；后续回合造成 50+20*灵引 固伤，击败永久+25% 固伤。',
        '凋零术': '召瘴气 3 回合，造成（上限 300）固伤；剧毒成功回全技 2 PP 并禁疗 2 回合；未受伤+1 物攻删全 2 PP；清敌场下灵引波及；灵引>=3 额外发动 1 回合。必中。',
        '魔龙斩': '召血月 3 回合，增威，诅咒删最近 3 PP，降敌一半正面，未受伤+1 物攻否则置 1 并追固伤；按灵引增删与强制-防；消耗一半灵引波及并回队友血。必中。',
        '灵蛇噬': '己血<=敌血必中并+1 灵引；束缚删全 1 PP，3 灵引回 100 血（仍<=敌则删量+1 且+1 物攻）；有空 PP 回空技并召瘴气 6 回合；瘴气追固伤。miss 无效。',
    }

    @staticmethod
    def _add_ly(game, foe_side, foe_slot, delta):
        mem = game.memory[foe_side][foe_slot]
        cur = mem.get('lingyin', 0)
        mem['lingyin'] = max(0, min(6, cur + delta))
        return mem['lingyin']

    @staticmethod
    def _clear_bench_ly(c):
        foe_team = c.d
        total_cleared = 0
        for idx, mate in enumerate(foe_team.members):
            if idx == foe_team.active or mate.hp <= 0:
                continue
            ly = c.g.memory[c.j][idx].get('lingyin', 0)
            if ly <= 0:
                continue
            c.g.memory[c.j][idx]['lingyin'] = 0
            total_cleared += ly
            dmg = 50 + 20 * ly
            for adj in (idx - 1, idx, idx + 1):
                if not (0 <= adj < len(foe_team.members)):
                    continue
                if adj == foe_team.active and c.v.hp > 0:
                    c.strike(dmg)
                elif foe_team.members[adj].hp > 0:
                    m = foe_team.members[adj]
                    m.lose(min(max(0, m.hp - 1), dmg))
        if total_cleared > 0 and c.v.hp > 0:
            TenglanPlugin._add_ly(c.g, c.j, foe_team.active, total_cleared)

    def on_enter(self, game, side, old, turn):
        if old is not None:
            game.info(side)[1].setdefault('local', {})['tenglan_switch_turn'] = turn

    def on_exit(self, game, side, exiting_slot, pet, mem):
        tgt = mem.get('local', {}).get('diaoling_block_target')
        if tgt is not None:
            fs, fslot = tgt
            game.memory[fs][fslot].get('local', {}).pop('blocked', None)

    def is_immune(self, game, side, pet, mem, status):
        loc = mem.get('local', {})
        if loc.get('tenglan_switch_turn') == game.turn:
            return True
        if getattr(game, 'switching', [False, False])[side]:
            return True
        return False

    def on_status_applied(self, game, side, pet, mem, status, result):
        if not pet.awake or result not in ('已记录', '已刷新'):
            return
        if self.is_immune(game, side, pet, mem, status):
            return
        team = game.battle.teams[side]
        near = [idx for idx in (team.active - 1, team.active + 1)
                if 0 <= idx < len(team.members) and team.members[idx].hp > 0]
        if not near:
            return
        target_idx = max(near, key=lambda idx: (team.members[idx].hp, -idx))
        mate = team.members[target_idx]
        dmg = mate.maximum // 2
        mate.lose(min(mate.hp, dmg))
        if mate.hp <= 0:
            foe_side = 1 - side
            foe_team = game.battle.teams[foe_side]
            if foe_team.front.hp > 0:
                self._add_ly(game, foe_side, foe_team.active, 2)

    def priority_bonus(self, game, side, pet, mem, skill):
        if mem.get('local', {}).get('anyun_next_prio') and skill.sid != 3599:
            return 1
        return 0

    def on_check_certain(self, cast, certain):
        if cast.key == 3599:
            return not cast.follow
        if cast.key == 3602:
            return cast.u.hp <= cast.b.teams[1 - cast.i].front.hp
        return certain

    def on_cast_before_script(self, cast, hit):
        if not cast.follow:
            cast.l.pop('anyun_next_prio', None)
        if cast.p.awake and not cast.follow:
            if cast.s.category == '魔法' and cast.u.hp > 1:
                loss = cast.u.hp * 20 // 100
                if loss > 0:
                    from segments import segment
                    segment(cast.g, cast.i, loss, source=cast.i, mercy=True)

    def on_attack_params(self, cast):
        if cast.p.awake and not cast.follow and cast.s.category == '魔法':
            atk_st = max(cast.u.stages.get('攻击', 0), cast.u.stages.get('魔攻', 0))
            return {'atk_stat': '攻击', 'def_stat': '魔防', 'atk_stage_override': atk_st}
        return {}

    def on_fixed_scale(self, game, source, target, pet, mem, amount):
        if mem.get('anyun_fixed_up'):
            return amount * 125 // 100
        return amount

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if loc.get('yongye_active', -1) >= game.turn:
            active = game.battle.teams[side].active
            if active in (0, 1, 2):
                ly = game.info(1 - side)[1].get('lingyin', 0)
                dr = min(40, 25 + 5 * ly)
                n = n * (100 - dr) // 100
            elif active in (3, 4, 5):
                front = game.battle.teams[side].front
                lost = front.maximum - front.hp
                if n * 2 > lost:
                    n = max(0, n - min(300, 50 + lost // 2))
                else:
                    n = max(0, n - 40)
        return n, cap

    def on_cast_passive(self, c):
        if c.follow or not c.p.awake:
            return
        foe_side = 1 - c.i
        foe_front = c.b.teams[foe_side].front
        if c.k == 0 and c.s.category == '变化' and foe_front.hp > 0:
            total = sum(abs(v) for v in c.u.stages.values())
            reset_all(c.u, force=True, bypass_lock=True)
            self._add_ly(c.g, foe_side, c.b.teams[foe_side].active, 1 + total)
        if c.s.targets_enemy and foe_front.hp > 0:
            self._add_ly(c.g, foe_side, c.b.teams[foe_side].active, 1)
        if c.u.hp > 0 and foe_front.hp > 0:
            ly = c.g.info(foe_side)[1].get('lingyin', 0)
            if ly > 0:
                c.g.heal(c.i, ly, source='真实回血')

    def on_skill(self, c, sid):
        if sid == 3598:
            cleanse(c.u)
            c.heal(c.u.maximum * 50 // 100)
            for idx, s in enumerate(c.p.skills):
                if idx != c.k and s.category != '变化' and c.own[idx] * 2 <= s.pp:
                    c.restore(1, slots=[idx])
            if not c.field('血月', 6):
                c.field('瘴气', 6)
            c.extend_sustain('immune', 6)
            c.sustain('yongye_active', 6)
        elif sid == 3599:
            ly = c.n.get('lingyin', 0)
            if not c.follow:
                c.l['anyun_next_prio'] = True
                if c.i != c.j:
                    c.status('恐惧')
                    if c.v.hp > 0:
                        dmg = min(150, c.v.maximum * (8 + 2 * ly) // 100)
                        c.strike(dmg)
                        if c.u.hp > 0:
                            c.heal(dmg)
                    if ly >= 3 and c.v.hp > 0:
                        c.restore(1, exclude=c.k)
                        c.r['power_vuln_pct'] = max(c.r.get('power_vuln_pct', 0), 25 + 15 * (ly - 3))
                        pos_sum = sum(positive(c.v).values())
                        keep = min(ly - 1, ceil(1.5 * pos_sum)) if pos_sum > 0 else 0
                        c.n['lingyin'] = keep
                    self._clear_bench_ly(c)
            else:
                if c.i != c.j and c.v.hp > 0:
                    c.strike(min(150, 50 + 20 * ly))
                    if c.v.hp <= 0:
                        c.m['anyun_fixed_up'] = True
        elif sid == 3600:
            if not c.follow:
                ly = c.n.get('lingyin', 0)
                c.field('瘴气', 3)
                if c.i != c.j:
                    dmg = min(300, c.v.hp * (10 + 5 * ly) // 100)
                    c.strike(dmg)
                    c.l['diaoling_first_dmg'] = c.out['events'][-1].get('fixed_output', 0) if c.out.get('events') else 0
                    res = c.g.apply_status(c.j, '剧毒', source=c.i)
                    c.log('剧毒', result=res)
                    if res in ('已记录', '已刷新'):
                        c.restore(2)
                        c.r['blocked'] = max(c.r.get('blocked', -1), c.turn + (1 if c.first else 2))
                        c.l['diaoling_block_target'] = (c.j, c.d.active)
                if c.g.hurt[c.i] == 0:
                    c.u.change('攻击', 1)
                    if c.i != c.j:
                        c.delete(2)
                if c.i != c.j:
                    self._clear_bench_ly(c)
                if c.n.get('lingyin', 0) >= 3:
                    restart_follow(c.l, c.k, 1)
            else:
                first_dmg = c.l.get('diaoling_first_dmg', 0)
                if c.i != c.j and c.v.hp > 0 and first_dmg > 0:
                    c.strike(min(150, first_dmg * 70 // 100))
        elif sid == 3601:
            c.field('血月', 3)
            dead_adj = sum(1 for idx in (c.a.active - 1, c.a.active + 1)
                           if 0 <= idx < len(c.a.members) and c.a.members[idx].hp <= 0)
            c.power += 20 * dead_adj
            if c.i != c.j:
                c.status('诅咒')
                for k, v in list(c.v.stages.items()):
                    if v > 0:
                        c.v.change(k, -(v // 2), force=False)
            if c.g.hurt[c.i] == 0:
                c.u.change('攻击', 1)
                c.l['molong_after_fixed'] = False
            else:
                if c.u.stages.get('攻击', 0) < 1:
                    c.u.change('攻击', 1 - c.u.stages.get('攻击', 0), force=True)
                c.l['molong_after_fixed'] = True
            if c.i != c.j:
                del_last = 3
                ly = c.n.get('lingyin', 0)
                if ly >= 3:
                    del_last += 1
                    reset(c.v, force=True, bypass_lock=True)
                if ly >= 5:
                    c.v.change('防御', -1, force=True)
                if ly == 6:
                    del_last += 1
                    c.v.change('防御', -1, force=True)
                if c.last is not None:
                    c.delete(del_last, slots=[c.last])
        elif sid == 3602:
            c.power += min(115, (c.u.maximum - c.u.hp) * 30 // 100)
            foe_side = 1 - c.i
            foe_u = c.b.teams[foe_side].front
            foe_ly = c.g.info(foe_side)[1].get('lingyin', 0)
            if c.i != c.j:
                c.status('束缚')
                if c.u.hp <= foe_u.hp and c.v.hp > 0:
                    foe_ly = self._add_ly(c.g, foe_side, c.b.teams[foe_side].active, 1)
            del_all = 1
            if foe_ly >= 3:
                c.heal(100)
                if c.u.hp <= foe_u.hp:
                    del_all += 1
                    c.u.change('攻击', 1)
            if c.i != c.j:
                c.delete(del_all)
            empty_slots = [idx for idx, pp in enumerate(c.own) if pp <= 0]
            if empty_slots:
                c.restore(1, slots=empty_slots)
                c.field('瘴气', 6)
                if len(empty_slots) >= 2:
                    other_non_empty = [idx for idx, pp in enumerate(c.own) if idx != c.k and pp > 0]
                    if other_non_empty:
                        c.restore(1, slots=other_non_empty)
        else:
            super().on_skill(c, sid)

    def on_cast_miss(self, c):
        if c.key == 3602 and c.i != c.j and c.g.common_field() == '瘴气' and c.v.hp > 0:
            c.strike(min(150, 20 + (c.v.maximum - c.v.hp) * 20 // 100))

    def on_cast_after(self, c):
        if c.key == 3601 and c.i != c.j:
            if c.l.pop('molong_after_fixed', False) and c.output > 0 and c.v.hp > 0:
                c.strike(min(150, c.output // 2))
            ly = c.n.get('lingyin', 0)
            if ly > 0:
                consumed = (ly + 1) // 2
                c.n['lingyin'] = ly - consumed
                dmg = 50 + 20 * consumed
                if c.v.hp > 0:
                    c.strike(dmg)
                for idx in (c.d.active - 1, c.d.active + 1):
                    if 0 <= idx < len(c.d.members) and c.d.members[idx].hp > 0:
                        m = c.d.members[idx]
                        m.lose(min(max(0, m.hp - 1), dmg))
                for idx in c.a.bench():
                    c.a.members[idx].heal(dmg)
        elif c.key == 3602 and c.i != c.j and c.g.common_field() == '瘴气' and c.v.hp > 0:
            c.strike(min(150, 20 + (c.v.maximum - c.v.hp) * 20 // 100))

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        ly = game.memory[foe_side][foe_slot].get('lingyin', 0)
        return [f'灵引 {ly}'] if ly > 0 else []
