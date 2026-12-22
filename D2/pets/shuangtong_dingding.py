"""超大双筒丁丁（2900）宠物插件（双血脉：60 冰霜 / 115 双重奏）。"""
from dataclasses import replace
import damage_core
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, positive


class ShuangtongDingdingPlugin(PetPlugin):
    name = '超大双筒丁丁'
    default_talent = 115
    default_skills = (3768, 3769, 3770, 3771)
    skill_pool = (3768, 3769, 3770, 3771, 614, 1708, 1426)
    self_target_skills = frozenset()
    repeat_skills = {3768: 4}
    independent_skills = {3768: ('效果',)}
    protected_skills = frozenset({3771})
    own_restore_exception_skills = frozenset({3771})
    crest = ('#80e5ff', '#2b7de9', 'M24 4l6 10 10 2-7 8 2 12-11-5-11 5 2-12-7-8 10-2z')
    skill_tips = {
        '柠檬吹雪': '净化回 50% 血，5 回合免控召冰雹；赋敌右侧未带冰雪队友冰雪；连发期间每回合命中叠冰晶并造冰系物理固伤（上限 200），未中重置。',
        '双筒碎冰': '有速强加先手；打水火机械召星云否则冰雹；星云必暴且非强魔攻置 1，否则回 150 血并威后+1 魔攻（先手+1 攻/后手+1 速）；敌冰雪<=3 回其他 1 PP。miss 无效。',
        '加倍冰爽': '依敌冰雪数增威；敌有冰雪回卷雪凝霜 1 PP 否则删最近 3 PP；冰冻全队回血；双重奏下回血后低血删全追固伤、满血倒置负面。必中。',
        '卷雪凝霜': '200 固伤删全 2 PP 强重置敌正面；敌连用同技 1 回合必闪；回其他 1 PP，4 回合柠檬吹雪必中且 1 回合免负。必中且 PP 免删。',
        '冰天雪地': '命中后持续发动 6 回合，每回合对非冰系造成对手最大精力 16%~25% 固伤；对冰系必 miss，首回合命中后续对非冰系必中。',
        '凛冬之怒': '降双防删全 1 PP 50% 冰冻，自身受 5% 固伤。必中。',
        '瞬间萌化': '虚弱场上双方 75% 威力伤害 3 回合。miss 无效。',
    }

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid == 3769 and game.battle.teams[side].front.stages.get('速度', 0) > 0:
            return min(3, len(positive(game.battle.teams[side].front)))
        return 0

    def on_check_certain(self, cast, certain):
        if cast.key == 3768 and remaining_sustain(cast.l, 'juanxue_sure', cast.turn) > 0:
            return True
        return certain

    def on_attack_scale(self, cast):
        if cast.p.awake and cast.p.talent_id == 60 and cast.s.element == '冰':
            cast.scale = cast.scale * 125 // 100

    def on_heal_scale(self, cast, n):
        if not cast.follow and cast.p.awake and cast.p.talent_id == 115:
            if cast.u.hp * 2 < cast.u.maximum:
                return cast.u.maximum
        return n

    def on_cast_after(self, cast):
        if cast.l.pop('shuangtong_after', False):
            if cast.g.common_field() == '星云':
                cur = cast.u.stages.get('魔攻', 0)
                if cur != 1:
                    cast.u.change('魔攻', 1 - cur, force=False)
            else:
                if cast.u.stages.get('魔攻', 0) < 3:
                    cast.u.change('魔攻', 1)
                cast.u.change('攻击' if cast.first else '速度', 1)
        if cast.l.pop('jiabei_after', False):
            if cast.output > 0:
                amt = min(200, cast.output * 50 // 100)
                if amt > 0:
                    cast.heal(amt)
                    for idx, m in enumerate(cast.a.members):
                        if idx != cast.a.active and m.hp > 0:
                            m.heal(amt)
            bx_cnt = cast.l.pop('jiabei_bx_cnt', 0)
            if cast.p.awake and cast.p.talent_id == 115:
                if cast.u.hp * 2 < cast.u.maximum:
                    cast.delete(1)
                    cast.restore(1, exclude=cast.k)
                    foe_sel = cast.g.selected[cast.j]
                    foe_pw = cast.q.skills[foe_sel].power if foe_sel is not None else 0
                    aoe = min(200, foe_pw + 30 * bx_cnt)
                    if aoe > 0:
                        cast.strike(aoe)
                        cast.splash(aoe)
                elif cast.u.hp >= cast.u.maximum:
                    for k, v in list(cast.u.stages.items()):
                        if v < 0:
                            cast.u.change(k, mode='invert', force=True)
                    cur_ma = cast.u.stages.get('魔攻', 0)
                    if cur_ma < 1:
                        cast.u.change('魔攻', 1 - cur_ma, force=True)
        if not cast.follow and cast.p.awake and cast.p.talent_id == 115 and cast.s.power > 0 and cast.out.get('check', {}).get('hit', True):
            if cast.u.hp * 2 >= cast.u.maximum and cast.v.hp > 0:
                pos_cnt = len(positive(cast.u))
                neg_cnt = sum(1 for v in cast.v.stages.values() if v < 0)
                pw = cast.s.power + 10 * pos_cnt + 10 * neg_cnt
                rev_skill = replace(cast.s, magic=not cast.s.magic)
                stats = damage_core.inputs(rev_skill, cast.p, cast.q, cast.u, cast.v, use_magic=rev_skill.magic)
                roll = cast.g.rng.randint(80, 100)
                dmg = min(200, damage_core.formula(rev_skill, cast.p.level, pw, stats, 1, roll)['result'])
                if dmg > 0:
                    cast.strike(dmg)

    def status_badges(self, game, side, slot, mem):
        cnt = mem.get('local', {}).get('bingjing', 0)
        return [f'冰晶 {cnt}'] if cnt > 0 else []

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        return ['冰雪'] if game.memory[foe_side][foe_slot].get('bingxue') else []

    def skill_3768(self, c):
        if not c.follow:
            cleanse(c.u)
            c.heal(c.u.maximum * 50 // 100)
            c.extend_sustain('immune', 5)
            c.field('冰雹', 5, True)
            c.l['bingjing'] = 0
            foe_active = c.d.active
            n_foe = len(c.d.members)
            for offset in range(1, n_foe + 1):
                idx = (foe_active + offset) % n_foe
                if c.d.members[idx].hp > 0 and not c.g.memory[c.j][idx].get('bingxue'):
                    c.g.memory[c.j][idx]['bingxue'] = True
                    break
        if c.follow:
            if c.out.get('check', {}).get('hit', True):
                c.l['bingjing'] = c.l.get('bingjing', 0) + 1
                pw = 40 * c.l['bingjing']
                phys_ice = replace(c.s, magic=False, element='冰')
                stats = damage_core.inputs(phys_ice, c.p, c.q, c.u, c.v, use_magic=False)
                roll = c.g.rng.randint(80, 100)
                dmg = min(200, damage_core.formula(phys_ice, c.p.level, pw, stats, 1, roll)['result'])
                if dmg > 0:
                    c.strike(dmg)
            else:
                c.l['bingjing'] = 0

    def skill_3769(self, c):
        if set(c.v.types) & {'水', '火', '机械'}:
            c.field('星云', 4, True)
        else:
            c.field('冰雹', 4, True)
        if c.g.common_field() == '星云':
            c.out['force_crit'] = True
        else:
            c.heal(150)
        bx_cnt = sum(1 for m in c.g.memory[c.j] if m.get('bingxue'))
        if bx_cnt <= 3:
            c.restore(1, exclude=c.k)
        c.l['shuangtong_after'] = True

    def skill_3770(self, c):
        bx_cnt = sum(1 for m in c.g.memory[c.j] if m.get('bingxue'))
        c.power += min(120, 30 * bx_cnt)
        if c.g.memory[c.j][c.d.active].get('bingxue'):
            has_3771 = any(s.sid == 3771 for s in c.p.skills)
            if has_3771:
                slot_3771 = next(idx for idx, s in enumerate(c.p.skills) if s.sid == 3771)
                c.g.change_pp(c.i, 1, slots=[slot_3771], allow_protected=True)
            else:
                c.restore(1, exclude=c.k)
        else:
            prev = c.r.get('previous_cast')
            if prev is not None:
                c.delete(3, [prev])
        c.status('冰冻')
        c.l['jiabei_after'] = True
        c.l['jiabei_bx_cnt'] = bx_cnt


    def skill_3771(self, c):
        c.strike(200)
        c.delete(2)
        from pets.base import reset
        reset(c.v, force=True)
        foe_sel = c.g.selected[c.j]
        if foe_sel is not None and foe_sel == c.r.get('previous_cast'):
            c.sustain('dodge', 1)
        c.restore(1, exclude=c.k)
        c.sustain('juanxue_sure', 4)
        c.sustain('negative', 1)
        c.u.immune_down = True
