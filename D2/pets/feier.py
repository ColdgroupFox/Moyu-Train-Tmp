"""龙之飞儿（2302）与 沌之飞儿（3095）宠物插件（龙系，无血脉）。"""
from segments import segment
from pets.base import PetPlugin
from pets.common_skills import SUPPLEMENTAL_META


class LongzhiFeierPlugin(PetPlugin):
    name = '龙之飞儿'
    talent_override = ('无血脉', 0)
    default_skills = (1584, 1585, 90010, 90011)
    skill_pool = (1584, 1585, 90010, 90011, 90002, 90012, 90013, 90014)
    supplemental_skills = frozenset({1585, 90010, 90011, 90002, 90012, 90013, 90014})
    extra_skill_meta = SUPPLEMENTAL_META
    self_target_skills = frozenset({1584, 90002, 90013})
    crest = ('#42a5f5', '#0d47a1', 'M24 4l12 10-4 22H16L12 14z')
    skill_tips = {
        '真龙水晶': '自损 20% 最大精力，回其他技 2 PP，5 回合免异常且威力伤+50%，5 回合全队受威力伤-25%（换下延续至结束）。',
    }

    def on_attack_scale(self, cast):
        if cast.l.get('zhenlong_atk50', -1) >= cast.turn:
            cast.scale = cast.scale * 150 // 100

    def on_team_defend_scale(self, game, side, slot, mem, atk_pet, def_pet, skill):
        red = mem.get('zhenlong_team_red')
        if red and (red.get('perm') or red.get('until', -1) >= game.turn):
            return 75
        return 100

    def on_exit(self, game, side, exiting_slot, pet, mem):
        red = mem.get('zhenlong_team_red')
        if red and red.get('until', -1) >= game.turn:
            red['perm'] = True

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'zhenlong_team_red_timer':
            red = mem.get('zhenlong_team_red')
            if red and not red.get('perm'):
                mem.pop('zhenlong_team_red', None)
                from team_auras import update
                update(game, side, game.battle.teams[side].active, 'def', '龙之飞儿:真龙水晶', expired=True)

    def skill_1584(self, c):
        dmg = c.u.maximum * 20 // 100
        if dmg > 0:
            res = segment(c.g, c.i, dmg, source=c.i, skill_element='龙', enemy_skill=False)
            if res.get('output'):
                c.g.recover(False, c.i)
        if c.u.hp <= 0:
            return
        c.restore(2, exclude=c.k)
        c.extend_sustain('immune', 5)
        c.sustain('zhenlong_atk50', 5)
        from team_auras import grant
        permanent = c.m.get('zhenlong_team_red', {}).get('perm', False)
        c.m['zhenlong_team_red'] = {'until': c.turn + 5, 'perm': permanent}
        c.sustain('zhenlong_team_red_timer', 5)
        grant(c, 'def', '龙之飞儿:真龙水晶')


class ChunzhiFeierPlugin(PetPlugin):
    name = '沌之飞儿'
    talent_override = ('无血脉', 0)
    default_skills = (90002, 1585, 90010, 90011)
    skill_pool = (90002, 1585, 90010, 90011, 90012, 90013, 90014, 90015, 90016)
    supplemental_skills = frozenset({90002, 1585, 90010, 90011, 90012, 90013, 90014, 90015, 90016})
    extra_skill_meta = SUPPLEMENTAL_META
    self_target_skills = frozenset({90002, 90013, 90015})
    crest = ('#7e57c2', '#311b92', 'M24 4l12 10-4 22H16L12 14z')
