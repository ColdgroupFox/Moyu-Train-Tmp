"""雾影灵仙（3294）宠物插件。"""
from phases import restart_follow
from rules28 import project
from pets.base import PetPlugin, cleanse, cleanse_status, positive, reset


class WuyingLingxianPlugin(PetPlugin):
    name = '雾影灵仙'
    default_talent = 6
    default_skills = (3634, 3631, 3632, 3633)
    skill_pool = (3634, 3631, 3632, 3633, 3409, 1743)
    self_target_skills = frozenset({3634, 3409, 1743})
    repeat_skills = {3409: 1}
    crest = ('#2b95eb', '#65b7e8', 'M24 6c8 6 12 14 12 22 0 6-6 12-12 14-6-2-12-8-12-14 0-8 4-16 12-22z')
    skill_tips = {
        '腾雾游空': '强重置自身速度强化并减本回合后手任意伤；速度置 -2，净化回 50% 血，免疫异常负面 6 回合；每回合叠盾（上限 300），无正面速度时威力技先手 +1，主动威力技先手 +2 速度。',
        '霞明川静': '受击必中。敌低血斩杀 9999；否则冰冻、致盲敌本回合技 2 次、2 回合跟随回血（上限 100）、全队回 25% 血并叠 100 盾、净化全队（触发回他技 1 PP 否则双方强降 1 闪避）。',
        '纤云飞星': '有正面速度强化必中。按双方速度等级差增威、删敌 PP、从左往右回己其他技等量 PP；有正面魔攻+速度时追固伤；最后低于 2 级魔攻置 2 级。',
        '浪涌虹流': '删敌全技 1 PP（无盾 +1），强重置敌负面与双防（无盾扩至全正面）并强降 1 魔防；连用 +40 威；无盾召阴雨 4 回合，有盾清非阴雨场地打双方 35% 固伤且仍有盾则追加 1 回合。必中。',
        '飒沓流星': '连续 2 回合；每回合倒置自身负面并转给对手；首回合召梦境 2 回合、受后手威力反等额固伤（上限 200）、血低于敌先耗盾回血再换血。必中。',
        '水月倒影': '净化获 100% 最大精力盾并重置敌正面；免疫异常负面 4 回合，期间全队免驱（提前换下延续），4 回合后清盾。必中。',
    }

    def is_immune(self, game, side, pet, mem, status):
        if not pet.awake or pet.talent_id != 71:
            return False
        elem_cnt = len({s.element for s in pet.skills})
        order = ('恐惧', '冰冻', '睡眠', '迷惑')
        return status in order[:elem_cnt]

    def on_attack_scale(self, cast):
        if cast.p.awake and cast.p.talent_id == 6 and cast.s.element == '水':
            cast.scale = cast.scale * 125 // 100

    def priority_bonus(self, game, side, pet, mem, skill):
        if mem['local'].get('tengwu', -1) >= game.turn and skill.power > 0:
            if game.battle.teams[side].front.stages.get('速度', 0) <= 0:
                return 1
        return 0

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if loc.get('tengwu_turn') == game.turn and getattr(game, 'first', None) == side and n > 0:
            red = 60 + 30 * loc.get('tengwu_reset_spd', 0)
            n = max(1, n - red)
        return n, cap

    def _tengwu_shield(self, game, side, mem):
        front = game.battle.teams[side].front
        add = 100
        spd_pos = max(0, front.stages.get('速度', 0))
        if front.hp < 100 + 50 * spd_pos:
            add += 200
        gain = min(max(0, 300 - front.shield), add)
        if gain > 0:
            front.shield += gain

    def on_duration_tick(self, game, side, pet, mem, key, left_after, slot, emit):
        if key == 'tengwu':
            self._tengwu_shield(game, side, mem)

    def on_heal_after(self, game, owner_side, target_side, pet, mem, gain, source):
        if target_side != owner_side and game.battle.teams[owner_side].front.hp > 0 and mem.get('local', {}).get('xiaming_heal', -1) >= game.turn:
            amt = min(100, gain)
            if amt > 0:
                for idx in game.battle.teams[owner_side].bench():
                    game.battle.teams[owner_side].members[idx].heal(amt)

    def on_check_certain(self, cast, certain):
        if cast.key == 3631 and cast.g.hurt[cast.i] > 0:
            return True
        if cast.key == 3632 and cast.u.stages.get('速度', 0) > 0:
            return True
        return certain

    def on_power_hit_reflect(self, cast, n, result):
        if (
            not cast.routed
            and not cast.follow
            and not cast.first
            and cast.i != cast.j
            and cast.r.get('sata_reflect_turn') == cast.turn
            and result.get('power_output', 0) > 0
            and cast.u.hp > 0
        ):
            from segments import segment
            loss = segment(cast.g, cast.i, min(200, n), source=cast.j, enemy_skill=False)
            if loss.get('output'):
                cast.g.recover(False, cast.i)

    def skill_3634(self, c):
        old_spd = c.u.stages.get('速度', 0)
        if old_spd != 0:
            c.u.change('速度', -old_spd, force=True, bypass_lock=True)
        c.l['tengwu_turn'] = c.turn
        c.l['tengwu_reset_spd'] = abs(old_spd)
        cur_spd = c.u.stages.get('速度', 0)
        if cur_spd != -2:
            c.u.change('速度', -2 - cur_spd, force=True, bypass_lock=True)
        cleanse_status(c.u)
        for k, v in list(c.u.stages.items()):
            if k != '速度' and v < 0:
                c.u.change(k, -v, force=True)
        c.heal(c.u.maximum * 50 // 100)
        c.field('阴雨', 6, True)
        c.extend_sustain('immune', 6)
        c.sustain('negative', 6)
        c.u.immune_down = True
        c.sustain('tengwu', 6)
        self._tengwu_shield(c.g, c.i, c.m)

    def skill_3631(self, c):
        max_pos = max(positive(c.u).values(), default=0)
        if c.i != c.j and c.v.hp <= 100 + 50 * max_pos:
            c.strike(9999)
            return
        if c.i != c.j:
            c.status('冰冻')
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                blind = c.g.info(c.j)[1].setdefault('blind', {})
                blind[str(foe_sel)] = 2
        c.sustain('xiaming_heal', 2)
        heal_amt = c.u.maximum * 25 // 100
        c.heal(heal_amt)
        for idx in c.a.bench():
            c.a.members[idx].heal(heal_amt)
        add = min(max(0, 300 - c.u.shield), 100)
        if add > 0:
            c.u.shield += add
        purified = False
        for mate in c.a.members:
            if mate.hp > 0:
                bt = len(mate.ticks)
                bn = sum(1 for v in mate.stages.values() if v < 0)
                cleanse(mate)
                if len(mate.ticks) < bt or sum(1 for v in mate.stages.values() if v < 0) < bn:
                    purified = True
        if purified:
            c.restore(1, exclude=c.k)
        else:
            c.u.change('闪避', -1, force=True)
            if c.i != c.j:
                c.v.change('闪避', -1, force=True)

    def skill_3632(self, c):
        foe_front = c.b.teams[1 - c.i].front
        diff = abs(c.u.stages.get('速度', 0) - foe_front.stages.get('速度', 0))
        c.power += min(120, 20 * diff)
        if c.i != c.j and c.last is not None and diff > 0:
            before_pp = c.enemy[c.last]
            c.delete(min(3, diff), [c.last])
            deleted = max(0, before_pp - c.enemy[c.last])
            other_slots = [idx for idx in range(len(c.own)) if idx != c.k]
            for idx in other_slots[:deleted]:
                c.restore(1, slots=[idx])
        if c.u.stages.get('魔攻', 0) > 0:
            bench_pos = sum(len(positive(c.a.members[idx])) for idx in c.a.bench())
            c.power += min(60, 10 * bench_pos)
            if c.i != c.j and c.u.stages.get('速度', 0) > 0 and c.v.hp > 0:
                pos_lv = sum(positive(c.u).values())
                c.strike(min(150, c.u.shield * 30 // 100 + 15 * pos_lv))
        if c.u.stages.get('魔攻', 0) < 2:
            c.u.change('魔攻', 2 - c.u.stages.get('魔攻', 0), force=True, bypass_lock=True)

    def skill_3633(self, c):
        if c.follow:
            c.power = min(150, c.l.pop('langyong_extra_pow', 120))
            return
        has_shield = c.u.shield > 0
        if c.i != c.j:
            c.delete(1 if has_shield else 2)
        if c.l.get('previous_cast') == c.k:
            c.power += 40
        if c.i != c.j:
            rst_mdef = 0
            for k, v in list(c.v.stages.items()):
                if v < 0:
                    row = c.v.change(k, mode='reset', force=True)
                    rst_mdef += abs(row['old'] - row['new'])
            for k in ('防御', '魔防'):
                if c.v.stages.get(k, 0) > 0:
                    row = c.v.change(k, mode='reset', force=True)
                    rst_mdef += abs(row['old'] - row['new'])
            if not has_shield:
                reset(c.v, True)
            if rst_mdef > 0:
                c.v.change('魔防', -1, force=True)
        if not has_shield:
            c.field('阴雨', 4, True)
        else:
            old_board = c.g.board
            cleared = False
            for idx in (0, 1):
                f = c.g.board.sides[idx]
                if f.kind in ('天气', '环境') and f.name != '阴雨':
                    c.g.board = c.g.board.clear('无条件', idx)
                    c.g.expired = c.g.expired.clear('无条件', idx)
                    cleared = True
            if cleared:
                c.g.fields = project(c.g.board)
                from extensions214 import notify_board_change
                notify_board_change(c.g, old_board, 'clear')
            c.l['langyong_shield_after'] = True

    def on_cast_after(self, cast):
        if cast.l.pop('langyong_shield_after', False) and cast.output > 0:
            amt = min(200, cast.output * 35 // 100)
            if amt > 0:
                from segments import segment
                if cast.i != cast.j and cast.v.hp > 0:
                    r0 = segment(cast.g, cast.j, amt, source=cast.i, enemy_skill=False)
                    if r0.get('output'):
                        cast.g.recover(True, cast.j)
                if cast.u.hp > 0:
                    r1 = segment(cast.g, cast.i, amt, source=cast.i, enemy_skill=False)
                    if r1.get('output'):
                        cast.g.recover(False, cast.i)
                if cast.u.shield > 0:
                    cast.l['langyong_extra_pow'] = amt
                    restart_follow(cast.l, cast.k, 1)
        if (
            not cast.follow
            and cast.u.hp > 0
            and cast.l.get('tengwu', -1) >= cast.turn
            and cast.s.power > 0
            and cast.first
        ):
            cast.u.change('速度', 2)

    def skill_3409(self, c):
        foe_side = 1 - c.i
        foe_front = c.b.teams[foe_side].front
        neg_items = [(k, v) for k, v in c.u.stages.items() if v < 0]
        inverted = False
        for k, v in neg_items:
            row = c.u.change(k, mode='invert', force=True)
            if row['new'] > row['old']:
                inverted = True
        if inverted:
            for k, v in neg_items:
                foe_front.change(k, v, force=False)
        if not c.follow:
            c.field('梦境', 2, False)
            c.l['sata_reflect_turn'] = c.turn
            if c.u.hp < foe_front.hp:
                if c.u.hp * 5 <= c.u.maximum and c.u.shield > 0:
                    cost = min(100, c.u.shield)
                    if cost > 0:
                        c.u.shield -= cost
                        c.heal(cost * 15 // 10)
                if c.u.hp < foe_front.hp:
                    own_hp, foe_hp = c.u.hp, foe_front.hp
                    c.u.hp = min(c.u.maximum, foe_hp)
                    foe_front.hp = min(foe_front.maximum, own_hp)

    def skill_1743(self, c):
        cleanse(c.u)
        c.u.shield = c.u.maximum
        reset(c.b.teams[1 - c.i].front, False)
        c.extend_sustain('immune', 4)
        c.sustain('negative', 4)
        c.u.immune_down = True
        c.a.expel_guard(True, 4, source=c.a.active)
        c.sustain('shuiguang_shield', 4)

    def status_badges(self, game, side, slot, mem):
        badges = []
        if mem.get('local', {}).get('tengwu', -1) >= game.turn:
            badges.append('免疫异常')
        return badges
