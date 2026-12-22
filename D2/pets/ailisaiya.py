"""爱丽赛亚（3317）宠物插件。"""
from math import ceil
from timing import activate_third_plugin
from pets.base import PetPlugin, cleanse, positive, reset


class AilisaiyaPlugin(PetPlugin):
    name = '爱丽赛亚'
    default_skills = (3699, 3700, 3701, 216)
    skill_pool = (3699, 3700, 3701, 216, 3022, 218)
    supplemental_skills = frozenset({218})
    self_target_skills = frozenset({3699, 216, 218})
    extra_skill_meta = {
        218: dict(skill='回天', pp_max=10, priority=8, power=0, damage_type=3,
                  attack_type=1, kind='虫系变化', hit_hints='自身'),
    }
    repeat_skills = {3700: 2}
    crest = ('#88b836', '#4e7315', 'M24 8l12 8-4 16H16l-4-16z')
    skill_tips = {
        '蹁若棄云': '净化回血，免疫异常负面召迷宫 6 回合；受伤 -25% 并累计威力伤时轮（携带被动）；非首回合按上回合受击段数波及回血；迷宫被清/换 +1 魔防（每次使用仅 1 次）；觉醒主动使用技后下回合删敌 1 PP，敌每回合首次回血跟随回（上限 90）。',
        '迷境离合': '连续 3 回合，每回合提升 15%*时轮威力（上限 100）；首回合回他技 1 PP 并追 25*双方威力技总数固伤；后续回合依威力伤被抵抗/低于 120/不低于 120 触发回 PP/+1 魔攻/删 PP。必中。',
        '裁光匿影': '迷惑（被免删全技 1 PP），+1 闪避并波及（上限 90）；任意天气删敌 2 PP，任意环境召迷宫延长 2 回合；时轮 >50% 视敌魔防为 -1，>65% 必中+10%*时轮威（上限 60）；击杀驱逐自身。',
        '虫洞壁垒': '强化自身 1 级双防。',
        '花舞千刃': '按双方基础速度差增威（上限 100）；血不高于敌追 80 固伤；疾风回他技 1 PP；依敌血是否高于上回合末回血强制降己物攻与敌优势攻或删 PP 波及 30。必中。',
        '回天': '回复自身 50% 最大精力。',
    }

    def on_enter(self, game, side, old, turn):
        loc = game.info(side)[1]['local']
        loc['liuguang_active'] = (old is not None)
        if old is not None:
            loc['entry_immune_1t'] = True
            peers = [game.info(x)[1]['local'] for x in (0, 1)]
            activate_third_plugin(peers, loc, [side, game.battle.teams[side].active])
            activate_third_plugin(peers, loc, [1 - side, game.battle.teams[1 - side].active])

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
        power_loss = (
            result.get('power_loss', 0)
            if getattr(game, '_segment_power', False) and result.get('power_output', 0) > 0
            else 0
        )
        if power_loss > 0 and any(s.sid == 3699 for s in defender.skills):
            mem['local']['shilun'] = mem['local'].get('shilun', 0) + power_loss
        if result.get('output', 0) > 0:
            mem['local']['shilun_cur_hits'] = mem['local'].get('shilun_cur_hits', 0) + 1

    def on_board_change(self, game, side, pet, mem, old_board, new_board, reason):
        loc = mem['local']
        if loc.get('pianruo', -1) >= game.turn and game.battle.teams[side].front.hp > 0:
            old_env = old_board.sides[1].name if old_board.sides[1].kind == '环境' else ''
            new_env = new_board.sides[1].name if new_board.sides[1].kind == '环境' else ''
            if old_env == '迷宫' and new_env != '迷宫' and not loc.get('pianruo_maze_mdef_used'):
                loc['pianruo_maze_mdef_used'] = True
                game.battle.teams[side].front.change('魔防', 1)

    def on_heal_after(self, game, owner_side, target_side, pet, mem, gain, source):
        loc = mem['local']
        if (
            pet.awake
            and game.battle.teams[owner_side].front.hp > 0
            and target_side != owner_side
            and loc.get('pianruo', -1) >= game.turn
            and not loc.get('pianruo_first_turn')
            and loc.get('pianruo_follow_turn') != game.turn
        ):
            amt = min(90, gain)
            if amt > 0:
                loc['pianruo_follow_turn'] = game.turn
                game.heal(owner_side, amt, '跟随回血')

    def on_check_certain(self, cast, certain):
        if cast.key == 3701 and cast.l.get('shilun', 0) * 100 > cast.u.maximum * 65:
            return True
        return certain

    def on_attack_params(self, cast):
        if cast.key == 3701 and cast.l.get('shilun', 0) * 100 > cast.u.maximum * 50:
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
        loc = foe_mem['local']
        hit_del = bool(loc.pop('pianruo_del_foe_armed', False))
        if not hit_del and loc.get('pianruo_del_foe_next', -1) == cast.turn:
            loc.pop('pianruo_del_foe_next', None)
            hit_del = True
        if hit_del:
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
        c.l['pianruo_maze_mdef_used'] = False
        c.field('迷宫', 6, False)

    def skill_3700(self, c):
        shilun = c.l.get('shilun', 0)
        c.power += min(100, shilun * 15 // 100)
        if not c.follow:
            c.restore(1, exclude=c.k)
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
        if env:
            left = c.g.fields.environment.rounds
            c.field('迷宫', 2 + left, False)
        if c.l.get('shilun', 0) * 100 > c.u.maximum * 65:
            c.power += min(60, c.l.get('shilun', 0) * 10 // 100)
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
        if c.g.fields.weather.active == '疾风':
            c.restore(1, exclude=c.k)
        rec = c.l.get('foe_prev_end_hp')
        prev_hp = rec[1] if (rec and rec[0] == c.b.teams[opp].active) else foe_front.hp
        if foe_front.hp > prev_hp:
            c.heal(foe_front.hp - prev_hp)
            c.u.change('攻击', -1, force=True)
            if c.i != c.j:
                stat = '攻击' if foe_pet.attack >= foe_pet.magic else '魔攻'
                c.v.change(stat, -1, force=True)
        elif c.i != c.j:
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                c.delete(1, [foe_sel])
            c.splash(30)

    def on_cast_after(self, cast):
        if not cast.follow and cast.p.awake and cast.l.get('pianruo', -1) >= cast.turn:
            cast.l['pianruo_del_foe_armed'] = True
            cast.l['pianruo_del_foe_next'] = cast.turn + 1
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
