"""鬼魅雪影（2578）宠物插件。"""
import rules215 as fx
from phases import remaining_sustain
from timing import activate_third_plugin
from pets.base import PetPlugin, cleanse, reset


class GuimeiXueyingPlugin(PetPlugin):
    name = '鬼魅雪影'
    talent_override = (0, '')
    default_skills = (2385, 2386, 2387, 1581)
    skill_pool = (2385, 2386, 2387, 1581, 1492)
    self_target_skills = frozenset({2385})
    crest = ('#b3e5fc', '#4a148c', 'M24 4l6 10 10 4-10 4-6 10-6-10-10-4 10-4z')
    skill_tips = {
        '雪与冰心': '净化召冰雹 6 回合，5 回合免控免负；敌半血以下为其回血；每回合降威力伤；受威力伤重置敌正面（>=4 强制）；低血低于对手回血差。',
        '凛如霜雪': '雪与冰心空 PP 时回 2 PP；未中删全 2 回诡影娃娃 1 PP（不免冰冻 9999 固伤）；命中增威（打后敌<=50% 血下次必 miss）。',
        '诡影娃娃': '依敌四维最高项波及；攻>=防删敌威力 2 PP 并回己其他威力 1 PP，否则删敌变化 2 PP、回己其他变化 1 PP 并令敌 3 回合额外耗 1 PP。必中。',
        '纯白': '穿透锁强重置双方强化并锁定全场 5 回合。必中。',
        '幽冥刻印': '恐惧对手，被免疫删全技 1 PP。miss 无效。',
    }

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem.get('local', {})
        if remaining_sustain(loc, 'xueyu', game.turn) > 0:
            front = game.battle.teams[side].front
            foe_front = game.battle.teams[1 - side].front
            if foe_front.hp > 0 and foe_front.hp * 2 <= foe_front.maximum:
                game.heal(1 - side, front.maximum * 25 // 100 + pet.magic * 10 // 100)
            if loc.get('xueyu_start_turn') != game.turn and front.hp > 0 and front.hp * 5 <= front.maximum and front.hp < foe_front.hp:
                game.heal(side, foe_front.hp - front.hp)

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if main > 0 and remaining_sustain(mem.get('local', {}), 'xueyu', game.turn) > 0:
            front = game.battle.teams[side].front
            foe_front = game.battle.teams[1 - side].front
            red = 50 + (front.maximum - front.hp) * 10 // 100 + foe_front.hp * 18 // 100
            main = max(0, main - red)
        return main, fixed, cap

    def on_power_hit_reflect(self, cast, n, result):
        if remaining_sustain(cast.r, 'xueyu', cast.turn) > 0:
            pos_lv = sum(v for v in cast.u.stages.values() if v > 0)
            reset(cast.u, force=(pos_lv >= 4))

    def on_cast_before_script(self, cast, hit):
        if cast.key == 2386:
            for idx, s in enumerate(cast.p.skills):
                if s.sid == 2385 and cast.own[idx] <= 0:
                    cast.restore(2, slots=[idx])

    def on_cast_miss(self, cast):
        if cast.key == 2386:
            cast.delete(2)
            for idx, s in enumerate(cast.p.skills):
                if s.sid == 2387:
                    cast.restore(1, slots=[idx])
            if not cast.g.immune(cast.j, '冰冻'):
                cast.strike(9999)

    def on_cast_after(self, cast):
        if cast.key == 2386 and cast.out.get('check', {}).get('hit'):
            if cast.v.hp > 0 and cast.v.hp * 2 <= cast.v.maximum:
                blind = cast.m.setdefault('blind', {})
                blind[str(cast.k)] = 1

    def extra_pp_cost(self, game, actor_side, owner_side, owner_pet, owner_mem, skill):
        if actor_side != owner_side and remaining_sustain(owner_mem.get('local', {}), 'guiying_extra_pp', game.turn) > 0:
            return True
        return False

    def on_exit(self, game, side, exiting_slot, pet, mem):
        foe_team = game.battle.teams[1 - side]
        src = f'chunbai_{side}_{exiting_slot}'
        for k, lock in list(foe_team.stage_locks.items()):
            if lock.get('source') == src:
                lock['duration'] = None

    def skill_2385(self, c):
        cleanse(c.u)
        c.field('冰雹', 6, True)
        c.extend_sustain('immune', 5)
        c.sustain('negative', 5)
        c.u.immune_down = True
        c.sustain('xueyu', 5)
        c.l['xueyu_start_turn'] = c.turn
        if c.v.hp * 2 <= c.v.maximum:
            c.g.heal(c.j, c.u.maximum * 25 // 100 + c.p.magic * 10 // 100)

    def skill_2386(self, c):
        if c.g.immune(c.j, '冰冻'):
            c.power += c.v.hp * 10 // 100 + (c.u.maximum - c.u.hp) * 15 // 100
        else:
            c.power += 500

    def skill_2387(self, c):
        atk = int(fx.ability(c.v, c.q, '攻击'))
        mag = int(fx.ability(c.v, c.q, '魔攻'))
        df = int(fx.ability(c.v, c.q, '防御'))
        rs = int(fx.ability(c.v, c.q, '魔防'))
        mx = max(atk, mag, df, rs)
        c.splash(min(150, mx * 20 // 100))
        if max(atk, mag) >= max(df, rs):
            pw_foe = [idx for idx, s in enumerate(c.q.skills) if s.power > 0]
            if pw_foe:
                c.delete(2, pw_foe)
            pw_own = [idx for idx, s in enumerate(c.p.skills) if s.power > 0 and idx != c.k]
            if pw_own:
                c.restore(1, slots=pw_own)
        else:
            st_foe = [idx for idx, s in enumerate(c.q.skills) if s.category == '变化']
            if st_foe:
                c.delete(2, st_foe)
            st_own = [idx for idx, s in enumerate(c.p.skills) if s.category == '变化' and idx != c.k]
            if st_own:
                c.restore(1, slots=st_own)
            c.sustain('guiying_extra_pp', 3)
            opp = 1 - c.i
            activate_third_plugin([c.g.info(x)[1]['local'] for x in (0, 1)], c.l, [opp, c.b.teams[opp].active])
