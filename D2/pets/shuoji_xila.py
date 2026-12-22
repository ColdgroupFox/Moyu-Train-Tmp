"""烁戟锡拉 (pet_id=3420) — 水，单血脉：溺海秘法 (134)。"""
from fractions import Fraction
from extensions214 import clear_board
from pets.base import PetPlugin, positive, reset
from rules28 import WEATHER, ENV


class ShuojiXilaPlugin(PetPlugin):
    name = '烁戟锡拉'
    crest = ('水', '锡拉', '溺海秘法')
    default_skills = (3931, 3933, 3932, 3934)
    skill_pool = (3931, 3933, 3932, 3934, 3323, 2680)
    self_target_skills = frozenset({3931})
    protected_skills = frozenset({3931, 3934})
    repeat_skills = {3932: 3}

    skill_tips = {
        '泓澄映宇': '净化异常回血（PP=1 回蜃影 2 PP，PP=0 置 1 最多 3 次），6 回合免控：赋正速敌浮映、克制降敌回血 100、敌草电及沉没法阵主属性威力变抵抗；PP=3 被动免恐混咒。',
        '湛蓝禁制': '首登首次回泓澄 1 PP 并全队回 150；净化异常全队回血并记录敌技；4 回合免睡冰烧寄毒，先手按同技/同类型锁无天气或降双攻删 PP。必中。',
        '摇舸逐波': '命中连发 4 回合且后续必中：首回合按速差增威、清场地、净负升魔攻双速、删全 1；后续回合按敌正面定威，无正速视神水且魔防-1。',
        '蜃影伏礁': '魔攻<1 置 1 并按 PP 增威；无天气回其他 1 PP；恐惧成功追 999 固伤，失败诅咒且先手挂沉没法阵删 PP 必闪、后手自损强删本技 1 PP 下次先手+2。必中。',
        '冰灵柩': '先手本次攻击属性转敌主属性，镜像敌后手回血并波及敌场下血量最高单只 50% 所受伤害；后手+1 魔攻删敌本回合 2 PP；克制/抵抗后+1 魔攻。miss 无效。',
    }

    def is_immune(self, game, side, pet, mem, status):
        if status in ('恐惧', '混乱', '诅咒'):
            hc_slot = next((idx for idx, s in enumerate(pet.skills) if s.sid == 3931), None)
            if hc_slot is not None and game.pp[side][game.battle.teams[side].active][hc_slot] == 3:
                return True
        return False

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem.get('local', {})
        if loc.get('hongcheng_active', -1) >= game.turn:
            opp = 1 - side
            foe_front = game.battle.teams[opp].front
            if foe_front.hp > 0 and foe_front.stages.get('速度', 0) > 0:
                game.info(opp)[1]['local']['fuying_mark'] = True

    def on_defend_scale(self, cast):
        if cast.q.awake and Fraction(cast.out.get('relation', '1')) >= 1:
            foe_spd = max(0, cast.u.stages.get('速度', 0))
            foe_atk = max(0, cast.u.stages.get('攻击', 0)) + max(0, cast.u.stages.get('魔攻', 0))
            red = min(50, 20 + 20 * foe_spd + 5 * foe_atk)
            cast.scale = max(0, cast.scale * (100 - red) // 100)

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if defender.awake:
            opp = 1 - side
            foe_front = game.battle.teams[opp].front
            foe_loc = game.info(opp)[1]['local']
            red = min(80, 40 + 20 * max(0, foe_front.stages.get('速度', 0)))
            if fixed > 0:
                fixed = max(0, fixed - red)
            if main > 0 and foe_loc.get('sinking_array'):
                main = max(0, main - red)
        return main, fixed, cap

    def on_defend_params(self, cast):
        if cast.r.get('hongcheng_active', -1) >= cast.turn:
            el = cast.s.element
            if el in ('草', '电'):
                return {'force_resist': True}
            if cast.l.get('sinking_array') and cast.p.types and el == cast.p.types[0] and el != '水' and not el.startswith('神'):
                return {'force_resist': True}
        return {}

    def on_attack_params(self, cast):
        params = {}
        if cast.l.pop('_xila_slot0_eff', False):
            params['cancel_resist'] = True
        if cast.key == 3932 and cast.follow and cast.v.stages.get('速度', 0) <= 0:
            params['skill_element'] = '神水'
            params['def_stage_override'] = -1
        elif cast.key == 2680 and cast.first and cast.v.types:
            params['skill_element'] = cast.v.types[0]
        return params

    def on_check_certain(self, cast, certain):
        if cast.key == 3932 and cast.follow:
            return True
        return certain

    def on_heal_mods(self, game, owner_side, target_side, pet, mem):
        if owner_side != target_side and mem.get('local', {}).get('hongcheng_heal_red'):
            mem['local']['hongcheng_heal_red'] = False
            return -100, 100
        return 0, 100

    def on_heal_after(self, game, owner_side, target_side, pet, mem, gain, source):
        if (
            target_side != owner_side
            and gain > 0
            and game.battle.teams[owner_side].front.hp > 0
            and mem.get('local', {}).get('bingling_mirror_turn') == game.turn
            and getattr(game, 'first', None) == owner_side
        ):
            game.heal(owner_side, gain, '跟随回血')

    def on_order(self, game, side, first, subject, pet, mem):
        loc = mem.get('local', {})
        if (
            first == side
            and loc.get('zhanlan_watch', -1) >= game.turn
            and loc.get('zhanlan_rec') is not None
            and game.selected[1 - side] == loc.get('zhanlan_rec')
        ):
            loc['zhanlan_half_pp_turn'] = game.turn

    def foe_pp_restore_half(self, game, target_side, owner_side, owner_pet, owner_mem):
        if owner_mem.get('local', {}).get('zhanlan_half_pp_turn') != game.turn:
            return False
        if getattr(game, 'first', None) != owner_side:
            return False
        ac = getattr(game, '_active_cast', None)
        return ac is None or ac.i == target_side

    def on_cast_before_script(self, cast, hit):
        if cast.p.awake and cast.s.category != '变化' and not cast.follow:
            if cast.r.get('fuying_mark') and cast.v.hp > 0:
                from segments import segment
                segment(cast.g, cast.j, min(150, cast.v.shield + 50), source=cast.i, skill_element=cast.s.element, enemy_skill=True)
                cast.d.bench_damage(50, lethal=False)
            if cast.p.skills:
                from affinity import calculate as calc_aff
                slot0_el = cast.p.skills[0].element
                if any(calc_aff(slot0_el, (t,)).multiplier > 1 for t in cast.v.types):
                    cast.delete(1)
                    cast.l['_xila_slot0_eff'] = True
                    cast.l['_xila_slot0_eff_after'] = True

    def on_foe_active_cast(self, cast, hit, owner_side):
        pet, mem = cast.g.info(owner_side)
        loc = mem['local']
        if loc.get('zhanlan_watch', -1) >= cast.turn and cast.i != owner_side and not cast.first:
            rec = loc.get('zhanlan_rec')
            if rec is not None and cast.g.selected[cast.i] == rec:
                clear_board(cast.g, '无条件')
                cast.field('锁定', 1)
                loc['zhanlan_half_pp_turn'] = cast.turn
            rec_cat = loc.get('zhanlan_rec_cat')
            if rec_cat and (cast.s.category == '变化') == (rec_cat == '变化'):
                for k in ('攻击', '魔攻'):
                    if cast.u.stages.get(k, 0) > -2:
                        cast.u.change(k, -1, force=True)
                if rec is not None:
                    cast.g.change_pp(cast.i, -1, slots=[rec])
        if loc.get('bingling_mirror_turn') == cast.turn and cast.i != owner_side and cast.output > 0:
            foe_bench = cast.a.bench()
            if foe_bench:
                tgt = max(foe_bench, key=lambda idx: (cast.a.members[idx].hp, -idx))
                cast.a.bench_damage(cast.output * 50 // 100, lethal=False, targets=[tgt])

    def on_skill(self, c, sid):
        if sid == 3931:
            if '睡眠' in c.u.ticks:
                c.u.deep_sleep = False
            c.u.ticks.clear()
            cur_pp = c.own[c.k]
            c.heal(c.u.maximum * (30 + 15 * cur_pp) // 100)
            if cur_pp == 1:
                sy_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 3934), None)
                if sy_slot is not None:
                    c.g.change_pp(c.i, 2, slots=[sy_slot], allow_protected=True)
            elif cur_pp == 0:
                streak = c.l.get('hc_zero_streak', 0) + 1 if c.l.get('previous_cast') == c.k else 1
                c.l['hc_zero_streak'] = streak
                if streak < 3:
                    c.g.change_pp(c.i, 1, slots=[c.k], allow_protected=True)
            c.extend_sustain('immune', 6)
            c.sustain('hongcheng_active', 6)
        elif sid == 3933:
            if not c.l.get('zhanlan_first_used'):
                c.l['zhanlan_first_used'] = True
                hc_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 3931), None)
                if hc_slot is not None:
                    c.g.change_pp(c.i, 1, slots=[hc_slot], allow_protected=True)
                for m in c.a.members:
                    if m.hp > 0:
                        m.heal(150)
            if '睡眠' in c.u.ticks:
                c.u.deep_sleep = False
            c.u.ticks.clear()
            heal_amt = min(300, c.u.maximum * 20 // 100 + 50 * sum(positive(c.u).values()))
            for m in c.a.members:
                if m.hp > 0:
                    m.heal(heal_amt)
            foe_sel = c.g.selected[c.j]
            c.l['zhanlan_rec'] = foe_sel
            c.l['zhanlan_rec_cat'] = c.q.skills[foe_sel].category if foe_sel is not None else ''
            pt = c.l.setdefault('partial', {})
            for st in ('睡眠', '冰冻', '烧伤', '寄生', '中毒'):
                pt[st] = max(pt.get(st, -1), c.turn + 3)
            c.sustain('zhanlan_watch', 4)
        elif sid == 3932:
            if not c.follow:
                import rules215 as fx
                if c.u.stages.get('速度', 0) > 0 and c.v.stages.get('速度', 0) > 0:
                    c.power += 50
                if fx.speed(c.u, c.p) > fx.speed(c.v, c.q):
                    c.power += 50
                if c.g.common_field():
                    clear_board(c.g, '同类非锁定')
                neg_non_ma = sum(1 for k, v in c.u.stages.items() if v < 0 and k != '魔攻')
                for k, v in list(c.u.stages.items()):
                    if v < 0:
                        c.u.change(k, mode='reset', force=True)
                ma_gain = min(3 - max(0, c.u.stages.get('魔攻', 0)), 1 + neg_non_ma)
                if ma_gain > 0:
                    c.u.change('魔攻', ma_gain)
                if c.u.stages.get('速度', 0) < 1:
                    c.u.change('速度', 1)
                if c.v.stages.get('速度', 0) < 1:
                    c.v.change('速度', 1)
                c.delete(1)
                cur_sum = sum(c.own)
                if c.l.get('previous_cast') == c.k:
                    c.heal(min(200, 50 * sum(positive(c.u).values())))
                    if c.l.get('yg_prev_pp_sum', cur_sum) - cur_sum >= 4:
                        if c.last is not None:
                            c.delete(2, slots=[c.last])
                        c.restore(2, slots=[c.k])
                c.l['yg_prev_pp_sum'] = cur_sum
            else:
                c.power = min(100, 50 + 25 * len(positive(c.v)))
        elif sid == 3934:
            c.m.pop('shenying_prio_bonus', None)
            if c.u.stages.get('魔攻', 0) < 1:
                c.u.change('魔攻', 1 - c.u.stages.get('魔攻', 0), force=True)
            c.power += 30 * c.own[c.k]
            if not c.g.fields.weather.active:
                c.g.change_pp(c.i, 1, exclude=c.k, allow_protected=True)
            res = c.g.apply_status(c.j, '恐惧', source=c.i)
            c.log('恐惧', result=res)
            if res in ('已记录', '已刷新'):
                if c.v.hp > 0:
                    c.strike(999)
            else:
                c.status('诅咒')
                if c.first:
                    c.r['sinking_array'] = True
                    c.power += min(100, 25 * sum(positive(c.u).values()))
                    if c.g.selected[c.j] is not None:
                        c.delete(3, slots=[c.g.selected[c.j]])
                    c.l['later'] = max(c.turn, c.l.get('later', -1))
                else:
                    loss = max(100, c.u.hp * 25 // 100)
                    c.u.lose(min(c.u.hp, loss))
                    c.g.change_pp(c.i, -1, slots=[c.k], allow_protected=True)
                    c.m['shenying_prio_bonus'] = c.m.get('shenying_prio_bonus', 0) + 2
        elif sid == 2680:
            if c.first:
                c.l['bingling_mirror_turn'] = c.turn
        else:
            super().on_skill(c, sid)

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid == 3934:
            return mem.get('shenying_prio_bonus', 0)
        return 0

    def on_cast_after(self, c):
        if c.l.get('hongcheng_active', -1) >= c.turn and c.out.get('effective') and c.output > 0:
            c.l['hongcheng_heal_red'] = True
        if c.l.pop('_xila_slot0_eff_after', False) and not c.out.get('effective') and c.output > 0 and c.v.hp > 0:
            c.strike(min(200, c.output * 30 // 100))
        if c.key == 3934:
            for k in list(positive(c.u)):
                c.u.change(k, -1, force=False)
            if c.i != c.j:
                if c.v.hp * 2 < c.v.maximum:
                    c.g.change_pp(c.i, 1, slots=[c.k], allow_protected=True)
                if c.v.hp <= 0:
                    c.g.change_pp(c.i, 1, slots=[c.k], allow_protected=True)
        elif c.key == 2680 and c.output > 0:
            if c.out.get('effective') and c.u.stages.get('魔攻', 0) < 3:
                c.u.change('魔攻', 1)
            if not c.first:
                if c.u.stages.get('魔攻', 0) < 3:
                    c.u.change('魔攻', 1)
                if c.g.selected[c.j] is not None:
                    c.delete(2, slots=[c.g.selected[c.j]])

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        badges = []
        loc = game.memory[foe_side][foe_slot].get('local', {})
        if loc.get('fuying_mark'):
            badges.append('浮映')
        if loc.get('sinking_array'):
            badges.append('沉没法阵')
        return badges
