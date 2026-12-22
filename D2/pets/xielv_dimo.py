"""协律迪莫（3313）宠物插件。"""
from pets.base import PetPlugin


class XielvDimoPlugin(PetPlugin):
    name = '协律迪莫'
    default_skills = (3690, 3689, 1754, 2050)
    skill_pool = (3690, 3689, 1754, 2050, 1522)
    self_target_skills = frozenset({3690})
    crest = ('#e6b83c', '#eab324', 'M24 6l5 12h13l-10 8 4 12-12-8-12 8 4-12-10-8h13z')
    skill_tips = {
        '辉光时域': '净化回血，免疫异常负面召雷暴 5 回合；未触发幸运眷顾回他技 1 PP 并赋敌律典；受非主动伤赋律典；敌满 5 层主动威力伤反等量固伤；下只光/电队友获盾。',
        '协奏终章': '召雷暴 1+律典回合；环境时敌全体追固伤；律典 >=1 回血、光/电队友空 PP 增威 60（艾米空 PP 增威 100）；>=3 删敌全技 1 PP 并 +1 物攻。',
        '光风霁月': '回复 15% 最大精力，亲密度满删全技 1 PP；场下光系存活 >=3 且有空 PP 时全队光系回 PP。必中。',
        '智械飞矛': '追 20% 敌最大精力固伤；自身 >20% 血自伤 20%，<=20% 血 +1 双防回 20% 血并回右侧最少 PP 技能 2 PP。',
        'Dc06圣裁': '恐惧对手，被免则威力前强化自身 2 级物攻。',
    }

    def _has_ami(self, game, side):
        return any(q.name == '协律艾米' for q in game.spec[side])

    def _add_lvdian(self, game, side, cnt):
        foe_loc = game.info(1 - side)[1]['local']
        cur = foe_loc.get('lvdian', 0)
        foe_loc['lvdian'] = min(5, cur + cnt)

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        loc.pop('xingyun_triggered', None)
        if defender.awake and n > 0 and game.rng.randrange(2) == 0:
            n = n * 50 // 100
            loc['xingyun_triggered'] = True
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.get('local', {})
        if loc.get('huiguang', -1) < game.turn or result.get('output', 0) <= 0:
            return
        if defender.awake and not loc.get('xingyun_triggered'):
            if game.battle.teams[side].front.hp > 0:
                hg_slot = next((idx for idx, s in enumerate(defender.skills) if s.sid == 3690), -1)
                game.change_pp(side, 1, exclude=hg_slot)
            self._add_lvdian(game, side, 1)
        if getattr(game, '_segment_enemy', False) and (
            getattr(game, '_segment_follow', False) or not getattr(game, '_segment_enemy_skill', False)
        ):
            cnt = 2 if self._has_ami(game, side) else 1
            self._add_lvdian(game, side, cnt)

    def on_power_hit_reflect(self, cast, n, result):
        if (
            not cast.routed
            and not cast.follow
            and cast.i != cast.j
            and cast.r.get('huiguang', -1) >= cast.turn
            and result.get('power_output', 0) > 0
            and cast.l.get('lvdian', 0) >= 5
            and cast.u.hp > 0
        ):
            from segments import segment
            loss = segment(cast.g, cast.i, n, source=cast.j, enemy_skill=False)
            if loss.get('output'):
                cast.g.recover(False, cast.i)

    def skill_3690(self, c):
        c.protect(5, 50)
        c.sustain('negative', 5)
        c.u.immune_down = True
        c.sustain('huiguang', 5)
        c.field('雷暴', 5, True)
        c.a.shared['next_entry_huiguang'] = {'has_ami': self._has_ami(c.g, c.i)}

    def skill_3689(self, c):
        env_left = c.g.fields.environment.rounds if c.g.fields.environment.active else 0
        if env_left > 0 and c.i != c.j:
            amt = min(120, 40 * env_left)
            if c.v.hp > 0:
                c.strike(amt)
            c.splash(amt)
        ld = c.g.info(1 - c.i)[1]['local'].get('lvdian', 0)
        c.field('雷暴', 1 + ld, True)
        if ld >= 1:
            c.heal(40 * ld)
            ami_empty = False
            le_empty = False
            for idx, q in enumerate(c.g.spec[c.i]):
                if any(v <= 0 for v in c.g.pp[c.i][idx]):
                    if q.name == '协律艾米':
                        ami_empty = True
                    if '光' in q.types or '电' in q.types:
                        le_empty = True
            if ami_empty:
                c.power += 100
            elif le_empty:
                c.power += 60
        if ld >= 3:
            if c.i != c.j:
                c.delete(1)
            c.u.change('攻击', 1)

    def skill_1754(self, c):
        c.heal(c.u.maximum * 15 // 100)
        if c.i != c.j:
            c.delete(1)
        light_bench = [
            idx for idx in c.a.bench()
            if '光' in c.g.spec[c.i][idx].types
        ]
        if len(light_bench) >= 3:
            empty_cnt = sum(
                1 for idx in light_bench
                for v in c.g.pp[c.i][idx] if v <= 0
            )
            if empty_cnt > 0:
                gain = 1 + empty_cnt * 2 // 10
                for idx, q in enumerate(c.g.spec[c.i]):
                    if '光' in q.types and c.a.members[idx].hp > 0:
                        c.g.change_pp(c.i, gain, member=idx)

    def skill_2050(self, c):
        if c.i != c.j and c.v.hp > 0:
            c.strike(c.v.maximum * 20 // 100)
        if c.u.hp * 100 > c.u.maximum * 20:
            from segments import segment
            res = segment(c.g, c.i, c.u.maximum * 20 // 100, source=c.i, enemy_skill=False)
            if res.get('output'):
                c.g.recover(False, c.i)
        else:
            c.u.change('防御', 1)
            c.u.change('魔防', 1)
            c.heal(c.u.maximum * 20 // 100)
            right_slots = [idx for idx in range(c.k + 1, len(c.own))]
            if right_slots:
                tgt = min(right_slots, key=lambda idx: (c.own[idx], idx))
                c.restore(2, slots=[tgt])

    def skill_1522(self, c):
        if c.i != c.j:
            res = c.g.apply_status(c.j, '恐惧', source=c.i)
            c.log('恐惧', result=res)
            if res == '免疫':
                c.u.change('攻击', 2)

    def status_badges(self, game, side, slot, mem):
        badges = []
        if mem.get('local', {}).get('huiguang', -1) >= game.turn:
            badges.append('免疫异常')
        return badges

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        ld = game.info(foe_side)[1].get('local', {}).get('lvdian', 0)
        return [f'律典 {ld}'] if ld else []
