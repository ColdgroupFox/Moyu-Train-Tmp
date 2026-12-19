"""辉月土王 (pet_id=2559) — 土，单血脉：日月之眼 (15)。"""
from pets.base import PetPlugin, cleanse, cleanse_status, reset_all
from timing import pressure_cast


class HuiyueTuwangPlugin(PetPlugin):
    name = '辉月土王'
    crest = ('土', '辉月', '日月之眼')
    default_skills = (2034, 2035, 2036, 2037)
    skill_pool = (2034, 2035, 2036, 2037, 2038)
    self_target_skills = frozenset({2034, 2037})
    pierce_skills = frozenset({2035})
    independent_skills = {2035: ('效果',), 2036: ('效果',), 2038: ('效果',)}

    skill_tips = {
        '星月吟': '净化异常并两回合分别回 35%/50% 已损精力，5 回合免控且次回合起带负面出招净化并赋敌全体仇恨；首回合按耀阳土王与低血队友回血回 PP。',
        '紫岩壁垒': '加 1 级物攻并禁敌后手回血；2 回合内免疫威力伤害并按被免疫伤害 50% 反伤敌场下最高血宠；首回合有场地加耗 1 PP 否则 2 回合免控。miss 仍生效。',
        '荒川大葬': '威力前召沃土 6 回合（失败回 20% 血），删敌全技 2 PP 并重置正负面，失败回其他技 1 PP、减威力伤（有耀阳土王再回本技 1 PP）。miss 仍生效。',
    }

    def on_before_power_hit(self, cast):
        if cast.p.awake and cast.i != cast.j and cast.v.shield > 0:
            cast.v.shield = 0
            cast.log('日月之眼清盾')

    def on_cast_before_script(self, cast, hit):
        if cast.turn > cast.l.get('xingyue_cast_turn', 9999) and cast.l.get('xingyue_hate_watch', -1) >= cast.turn:
            if any(v < 0 for v in cast.u.stages.values()):
                cleanse(cast.u)
                for m in cast.g.memory[1 - cast.i]:
                    m['hate_mark'] = 1

    def on_power_immune_intercept(self, cast, output):
        if cast.r.get('ziyan_block', -1) >= cast.turn and cast.i != cast.j:
            bench = cast.a.bench()
            if bench:
                tgt = max(bench, key=lambda idx: (cast.a.members[idx].hp, -idx))
                dmg = output * 50 // 100
                if dmg > 0:
                    cast.a.members[tgt].lose(dmg)
                    cast.log('紫岩反伤', slot=tgt, amount=dmg)
            return True
        return False

    def on_attack_scale(self, cast):
        if cast.l.get('huntian_dmg_up', -1) >= cast.turn:
            cast.scale = cast.scale * 130 // 100

    def on_defend_scale(self, cast):
        if cast.i != cast.j:
            red = cast.r.get('huangchuan_red_pct', 0)
            if red > 0:
                cast.scale = max(0, cast.scale * (100 - red) // 100)

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem.get('local', {})
        front = game.battle.teams[side].front
        if loc.get('xingyue_heal_turn') == game.turn:
            loc.pop('xingyue_heal_turn', None)
            if front.hp > 0:
                game.heal(side, (front.maximum - front.hp) * 50 // 100)
        if loc.get('didong_regen_left', 0) > 0 and front.hp > 0:
            game.heal(side, front.maximum * 10 // 100)

    def on_order(self, game, side, first, subject, pet, mem):
        # 地动山摇续段回 PP 在选招扣费之后。不能用本轮回复提前支付。
        loc = mem.get('local', {})
        left = loc.get('didong_regen_left', 0)
        if left > 0:
            loc['didong_regen_left'] = left - 1
            if subject.hp > 0:
                game.change_pp(side, 1, exclude=loc.get('didong_regen_slot'))

    def on_duration_tick(self, game, side, pet, mem, key, left_after, slot, emit):
        if key == 'didong_regen':
            front = game.battle.teams[side].front
            if front.hp > 0:
                game.heal(side, front.maximum * 10 // 100)
                game.change_pp(side, 1, exclude=slot)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        front = game.battle.teams[side].front
        if key == 'xingyue_next_heal' and front.hp > 0:
            game.heal(side, (front.maximum - front.hp) * 50 // 100)
        elif key == 'didong_regen' and front.hp > 0:
            game.heal(side, front.maximum * 10 // 100)
            game.change_pp(side, 1, exclude=slot)

    def on_skill(self, c, sid):
        if sid == 2034:
            cleanse_status(c.u)
            c.heal((c.u.maximum - c.u.hp) * 35 // 100)
            c.l['xingyue_heal_turn'] = c.turn + 1
            c.extend_sustain('immune', 5)
            c.l['xingyue_cast_turn'] = c.turn
            c.sustain('xingyue_hate_watch', 5)
            if not c.follow:
                yaoyang_slots = [
                    idx for idx in c.a.bench()
                    if c.g.spec[c.i][idx].name == '耀阳土王'
                ]
                has_bad_yy = any(
                    c.a.members[idx].ticks or any(v < 0 for v in c.a.members[idx].stages.values())
                    for idx in yaoyang_slots
                )
                if has_bad_yy:
                    c.restore(2)
                    for idx in yaoyang_slots:
                        c.g.change_pp(c.i, 2, member=idx)
                bench = c.a.bench()
                low_cnt = sum(1 for idx in bench if c.a.members[idx].hp * 2 < c.a.members[idx].maximum)
                sum_hp = sum(c.a.members[idx].hp for idx in bench)
                sum_max = sum(c.a.members[idx].maximum for idx in bench)
                if low_cnt >= 4 or (bench and sum_hp * 10 < sum_max * 4):
                    for idx in bench:
                        mate = c.a.members[idx]
                        mate.heal(mate.maximum * 30 // 100)
                    c.restore(1)
                    for idx in yaoyang_slots:
                        c.g.change_pp(c.i, 1, member=idx)
        elif sid == 2035:
            c.u.change('攻击', 1)
            if c.i != c.j and c.out['check']['hit'] and c.first:
                c.r['blocked'] = max(c.turn, c.r.get('blocked', -1))
            c.sustain('ziyan_block', 2)
            if not c.follow:
                cf = c.g.common_field()
                if cf and cf != '锁定':
                    if c.i != c.j:
                        peers = [c.g.info(x)[1]['local'] for x in (0, 1)]
                        pressure_cast(c.l, c.k, [c.j, c.d.active], c.turn, 3, 3, '', False, peers=peers)
                else:
                    c.extend_sustain('immune', 2)
        elif sid == 2036:
            if not c.field('沃土', 6):
                c.heal(c.u.maximum * 20 // 100)
            if c.i != c.j:
                c.delete(2)
                had_any = any(v != 0 for v in c.v.stages.values())
                dropped = reset_all(c.v, force=False)
                if had_any and dropped == 0:
                    c.restore(1, exclude=c.k)
                    abs_sum = sum(abs(v) for v in c.v.stages.values())
                    c.l['huangchuan_red_pct'] = min(100, 10 * abs_sum)
                    has_yy = any(c.g.spec[c.i][idx].name == '耀阳土王' for idx in c.a.bench())
                    if has_yy and c.own[c.k] > 0:
                        c.restore(1, slots=[c.k])
        else:
            super().on_skill(c, sid)

    def status_badges(self, game, side, slot, mem):
        return ['紫岩壁垒'] if mem.get('local', {}).get('ziyan_block', -1) >= game.turn else []

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        return ['仇恨'] if game.memory[foe_side][foe_slot].get('hate_mark') else []
