"""逆天玄武（2584）宠物插件（血脉：19 龟灵重铠）。"""
import damage_core
import status_core
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse


class NitianXuanwuPlugin(PetPlugin):
    name = '逆天玄武'
    default_skills = (2277, 2279, 2278, 2280)
    skill_pool = (2277, 2279, 2278, 2280, 1326)
    self_target_skills = frozenset({2277})
    repeat_skills = {2279: 2}
    independent_skills = {2279: ('效果',)}
    pierce_skills = frozenset({2279})
    crest = ('#5d4037', '#311b92', 'M24 6L8 16v14l16 12 16-12V16z')
    skill_tips = {
        '筮象': '无异常且血>50% 回 30% 血且 5 回合限伤 25%；否则净异常回 80% 已损限伤 20%；5 回合免控且全队防驱逐。',
        '断彖': '连续 3 回合赋敌 1 层逆转（满 8 层威力伤反作用于自身）；首回合依血差固伤；后续回合追固伤全队回血。miss 仍生效且穿透反弹。',
        '探赜': '有异常负面造无属性固伤并净化；恐惧（免疫魔攻置 1 删全 1 PP）；依敌魔防增威；先手删全 1 追固伤，后手波及。必中。',
        '卦辞': '删最近 2 PP，下回合先手+2；威力前复制敌负面并依敌正面获-1 级。miss 仍生效。',
        '泄洪': '依敌正面增威并非强制重置（失败再+125 威）。miss 无效。',
    }

    def ignores_evasion(self, cast):
        return bool(cast.p.awake and cast.p.talent_id == 19)

    def on_attack_params(self, cast):
        if cast.p.awake and cast.p.talent_id == 19:
            return {'def_stage_override': 0}
        return {}

    def on_defend_params(self, cast):
        if cast.q.awake and cast.q.talent_id == 19:
            return {'atk_stage_override': 0}
        return {}

    def order_force(self, game, side, own_base_prio, foe_base_prio, own_skill, foe_skill):
        pet, _ = game.info(side)
        if pet.awake and pet.talent_id == 19 and own_base_prio == foe_base_prio:
            return -1
        return 0

    def is_skill_immune(self, game, side, pet, mem, status):
        if remaining_sustain(mem.get('local', {}), 'shixiang', game.turn) > 0:
            return status in status_core.CONTROL
        return False

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem.get('local', {})
        if remaining_sustain(loc, 'shixiang', game.turn) > 0:
            pct = loc.get('shixiang_cap_pct', 25)
            front = game.battle.teams[side].front
            cval = front.maximum * pct // 100
            cap = cval if cap is None else min(cap, cval)
        return main, fixed, cap

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        cnt = game.info(foe_side)[1].get('nizhuan', 0)
        return [f'逆转 {cnt}'] if cnt > 0 else []

    def skill_2277(self, c):
        if not c.u.ticks and c.u.hp * 2 > c.u.maximum:
            c.heal(c.u.maximum * 30 // 100)
            c.l['shixiang_cap_pct'] = 25
        else:
            if '睡眠' in c.u.ticks:
                c.u.deep_sleep = False
            c.u.ticks.clear()
            c.heal((c.u.maximum - c.u.hp) * 80 // 100)
            c.l['shixiang_cap_pct'] = 20
        c.sustain('shixiang', 5)
        c.a.expel_guard(True, duration=5, source=c.a.active)

    def skill_2279(self, c):
        foe_mem = c.g.info(c.j)[1]
        cnt = min(8, foe_mem.get('nizhuan', 0) + 1)
        foe_mem['nizhuan'] = cnt
        if not c.follow:
            if c.u.hp >= c.v.hp:
                amt = max(0, 80 + (c.q.speed - c.p.speed) * 50 // 100)
                if amt > 0:
                    c.strike(amt)
            else:
                amt = (c.v.hp - c.u.hp) * 50 // 100
                if amt > 0:
                    c.strike(amt)
                    c.heal(amt)
            if any(v != 0 for v in c.u.stages.values()) or any(v != 0 for v in c.v.stages.values()):
                c.restore(1, exclude=c.k)
            if c.g.hurt[c.i] == 0:
                c.restore(1, slots=[c.k])
        else:
            amt = (c.u.maximum - c.u.hp) * 20 // 100 + 15 * cnt
            if amt > 0:
                c.strike(amt)
                h = amt * 50 // 100
                if h > 0:
                    c.heal(h)
                    for idx, m in enumerate(c.a.members):
                        if idx != c.a.active and m.hp > 0:
                            m.heal(h)

    def skill_2278(self, c):
        st_cnt = len(c.u.ticks)
        neg_cnt = sum(1 for v in c.u.stages.values() if v < 0)
        if st_cnt > 0 or neg_cnt > 0:
            pw = 10 + 30 * st_cnt + 20 * neg_cnt
            stats = damage_core.inputs(c.s, c.p, c.q, c.u, c.v, use_magic=True)
            dmg = damage_core.formula(c.s, c.p.level, pw, stats, 1, 85)['result']
            if dmg > 0:
                c.strike(dmg)
            cleanse(c.u)
        if c.status('恐惧') == '免疫':
            c.u.stages['魔攻'] = 1
            c.delete(1)
        c.power += c.q.resist * 5 // 100
        if c.first:
            c.delete(1)
            c.strike(c.p.speed * 65 // 100)
        else:
            c.splash(c.p.magic * 15 // 100)
