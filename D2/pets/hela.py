"""赫拉（pid=2445）宠物插件（草系，无血脉）。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, reset

GRASS_RESIST = frozenset({'火', '草', '毒', '翼', '虫', '龙', '机械', '神火', '神草'})

HELA_SKILL_META = {
    1818: {'skill_id': 1818, 'skill': '花苞屏障', 'pp_max': 4, 'priority': 11, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '草系变化', 'hit_hints': '必中'},
    1819: {'skill_id': 1819, 'skill': '缠绕之根', 'pp_max': 10, 'priority': 10, 'power': 110, 'damage_type': 1, 'attack_type': 2, 'kind': '草系物理', 'hit_hints': '非必中·有未命中说明'},
    1820: {'skill_id': 1820, 'skill': '藤蔓瞬击', 'pp_max': 15, 'priority': 11, 'power': 120, 'damage_type': 1, 'attack_type': 2, 'kind': '草系物理', 'hit_hints': '非必中·有未命中说明'},
}


class HelaPlugin(PetPlugin):
    name = '赫拉'
    talent_override = ('无血脉', 0)
    default_skills = (1710, 1818, 1819, 1820)
    skill_pool = (1710, 1818, 1819, 1820)
    extra_skill_meta = HELA_SKILL_META
    self_target_skills = frozenset({1710, 1818})
    repeat_skills = {1818: 2, 1819: 1}
    crest = ('#60c45c', '#205e28', 'M24 6l10 12-10 24L14 18z')
    skill_tips = {
        '春暖花开': '复用公共实现。',
        '花苞屏障': '连发 3 回合：首回合 100 护盾（不叠加）、+2 物防、+1 魔防；3 回合受威力技反伤 80 固伤。',
        '缠绕之根': '命中连发 2 回合：首回合挂缠绕 3 回合、+1 物攻并恐惧（被免穿透锁强重置正强）；次回合敌<30% 血取消威力造 9999 固伤回首格 2 PP，否则追 100 固伤。',
        '藤蔓瞬击': '非强制 -1 物防、回他技 1 PP、按低血队友增威 30；敌带缠绕必暴回本技 1 PP，抗草必中。',
    }

    def on_exit(self, game, side, exiting_slot, pet, mem):
        foe_mem = game.info(1 - side)[1]
        foe_mem.get('local', {}).pop('chanrao_owner', None)
        foe_mem.get('local', {}).pop('chanrao_until', None)

    def on_power_hit_reflect(self, cast, n, result):
        if cast.i != cast.j and result.get('power_output', 0) > 0 and remaining_sustain(cast.r, 'huabao', cast.turn) > 0:
            if cast.u.hp > 0:
                from segments import segment
                segment(cast.g, cast.i, 80, source=cast.j, skill_element='草', enemy_skill=False)

    def on_check_certain(self, cast, certain):
        if cast.key == 1820 and cast.r.get('chanrao_until', -1) >= cast.turn:
            if any(t in GRASS_RESIST for t in cast.v.types):
                return True
        return certain

    def on_skill(self, c, sid):
        if sid == 1818:
            c.sustain('huabao', 3)
            if not c.follow:
                c.u.shield = 100
                c.u.change('防御', 2)
                c.u.change('魔防', 1)
        elif sid == 1819:
            if c.i != c.j:
                if not c.follow:
                    c.r['chanrao_until'] = c.turn + 2
                    c.r['chanrao_owner'] = (c.i, c.a.active)
                    c.u.change('攻击', 1)
                    if c.status('恐惧') == '免疫':
                        reset(c.v, force=True, bypass_lock=True)
                else:
                    if c.v.hp * 100 < c.v.maximum * 30:
                        c.power = 0
                        c.strike(9999)
                        c.restore(2, slots=[0])
                    else:
                        c.strike(100)
        elif sid == 1820:
            if c.i != c.j:
                c.v.change('防御', -1, force=False)
                c.restore(1, exclude=c.k)
                low_allies = sum(
                    1 for idx, m in enumerate(c.a.members)
                    if idx != c.a.active and m.hp > 0 and m.hp * 2 < m.maximum
                )
                c.power += 30 * low_allies
                if c.r.get('chanrao_until', -1) >= c.turn:
                    c.out['force_crit'] = True
                    c.restore(1, slots=[c.k])
        else:
            super().on_skill(c, sid)
