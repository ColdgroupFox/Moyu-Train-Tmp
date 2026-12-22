"""轰鼓元帅（3249）宠物插件。"""
from math import ceil
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, positive


class HongguYuanshuaiPlugin(PetPlugin):
    name = '轰鼓元帅'
    default_skills = (3459, 3460, 3461, 1921)
    skill_pool = (3459, 3460, 3461, 1921, 2348)
    independent_skills = {2348: ('效果',)}
    innate_immunities = frozenset({'睡眠', '麻醉', '混乱'})
    crest = ('#eab324', '#9a6808', 'M12 12h24v24H12z')
    skill_tips = {
        '平阵掣电': '净化回 40% 血；敌无正面耗天雷给敌 +1 命中并锁敌强化 3 回合；免疫异常召雷暴 5 回合，期间受任意伤减 80+10*敌正面项数（上限 110），持天雷物理技额外物攻，持地火魔法技反转后手负面。',
        '雷杼': '增威（上限 100），麻醉删全技 1 PP（实际删 <4 清敌盾追 20% 固伤）；持天雷对抵抗电系威伤 +100%；持地火按火系算克制；回他技 1 PP，用后 PP 为 0 则威力后 +1 魔攻且多删 1 PP。必中。',
        '擘山轰鼓': '消耗雷杼 1 PP 强化魔攻、删敌最近 PP 并免疫异常 2 回合；雷杼耗尽追 50% 固伤；敌有正面双防耗地火强重置。miss 无效。',
        '唤雨断章': '威力前召阴雨 6 回合（失败威伤+50%）；威力后依对手基础双防高低追 2 段 20% 威伤固伤或 1 段魔攻物防差固伤。必中。',
        '雷惊电绕': 'miss 仍生效。麻醉（免疫或已麻醉删最近 1 PP，已雷暴或环境多删 1 PP）；非雷暴召雷暴 4 回合，已雷暴或环境吸取敌 20% 最大精力回复自身。',
    }

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if pet.awake and target_side == owner_side and mem.get('local', {}).get('tianlei'):
            return 15, 0, False
        return 0, 0, False

    def on_round_prepare(self, game, side, pet, mem):
        if pet.awake and mem['local'].get('dihuo'):
            front = game.battle.teams[side].front
            if front.critical < 2:
                front.critical = 2

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if remaining_sustain(mem.get('local', {}), 'pingzhen', game.turn) > 0 and n > 0:
            foe_pos = len(positive(game.battle.teams[1 - side].front))
            red = min(110, 80 + 10 * foe_pos)
            n = max(1, n - red)
        return n, cap

    def on_attack_params(self, cast):
        params = {}
        if (
            remaining_sustain(cast.l, 'pingzhen', cast.turn) > 0
            and cast.l.get('tianlei')
            and not cast.s.magic
            and cast.s.power > 0
        ):
            lz_pp = next((cast.own[idx] for idx, s in enumerate(cast.p.skills) if s.sid == 3460), 0)
            extra = 1 + ceil(lz_pp * 0.4)
            cur = cast.u.stages.get('攻击', 0)
            params['atk_stage_override'] = min(6, cur + extra)
        if cast.key == 3460 and cast.l.get('dihuo'):
            params['skill_element'] = '火'
        return params

    def on_attack_scale(self, cast):
        if cast.key == 3460 and cast.l.get('tianlei'):
            rel = str(cast.out.get('relation', ''))
            if rel.startswith('1/'):
                cast.scale = cast.scale * 200 // 100
        if cast.key == 3460 and cast.l.get('dihuo'):
            f = cast.g.common_field()
            if f == '雷暴':
                cast.scale = cast.scale * 135 // 100
            elif f == '暴晒':
                cast.scale = ceil(cast.scale * 100 / 140)
            elif f == '阴雨':
                cast.scale = ceil(cast.scale * 100 / 60)

    def on_cast_before_script(self, cast, hit):
        if (
            hit
            and remaining_sustain(cast.l, 'pingzhen', cast.turn) > 0
            and cast.l.get('dihuo')
            and cast.s.magic
            and cast.s.power > 0
        ):
            cast.l['pingzhen_invert_neg_turn'] = cast.turn

    def on_stages_changed(self, game, side, pet, mem, old_own, new_own, old_foe, new_foe):
        if mem.get('local', {}).get('pingzhen_invert_neg_turn') == game.turn and getattr(game, 'first', None) == side:
            front = game.battle.teams[side].front
            for k, new_v in list(new_own.items()):
                if new_v < 0 and new_v < old_own.get(k, 0):
                    front.change(k, mode='invert', force=True)

    def on_cast_passive(self, cast):
        if not cast.p.awake:
            return
        if cast.s.category == '变化':
            cast.l['tianlei'] = 1
            cast.l['dihuo'] = 1
        elif cast.s.magic:
            cast.l['dihuo'] = 1
        else:
            cast.l['tianlei'] = 1
        if cast.key not in (3459, 3460, 3461):
            for idx, s in enumerate(cast.p.skills):
                if s.sid == 3460:
                    cast.restore(2, slots=[idx])
                    break

    def skill_3459(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 40 // 100)
        if not positive(c.v) and c.l.get('tianlei'):
            c.l['tianlei'] = 0
            c.v.change('命中', 1)
            for st in ('攻击', '防御', '魔攻', '魔防', '速度', '命中', '闪避'):
                c.d.lock_stage(st, duration=3, source='pingzhen')
        c.extend_sustain('immune', 5)
        c.sustain('pingzhen', 5)
        c.field('雷暴', 5, True)

    def skill_3460(self, c):
        marks = int(bool(c.l.get('tianlei'))) + int(bool(c.l.get('dihuo')))
        c.power += min(100, 20 * len(positive(c.v)) + 20 * marks)
        c.status('麻醉')
        before_pp = list(c.enemy)
        c.delete(1)
        deleted = sum(before_pp[idx] - c.enemy[idx] for idx in range(len(before_pp)))
        if deleted < 4:
            c.v.shield = 0
            c.strike(min(150, c.v.hp * 20 // 100))
        c.restore(1, exclude=c.k)
        if c.own[c.k] == 0:
            c.delete(1)
            c.l['leizhu_empty_after'] = True

    def skill_3461(self, c):
        lz_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 3460), None)
        if lz_slot is not None and c.own[lz_slot] > 0:
            c.g.change_pp(c.i, -1, slots=[lz_slot])
            rem = c.own[lz_slot]
            c.u.change('魔攻', ceil(rem * 0.5))
            if c.last is not None:
                c.delete(1 + rem, [c.last])
            c.extend_sustain('immune', 2)
            if rem == 0:
                c.l['bo_shan_after'] = True
        if (c.v.stages.get('防御', 0) > 0 or c.v.stages.get('魔防', 0) > 0) and c.l.get('dihuo'):
            c.l['dihuo'] = 0
            c.u.change('暴击', mode='reset', force=True)
            c.v.change('防御', mode='reset', force=True)
            c.v.change('魔防', mode='reset', force=True)

    def skill_2348(self, c):
        res = c.g.apply_status(c.j, '麻醉', source=c.i)
        c.log('麻醉', result=res)
        w = c.g.fields.weather.active
        e = c.g.fields.environment.active
        in_thunder_or_env = (w == '雷暴') or bool(e)
        if res in ('免疫', '已存在') and c.last is not None:
            c.delete(2 if in_thunder_or_env else 1, [c.last])
        if w != '雷暴':
            c.field('雷暴', 4, True)
        if in_thunder_or_env:
            before_hp = c.v.hp
            c.strike(c.v.maximum * 20 // 100)
            gain = max(0, before_hp - c.v.hp)
            if gain > 0 and c.u.hp > 0:
                c.heal(gain)

    def on_cast_after(self, cast):
        if cast.l.pop('leizhu_empty_after', False):
            cast.u.change('魔攻', 1)
        if cast.l.pop('bo_shan_after', False) and cast.output > 0 and cast.v.hp > 0:
            cast.strike(min(120, cast.output * 50 // 100))

    def status_badges(self, game, side, slot, mem):
        badges = []
        loc = mem.get('local', {})
        if loc.get('tianlei'):
            badges.append('天雷')
        if loc.get('dihuo'):
            badges.append('地火')
        if remaining_sustain(loc, 'pingzhen', game.turn) > 0:
            badges.append('免疫异常')
        return badges
