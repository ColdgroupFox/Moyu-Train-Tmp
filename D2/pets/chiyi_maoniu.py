"""赤翼牦牛（3238）宠物插件。"""
from pets.base import PetPlugin, cleanse, positive, reset


class ChiyiMaoniuPlugin(PetPlugin):
    name = '赤翼牦牛'
    default_skills = (3438, 3439, 3440, 3441)
    skill_pool = (3438, 3439, 3440, 3441)
    self_target_skills = frozenset({3438})
    crest = ('#ef5b36', '#65b7e8', 'M12 10l12 8 12-8v18l-12 10-12-10z')
    skill_tips = {
        '纳火斩勘': '净化回血（200+10%*怒火），免疫异常召暴晒 6 回合；期间双防视降 30%、威伤 +30%、受火/神火威伤 +30%、免疫百分比减疗。',
        '焰影逐日': '免疫异常 1 回合，倒置自身负面，删全技 1 PP 回他技 1 PP，后手获 20% 怒火；焰影 >=1 +1 物攻追固伤，>=2 召暴晒 3 回合（失败删 PP +1 防速）。必中。',
        '焚云炽翼': '删最近 3 PP，先手追 30% 固伤（上限 120）获怒火；重置敌正面（怒火满强制）并强降自身半数双防。必中。',
        '烜角穿魂': '按怒火增威（上限 100）；未受击召暴晒 3 回合；血低于敌 +1 物攻；恐惧并净化自身（成功获怒火回全技 1 PP）；强重置除双攻外正面并强降敌同类。miss 无效。',
    }

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if defender.awake and getattr(game, '_segment_power', False):
            cap = 150 if cap is None else min(cap, 150)
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        if defender.awake and getattr(game, '_segment_power', False):
            excess = max(0, result.get('output', result.get('after_shield', 0)) - 150)
            if excess > 0:
                front = game.battle.teams[side].front
                mem['nuhuo'] = min(front.maximum, mem.get('nuhuo', 0) + excess)

    def on_defend_params(self, cast):
        if cast.r.get('nahuo', -1) >= cast.turn:
            return {'def_pct': 70}
        return {}

    def on_attack_scale(self, cast):
        if cast.l.get('nahuo', -1) >= cast.turn:
            cast.scale = cast.scale * 130 // 100

    def on_defend_scale(self, cast):
        if cast.r.get('nahuo', -1) >= cast.turn and cast.s.element in ('火', '神火'):
            cast.scale = cast.scale * 130 // 100

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if target_side == owner_side and mem.get('local', {}).get('nahuo', -1) >= game.turn:
            return 0, 0, True
        return 0, 0, False

    def on_cast_before_script(self, cast, hit):
        if cast.p.awake and not cast.follow and cast.s.power > 0:
            if cast.l.get('previous_cast') == cast.k:
                nh = cast.m.get('nuhuo', 0)
                spent = min(120, nh * 25 // 100)
                if spent > 0:
                    cast.m['nuhuo'] = nh - spent
                    if cast.i != cast.j and cast.v.hp > 0:
                        cast.strike(spent)

    def on_cast_passive(self, cast):
        if not cast.p.awake or cast.follow or cast.u.hp <= 0 or cast.s.power <= 0:
            return
        nh = cast.m.get('nuhuo', 0)
        if nh >= cast.u.maximum:
            yy = cast.m.get('yanying', 0)
            if yy == 0:
                cast.m['yanying'] = 1
                cast.u.change('攻击', 1)
                cast.u.change('速度', 1)
            elif yy < 4:
                cast.u.shield = max(cast.u.shield, 50 * yy)
                cast.m['yanying'] = min(4, yy + 1)
            if cast.m.get('yanying', 0) >= 4:
                spent = cast.m.get('nuhuo', 0)
                cast.m['nuhuo'] = 0
                cast.m['yanying'] = 0
                from segments import segment
                if cast.i != cast.j and cast.v.hp > 0 and spent > 0:
                    r0 = segment(cast.g, cast.j, spent, source=cast.i, enemy_skill=False)
                    if r0.get('output'):
                        cast.g.recover(True, cast.j)
                if cast.u.hp > 0 and spent > 0:
                    r1 = segment(cast.g, cast.i, spent, source=cast.i, enemy_skill=False)
                    if r1.get('output'):
                        cast.g.recover(False, cast.i)
                if cast.i != cast.j:
                    cast.splash(200)
        rem_nh = cast.m.get('nuhuo', 0)
        if rem_nh >= 10 and cast.u.hp > 0:
            cast.heal(rem_nh // 10)

    def skill_3438(self, c):
        cleanse(c.u)
        c.heal(200 + c.m.get('nuhuo', 0) * 10 // 100)
        c.extend_sustain('immune', 6)
        c.sustain('nahuo', 6)
        c.field('暴晒', 6, True)

    def skill_3439(self, c):
        c.extend_sustain('immune', 1)
        for k, v in list(c.u.stages.items()):
            if v < 0:
                c.u.change(k, mode='invert', force=True)
        if c.i != c.j:
            c.delete(1)
        c.restore(1, exclude=c.k)
        if not c.first:
            c.m['nuhuo'] = min(c.u.maximum, c.m.get('nuhuo', 0) + c.u.maximum * 20 // 100)
        yy = c.m.get('yanying', 0)
        if yy >= 1:
            c.u.change('攻击', 1)
            if c.i != c.j and c.v.hp > 0:
                c.strike(40 + 20 * yy)
        if yy >= 2:
            if not c.field('暴晒', 3, True):
                if c.i != c.j:
                    c.delete(1)
                c.u.change('防御', 1)
                c.u.change('速度', 1)

    def skill_3440(self, c):
        if c.i != c.j and c.last is not None:
            c.delete(3, [c.last])
        if c.first:
            c.l['fenyun_after'] = True
        full = c.m.get('nuhuo', 0) >= c.u.maximum
        if c.i != c.j:
            rst = reset(c.v, full)
            if rst > 0:
                drop = (rst + 1) // 2
                if drop > 0:
                    c.u.change('防御', -drop, force=True)
                    c.u.change('魔防', -drop, force=True)

    def skill_3441(self, c):
        c.power += min(100, c.m.get('nuhuo', 0) * 20 // 100)
        if c.g.hurt[c.i] == 0:
            c.field('暴晒', 3, True)
        if c.u.hp < c.b.teams[1 - c.i].front.hp:
            c.u.change('攻击', 1)
        if c.i != c.j:
            c.status('恐惧')
        bt = len(c.u.ticks)
        bn = sum(1 for v in c.u.stages.values() if v < 0)
        cleanse(c.u)
        pur_cnt = max(0, bt - len(c.u.ticks)) + max(0, bn - sum(1 for v in c.u.stages.values() if v < 0))
        if pur_cnt > 0:
            c.m['nuhuo'] = min(c.u.maximum, c.m.get('nuhuo', 0) + 30 * pur_cnt)
            c.restore(1)
        for k, v in list(positive(c.u).items()):
            if k not in ('攻击', '魔攻'):
                row = c.u.change(k, mode='reset', force=True)
                if row['new'] < row['old'] and c.i != c.j:
                    c.v.change(k, -1, force=True)

    def on_cast_after(self, cast):
        if cast.l.pop('fenyun_after', False) and cast.output > 0:
            amt = min(120, cast.output * 20 // 100 + cast.u.hp * 10 // 100)
            if amt > 0:
                if cast.i != cast.j and cast.v.hp > 0:
                    cast.strike(amt)
                cast.m['nuhuo'] = min(cast.u.maximum, cast.m.get('nuhuo', 0) + amt)

    def status_badges(self, game, side, slot, mem):
        badges = []
        nh = mem.get('nuhuo', 0)
        yy = mem.get('yanying', 0)
        if nh:
            badges.append(f'怒火 {nh}')
        if yy:
            badges.append(f'焰影 {yy}')
        if mem.get('local', {}).get('nahuo', -1) >= game.turn:
            badges.append('免疫异常')
        return badges
