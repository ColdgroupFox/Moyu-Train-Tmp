"""踏云蹦影插件（无血脉）。"""
import rules215 as fx
from phases import restart_follow
from pets.base import PetPlugin, cleanse, reset


class TayunPlugin(PetPlugin):
    name = '踏云蹦影'
    talent_override = ('无血脉', 0)
    default_skills = (1869, 1870, 1871, 1872)
    skill_pool = (1869, 1870, 1871, 1872, 1759)
    self_target_skills = frozenset({1869, 1870, 1871})
    crest = (
        '#7de89a',
        '#1f7a4c',
        'M16 38c0-10 4-20 8-30 4 10 8 20 8 30Zm-8-6c4-6 8-12 16-14-4 8-8 12-16 14Z',
    )
    skill_tips = {
        '碧海灵韵': '净化免控 5 回合；首回合按剩余 PP 为全队存活回血；芬芳环境回血后回本技 2 PP，否则回其他技 1 PP 并按场下低血队友数先自回 80/只。',
        '清歌润雨': '连发 3 回合，每回合全队存活回 30% 魔攻；首回合净化召芬芳 5 回合免控 2 回合；末回合全队回血前+2 魔攻并回碧海灵韵 2 PP。',
        '竹影凝弦': '+1 魔攻，为场下最低血存活队友（靠左优先）回 30% 最大精力与全技能 30% 最大 PP（向上取整），并+1 物攻再-1 物攻。',
        '舞月追云': '非强制重置敌正面并删全技 2 PP，召芬芳 5 回合（成功回碧海灵韵 1 PP，否则删 PP+1 且重置变为强制）。必中。',
    }

    def skill_1869(self, c):
        cleanse(c.u)
        c.extend_sustain('immune', 5)
        if not c.follow:
            team_heal = c.u.maximum * max(0, 100 - 25 * c.own[c.k]) // 100
            if c.g.fields.environment.active == '芬芳':
                if team_heal > 0:
                    c.heal(team_heal)
                    for idx in c.a.bench():
                        c.a.members[idx].heal(team_heal)
                c.restore(2, slots=[c.k])
            else:
                c.restore(1, exclude=c.k)
                low_cnt = sum(1 for idx in c.a.bench() if c.a.members[idx].hp * 100 < c.a.members[idx].maximum * 30)
                if low_cnt > 0:
                    c.heal(80 * low_cnt)
                if team_heal > 0:
                    c.heal(team_heal)
                    for idx in c.a.bench():
                        c.a.members[idx].heal(team_heal)

    def skill_1870(self, c):
        if not c.follow:
            restart_follow(c.l, c.k, 2)
            c.l['qingge_step'] = 1
            cleanse(c.u)
            c.field('芬芳', 5)
            c.extend_sustain('immune', 2)
        else:
            c.l['qingge_step'] = c.l.get('qingge_step', 1) + 1
        if c.l.get('qingge_step') == 3:
            c.u.change('魔攻', 2)
            slots_1869 = [idx for idx, s in enumerate(c.p.skills) if s.sid == 1869]
            if slots_1869:
                c.restore(1, slots=slots_1869)
        heal_amt = fx.ability(c.u, c.p, '魔攻') * 30 // 100
        if heal_amt > 0:
            c.heal(heal_amt)
            for idx in c.a.bench():
                c.a.members[idx].heal(heal_amt)

    def skill_1871(self, c):
        c.u.change('魔攻', 1)
        bench = c.a.bench()
        if bench:
            tgt = min(bench, key=lambda idx: (c.a.members[idx].hp, idx))
            mate = c.a.members[tgt]
            mate.heal(c.u.maximum * 30 // 100)
            mate_pet = c.g.spec[c.i][tgt]
            for sk_i, sk in enumerate(mate_pet.skills):
                add_pp = (sk.pp * 30 + 99) // 100
                if add_pp > 0:
                    c.g.change_pp(c.i, add_pp, slots=[sk_i], member=tgt)
            mate.change('攻击', 1)
            mate.change('攻击', -1)

    def skill_1872(self, c):
        ok = c.field('芬芳', 5)
        if ok:
            if c.i != c.j:
                reset(c.v, force=False)
                c.delete(2)
            slots_1869 = [idx for idx, s in enumerate(c.p.skills) if s.sid == 1869]
            if slots_1869:
                c.restore(1, slots=slots_1869)
        elif c.i != c.j:
            reset(c.v, force=True)
            c.delete(3)
