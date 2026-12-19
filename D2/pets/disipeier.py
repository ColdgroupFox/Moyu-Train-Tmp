"""迪斯佩尔 (pet_id=3406) — 恶魔，单血脉：诡诈 (75)。"""
from extensions214 import notify_board_change
from phases import restart_follow
from pets.base import PetPlugin, cleanse
from rules28 import WEATHER, project


class DisipeierPlugin(PetPlugin):
    name = '迪斯佩尔'
    crest = ('恶魔', '饱食', '诡诈')
    default_skills = (3907, 3908, 3909, 2399)
    skill_pool = (3907, 3908, 3909, 2399, 1112)
    repeat_skills = {1112: 1}
    independent_skills = {1112: ('效果',)}

    skill_tips = {
        '贪吃本性': '敌全队无锁定时锁定当前目标并+1 闪避；净化回 40% 血，6 回合免控召血月：免百分比减疗、限伤 200（触发+1 饱食度）、阵亡回队友血。满血用技+1 饱食度并增疗。必中。',
        '巨口龙卷': '按饱食度增威，物攻<1 置 1 并召血月 4 回合；恐惧删本回合 3 PP（已锁定+1）回其他 1 PP；未锁定吸取场下被锁定目标；敌用威力技追固伤。',
        '打嗝震': '打 70 威无属性物/魔固伤（上限 150），回 20% 血且 1 回合免控（血>70% 删全 1）；先手反转后手负面回血+1 魔攻；敌用变化技额外连发 2 回合低血斩杀。必中。',
        '吞月之力': '连发 2 回合：首回合+1 物攻且 1 回合威伤降 25%；被动有天气则清除并+30 威。miss 仍生效。',
    }

    @staticmethod
    def _has_3907(pet):
        return any(s.sid == 3907 for s in getattr(pet, 'skills', ()))

    def on_attack_scale(self, cast):
        if cast.p.awake and cast.s.element == '恶魔':
            cast.scale = cast.scale * 125 // 100

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side == target_side:
            sat = mem.get('satiety', 0) if self._has_3907(pet) else 0
            imm = mem.get('local', {}).get('tanchi_active', -1) >= game.turn
            return 2 * sat, 0, imm
        return 0, 0, False

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if loc.get('tanchi_active', -1) >= game.turn:
            cap = 200 if cap is None else min(cap, 200)
        if loc.get('tunyue_red', -1) >= game.turn and getattr(game, '_segment_power', False):
            n = max(0, n * 75 // 100)
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        if result.get('capped') and mem.get('local', {}).get('tanchi_active', -1) >= game.turn:
            mem['satiety'] = min(10, mem.get('satiety', 0) + 1)

    def on_ko(self, game, side, slot, pet, mem, emit):
        if mem.get('local', {}).get('tanchi_active', -1) >= game.turn:
            sat = mem.get('satiety', 0)
            team = game.battle.teams[side]
            amt = team.members[slot].maximum * (20 + 2 * sat) // 100
            for idx in team.bench():
                team.members[idx].heal(amt)

    def on_check_certain(self, cast, certain):
        opp = 1 - cast.i
        if cast.key == 3908 and cast.g.memory[opp][cast.b.teams[opp].active].get('disi_locked'):
            return True
        return certain

    def on_cast_passive(self, c):
        if not c.follow and c.u.hp > 0 and self._has_3907(c.p) and c.u.hp >= c.u.maximum:
            c.m['satiety'] = min(10, c.m.get('satiety', 0) + 1)

    def on_stages_changed(self, game, side, pet, mem, old_own, new_own, old_foe, new_foe):
        loc = mem.get('local', {})
        if loc.get('dage_rev_turn') == game.turn and game.battle.teams[side].front.hp > 0:
            changed = False
            for k in set(old_own) | set(new_own):
                delta = old_own.get(k, 0) - new_own.get(k, 0)
                if delta > 0:
                    game.battle.teams[side].front.change(k, 2 * delta, force=True)
                    changed = True
            if changed:
                loc.pop('dage_rev_turn', None)
                game.heal(side, game.battle.teams[side].front.maximum * 15 // 100)
                game.battle.teams[side].front.change('魔攻', 1)

    def on_skill(self, c, sid):
        sat = c.m.get('satiety', 0)
        if sid == 3907:
            opp = 1 - c.i
            opp_team = c.b.teams[opp]
            has_alive = any(
                c.g.memory[opp][idx].get('disi_locked') and opp_team.members[idx].hp > 0
                for idx in range(len(c.g.memory[opp]))
            )
            if not has_alive and opp_team.front.hp > 0:
                for m in c.g.memory[opp]:
                    m.pop('disi_locked', None)
                c.g.memory[opp][opp_team.active]['disi_locked'] = True
                c.u.change('闪避', 1)
            cleanse(c.u)
            c.heal(c.u.maximum * 40 // 100)
            c.extend_sustain('immune', 6)
            c.field('血月', 6, True)
            c.sustain('tanchi_active', 6)
        elif sid == 3908:
            c.power += 5 * sat
            if c.u.stages.get('攻击', 0) < 1:
                c.u.change('攻击', 1 - c.u.stages.get('攻击', 0), force=True, bypass_lock=True)
            c.field('血月', 4, True)
            if c.i != c.j:
                c.status('恐惧')
                opp = 1 - c.i
                is_locked = bool(c.g.memory[opp][c.b.teams[opp].active].get('disi_locked'))
                if c.g.selected[c.j] is not None:
                    c.delete(4 if is_locked else 3, slots=[c.g.selected[c.j]])
                c.restore(1, exclude=c.k)
                if not is_locked:
                    for idx in c.d.bench():
                        if c.g.memory[opp][idx].get('disi_locked'):
                            amt = min(200, c.d.members[idx].hp * 25 // 100)
                            if amt > 0:
                                c.d.members[idx].lose(amt)
                                c.heal(amt)
                            break
            else:
                c.restore(1, exclude=c.k)
        elif sid == 3909:
            if c.follow:
                if c.i != c.j and c.v.hp <= 100 and c.v.hp > 0:
                    c.strike(9999)
                return
            import rules215 as fx
            if c.i != c.j:
                for is_mag in (False, True):
                    if c.v.hp <= 0:
                        break
                    atk_v = fx.ability(c.u, c.p, '魔攻' if is_mag else '攻击')
                    def_v = fx.ability(c.v, c.q, '魔防' if is_mag else '防御')
                    dmg = min(150, max(1, (c.p.level * 2 // 5 + 2) * 70 * atk_v // max(1, def_v) // 50 + 2))
                    c.strike(dmg)
            c.heal(c.u.maximum * 20 // 100)
            c.extend_sustain('immune', 1)
            if c.i != c.j and c.u.hp * 10 > c.u.maximum * 7:
                c.delete(1)
            if c.first:
                c.l['dage_rev_turn'] = c.turn
            opp = 1 - c.i
            foe_sel = c.g.selected[opp]
            foe_pet = c.g.info(opp)[0]
            if foe_sel is not None and foe_pet.skills[foe_sel].category == '变化':
                restart_follow(c.l, c.k, 2)
        elif sid == 1112:
            if not c.follow:
                c.u.change('攻击', 1)
                c.sustain('tunyue_red', 1)
                if self._has_3907(c.p) and c.g.fields.weather.active:
                    old_board = c.g.board
                    cleared = False
                    for idx in (0, 1):
                        if c.g.board.sides[idx].kind == '天气':
                            c.g.board = c.g.board.clear('同类非锁定', idx)
                            if c.g.board != old_board:
                                c.g.expired = c.g.expired.clear('无条件', idx)
                                cleared = True
                    c.g.fields = project(c.g.board)
                    if cleared:
                        notify_board_change(c.g, old_board, 'clear')
                        c.power += 30
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 3908 and c.i != c.j and c.output > 0 and c.v.hp > 0:
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None and c.q.skills[foe_sel].category != '变化':
                c.strike(min(150, c.output * 35 // 100))

    def status_badges(self, game, side, slot, mem):
        sat = mem.get('satiety', 0)
        return [f'饱食度 {sat}'] if sat > 0 else []

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        return ['锁定'] if game.memory[foe_side][foe_slot].get('disi_locked') else []
