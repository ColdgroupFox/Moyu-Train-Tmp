"""圣萌王者插件（无血脉）。"""
import rules215 as fx
from extensions214 import clear_board
from phases import restart_follow
from pets.base import PetPlugin, cleanse_status, positive, reset


class HolyCutePlugin(PetPlugin):
    name = '圣萌王者'
    talent_override = ('无血脉', 0)
    default_skills = (1769, 1771, 1772, 1770)
    skill_pool = (1769, 1771, 1772, 1770, 1636, 405)
    self_target_skills = frozenset({1769})
    independent_skills = {1771: ('效果',), 1772: ('效果',), 1770: ('效果',)}
    crest = (
        '#ffb3dc',
        '#9e2c6f',
        'M24 8c4-5 12-4 14 4 2 8-6 18-14 26C16 30 8 20 10 12c2-8 10-9 14-4Z',
    )
    skill_tips = {
        '王者之威': '净异常回 35%，5 回合免控且任伤降 1/3；物防>=魔防倒置负面并按场下正强队友数+1~3 魔攻，否则净负召梦境 5 回合；后手重置本技 PP。',
        '决胜千里': '打固伤与萌系队友波及并-1 魔攻；主动使用赋予双方陷阱标记，3 回合后双方仍带标记则造成 9999 固伤（换下清除）。miss 仍生效。',
        '绝境逢生': '按自身异常+负面项数删敌全技 PP（上限 5），净化免控 3 回合回 30%（<20% 血回 100%）；物防>=魔防清梦境锁无场 3 回合，否则清梦境外天气环境。miss 仍生效。',
        '怒冲凌霄': '连发 2 回合；首回合-2 速、非强制消敌正强并恐惧；次回合按正强等级增威（上限 270），威力后非强制重置自身正面。miss 仍生效。',
    }

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n > 0 and mem.get('local', {}).get('wangzhe_dr', -1) >= game.turn:
            n = n * 2 // 3
        return n, cap

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'trap_explode':
            loc = mem.get('local', {})
            foe_ref = loc.pop('trap_foe', None)
            if loc.pop('trap_mark', False) and foe_ref is not None:
                fs, fslot = foe_ref
                ft = game.battle.teams[fs]
                if ft.active == fslot:
                    floc = game.memory[fs][fslot].get('local', {})
                    if floc.pop('trap_mark', False):
                        from segments import segment
                        if game.battle.teams[side].front.hp > 0:
                            r0 = segment(game, side, 9999, source=side, enemy_skill=False)
                            game.recover(False, side)
                            emit('陷阱引爆', side, detail=r0)
                        if ft.front.hp > 0:
                            r1 = segment(game, fs, 9999, source=side, enemy_skill=True)
                            game.recover(True, fs)
                            emit('陷阱引爆', fs, detail=r1)

    def on_cast_after(self, cast):
        if cast.key == 1770 and cast.follow and cast.u.hp > 0:
            reset(cast.u, force=False)

    def skill_1769(self, c):
        cleanse_status(c.u)
        c.heal(c.u.maximum * 35 // 100)
        c.extend_sustain('immune', 5)
        c.sustain('wangzhe_dr', 5)
        if not c.follow:
            if fx.stat(c.u, c.p, '防御') >= fx.stat(c.u, c.p, '魔防'):
                for k, v in list(c.u.stages.items()):
                    if v < 0:
                        c.u.change(k, mode='invert', force=True)
                pos_allies = sum(1 for idx in c.a.bench() if positive(c.a.members[idx]))
                c.u.change('魔攻', min(3, 1 + pos_allies))
            else:
                c.u.cleanse_down(force=True)
                c.field('梦境', 5)
            if not c.first and c.own[c.k] < c.s.pp:
                c.restore(c.s.pp - c.own[c.k], slots=[c.k])

    def skill_1771(self, c):
        base_ma = fx.stat(c.u, c.p, '魔攻')
        neg_ma = max(0, -c.u.stages.get('魔攻', 0))
        if c.i != c.j and c.v.hp > 0:
            c.strike(min(120, base_ma * 20 // 100 + 40 * neg_ma))
        cute_cnt = sum(
            1 for side in (0, 1)
            for idx, p in enumerate(c.g.spec[side])
            if idx != c.g.battle.teams[side].active and '萌' in p.types and p.name != self.name
        )
        if cute_cnt > 0 and c.i != c.j:
            c.splash(min(120, 40 * cute_cnt))
        c.u.change('魔攻', -1, force=False)
        if not c.follow and c.j != c.i and c.v.hp > 0:
            c.l['trap_mark'] = True
            c.r['trap_mark'] = True
            c.l['trap_foe'] = [c.j, c.d.active]
            c.sustain('trap_explode', 3)

    def skill_1772(self, c):
        low20 = c.u.hp * 100 < c.u.maximum * 20
        bad = min(5, len(c.u.ticks) + sum(1 for v in c.u.stages.values() if v < 0))
        deleted = False
        if bad > 0 and c.i != c.j:
            changes = c.g.change_pp(c.j, -bad)
            deleted = any(r['actual'] < 0 for r in changes.values())
        cleanse_status(c.u)
        c.u.cleanse_down(force=True)
        c.extend_sustain('immune', 3)
        c.heal(c.u.maximum if low20 else c.u.maximum * 30 // 100)
        if not c.follow:
            if fx.stat(c.u, c.p, '防御') >= fx.stat(c.u, c.p, '魔防'):
                cleared = False
                if c.g.fields.environment.active == '梦境':
                    clear_board(c.g, '无条件')
                    cleared = True
                    c.field('锁定', 3)
                if cleared or deleted:
                    c.restore(1, exclude=c.k)
            else:
                if clear_board(c.g, '一致且非指定非锁', exclude=('梦境',)):
                    c.restore(1, exclude=c.k)

    def skill_1770(self, c):
        if not c.follow:
            restart_follow(c.l, c.k, 1)
            c.u.change('速度', -2, force=False)
            if c.i != c.j:
                reset(c.v, force=False)
                c.status('恐惧')
        else:
            pos_levels = sum(positive(c.u).values())
            c.power += min(270, 30 * pos_levels)

    def status_badges(self, game, side, slot, mem):
        out = []
        loc = mem.get('local', {})
        if loc.get('wangzhe_dr', -1) >= game.turn:
            out.append('王者减伤')
        if loc.get('trap_mark'):
            out.append('陷阱')
        return out

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        if game.memory[foe_side][foe_slot].get('local', {}).get('trap_mark'):
            return ['陷阱']
        return []
