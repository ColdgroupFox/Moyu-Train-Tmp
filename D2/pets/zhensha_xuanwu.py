"""镇煞玄武（3021）宠物插件（血脉：37 龟灵玄印）。"""
import damage_core
import rules215 as fx
import status_core
from phases import remaining_sustain
from segments import segment
from pets.base import PetPlugin, cleanse


class ZhenshaXuanwuPlugin(PetPlugin):
    name = '镇煞玄武'
    default_skills = (2864, 2865, 2873, 2882)
    skill_pool = (2864, 2865, 2873, 2882)
    self_target_skills = frozenset({2864})
    repeat_skills = {2865: 2}
    independent_skills = {2882: ('效果',)}
    crest = ('#6e5a3a', '#472a6b', 'M24 6L8 16v12l16 14 16-14V16L24 6z')
    skill_tips = {
        '执明': '净化回 50% 血按溢出/已损获盾（上限 100）；5 回合免控、全队防驱逐、用技后追护盾等额固伤、护盾被击破回血。',
        '元斗': '连续 3 回合每回合赋敌 1 层星穹阵（上限 8，威技命中叠盾）；首回合回 PP 恐惧（免疫再删回）并依血差固伤；后续未受伤为队友回血。必中。',
        '天节': '依敌物防增威；威力前造无属性魔法固伤并净化（无异常负面物攻置 1）；先手固伤删全 1 PP，后手波及 15% 物攻。必中。',
        '玄宫': '删本回合 2 PP（星穹阵>=3/>=7 加量）；下回合敌先手-1；未受伤威力后追固伤；对方有任意正负面强化则令自身对应项降 1 级。miss 仍生效。',
    }

    def ignores_evasion(self, cast):
        return bool(cast.p.awake and cast.p.talent_id == 37)

    def on_attack_params(self, cast):
        if cast.p.awake and cast.p.talent_id == 37:
            return {'def_stage_override': 0}
        return {}

    def on_defend_params(self, cast):
        if cast.q.awake and cast.q.talent_id == 37:
            return {'atk_stage_override': 0}
        return {}

    def is_skill_immune(self, game, side, pet, mem, status):
        if remaining_sustain(mem.get('local', {}), 'zhiming', game.turn) > 0:
            return status in status_core.CONTROL
        return False

    def foe_priority_adjust(self, game, owner_side, foe_side, skill, prio):
        if game.info(foe_side)[1].get('local', {}).get('xuangong_prio_turn') == game.turn:
            return prio - 1
        return prio

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        pet = game.info(side)[0]
        loc = mem.setdefault('local', {})
        if pet.awake and pet.talent_id == 37 and main > 0:
            ac = getattr(game, '_active_cast', None)
            kind = 'magic' if (ac and ac.s.magic) else 'phys'
            if loc.get('guiling_kind') == kind:
                red = min(100, loc.get('guiling_red', 40) + 10)
            else:
                red = 40
            loc['guiling_kind'] = kind
            loc['guiling_red'] = red
        return main, fixed, cap

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        pet = game.info(side)[0]
        if pet.awake and pet.talent_id == 37 and n > 0:
            red = mem.get('local', {}).get('guiling_red', 40)
            n = max(0, n - red)
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.setdefault('local', {})
        if result.get('output', 0) > 0:
            loc['took_dmg_turn'] = game.turn
        front = game.battle.teams[side].front
        if result.get('shield_broken') and front.hp > 0 and remaining_sustain(loc, 'zhiming', game.turn) > 0:
            foe_sel = game.selected[1 - side]
            foe_max_pp = game.info(1 - side)[0].skills[foe_sel].pp if foe_sel is not None else 0
            amt = (front.maximum - front.hp) * 10 // 100 + 10 * foe_max_pp
            if amt > 0:
                game.heal(side, amt)

    def on_strike_post(self, cast, result, power):
        if power and cast.l.get('yuandou_turn') == cast.turn:
            cnt = cast.g.info(cast.j)[1].get('xingqiong', 0)
            if cnt > 0:
                cast.u.shield += 5 * cnt

    def on_cast_after(self, cast):
        if not cast.follow and remaining_sustain(cast.l, 'zhiming', cast.turn) > 0 and cast.u.shield > 0:
            foe_side = 1 - cast.i
            if game_front := cast.g.battle.teams[foe_side].front:
                if game_front.hp > 0:
                    segment(cast.g, foe_side, cast.u.shield, source=cast.i, enemy_skill=True)
        if cast.l.pop('xuangong_after', False) and cast.v.hp > 0:
            empty_pp = sum(1 for x in cast.own if x <= 0) + sum(1 for x in cast.enemy if x <= 0)
            amt = min(120, (cast.v.maximum - cast.v.hp) * 15 // 100 + 15 * empty_pp)
            if amt > 0:
                cast.strike(amt)

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        cnt = game.info(foe_side)[1].get('xingqiong', 0)
        return [f'星穹阵 {cnt}'] if cnt > 0 else []

    def skill_2864(self, c):
        cleanse(c.u)
        lost = c.u.maximum - c.u.hp
        half = c.u.maximum // 2
        if c.u.hp * 2 >= c.u.maximum:
            c.u.shield = min(100, max(0, (half - lost) * 40 // 100))
        else:
            c.u.shield = min(100, max(0, (lost - half) * 30 // 100))
        c.heal(c.u.maximum * 50 // 100)
        c.sustain('zhiming', 5)
        c.a.expel_guard(True, duration=5, source=c.a.active)

    def skill_2865(self, c):
        foe_mem = c.g.info(c.j)[1]
        cnt = min(8, foe_mem.get('xingqiong', 0) + 1)
        foe_mem['xingqiong'] = cnt
        c.l['yuandou_turn'] = c.turn
        if not c.follow:
            has_stage = any(v != 0 for v in c.u.stages.values()) or any(v != 0 for v in c.v.stages.values())
            b = 1 if has_stage else 0
            if c.status('恐惧') == '免疫':
                c.restore(1 + b, exclude=c.k)
                c.delete(1 + b)
            else:
                c.restore(1 + b, exclude=c.k)
            if c.u.hp >= c.v.hp:
                amt = max(0, 80 + (c.q.speed - c.p.speed) * 50 // 100)
                if amt > 0:
                    c.strike(amt)
            else:
                amt = (c.v.hp - c.u.hp) * 50 // 100
                if amt > 0:
                    c.strike(amt)
                    c.heal(amt)
        else:
            if c.l.get('took_dmg_turn') != c.turn:
                amt = (c.u.maximum - c.u.hp) * 20 // 100 + 15 * cnt
                if amt > 0:
                    for idx, m in enumerate(c.a.members):
                        if idx != c.a.active and m.hp > 0:
                            m.heal(amt)

    def skill_2873(self, c):
        c.power += min(50, c.q.defense * 10 // 100)
        bad_cnt = len(c.u.ticks) + sum(1 for v in c.u.stages.values() if v < 0)
        pw = 40 + 30 * min(2, bad_cnt)
        stats = damage_core.inputs(c.s, c.p, c.q, c.u, c.v, use_magic=True)
        fixed_dmg = damage_core.formula(c.s, c.p.level, pw, stats, 1, 100)['result']
        if fixed_dmg > 0:
            c.strike(fixed_dmg)
        had_bad = bad_cnt > 0
        cleanse(c.u)
        if not had_bad:
            c.u.stages['攻击'] = 1
        if c.first:
            amt = min(100, c.p.speed * 30 // 100)
            if amt > 0:
                c.strike(amt)
            c.delete(1)
        else:
            atk_val = int(fx.ability(c.u, c.p, '攻击'))
            c.splash(atk_val * 15 // 100)

    def skill_2882(self, c):
        cnt = c.g.info(c.j)[1].get('xingqiong', 0)
        del_n = 2 + int(cnt >= 3) + int(cnt >= 7)
        foe_sel = c.g.selected[c.j]
        if foe_sel is not None:
            c.delete(del_n, [foe_sel])
        c.r['xuangong_prio_turn'] = c.turn + 1
        for k, v in list(c.v.stages.items()):
            if v != 0:
                c.u.change(k, -1)
        if c.l.get('took_dmg_turn') != c.turn:
            c.l['xuangong_after'] = True
