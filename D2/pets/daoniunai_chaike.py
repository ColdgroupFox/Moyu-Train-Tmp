"""倒牛奶柴可 (pet_id=3403) — 萌，单血脉：屏障 (126)。"""
from pets.base import PetPlugin, cleanse
from rules28 import ENV


class DaoniunaiChaikePlugin(PetPlugin):
    name = '倒牛奶柴可'
    crest = ('萌', '牛奶', '屏障')
    default_skills = (3901, 3902, 3903, 1426)
    skill_pool = (3901, 3902, 3903, 1426, 2867, 3693, 1740)
    self_target_skills = frozenset({3901})
    repeat_skills = {2867: 2}
    independent_skills = {1740: ('效果',)}

    skill_tips = {
        '柴华横溢': '净化回 50% 血，6 回合免控召乐园：威伤降 30%，用变化技当回合固伤降 40；退场赋下只队友护盾并在其用威力技后吸取自身至多 60 血。',
        '柴影奶光': '清双方盾（成功必闪）；打 100 威无属性物理固伤（上限 200）；随后血低敌回 100 赋混乱标记召梦境-2 速，否则删全 1 吸敌场下 80 回队友并下次威力追固伤。必中。',
        '奶汪拳': '迷惑删本回合 PP（受固伤次数加删），回变化技 1 PP，+1 物攻增威，半血下回血追固伤；本回合升强则锁敌全队 1 回合；任意环境必中-1 速。',
        '黑暗料理': '连发 3 回合：首回合诅咒（免疫回其他 1 PP）；后续回合威力前按除物攻外正负等级追固伤。miss 无效。',
        '该你上场了': '有异常负面则净化并追固伤回首格 1 PP；非 6 号位且 6 号位存活时回合末切至 6 号位。miss 无效。',
        '岁暮天寒': '回 100 血，先手反转敌后手回血。miss 仍生效。',
    }

    def on_enter(self, game, side, old, turn):
        front = game.battle.teams[side].front
        sh = min(200, 100 + (front.maximum - front.hp) * 50 // 100)
        front.shield = max(front.shield, sh)
        if front.hp * 2 < front.maximum:
            from phases import sustain
            _, mem = game.info(side)
            sustain(mem['local'], 'immune', 1, 0, turn)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        if mem.get('local', {}).get('chaihua_active', -1) >= game.turn:
            team = game.battle.teams[side]
            m = team.members[exiting_slot]
            sh = min(200, 50 + (m.maximum - m.hp) * 50 // 100)
            team.shared['next_entry_shield'] = team.shared.get('next_entry_shield', 0) + sh
            team.shared['chaike_milk_source'] = exiting_slot

    def on_ally_active_cast(self, cast, ally_slot, ally_mem):
        src = cast.a.shared.get('chaike_milk_source')
        if src is not None and src != cast.a.active and cast.s.category != '变化' and cast.u.hp > 0:
            donor = cast.a.members[src]
            if donor.hp > 1:
                take_amt = min(60, donor.hp - 1)
                donor.lose(take_amt)
                cast.heal(take_amt)

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem.get('local', {})
        if loc.get('chaihua_active', -1) >= game.turn and main > 0:
            main = max(0, main * 70 // 100)
        if loc.get('chaihua_fixed_turn') == game.turn and not loc.get('chaihua_fixed_used') and fixed > 0:
            loc['chaihua_fixed_used'] = True
            fixed = max(1, fixed - 40)
        return main, fixed, cap

    def on_segment_post(self, game, side, defender, mem, result):
        if result.get('fixed_loss', 0) > 0:
            loc = mem.setdefault('local', {})
            cnt = loc.get('naig_fixed_cnt', 0) if loc.get('naig_fixed_turn') == game.turn else 0
            loc['naig_fixed_turn'] = game.turn
            loc['naig_fixed_cnt'] = min(2, cnt + 1)

    def on_check_certain(self, cast, certain):
        if cast.key == 3903 and cast.g.common_field() in ENV:
            return True
        return certain

    def on_stages_changed(self, game, side, pet, mem, old_own, new_own, old_foe, new_foe):
        if any(new_own.get(k, 0) > old_own.get(k, 0) for k in new_own) or any(new_foe.get(k, 0) > old_foe.get(k, 0) for k in new_foe):
            mem.setdefault('local', {})['any_stage_up_turn'] = game.turn

    def on_skill(self, c, sid):
        if not c.follow and c.l.get('chaihua_active', -1) >= c.turn and c.s.category == '变化':
            c.l['chaihua_fixed_turn'] = c.turn
            c.l['chaihua_fixed_used'] = False
        if sid == 3901:
            cleanse(c.u)
            c.heal(c.u.maximum * 50 // 100)
            c.extend_sustain('immune', 6)
            c.field('乐园', 6)
            c.sustain('chaihua_active', 6)
        elif sid == 3902:
            if c.u.shield > 0 or c.v.shield > 0:
                c.u.shield = 0
                c.v.shield = 0
                c.sustain('dodge', 1)
            if c.v.hp > 0:
                dmg = min(200, max(1, (c.p.level * 2 // 5 + 2) * 100 * c.p.attack // max(1, c.q.defense) // 50 + 2))
                c.strike(dmg)
            if c.u.hp < c.v.hp:
                c.heal(100)
                c.r['lost_mark'] = True
                if c.field('梦境', 4):
                    c.u.change('速度', -2, force=False)
            if c.u.hp >= c.v.hp or c.g.common_field() != '梦境':
                c.delete(1)
                bench_foe = c.d.bench()
                if bench_foe:
                    for idx in bench_foe:
                        c.d.members[idx].lose(min(max(0, c.d.members[idx].hp - 1), 80))
                    for idx in c.a.bench():
                        c.a.members[idx].heal(80)
                c.l['chaiying_next_fixed'] = True
        elif sid == 3903:
            c.status('迷惑')
            extra_pp = c.l.pop('naig_fixed_cnt', 0) if c.l.get('naig_fixed_turn') == c.turn else 0
            if c.g.selected[c.j] is not None:
                c.delete(2 + extra_pp, slots=[c.g.selected[c.j]])
            status_slots = [idx for idx, s in enumerate(c.p.skills) if s.category == '变化']
            if status_slots:
                c.restore(1, slots=status_slots)
            if c.u.stages.get('攻击', 0) < 3:
                c.u.change('攻击', 1)
            cute_cnt = sum(1 for idx in c.a.bench() if '萌' in c.g.spec[c.i][idx].types)
            c.power += min(80, c.u.hp * 10 // 100 + 7 * cute_cnt)
            if c.u.hp * 2 < c.u.maximum:
                amt = min(150, 50 + (c.u.maximum - c.u.hp) * 20 // 100)
                c.heal(amt)
                if c.v.hp > 0:
                    c.strike(amt)
            if c.l.get('any_stage_up_turn') == c.turn:
                for k in ('攻击', '魔攻', '防御', '魔防', '速度', '命中', '闪避'):
                    c.d.lock_stage(k, duration=1, source=f'{c.i}/{c.a.active}/3903')
            if c.g.common_field() in ENV:
                c.u.change('速度', -1, force=False)
        elif sid == 2867:
            if not c.follow:
                res = c.g.apply_status(c.j, '诅咒', source=c.i)
                c.log('诅咒', result=res)
                if res == '免疫':
                    c.restore(1, exclude=c.k)
            else:
                abs_sum = sum(abs(v) for k, v in c.u.stages.items() if k != '攻击')
                if abs_sum > 0 and c.v.hp > 0:
                    c.strike(min(90, 15 * abs_sum))
        elif sid == 3693:
            bad = len(c.u.ticks) + sum(1 for v in c.u.stages.values() if v < 0)
            if bad > 0:
                cleanse(c.u)
                if c.v.hp > 0:
                    c.strike(min(300, 50 * bad))
                c.restore(1, slots=[0])
            if c.a.active != 5 and len(c.a.members) > 5 and c.a.members[5].hp > 0:
                c.a.active = 5
        elif sid == 1740:
            c.heal(100)
            if c.first:
                c.r['reverse'] = max(c.r.get('reverse', -1), c.turn)
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.s.category != '变化' and c.l.pop('chaiying_next_fixed', False) and c.v.hp > 0:
            c.strike(min(120, max(c.q.defense, c.q.resist) * 25 // 100))
