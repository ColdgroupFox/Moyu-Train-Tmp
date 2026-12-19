"""艾瑟丽贝 (pet_id=2427) — 火/武，单血脉：烈焰 (5)。"""
from pets.base import PetPlugin, cleanse, reset
from segments import segment


class AiselibeiPlugin(PetPlugin):
    name = '艾瑟丽贝'
    crest = ('火', '武', '烈焰')
    default_skills = (1805, 1808, 1807, 1806)
    self_target_skills = frozenset({1805})
    repeat_skills = {1808: 3}

    skill_tips = {
        '舞火流风': '净化获 1 回合必闪，5 回合免控免负面；每回合按存活/阵亡队友回血追固伤并赋敌 1 层火舞；首回合按阵亡比召化境或暴晒（失败+1 物攻）。',
        '天地同寿': '连发 4 回合：前 3 回合按基础物攻与火舞打固伤回 1/3 血并删最近 2 PP；末回合按火舞爆发固伤与波及后自身受 9999 固伤。必中。',
        '剑胆琴心': '净化自身，恐惧并消敌正面；按火舞层数+物攻与回其他技 PP，随后赋敌 1 层火舞。必中。',
        '长虹逐日': '舞火流风 PP<=2 时删敌上回合技能 3 PP；威力后按火舞层数追加多段 20% 敌已损精力固伤。必中。',
    }

    def on_attack_scale(self, cast):
        if cast.p.awake and cast.s.element == '火':
            cast.scale = cast.scale * 125 // 100

    @staticmethod
    def _wuhuo_tick(game, side):
        opp = 1 - side
        team = game.battle.teams[side]
        foe_team = game.battle.teams[opp]
        alive_mates = len(team.bench())
        dead_mates = sum(1 for idx, m in enumerate(team.members) if idx != team.active and m.hp <= 0)
        if alive_mates > 0:
            game.heal(side, 35 * alive_mates)
        if foe_team.front.hp > 0:
            dmg = min(120, 30 * dead_mates)
            if dmg > 0:
                segment(game, opp, dmg, source=side, skill_element='火', enemy_skill=True)
            foe_loc = game.info(opp)[1]['local']
            foe_loc['fire_dance'] = foe_loc.get('fire_dance', 0) + 1

    def on_duration_tick(self, game, side, pet, mem, key, left_after, slot, emit):
        if key == 'wuhuo_loop' and game.battle.teams[side].front.hp > 0:
            self._wuhuo_tick(game, side)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'wuhuo_loop' and game.battle.teams[side].front.hp > 0:
            self._wuhuo_tick(game, side)

    def on_skill(self, c, sid):
        opp = 1 - c.i
        if sid == 1805:
            cleanse(c.u)
            c.sustain('dodge', 1)
            c.extend_sustain('immune', 5)
            c.sustain('negative', 5)
            c.u.immune_down = True
            self._wuhuo_tick(c.g, c.i)
            c.sustain('wuhuo_loop', 4)
            if not c.follow:
                own_dead = sum(1 for m in c.a.members if m.hp <= 0)
                foe_dead = sum(1 for m in c.g.battle.teams[opp].members if m.hp <= 0)
                if own_dead <= foe_dead:
                    ok = c.field('化境', 6)
                else:
                    ok = c.field('暴晒', 6, True)
                if not ok:
                    c.u.change('攻击', 1)
        elif sid == 1808:
            is_last = c.follow and c.k not in c.l.get('follow', ())
            fd = c.r.get('fire_dance', 0)
            if not is_last:
                dmg = c.p.attack * 15 * (1 + fd // 3) // 100
                if dmg > 0 and c.v.hp > 0:
                    c.strike(dmg)
                    c.heal(dmg // 3)
                if c.last is not None:
                    c.delete(2, slots=[c.last])
            else:
                dmg = c.p.attack * 35 * (1 + fd) // 100
                sp = c.p.attack * 15 * (1 + fd) // 100
                if dmg > 0 and c.v.hp > 0:
                    c.strike(dmg)
                if sp > 0:
                    c.splash(sp)
                segment(c.g, c.i, 9999, source=c.i, skill_element='火', enemy_skill=False)
                c.g.recover(False, c.i)
        elif sid == 1807:
            cleanse(c.u)
            c.status('恐惧')
            reset(c.v, force=False)
            fd = c.r.get('fire_dance', 0)
            step = 1 + fd // 3
            c.u.change('攻击', step)
            c.restore(step, exclude=c.k)
            c.r['fire_dance'] = fd + 1
        elif sid == 1806:
            wuhuo_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 1805), None)
            if wuhuo_slot is not None and c.own[wuhuo_slot] <= 2:
                prev_slot = c.r.get('previous_cast')
                if prev_slot is not None:
                    c.delete(3, slots=[prev_slot])
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 1806 and c.v.hp > 0:
            fd = c.r.get('fire_dance', 0)
            segs = 1 + fd // 3
            for _ in range(segs):
                if c.v.hp <= 0:
                    break
                dmg = (c.v.maximum - c.v.hp) * 20 // 100
                if dmg > 0:
                    c.strike(dmg)

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        fd = game.memory[foe_side][foe_slot].get('local', {}).get('fire_dance', 0)
        return [f'火舞 {fd}'] if fd > 0 else []
