"""翡翠皇后插件（4 魔力值·土/草系·双血脉：引离战术 / 坚硬皮肤）。"""
from extensions214 import adjust_board
from operations import indirect_reactions
from segments import segment
from pets.base import PetPlugin, cleanse, reset

_CHESS_PETS = frozenset({'翡翠皇后', '白玉国王', '玛瑙战车', '紫玉长老'})


class EmeraldQueenPlugin(PetPlugin):
    name = '翡翠皇后'
    default_talent = 81
    default_skills = (3309, 3310, 3298, 1768)
    skill_pool = (3309, 3310, 3298, 1768, 1948)
    self_target_skills = frozenset({3309})
    repeat_skills = {3310: 2}
    independent_skills = {1948: ('效果',)}
    taishan_heal_pct = 20
    innate_immunities = frozenset({'睡眠', '冰冻', '恐惧', '麻醉', '迷惑', '混乱', '束缚'})
    crest = (
        '#6fe09c',
        '#196b45',
        'M24 4L29 14L40 12L35 23L42 34L29 33L24 44L19 33L6 34L13 23L8 12L19 14ZM24 15A9 9 0 1 0 24 33A9 9 0 1 0 24 15Z',
    )
    skill_tips = {
        '举棋若定': '净化并回血 60%，双防 +1、免疫负面并召唤沃土 6 回合。末回合为我方存活宠物各回复累计受伤的 35%，重开重新记录。变化技先手 +1 且主动使用删敌变化技 2 PP，相邻白玉国王增威。',
        '棋布错峙': '必中，连续 3 回合。首回合混乱并造成多段 40 固伤（沃土延长并加盾）。续段取敌方当前与已损精力较大值的 20%，最高 120。先手反伤 50%，后手删敌先手技能 1 PP 并回队友 80 血。',
        '玉烛调和': '必中。净化自身并回其他技 1 PP；触发净化则全队存活回 80*净化项数（上限 240），否则打 100 固伤并回存活队友 100 血。',
        '香气弥漫': '效果必中。双防 +2，令对手沉睡，免疫睡眠才非强制重置其正面强化。',
        '泰山压顶': '按自身正面等级增威至多 300，敌无正面则群删 2 PP。追加威力伤害 30% 固伤，沃土回复自身最大精力 20%，其他场地同额波及。',
    }

    def _trigger_yinli(self, game, side, slot, pet, mem):
        if not pet.awake or pet.talent != '引离战术':
            return
        if mem.get('yinli_expel_count', 0) >= 3:
            return
        mem['yinli_expel_count'] = mem.get('yinli_expel_count', 0) + 1
        game.battle.expel(side, 1 - side)
        chess_allies = sum(1 for idx, q in enumerate(game.spec[side]) if idx != slot and q.name in _CHESS_PETS)
        mem['yinli_pending_shield'] = min(200, 100 + 50 * chess_allies)

    def on_ko(self, game, side, slot, pet, mem, emit):
        self._trigger_yinli(game, side, slot, pet, mem)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        if getattr(game, '_active_switch', False) and game.battle.teams[side].members[exiting_slot].hp > 0:
            self._trigger_yinli(game, side, exiting_slot, pet, mem)

    def on_ally_enter(self, game, side, ally_slot, active_slot, old, turn):
        if ally_slot == active_slot:
            return
        qmem = game.memory[side][ally_slot]
        shield = qmem.pop('yinli_pending_shield', 0)
        if shield > 0:
            game.battle.teams[side].front.give_shield(shield, stack=True)
            if game.spec[side][active_slot].name == '白玉国王':
                game.info(side)[1]['local']['yinli_king_first_pp'] = True

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.category == '变化' and mem.get('local', {}).get('juqi', -1) >= game.turn:
            return 1
        return 0

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if defender.awake and defender.talent == '坚硬皮肤' and fixed > 0:
            fixed = fixed * 50 // 100
        return main, fixed, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem['local']
        if 'juqi_taken' in loc and result.get('hp_loss', 0) > 0:
            loc['juqi_taken'] += result['hp_loss']

    def on_duration_tick(self, game, side, pet, mem, key, left_after, slot, emit):
        # 施放轮算第一轮，余期进入 1 时结算，等到移除计时器会迟一轮。
        if key != 'juqi' or left_after != 1:
            return
        total = mem['local'].pop('juqi_taken', 0)
        amt = total * 35 // 100
        if amt > 0:
            team = game.battle.teams[side]
            gains = {}
            for idx, member in enumerate(team.members):
                if member.hp > 0:
                    gains[idx] = game.heal(side, amt) if idx == team.active else member.heal(amt)
            emit('举棋回复', side, raw=amt, gains=gains)

    def on_attack_scale(self, cast):
        if cast.l.get('juqi', -1) >= cast.turn:
            pct = sum(
                7 * (x + 1)
                for x in cast.near
                if cast.g.spec[cast.i][x].name == '白玉国王'
            )
            if pct > 0:
                cast.scale = cast.scale * (100 + pct) // 100

    def on_power_hit_reflect(self, cast, n, result):
        if not cast.first and cast.r.get('qibu_reflect_turn') == cast.turn and result.get('hp_loss', 0) > 0:
            amt = min(300, result['hp_loss'] * 50 // 100)
            if amt > 0:
                loss = segment(cast.g, cast.i, amt, source=cast.j, skill_element='草', enemy_skill=False)
                cast.log('棋布反伤', **loss)
                indirect_reactions(cast.g, cast.i, loss, lambda event, side, **kw: cast.log(event, side=side, **kw))

    def skill_3309(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 60 // 100)
        c.u.change('防御', 1)
        c.u.change('魔防', 1)
        c.extend_sustain('negative', 6)
        c.u.immune_down = True
        c.field('沃土', 6)
        c.sustain('juqi', 6)
        c.l['juqi_taken'] = 0

    def skill_3310(self, c):
        if not c.follow:
            c.status('混乱')
            chess_allies = sum(1 for idx, q in enumerate(c.g.spec[c.i]) if idx != c.a.active and q.name in _CHESS_PETS)
            segs = min(4, 1 + chess_allies)
            for _ in range(segs):
                if not c.v.hp:
                    break
                c.strike(40)
            if c.g.common_field() == '沃土':
                adjust_board(c.g, '沃土', segs, c.i if c.routed else None)
                c.u.give_shield(50 * segs, stack=False)
            return

        basis = max(c.v.hp, c.v.maximum - c.v.hp)
        c.strike(min(120, basis * 20 // 100))
        if c.first:
            c.l['qibu_reflect_turn'] = c.turn
        else:
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                c.delete(1, [foe_sel])
            for x in c.a.bench():
                c.a.members[x].heal(80)

    def skill_3298(self, c):
        dirty = len(c.u.ticks) + sum(1 for v in c.u.stages.values() if v < 0)
        cleanse(c.u)
        c.restore(1, exclude=c.k)
        if dirty > 0:
            amt = min(240, 80 * dirty)
            c.heal(amt)
            for x in c.a.bench():
                c.a.members[x].heal(amt)
        else:
            c.strike(100)
            for x in c.a.bench():
                c.a.members[x].heal(100)

    def skill_1948(self, c):
        c.u.change('防御', 2)
        c.u.change('魔防', 2)
        if c.g.apply_status(c.j, '睡眠', True, source=c.i) == '免疫':
            reset(c.v, False)

    def on_cast_after(self, c):
        if not c.follow and c.s.category == '变化' and c.l.get('juqi', -1) >= c.turn:
            foe_side = 1 - c.i
            foe_pet = c.g.info(foe_side)[0]
            status_slots = [idx for idx, s in enumerate(foe_pet.skills) if s.category == '变化']
            if status_slots:
                c.g.change_pp(foe_side, -2, slots=status_slots)

    def status_badges(self, game, side, slot, mem):
        taken = mem.get('local', {}).get('juqi_taken', 0)
        return [f'举棋蓄伤 {taken}'] if taken else []
