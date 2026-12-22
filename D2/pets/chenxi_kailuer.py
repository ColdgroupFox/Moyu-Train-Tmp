"""晨曦凯露儿（2629）宠物插件。"""
from extensions214 import clear_board
from timing import activate_third_plugin
from pets.base import PetPlugin, cleanse_status, reset


class ChenxiKailuerPlugin(PetPlugin):
    name = '晨曦凯露儿'
    talent_override = (0, '')
    innate_immunities = frozenset({'烧伤', '寄生', '中毒', '剧毒', '诅咒'})
    default_skills = (2331, 2330, 2332, 2333)
    skill_pool = (2331, 2330, 2332, 2333)
    self_target_skills = frozenset({2331})
    repeat_skills = {2332: 2}
    protected_skills = frozenset({2331})
    own_restore_exception_skills = frozenset({2331})
    crest = ('#ffd54f', '#ff6f00', 'M24 4l4 10 10 4-10 4-4 10-4-10-10-4 10-4z')
    skill_tips = {
        '华景长明': '1 回合免任意伤，回满血并回上回合技（无则最靠前可回技）10 PP，本场永久免疫异常。PP 免删不可回。',
        '扶光东起': '净异常倒置负面回 30%，无视敌物防正面；5 回合免控免负且每次受伤<=200；晨曦删全 2 PP，初阳+10 威必暴并波及灼伤宠。必中。',
        '红镜灼炎': '连续 3 回合固伤；首回合无天气令敌 3 回合额外耗 1 PP、致盲敌技 3 次、吸敌场下最高血灼伤宠；晨曦重置敌正面并赋灼伤，初阳删最近 2 PP。miss 无效。',
        '青霄丹霞': '+1 攻恐惧（免疫锁无天气 3 回合）回 40% 威伤；晨曦波及 20% 速+15% 敌已损；初阳重置己除正物攻外强化与光队友正面+物攻。miss 仍触发形态效果。',
    }

    @staticmethod
    def _is_chenxi(pet, pp_row):
        for idx, s in enumerate(pet.skills):
            if s.sid == 2331:
                return pp_row[idx] == 1
        return False

    def is_skill_immune(self, game, side, pet, mem, status):
        return bool(mem.get('huajing_perm_immune'))

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem.get('local', {})
        if loc.get('huajing_inv_until', -1) >= game.turn:
            return 0, 0, cap
        if loc.get('fuguang', -1) >= game.turn:
            cap = 200 if cap is None else min(cap, 200)
        return main, fixed, cap

    def on_attack_params(self, cast):
        if cast.key == 2330:
            return {'ignore_positive': True}
        return {}

    def extra_pp_cost(self, game, actor_side, owner_side, owner_pet, owner_mem, skill):
        loc = owner_mem.get('local', {})
        if actor_side != owner_side and loc.get('hongjing_extra_pp', -1) >= game.turn:
            tgt = loc.get('hongjing_extra_pp_target')
            if tgt is None or tgt == [actor_side, game.battle.teams[actor_side].active]:
                return True
        return False

    def on_cast_before_script(self, cast, hit):
        if not cast.follow:
            cast.l.pop('huajing_inv_until', None)

    def on_cast_miss(self, cast):
        if cast.key == 2333:
            foe_u = cast.b.teams[1 - cast.i].front
            self._qingxiao_form(cast, foe_u.maximum - foe_u.hp)

    def on_cast_after(self, cast):
        if cast.l.pop('fuguang_splash', False) and cast.output > 0 and cast.i != cast.j:
            targets = [
                idx for idx, m in enumerate(cast.d.members)
                if idx != cast.d.active and m.hp > 0 and cast.g.memory[cast.j][idx].get('zhuoshang')
            ]
            if targets:
                pct = max(0, 45 - 5 * len(targets))
                cast.splash(cast.output * pct // 100, targets=targets)
        if cast.l.pop('qingxiao_heal', False) and cast.output > 0 and cast.u.hp > 0:
            cast.heal(cast.output * 40 // 100)

    def on_post_follow_clear(self, cast):
        if not cast.follow and cast.u.hp > 0:
            if not self._is_chenxi(cast.p, cast.own) and cast.key in (2330, 2332, 2333) and cast.own[cast.k] > 0:
                empty = [idx for idx, pp in enumerate(cast.own) if pp <= 0 and cast.p.skills[idx].sid != 2331]
                if empty:
                    cast.restore(1, slots=empty)
            if cast.key in (2331, 2332, 2333):
                for idx, s in enumerate(cast.p.skills):
                    if s.sid == 2330 and cast.own[idx] <= 0:
                        cast.restore(1, slots=[idx])

    def status_badges(self, game, side, slot, mem):
        pet = game.spec[side][slot]
        return ['晨曦形态' if self._is_chenxi(pet, game.pp[side][slot]) else '初阳形态']

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        return ['灼伤'] if game.memory[foe_side][foe_slot].get('zhuoshang') else []

    def _qingxiao_form(self, c, foe_lost):
        if self._is_chenxi(c.p, c.own):
            if c.i != c.j:
                c.splash(c.p.speed * 20 // 100 + foe_lost * 15 // 100)
        else:
            cnt = 0
            for k, v in list(c.u.stages.items()):
                if v != 0 and not (k == '攻击' and v > 0):
                    row = c.u.change(k, mode='reset', force=True, bypass_lock=True)
                    if row['old'] != row['new']:
                        cnt += 1
            for idx in c.a.bench():
                if '光' in c.g.spec[c.i][idx].types:
                    mate = c.a.members[idx]
                    if mate.hp > 0:
                        for k, v in list(mate.stages.items()):
                            if v > 0:
                                row = mate.change(k, mode='reset', force=True, bypass_lock=True)
                                if row['old'] != row['new']:
                                    cnt += 1
            if cnt > 0:
                c.u.change('攻击', cnt)
            if c.u.stages.get('攻击', 0) > 4:
                c.u.change('攻击', 4 - c.u.stages['攻击'], force=True)

    def skill_2331(self, c):
        c.l['huajing_inv_until'] = c.turn + 1
        c.heal(c.u.maximum)
        c.m['huajing_perm_immune'] = True
        prev = c.l.get('previous')
        if prev is not None and c.p.skills[prev].sid != 2331:
            c.restore(10, slots=[prev])
        else:
            for idx, s in enumerate(c.p.skills):
                if s.sid != 2331 and c.own[idx] < s.pp:
                    c.restore(10, slots=[idx])
                    break
            else:
                for idx, s in enumerate(c.p.skills):
                    if s.sid != 2331:
                        c.restore(10, slots=[idx])
                        break
        empty = [idx for idx, pp in enumerate(c.own) if pp <= 0 and c.p.skills[idx].sid != 2331]
        if empty:
            c.restore(1, slots=empty)

    def skill_2330(self, c):
        cleanse_status(c.u)
        for k, v in list(c.u.stages.items()):
            if v < 0:
                c.u.change(k, mode='invert', force=True)
        c.heal(c.u.maximum * 30 // 100)
        c.extend_sustain('immune', 5)
        c.sustain('negative', 5)
        c.u.immune_down = True
        c.sustain('fuguang', 5)
        if self._is_chenxi(c.p, c.own):
            if c.i != c.j:
                c.delete(2)
        else:
            c.power += 10
            c.out['force_crit'] = True
            c.l['fuguang_splash'] = True

    def skill_2332(self, c):
        if not c.follow:
            c.l['hongjing_step'] = 1
            if not c.g.common_field():
                c.sustain('hongjing_extra_pp', 3)
                if c.i != c.j:
                    c.l['hongjing_extra_pp_target'] = [c.j, c.d.active]
                    activate_third_plugin([c.g.info(x)[1]['local'] for x in (0, 1)], c.l, [c.j, c.d.active])
            if c.i != c.j:
                foe_sel = c.g.selected[c.j]
                if foe_sel is not None:
                    blind = c.g.info(c.j)[1].setdefault('blind', {})
                    blind[str(foe_sel)] = 3
                bench_zs = [
                    (c.d.members[idx].hp, idx)
                    for idx in c.d.bench()
                    if c.d.members[idx].hp > 0 and c.g.memory[c.j][idx].get('zhuoshang')
                ]
                if bench_zs:
                    _, tgt_idx = max(bench_zs, key=lambda x: (x[0], -x[1]))
                    mate = c.d.members[tgt_idx]
                    want = max(80, mate.hp * 20 // 100)
                    take = min(want, max(0, mate.hp - 1))
                    if take > 0:
                        mate.lose(take)
                        c.heal(take)
                else:
                    # 实测 1797349178774 M1R27：红镜灼炎首回合无场下灼伤时仍触发保底 +80 回复
                    c.heal(80)
        else:
            c.l['hongjing_step'] = c.l.get('hongjing_step', 1) + 1
        step = c.l['hongjing_step']
        if c.i != c.j:
            c.strike(c.u.maximum * 8 // 100 + 20 * step)
            if self._is_chenxi(c.p, c.own):
                reset(c.v, force=False)
                if not c.follow:
                    c.g.memory[c.j][c.d.active]['zhuoshang'] = True
            else:
                prev = c.last
                if prev is not None:
                    c.delete(2, [prev])

    def skill_2333(self, c):
        c.u.change('攻击', 1)
        if c.i != c.j and c.status('恐惧') == '免疫':
            clear_board(c.g, '无条件')
            c.field('锁定', 3)
        c.l['qingxiao_heal'] = True
        if self._is_chenxi(c.p, c.own):
            foe_u = c.b.teams[1 - c.i].front
            self._qingxiao_form(c, foe_u.maximum - foe_u.hp)
        else:
            self._qingxiao_form(c, 0)
