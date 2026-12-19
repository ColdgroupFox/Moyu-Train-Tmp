"""桃夭 (pet_id=2991) — 草/萌，无血脉。"""
from math import ceil
from pets.base import PetPlugin, positive, cleanse, reset_all
from extensions214 import clear_board


class TaoyaoPlugin(PetPlugin):
    name = '桃夭'
    crest = ('草', '萌', '桃夭')
    talent_override = ('无血脉', 0)
    default_skills = (2783, 2782, 2781, 1710)
    repeat_skills = {2783: 2}

    skill_tips = {
        '凝香': '连发 3 回合：每回合 1 回合减伤（25%+5%*正负等级，上限 40%），前 2 回合回血；首回合沉睡（免疫回其他 1 PP）；末回合清非芬芳场地、全队净化重置并按项数回全队血、强魔攻与复活。',
        '乱霞': '按敌正面强化+1~3 魔攻，威力前吸取敌基础魔防 25% 固伤；敌未睡眠则迷惑（免疫获 1 回合必闪并删最近 2 PP）。miss 无效。',
        '韶光': '威力前免控并召芬芳 4 回合；按召唤/空 PP/受伤/威伤条件删敌 PP 或回己最少 PP 技能（均排除凝香）。必中。',
    }

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        red = loc.get('ningxiang_red')
        if red and red[1] == game.turn:
            n = max(0, n * (100 - red[0]) // 100)
        return n, cap

    def on_skill(self, c, sid):
        if sid == 2783:
            total_abs = sum(abs(v) for v in c.u.stages.values())
            c.l['ningxiang_red'] = [min(40, 25 + 5 * total_abs), c.turn]
            is_last = c.follow and c.k not in c.l.get('follow', ())
            if not is_last:
                c.heal(min(100, 50 + 25 * total_abs))
            if not c.follow:
                res = c.g.apply_status(c.j, '睡眠', deep=True, source=c.i)
                c.log('睡眠', result=res)
                if res == '免疫':
                    c.restore(1, exclude=c.k)
            elif is_last:
                cf = c.g.common_field()
                if cf and cf != '芬芳':
                    clear_board(c.g, '同类非锁定')
                ticks_set = set()
                neg_set = set()
                pos_levels = 0
                for m in c.a.members:
                    ticks_set.update(m.ticks.keys())
                    cleanse(m)
                    for k, v in list(m.stages.items()):
                        if v < 0:
                            neg_set.add(k)
                        elif v > 0:
                            pos_levels += v
                    reset_all(m, force=True)
                n_val = int(len(ticks_set) + 0.5 * len(neg_set) + 0.2 * pos_levels)
                heal_amt = c.u.maximum * (30 + 15 * n_val) // 100
                for m in c.a.members:
                    if m.hp > 0:
                        m.heal(heal_amt)
                bench_alive = c.a.bench()
                if bench_alive and n_val > 0:
                    best_ma = max(bench_alive, key=lambda idx: (c.g.spec[c.i][idx].magic, -idx))
                    c.a.members[best_ma].change('魔攻', min(3, n_val))
                grass_allies = sum(1 for idx in range(len(c.a.members)) if '草' in c.g.spec[c.i][idx].types)
                if n_val >= 5 - grass_allies:
                    dead = [idx for idx, m in enumerate(c.a.members) if m.hp <= 0]
                    if dead:
                        rev_idx = max(dead, key=lambda idx: (sum(c.g.pp[c.i][idx]), -idx))
                        c.a.members[rev_idx].hp = c.a.members[rev_idx].maximum
        elif sid == 2782:
            pos_sum = sum(positive(c.v).values())
            gain = max(1, ceil(pos_sum * 0.5))
            cur_ma = c.u.stages.get('魔攻', 0)
            if cur_ma < 3:
                c.u.change('魔攻', min(gain, 3 - cur_ma))
            dmg = c.q.resist * 25 // 100
            if dmg > 0 and c.v.hp > 0:
                c.strike(dmg)
                c.heal(dmg)
            if '睡眠' not in c.v.ticks:
                res = c.g.apply_status(c.j, '迷惑', source=c.i)
                c.log('迷惑', result=res)
                if res == '免疫':
                    c.sustain('dodge', 1)
                    if c.last is not None:
                        c.delete(2, slots=[c.last])
        elif sid == 2781:
            c.extend_sustain('immune', 4)
            ok = c.field('芬芳', 4)
            other_non_nx = [idx for idx, s in enumerate(c.p.skills) if idx != c.k and s.sid != 2783]
            has_empty = any(c.own[idx] <= 0 for idx in other_non_nx)
            if not ok or has_empty:
                if c.last is not None:
                    c.delete(1, slots=[c.last])
            elif other_non_nx:
                min_idx = min(other_non_nx, key=lambda idx: (c.own[idx], idx))
                c.restore(1, slots=[min_idx])
            c.l['shaoguang_unhurt'] = (c.g.hurt[c.i] == 0)
            if c.l['shaoguang_unhurt']:
                c.delete(1)
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 2781:
            unhurt = c.l.pop('shaoguang_unhurt', False)
            dealt = c.output > 0
            if dealt and c.v.hp > 0:
                c.delete(1)
            if not unhurt and not dealt:
                all_non_nx = [idx for idx, s in enumerate(c.p.skills) if s.sid != 2783]
                if all_non_nx:
                    min_idx = min(all_non_nx, key=lambda idx: (c.own[idx], idx))
                    c.restore(1, slots=[min_idx])
