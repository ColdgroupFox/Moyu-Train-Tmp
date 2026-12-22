"""噬元械龙插件。"""
from conditions import matches_field
from rules28 import project
from pets.base import PetPlugin, cleanse_status, positive, reset, reset_all


class MechDragonPlugin(PetPlugin):
    name = '噬元械龙'
    default_skills = (2638, 2639, 2640, 2195)
    skill_pool = (2638, 2639, 2640, 2195, 1571)
    self_target_skills = frozenset({1571})
    repeat_skills = {2638: 1, 2639: 1, 2640: 1}
    crest = (
        '#7e9fac',
        '#2b495f',
        'M24 3 41 13V34L24 45 7 34V13ZM24 10 13 17V30L24 37 35 30V17ZM26 12 16 26H23L21 35 32 21H25Z',
    )
    skill_tips = {
        '电浆雨': '连续两回合。净化异常，首回合回血删 PP，次回合清理场地。',
        '铦钢刃': '连续两回合。恐惧并致盲对手本回合技能，强化物攻和速度。无场地时必中。',
        '融毁光': '连续两回合。首回合对不免疫迷惑的对手改为 999 固伤，无场地时必中。',
        '电磁涡轮': '先手倒置后手治疗，后手必中。尝试召唤铁壁环境。',
        '黑炎铁壁': '回血 30%，2 回合刷新双防均值盾；对手主动招破盾加物攻、未破删 5 PP。',
    }

    @staticmethod
    def _status_count(pet):
        return sum(1 for s in getattr(pet, 'skills', ()) if s.category == '变化')

    @staticmethod
    def _has_1571(pet):
        return any(s.sid == 1571 for s in getattr(pet, 'skills', ()))

    def on_enter(self, game, side, old, turn):
        pet, m = game.info(side)
        cnt = self._status_count(pet)
        if pet.awake and cnt > 0:
            game.battle.teams[side].front.change('速度' if m['local'].get('odd') else '命中', cnt)

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem['local']
        if loc.get('black_flame', -1) >= game.turn:
            loc['black_flame_broken'] = False
            if loc.get('black_flame_refreshes', 0) > 0:
                loc['black_flame_refreshes'] -= 1
                sv = loc.get('black_flame_shield', (pet.defense + pet.resist) // 2)
                t = game.battle.teams[side].front
                t.shield = max(t.shield, sv)

    def on_order(self, game, side, first, subject, pet, mem):
        if pet.awake and side == first and not self._has_1571(pet):
            subject.immune_down = True

    def is_immune(self, game, side, pet, mem, status):
        return pet.awake and self._status_count(pet) == 0

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if not defender.awake:
            return n, cap
        local = mem['local']
        if local['odd']:
            count = local.get('count', 0)
            if self._has_1571(defender):
                n = max(0, n - max(0, 75 - 15 * count))
            else:
                n = n * min(80, 40 + 10 * count) // 100
            local['count'] = min(8, count + 1)
        else:
            base = 120 if self._has_1571(defender) else 90
            new_cap = min(base * 4, base + base * local.get('caps', 0))
            cap = new_cap if cap is None else min(cap, new_cap)
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        if result['shield_broken'] and mem['local'].get('black_flame', -1) >= game.turn:
            mem['local']['black_flame_broken'] = True
        if not defender.awake:
            return
        if result['cap_source'] == '专属':
            local = mem['local']
            local['caps'] = min(3, local.get('caps', 0) + 1)

    def on_check_certain(self, cast, certain):
        if cast.key == 2195 and not cast.first:
            return True
        if cast.key in (2639, 2640) and matches_field(cast.g.board, '无'):
            return True
        return certain

    def on_cast_before_script(self, cast, hit):
        if cast.key == 2195 and cast.first:
            cast.g.info(1 - cast.i)[1]['local']['reverse'] = cast.turn

    def on_cast_miss(self, cast):
        if cast.key == 2639 and not cast.follow:
            self.blade_buff(cast, missed=True)

    def skill_2638(self, c):
        clean = cleanse_status(c.u) > 0
        if clean:
            half = c.b.teams[1 - c.i].front.hp // 2
            if half > 0:
                if c.i != c.j and c.v.hp > 0:
                    c.strike(half)
                c.heal(half)
        count, caps = c.l.get('count', 0), c.l.get('caps', 0)
        if c.follow:
            c.power += min(120, 15 * count + 25 * caps)
            opp = 1 - c.i
            if all(v == 0 for v in c.u.stages.values()) or (c.g.selected[opp] is not None and c.g.selected[opp] == c.l.get('prior_enemy')):
                c.u.change('攻击', 1)
                old_board = c.g.board
                cleared_any = False
                for idx in (0, 1):
                    field = c.g.board.sides[idx]
                    if field.kind in ('天气', '环境') and field.name != '雷暴':
                        c.g.board = c.g.board.clear('无条件', idx)
                        c.g.expired = c.g.expired.clear('无条件', idx)
                        cleared_any = True
                if cleared_any:
                    c.g.fields = project(c.g.board)
                    from extensions214 import notify_board_change
                    notify_board_change(c.g, old_board, 'clear')
        else:
            c.l['prior_enemy'] = c.g.selected[1 - c.i]
            c.heal(max(0, 200 - 100 * self._status_count(c.p) + 20 * count + 40 * caps))
            if c.i != c.j:
                c.delete(1 + int(clean))
            c.power += min(20, 5 * sum(positive(c.u).values()))
            if c.i != c.j and sum(positive(c.u).values()) < 2:
                change = c.v.change('防御', -1)
                if change['old'] == change['new']:
                    c.splash(100)

    def blade_buff(self, c, missed=False):
        for k, n in list(c.u.stages.items()):
            if n < 0:
                c.u.change(k, mode='invert')
        if c.u.stages.get('攻击', 0) < 4:
            c.u.change('攻击', 1)
        if c.key == 2639:
            c.u.change('速度', 1)
            c.restore(1, exclude=c.k)

    def skill_2639(self, c):
        foe_t = c.b.teams[1 - c.i]
        total = sum(foe_t.members[x].hp for x in foe_t.bench())
        if c.follow:
            c.power += min(70, 10 * sum(abs(n) for n in c.u.stages.values()))
            if total != c.l.get('bench_hp', total):
                c.u.change('攻击', 2)
        else:
            c.l['bench_hp'] = total
            c.power += 10 * c.l.get('count', 0)
            if c.i != c.j:
                c.status('恐惧')
                k = c.g.selected[c.j]
                if k is not None:
                    if c.r.get('gaze') == str(k):
                        c.r.pop('gaze')
                    c.n.setdefault('blind', {})[str(k)] = 3
                    c.n.setdefault('blind_self_slots', {})[str(k)] = 3
            self.blade_buff(c)

    def skill_2640(self, c):
        opp_pid = c.g.info(1 - c.i)[0].pid
        if c.i != c.j:
            del_slots = [x for x in (c.g.selected[c.j], c.r.get('previous_selected')) if x is not None]
            if del_slots:
                c.delete(1, del_slots)
        c.restore(1, slots=[x for x in (c.k, c.l.get('previous_selected')) if x is not None and c.own[x]])
        if c.follow:
            c.power += min(60, 10 * sum(abs(n) for n in c.u.stages.values()))
            if c.l.get('target') != opp_pid:
                c.u.change('攻击', 1)
        else:
            c.l['target'] = opp_pid
            c.power += min(60, 20 * c.l.get('caps', 0))
            self.blade_buff(c)
            if c.i != c.j:
                reset(c.v, False)
                if not c.immune('迷惑'):
                    c.power = 0
                    c.strike(999)

    def skill_2195(self, c):
        if not c.field('铁壁', 6):
            if c.i != c.j and c.last is not None:
                c.delete(1 + int(c.own[c.k] < 3), [c.last])

    def skill_1571(self, c):
        c.heal(c.u.maximum * 30 // 100)
        sv = (c.p.defense + c.p.resist) // 2
        c.u.shield = max(c.u.shield, sv)
        c.sustain('black_flame', 2)
        c.l['black_flame_shield'] = sv
        c.l['black_flame_refreshes'] = 1
        c.l['black_flame_broken'] = False

    def on_cast_passive(self, c):
        if c.u.hp <= 0:
            return
        if c.s.category == '变化':
            if c.key == 1571:
                cleanse_status(c.u)
                for k, n in list(c.u.stages.items()):
                    if n < 0:
                        c.u.change(k, mode='invert')
                c.extend_sustain('immune', 2)
            powers = [s.power for s in c.p.skills if s.category != '变化' and s.power > 0]
            if powers:
                idx = c.l.get('status_heal_idx', 0)
                c.heal(powers[idx % len(powers)])
                c.l['status_heal_idx'] = idx + 1

    def on_foe_active_cast(self, cast, hit, owner_side):
        _, owner_mem = cast.g.info(owner_side)
        owner_subj = cast.g.battle.teams[owner_side].front
        loc = owner_mem['local']
        if owner_subj.hp > 0 and loc.get('black_flame', -1) >= cast.turn and loc.get('black_flame_reacted') != cast.turn:
            loc['black_flame_reacted'] = cast.turn
            if loc.get('black_flame_broken') or owner_subj.shield <= 0:
                owner_subj.change('攻击', 2)
            else:
                cast.g.change_pp(cast.i, -5, slots=[cast.k])

    def status_badges(self, game, side, slot, mem):
        loc = mem.get('local', {})
        out = []
        if loc.get('count'):
            out.append('减伤次数 ' + str(loc['count']))
        if loc.get('caps'):
            out.append('限伤次数 ' + str(loc['caps']))
        return out

    def on_post_follow_clear(self, cast):
        if cast.follow and cast.key in (2639, 2640):
            reset_all(cast.u, force=True)
