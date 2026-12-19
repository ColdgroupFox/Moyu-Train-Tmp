"""清水女皇（pid=2577）宠物插件（水系，无血脉）。"""
from pets.base import PetPlugin, reset

QINGSHUI_SKILL_META = {
    316: {'skill_id': 316, 'skill': '泡沫力量', 'pp_max': 20, 'priority': 8, 'power': 65, 'damage_type': 2, 'attack_type': 1, 'kind': '水系魔法', 'hit_hints': '非必中'},
    537: {'skill_id': 537, 'skill': '清水魂伤', 'pp_max': 10, 'priority': 8, 'power': 100, 'damage_type': 2, 'attack_type': 1, 'kind': '水系魔法', 'hit_hints': '非必中'},
    # 已确认 2125 灵水甘露 为全必中连段
    2125: {'skill_id': 2125, 'skill': '灵水甘露', 'pp_max': 6, 'priority': 8, 'power': 100, 'damage_type': 2, 'attack_type': 2, 'kind': '水系魔法', 'hit_hints': '必中'},
    2126: {'skill_id': 2126, 'skill': '狂澜海啸', 'pp_max': 10, 'priority': 8, 'power': 120, 'damage_type': 2, 'attack_type': 2, 'kind': '水系魔法', 'hit_hints': '非必中·有未命中说明'},
}


class QingshuiNvhuangPlugin(PetPlugin):
    name = '清水女皇'
    talent_override = ('无血脉', 0)
    default_skills = (2125, 2126, 316, 537)
    skill_pool = (2125, 2126, 316, 537)
    extra_skill_meta = QINGSHUI_SKILL_META
    repeat_skills = {2125: 2}
    crest = ('#3db4f2', '#0b4f82', 'M24 4c9 9 14 19 14 27a14 14 0 0 1-28 0C10 23 15 13 24 4z')
    skill_tips = {
        '灵水甘露': '全必中连发 3 回合：出手前未受伤 +1 魔攻；受伤回 300%*最后受伤害。',
        '狂澜海啸': '恐惧（被免穿透锁强重置敌正强并锁敌全队强化 2 回合）；未受伤威力后追 100% 威力伤，受伤追 50% 最后受伤害。miss 仍触发固伤与效果。',
    }

    def on_segment_post(self, game, side, defender, mem, result):
        out = result.get('output', 0)
        if out > 0:
            mem.setdefault('local', {})['qingshui_last_dmg'] = out

    def on_check_certain(self, cast, certain):
        if cast.key == 2125:
            return True
        return certain

    def _kuanglan_pre(self, c):
        if c.i == c.j:
            return
        if c.status('恐惧') == '免疫':
            reset(c.v, force=True, bypass_lock=True)
            for k in ('攻击', '魔攻', '防御', '魔防', '速度', '命中', '闪避'):
                c.d.lock_stage(k, duration=2, source=f'{c.i}/{c.a.active}/2126')

    def on_cast_miss(self, c):
        if c.key == 2126:
            self._kuanglan_pre(c)
            if c.g.hurt[c.i] > 0:
                last_d = c.l.get('qingshui_last_dmg', c.g.hurt[c.i])
                if last_d > 0:
                    c.strike(last_d * 50 // 100)

    def on_cast_after(self, c):
        if c.key == 2126 and c.i != c.j and c.v.hp > 0:
            if c.g.hurt[c.i] == 0:
                if c.output > 0:
                    c.strike(c.output)
            else:
                last_d = c.l.get('qingshui_last_dmg', c.g.hurt[c.i])
                if last_d > 0:
                    c.strike(last_d * 50 // 100)

    def on_skill(self, c, sid):
        if sid == 2125:
            if c.g.hurt[c.i] == 0:
                c.u.change('魔攻', 1)
            else:
                last_d = c.l.get('qingshui_last_dmg', c.g.hurt[c.i])
                c.heal(last_d * 3)
        elif sid == 2126:
            self._kuanglan_pre(c)
        elif sid in (316, 537):
            return
        else:
            super().on_skill(c, sid)


QingshuiNvhuangPlugin.skill_tips = {**QingshuiNvhuangPlugin.skill_tips,
    '泡沫力量': '游戏描述（移植效果待逐项核实）一定机率让对手速度等级下降。',
    '清水魂伤': '游戏描述（移植效果待逐项核实）在攻击对手的同时，自己也受到一定的伤害。',
}
