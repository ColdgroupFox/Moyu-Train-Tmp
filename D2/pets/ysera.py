"""伊瑟拉插件（4 魔力值·龙/草系·单血脉：精灵竖琴）。"""
from __future__ import annotations

import math
from extensions214 import clear_board
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, cleanse_status, reset
from rules215 import ability


class YseraPlugin(PetPlugin):
    name = '伊瑟拉'
    default_talent = 29
    default_skills = (2598, 2599, 2600, 1735)
    skill_pool = (2598, 2599, 2600, 1735, 2225)
    self_target_skills = frozenset({2598, 2225})
    innate_immunities = frozenset({'睡眠', '恐惧', '麻醉', '诅咒'})
    crest = (
        '#60d394',
        '#1d6f5c',
        'M14 8C14 8 24 4 34 10C30 18 30 28 34 38L14 38C18 28 18 18 14 8ZM20 12V34M24 11V34M28 12V34',
    )
    skill_tips = {
        '锦瑟': '首回合按异常数回血并置双防 -1、150 限伤（触发清非三场并删敌全技 1 PP）；下回合净化且未触发限伤回威力 PP；5 回合免负面及除烧伤外异常，全技先手 +1。',
        '摇光': '必中。净化异常并对敌全体打固伤、为己方全体存活回血；后手有天气环境回全技 PP（银心空 PP 不可回），否则删敌本回合技能 PP。',
        '银心': '必中。按双攻强化增威，魔攻不足 1 则置 1，否则伤后重置自身全部正面强化。冰冻成功追加 999 固伤，否则使敌虚弱。按空 PP 技能删敌 PP 并回 PP。',
        '龙星天象': '净化并回复 50% 最大精力，免疫异常负面 5 回合；首回合召唤芬芳 5 回合，失败回其他技 1 PP。',
    }

    def is_skill_immune(self, game, side, pet, mem, status):
        return mem.get('local', {}).get('jinse_immune', -1) >= game.turn and status != '烧伤'

    def priority_bonus(self, game, side, pet, mem, skill):
        return 1 if mem.get('local', {}).get('jinse_immune', -1) >= game.turn else 0

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'yinxin_weak_timer':
            tgt = mem.get('local', {}).pop('yinxin_weak_target', None)
            if tgt is not None:
                fs, fslot = tgt
                ft = game.battle.teams[fs]
                if ft.active == fslot:
                    yw = game.memory[fs][fslot].get('local', {}).get('yinxin_weak')
                    if yw and not yw.get('perm'):
                        game.memory[fs][fslot]['local'].pop('yinxin_weak', None)
            return
        if key != 'jinse_cap':
            return
        front = game.battle.teams[side].front
        if not front.hp:
            return
        loc = mem.get('local', {})
        cleanse(front)
        if not loc.pop('jinse_cap_triggered', False):
            active_slot = game.battle.teams[side].active
            slots = [
                idx for idx, s in enumerate(pet.skills)
                if s.category != '变化' and not (s.sid == 2600 and game.pp[side][active_slot][idx] == 0)
            ]
            if slots:
                game.change_pp(side, 1, slots=slots)

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if mem.get('local', {}).get('jinse_cap', -1) >= game.turn:
            cap = 150 if cap is None else min(cap, 150)
        return main, fixed, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.get('local', {})
        if result.get('after_shield', 0) > 150 and loc.get('jinse_cap', -1) >= game.turn:
            if not loc.get('jinse_cap_triggered'):
                loc['jinse_cap_triggered'] = True
                clear_board(game, '己方非指定', actor=side, exclude=('暴晒', '阴雨', '芬芳'))
                game.change_pp(1 - side, -1)

    def on_cast_before_script(self, cast, hit):
        if not cast.s.targets_enemy:
            return
        nc = cast.g.team_no_crit[cast.i]
        if nc and nc.get('source') == cast.a.active:
            cast.g.team_no_crit[cast.i] = None
        if cast.a.immune and (cast.a.immune_source == cast.a.active or
                              (cast.a.immune_left is None and cast.a.shared.get('harp_guard') == cast.a.active)):
            cast.a.expel_guard(False)
            cast.a.shared.pop('harp_guard', None)

    def on_cast_passive(self, cast):
        if cast.s.targets_enemy:
            foe = cast.b.teams[1 - cast.i].front
            if foe.hp > 0:
                for k, v in list(foe.stages.items()):
                    if k in ('攻击', '魔攻', '魔防') and v > 0:
                        foe.change(k, -((v + 1) // 2), force=True)
            cast.l['later'] = max(cast.l.get('later', -1), cast.turn)
            if cast.p.awake:
                cast.l['report_later_miss_turn'] = cast.turn
        else:
            if cast.p.dodge >= 285:
                cast.u.true_loss(1)
                cast.a.expel_guard(True, 2, source=cast.a.active)
                if cast.a.immune_source == cast.a.active:
                    cast.a.shared['harp_guard'] = cast.a.active
            if cast.p.hit >= 285:
                cast.g.heal(cast.i, 1, source='真实回血')
                cur_nc = cast.g.team_no_crit[cast.i]
                if not (cur_nc and cur_nc.get('perm')):
                    cast.g.team_no_crit[cast.i] = {'until': cast.turn + 1, 'source': cast.a.active, 'perm': False}

    def on_exit(self, game, side, exiting_slot, pet, mem):
        nc = game.team_no_crit[side]
        if nc and not nc.get('perm') and nc.get('source') == exiting_slot and nc.get('until', -1) >= game.turn:
            nc['perm'] = True
        if game.battle.teams[1 - side].front.hp > 0 and remaining_sustain(mem.get('local', {}), 'yinxin_weak_timer', game.turn) > 0:
            yw = game.info(1 - side)[1]['local'].get('yinxin_weak')
            if yw and yw.get('owner_slot') == exiting_slot:
                yw['perm'] = True

    def on_foe_active_cast(self, cast, hit, owner_side):
        owner_pet, _ = cast.g.info(owner_side)
        owner_front = cast.b.teams[owner_side].front
        if owner_pet.awake and not cast.follow and cast.s.targets_enemy and (not hit or cast.out.get('check', {}).get('evaded')) and owner_front.hp > 0:
            cast.g.apply_status(cast.i, '冰冻', source=owner_side)
            cast.g.apply_status(owner_side, '烧伤', source=owner_side)
            cast.g.change_pp(owner_side, 1, exclude_ids=(2600,))

    def skill_2598(self, c):
        st_cnt = len(c.u.ticks)
        c.heal(min(600, c.u.maximum * (50 + 15 * st_cnt) // 100))
        for k in ('防御', '魔防'):
            c.u.change(k, -1 - c.u.stages.get(k, 0), force=True)
        c.sustain('jinse_cap', 1)
        c.l['jinse_cap_triggered'] = False
        c.l['jinse_cap_clear_turn'] = -1
        c.extend_sustain('negative', 5)
        c.u.immune_down = True
        c.sustain('jinse_immune', 5)

    def skill_2599(self, c):
        st_cnt = cleanse_status(c.u)
        # 现有双视角动作块先列伤害，再列回复，保留实机顺序。
        dmg = min(200, ability(c.v, c.q, '魔防') // 5 + 40 * st_cnt)
        c.strike(dmg)
        c.splash(dmg)
        lh = getattr(c.g, 'last_hurt', [0, 0])[c.i]
        heal_amt = min(400, c.p.magic * 25 // 100 + 80 * st_cnt + 2 * lh)
        c.heal(heal_amt)
        for k in c.a.bench():
            c.a.members[k].heal(heal_amt)
        if not c.first and bool(c.g.common_field()):
            y_empty = any(s.sid == 2600 and c.own[idx] == 0 for idx, s in enumerate(c.p.skills))
            c.restore(1, exclude_ids=(2600,) if y_empty else ())
        else:
            foe_slot = c.g.selected[c.j]
            if foe_slot is not None:
                c.delete(1 + math.ceil(c.q.skills[foe_slot].pp * 15 / 100), [foe_slot])

    def skill_2600(self, c):
        atk_lv = c.u.stages.get('攻击', 0)
        spa_lv = c.u.stages.get('魔攻', 0)
        items = int(atk_lv != 0) + int(spa_lv != 0)
        abs_sum = abs(atk_lv) + abs(spa_lv)
        c.power += 20 * items + 15 * abs_sum
        if spa_lv < 1:
            c.u.change('魔攻', 1 - spa_lv, force=True)
        else:
            c.yinxin_reset_positive = True

        res = c.g.apply_status(c.j, '冰冻', source=c.i)
        c.log('冰冻', result=res)
        if res != '免疫' and '冰冻' in c.v.ticks:
            c.yinxin_frozen = True
        else:
            neg_items = sum(1 for v in c.u.stages.values() if v < 0)
            weak_pct = min(45, 20 + 5 * neg_items)
            c.r['yinxin_weak'] = {
                'pct': weak_pct,
                'until': c.turn + 3,
                'perm': False,
                'owner_side': c.i,
                'owner_slot': c.a.active,
            }
            c.sustain('yinxin_weak_timer', 3)
            c.l['yinxin_weak_target'] = [c.j, c.d.active]

        empty_others = [idx for idx in range(len(c.own)) if idx != c.k and c.own[idx] == 0]
        if not empty_others:
            if c.last is not None:
                c.delete(2, [c.last])
            if c.own[c.k] > 0:
                c.restore(1, slots=[c.k])
        else:
            c.delete(len(empty_others))
            c.restore(1, slots=empty_others)

    def on_cast_after(self, c):
        if c.s.sid == 2600:
            if getattr(c, 'yinxin_reset_positive', False):
                reset(c.u, force=True)
            if getattr(c, 'yinxin_frozen', False) and c.v.hp:
                c.strike(999)

    def skill_2225(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 5)
        c.extend_sustain('negative', 5)
        c.u.immune_down = True
        if not c.field('芬芳', 5):
            c.restore(1, exclude=c.k)

    def status_badges(self, game, side, slot, mem):
        badges = []
        loc = mem.get('local', {})
        if loc.get('jinse_immune', -1) >= game.turn:
            badges.append('锦瑟免控')
        if loc.get('jinse_cap', -1) >= game.turn:
            badges.append('锦瑟限伤')
        nc = getattr(game, 'team_no_crit', [None, None])[side]
        if nc and (nc.get('perm') or nc.get('until', -1) >= game.turn):
            badges.append('全队免暴')
        return badges

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        yw = game.info(foe_side)[1].get('local', {}).get('yinxin_weak')
        if yw and (yw.get('perm') or yw.get('until', -1) >= game.turn):
            return ['银心虚弱']
        return []


PLUGIN = YseraPlugin()
