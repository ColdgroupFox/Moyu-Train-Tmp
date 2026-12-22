"""戴安娜（2665）宠物插件。"""
from pets.base import PetPlugin, cleanse, reset_all


class DaiannaPlugin(PetPlugin):
    name = '戴安娜'
    talent_override = (0, '')
    default_skills = (2379, 2380, 2381, 1455)
    skill_pool = (2379, 2380, 2381, 1455, 614)
    self_target_skills = frozenset({2379})
    crest = ('#80deea', '#5c6bc0', 'M24 6a14 14 0 1 0 12 22A10 10 0 1 1 24 6z')
    skill_tips = {
        '玉凝': '净化回 40% 血，5 回合免控；受任意伤-30% 并+1 月蚀（上限 10）；受威力伤概率冰冻对手，失败删敌全技并回己其他技 1 PP（月蚀<=3 时 2 PP）。',
        '清辉': '召冰雹 5 回合强重置正负面追固伤；敌无异常冰冻（免疫按月蚀与敌速回血波及，玉凝 0 PP 回 2）；敌有异常按月蚀增威并为己存活队友回血。必中。',
        '碧华': '月蚀>=4 必中、>=8 且有天气必暴；先手反转敌后手回血，后手+1 魔攻（上限 3）。miss 无效。',
        '寒冰裁决': '虚弱对手 25% 威力伤害 3 回合（提前换下延续至对手换下）。必中。',
        '冰天雪地': '命中后持续发动 6 回合，每回合对非冰系造成对手最大精力 16%~25% 固伤；对冰系必 miss，首回合命中后续对非冰系必中。',
    }

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n > 0 and mem.get('local', {}).get('yuning', -1) >= game.turn:
            n = n * 70 // 100
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.setdefault('local', {})
        if loc.get('yuning', -1) >= game.turn and result.get('output', 0) > 0:
            prev_ys = loc.get('yueshi', 0)
            loc['yueshi'] = min(10, prev_ys + 1)
            if result.get('power_output', 0) > 0:
                loc['_yuning_power_hit'] = True

    def on_cast_reaction(self, cast, hit):
        if cast.i == cast.j:
            return
        def_side = cast.j
        loc = cast.r
        if not loc.pop('_yuning_power_hit', False):
            return
        if loc.get('yuning', -1) < cast.turn:
            return
        dead_allies = sum(1 for m in cast.b.teams[def_side].members if m.hp <= 0)
        chance = 50 + 10 * dead_allies
        foe_side = cast.i
        froze = False
        if cast.b.teams[foe_side].front.hp > 0 and cast.g.rng.randint(1, 100) <= chance:
            res = cast.g.apply_status(foe_side, '冰冻', source=def_side)
            froze = res in ('已记录', '已刷新')
        if not froze:
            cnt = 2 if loc.get('yueshi', 0) <= 3 else 1
            cast.g.change_pp(foe_side, -cnt)
            if cast.b.teams[def_side].front.hp > 0:
                cast.g.change_pp(def_side, cnt, exclude_ids=(2379,))

    def on_check_certain(self, cast, certain):
        if cast.key == 2380:
            return True
        if cast.key == 2381 and cast.l.get('yueshi', 0) >= 4:
            return True
        return certain

    def on_exit(self, game, side, exiting_slot, pet, mem):
        opp_loc = game.info(1 - side)[1].get('local', {})
        pw = opp_loc.get('power_weak')
        if pw and (pw.get('owner') == (side, exiting_slot) or pw.get('source') == [side, exiting_slot]) and pw.get('until', -1) >= game.turn:
            pw['perm'] = True

    def status_badges(self, game, side, slot, mem):
        ys = mem.get('local', {}).get('yueshi', 0)
        return [f'月蚀 {ys}'] if ys > 0 else []

    def skill_2379(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 40 // 100)
        c.extend_sustain('immune', 5)
        c.sustain('yuning', 5)

    def skill_2380(self, c):
        c.field('冰雹', 5, True)
        if c.i != c.j:
            tot = reset_all(c.v, force=True, bypass_lock=True)
            c.strike(min(200, 50 + 30 * tot))
        foe_u = c.b.teams[1 - c.i].front
        foe_spec = c.g.info(1 - c.i)[0]
        if not foe_u.ticks:
            if c.i != c.j and c.status('冰冻') == '免疫':
                ys = c.l.get('yueshi', 0)
                amt = 30 + ys * foe_spec.speed * 7 // 100
                c.heal(amt)
                c.splash(amt)
                for idx, s in enumerate(c.p.skills):
                    if s.sid == 2379 and c.own[idx] <= 0:
                        c.restore(2, slots=[idx])
                        break
        else:
            ys = c.l.get('yueshi', 0)
            c.power += 8 * ys
            heal_amt = 50 + 20 * ys
            for idx, m in enumerate(c.a.members):
                if idx != c.a.active and m.hp > 0:
                    m.heal(heal_amt)

    def skill_2381(self, c):
        ys = c.l.get('yueshi', 0)
        if ys >= 8 and c.g.fields.weather.active:
            c.out['force_crit'] = True
        if c.first:
            if c.i != c.j:
                c.r['reverse'] = max(c.r.get('reverse', -1), c.turn)
        elif c.u.stages.get('魔攻', 0) < 3:
            c.u.change('魔攻', 1)
