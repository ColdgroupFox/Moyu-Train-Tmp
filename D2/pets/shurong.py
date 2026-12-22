"""姝绒插件（血脉：拍照大师）。"""
from extensions214 import clear_board
from phases import restart_follow
from pets.base import PetPlugin, cleanse, reset


class ShurongPlugin(PetPlugin):
    name = '姝绒'
    default_skills = (3968, 3969, 3970, 3971)
    skill_pool = (3968, 3969, 3970, 3971)
    self_target_skills = frozenset({3968})
    independent_skills = {3969: ('效果',)}
    innate_immunities = frozenset({'束缚'})
    crest = (
        '#ffb8d9',
        '#7a3e65',
        'M10 15h6l3-4h10l3 4h6v21H10Zm14 5a6 6 0 1 0 0 12 6 6 0 0 0 0-12Z',
    )
    skill_tips = {
        '构图': '净化回 45% 血，6 回合免控；已拍场上对手任一技完美照片则 1 回合受任伤前先回 40 血且固伤-40；被动限伤 200、每张残影+2% 回血、非首发首招回血。',
        '对焦': '回 20% 血 2 回合免控；有天气则清并锁无天气 4 回合回至 30% 删全 1；敌招不同挂双损至换下；打完美/残影固伤；满幅多删 2。miss 仍 1 回合免控。',
        '抓拍': '1 回合免控删敌本招 3 PP；拍过对手完美追 40% 固伤，拍中本招必暴；>=2 完美+1 魔攻；>=2 残影回 60 血，>=4 残影降敌回血 40%。必中。',
        '茄子': '诅咒删全 1 回其他 1（敌连用同类多删 1）；无天气额外 2 回合且主动用专属技按构图/对焦/抓拍追加效果。必中。',
    }

    @staticmethod
    def _has_3968(pet):
        return any(s.sid == 3968 for s in getattr(pet, 'skills', ()))

    def on_enter_always(self, game, side, old, turn):
        pet, mem = game.info(side)
        loc = mem['local']
        loc['paper'] = 10
        if old is not None and self._has_3968(pet):
            loc['goutu_nonfirst_ready'] = True
        if pet.awake and mem.get('full_frame'):
            game.battle.teams[side].front.immune_down = True

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem['local']
        if pet.awake and mem.get('full_frame'):
            game.battle.teams[side].front.immune_down = True
        if loc.get('goutu', -1) >= game.turn:
            foe_pet, _ = game.info(1 - side)
            perfect = mem.get('perfect_photos', ())
            if any(s.sid in perfect for s in foe_pet.skills):
                loc['goutu_guard_turn'] = game.turn

    def on_exit(self, game, side, exiting_slot, pet, mem):
        tgt = mem.get('local', {}).get('duijiao_pressure_target')
        if tgt is not None:
            fs, fslot = tgt
            if game.battle.teams[fs].active == fslot:
                floc = game.memory[fs][fslot].get('local', {})
                floc['pressure'] = [row for row in floc.get('pressure', ()) if row != (3, '')]

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if mem.get('local', {}).get('goutu_guard_turn') == game.turn and fixed > 0:
            fixed = max(0, fixed - 40)
        return main, fixed, cap

    def on_segment_pre_hit(self, game, side, defender, mem, pre_events):
        if mem.get('local', {}).get('goutu_guard_turn') == game.turn:
            pre_events.append(dict(event='受击前回复', amount=game.heal(side, 40)))

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n > 0 and self._has_3968(defender):
            cap = 200 if cap is None else min(cap, 200)
        return n, cap

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if target_side == owner_side and self._has_3968(pet):
            blur = mem.get('blur_photos', 0)
            if blur > 0:
                return 2 * blur, 0, False
        if target_side == 1 - owner_side:
            if mem.get('local', {}).get('zhuapai_foe_heal_down', -1) >= game.turn:
                return 0, 40, False
        return 0, 0, False

    def on_attack_power(self, cast, hit_power):
        if not cast.follow and cast.p.awake and cast.m.get('full_frame') and cast.m.get('blur_photos', 0) > 0:
            cast.m['blur_photos'] -= 1
            hit_power += 100
            cast.restore(1, exclude=cast.k)
        return hit_power

    def skill_3968(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 45 // 100)
        c.extend_sustain('immune', 6)
        c.sustain('goutu', 6)
        perfect = c.m.get('perfect_photos', ())
        foe_pet = c.g.info(1 - c.i)[0]
        if any(s.sid in perfect for s in foe_pet.skills):
            c.l['goutu_guard_turn'] = c.turn

    def skill_3969(self, c):
        if not c.out['check']['hit']:
            c.extend_sustain('immune', 1)
            return
        has_field = bool(c.g.common_field())
        if has_field:
            clear_board(c.g, '无条件')
            c.field('锁定', 4)
            c.heal(c.u.maximum * 30 // 100)
            c.delete(1)
        else:
            c.heal(c.u.maximum * 20 // 100)
        c.extend_sustain('immune', 2)
        if c.i != c.j:
            foe_sel = c.g.selected[c.j]
            foe_prev = c.r.get('previous_cast')
            if foe_sel is not None and foe_prev is not None and foe_sel != foe_prev:
                prs = c.r.setdefault('pressure', [])
                if (3, '') not in prs:
                    prs.append((3, ''))
                c.l['duijiao_pressure_target'] = [c.j, c.d.active]
            p_cnt = len(c.m.get('perfect_photos', ()))
            b_cnt = c.m.get('blur_photos', 0)
            dmg = 30 * p_cnt + 15 * b_cnt
            if dmg > 0 and c.v.hp > 0:
                c.strike(dmg)
            if c.m.get('full_frame') and foe_sel is not None:
                c.delete(2, [foe_sel])

    def skill_3970(self, c):
        c.extend_sustain('immune', 1)
        foe_side = 1 - c.i
        foe_sel = c.g.selected[foe_side]
        foe_spec = c.g.info(foe_side)[0]
        if c.i != c.j and foe_sel is not None:
            c.delete(3, [foe_sel])
        perfect = c.m.get('perfect_photos', ())
        if len(perfect) >= 2:
            c.u.change('魔攻', 1)
        if foe_sel is not None and foe_spec.skills[foe_sel].sid in perfect:
            c.out['force_crit'] = True
        if any(s.sid in perfect for s in foe_spec.skills):
            c.l['_zhuapai_after'] = True
        blur = c.m.get('blur_photos', 0)
        if blur >= 2:
            c.heal(60)
        if blur >= 4:
            c.sustain('zhuapai_foe_heal_down', 1)

    def skill_3971(self, c):
        if c.i != c.j:
            c.status('诅咒')
            foe_sel = c.g.selected[c.j]
            foe_prev = c.r.get('previous_cast')
            same = foe_sel is not None and foe_prev is not None and foe_sel == foe_prev
            c.delete(2 if same else 1)
        if not c.follow:
            c.restore(1, exclude=c.k)
            if not c.g.fields.weather.active:
                restart_follow(c.l, c.k, 2)
        else:
            sel = c.l.get('selected')
            if sel is not None:
                sid = c.p.skills[sel].sid
                if sid == 3968:
                    c.power += 20 * len(c.m.get('perfect_photos', ()))
                elif sid == 3969 and c.i != c.j and c.v.hp > 0:
                    c.strike(min(150, c.v.maximum * 20 // 100))
                elif sid == 3970 and c.i != c.j and c.v.hp > 0:
                    reset(c.v, force=True, bypass_lock=True)

    def on_cast_after(self, c):
        if c.key == 3970 and c.l.pop('_zhuapai_after', False) and c.i != c.j and c.output > 0 and c.v.hp > 0:
            c.strike(min(200, c.output * 40 // 100))
        if not c.follow and c.l.pop('goutu_nonfirst_ready', False) and c.key != 3968 and c.u.hp > 0:
            p_cnt = len(c.m.get('perfect_photos', ()))
            c.heal(min(260, 50 + 80 * p_cnt))

    def on_cast_passive(self, c):
        if c.follow or not c.p.awake:
            return
        if c.s.category == '变化' and c.l.get('paper', 0) > 0:
            c.l['paper'] -= 1
            if c.m.get('full_frame'):
                c.m['blur_photos'] = min(6, c.m.get('blur_photos', 0) + 2)
            else:
                opp = 1 - c.i
                foe_sel = c.g.selected[opp]
                if foe_sel is not None:
                    sid = c.g.info(opp)[0].skills[foe_sel].sid
                    perfect = c.m.setdefault('perfect_photos', [])
                    if sid not in perfect and len(perfect) < 4:
                        perfect.append(sid)
                        if len(perfect) >= 4:
                            c.m['full_frame'] = True
                            c.m['blur_photos'] = min(6, c.m.get('blur_photos', 0) + 2)
                            c.u.immune_down = True
                    else:
                        c.m['blur_photos'] = min(6, c.m.get('blur_photos', 0) + 1)
        rem = c.l.get('paper', 0)
        if rem > 0 and c.u.hp > 0:
            c.g.heal(c.i, rem, source='真实回血')

    def status_badges(self, game, side, slot, mem):
        out = []
        p_cnt = len(mem.get('perfect_photos', ()))
        b_cnt = mem.get('blur_photos', 0)
        if p_cnt:
            out.append(f'完美 {p_cnt}')
        if b_cnt:
            out.append(f'残影 {b_cnt}')
        if mem.get('full_frame'):
            out.append('满幅')
        paper = mem.get('local', {}).get('paper', 0)
        if paper:
            out.append(f'相纸 {paper}')
        return out
