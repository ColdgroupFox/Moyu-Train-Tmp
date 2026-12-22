"""阿努拉尼（3004）宠物插件。"""
from fractions import Fraction
from extensions214 import clear_board
from pets.base import PetPlugin, cleanse, positive, reset


class AnulaniPlugin(PetPlugin):
    name = '阿努拉尼'
    talent_override = (0, '')
    default_skills = (2796, 2797, 2798, 2799)
    skill_pool = (2796, 2797, 2798, 2799, 1284)
    self_target_skills = frozenset({2796})
    repeat_skills = {2797: 3}
    independent_skills = {2797: ('效果',)}
    crest = ('#6a3fb5', '#2a1a4a', 'M24 6l12 10-4 20H16l-4-20L24 6z')
    skill_tips = {
        '幽冥终章': '净化回满血清场；6 回合免控免负、降固伤 40、降威力伤 60（有天气环境 80）；主动威力技 miss 删敌最近技 PP 并回 50*删除量血。',
        '亡灵续曲': '连续 4 回合每回合全队回血并追固伤；期间阵亡清并锁无天气 2 回合、删敌全技 PP 并清空阵亡队友 PP；首回合幽冥终章空 PP 免控 1 回合。miss 仍生效。',
        '恶魔典籍': '按双方恶魔/机械/武系宠数增威；恐惧被免疫删全 1 并闪避后手；依双方正面强化依次判定加抗性/强重置清锁无天气/删全 1。miss 无效。',
        '噬魂之镰': '依双防增威并+1 物攻（上限 2）；无异常负面删本回合 2 PP 否则回其他技后净化（以上必中）；命中后先手再增威并回 30% 威伤，后手回其他技 1 PP（抵抗额外回本技 1 PP）。',
        '借尸还魂': '自损 9999 血，为场下精力未满存活队友回 50% 血并赋予魔攻强化。',
    }

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if mem.get('local', {}).get('youming', -1) >= game.turn:
            if fixed > 0:
                fixed = max(0, fixed - 40)
            if main > 0:
                red = 80 if game.common_field() else 60
                main = max(0, main - red)
        return main, fixed, cap

    def on_cast_miss(self, cast):
        if not cast.follow and cast.u.hp > 0 and cast.i != cast.j and cast.s.power > 0 and cast.l.get('youming', -1) >= cast.turn:
            prev = cast.r.get('last')
            if prev is not None:
                del_n = int(2 + 0.14 * cast.q.skills[prev].pp + 0.5)
                cast.delete(del_n, [prev])
                cast.heal(50 * del_n)
        if cast.key == 2799 and cast.u.hp > 0:
            self._skill_2799_certain(cast)

    def on_ko(self, game, side, slot, pet, mem, emit):
        if mem.get('local', {}).get('wangling', -1) >= game.turn:
            clear_board(game, '无条件')
            from extensions214 import cast_ground
            cast_ground(game, side, '锁定', 2, True)
            foe = 1 - side
            game.change_pp(foe, -2)
            import pp_core
            dead_bench = []
            for idx, m in enumerate(game.battle.teams[foe].members):
                if m.hp <= 0:
                    sks = game.spec[foe][idx].skills
                    rem = sum(
                        game.pp[foe][idx][k]
                        for k in range(len(game.pp[foe][idx]))
                        if not pp_core.protected_slot(sks[k].sid, k, m.defence)
                    )
                    if rem > 0:
                        dead_bench.append((idx, rem))
            if dead_bench:
                tgt_idx, _ = max(dead_bench, key=lambda item: (item[1], -item[0]))
                tgt_sks = game.spec[foe][tgt_idx].skills
                tgt_m = game.battle.teams[foe].members[tgt_idx]
                for k in range(len(game.pp[foe][tgt_idx])):
                    if not pp_core.protected_slot(tgt_sks[k].sid, k, tgt_m.defence):
                        game.pp[foe][tgt_idx][k] = 0
            else:
                game.change_pp(foe, -1)

    def on_cast_after(self, cast):
        if cast.l.pop('shihun_after', False):
            if cast.first:
                if cast.output > 0 and cast.u.hp > 0:
                    cast.heal(cast.output * 30 // 100)
            else:
                rel = Fraction(cast.out.get('relation', '1'))
                cast.restore(1, exclude=cast.k)
                if rel < 1:
                    cast.restore(1, slots=[cast.k])

    def skill_2796(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum)
        clear_board(c.g, '无条件')
        c.extend_sustain('immune', 6)
        c.sustain('negative', 6)
        c.u.immune_down = True
        c.sustain('youming', 6)

    def skill_2797(self, c):
        if not c.follow:
            c.sustain('wangling', 4)
            for idx, s in enumerate(c.p.skills):
                if s.sid == 2796 and c.own[idx] <= 0:
                    c.extend_sustain('immune', 1)
                    break
        foe_front = c.b.teams[1 - c.i].front
        team_heal = max(30, min(100, (foe_front.hp - c.u.hp) * 30 // 100))
        c.heal(team_heal)
        for idx, m in enumerate(c.a.members):
            if idx != c.a.active and m.hp > 0:
                m.heal(team_heal)
        if c.i != c.j and c.v.hp > 0:
            foe_lost = c.v.maximum - c.v.hp
            if c.g.common_field():
                dmg = min(200, 60 + foe_lost * 15 // 100)
            else:
                dmg = min(150, 40 + foe_lost * 15 // 100)
            c.strike(dmg)

    def skill_2798(self, c):
        cnt = sum(
            1
            for side_pets in c.g.spec
            for pet in side_pets
            if set(pet.types) & {'武', '恶魔', '机械'}
        )
        c.power += 10 * cnt
        if c.i != c.j and c.status('恐惧') == '免疫':
            c.delete(1)
            c.sustain('later', 1)
            c.l['report_later_miss_turn'] = c.turn
        own_pos = positive(c.u)
        foe_front = c.b.teams[1 - c.i].front
        foe_pos = positive(foe_front)
        if not (set(own_pos) - {'攻击'}) and foe_pos:
            c.u.change('防御' if c.q.attack >= c.q.magic else '魔防', 1)
        elif own_pos:
            tot = reset(c.u, force=True, bypass_lock=True)
            if c.i != c.j:
                tot += reset(c.v, force=True, bypass_lock=True)
            if tot > 0:
                clear_board(c.g, '无条件')
                c.field('锁定', min(3, tot))
        elif c.i != c.j and not foe_pos:
            c.delete(1)

    def _skill_2799_certain(self, c):
        if c.u.stages.get('攻击', 0) < 2:
            c.u.change('攻击', 1)
        bad_cnt = len(c.u.ticks) + sum(1 for v in c.u.stages.values() if v < 0)
        if bad_cnt == 0:
            if c.i != c.j:
                foe_sel = c.g.selected[c.j]
                if foe_sel is not None:
                    c.delete(2, [foe_sel])
        else:
            c.restore(min(2, bad_cnt), exclude=c.k)
            cleanse(c.u)

    def skill_2799(self, c):
        pct = 10 if c.first else 8
        c.power += (c.p.defense + c.p.resist) * pct // 100
        self._skill_2799_certain(c)
        c.l['shihun_after'] = True
