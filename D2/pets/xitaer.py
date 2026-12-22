"""西塔尔 (pet_id=2956) — 土，单血脉：自然元素 (32)。"""
from affinity import calculate as calc_aff
from pets.base import PetPlugin, positive, cleanse, reset


class XitaerPlugin(PetPlugin):
    name = '西塔尔'
    crest = ('土', '自然元素', '印记')
    default_skills = (2668, 2669, 2670, 2671)
    skill_pool = default_skills + (1742, 1326)
    self_target_skills = frozenset({2668})
    protected_skills = frozenset({2668})

    skill_tips = {
        '风烟尘晚': '净化并按双方技能不同属性总数与土系印记数回血（上限 1000）；8 回合免控免负并按首回合土印记与防控期间已用属性数减伤（上限 50%）。PP 免疫删除且不可回复。',
        '雾镜白涛': '降敌 30% 回血 3 回合，全体存活回血（上限 160）；无天气环境诅咒（免疫必暴）。必中。',
        '萤光业焰': '闪避后手技能，删敌本回合技能 2 PP 并威力后追 20% 敌已损固伤（上限 100）。必中。',
        '寒云青凝': '威力前+1 双防（上限 3）并对敌全体追（30+30*己正面等级，上限 200）固伤；任意天气环境增威（上限 50）。必中。',
    }

    def on_attack_params(self, cast):
        if cast.p.awake:
            return {'neutral_attack': True}
        return {}

    def on_attack_scale(self, cast):
        if cast.p.awake and cast.s.category != '变化' and cast.l.get('xitaer_diff_elem_turn') == cast.turn:
            if calc_aff(cast.s.element, cast.v.types).multiplier > 1:
                cast.scale *= 2

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if loc.get('fengyan_active', -1) >= game.turn:
            soil_init = loc.get('fengyan_soil_init', 0)
            used_cnt = len(loc.get('fengyan_used_elems', ()))
            red = min(50, 20 + 5 * soil_init + 10 * used_cnt)
            n = max(0, n * (100 - red) // 100)
        return n, cap

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.l.get('fengyan_active', -1) >= cast.turn:
            used = cast.l.setdefault('fengyan_used_elems', [])
            if cast.s.element not in used:
                used.append(cast.s.element)
        if not cast.p.awake or cast.follow:
            return
        if not hit and cast.s.targets_enemy:
            return
        cur_el = cast.s.element
        prev_el = cast.l.get('elem_mark_type')
        prev_cnt = cast.l.get('elem_mark_cnt', 0)
        if prev_el == cur_el or prev_el is None:
            cast.l['elem_mark_type'] = cur_el
            cast.l['elem_mark_cnt'] = prev_cnt + 1
            return
        cast.l['xitaer_diff_elem_turn'] = cast.turn
        cast.heal(min(200, (cast.u.maximum - cast.u.hp) * 15 * prev_cnt // 100))
        pair = (prev_el, cur_el)
        if prev_el == '土' and cur_el in ('水', '火', '冰'):
            slots = [idx for idx, s in enumerate(cast.p.skills) if s.element != '土']
            if slots:
                cast.restore(prev_cnt, slots=slots)
        elif prev_el in ('水', '火', '冰') and cur_el == '土':
            cast.u.shield = min(cast.u.maximum // 2, 150 * prev_cnt)
        elif pair in (('水', '火'), ('火', '水')) and cast.s.category != '变化':
            cast.power += min(100, 20 * prev_cnt)
            cast.u.change('魔攻' if cast.s.magic else '攻击', 1)
        elif pair in (('火', '冰'), ('冰', '火')):
            reset(cast.v, force=True)
            if cast.s.category != '变化':
                cast.l['xitaer_fire_ice_heal'] = prev_cnt
        elif pair in (('冰', '水'), ('水', '冰')):
            res = cast.g.apply_status(cast.j, '冰冻', source=cast.i)
            cast.log('冰冻', result=res)
            if cast.last is not None:
                cast.delete(1 + prev_cnt, slots=[cast.last])
            if res == '免疫':
                cast.delete(1)
        cast.l['elem_mark_type'] = cur_el
        cast.l['elem_mark_cnt'] = 1

    def on_attack_power(self, cast, hit_power):
        cnt = cast.l.pop('xitaer_fire_ice_heal', 0)
        if cnt > 0 and cast.u.hp > 0:
            cast.heal(hit_power * 30 * cnt // 100)
        return hit_power

    def on_skill(self, c, sid):
        if sid == 2668:
            cleanse(c.u)
            opp = 1 - c.i
            elems = {s.element for s in c.p.skills} | {s.element for s in c.g.info(opp)[0].skills}
            soil_cnt = c.l.get('elem_mark_cnt', 0) if c.l.get('elem_mark_type') == '土' else 0
            c.heal(min(1000, 100 * len(elems) + 50 * soil_cnt))
            c.extend_sustain('immune', 8)
            c.sustain('negative', 8)
            c.u.immune_down = True
            c.sustain('fengyan_active', 8)
            c.l['fengyan_soil_init'] = soil_cnt
            used = c.l.setdefault('fengyan_used_elems', [])
            if c.s.element not in used:
                used.append(c.s.element)
        elif sid == 2669:
            c.v.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 30, 3)
            amt = min(160, 60 + (c.u.maximum - c.u.hp) * 25 // 100)
            for m in c.a.members:
                if m.hp > 0:
                    m.heal(amt)
            if not c.g.common_field():
                res = c.g.apply_status(c.j, '诅咒', source=c.i)
                c.log('诅咒', result=res)
                if res == '免疫':
                    c.out['force_crit'] = True
        elif sid == 2670:
            c.l['later'] = max(c.turn, c.l.get('later', -1))
            if c.g.selected[c.j] is not None:
                c.delete(2, slots=[c.g.selected[c.j]])
        elif sid == 2671:
            for st in ('防御', '魔防'):
                if c.u.stages.get(st, 0) < 3:
                    c.u.change(st, 1)
            pos_sum = sum(positive(c.u).values())
            dmg = min(200, 30 + 30 * pos_sum)
            if c.v.hp > 0:
                c.strike(dmg)
            c.splash(dmg)
            if c.g.common_field():
                c.power += min(50, 25 * pos_sum)
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 2670 and c.v.hp > 0:
            c.strike(min(100, (c.v.maximum - c.v.hp) * 20 // 100))

    def status_badges(self, game, side, slot, mem):
        loc = mem.get('local', {})
        el = loc.get('elem_mark_type')
        cnt = loc.get('elem_mark_cnt', 0)
        return [f'属性印记 {el}×{cnt}'] if el and cnt > 0 else []
