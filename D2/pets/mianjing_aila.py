"""眠境艾拉 (pet_id=3410) — 光/机械，双血脉：超频 (72) / 耀光 (129)。"""
from fractions import Fraction
from phases import restart_follow
from pets.base import PetPlugin, positive, cleanse, reset, reset_all
from rules28 import WEATHER


class MianjingAilaPlugin(PetPlugin):
    name = '眠境艾拉'
    crest = ('光', '机械', '超频')
    default_skills = (3920, 3921, 3922, 2985)
    skill_pool = (3920, 3921, 3922, 2985, 1753)
    default_talent = 72
    self_target_skills = frozenset({3920})
    repeat_skills = {3921: 1}

    skill_tips = {
        '量子壁垒': '净化回 45% 血，本回合后手伤降 30%；敌用火武土召铁壁 6 回合；6 回合免控令带乱码敌减疗且非必中无法命中、被抵抗强消正面；首格抽队友属性额外免负。',
        '乱码连袭': '至少连发 2 回合每回合赋敌 1 段乱码；首回合混乱回 150 血并强置己强化按数追固伤；次回合删全 1 恢复半数物攻，无场下次被抵抗否则追加 2 回合。必中。',
        '像素过山车': '任意天气召曙光 4 回合；抽属性回血，+1 物攻，受伤按敌物理/魔法+1 双防并禁回血 1 回合；删本回合 1 PP（有乱码+2 必中）并清场下乱码。',
        '精准射击': '回他技 1 PP；无强化+物攻删本回合 3 PP，有强化强置获盾；铁壁下波及 30%（上限 200），否则追 30% 固伤。必中。',
    }

    @staticmethod
    def _clear_foe_garble(game, side):
        for m in game.memory[1 - side]:
            m.pop('garble', None)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        self._clear_foe_garble(game, side)

    def on_ko(self, game, side, slot, pet, mem, emit):
        self._clear_foe_garble(game, side)

    def on_defend_dodge(self, cast):
        if (
            cast.r.get('liangzi_active', -1) >= cast.turn
            and cast.m.get('garble', 0) > 0
            and cast.s.targets_enemy
        ):
            return '必闪'
        return ''

    def on_attack_scale(self, cast):
        if not cast.p.awake:
            return
        if cast.p.talent_id == 72 and cast.s.element == '机械':
            cast.scale = cast.scale * 125 // 100
        elif cast.p.talent_id == 129 and cast.s.element == '光':
            cast.scale = cast.scale * 125 // 100

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if loc.get('liangzi_turn') == game.turn and n > 0:
            n = max(0, n * 70 // 100)
        return n, cap

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem.get('local', {})
        if fixed > 0 and loc.get('luanma_extra_red'):
            fixed = max(1, fixed - 30)
        return main, fixed, cap

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side != target_side and mem.get('local', {}).get('liangzi_active', -1) >= game.turn:
            foe_mem = game.info(target_side)[1]
            gb = foe_mem.get('garble', 0)
            if gb > 0:
                return 0, 3 * gb, False
        return 0, 0, False

    def on_attack_params(self, cast):
        params = {}
        if cast.l.pop('aila_next_resist', False):
            params['force_resist'] = True
        if cast.l.get('liangzi_active', -1) >= cast.turn and cast.l.get('liangzi_elem') and cast.s.element == '机械':
            params['skill_element'] = cast.l['liangzi_elem']
        return params

    def on_check_certain(self, cast, certain):
        if cast.key == 3922 and cast.n.get('garble', 0) > 0:
            return True
        return certain

    def on_foe_active_cast(self, cast, hit, owner_side):
        pet, mem = cast.g.info(owner_side)
        loc = mem['local']
        if loc.get('liangzi_turn') == cast.turn and cast.s.element in ('火', '武', '土'):
            cast.g.board.sides[owner_side]
            from extensions214 import cast_ground
            cast_ground(cast.g, owner_side, '铁壁', 6, cast.first)

    def on_skill(self, c, sid):
        if sid == 3920:
            cleanse(c.u)
            c.heal(c.u.maximum * 45 // 100)
            c.l['liangzi_turn'] = c.turn
            c.extend_sustain('immune', 6)
            c.sustain('liangzi_active', 6)
            if c.k == 0:
                cands = [
                    idx for idx in c.a.bench()
                    if c.g.spec[c.i][idx].types[0] not in ('机械', '光') and not c.g.spec[c.i][idx].types[0].startswith('神')
                ]
                if cands:
                    pick = c.g.rng.choice(cands)
                    c.l['liangzi_elem'] = c.g.spec[c.i][pick].types[0]
                    c.a.members[pick].change('命中', 1)
                    c.a.members[pick].change('命中', -1)
                c.sustain('negative', 6)
                c.u.immune_down = True
        elif sid == 3921:
            gb = min(5, c.n.get('garble', 0) + 1)
            c.n['garble'] = gb
            if not c.follow:
                c.status('混乱')
                c.heal(150)
                rec = min(5, reset_all(c.u, force=True))
                c.l['luanma_rec'] = rec
                c.l['luanma_extra_red'] = False
            else:
                c.delete(1)
                if not c.g.common_field():
                    c.l['aila_next_resist'] = True
                elif not c.l.get('luanma_extended'):
                    c.l['luanma_extended'] = True
                    c.l['luanma_extra_red'] = True
                    restart_follow(c.l, c.k, 2)
        elif sid == 3922:
            if c.g.common_field() in WEATHER:
                c.field('曙光', 4, True)
            if c.l.get('liangzi_active', -1) >= c.turn and c.l.get('liangzi_elem'):
                elems = {c.g.spec[c.i][idx].types[0] for idx in c.a.bench()}
                c.heal(min(120, 40 * len(elems)))
            if c.u.stages.get('攻击', 0) < 3:
                c.u.change('攻击', 1)
            if c.g.hurt[c.i] > 0:
                foe_sel = c.g.selected[c.j]
                if foe_sel is not None:
                    cat = c.q.skills[foe_sel].category
                    if cat == '物理' and c.u.stages.get('防御', 0) < 3:
                        c.u.change('防御', 1)
                    elif cat == '魔法' and c.u.stages.get('魔防', 0) < 3:
                        c.u.change('魔防', 1)
                c.r['blocked'] = max(c.r.get('blocked', -1), c.turn)
            del_pp = 3 if c.n.get('garble', 0) > 0 else 1
            if c.g.selected[c.j] is not None:
                c.delete(del_pp, slots=[c.g.selected[c.j]])
            for idx in c.d.bench():
                fmem = c.g.memory[c.j][idx]
                if fmem.get('garble', 0) > 0:
                    fmem['garble'] = 0
                    c.d.members[idx].change('防御', -1)
                    c.d.members[idx].change('魔防', -1)
                    c.d.members[idx].lose(min(max(0, c.d.members[idx].hp - 1), 80))
        elif sid == 2985:
            c.restore(1, exclude=c.k)
            if not c.u.stages:
                gain = min(3, 1 + sum(positive(c.v).values()) // 2)
                c.u.change('攻击', gain)
                if c.g.selected[c.j] is not None:
                    c.delete(3, slots=[c.g.selected[c.j]])
            else:
                abs_sum = reset_all(c.u, force=True)
                c.u.shield = min(300, 50 + 75 * abs_sum)
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.l.get('liangzi_active', -1) >= c.turn and c.s.category != '变化' and c.output > 0:
            if Fraction(c.out.get('relation', '1')) < 1:
                if positive(c.v):
                    reset(c.v, force=True)
                else:
                    c.v.change('防御', -1, force=True)
        if c.key == 3921:
            if c.follow and c.k not in c.l.get('follow', ()) and c.l.get('luanma_rec', 0) > 0:
                c.u.change('攻击', c.l['luanma_rec'] // 2)
            rec = c.l.get('luanma_rec', 0)
            if rec > 0 and c.v.hp > 0:
                c.strike(30 * rec)
        elif c.key == 2985 and c.output > 0:
            if c.g.common_field() == '铁壁':
                c.splash(min(200, c.output * 30 // 100))
            elif c.v.hp > 0:
                c.strike(c.output * 30 // 100)

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        gb = game.memory[foe_side][foe_slot].get('garble', 0)
        return [f'乱码 {gb}'] if gb > 0 else []
