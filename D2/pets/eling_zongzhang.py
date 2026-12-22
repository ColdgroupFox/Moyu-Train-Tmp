"""恶灵总长（3366）宠物插件。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, positive, reset


class ElingZongzhangPlugin(PetPlugin):
    name = '恶灵总长'
    default_skills = (3817, 3818, 3819, 3008)
    skill_pool = (3817, 3818, 3819, 3008, 1930, 1442)
    independent_skills = {1930: ('效果',)}
    self_target_skills = frozenset({3817})
    crest = ('#6e58c7', '#281a40', 'M24 8l10 8-4 14H18l-4-14z')
    skill_tips = {
        '狱车囚界': '净化回复并免疫异常负面、召血月 5/8 回合；持双标记威力不被抵抗，用机械技删 1 PP 增威 30，受伤降低，携带按标记数增疗。',
        '烙轨链': 'miss 无效。威力前非强制重置敌正面（失败删本回合技 2 PP）；回血并威力后追 40% 已损+50（上限 150）固伤；仗剑先手 -1 后手必暴，雾灵删全技 1 PP 并清仗剑。',
        '骸灵贯穿': '先手必中。按自身负面与敌正面增威（上限 110）；威力后净化回血；恐惧（被免回他技 1 PP）；波及敌场下最高血单宠；先手依敌后手类型 2 回合删 PP 或禁克制。',
        '独妙一枝': '威力前 +1 物攻（上限 3），受击额外 +1 物防并使敌 1 回合回血转伤；血低于敌吸等差精力并追固伤（固伤上限 120），否则随机增威 20~35 并波及。',
        '破防重锤': 'miss 仍生效。按敌正面双防增威，威力后追 20% 最大精力固伤；若敌剩余 <30% 有概率追加 9999 固伤。',
        '互相伤害': '先净化自身，再给对手造成（150%自身已损精力+50*(自身异常项数+负面项数)+10，上限500）点固伤。必中。',
    }

    def on_round_prepare(self, game, side, pet, mem):
        mem['local'].pop('bini_delta', None)
        if not pet.awake:
            return
        sel = game.selected[side]
        if sel is not None and pet.skills[sel].element == '恶魔':
            mem['local']['bini_delta'] = game.rng.choice((-1, 1))

    def priority_bonus(self, game, side, pet, mem, skill):
        bonus = 0
        if pet.awake and skill.element == '恶魔':
            bonus += mem['local'].get('bini_delta', 0)
        if skill.sid == 3818 and mem['local'].get('zhangjian'):
            bonus -= 1
        return bonus

    def on_order(self, game, side, first, subject, pet, mem):
        if not pet.awake:
            return
        delta = mem['local'].get('bini_delta', 0)
        if delta > 0:
            mem['local']['wuling'] = True
            mem['local']['wuling_turn'] = game.turn
        elif delta < 0:
            mem['local']['zhangjian'] = True
            mem['local']['zhangjian_turn'] = game.turn

    def _mark_count(self, mem):
        loc = mem.get('local', {})
        return int(bool(loc.get('wuling'))) + int(bool(loc.get('zhangjian')))

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        up = down = 0
        has_3817 = any(s.sid == 3817 for s in pet.skills)
        if has_3817 and target_side == owner_side:
            up += 5 * self._mark_count(mem)
        if pet.awake and mem['local'].get('zhangjian_turn') == game.turn and target_side == owner_side:
            up += 15
        if pet.awake and mem['local'].get('wuling_turn') == game.turn and target_side != owner_side:
            down += 15
        return up, down, False

    def on_attack_scale(self, cast):
        if cast.p.awake and cast.l.get('zhangjian_turn') == cast.turn:
            cast.scale = cast.scale * 115 // 100

    def on_fixed_scale(self, game, source, target, pet, mem, amount):
        if pet.awake and mem['local'].get('zhangjian_turn') == game.turn and source != target:
            return amount * 115 // 100
        return amount

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if defender.awake and mem['local'].get('wuling_turn') == game.turn and fixed > 0 and getattr(game, '_segment_enemy', False):
            fixed = fixed * 85 // 100
        return main, fixed, cap

    def on_defend_scale(self, cast):
        if cast.q.awake and cast.r.get('wuling_turn') == cast.turn:
            cast.scale = cast.scale * 85 // 100

    def on_attack_params(self, cast):
        if (
            remaining_sustain(cast.l, 'yuche', cast.turn) > 0
            and cast.l.get('wuling')
            and cast.l.get('zhangjian')
        ):
            return {'cancel_resist': True}
        return {}

    def on_cast_before_script(self, cast, hit):
        if not hit:
            return
        if (
            remaining_sustain(cast.l, 'yuche', cast.turn) > 0
            and cast.s.element == '机械'
            and cast.s.power > 0
        ):
            cast.g.change_pp(cast.i, -1, slots=[cast.k])
            cast.power += 30

    def on_check_certain(self, cast, certain):
        if cast.key == 3819 and cast.first:
            return True
        return certain

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if remaining_sustain(mem['local'], 'yuche', game.turn) > 0:
            cnt = mem['local'].get('yuche_count', 0)
            pct = min(20, 5 + 5 * cnt)
            n = n * (100 - pct) // 100
        return n, cap

    def on_cast_passive(self, cast):
        if not cast.p.awake:
            return
        if cast.s.element == '机械':
            k = cast.g.rng.randrange(len(cast.p.skills))
            cast.g.change_pp(cast.i, 1, slots=[k], own=True)
            if k == cast.k or cast.p.skills[k].sid == 3819:
                pos_keys = list(positive(cast.u).keys())
                if pos_keys:
                    cnt = cast.g.rng.randint(2, 4)
                    cast.g.rng.shuffle(pos_keys)
                    for st in pos_keys[:cnt]:
                        cast.u.change(st, -1, force=True)
        empty_cnt = sum(1 for v in cast.own if v <= 0)
        if empty_cnt >= 2 and cast.m.get('bini_expel_cnt', 0) < 2:
            cast.m['bini_expel_cnt'] = cast.m.get('bini_expel_cnt', 0) + 1
            cast.restore(1)
            cast.l['bini_expel_turn'] = cast.turn

    def on_round_end_team(self, game, side, old):
        if game.info(side)[1].get('local', {}).pop('bini_expel_turn', -1) == game.turn:
            foe_side = 1 - side
            foe_team = game.battle.teams[foe_side]
            foe_bench = foe_team.bench()
            if foe_bench:
                target = min(foe_bench, key=lambda idx: (foe_team.members[idx].hp, idx))
                game.battle.expel(side, foe_side, target)
            else:
                game.battle.expel(side, foe_side)
            game.battle.expel(side, side)

    def on_foe_active_cast(self, cast, hit, owner_side):
        foe_loc = cast.g.info(owner_side)[1]['local']
        if (
            remaining_sustain(foe_loc, 'hailing_pp', cast.turn) > 0
            and cast.k == foe_loc.get('hailing_pp_slot')
        ):
            cast.g.change_pp(cast.i, -1, slots=[cast.k])

    def on_defend_params(self, cast):
        if (
            remaining_sustain(cast.r, 'hailing_nosuper', cast.turn) > 0
            and cast.k == cast.r.get('hailing_nosuper_slot')
            and cast.s.power > 0
        ):
            return {'deny_effective': True}
        return {}

    def skill_3817(self, c):
        cleanse(c.u)
        cnt = c.l.get('yuche_count', 0) + 1
        c.l['yuche_count'] = cnt
        c.heal(min(550, 200 + 50 * cnt))
        dur = 5 if c.first else 8
        c.extend_sustain('immune', dur)
        c.sustain('negative', dur)
        c.u.immune_down = True
        c.sustain('yuche', dur)
        c.field('血月', dur, True)

    def skill_3818(self, c):
        pos_cnt = sum(1 for v in c.v.stages.values() if v > 0)
        rst = reset(c.v, False)
        if pos_cnt > 0 and rst == 0:
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                c.delete(2, [foe_sel])
        neg_types = sum(1 for v in c.u.stages.values() if v < 0)
        c.heal(120 + 30 * neg_types)
        c.l['laogui_after'] = True
        if c.l.get('zhangjian') and not c.first:
            c.force_crit = True
        if c.l.get('wuling'):
            c.delete(1)
            c.l.pop('zhangjian', None)

    def skill_3819(self, c):
        neg_lv = sum(-v for v in c.u.stages.values() if v < 0)
        foe_pos_lv = sum(v for v in c.v.stages.values() if v > 0)
        c.power += min(110, 15 * neg_lv + 25 * foe_pos_lv)
        c.l['hailing_after'] = True
        res = c.g.apply_status(c.j, '恐惧', source=c.i)
        c.log('恐惧', result=res)
        if res == '免疫':
            c.restore(1, exclude=c.k)
        if c.first:
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                if c.q.skills[foe_sel].category == '变化':
                    c.l['hailing_pp_slot'] = foe_sel
                    c.sustain('hailing_pp', 2)
                else:
                    c.l['hailing_nosuper_slot'] = foe_sel
                    c.sustain('hailing_nosuper', 2)

    def skill_3008(self, c):
        if c.u.stages.get('攻击', 0) < 3:
            c.u.change('攻击', 1)
        if c.g.hurt[c.i] > 0:
            c.u.change('防御', 1)
            c.r['reverse'] = max(c.r.get('reverse', -1), c.turn + 1)
        if c.u.hp < c.v.hp:
            raw = c.v.hp - c.u.hp
            if raw > 0:
                c.strike(min(120, raw))
                c.heal(raw)
        else:
            c.power += c.g.rng.randint(20, 35)
            alive_foe = sum(1 for m in c.d.members if m.hp > 0)
            alive_own = sum(1 for m in c.a.members if m.hp > 0)
            c.splash(max(15, 15 * (alive_foe - alive_own)))

    def skill_1930(self, c):
        def_pos = max(0, c.v.stages.get('防御', 0)) + max(0, c.v.stages.get('魔防', 0))
        c.power += 20 * def_pos
        c.l['pofang_after'] = True

    def on_cast_after(self, cast):
        if cast.l.pop('laogui_after', False) and cast.v.hp > 0:
            amt = min(150, (cast.v.maximum - cast.v.hp) * 40 // 100 + 50)
            cast.strike(amt)
        if cast.l.pop('hailing_after', False):
            st_cnt = len(cast.u.ticks)
            neg_lv = sum(-v for v in cast.u.stages.values() if v < 0)
            cleanse(cast.u)
            cast.heal(min(300, 50 * (st_cnt + neg_lv)))
            if cast.output > 0:
                bench = cast.d.bench()
                if bench:
                    tgt = max(bench, key=lambda idx: (cast.d.members[idx].hp, -idx))
                    rate = 60 if cast.g.common_field() == '血月' else 40
                    sp = min(200, cast.output * rate // 100)
                    if sp > 0:
                        cast.d.members[tgt].lose(sp)
        if cast.l.pop('pofang_after', False) and cast.v.hp > 0:
            cast.strike(cast.v.maximum * 20 // 100)
            if cast.v.hp > 0 and cast.v.hp * 100 < cast.v.maximum * 30:
                pos_lv = sum(positive(cast.u).values())
                rate = min(100, 40 + 5 * pos_lv)
                if cast.g.rng.randrange(100) < rate:
                    cast.strike(9999)

    def status_badges(self, game, side, slot, mem):
        badges = []
        loc = mem.get('local', {})
        if loc.get('wuling'):
            badges.append('雾灵')
        if loc.get('zhangjian'):
            badges.append('仗剑')
        if remaining_sustain(loc, 'yuche', game.turn) > 0:
            badges.append('免疫异常')
        return badges
