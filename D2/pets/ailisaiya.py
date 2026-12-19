"""爱丽赛亚（3317）宠物插件。"""
from math import ceil
from pets.base import PetPlugin, cleanse, positive, reset


class AilisaiyaPlugin(PetPlugin):
    name = '爱丽赛亚'
    default_skills = (3699, 3700, 3701, 216)
    skill_pool = (3699, 3700, 3701, 216, 3022)
    self_target_skills = frozenset({3699, 216})
    repeat_skills = {3700: 2}
    crest = ('#88b836', '#4e7315', 'M24 8l12 8-4 16H16l-4-16z')
    skill_tips = {
        '蹁若棄云': '净化回血，免疫异常负面召迷宫 6 回合；受伤 -25% 并累计时轮（携带被动）；非首回合按上回合受击段数波及回血；迷宫被清/换 +1 魔防；觉醒非首回合 PP 减少 >=3 下回合删敌 PP，敌回血跟随回（上限 90）。',
        '迷境离合': '连续 3 回合，每回合提升 15%*时轮威力；首回合追 25*双方威力技总数固伤；后续回合依威力伤被抵抗/低于 120/不低于 120 触发回 PP/+1 魔攻/删 PP。必中。',
        '裁光匿影': '迷惑（被免删全技 1 PP），+1 闪避并波及（上限 90）；任意天气删敌 2 PP，非迷宫环境召迷宫；时轮 >65% 必中+30 威+视敌魔防为 -1；击杀驱逐自身。',
        '虫洞壁垒': '强化自身 1 级双防。',
        '花舞千刃': '按双方基础速度差增威（上限 100）；血不高于敌追 80 固伤；依敌血是否高于上回合末回血降优势攻或删 PP 波及 30。必中。',
    }

    def on_enter(self, game, side, old, turn):
        loc = game.info(side)[1]['local']
        loc['liuguang_active'] = (old is not None)
        if old is not None:
            loc['entry_immune_1t'] = True

    def extra_pp_cost(self, game, actor_side, owner_side, owner_pet, owner_mem, skill):
        if owner_pet.awake and owner_mem.get('local', {}).get('liuguang_active', False):
            return True
        return False

    def on_exit(self, game, side, exiting_slot, pet, mem):
        if pet.awake:
            front = game.battle.teams[side].members[exiting_slot]
            pos = list(positive(front).keys())
            if pos:
                reset(front, True)
                game.battle.teams[side].shared['liuguang_pass_stages'] = pos

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem['local']
        prev_hits = loc.get('shilun_cur_hits', 0)
        loc['shilun_cur_hits'] = 0
        cur_pp = list(game.pp[side][game.battle.teams[side].active])
        prev_pp = loc.get('pp_prev_turn')
        loc['pp_prev_turn'] = cur_pp
        if (
            game.battle.teams[side].front.hp > 0
            and loc.get('pianruo', -1) >= game.turn
            and not loc.get('pianruo_first_turn')
        ):
            if prev_hits >= 2:
                amt = 50 * prev_hits
                game.battle.teams[1 - side].bench_damage(amt)
                for idx in game.battle.teams[side].bench():
                    game.battle.teams[side].members[idx].heal(amt)
            if pet.awake and prev_pp and any(prev_pp[idx] - cur_pp[idx] >= 3 for idx in range(len(cur_pp))):
                loc['pianruo_del_foe_next'] = game.turn + 1
        if any(s.sid == 3700 and idx in loc.get('follow', ()) for idx, s in enumerate(pet.skills)):
            loc['mijing_follow_turn'] = game.turn

    def on_round_end_team(self, game, side, old):
        foe_team = game.battle.teams[1 - side]
        game.info(side)[1].setdefault('local', {})['foe_prev_end_hp'] = (foe_team.active, foe_team.front.hp)

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if mem['local'].get('pianruo', -1) >= game.turn and n > 0:
            n = n * 75 // 100
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loss = result.get('hp_loss', 0)
        if loss > 0 and any(s.sid == 3699 for s in defender.skills):
            mem['local']['shilun'] = mem['local'].get('shilun', 0) + loss
        if result.get('output', 0) > 0:
            mem['local']['shilun_cur_hits'] = mem['local'].get('shilun_cur_hits', 0) + 1

    def on_board_change(self, game, side, pet, mem, old_board, new_board, reason):
        if mem['local'].get('pianruo', -1) >= game.turn and game.battle.teams[side].front.hp > 0:
            old_env = old_board.sides[1].name if old_board.sides[1].kind == '环境' else ''
            new_env = new_board.sides[1].name if new_board.sides[1].kind == '环境' else ''
            if old_env == '迷宫' and new_env != '迷宫':
                game.battle.teams[side].front.change('魔防', 1)

    def on_heal_after(self, game, owner_side, target_side, pet, mem, gain, source):
        if (
            pet.awake
            and game.battle.teams[owner_side].front.hp > 0
            and target_side != owner_side
            and mem['local'].get('pianruo', -1) >= game.turn
            and not mem['local'].get('pianruo_first_turn')
        ):
            amt = min(90, gain)
            if amt > 0:
                game.heal(owner_side, amt, '跟随回血')

    def on_check_certain(self, cast, certain):
        if cast.key == 3701 and cast.l.get('shilun', 0) * 100 > cast.u.maximum * 65:
            return True
        return certain

    def on_attack_params(self, cast):
        if cast.key == 3701 and cast.l.get('shilun', 0) * 100 > cast.u.maximum * 65:
            return {'def_stage_override': -1}
        return {}

    def on_cast_before_script(self, cast, hit):
        pass

    def on_cast_passive(self, cast):
        if cast.p.awake and cast.u.hp > 0 and cast.l.get('liuguang_active', False) and cast.s.category == '变化':
            pos = list(positive(cast.u).keys())
            if pos:
                st = cast.g.rng.choice(pos)
                cast.u.change(st, mode='reset', force=True, bypass_lock=True)

    def on_foe_active_cast(self, cast, hit, owner_side):
        foe_pet, foe_mem = cast.g.info(owner_side)
        if foe_pet.awake and foe_mem.get('local', {}).get('liuguang_active', False) and cast.s.category == '变化' and cast.u.hp > 0:
            pos = list(positive(cast.u).keys())
            if pos:
                st = cast.g.rng.choice(pos)
                cast.u.change(st, mode='reset', force=True, bypass_lock=True)
        if foe_mem['local'].pop('pianruo_del_foe_next', -1) == cast.turn:
            cast.g.change_pp(cast.i, -1, slots=[cast.k], allow_protected=True)

    def on_duration_tick(self, game, side, pet, mem, key, left_after, slot, emit):
        if key == 'pianruo':
            mem['local']['pianruo_first_turn'] = False

    def skill_3699(self, c):
        c.protect(6, 50)
        c.sustain('negative', 6)
        c.u.immune_down = True
        c.sustain('pianruo', 6)
        c.l['pianruo_first_turn'] = True
        c.field('迷宫', 6, False)

    def skill_3700(self, c):
        shilun = c.l.get('shilun', 0)
        c.power += shilun * 15 // 100
        if not c.follow:
            power_moves = sum(
                1 for s_side in (0, 1)
                for sk in c.g.info(s_side)[0].skills if sk.power > 0
            )
            if c.i != c.j and c.v.hp > 0:
                c.strike(25 * power_moves)

    def skill_3701(self, c):
        if c.i != c.j:
            res = c.g.apply_status(c.j, '迷惑', source=c.i)
            c.log('迷惑', result=res)
            if res == '免疫':
                c.delete(1)
        c.u.change('闪避', 1)
        pos_cnt = len(positive(c.u))
        if pos_cnt > 0 and c.i != c.j:
            c.splash(min(90, 30 * pos_cnt))
        if c.i != c.j and c.g.fields.weather.active:
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                c.delete(2, [foe_sel])
        env = c.g.fields.environment.active
        if env and env != '迷宫':
            left = c.g.fields.environment.rounds
            c.field('迷宫', 2 + left, False)
        if c.l.get('shilun', 0) * 100 > c.u.maximum * 65:
            c.power += 30
        c.l['caiguang_after'] = True

    def skill_216(self, c):
        c.u.change('防御', 1)
        c.u.change('魔防', 1)

    def skill_3022(self, c):
        opp = 1 - c.i
        foe_pet = c.g.info(opp)[0]
        foe_front = c.b.teams[opp].front
        diff = abs(c.p.speed - foe_pet.speed)
        mult = c.g.rng.randint(1, 3)
        c.power += min(100, diff * mult)
        if c.i != c.j and c.u.hp <= c.v.hp and c.v.hp > 0:
            c.strike(80)
        rec = c.l.get('foe_prev_end_hp')
        prev_hp = rec[1] if (rec and rec[0] == c.b.teams[opp].active) else foe_front.hp
        if foe_front.hp > prev_hp:
            c.heal(foe_front.hp - prev_hp)
            if c.i != c.j:
                stat = '攻击' if foe_pet.attack >= foe_pet.magic else '魔攻'
                c.v.change(stat, -1)
        elif c.i != c.j:
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                c.delete(1, [foe_sel])
            c.splash(30)

    def on_cast_after(self, cast):
        if not cast.follow and cast.s.power > 0 and cast.l.get('mijing_follow_turn') == cast.turn:
            rel = str(cast.out.get('relation', ''))
            if rel.startswith('1/'):
                cast.restore(1, exclude=cast.k)
            if cast.output < 120:
                if cast.u.hp > 0 and cast.l.get('shilun', 0) * 100 > cast.u.maximum * 50:
                    cast.u.change('魔攻', 1)
            elif cast.i != cast.j:
                foe_sel = cast.g.selected[cast.j]
                if foe_sel is not None:
                    cnt = max(1, len(positive(cast.v)))
                    cast.delete(cnt, [foe_sel])
        if cast.l.pop('caiguang_after', False) and cast.i != cast.j and cast.v.hp <= 0 and cast.u.hp > 0:
            cast.b.expel(cast.i, cast.i)

    def status_badges(self, game, side, slot, mem):
        badges = []
        sl = mem.get('local', {}).get('shilun', 0)
        if sl:
            badges.append(f'时轮 {sl}')
        if mem.get('local', {}).get('pianruo', -1) >= game.turn:
            badges.append('免疫异常')
        return badges
