"""噬魂战龙王（2328）宠物插件。"""
from pets.base import PetPlugin, cleanse, reset


class ShihunZhanlongwangPlugin(PetPlugin):
    name = '噬魂战龙王'
    talent_override = (0, '')
    default_skills = (1726, 1727, 1728, 1729)
    skill_pool = (1726, 1727, 1728, 1729)
    self_target_skills = frozenset({1726})
    crest = ('#ef5350', '#263238', 'M24 4l10 14-4 22H18L14 18z')
    skill_tips = {
        '魂逝龙息': '净化免控免负 6 回合，+1 物攻；吸双方场下除噬魂战龙王外的龙系 100 血回己并获等额护盾（下回合清）；依该数量回 PP 并场下存活队友+1 物攻。',
        '噬魂杀戮': '依双方场下阵亡数增威，恐惧对手；我方阵亡数>敌方删全 2 PP。miss 无效。',
        '血饮狂刀': '威力前+1 物攻；威后按（80%+20%*双方场下存活龙系数）威力伤害回血。miss 仅+1 物攻。',
        '绝杀': '敌血低于阈值取消威力造 9999 固伤；否则穿透锁强强制重置敌正面并追 60*重置等级固伤。必中。',
    }

    def on_cast_miss(self, cast):
        if cast.key == 1728:
            cast.u.change('攻击', 1)

    def on_cast_after(self, cast):
        if cast.l.pop('xueyin_after', False) and cast.output > 0:
            dragon_alive = 0
            for s in (0, 1):
                team = cast.g.battle.teams[s]
                for idx in team.bench():
                    if team.members[idx].hp > 0 and '龙' in cast.g.spec[s][idx].types:
                        dragon_alive += 1
            cast.heal(cast.output * (80 + 20 * dragon_alive) // 100)

    def skill_1726(self, c):
        cleanse(c.u)
        c.extend_sustain('immune', 6)
        c.sustain('negative', 6)
        c.u.immune_down = True
        c.u.change('攻击', 1)
        total_drain = 0
        dragon_cnt = 0
        for s in (0, 1):
            team = c.g.battle.teams[s]
            for idx in team.bench():
                if '龙' in c.g.spec[s][idx].types and c.g.spec[s][idx].name != '噬魂战龙王':
                    dragon_cnt += 1
                    mate = team.members[idx]
                    if mate.hp > 1:
                        take = min(100, mate.hp - 1)
                        total_drain += mate.lose(take)
        if total_drain > 0:
            c.heal(total_drain)
            c.u.shield = total_drain
            c.sustain('canyan_shield_clear', 1)
        if dragon_cnt >= 1:
            c.restore(1, slots=[c.k])
        if dragon_cnt >= 4:
            c.restore(1, exclude=c.k)
            for idx in c.a.bench():
                m = c.a.members[idx]
                if m.hp > 0:
                    m.change('攻击', 1)

    def skill_1727(self, c):
        dead_total = sum(1 for s in (0, 1) for idx in c.g.battle.teams[s].bench() if c.g.battle.teams[s].members[idx].hp <= 0)
        c.power += 40 * dead_total
        c.status('恐惧')
        own_dead = sum(1 for m in c.a.members if m.hp <= 0)
        foe_dead = sum(1 for m in c.d.members if m.hp <= 0)
        if own_dead > foe_dead:
            c.delete(2)

    def skill_1728(self, c):
        c.u.change('攻击', 1)
        c.l['xueyin_after'] = True

    def skill_1729(self, c):
        dragon_ally = sum(1 for idx in c.a.bench() if '龙' in c.g.spec[c.i][idx].types)
        thresh = min(450, 200 + 50 * dragon_ally)
        if c.v.hp < thresh:
            c.power = 0
            c.strike(9999)
        else:
            tot = reset(c.v, force=True, rule='穿透锁强')
            if tot > 0:
                c.strike(60 * tot)
