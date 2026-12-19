"""泽米娅（pid=2644）宠物插件（萌系，无血脉）。"""
from pets.base import PetPlugin, cleanse

ZEMIYA_SKILL_META = {
    13: {'skill_id': 13, 'skill': '撒娇', 'pp_max': 20, 'priority': 8, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '普通系变化', 'hit_hints': '非必中'},
    2153: {'skill_id': 2153, 'skill': '地心引力', 'pp_max': 8, 'priority': 8, 'power': 100, 'damage_type': 2, 'attack_type': 2, 'kind': '萌系魔法', 'hit_hints': '必中'},
    2157: {'skill_id': 2157, 'skill': '玉兔伴身', 'pp_max': 8, 'priority': 8, 'power': 100, 'damage_type': 2, 'attack_type': 2, 'kind': '萌系魔法', 'hit_hints': '非必中·有未命中说明'},
}


class ZemiyaPlugin(PetPlugin):
    name = '泽米娅'
    talent_override = ('无血脉', 0)
    default_skills = (2153, 2157, 399, 13)
    skill_pool = (2153, 2157, 399, 13)
    extra_skill_meta = ZEMIYA_SKILL_META
    repeat_skills = {2157: 2}
    crest = ('#f59ec4', '#8c325e', 'M24 6a12 12 0 1 1 0 24 12 12 0 1 1 0-24z')
    skill_tips = {
        '地心引力': '伤前按负面项数造固伤并回 80% 血、净化；先手降敌非负强化 1 级，后手召梦境 5 回合降自身物攻速度；失败删全 1 回他 1 PP。必中。',
        '玉兔伴身': '连发 3 回合：首回合迷惑（被免降双防），次回合复制敌正负种类的负面各 1 级，末回合必暴且<=50% 血获等额护盾。miss 仍触发。',
        '知己知彼': '复用公共实现。',
        '撒娇': '基础变化技能（降敌物攻，详见审阅说明）。',
    }

    def on_cast_miss(self, c):
        if c.key == 2157:
            self._yutu_effects(c)

    def _yutu_effects(self, c):
        if c.i == c.j:
            return
        if not c.follow:
            if c.status('迷惑') == '免疫':
                c.v.change('防御', -1)
                c.v.change('魔防', -1)
        elif c.k in c.l.get('follow', ()):
            for k, v in list(c.v.stages.items()):
                if v != 0:
                    c.u.change(k, -1)
        else:
            c.out['force_crit'] = True
            if c.u.hp * 2 <= c.u.maximum:
                c.u.shield = c.u.hp

    def on_skill(self, c, sid):
        if sid == 2153:
            neg_cnt = sum(1 for v in c.u.stages.values() if v < 0) + len(c.u.ticks)
            dmg = 100 + 50 * neg_cnt
            if c.i != c.j:
                c.strike(dmg)
            c.heal(dmg * 80 // 100)
            cleanse(c.u)
            failed = False
            if c.first:
                if c.i != c.j:
                    changed = 0
                    for k in ('攻击', '防御', '魔攻', '魔防', '速度', '命中', '闪避'):
                        if c.v.stages.get(k, 0) >= 0:
                            row = c.v.change(k, -1, force=False)
                            if row['new'] < row['old']:
                                changed += 1
                    failed = (changed == 0)
            else:
                ok = c.field('梦境', 5)
                c.u.change('攻击', -1)
                c.u.change('速度', -1)
                failed = not ok
            if failed and c.i != c.j:
                c.delete(1)
                c.restore(1, exclude=c.k)
        elif sid == 2157:
            self._yutu_effects(c)
        elif sid == 13:
            if c.i != c.j:
                c.v.change('攻击', -2)
        else:
            super().on_skill(c, sid)
