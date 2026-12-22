"""斗战胜佛（2655）宠物插件。"""
from extensions214 import clear_board
from phases import remaining_sustain, restart_follow
from pets.base import PetPlugin, cleanse, positive, reset_all


class DouzhanShengfoPlugin(PetPlugin):
    name = '斗战胜佛'
    talent_override = (0, '')
    innate_immunities = frozenset({
        '睡眠', '恐惧', '冰冻', '麻醉', '迷惑', '混乱', '束缚',
        '烧伤', '中毒', '剧毒', '寄生', '诅咒',
    })
    default_skills = (2134, 2135, 2136, 2137)
    skill_pool = (2134, 2135, 2136, 2137, 1313)
    self_target_skills = frozenset({2134})
    repeat_skills = {2134: 4}
    independent_skills = {2137: ('效果',)}
    protected_skills = frozenset({2137})
    own_restore_exception_skills = frozenset({2137})
    crest = ('#ffca28', '#e65100', 'M24 6l8 10h8l-6 10 4 14-10-6-10 6 4-14-6-10h8z')
    skill_tips = {
        '大品天仙决': '连续 5 回合每回合回（25%+4%*正面等级数，上限 50%）血，并将攻防魔防速负级倒置翻倍、0 级置 1（物攻置 2）。',
        '七十二变': '非强重置敌正负面，威后按威伤与重置项数回血；大品回合连发 3 回合固伤（上限自身 40% 最大精力）并停用大品强化；非大品+30 威闪后手（仅对手无强化时净化锁强）、3 回合降克制伤且任意技能对翼萌毒虫必暴。必中。',
        '法天象地': '未受伤必中+30 威（回 20% 威伤），受伤回 50% 威伤；恐惧（免疫降敌回复）；非化境删最近 3 PP 回其他 1 PP。miss 仍触发非化境吸 PP。',
        '救命毫毛': '删全 1 回其他及空 PP 技；召化境 5 回合（失败反转敌后手回血）；1 回合内致死锁 1 血回至 50% 并反打敌场下最高血。miss 仍生效且 PP 免删不可回。',
        '火眼金睛': '烧伤对手，免疫时若物防可降则 100 固伤降 2 物防，否则 200 固伤删全 2 PP。必中。',
    }

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n > 0 and remaining_sustain(mem.get('local', {}), 'qishi_red', game.turn) > 0:
            ac = getattr(game, '_active_cast', None)
            if ac is not None and ac.out.get('effective'):
                n = n * 70 // 100
        return n, cap

    def on_segment_rescue(self, game, side, defender, mem, saved):
        loc = mem.get('local', {})
        if loc.get('jiuming_until_turn', -1) >= game.turn:
            front = game.battle.teams[side].front
            front.hp = 1
            loc['jiuming_rescued'] = True
            saved.append('救命毫毛')
            return True
        return False

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.get('local', {})
        if loc.pop('jiuming_rescued', False):
            front = game.battle.teams[side].front
            if front.hp > 0:
                game.heal(side, front.maximum * 50 // 100)
            foe_side = 1 - side
            foe_bench = [
                (idx, m) for idx, m in enumerate(game.battle.teams[foe_side].members)
                if idx != game.battle.teams[foe_side].active and m.hp > 0
            ]
            if foe_bench:
                _, tgt = max(foe_bench, key=lambda item: (item[1].hp, -item[0]))
                dmg = result.get('output', 0) * 30 // 100
                if dmg > 0:
                    tgt.lose(dmg)

    def on_cast_before_script(self, cast, hit):
        if not cast.follow:
            cast.l.pop('jiuming_until_turn', None)

    def on_cast_miss(self, cast):
        if cast.key == 2136 and cast.g.common_field() != '化境':
            prev = cast.r.get('previous_cast')
            if prev is not None:
                cast.delete(3, [prev])
            cast.restore(1, exclude=cast.k)

    def on_before_power_hit(self, cast):
        if cast.i != cast.j and remaining_sustain(cast.l, 'qishi_crit', cast.turn) > 0:
            if set(cast.v.types) & {'翼', '萌', '毒', '虫'}:
                cast.out['force_crit'] = True

    def on_cast_after(self, cast):
        if cast.l.pop('qishi_after', False) and cast.output > 0:
            item_cnt = cast.l.pop('qishi_reset_items', 0)
            cast.heal(cast.output * 50 // 100 + 30 * item_cnt)
        if cast.l.pop('fatian_after', False) and cast.output > 0:
            pct = 20 if cast.l.pop('fatian_unhurt', False) else 50
            cast.heal(cast.output * pct // 100)

    def on_check_certain(self, cast, certain):
        if cast.key == 2136 and cast.g.hurt[cast.i] == 0:
            return True
        return certain

    def skill_2134(self, c):
        if not c.follow:
            c.sustain('dapin', 5)
            c.l.pop('dapin_no_stage', None)
        pos_lv = sum(positive(c.u).values())
        c.heal(c.u.maximum * min(50, 25 + 4 * pos_lv) // 100)
        if not c.l.get('dapin_no_stage'):
            for st in ('攻击', '防御', '魔防', '速度'):
                cur = c.u.stages.get(st, 0)
                if cur < 0:
                    target = min(6, -cur * 2)
                    c.u.change(st, target - cur)
                elif cur == 0:
                    target = 2 if st == '攻击' else 1
                    c.u.change(st, target - cur)

    def skill_2135(self, c):
        if not c.follow:
            had_any = any(v != 0 for v in c.v.stages.values())
            item_cnt = sum(1 for v in c.v.stages.values() if v != 0)
            reset_all(c.v, force=False)
            c.l['qishi_reset_items'] = item_cnt
            c.l['qishi_after'] = True
            if remaining_sustain(c.l, 'dapin', c.turn) > 0:
                c.l['dapin_in_cast'] = True
                restart_follow(c.l, c.k, 2)
            else:
                c.l['dapin_in_cast'] = False
                c.power += 30
                if item_cnt > 0:
                    c.power += 10 * item_cnt
                c.sustain('later', 1)
                if not had_any:
                    cleanse(c.u)
                    for st in ('攻击', '防御', '魔攻', '魔防', '速度', '命中', '闪避'):
                        c.a.lock_stage(st, duration=3, source='qishi')
                c.sustain('qishi_red', 3)
                c.sustain('qishi_crit', 3)
        if c.l.get('dapin_in_cast'):
            own_abs = sum(abs(v) for v in c.u.stages.values())
            dmg = min(c.u.maximum * 40 // 100, c.p.attack * 20 // 100 + 40 * own_abs)
            if dmg > 0:
                c.strike(dmg)
            if not c.follow:
                reset_all(c.u, force=True)
                c.l['dapin_no_stage'] = True
                for idx, s in enumerate(c.p.skills):
                    if s.sid == 2134 and c.own[idx] <= 2:
                        c.restore(1, slots=[idx])

    def skill_2136(self, c):
        evaded_fear = (
            c.r.get('dodge', -1) >= c.turn
            or c.r.get('dodge_foe_slots', {}).get(str(c.k), -1) >= c.turn
            or (not c.first and (c.r.get('later', -1) >= c.turn or c.r.get('legacy_later', -1) >= c.turn))
            or c.r.get('element_dodge', {}).get(c.s.element, -1) >= c.turn
        )
        if not evaded_fear and c.status('恐惧') == '免疫':
            c.v.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 30, 2)
        unhurt = c.g.hurt[c.i] == 0
        c.l['fatian_unhurt'] = unhurt
        if unhurt:
            c.power += 30
        c.l['fatian_after'] = True
        if c.g.common_field() != '化境':
            prev = c.r.get('previous_cast')
            if prev is not None:
                c.delete(3, [prev])
            c.restore(1, exclude=c.k)

    def skill_2137(self, c):
        c.delete(1)
        for idx, s in enumerate(c.p.skills):
            if idx != c.k and s.sid != 2136:
                add = 2 if c.own[idx] <= 0 else 1
                c.restore(add, slots=[idx])
        if not c.field('化境', 5, True):
            c.r['reverse'] = max(c.r.get('reverse', -1), c.turn)
        c.l['jiuming_until_turn'] = c.turn + 1
