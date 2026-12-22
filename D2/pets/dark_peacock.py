"""暗黑孔雀女王 (pet_id=2825) — 恶魔，单血脉：暗黑之源 (26)。"""
from pets.base import PetPlugin, positive, cleanse, reset


class DarkPeacockPlugin(PetPlugin):
    name = '暗黑孔雀女王'
    crest = ('恶魔', '暗黑之源', '暗羽')
    default_skills = (2481, 2482, 2484, 2483)
    skill_pool = default_skills
    self_target_skills = frozenset({2481})
    repeat_skills = {2482: 4}

    skill_tips = {
        '死亡凋零': '为最少 PP 技能回（负面等级总数）PP，净化回 50% 血，低于 1 级物防置 1，7 回合免异常与负面；首回合召暗黑城 8 回合（失败+1 魔防）。',
        '暗黑之眼': '命中连发 5 回合：每回合追固伤并删本回合与上回合各 1 PP；首回合恐惧召血月 5 回合 2 回合免控；后续依召唤/免疫/减强项回血或增伤(25%受击)或为光明孔雀女王回 PP。miss 无效。',
        '蔽日长翎': '非血月召血月 3 回合（失败删最近 3 PP 并按实际删量*20 增威）；血月下依剩余回合删全 2 PP 或删全 1 PP 并回 50% 威伤。必中。',
    }

    def on_cast_passive(self, c):
        if c.p.awake and c.u.hp > 0 and not any(v < 0 for v in c.u.stages.values()):
            c.u.change('攻击', -1, force=True)

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if defender.awake:
            front = game.battle.teams[side].front
            neg_atk = max(0, -front.stages.get('攻击', 0))
            neg_other = min(2, sum(-v for k, v in front.stages.items() if k != '攻击' and v < 0))
            pos_sum = sum(positive(front).values())
            pct = max(0, min(80, 30 * neg_atk + 25 * neg_other - 5 * pos_sum))
            if pct > 0:
                n = max(0, n * (100 - pct) // 100)
        return n, cap

    def on_cast_miss(self, c):
        if c.key == 2482 and not c.follow:
            c.l['follow'] = [x for x in c.l.get('follow', []) if x != c.k]

    def on_skill(self, c, sid):
        if sid == 2481:
            neg_levels = sum(-v for v in c.u.stages.values() if v < 0)
            if neg_levels > 0:
                min_idx = min(range(len(c.own)), key=lambda idx: (c.own[idx], idx))
                c.restore(neg_levels, slots=[min_idx])
            cleanse(c.u)
            c.heal(c.u.maximum * 50 // 100)
            c.extend_sustain('immune', 7)
            c.sustain('negative', 7)
            c.u.immune_down = True
            cur_df = c.u.stages.get('防御', 0)
            if cur_df < 1:
                c.u.change('防御', 1 - cur_df, force=True)
            if not c.follow and not c.field('暗黑城', 8):
                c.u.change('魔防', 1)
        elif sid == 2482:
            if not c.follow:
                if c.i != c.j:
                    res = c.g.apply_status(c.j, '恐惧', source=c.i)
                    c.log('恐惧', result=res)
                    c.l['dark_eye_fear_imm'] = (res == '免疫')
                c.l['dark_eye_field_fail'] = not c.field('血月', 5)
                c.extend_sustain('immune', 2)
                c.l['dark_eye_prev_stage_cnt'] = len(c.u.stages)
            pos_sum = sum(positive(c.u).values())
            dmg = 0
            if c.i != c.j:
                dmg = c.v.maximum // 7 + 5 * pos_sum
                if c.follow and c.l.get('dark_eye_fear_imm'):
                    dmg += c.g.last_hurt[c.i] * 25 // 100
                dmg = min(200, dmg)
                if dmg > 0 and c.v.hp > 0:
                    c.strike(dmg)
                if c.g.selected[c.j] is not None:
                    c.delete(1, slots=[c.g.selected[c.j]])
                foe_prev = c.r.get('previous_cast')
                if foe_prev is not None:
                    c.delete(1, slots=[foe_prev])
            if c.follow:
                if c.l.get('dark_eye_field_fail') and dmg > 0 and c.u.hp > 0:
                    c.heal(dmg * 60 // 100)
                cur_cnt = len(c.u.stages)
                prev_cnt = c.l.get('dark_eye_prev_stage_cnt', cur_cnt)
                c.l['dark_eye_prev_stage_cnt'] = cur_cnt
                if prev_cnt - cur_cnt >= 3:
                    for idx, m in enumerate(c.a.members):
                        if m.hp > 0 and c.g.spec[c.i][idx].name == '光明孔雀女王':
                            c.g.change_pp(c.i, 1, member=idx)
        elif sid == 2484:
            if c.g.fields.weather.active != '血月':
                if not c.field('血月', 3) and c.i != c.j and c.last is not None:
                    changes = c.g.change_pp(c.j, -3, slots=[c.last]) or {}
                    actual = sum(max(0, -r['actual']) for r in changes.values())
                    c.power += 20 * actual
            if c.g.fields.weather.active == '血月':
                left = c.g.fields.weather.rounds
                if left > 3:
                    if c.i != c.j:
                        c.delete(2)
                    c.l['biri_heal_after'] = False
                else:
                    if c.i != c.j:
                        c.delete(1)
                    c.l['biri_heal_after'] = True
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 2484 and c.l.pop('biri_heal_after', False) and c.output > 0 and c.u.hp > 0:
            c.heal(c.output // 2)
