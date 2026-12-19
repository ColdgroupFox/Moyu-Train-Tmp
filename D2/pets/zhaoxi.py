"""朝曦冰夕插件（无血脉）。"""
from phases import restart_follow
from pets.base import PetPlugin, cleanse


class ZhaoxiPlugin(PetPlugin):
    name = '朝曦冰夕'
    talent_override = ('无血脉', 0)
    default_skills = (1604, 1605, 1606, 1607)
    skill_pool = (1604, 1605, 1606, 1607, 1608)
    self_target_skills = frozenset({1604, 1605})
    protected_skills = frozenset({1604})
    crest = (
        '#8be8ff',
        '#2563eb',
        'M24 5v38M8 14l32 20M40 14 8 34M18 10l6 6 6-6',
    )
    skill_tips = {
        '太初觉醒': '净化回满，6 回合全队受威伤-15%（换下延续至战斗结束），进入觉醒形态 6 回合（免异常与负面）。PP 免疫删除且不可被回复。',
        '时光倒流': '场下存活队友回 30% 朝曦最大精力，最低血队友回全技 1+30% 最大 PP 并+1-1 物攻；自身+1 魔攻免控 2 回合；觉醒形态额外回 40% 血。',
        '绝对时间': '回其他技 1 PP，自身精力<30% 造成 9999 固伤。必中。',
        '寒武纪元': '连发 3 回合，每回合删对手最近技 2 PP 并 30% 概率冰冻对手。miss 无效。',
        '预见未来': '强制穿透锁强倒置敌正面，并使受到的后手伤害变为等量回复精力。miss 无效。',
    }

    def on_round_prepare(self, game, side, pet, mem):
        if mem.get('local', {}).get('taichu_awake', -1) >= game.turn:
            game.battle.teams[side].front.immune_down = True

    def is_skill_immune(self, game, side, pet, mem, status):
        return mem.get('local', {}).get('taichu_awake', -1) >= game.turn

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'taichu_awake':
            if mem.get('local', {}).get('negative', -1) < game.turn:
                game.battle.teams[side].front.immune_down = False
        elif key == 'taichu_def':
            if not mem.get('taichu_def_perm'):
                from team_auras import update
                update(game, side, game.battle.teams[side].active, 'def', '朝曦冰夕:太初觉醒', expired=True)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        td = mem.get('local', {}).get('taichu_def')
        if td and td >= game.turn:
            mem['taichu_def_perm'] = True

    def on_team_defend_scale(self, game, side, slot, mem, atk_pet, def_pet, skill):
        if mem.get('taichu_def_perm') or mem.get('local', {}).get('taichu_def', -1) >= game.turn:
            return 85
        return 100

    def on_check_certain(self, cast, certain):
        if cast.key == 1606:
            return True
        return certain

    def skill_1604(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum)
        c.sustain('taichu_def', 6)
        c.sustain('taichu_awake', 6)
        c.u.immune_down = True
        from team_auras import grant
        grant(c, 'def', '朝曦冰夕:太初觉醒')

    def skill_1605(self, c):
        bench = c.a.bench()
        if bench:
            heal_amt = c.u.maximum * 30 // 100
            for idx in bench:
                c.a.members[idx].heal(heal_amt)
            tgt = min(bench, key=lambda idx: (c.a.members[idx].hp, idx))
            mate = c.a.members[tgt]
            mate_pet = c.g.spec[c.i][tgt]
            for sk_i, sk in enumerate(mate_pet.skills):
                add_pp = 1 + sk.pp * 30 // 100
                c.g.change_pp(c.i, add_pp, slots=[sk_i], member=tgt)
            mate.change('攻击', 1)
            mate.change('攻击', -1)
        c.u.change('魔攻', 1)
        c.extend_sustain('immune', 2)
        if c.l.get('taichu_awake', -1) >= c.turn:
            c.heal(c.u.maximum * 40 // 100)

    def skill_1606(self, c):
        c.restore(1, exclude=c.k)
        if c.i != c.j and c.u.hp * 100 < c.u.maximum * 30 and c.v.hp > 0:
            c.strike(9999)

    def skill_1607(self, c):
        if not c.follow:
            restart_follow(c.l, c.k, 2)
        if c.i != c.j and c.last is not None:
            c.delete(2, [c.last])
        if c.i != c.j and c.g.rng.randrange(100) < 30:
            c.status('冰冻')

    def skill_1608(self, c):
        if c.i != c.j:
            for k, v in list(c.v.stages.items()):
                if v > 0:
                    c.v.change(k, mode='invert', force=True, bypass_lock=True)
        if c.first:
            c.l['convert_later'] = c.turn

    def status_badges(self, game, side, slot, mem):
        out = []
        loc = mem.get('local', {})
        if loc.get('taichu_awake', -1) >= game.turn:
            out.append('太初觉醒')
        if game.memory[side][slot].get('taichu_def_perm') or loc.get('taichu_def', -1) >= game.turn:
            out.append('太初减伤')
        return out
