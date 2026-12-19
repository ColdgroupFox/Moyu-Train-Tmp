"""御械女帝插件。"""
from math import ceil
import affinity
import rules215 as fx
from pets.base import PetPlugin, positive, reset


def _gain_fire(mem, local, turn, delta=1):
    cap = 7 if (local.get('lichang', -1) >= turn or local.get('negative', -1) >= turn) else 5
    cur = mem.get('fire', 0)
    if cur < cap:
        mem['fire'] = min(cap, cur + delta)


class EmpressPlugin(PetPlugin):
    name = '御械女帝'
    default_skills = (3146, 3147, 3148, 3150)
    skill_pool = (3146, 3147, 3148, 3149, 3150)
    self_target_skills = frozenset({3146, 3147})
    independent_skills = {3150: ('效果',)}
    repeat_skills = {3149: 1}
    protected_skills = frozenset({3147})
    innate_immunities = frozenset({'恐惧', '束缚', '诅咒'})
    crest = (
        '#ed9f62',
        '#9e3c25',
        'M4 12 16 20 24 6 32 20 44 12 39 32H9ZM10 36H38L34 41H14ZM24 18 19 24 24 29 29 24Z',
    )
    skill_tips = {
        '屏障缔造': '净化并回复 60% 最大精力，召唤铁壁环境，减少威力伤害。',
        '力场庇护': '净化回血并提高火力上限，首回合免疫后手固伤，降低对方回复。',
        '能源倾泻': '消耗护盾，恐惧对手，按护盾和强化追加固伤。火力提升先手。',
        '程序入侵': '连续 2 回合。首回合删最近 3 PP、降固伤 30% 并下招威力视作机械系，蓄盾后重置对手正面；末回合必中回 PP 加火力。',
        '格式化进程': '火力提高物攻和删 PP 量，后手追加固伤。火力达到 6 时必中。',
    }

    def entry_shield(self, pet):
        return 200 if pet.awake else 0

    def on_enter(self, game, side, old, turn):
        pet, m = game.info(side)
        types = tuple(t for t in game.spec[side][old].types if t not in affinity.GODS) if old is not None else ()
        m['recorded'] = sorted(set(m.get('recorded', [])).union(types)) if pet.awake else []

    def priority_bonus(self, game, side, pet, mem, skill):
        return min(2, mem.get('fire', 0) // 2) if skill.sid == 3148 else 0

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        local = mem['local']
        p = game.battle.teams[side].front
        boosted = local.get('lichang', -1) >= game.turn or local.get('negative', -1) >= game.turn
        if local.get('no_fixed') == game.turn and getattr(game, 'first', None) == side and getattr(game, '_segment_enemy', False):
            fixed = 0
        if defender.awake and 0 < fixed <= (120 if boosted else 100):
            _gain_fire(mem, local, game.turn, 1)
            fixed = int(p.hp > 1)
        if local.get('barrier', -1) >= game.turn:
            main = main * 75 // 100
        return main, fixed, cap

    def on_segment_post(self, game, side, defender, mem, result):
        local = mem['local']
        if result['shield_broken'] and local.get('barrier', -1) >= game.turn:
            local['dodge'] = max(local.get('dodge', -1), game.turn + 1)

    def on_attack_params(self, cast):
        if cast.key == 3150:
            return {'override': fx.stat(cast.u, cast.p, '攻击') * (6 + cast.fire) // 4}
        if cast.key == 3148 and cast.i != cast.j and not cast.out.get('special_force') and cast.p.awake:
            recorded = cast.m.get('recorded', [])
            if recorded:
                from extensions214 import relation_types
                _, def_types = relation_types(cast.u, cast.v, '机械')
                best = max(affinity.calculate(el, def_types).multiplier for el in recorded)
                if best >= 3:
                    return {'step_up': 2}
                if best >= 2:
                    return {'step_up': 1}
        return {}

    def on_check_certain(self, cast, certain):
        if cast.key == 3150 and cast.fire >= 6:
            return True
        if cast.key == 3149 and cast.follow:
            return True
        return certain

    def skill_3146(self, c):
        c.protect(6, 60)
        c.field('铁壁', 6)
        c.sustain('barrier', 6)

    def skill_3147(self, c):
        c.protect(5, 35)
        c.sustain('lichang', 5)
        c.sustain('negative', 5)
        c.l['no_fixed'] = c.turn
        c.u.immune_down = True
        foe_side = 1 - c.i
        c.b.teams[foe_side].front.modify(f'{c.i}/{c.a.active}/3147', '减疗', '全部', 20, 5)
        c.g.info(foe_side)[1]['local']['weaken'] = True
        _gain_fire(c.m, c.l, c.turn, 1)
        if c.m.get('fire', 0) >= 4:
            slots = [idx for idx, s in enumerate(c.p.skills) if s.sid in (3148, 3150)]
            if slots:
                c.restore(2, slots=slots)

    def skill_3148(self, c):
        records = len(c.m.get('recorded', []))
        c.power += min(180, 25 * records)
        c.status('恐惧')
        sh = c.u.shield
        if sh and c.l.get('barrier', 0) >= c.turn:
            c.sustain('dodge', 1)
        c.u.shield = 0
        dropped = reset(c.u, True)
        amount = min(200, sh // 2 + 40 * dropped)
        c.strike(amount)
        if records >= 4 and c.fire >= 4:
            c.out['special_force'] = True
            c.m['fire'] = min(3, c.m.get('entries', 1))

    def skill_3149(self, c):
        if not c.follow:
            if c.i != c.j:
                if c.last is not None:
                    c.delete(3, [c.last])
                c.r['invade_fixed_down'] = c.turn + (2 if c.first else 3)
                c.r['invade_mech_next'] = True
                gain_shield = min(200, 40 * sum(positive(c.v).values()))
                if gain_shield > 0 and c.u.shield < 300:
                    c.u.shield = min(300, c.u.shield + gain_shield)
                reset(c.v, False)
        else:
            c.restore(1, exclude=c.k)
            _gain_fire(c.m, c.l, c.turn, 1)

    def skill_3150(self, c):
        if 0 in c.own:
            c.field('铁壁', 4)
        c.delete(min(3, ceil(c.fire / 2)))
        if c.fire >= 4:
            slots = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3146]
            if slots:
                c.restore(1, slots=slots)
            c.m['fire'] = min(2 if c.fire >= 6 else 3, c.m.get('entries', 1))

    def on_cast_after(self, c):
        if c.key == 3148 and c.u.hp > 0:
            if c.i != c.j and c.v.hp > 0:
                c.strike(45 + 15 * c.m.get('fire', 0))
            if c.out.get('effective') and c.output > 0:
                slots = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3149]
                if slots:
                    c.restore(1, slots=slots)
        if c.key == 3150 and not c.first and c.u.hp > 0 and c.i != c.j and c.v.hp > 0:
            c.strike((c.u.maximum - c.u.hp) // 4)

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('fire'):
            out.append('火力 ' + str(mem['fire']))
        if mem.get('recorded'):
            out.append('记录属性 ' + ' / '.join(mem['recorded']))
        return out

    def on_cast_passive(self, c):
        l, m = c.l, c.m
        if c.s.element != '机械':
            for k, n in list(c.u.stages.items()):
                if n < 0:
                    c.u.change(k, mode='invert')
            _gain_fire(m, l, c.turn, 1)
        elif c.s.category != '变化' and l.get('barrier', 0) >= c.turn:
            c.heal(max(40, 100 - 15 * len(m.get('recorded', []))))
        fire = m.get('fire', 0)
        if fire > 0 and c.u.hp > 0:
            c.g.heal(c.i, fire, source='真实回血')
