"""天极圣雷王 (pet_id=2549) — 电，无血脉。"""
from pets.base import PetPlugin, cleanse, reset_all


class TianjiLeiwangPlugin(PetPlugin):
    name = '天极圣雷王'
    crest = ('电', '圣雷', '天极圣雷王')
    talent_override = ('无血脉', 0)
    default_skills = (2042, 2043, 2044, 2045)
    self_target_skills = frozenset({2042})
    repeat_skills = {2045: 2}
    independent_skills = {2045: ('效果',)}

    skill_tips = {
        '势崩江河': '净化回血（上限 600），5 回合免控免负面；首回合召雷暴 6 回合（失败+1 物攻）；按电系与非电系队友数增威删敌最近 3 PP 或 5 回合刷新护盾。',
        '轻雷霁光': '回 20% 血（上限 600），2 回合免控且威力伤降 60%；穿锁重置自身 1 项正面与敌全正负面追 60*等级固伤，敌无强化回本技 2 PP，己无正面回全队血。必中。',
        '罅云揽星': '删敌全技 PP，有异常负面加删 1 PP 并净化倒置；雷暴增威 30% 威力后+1 物攻且 PP<=6 回其他 1 PP，否则再加删 1 PP 威力后追 80% 固伤并回其他 1 PP。必中。',
        '青霜流虹': '连发 3 回合：首回合恐惧，前 2 回合追固伤；末回合按电系与非电系队友数全队+1 双攻回血回 PP，或打 100 固伤回血并波及 180 回队友血。末回合 miss 仍生效。',
    }

    @staticmethod
    def _elec_counts(game, side):
        team = game.battle.teams[side]
        elec = 0
        non_elec = 0
        for idx in range(len(team.members)):
            if idx != team.active:
                if '电' in game.spec[side][idx].types:
                    elec += 1
                else:
                    non_elec += 1
        return elec, non_elec

    def on_attack_scale(self, cast):
        if cast.l.get('shibeng_up', -1) >= cast.turn:
            cast.scale = cast.scale * (100 + cast.l.get('shibeng_up_pct', 0)) // 100

    def on_defend_scale(self, cast):
        if cast.r.get('qinglei_red', -1) >= cast.turn:
            cast.scale = cast.scale * 40 // 100

    def on_duration_tick(self, game, side, pet, mem, key, left_after, slot, emit):
        if key == 'shibeng_shield':
            sh = mem.get('local', {}).get('shibeng_shield_amt', 0)
            if sh > 0 and game.battle.teams[side].front.hp > 0:
                game.battle.teams[side].front.shield = sh

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'shibeng_shield':
            sh = mem.get('local', {}).get('shibeng_shield_amt', 0)
            if sh > 0 and game.battle.teams[side].front.hp > 0:
                game.battle.teams[side].front.shield = sh

    def on_skill(self, c, sid):
        opp = 1 - c.i
        if sid == 2042:
            cleanse(c.u)
            heal_amt = max(0, min(600, c.u.maximum * 50 // 100 - c.u.shield))
            if heal_amt > 0:
                c.heal(heal_amt)
            c.extend_sustain('immune', 5)
            c.sustain('negative', 5)
            c.u.immune_down = True
            if not c.follow:
                if not c.field('雷暴', 6, True):
                    c.u.change('攻击', 1)
            elec, non_elec = self._elec_counts(c.g, c.i)
            if elec > non_elec:
                c.l['shibeng_up_pct'] = max(0, 10 * (5 - non_elec))
                c.sustain('shibeng_up', 5)
                foe_last = c.g.info(opp)[1]['local'].get('last')
                if foe_last is not None:
                    c.g.change_pp(opp, -3, slots=[foe_last])
            else:
                sh = c.u.maximum * (15 + 5 * elec) // 100
                c.u.shield = sh
                c.l['shibeng_shield_amt'] = sh
                c.sustain('shibeng_shield', 4)
        elif sid == 2043:
            c.heal(min(600, c.u.maximum * 20 // 100))
            c.extend_sustain('immune', 2)
            c.sustain('qinglei_red', 2)
            own_reset_ok = False
            for stat in ('魔防', '防御', '速度', '魔攻', '攻击'):
                if c.u.stages.get(stat, 0) > 0:
                    c.u.change(stat, mode='reset', force=True, rule='穿锁')
                    own_reset_ok = True
                    break
            foe_abs = sum(abs(v) for v in c.v.stages.values())
            reset_all(c.v, force=True, rule='穿锁')
            if foe_abs > 0:
                c.strike(60 * foe_abs)
            elif sum(c.own) > 0:
                c.restore(2, slots=[c.k])
            if not own_reset_ok:
                elec, _ = self._elec_counts(c.g, c.i)
                if elec > 0:
                    amt = c.u.maximum * 20 * elec // 100
                    for idx in c.a.bench():
                        c.a.members[idx].heal(amt)
        elif sid == 2044:
            del_pp = 1
            has_bad = bool(c.u.ticks) or any(v < 0 for v in c.u.stages.values())
            if has_bad:
                del_pp += 1
                if '睡眠' in c.u.ticks:
                    c.u.deep_sleep = False
                c.u.ticks.clear()
                for k, v in list(c.u.stages.items()):
                    if v < 0:
                        c.u.change(k, mode='invert')
            if c.g.common_field() == '雷暴':
                c.power = c.power * 130 // 100
                c.delete(del_pp)
            else:
                del_pp += 1
                c.delete(del_pp)
        elif sid == 2045:
            is_last = c.follow and c.k not in c.l.get('follow', ())
            if not c.out['check']['hit'] and not is_last:
                return
            if not c.follow:
                c.status('恐惧')
            if not is_last:
                cnt = sum(1 for v in c.u.stages.values() if v != 0)
                c.strike(min(100, 50 + 25 * cnt))
            else:
                elec, non_elec = self._elec_counts(c.g, c.i)
                if elec >= non_elec:
                    c.u.change('攻击', 1)
                    c.u.change('魔攻', 1)
                    for idx in c.a.bench():
                        mate = c.a.members[idx]
                        mate.change('攻击', 1)
                        mate.change('魔攻', 1)
                        if '电' in c.g.spec[c.i][idx].types and elec > 0:
                            mate.heal(mate.maximum * 20 * elec // 100)
                    elec_bench = [idx for idx in c.a.bench() if '电' in c.g.spec[c.i][idx].types]
                    if elec_bench:
                        tgt = min(elec_bench, key=lambda idx: (c.a.members[idx].hp, idx))
                        c.g.change_pp(c.i, 1, member=tgt)
                else:
                    if c.v.hp > 0:
                        c.strike(100)
                    c.heal(100)
                    c.splash(180)
                    for idx in c.a.bench():
                        c.a.members[idx].heal(180)
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 2044:
            if c.g.common_field() == '雷暴':
                if c.output > 0:
                    c.u.change('攻击', 1)
                if c.own[c.k] <= 6:
                    c.restore(1, exclude=c.k)
            elif c.output > 0:
                if c.v.hp > 0:
                    c.strike(c.output * 80 // 100)
                c.restore(1, exclude=c.k)
