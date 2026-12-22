"""寂夜魔王 (pet_id=2980) — 恶魔，单血脉：护国魔戟 (35)。"""
from fractions import Fraction
from pets.base import PetPlugin, positive, cleanse, reset, is_negative_immune


class JiyeMowangPlugin(PetPlugin):
    name = '寂夜魔王'
    crest = ('恶魔', '魔戟', '血之传承')
    default_skills = (2710, 2711, 2712, 2713)
    skill_pool = default_skills
    self_target_skills = frozenset({2710})

    skill_tips = {
        '寂愁不寐': '净化回 60% 血，6 回合免控免负并召暗黑城环境；期间任意伤降低（25%+2%*血之传承）。',
        '堕魂冥焰': '恐惧/重置敌正面（失败删全 1，双失败再删 1）；按双方正面与空 PP 数追固伤；受过伤 3 回合免控并致盲敌 3 次，否则降敌回血并在受后手首次伤后回 25% 已损。必中。',
        '漆骨生花': '召血月 4 回合，威力后追固伤；删最近 2/3 PP；低血自回否则为队友回血；对新目标增威并+1 血之传承。3 传承必中。',
        '呼星唤魅': '+1 物攻（上限 2），威力后追固伤并 80% 波及与 100% 刷盾；回其他 1 PP，按条件删全 1 PP；对新目标必中、额外删全 1 并+1 传承。',
    }

    def on_exit(self, game, side, exiting_slot, pet, mem):
        # all.json 标注「非首次登场时置 2（2024-09-20，疑似BUG）」，不复刻疑似 BUG，按正常规则减半。
        cur = mem.get('blood_legacy', 0)
        if cur > 0:
            mem['blood_legacy'] = cur - (cur // 2)

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if loc.get('jichou_active', -1) >= game.turn:
            lg = mem.get('blood_legacy', 0)
            n = max(0, n * (100 - (25 + 2 * lg)) // 100)
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.get('local', {})
        if loc.get('duohun_heal_turn') == game.turn and result.get('output', 0) > 0:
            loc.pop('duohun_heal_turn', None)
            front = game.battle.teams[side].front
            if front.hp > 0:
                game.heal(side, (front.maximum - front.hp) * 25 // 100)

    def on_attack_power(self, cast, hit_power):
        if cast.p.awake:
            lg = cast.m.get('blood_legacy', 0)
            pos_cnt = sum(positive(cast.u).values())
            inc = 10 * max(0, lg - pos_cnt)
            if inc > 0:
                if not positive(cast.b.teams[1 - cast.i].front):
                    inc = inc * 150 // 100
                if cast.g.fields.weather.active != '血月':
                    inc = inc * 120 // 100
                hit_power += inc
        return hit_power

    def on_check_certain(self, cast, certain):
        lg = cast.m.get('blood_legacy', 0)
        if cast.key == 2712 and lg >= 3:
            return True
        if cast.key == 2713 and (lg >= 5 or not cast.g.info(1 - cast.i)[1].get('jiye_seen_2713')):
            return True
        return certain

    def on_skill(self, c, sid):
        lg = c.m.get('blood_legacy', 0)
        if sid == 2710:
            cleanse(c.u)
            c.heal(c.u.maximum * 60 // 100)
            c.extend_sustain('immune', 6)
            c.sustain('negative', 6)
            c.u.immune_down = True
            c.sustain('jichou_active', 6)
            c.field('暗黑城', 6)
        elif sid == 2711:
            if c.i != c.j:
                res_f = c.g.apply_status(c.j, '恐惧', source=c.i)
                c.log('恐惧', result=res_f)
                f_fail = (res_f == '免疫')
                if f_fail:
                    c.delete(1)
                foe_pos_before = sum(positive(c.v).values())
                reset(c.v, force=False)
                r_fail = foe_pos_before > 0 and any(v > 0 for v in c.v.stages.values())
                if r_fail:
                    c.delete(1)
                if f_fail and r_fail:
                    c.delete(1)
                own_pos = sum(positive(c.u).values())
                own_empty = sum(1 for pp in c.own if pp <= 0)
                foe_empty = sum(1 for pp in c.g.pp[c.j][c.d.active] if pp <= 0)
                dmg = (75 * min(2, own_pos + own_empty)
                       + 75 * (foe_pos_before + foe_empty)
                       + c.g.rng.randint(20, 50))
                if c.v.hp > 0:
                    c.strike(dmg)
            if c.g.hurt[c.i] > 0:
                c.extend_sustain('immune', 3)
                if c.i != c.j:
                    foe_sel = c.g.selected[c.j]
                    if foe_sel is not None:
                        blind = c.n.setdefault('blind', {})
                        blind[str(foe_sel)] = 3
            else:
                if c.i != c.j:
                    c.v.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 15 + 5 * lg, 3 if c.first else 4)
                c.l['duohun_heal_turn'] = c.turn
        elif sid == 2712:
            c.field('血月', 4)
            if c.i != c.j:
                if not c.n.get('jiye_seen_2712'):
                    c.power += 15 * max(0, 3 - lg)
                    c.m['blood_legacy'] = min(5, lg + 1)
                    c.n['jiye_seen_2712'] = True
                imm_neg = is_negative_immune(c.v, c.r, c.turn)
                has_pos = bool(positive(c.v))
                has_any = bool(c.v.stages)
                if c.last is not None:
                    if not imm_neg and has_any:
                        c.delete(3, slots=[c.last])
                    elif not imm_neg or not has_pos:
                        c.delete(2, slots=[c.last])
            if c.u.hp * 10 <= c.u.maximum * 3:
                c.heal((c.u.maximum - c.u.hp) * 30 // 100 + 20 * lg)
                c.l['qigu_team_heal'] = False
            else:
                c.l['qigu_team_heal'] = True
        elif sid == 2713:
            if c.u.stages.get('攻击', 0) < 2:
                c.u.change('攻击', 1)
            c.restore(1, exclude=c.k)
            if c.i != c.j:
                imm_neg = is_negative_immune(c.v, c.r, c.turn)
                if not imm_neg or not positive(c.v):
                    c.delete(1)
                if not c.n.get('jiye_seen_2713'):
                    c.n['jiye_seen_2713'] = True
                    c.delete(1)
                    c.m['blood_legacy'] = min(5, lg + 1)

    def on_cast_after(self, c):
        lg = c.m.get('blood_legacy', 0)
        if c.key == 2712:
            if c.l.pop('qigu_team_heal', False) and c.output > 0:
                amt = c.output * 30 // 100 + 20 * lg
                for idx in c.a.bench():
                    c.a.members[idx].heal(amt)
            if c.i != c.j and c.v.hp > 0:
                c.strike(20 + 15 * lg)
        elif c.key == 2713 and c.i != c.j and c.v.hp > 0:
            rel_eff = 20 if Fraction(c.out.get('relation', '1')) < 1 else 15
            dmg = min(150, c.v.hp * rel_eff // 100 + 10 * lg)
            c.strike(dmg)
            c.splash(dmg * 80 // 100)
            if c.u.hp > 0:
                c.u.shield = dmg
        if not c.follow and c.i != c.j and c.p.awake and c.s.category != '变化' and c.output > 0 and c.v.hp > 0:
            cf = c.g.common_field()
            pct = 10 + lg + (5 if cf in ('血月', '暗黑城') else 0)
            if c.v.hp * 100 < c.v.maximum * pct:
                c.strike(9999)
                c.delete(1)
                c.restore(1)
                cur_lg = c.m.get('blood_legacy', 0)
                c.m['blood_legacy'] = cur_lg - (cur_lg // 2)
            else:
                c.m['blood_legacy'] = min(5, c.m.get('blood_legacy', 0) + 1)
                c.status('诅咒')
                cur_lg = c.m.get('blood_legacy', 0)
                if cur_lg > 0 and c.u.hp > 0:
                    c.g.heal(c.i, cur_lg, source='真实回血')

    def status_badges(self, game, side, slot, mem):
        lg = mem.get('blood_legacy', 0)
        return [f'血之传承 {lg}'] if lg > 0 else []
