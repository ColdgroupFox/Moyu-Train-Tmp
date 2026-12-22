"""绿藤协灵（3339）宠物插件。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse


class LvtengXielingPlugin(PetPlugin):
    name = '绿藤协灵'
    talent_override = (0, '')
    default_skills = (3754, 3755, 3756, 2880)
    skill_pool = (3754, 3755, 3756, 2880, 1744, 358)
    self_target_skills = frozenset({3754, 358})
    repeat_skills = {2880: 2}
    crest = ('#38b55d', '#2b95eb', 'M24 8c8 4 12 10 12 18 0 6-6 12-12 14-6-2-12-8-12-14 0-8 4-14 12-18z')
    skill_tips = {
        '鸣音瑞禾': '净化回血 200 并补盾至 400；免疫异常召阴雨 6 回合；护盾首次消失进入演奏（禁疗转鸣音，上限 400）；受伤降低 50%*鸣音（上限 150，至多降至 1）。',
        '号角怀丰': '消耗 50+25%*鸣音（不足全耗），追加消耗量固伤并使下个威力技增威 50%*消耗量；>=80 降敌 1 回合回复 80 点（留 1）；>=100 +2 魔攻；演奏删敌全技 2 PP 并追固伤。',
        '五谷协奏': '回复 80+20%*当前精力；鸣音 >=150 威/固伤 +30%，=400 耗半数清环境且必克；威力前追 30%*剩余鸣音固伤；演奏且血 <=200 退出演奏回 50% 血与他技 2 PP。',
        '唤雨术': '连续 3 回合，每回合召阴雨 3 回合；首回合闪后手删全技 1 PP 并按双方场下水队友增威（上限 40）+1 魔攻，敌 <50% 血翻倍；后续取消威伤打 15%~20% 固伤并全队按各自最大精力回 15% 血。',
        '繁星之轮': '净化自身（miss 仍触发），虚弱敌 3 回合（换下延续）；有盾恐惧，无盾净化并回 80% 已损精力与他技 1 PP。',
        '光合作用': '回复自身 50% 最大精力。',
    }

    def on_heal_intercept(self, game, side, pet, mem, amount, source):
        loc = mem.get('local', {})
        if loc.get('yanzou') and amount > 0:
            my = loc.get('mingyin', 0)
            loc['mingyin'] = min(400, my + amount)
            return True
        return False

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem['local']
        loc['huanyu_was_running'] = any(
            s.sid == 2880 and idx in loc.get('follow', ())
            for idx, s in enumerate(pet.skills)
        )

    def on_heal_mods(self, game, owner_side, target_side, pet, mem):
        if target_side != owner_side and remaining_sustain(mem.get('local', {}), 'haojiao_heal_down', game.turn) > 0:
            return -80, 100
        return 0, 100

    def on_heal_flat_floor(self, game, owner_side, target_side, pet, mem):
        if target_side != owner_side and remaining_sustain(mem.get('local', {}), 'haojiao_heal_down', game.turn) > 0:
            return 1
        return 0

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if remaining_sustain(loc, 'mingyin_skill', game.turn) > 0 and n > 0:
            my = loc.get('mingyin', 0)
            red = min(150, my * 50 // 100)
            if red > 0:
                n = max(1, n - red)
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.get('local', {})
        if (
            remaining_sustain(loc, 'mingyin_skill', game.turn) > 0
            and result.get('shield_before', 0) > 0
            and result.get('shield', 0) == 0
            and not loc.get('yanzou_entered')
        ):
            loc['yanzou_entered'] = True
            loc['yanzou'] = True

    def on_cast_before_script(self, cast, hit):
        if not hit:
            return
        if cast.s.power > 0:
            bonus = cast.l.pop('haojiao_next_power', 0)
            if bonus > 0:
                cast.power += bonus

    def on_attack_params(self, cast):
        if cast.l.pop('wugu_sure_eff', False):
            return {'force_effective': True, 'allow_god_effective': True}
        return {}

    def on_attack_scale(self, cast):
        if cast.l.pop('wugu_scale_30', False):
            cast.scale = cast.scale * 130 // 100

    def on_fixed_scale(self, game, source, target, pet, mem, amount):
        if mem.get('local', {}).get('wugu_fixed_30') and source != target:
            return amount * 130 // 100
        return amount

    def on_post_follow_clear(self, cast):
        cast.l.pop('wugu_fixed_30', None)

    def skill_3754(self, c):
        cleanse(c.u)
        c.heal(200)
        my = c.l.get('mingyin', 0)
        add = max(0, 400 - my)
        if add > 0:
            c.u.shield = min(400, c.u.shield + add)
        c.extend_sustain('immune', 6)
        c.sustain('mingyin_skill', 6)
        c.field('阴雨', 6, True)

    def skill_3755(self, c):
        my = c.l.get('mingyin', 0)
        if my > 0:
            cost = min(my, 50 + my * 25 // 100)
            c.l['mingyin'] = my - cost
            if cost > 0:
                c.strike(cost)
                c.l['haojiao_next_power'] = cost * 50 // 100
            if cost >= 80:
                c.sustain('haojiao_heal_down', 1)
            if cost >= 100:
                c.u.change('魔攻', 2)
        if c.l.get('yanzou'):
            c.delete(2)
            c.strike(min(150, 50 + (c.u.maximum - c.u.hp) * 25 // 100))

    def skill_3756(self, c):
        c.heal(80 + c.u.hp * 20 // 100)
        my = c.l.get('mingyin', 0)
        if my >= 150:
            c.l['wugu_scale_30'] = True
            c.l['wugu_fixed_30'] = True
        if my >= 400:
            c.l['mingyin'] = my - my // 2
            from extensions214 import clear_board
            if c.g.fields.environment.active:
                clear_board(c.g, '无条件')
            c.l['wugu_sure_eff'] = True
        rem = c.l.get('mingyin', 0)
        if rem > 0:
            c.strike(rem * 30 // 100)
        if c.l.get('yanzou') and c.u.hp <= 200:
            c.l['yanzou'] = False
            c.heal(c.u.maximum * 50 // 100)
            c.restore(2, exclude=c.k)

    def skill_2880(self, c):
        c.field('阴雨', 3, True)
        if not c.follow:
            if c.l.pop('huanyu_was_running', False):
                for idx in range(len(c.a.members)):
                    if c.a.members[idx].hp > 0:
                        c.a.members[idx].heal(c.a.members[idx].maximum * 15 // 100)
            else:
                c.sustain('later', 1)
            c.delete(1)
            water_mates = sum(
                1 for s_side in (0, 1)
                for idx, q in enumerate(c.g.spec[s_side])
                if idx != c.b.teams[s_side].active and '水' in q.types
            )
            c.power += min(40, 8 * water_mates)
            if c.u.stages.get('魔攻', 0) < 3:
                c.u.change('魔攻', 1)
            if c.v.hp * 2 < c.v.maximum:
                c.scale = c.scale * 200 // 100
        else:
            c.power = 0
            pct = c.g.rng.randint(15, 20)
            c.strike(c.v.maximum * pct // 100)
            for idx in range(len(c.a.members)):
                if c.a.members[idx].hp > 0:
                    c.a.members[idx].heal(c.a.members[idx].maximum * 15 // 100)

    def skill_1744(self, c):
        cleanse(c.u)
        pos_lv = sum(v for v in c.v.stages.values() if v > 0)
        pct = min(60, 30 + 5 * pos_lv)
        c.r['power_weak'] = {
            'pct': pct,
            'until': c.turn + 3,
            'source': [c.i, c.a.active],
            'perm': False,
        }
        c.l['power_weak_persist_on_exit'] = True
        c.l['power_weak_target'] = [c.j, c.d.active]
        if c.u.shield > 0:
            c.status('恐惧')
        else:
            cleanse(c.u)
            c.heal((c.u.maximum - c.u.hp) * 80 // 100)
            c.restore(1, exclude=c.k)

    def on_cast_miss(self, cast):
        if cast.key == 1744:
            cleanse(cast.u)

    def skill_358(self, c):
        c.heal(c.u.maximum * 50 // 100)

    def status_badges(self, game, side, slot, mem):
        badges = []
        loc = mem.get('local', {})
        my = loc.get('mingyin', 0)
        if my:
            badges.append(f'鸣音 {my}')
        if loc.get('yanzou'):
            badges.append('演奏')
        if remaining_sustain(loc, 'mingyin_skill', game.turn) > 0:
            badges.append('免疫异常')
        return badges
