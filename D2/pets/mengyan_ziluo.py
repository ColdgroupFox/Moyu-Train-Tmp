"""梦魇紫罗（2792）宠物插件。"""
from phases import remaining_sustain
from segments import segment
from timing import activate_third_plugin
from pets.base import PetPlugin, cleanse


class MengyanZiluoPlugin(PetPlugin):
    name = '梦魇紫罗'
    talent_override = (0, '')
    default_skills = (2397, 2398, 2399, 1284)
    skill_pool = (2397, 2398, 2399, 1284)
    self_target_skills = frozenset({2397})
    independent_skills = {2398: ('效果',)}
    crest = ('#9b59b6', '#4a235a', 'M24 6l12 10-4 20H16l-4-20z')
    skill_tips = {
        '无形铠甲': '净化回 50% 血，5 回合免控免负召迷雾；期间双防视作降 60%、受任意伤-60%、受威力伤反打 20% 已损+20*已损 PP 固伤。',
        '寒音萦绕': '1 回合必闪、敌全体 10% 最大+10% 魔攻固伤，1 回合受威伤回其他 1 PP；迷雾令敌 3 回合额外耗 1 PP，否则赋迷失并反转后手回血。miss 仍生效场地分支。',
        '恶灵呼啸': '对手不免疫睡/冰/恐则禁锢 2 回合，否则重置正面；删全 10% PP，受伤翻倍+30 威否则回最少 PP 技 2 PP。必中穿透反弹。',
        '借尸还魂': '自损 9999 血，为场下精力未满存活队友回 50% 血并赋予魔攻强化。',
    }

    def on_defend_params(self, cast):
        if remaining_sustain(cast.r, 'wuxing', cast.turn) > 0:
            return {'def_pct': 40}
        return {}

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n > 0 and remaining_sustain(mem.get('local', {}), 'wuxing', game.turn) > 0:
            n = n * 40 // 100
        return n, cap

    def on_power_hit_reflect(self, cast, n, result):
        if remaining_sustain(cast.r, 'wuxing', cast.turn) > 0 and cast.u.hp > 0:
            front = cast.v
            slot_2397 = next((idx for idx, s in enumerate(cast.q.skills) if s.sid == 2397), None)
            lost_pp = max(0, cast.q.skills[slot_2397].pp - cast.enemy[slot_2397]) if slot_2397 is not None else 0
            amt = (front.maximum - front.hp) * 20 // 100 + 20 * lost_pp
            if amt > 0:
                segment(cast.g, cast.i, amt, source=cast.j, enemy_skill=False)

    def on_segment_post(self, game, side, defender, mem, result):
        if mem.get('local', {}).get('hanyin_pp_turn') == game.turn:
            ac = getattr(game, '_active_cast', None)
            if ac is not None and ac.s.power > 0 and result.get('power_output', 0) > 0:
                cur_slot = game.selected[side]
                game.change_pp(side, 1, exclude=cur_slot)

    def extra_pp_cost(self, game, actor_side, owner_side, owner_pet, owner_mem, skill):
        if actor_side != owner_side and remaining_sustain(owner_mem.get('local', {}), 'hanyin_extra_pp', game.turn) > 0:
            return True
        return False

    def skill_2397(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 5)
        c.sustain('negative', 5)
        c.u.immune_down = True
        c.sustain('wuxing', 5)
        c.field('迷雾', 5, True)

    def skill_2398(self, c):
        if c.out.get('check', {}).get('hit', True):
            c.sustain('dodge', 1)
            amt = c.u.maximum * 10 // 100 + c.p.magic * 10 // 100
            if amt > 0:
                c.strike(amt)
                c.splash(amt)
            c.l['hanyin_pp_turn'] = c.turn
        if c.g.common_field() == '迷雾':
            c.sustain('hanyin_extra_pp', 3)
            opp = 1 - c.i
            activate_third_plugin([c.g.info(x)[1]['local'] for x in (0, 1)], c.l, [opp, c.b.teams[opp].active])
        else:
            c.r['lost_mark'] = True
            if c.first:
                c.r['reverse'] = max(c.r.get('reverse', -1), c.turn)
