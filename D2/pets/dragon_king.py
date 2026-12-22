"""圣裁战龙王插件。"""
from math import ceil
import status_core
from pets.base import PetPlugin, cleanse, reset, reset_all


class DragonKingPlugin(PetPlugin):
    name = '圣裁战龙王'
    default_skills = (2939, 2941, 2942, 1540)
    skill_pool = (2939, 2940, 2941, 2942, 2965, 1586, 1540)
    self_target_skills = frozenset({2939})
    independent_skills = {2941: ('效果',)}
    repeat_skills = {2940: 2}
    crest = (
        '#e6bd67',
        '#99541c',
        'M7 7 22 15 40 6 35 16 43 21 30 27 38 28 30 38 11 43 20 34 14 24 6 25 11 17ZM21 18 28 22 34 18Z',
    )
    skill_tips = {
        '唤魂龙谕': '净化恢复，叠加龙魂并召唤龙阵，首回合闪避后手。',
        '圣怒逆鳞': '连续 3 回合。首回合恐惧删 PP 固伤吸血，净异常并反弹后手异常，不耗龙魂。同一次出招仅反删和回 PP 一次，龙阵下只删变化格；后续按异常打 999 或固伤波及。',
        '衔烛移星': '先手必中，诅咒并删 PP，自身精力较低时获得护盾；未克制强制重置，被抵抗降疗。',
        '踏绛龙行': '删 PP 并回复其他专属技能，根据受伤情况增威，强化分支取决于自身状态。',
        '武震寰宇': '全队武系技能增威，按上回合先手值比较决定追加发动或删 PP 吸血。',
        '龙鳞战甲': '净化回血并 4 回合免控免负面，2 回合内受威力伤反击 100% 固伤。',
        '苍龙追月': '威力伤害前强化 1 级物攻和速度。',
    }

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid == 2939:
            return min(2, sum('龙' in q.types for q in game.spec[side]))
        return 0

    def order_force(self, game, side, own_base_prio, foe_base_prio, own_skill, foe_skill):
        if own_skill is not None and own_skill.sid == 2939:
            if sum('龙' in q.types for q in game.spec[side]) >= 3:
                return 1
        return 0

    def is_skill_immune(self, game, side, pet, mem, status):
        loc = mem.get('local', {})
        return (
            loc.get('shengnu_later_immune') == game.turn
            and getattr(game, 'first', None) == side
            and getattr(game, '_status_source', None) not in (None, side)
        )

    def is_immune(self, game, side, pet, mem, status):
        return bool(pet.awake and mem.get('local', {}).get('souls', 0) > 0)

    def on_immune_block(self, game, side, pet, mem, status):
        t = game.battle.teams[side].front
        loc = mem['local']
        src = getattr(game, '_status_source', None)
        if (
            loc.get('shengnu_later_immune') == game.turn
            and getattr(game, 'first', None) == side
            and src not in (None, side)
        ):
            # 仅在技能出招内逐项反弹。独立异常通知没有施法上下文。
            cast = getattr(game, '_active_cast', None)
            if cast is not None:
                game.apply_status(src, status)  # 无来源返还，避免再次反弹
                # 同回合其他技能或续段另有 Cast，不共用 PP 结算标记。
                if getattr(cast, '_shengnu_pp_paid', False):
                    return
                cast._shengnu_pp_paid = True
            if game.board.local(src) == '龙阵':
                foe_pet = game.info(src)[0]
                status_slots = [idx for idx, s in enumerate(foe_pet.skills) if s.category == '变化']
                if status_slots:
                    game.change_pp(src, -1, slots=status_slots)
            else:
                game.change_pp(src, -1)
            game.change_pp(side, 1)
            return
        if not pet.awake or not loc.get('souls'):
            return
        other_immune = (
            status_core.innate(t.types, status)
            or any(status in x.get('statuses', status_core.CONTROL) for x in t.buffs.values() if x['op'] == '双免')
            or game.board.local(side) == '圣光'
            or status in t.immunity
            or loc.get('partial', {}).get(status, -1) >= game.turn
            or game.battle.teams[side].shared_immunity.get(str(t.pid), {}).get(status, -1) >= game.turn
            or loc.get('immune', -1) >= game.turn
        )
        if not other_immune:
            loc['souls'] -= 1

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if not defender.awake or mem['local'].get('_tajiang_cost'):
            return n, cap
        return max(0, n - 40 - 15 * mem['local'].get('souls', 0)), cap

    def on_attack_scale(self, cast):
        if cast.l.get('dragon', 0) >= cast.turn:
            cast.scale = cast.scale * min(130, 115 + 5 * cast.dragon) // 100

    def on_check_certain(self, cast, certain):
        if cast.key == 2941 and cast.first:
            return True
        return certain

    def skill_2939(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * (50 + 5 * c.dragon) // 100)
        c.sustain('dragon', 6)
        c.l.update(
            souls=min(5, c.l.get('souls', 0) + 3),
            later=max(c.turn, c.l.get('later', 0)),
            dragon_reset=c.turn,
        )
        c.field('龙阵', 6)

    def skill_2940(self, c):
        if not c.follow:
            c.status('恐惧')
            c.delete(1)
            amt = min(150, max(c.v.hp, c.v.maximum - c.v.hp) * 20 // 100)
            if amt > 0:
                c.strike(amt)
                c.heal(amt)
            if c.u.defence.get('no_cleanse_dot'):
                for st in [k for k in c.u.ticks if k not in status_core.DOT]:
                    c.u.ticks.pop(st, None)
                if '睡眠' not in c.u.ticks:
                    c.u.deep_sleep = False
            else:
                if '睡眠' in c.u.ticks:
                    c.u.deep_sleep = False
                c.u.ticks.clear()
            c.l['shengnu_later_immune'] = c.turn
        else:
            if len(c.v.ticks) >= 2:
                c.strike(999)
            else:
                dmg = min(120, c.v.hp * 15 // 100 + (c.u.maximum - c.u.hp) * 20 // 100)
                if dmg > 0:
                    c.strike(dmg)
                    actual = next(
                        (e.get('output', dmg) for e in reversed(c.out['events']) if e.get('event') == '固伤'),
                        dmg,
                    )
                    if c.i != c.j and actual > 0:
                        c.splash(actual * 60 // 100)

    def skill_2941(self, c):
        half = c.u.hp * 2 <= c.u.maximum
        c.delete(2 if half or sum(c.own) * 2 <= sum(s.pp for s in c.p.skills) else 1)
        c.status('诅咒')
        c.power += min(80, 100 - 15 * c.l.get('souls', 0)) + min(100, (c.u.maximum - c.u.hp) // 5)
        if half:
            slots = [idx for idx, s in enumerate(c.p.skills) if s.sid == 2939]
            if slots:
                c.restore(1, slots=slots)

    def skill_2942(self, c):
        c.delete(1)
        slots = [idx for idx, s in enumerate(c.p.skills) if s.sid in (2939, 2940, 2941, 2965)]
        if slots:
            c.restore(1, slots=slots)
        taken = c.g.hurt[c.i]
        if not taken:
            c.m['bonus'] = min(40, c.m.get('bonus', 0) + 15)
        c.power += c.m.get('bonus', 0) + min(100, taken // 5)
        if any(k != '攻击' or n < 0 for k, n in c.u.stages.items()):
            total = reset_all(c.u, force=True)
            if c.u.hp * 2 <= c.u.maximum:
                c.scale = c.scale * 150 // 100
            else:
                from segments import segment
                # 踏绛龙行按高于半血的部分换盾。这一笔自身代价不再扣龙魂减伤。
                c.l['_tajiang_cost'] = True
                try:
                    res = segment(c.g, c.i, c.u.hp - c.u.maximum // 2, source=c.i, enemy_skill=False)
                finally:
                    c.l.pop('_tajiang_cost', None)
                cost = res['output']
                if cost > 0:
                    c.g.recover(False, c.i)
                    if c.u.shield < 150:
                        c.u.shield = min(150, c.u.shield + cost)
                c.strike(min(150, 40 + 30 * total))
        elif c.u.stages.get('攻击', 0) < 2:
            c.u.change('攻击', 1)

    def on_cast_after(self, c):
        if c.key == 2941:
            if not c.out.get('effective'):
                reset(c.v, True, rule='衔烛移星')
            if str(c.out.get('relation', '')).startswith('1/'):
                c.v.modify(f'{c.i}/{c.a.active}/2941', '减疗', '全部', 50, 3)
            if c.u.hp > 0 and c.u.hp * 2 <= c.u.maximum and c.output > 0 and c.u.shield < 150:
                c.u.shield = min(150, c.u.shield + c.output * 40 // 100)

    def status_badges(self, game, side, slot, mem):
        souls = mem.get('local', {}).get('souls')
        return ['龙魂 ' + str(souls)] if souls else []

    def on_cast_passive(self, c):
        if c.s.category == '变化':
            c.l['souls'] = min(5, c.l.get('souls', 0) + ceil(abs(c.s.priority - 10) / 2))
        elif c.u.hp > 0 and (c.u.hp * 2 <= c.u.maximum or c.dragon >= 4):
            env = c.g.fields.environment
            if env.active == '龙阵':
                from extensions214 import adjust_board
                adjust_board(c.g, '龙阵', 1)
            elif env.active:
                from extensions214 import cast_ground
                cast_ground(c.g, c.i, '龙阵', env.rounds, c.first, force=True)
            if c.u.hp * 2 <= c.u.maximum:
                amount = c.output * 30 // 100
                if amount > 0:
                    if c.i != c.j and c.v.hp > 0:
                        c.strike(amount)
                    if c.u.shield < 150:
                        c.u.shield = min(150, c.u.shield + amount)

    def on_cast_reaction(self, cast, hit):
        if hit and cast.i != cast.j and not cast.first and cast.s.targets_enemy and cast.r.get('dragon_reset') == cast.turn:
            reset(cast.v)
            reset(cast.u)
