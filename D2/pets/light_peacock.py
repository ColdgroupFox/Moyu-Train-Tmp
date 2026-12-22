"""光明孔雀女王插件（血脉：光明之源）。"""
import rules215 as fx
from extensions214 import clear_board
from phases import restart_follow
from pets.base import PetPlugin, cleanse_status, reset


class LightPeacockPlugin(PetPlugin):
    name = '光明孔雀女王'
    default_skills = (2477, 2478, 2479, 2483)
    skill_pool = (2477, 2478, 2479, 2483)
    self_target_skills = frozenset({2477})
    independent_skills = {2479: ('效果',)}
    innate_immunities = frozenset({'睡眠', '冰冻', '麻醉'})
    crest = (
        '#ffe680',
        '#b87a14',
        'M24 6c-3 6-7 10-7 16a7 7 0 0 0 14 0c0-6-4-10-7-16Zm-9 12c-5 2-9 6-9 11 4 0 8-2 10-5m17-6c5 2 9 6 9 11-4 0-8-2-10-5M24 32v10',
    )
    skill_tips = {
        '苏生绽放': '先按强化绝对值总和回血，再净化异常与除魔攻速度外负面，免控 4 回合；连发 4 回合全队回血，前 2 回合+1 速，后 2 回合-1 速并为存活暗黑孔雀女王+1 速。',
        '金鳞明光': '催眠对手并造成全体固伤；催眠失败闪避后手且受后手主动伤后删该技 3 PP 回本技 1 PP；按魔攻与速度等级回其他技 PP 或删敌全技 PP。必中。',
        '玄晖沐羽': '连续 2 回合减威删最近技 PP 并清场地；首回合非强制消正面+1 魔攻，清场成功免控 3 回合（无场主动用则取消本技免控）；末回合必中降 1 魔攻。miss 仍生效。',
    }

    def crit_factor_delta(self, cast, owner_side):
        owner_pet, _ = cast.g.info(owner_side)
        if not owner_pet.awake:
            return 0
        owner_sub = cast.g.battle.teams[owner_side].front
        neg_spd_ma = max(0, -owner_sub.stages.get('速度', 0)) + max(0, -owner_sub.stages.get('魔攻', 0))
        base_spd = fx.stat(owner_sub, owner_pet, '速度')
        return -min(140, 30 * neg_spd_ma + base_spd * 3 // 10)

    def on_cast_before_script(self, cast, hit):
        if cast.p.awake and not cast.follow:
            cast.u.shield = 0

    def on_post_follow_clear(self, cast):
        if not (cast.p.awake and cast.u.hp > 0):
            return
        abs_stages = sum(abs(v) for v in cast.u.stages.values())
        gain = min(120, 65 + 20 * abs_stages)
        cast.u.shield += gain

    def on_check_certain(self, cast, certain):
        if cast.key == 2479 and cast.follow:
            return True
        return certain

    def on_foe_active_cast(self, cast, hit, owner_side):
        if cast.first or cast.j != owner_side:
            return
        owner_l = cast.g.info(owner_side)[1]['local']
        jc = owner_l.get('jinlin_counter')
        if not jc or jc[0] != cast.turn:
            return
        dealt = any(
            ev.get('event') in ('威力', '固伤') and ev.get('hp_loss', 0) > 0
            for ev in cast.out.get('events', ())
        )
        if dealt and cast.b.teams[owner_side].front.hp > 0:
            cast.g.change_pp(cast.i, -3, slots=[cast.k])
            cast.g.change_pp(owner_side, 1, slots=[jc[1]])

    def _buff_dark_peacock(self, c, stat_key, delta):
        for idx, mate in enumerate(c.a.members):
            if idx != c.a.active and mate.hp > 0 and c.g.spec[c.i][idx].name == '暗黑孔雀女王':
                mate.change(stat_key, delta)

    def skill_2477(self, c):
        if not c.follow:
            c.l['susheng_step'] = 1
            restart_follow(c.l, c.k, 3)
            abs_sum = sum(abs(v) for v in c.u.stages.values())
            c.heal(c.u.maximum * (40 + 5 * abs_sum) // 100)
            cleanse_status(c.u)
            for k in list(c.u.stages):
                if k not in ('魔攻', '速度') and c.u.stages[k] < 0:
                    c.u.change(k, mode='reset', force=True)
            c.extend_sustain('immune', 4)
        else:
            step = c.l.get('susheng_step', 1) + 1
            c.l['susheng_step'] = step
        step = c.l.get('susheng_step', 1)
        if step <= 2:
            c.u.change('速度', 1)
        else:
            c.u.change('速度', -1)
            self._buff_dark_peacock(c, '速度', 1)
        amt = 50 * (1 + abs(c.u.stages.get('速度', 0)))
        c.heal(amt)
        for idx in c.a.bench():
            c.a.members[idx].heal(amt)

    def skill_2478(self, c):
        base_spd = fx.stat(c.u, c.p, '速度')
        dmg = min(200, 40 * (1 + abs(c.u.stages.get('速度', 0))) + 6 * (base_spd % 10))
        if c.i != c.j:
            res = c.g.apply_status(c.j, '睡眠', source=c.i)
            c.log('睡眠', result=res)
            c.strike(dmg)
            c.splash(dmg)
            if res not in ('已记录', '已刷新'):
                c.l['later'] = max(c.l.get('later', -1), c.turn)
                c.l['jinlin_counter'] = [c.turn, c.k]
        ma = c.u.stages.get('魔攻', 0)
        spd = c.u.stages.get('速度', 0)
        if ma >= 2 and spd >= 2:
            c.restore(2, exclude=c.k)
        elif ma > 0 or spd > 0:
            c.restore(1, exclude=c.k)
        if (ma < 2 or spd < 2) and c.i != c.j:
            c.delete(1)

    def skill_2479(self, c):
        had_field = bool(c.g.common_field())
        if not c.follow:
            restart_follow(c.l, c.k, 1)
            if not had_field:
                dur = c.l.get('durations', {}).get('immune')
                if dur and dur[0] == c.k:
                    c.l['durations'].pop('immune', None)
                    c.l.pop('immune', None)
        base_spd = fx.stat(c.u, c.p, '速度')
        c.power = max(1, c.power - 3 * (base_spd % 10))
        if not c.follow:
            if c.i != c.j:
                reset(c.v, force=False)
            c.u.change('魔攻', 1)
        if c.i != c.j and c.last is not None:
            abs_sum = sum(abs(v) for v in c.u.stages.values())
            c.delete(min(3, 1 + abs_sum), [c.last])
        cleared = clear_board(c.g, '非双指定或双锁') if had_field else False
        if not c.follow and cleared:
            c.extend_sustain('immune', 3)

    def on_cast_after(self, cast):
        if cast.key == 2479 and cast.follow:
            if cast.u.hp > 0:
                cast.u.change('魔攻', -1)
                self._buff_dark_peacock(cast, '魔攻', 1)

    def status_badges(self, game, side, slot, mem):
        badges = []
        loc = mem.get('local', {})
        if any(game.spec[side][slot].skills[k].sid == 2477 for k in loc.get('follow', ())):
            badges.append('苏生绽放')
        return badges
