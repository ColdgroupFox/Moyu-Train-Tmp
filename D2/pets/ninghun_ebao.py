"""凝魂恶豹 (pet_id=3174) — 毒/恶魔，双血脉：淬毒 (74) / 诡诈 (75)。"""
from pets.base import PetPlugin, cleanse, reset_all


class NinghunEbaoPlugin(PetPlugin):
    name = '凝魂恶豹'
    crest = ('毒', '恶魔', '凝魂')
    default_skills = (3276, 3277, 3278, 3279)
    default_talent = 74

    skill_tips = {
        '孤爪一闪': '净化，先手降敌后手回血 50%，威力后回（200+威伤，上限 500；后手 300+威伤，上限 600）；6 回合免控免负且按双方 PP 总和降低所受威伤。必中。',
        '蓄力冲锋': '威力前+1 物攻、中毒、重置敌正负面（正>负则强制）、召血月（失败瘴气）4 回合；威力后追加 1 段等额固伤。必中。',
        '三重爪影': '威力前回 150 血、恐惧、删全技 1 PP（天气下额外删最近 1 PP，环境下波及 100 并回己队友 100）；威力后追加 2 段等额固伤。miss 无效。',
        '锁敌之爪': '奇数回合回上回合技能 1 PP，偶数回合回其他技能 1 PP；半血以下且场下有全空 PP 队友时将其置 0 血、双方禁疗至敌换下并依血差获盾或减伤 50；威力后追 3 段等额固伤。必中。',
    }

    def on_attack_scale(self, cast):
        if not cast.p.awake:
            return
        if cast.p.talent_id == 74 and cast.s.element == '毒':
            cast.scale = cast.scale * 125 // 100
        elif cast.p.talent_id == 75 and cast.s.element == '恶魔':
            cast.scale = cast.scale * 125 // 100

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if main <= 0:
            return main, fixed, cap
        loc = mem.get('local', {})
        red = 0
        if loc.get('guzhua_active', -1) >= game.turn:
            foe_side = 1 - side
            foe_pet = game.info(foe_side)[0]
            own_slot = game.battle.teams[side].active
            foe_max_sum = sum(s.pp for s in foe_pet.skills)
            own_lost_sum = sum(max(0, s.pp - game.pp[side][own_slot][idx]) for idx, s in enumerate(defender.skills))
            red += 2 * (foe_max_sum + own_lost_sum)
        if loc.get('suodi_red'):
            red += 50
        if red > 0:
            main = max(1, main - red)
        return main, fixed, cap

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        owner_mem.get('local', {}).pop('suodi_red', None)

    def on_skill(self, c, sid):
        if sid == 3276:
            cleanse(c.u)
            if c.first and c.i != c.j:
                c.v.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 50, 1)
            c.extend_sustain('immune', 6)
            c.sustain('negative', 6)
            c.u.immune_down = True
            c.sustain('guzhua_active', 6)
        elif sid == 3277:
            c.u.change('攻击', 1)
            if c.i != c.j:
                c.status('中毒')
                pos_sum = sum(v for v in c.v.stages.values() if v > 0)
                neg_sum = sum(-v for v in c.v.stages.values() if v < 0)
                is_force = pos_sum > neg_sum
                reset_all(c.v, force=is_force, bypass_lock=is_force)
            if not c.field('血月', 4):
                c.field('瘴气', 4)
        elif sid == 3278:
            c.heal(150)
            if c.i != c.j:
                c.status('恐惧')
                c.delete(1)
            if c.g.fields.weather.active:
                if c.i != c.j and c.last is not None:
                    c.delete(1, slots=[c.last])
            elif c.g.fields.environment.active:
                if c.i != c.j:
                    c.splash(100)
                for idx in c.a.bench():
                    c.a.members[idx].heal(100)
        elif sid == 3279:
            if c.turn % 2 == 1:
                prev = c.l.get('previous_cast')
                if prev is not None:
                    c.restore(1, slots=[prev])
            else:
                c.restore(1, exclude=c.k)
            if c.u.hp * 2 <= c.u.maximum:
                empty_mates = [
                    idx for idx in c.a.bench()
                    if all(pp <= 0 for pp in c.g.pp[c.i][idx])
                ]
                if empty_mates:
                    for idx in empty_mates:
                        c.a.members[idx].hp = 0
                    foe_side = 1 - c.i
                    foe_u = c.b.teams[foe_side].front
                    c.g.info(foe_side)[1].setdefault('local', {})['both_no_heal'] = True
                    if c.u.hp > foe_u.hp:
                        diff = c.u.hp - foe_u.hp
                        from segments import segment
                        segment(c.g, c.i, diff, source=c.i)
                        if c.u.hp > 0:
                            c.u.shield = diff
                    else:
                        c.l['suodi_red'] = True

    def on_cast_after(self, c):
        if c.key == 3276:
            if c.u.hp > 0:
                cap = 500 if c.first else 600
                base = 200 if c.first else 300
                c.heal(min(cap, base + c.output))
            return
        if c.output <= 0 or c.i == c.j:
            return
        if c.key in (3277, 3278, 3279) and c.v.hp > 0:
            segs = {3277: 1, 3278: 2, 3279: 3}[c.key]
            for _ in range(segs):
                if c.v.hp <= 0:
                    break
                c.strike(c.output)
