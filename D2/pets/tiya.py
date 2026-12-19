"""提亚（pid=2393）宠物插件（水系，无血脉）。"""
from pets.base import PetPlugin, cleanse, reset

TIYA_SKILL_META = {
    1743: {'skill_id': 1743, 'skill': '水月倒影', 'pp_max': 4, 'priority': 12, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '水系变化', 'hit_hints': '必中'},
    1744: {'skill_id': 1744, 'skill': '繁星之轮', 'pp_max': 12, 'priority': 11, 'power': 120, 'damage_type': 2, 'attack_type': 2, 'kind': '水系魔法', 'hit_hints': '非必中·有未命中说明'},
}


class TiyaPlugin(PetPlugin):
    name = '提亚'
    talent_override = ('无血脉', 0)
    default_skills = (1743, 1744, 1147, 1357)
    skill_pool = (1743, 1744, 1147, 1357)
    extra_skill_meta = TIYA_SKILL_META
    self_target_skills = frozenset({1743})
    crest = ('#5ec4e8', '#155a80', 'M24 6a14 14 0 1 0 0 28 10 10 0 1 1 0-28z')
    skill_tips = {
        '水月倒影': '净化自身，获 100% 最大精力护盾并重置敌正强（非强制）；4 回合免异免负且全队免驱逐（换下延续至战斗结束），4 回合后清除护盾。必中。',
        '繁星之轮': '威力前净化自身并虚弱敌（30%+5%*敌正面双攻等级，上限 60%）3 回合；有盾恐惧，无盾净化回 80% 已损精力与其他技能 1 PP。miss 仍触发净化。',
        '净化': '删全技 2 PP 并按实际删除量回血。miss 无效。',
        '恩怨': '先手按敌现血、后手按己已损追加固伤。miss 无效。',
    }

    def on_exit(self, game, side, exiting_slot, pet, mem):
        loc = mem.get('local', {})
        if loc.get('shuiyue_shield', -1) >= game.turn:
            team = game.battle.teams[side]
            team.expel_guard(True, duration=None, source=exiting_slot)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'shuiyue_shield':
            game.battle.teams[side].members[slot].shield = 0

    def on_cast_miss(self, c):
        if c.key == 1744:
            cleanse(c.u)

    def on_skill(self, c, sid):
        if sid == 1743:
            cleanse(c.u)
            c.u.give_shield(c.u.maximum)
            if c.i != c.j:
                reset(c.v, force=False)
            c.extend_sustain('immune', 4)
            c.u.immune_down = True
            c.sustain('shuiyue_shield', 4)
            c.a.expel_guard(True, duration=4, source=c.a.active)
        elif sid == 1744:
            cleanse(c.u)
            if c.i != c.j:
                foe_atk_pos = sum(
                    v for k, v in c.v.stages.items()
                    if k in ('攻击', '魔攻') and v > 0
                )
                pct = min(60, 30 + 5 * foe_atk_pos)
                c.r['power_weak'] = {'pct': pct, 'until': c.turn + 2, 'owner': (c.i, c.a.active)}
                if c.u.shield > 0:
                    c.status('恐惧')
                else:
                    cleanse(c.u)
                    c.heal((c.u.maximum - c.u.hp) * 80 // 100)
                    c.restore(1, exclude=c.k)
        else:
            super().on_skill(c, sid)
