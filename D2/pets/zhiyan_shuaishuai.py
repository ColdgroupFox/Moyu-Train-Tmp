"""织魇帅帅（3306）宠物插件。"""
from math import ceil
from status_core import CONTROL
from rules28 import project
from timing import activate_third_plugin
from pets.base import PetPlugin, cleanse, cleanse_status, positive


class ZhiyanShuaishuaiPlugin(PetPlugin):
    name = '织魇帅帅'
    default_skills = (3665, 3666, 3667, 3668)
    skill_pool = (3665, 3666, 3667, 3668, 1452, 1198, 629, 444)
    ignore_bind_skills = frozenset({3666})
    automatic_skills = frozenset({629})
    repeat_skills = {3667: 1, 629: 2}
    innate_immunities = frozenset({'睡眠', '冰冻', '恐惧', '混乱', '寄生'})
    crest = ('#5882a1', '#59427a', 'M12 10l12 6 12-6v16l-12 12-12-12z')
    skill_tips = {
        '假面之邀': '束缚对手（成功 4 回合跟随回血上限 100）；净化除束缚外异常与负面回 40% 血，后手追最高威力固伤；召铁壁 4 回合自身双损，无法行动时净化反击。携带被动：机械技束缚自身，恶魔技获 2 层谎言，无控减伤，掉血留 1 血。',
        '虚言妄语': '必中，先手无视束缚；按正负面项数增威；回血 120 低于敌则下两回合威技 +30 威；威力后追固伤（80~120）按额度加命中降敌或波及；新目标删全技 1 PP。',
        '谎言剧幕': '连续 2 回合，首回合必中末回合非必中；双方同类型技获 2 层谎言否则失 1 层，删敌本回合 PP；首回合加魔攻召铁壁清天气；末回合按右邻速强增威并追固伤。',
        '傀儡诡步': '借右侧非神系队友属性与优势攻按 120 威打固伤（上限 200），非抵抗 +1 速并为其回 80 血（上场行动回自身 60 血）；删全技 1 PP，谎言 >=5/8 追加增伤/必中消耗全部谎言自烧。',
        '内讧': '敌方全队每级正面强化增加 50 威力，最多增加 400。',
        'F088重炮': '威力前非强制重置敌正面物防，下回合自身无法主动行动。必中。',
        '黑暗震荡': '命中后连续 3 回合发动，后 2 回合自身无法主动行动且威力递减为上回合一半。',
        '临行留念': '降低对手 2 级双攻（非强制），自身受到 100% 当前精力固伤。miss 无效。',
    }

    def _has_3665(self, pet):
        return any(s.sid == 3665 for s in pet.skills)

    def _add_lie(self, mem, cnt):
        cur = mem.get('huangyan', 0)
        mem['huangyan'] = min(10, max(0, cur + cnt))

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem['local']
        loc.pop('ko_by_enemy_segment', None)
        loc.pop('ko_by_self_action', None)

    def on_round_end_team(self, game, side, old):
        pet, mem = game.info(side)
        if pet.name != self.name:
            return
        w = game.fields.weather
        e = game.fields.environment
        cur_f = (w.rounds if w.active else 0) or (e.rounds if e.active else 0)
        mem.setdefault('local', {})['prev_f_rounds'] = cur_f

    def on_enter_always(self, game, side, old, turn):
        pet, mem = game.info(side)
        loc = mem.setdefault('local', {})
        loc.pop('ko_by_enemy_segment', None)
        loc.pop('ko_by_self_action', None)
        if self._has_3665(pet):
            game.battle.teams[side].front.defence['dot_keep_1'] = True

    def extra_pp_cost(self, game, actor_side, owner_side, owner_pet, owner_mem, skill):
        if actor_side == owner_side and owner_mem['local'].get('jiamian', -1) >= game.turn:
            return True
        return False

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if target_side == owner_side and self._has_3665(pet):
            return mem.get('huangyan', 0), 0, False
        return 0, 0, False

    def on_heal_after(self, game, owner_side, target_side, pet, mem, gain, source):
        loc = mem.get('local', {})
        if (
            target_side != owner_side
            and game.battle.teams[owner_side].front.hp > 0
            and loc.get('jiamian_follow_until', -1) >= game.turn
            and loc.get('jiamian_follow_turn') != game.turn
        ):
            amt = min(100, gain)
            if amt > 0:
                loc['jiamian_follow_turn'] = game.turn
                game.heal(owner_side, amt, '跟随回血')

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        front = game.battle.teams[side].front
        has_ctrl = any(k in CONTROL for k in front.ticks)
        if defender.awake and has_ctrl and n > 0:
            n = n * 50 // 100
        elif not has_ctrl and self._has_3665(defender) and n > 0:
            foe_front = game.battle.teams[1 - side].front
            foe_max_pos = max((v for v in foe_front.stages.values() if v > 0), default=0)
            own_min_neg = min((v for v in front.stages.values() if v < 0), default=0)
            red = min(120, max(0, 60 + 10 * foe_max_pos - 10 * own_min_neg))
            if red > 0:
                n = max(1, n - red)
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.setdefault('local', {})
        loc.pop('ko_by_enemy_segment', None)
        loc.pop('ko_by_self_action', None)
        if result.get('knocked_out'):
            if getattr(game, '_segment_enemy', False):
                loc['ko_by_enemy_segment'] = True
            else:
                loc['ko_by_self_action'] = True

    def on_ko(self, game, side, slot, pet, mem, emit):
        dead_member = game.battle.teams[side].members[slot]
        loc = mem.get('local', {})
        if loc.pop('ko_by_self_action', False):
            return
        by_enemy = loc.pop('ko_by_enemy_segment', False)
        if not by_enemy and getattr(game, '_active_cast', None) is None and any(k not in CONTROL for k in dead_member.ticks):
            return
        if pet.awake and dead_member.ticks:
            total_pow = sum(s.power for s in pet.skills if s.power > 0)
            total_rem = sum(game.pp[side][slot])
            total_max = sum(s.pp for s in pet.skills)
            if total_max > 0 and total_pow > 0:
                dmg = total_pow * total_rem // total_max
                if dmg > 0:
                    from segments import segment
                    res = segment(game, 1 - side, dmg, source=side, enemy_skill=False)
                    if res.get('output'):
                        game.recover(True, 1 - side)

    def on_cannot_act(self, game, side, pet, mem):
        if mem['local'].get('jiamian', -1) >= game.turn:
            front = game.battle.teams[side].front
            if front.hp <= 0:
                return
            cleanse_status(front)
            max_pow = max((s.power for s in pet.skills if s.power > 0), default=0)
            if max_pow > 0:
                from segments import segment
                res = segment(game, 1 - side, max_pow, source=side, enemy_skill=False)
                if res.get('output'):
                    game.recover(True, 1 - side)
                game.heal(side, max_pow)
            game.change_pp(1 - side, -1)
            jiamian_slot = next((idx for idx, s in enumerate(pet.skills) if s.sid == 3665), None)
            game.change_pp(side, 1, exclude=jiamian_slot)

    def on_check_certain(self, cast, certain):
        if cast.key == 3667 and not cast.follow:
            return True
        if cast.key == 3668 and cast.m.get('huangyan', 0) >= 8:
            return True
        return certain

    def on_cast_before_script(self, cast, hit):
        if not hit:
            return
        if not cast.follow and cast.s.power > 0 and cast.l.get('xuyan_power_until', -1) >= cast.turn:
            cast.power += 30
        if cast.key == 629 and cast.follow:
            step = cast.l.get('heian_step', 1) + 1
            cast.l['heian_step'] = step
            cast.power = max(1, cast.power // (2 ** (step - 1)))

    def on_cast_passive(self, cast):
        if not cast.follow and cast.p.awake:
            has_non_ctrl = any(k not in CONTROL for k in cast.u.ticks)
            if has_non_ctrl:
                cast.heal((cast.u.maximum - cast.u.hp) * 10 // 100)

    def on_ally_active_cast(self, cast, ally_slot, ally_mem):
        if cast.m.get('kuilei_heal_owner') and ally_mem is not cast.m:
            if cast.g.spec[cast.i][ally_slot].name == '织魇帅帅' and cast.a.members[ally_slot].hp > 0:
                cast.a.members[ally_slot].heal(60)

    def skill_3665(self, c):
        if c.i != c.j:
            res = c.g.apply_status(c.j, '束缚', source=c.i)
            c.log('束缚', result=res)
            if res in ('已记录', '已刷新'):
                c.l['jiamian_follow_until'] = c.turn + 4
        dots = {'中毒', '剧毒', '寄生', '烧伤', '诅咒'} if c.u.defence.get('no_cleanse_dot') else set()
        before_st = sum(1 for k in c.u.ticks if k != '束缚')
        for k in [st for st in list(c.u.ticks) if st != '束缚' and st not in dots]:
            if k == '睡眠':
                c.u.deep_sleep = False
            c.u.ticks.pop(k, None)
        after_st = sum(1 for k in c.u.ticks if k != '束缚')
        had_st = after_st < before_st
        before_neg = sum(1 for v in c.u.stages.values() if v < 0)
        c.u.cleanse_down(force=True)
        after_neg = sum(1 for v in c.u.stages.values() if v < 0)
        had_neg = after_neg < before_neg
        c.heal(c.u.maximum * 40 // 100)
        pp_gain = int(had_st) + int(had_neg)
        if pp_gain > 0:
            pw_slots = [idx for idx, s in enumerate(c.p.skills) if s.power > 0]
            if pw_slots:
                c.restore(pp_gain, slots=pw_slots)
        if not c.first and c.i != c.j and c.v.hp > 0:
            max_pow = max((s.power for s in c.p.skills if s.power > 0), default=0)
            if max_pow > 0:
                c.strike(max_pow)
        c.sustain('jiamian', 4)
        activate_third_plugin([c.g.info(x)[1]['local'] for x in (0, 1)], c.l, [c.i, c.a.active])
        c.field('铁壁', 4, False)

    def skill_3666(self, c):
        cnt = sum(1 for v in c.u.stages.values() if v != 0)
        c.power += 15 * cnt
        c.heal(120)
        if c.u.hp < c.b.teams[1 - c.i].front.hp:
            c.l['xuyan_power_until'] = c.turn + 2
        if c.i != c.j and c.m.get('foe_new_target', True):
            c.delete(1)
            c.m['foe_new_target'] = False
        c.l['xuyan_after'] = True

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        owner_mem['foe_new_target'] = True

    def skill_3667(self, c):
        opp = 1 - c.i
        foe_sel = c.g.selected[opp]
        foe_pet = c.g.info(opp)[0]
        same_type = False
        if foe_sel is not None:
            foe_sk = foe_pet.skills[foe_sel]
            same_type = (foe_sk.category == '变化') == (c.s.category == '变化')
        self._add_lie(c.m, 2 if same_type else -1)
        if not c.follow:
            c.power += min(50, 5 * c.m.get('huangyan', 0))
            if c.u.stages.get('魔攻', 0) < 4:
                c.u.change('魔攻', 1)
            env = c.g.fields.environment.active
            if env:
                c.field('铁壁', c.g.fields.environment.rounds, False)
            if c.g.fields.weather.active:
                old_board = c.g.board
                cleared = False
                for idx in (0, 1):
                    if c.g.board.sides[idx].kind == '天气':
                        c.g.board = c.g.board.clear('无条件', idx)
                        c.g.expired = c.g.expired.clear('无条件', idx)
                        cleared = True
                if cleared:
                    c.g.fields = project(c.g.board)
                    from extensions214 import notify_board_change
                    notify_board_change(c.g, old_board, 'clear')
        else:
            right_slot = c.a.active + 1
            if right_slot < len(c.a.members):
                rp = c.g.spec[c.i][right_slot]
                from affinity import GODS
                if not (set(rp.types) & GODS):
                    spd_pos = max(0, c.a.members[right_slot].stages.get('速度', 0))
                    c.power += min(30, 10 * spd_pos)
            if c.i != c.j and c.v.hp > 0:
                w = c.g.fields.weather
                e = c.g.fields.environment
                cur_f = (w.rounds if w.active else 0) or (e.rounds if e.active else 0)
                diff = abs(cur_f - c.l.get('prev_f_rounds', 0))
                amt = min(120, 30 + 30 * diff)
                c.strike(amt)
                c.heal(amt)
        if c.i != c.j and foe_sel is not None:
            del_n = max(1, ceil(c.m.get('huangyan', 0) * 0.25))
            c.delete(del_n, [foe_sel])

    def skill_3668(self, c):
        right_slot = c.a.active + 1
        has_right = False
        if right_slot < len(c.a.members):
            rp = c.g.spec[c.i][right_slot]
            from affinity import GODS
            if not (set(rp.types) & GODS):
                has_right = True
                rm = c.a.members[right_slot]
                use_magic = rp.magic > rp.attack
                base_atk = rp.magic if use_magic else rp.attack
                atk_st = rm.stages.get('魔攻' if use_magic else '攻击', 0)
                atk_val = base_atk * (2 + atk_st) // 2 if atk_st >= 0 else base_atk * 2 // (2 - atk_st)
                base_def = c.q.resist if use_magic else c.q.defense
                def_st = c.v.stages.get('魔防' if use_magic else '防御', 0)
                def_val = base_def * (2 + def_st) // 2 if def_st >= 0 else base_def * 2 // (2 - def_st)
                from affinity import calculate
                aff = calculate(rp.types[0], c.v.types)
                base_dmg = max(1, 120 * atk_val // max(1, def_val) * 84 // 100)
                dmg = min(200, int(base_dmg * aff.multiplier))
                if c.m.get('huangyan', 0) >= 5:
                    dmg = min(200, dmg * 130 // 100)
                if c.i != c.j and c.v.hp > 0:
                    c.strike(dmg)
                if not str(aff.multiplier).startswith('1/') and rm.hp > 0:
                    rm.change('速度', 1)
                if rm.hp > 0:
                    rm.heal(80)
                    c.g.memory[c.i][right_slot]['kuilei_heal_owner'] = True
        if not has_right and c.i != c.j and c.v.hp > 0:
            atk_st = c.u.stages.get('魔攻', 0)
            atk_val = c.p.magic * (2 + atk_st) // 2 if atk_st >= 0 else c.p.magic * 2 // (2 - atk_st)
            def_st = c.v.stages.get('魔防', 0)
            def_val = c.q.resist * (2 + def_st) // 2 if def_st >= 0 else c.q.resist * 2 // (2 - def_st)
            base_dmg = max(1, 120 * atk_val // max(1, def_val) * 84 // 100)
            dmg = min(200, base_dmg)
            if c.m.get('huangyan', 0) >= 5:
                dmg = min(200, dmg * 130 // 100)
            c.strike(dmg)
        if c.i != c.j:
            del_n = 2 if c.m.get('huangyan', 0) >= 8 else 1
            c.delete(del_n)
        if c.m.get('huangyan', 0) >= 8:
            c.m['huangyan'] = 0
            cleanse(c.u)
            if c.u.hp > 0:
                c.g.apply_status(c.i, '烧伤', source=c.i)
            c.restore(1, slots=[0])

    def skill_1198(self, c):
        if c.i != c.j:
            c.v.change('防御', mode='reset', force=False)
        c.l['cannot_act_turn'] = c.turn + 1

    def skill_629(self, c):
        if not c.follow:
            c.l['heian_step'] = 1

    def skill_444(self, c):
        if c.i != c.j:
            c.v.change('攻击', -2, force=False)
            c.v.change('魔攻', -2, force=False)
        if c.u.hp > 0:
            from segments import segment
            res = segment(c.g, c.i, c.u.hp, source=c.i, enemy_skill=False)
            if res.get('output'):
                c.g.recover(False, c.i)

    def on_cast_after(self, cast):
        if not cast.follow and cast.u.hp > 0 and self._has_3665(cast.p):
            if cast.s.element == '机械':
                cast.g.apply_status(cast.i, '束缚', source=cast.i)
            if cast.s.element == '恶魔':
                self._add_lie(cast.m, 2)
        if cast.l.pop('xuyan_after', False) and cast.i != cast.j:
            max_pos = max(
                (v for p in (cast.u, cast.v) for v in p.stages.values() if v > 0),
                default=0,
            )
            landed = getattr(cast, 'power_landed', cast.output)
            amt = max(80, min(120, 200 + 40 * max_pos - landed))
            if cast.v.hp > 0:
                cast.strike(amt)
            if amt >= 100:
                cast.v.change('命中', 1)
                for k, v in list(positive(cast.v).items()):
                    if k != '命中':
                        cast.v.change(k, -1, force=True)
            else:
                cast.splash(amt)

    def status_badges(self, game, side, slot, mem):
        badges = []
        hy = mem.get('huangyan', 0)
        if hy:
            badges.append(f'谎言 {hy}')
        if mem.get('local', {}).get('jiamian', -1) >= game.turn:
            badges.append('铁壁双损')
        return badges
