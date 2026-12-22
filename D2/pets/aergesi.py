"""阿尔戈斯（2544）宠物插件（血脉：14 镇岳蔽身）。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, reset, reset_all


class AergesiPlugin(PetPlugin):
    name = '阿尔戈斯'
    default_skills = (2022, 2024, 2023, 1355)
    skill_pool = (2022, 2024, 2023, 1355)
    self_target_skills = frozenset({2022})
    independent_skills = {2023: ('效果',)}
    crest = ('#90caf9', '#37474f', 'M24 6L8 18l16 18 16-18z')
    skill_tips = {
        '拏云翻霄': '净化回（60% 最大-护盾，下限 20% 最大）精力；召疾风 6 回合、免控 4 回合、4 回合受非神系克制伤-30%。',
        '覆翼蔽空': '净化自身，删敌全 1 PP（有负面或空 PP 技则删 2 PP）并非强重置敌正面；有天气免控 2 回合；未受伤回其他 1 PP。必中。',
        '秉甲飞羽': '依自身正负面项数增威；恐惧并反转敌后手回血；清除敌正负面（负面强制，电石机械全强制穿透锁强）成功赋己+1 级；有强化未清成功则+1 物攻。先手必中，miss 仍触发重置。',
        '鹰眼术': '删除对手最近使用技能 10 PP。必中。',
    }

    def on_cast_passive(self, cast):
        if not cast.follow and cast.u.hp > 0 and cast.p.awake and cast.p.talent_id == 14:
            cap_sh = cast.u.maximum // 2
            if cast.u.shield < cap_sh:
                cast.u.shield = min(cap_sh, cast.u.shield + cast.u.maximum // 4)

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n > 0 and remaining_sustain(mem.get('local', {}), 'nayun_red', game.turn) > 0:
            ac = getattr(game, '_active_cast', None)
            if ac is not None and ac.out.get('effective') and ac.s.element not in ('神火', '神水', '神草'):
                n = n * 70 // 100
        return n, cap

    def on_check_certain(self, cast, certain):
        if cast.key == 2023 and cast.first:
            return True
        return certain

    def skill_2022(self, c):
        cleanse(c.u)
        heal_amt = max(c.u.maximum * 20 // 100, c.u.maximum * 60 // 100 - c.u.shield)
        c.heal(heal_amt)
        c.field('疾风', 6, True)
        c.extend_sustain('immune', 4)
        c.sustain('nayun_red', 4)

    def skill_2024(self, c):
        has_issue = any(v < 0 for v in c.u.stages.values()) or any(pp <= 0 for pp in c.own)
        cleanse(c.u)
        c.delete(2 if has_issue else 1)
        reset(c.v, force=False)
        if c.g.common_field():
            c.extend_sustain('immune', 2)
        if c.g.hurt[c.i] == 0:
            c.restore(1, exclude=c.k)

    def skill_2023(self, c):
        c.power += 30 * sum(1 for v in c.u.stages.values() if v != 0)
        if c.out.get('check', {}).get('hit', True):
            c.status('恐惧')
            if c.first:
                c.r['reverse'] = max(c.r.get('reverse', -1), c.turn)
        resist_force = bool(set(c.v.types) & {'电', '石', '机械'})
        had_any = any(v != 0 for v in c.v.stages.values())
        gained = []
        for k in list(c.v.stages):
            cur_v = c.v.stages.get(k, 0)
            force = resist_force or cur_v < 0
            rule = '穿透锁强' if resist_force else ''
            row = c.v.change(k, mode='reset', force=force, rule=rule)
            if row['old'] != row['new']:
                gained.append(k)
        if gained:
            for k in gained:
                c.u.change(k, 1)
        elif had_any:
            c.u.change('攻击', 1)
