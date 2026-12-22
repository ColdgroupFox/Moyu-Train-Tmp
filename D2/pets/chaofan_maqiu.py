"""超凡蔴球（2527）宠物插件。"""
from pets.base import PetPlugin, cleanse, positive, reset


class ChaofanMaqiuPlugin(PetPlugin):
    name = '超凡蔴球'
    talent_override = (0, '')
    default_skills = (1894, 1897, 1895, 1896)
    skill_pool = (1894, 1897, 1895, 1896)
    self_target_skills = frozenset({1894})
    repeat_skills = {1895: 3}
    protected_skills = frozenset({1894})
    own_restore_exception_skills = frozenset({1894})
    crest = ('#66bb6a', '#1b5e20', 'M24 6c8 6 12 14 10 22-4 8-16 8-20 0C12 20 16 12 24 6z')
    skill_tips = {
        '超凡醒悟': '净化回满血，本场永久免疫异常；首回合 1 回合免疫威力伤害并召芬芳 6 回合。PP 免删不可回。',
        '松萝幻梦': '沉睡对手（失败删全 2 PP）并重置正面（失败回己全技 1 PP）。必中。',
        '绿蔓青藤': '连续 4 回合：首回合回 35% 血；每回合有异常负面则净化自身后造固伤删全 PP，否则未受伤+1 双攻。必中。',
        '嗜血萝藤': '威力前追出手前最后一次受伤固伤；召芬芳 6 回合（失败回威力与固伤之和的 35% 精力）。必中。',
    }

    def is_skill_immune(self, game, side, pet, mem, status):
        return bool(mem.get('chaofan_perm_immune'))

    def on_segment_post(self, game, side, defender, mem, result):
        if result.get('output', 0) > 0:
            mem.setdefault('local', {})['last_dmg_taken'] = result['output']

    def on_cast_after(self, cast):
        if cast.l.pop('shixue_fail_heal', False):
            tot = cast.output + cast.l.pop('shixue_fixed', 0)
            if tot > 0:
                cast.heal(tot * 35 // 100)

    def skill_1894(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum)
        c.m['chaofan_perm_immune'] = True
        c.sustain('no_power', 1)
        c.field('芬芳', 6, True)

    def skill_1897(self, c):
        if c.g.apply_status(c.j, '睡眠', deep=True, source=c.i) in ('免疫', '已有'):
            c.delete(2)
        had_pos = bool(positive(c.v))
        dropped = reset(c.v, force=False)
        if had_pos and dropped == 0:
            c.restore(1)

    def skill_1895(self, c):
        if not c.follow:
            c.heal(c.u.maximum * 35 // 100)
        bad = len(c.u.ticks) + sum(1 for v in c.u.stages.values() if v < 0)
        if bad > 0:
            cleanse(c.u)
            c.strike(100 + 80 * bad)
            c.delete(bad)
        elif c.g.hurt[c.i] == 0:
            c.u.change('攻击', 1)
            c.u.change('魔攻', 1)

    def skill_1896(self, c):
        last_dmg = c.l.get('last_dmg_taken', 0) if c.g.hurt[c.i] > 0 else 0
        if last_dmg > 0:
            c.strike(last_dmg)
        if not c.field('芬芳', 6, True):
            c.l['shixue_fixed'] = last_dmg
            c.l['shixue_fail_heal'] = True
