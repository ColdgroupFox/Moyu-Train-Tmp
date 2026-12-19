"""枫雪傲霜（pid=3074）宠物插件（冰系，无血脉）。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, reset

FENGXUE_SKILL_META = {
    1423: {'skill_id': 1423, 'skill': '极寒冰棺', 'pp_max': 25, 'priority': 9, 'power': 100, 'damage_type': 2, 'attack_type': 2, 'kind': '冰系魔法', 'hit_hints': '必中'},
    2988: {'skill_id': 2988, 'skill': '枫雪之花', 'pp_max': 8, 'priority': 13, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '冰系变化', 'hit_hints': '必中'},
    2989: {'skill_id': 2989, 'skill': '孤霜耀光', 'pp_max': 10, 'priority': 10, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '冰系变化', 'hit_hints': '必中'},
    2992: {'skill_id': 2992, 'skill': '极寒风暴', 'pp_max': 10, 'priority': 9, 'power': 120, 'damage_type': 2, 'attack_type': 1, 'kind': '冰系魔法', 'hit_hints': '非必中·有未命中说明'},
}


class FengxueAoshuangPlugin(PetPlugin):
    name = '枫雪傲霜'
    talent_override = ('无血脉', 0)
    default_skills = (2988, 2989, 2992, 1423)
    skill_pool = (2988, 2989, 2992, 1423)
    extra_skill_meta = FENGXUE_SKILL_META
    self_target_skills = frozenset({2988})
    crest = ('#7dd6f7', '#21678f', 'M24 4l14 10-5 24H15L10 14z')
    skill_tips = {
        '极寒冰棺': '敌已冰冻或<200 血取消威力改 999 固伤；否则按概率冰冻。必中。',
        '枫雪之花': '净化回 50% 血、免异免负召冰雹 5 回合，回合内受威力伤赋枫霜之印、敌用变化耗印扣 50、末回合结算 25*层数。',
        '孤霜耀光': '冰冻（被免闪后手非必中并删最近技 3 PP）；回 20% 血降双攻，低于 50% 强制重置敌正强额外降双攻；先后手追加固伤。',
        '极寒风暴': '伤前 +1 魔攻（上限 3）；波及 30%（上限 100）/非冰雹 50%（上限 150）；有印删全 1 减疗 80%，无印回他 1 敌下回合先手-1。',
    }

    def on_defend_dodge(self, cast):
        if cast.r.get('gushuang_dodge_turn') == cast.turn and not cast.first and not cast.s.sure and cast.i != cast.j:
            return '闪避后手'
        return ''

    def on_power_hit_reflect(self, cast, n, result):
        if cast.i != cast.j and result.get('power_output', 0) > 0 and remaining_sustain(cast.r, 'fengxue_hua', cast.turn) > 0:
            if cast.r.get('fengxue_mark_turn') != cast.turn:
                cast.r['fengxue_mark_turn'] = cast.turn
                cast.l['fengshuang'] = cast.l.get('fengshuang', 0) + 1

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'fengxue_hua':
            foe_side = 1 - side
            foe_mem = game.info(foe_side)[1]
            layers = foe_mem.get('local', {}).pop('fengshuang', 0)
            if layers > 0:
                from segments import segment
                segment(game, foe_side, 25 * layers, source=side, skill_element='冰', enemy_skill=True)

    def on_foe_active_cast(self, cast, hit, owner_side):
        owner_mem = cast.g.info(owner_side)[1]
        if remaining_sustain(owner_mem.get('local', {}), 'fengxue_hua', cast.turn) > 0 and cast.s.category == '变化':
            layers = cast.l.get('fengshuang', 0)
            if layers > 0:
                cast.l['fengshuang'] = layers - 1
                from segments import segment
                segment(cast.g, cast.i, 50, source=owner_side, skill_element='冰', enemy_skill=True)

    def on_cast_after(self, c):
        if c.key == 2992 and c.i != c.j and c.output > 0:
            is_hail = (c.g.fields.weather.active == '冰雹')
            amt = min(100, c.output * 30 // 100) if is_hail else min(150, c.output * 50 // 100)
            if amt > 0:
                c.splash(amt)

    def on_skill(self, c, sid):
        if sid == 1423:
            if c.i != c.j:
                if '冰冻' in c.v.ticks or c.v.hp < 200:
                    c.power = 0
                    c.strike(999)
                else:
                    # 原文仅写“一定概率冰冻对手”，未公开具体百分比，按 30% 保守占位（已在审阅报告注明）
                    if c.g.rng.randint(1, 100) <= 30:
                        c.status('冰冻')
        elif sid == 2988:
            cleanse(c.u)
            c.heal(c.u.maximum * 50 // 100)
            c.extend_sustain('immune', 5)
            c.u.immune_down = True
            c.field('冰雹', 5, True)
            c.sustain('fengxue_hua', 5)
            if any(pt.name == '枫雪芙蕖' for pt in c.g.spec[c.i]):
                c.r['fengshuang'] = c.r.get('fengshuang', 0) + 1
        elif sid == 2989:
            if c.i != c.j and c.status('冰冻') == '免疫':
                c.l['gushuang_dodge_turn'] = c.turn
                if c.last is not None:
                    c.delete(3, slots=[c.last])
            c.heal(c.u.maximum * 20 // 100)
            if c.i != c.j:
                c.v.change('攻击', -1, force=False)
                c.v.change('魔攻', -1, force=False)
                if c.u.hp * 2 < c.u.maximum:
                    reset(c.v, force=True, bypass_lock=True)
                    c.v.change('攻击', -1, force=True)
                    c.v.change('魔攻', -1, force=True)
                if c.first:
                    non_ice = sum(1 for pt in c.g.spec[c.j] if '冰' not in pt.types)
                    c.strike(50 + 25 * non_ice)
                else:
                    non_ice_sk = sum(1 for s in c.q.skills if s.element != '冰')
                    c.strike(60 + 30 * non_ice_sk)
        elif sid == 2992:
            if c.u.stages.get('魔攻', 0) < 3:
                c.u.change('魔攻', 1)
            if c.i != c.j:
                if c.r.get('fengshuang', 0) > 0:
                    c.delete(1)
                    c.v.modify(f'{c.i}/{c.a.active}/2992', '比例减疗', '全部', 80, 1)
                else:
                    c.restore(1, exclude=c.k)
                    c.r['fengxue_prio_minus1_turn'] = c.turn + 1
        else:
            super().on_skill(c, sid)
