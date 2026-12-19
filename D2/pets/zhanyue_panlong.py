"""战钺蟠龙 (pet_id=2768) — 龙/武，单血脉：力释惊天 (23)。"""
from pets.base import PetPlugin, positive, reset, reset_all
from extensions214 import adjust_board, clear_board
from timing import pressure_cast
import rules215 as fx


class ZhanyuePanlongPlugin(PetPlugin):
    name = '战钺蟠龙'
    crest = ('龙', '武', '力释惊天')
    default_skills = (2414, 2413, 2415, 1409)
    repeat_skills = {2414: 2}
    independent_skills = {2415: ('效果',)}

    skill_tips = {
        '睁眉怒目': '连发 3 回合：首回合恐惧并 3 回合免疫非控制异常；每回合删全技 1 PP、追固伤并按敌双防回血。必中。',
        '知彼益己': '威力前强制重置自身正面并禁敌后手回血；清天气成功则 1 回合免控并删全 2 PP；敌有必闪增威 30。必中。',
        '震天龙吟': '威力前追 25% 敌已损固伤并挂 3 回合增耗 1 PP；强制重置自身强化（成功全队锁强 5 回合否则解除）；非强制重置敌正面（失败删全 PP）；按低血队友为最低血队友回血并回复自身低 PP 技能。miss 仍生效。',
    }

    def on_attack_params(self, cast):
        if cast.p.awake:
            foe_side = 1 - cast.i
            foe_slot = cast.b.teams[foe_side].active
            own_empty = sum(1 for pp in cast.own if pp <= 0)
            foe_empty = sum(1 for pp in cast.g.pp[foe_side][foe_slot] if pp <= 0)
            return {'atk_stage_override': min(3, 1 + own_empty + foe_empty)}
        return {}

    def on_attack_power(self, cast, hit_power):
        if cast.p.awake and not cast.follow:
            ab = cast.l.get('atk_buff', 0)
            if ab > 0:
                hit_power += min(80, 30 * ab)
        return hit_power

    def on_defend_params(self, cast):
        if cast.q.awake:
            db = cast.r.get('def_buff', 0)
            if db > 0:
                return {'def_pct': 100 - min(80, 30 * db)}
        return {}

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if defender.awake:
            db = mem.get('local', {}).get('def_buff', 0)
            if db > 0:
                red = min(80, 30 * db)
                n = max(0, n * (100 - red) // 100)
        return n, cap

    def on_cast_passive(self, c):
        if not c.p.awake:
            return
        if c.s.category != '变化':
            c.l['atk_buff'] = min(3, c.l.get('atk_buff', 0) + 1)
        else:
            c.l['def_buff'] = min(3, c.l.get('def_buff', 0) + 1)

    def on_skill(self, c, sid):
        if sid == 2414:
            if not c.follow:
                if c.i != c.j:
                    c.status('恐惧')
                pt = c.l.setdefault('partial', {})
                for st in ('中毒', '剧毒', '烧伤', '寄生', '诅咒'):
                    pt[st] = max(pt.get(st, -1), c.turn + 2)
            foe_side = 1 - c.i
            foe_u = c.b.teams[foe_side].front
            foe_spec = c.g.info(foe_side)[0]
            if c.i != c.j:
                c.delete(1)
                atk_val = int(fx.ability(c.u, c.p, '攻击'))
                dmg = min(140, atk_val * 10 // 100 + (foe_u.maximum - foe_u.hp) * 10 // 100)
                if dmg > 0 and c.v.hp > 0:
                    c.strike(dmg)
            c.heal((foe_spec.defense + foe_spec.resist) * 10 // 100)
        elif sid == 2413:
            reset(c.u, force=True, bypass_lock=True)
            if c.first and c.i != c.j:
                c.r['blocked'] = max(c.r.get('blocked', -1), c.turn)
            if c.g.fields.weather.active and not c.g.fields.weather.locked and adjust_board(c.g, '天气', -999):
                c.extend_sustain('immune', 1)
                if c.i != c.j:
                    c.delete(2)
            if c.g.info(1 - c.i)[1].get('local', {}).get('dodge', -1) >= c.turn:
                c.power += 30
        elif sid == 2415:
            c.l['zhentian_turn'] = c.turn
            if c.i != c.j:
                if c.v.hp > 0:
                    c.strike((c.v.maximum - c.v.hp) * 25 // 100)
                peers = [c.g.info(x)[1]['local'] for x in (0, 1)]
                pressure_cast(c.l, c.k, [c.j, c.d.active], c.turn, 3, 3, '', False, peers=peers)
            had_stages = bool(c.u.stages)
            reset_all(c.u, force=True, bypass_lock=True)
            if had_stages and not c.u.stages:
                for k in ('攻击', '魔攻', '防御', '魔防', '速度', '命中', '闪避'):
                    c.a.lock_stage(k, duration=5, source=f'{c.i}/{c.a.active}/2415')
            else:
                for k in ('攻击', '魔攻', '防御', '魔防', '速度', '命中', '闪避'):
                    c.a.lock_stage(k, remove=True)
            if c.i != c.j:
                foe_pos = sum(positive(c.v).values())
                if foe_pos > 0:
                    reset(c.v, force=False)
                    if positive(c.v):
                        c.delete(min(2, foe_pos))
            bench = c.a.bench()
            if bench:
                low_20 = sum(1 for idx in range(len(c.a.members)) if c.a.members[idx].hp > 0 and c.a.members[idx].hp * 5 < c.a.members[idx].maximum)
                tgt = min(bench, key=lambda idx: (c.a.members[idx].hp, idx))
                c.a.members[tgt].heal(c.u.maximum * 20 * (1 + low_20) // 100)
        else:
            super().on_skill(c, sid)

    def on_power_hit_reflect(self, cast, n, result):
        if cast.i != cast.j and result.get('power_output', 0) > 0 and cast.r.get('zhentian_turn') == cast.turn:
            def_side = cast.j
            def_slot = cast.d.active
            def_skills = cast.q.skills
            def_pp = cast.g.pp[def_side][def_slot]
            s2415 = next((idx for idx, s in enumerate(def_skills) if s.sid == 2415), None)
            s2412 = next((idx for idx, s in enumerate(def_skills) if s.sid == 2412), None)
            if s2415 is not None and s2412 is not None and def_pp[s2415] <= 7 and def_pp[s2412] <= 2:
                cast.g.change_pp(def_side, 1, slots=[s2412], member=def_slot)

    def on_cast_after(self, c):
        if c.key == 2415 and c.u.hp > 0:
            low_pp = [idx for idx, s in enumerate(c.p.skills) if c.own[idx] * 2 <= s.pp]
            if low_pp:
                c.restore(1, slots=low_pp)

    def status_badges(self, game, side, slot, mem):
        loc = mem.get('local', {})
        badges = []
        if loc.get('atk_buff', 0) > 0:
            badges.append(f"攻击增益 {loc['atk_buff']}")
        if loc.get('def_buff', 0) > 0:
            badges.append(f"防御增益 {loc['def_buff']}")
        return badges
