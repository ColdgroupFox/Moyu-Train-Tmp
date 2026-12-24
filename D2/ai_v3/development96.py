"""Optional, bounded leaf features for the public search. No move or lineup lookup.

Numbers in utility() are search hyperparameters, never battle coefficients.
Only inspect visible progress counters, public combat stats and own PP expenditure.
"""
from typing import NamedTuple


# 引擎官方场地属性协同表（对照 D2/rules28.py 与 D2/field_core.py，不含宠物名或技能 ID）
_FIELD_FAVOR = {
    '暴晒': frozenset({'火', '神火'}),
    '阴雨': frozenset({'水', '神水'}),
    '冰雹': frozenset({'冰'}),
    '雷暴': frozenset({'电'}),
    '疾风': frozenset({'翼'}),
    '圣光': frozenset({'光'}),
    '血月': frozenset({'恶魔'}),
    '迷雾': frozenset({'幽灵'}),
    '陨石': frozenset({'石'}),
    '星云': frozenset({'萌', '超能', '光'}),
    '曙光': frozenset({'光'}),
    '暗黑城': frozenset({'恶魔'}),
    '瘴气': frozenset({'毒'}),
    '沃土': frozenset({'土'}),
    '龙阵': frozenset({'龙'}),
    '化境': frozenset({'武'}),
    '迷宫': frozenset({'虫'}),
    '铁壁': frozenset({'机械'}),
    '芬芳': frozenset({'草', '神草'}),
    '风林火山': frozenset({'火', '神火'}),
    '乐园': frozenset({'萌'}),
}
_FIELD_PENALTY = {
    '暴晒': frozenset({'水', '神水'}),
    '阴雨': frozenset({'火', '神火'}),
}


def unit_weight(game, side: int, slot: int) -> float:
    """通用公开个体核心价值权重：费用、剩余 PP 比例、已建资源进度与在场正强化。"""
    pet = game.spec[side][slot]
    team = game.battle.teams[side]
    unit = team.members[slot]
    cost = max(1, int(getattr(pet, 'cost', 0) or 1))
    w = 0.60 + 0.40 * min(5, cost) / 4.0
    pps = game.pp[side][slot]
    if pet.skills:
        pp_r = sum(min(1., max(0, left) / max(1, sk.pp)) for left, sk in zip(pps, pet.skills)) / len(pet.skills)
        w *= (0.85 + 0.15 * pp_r)
    mem = game.memory[side][slot]
    prog = min(1., (mem.get('songs', 0) / 3.0) + (mem.get('plucked_count', 0) / 3.0)
               + (mem.get('mana', 0) / 8.0) + (mem.get('resonance', 0) / 8.0)
               + (mem.get('gangqi', 0) / 12.0) + (mem.get('douqi', 0) / 200.0))
    pos_st = max((v for v in unit.stages.values() if v > 0), default=0) if slot == team.active else 0
    w *= (1.0 + 0.15 * min(1., prog + pos_st / 6.0))
    return w


def field_synergy(game, side: int) -> float:
    """通用场地属性协同估值：仅读取当前己侧有效天气/环境与公开属性。"""
    board = getattr(game, 'board', None)
    if board is None:
        return 0.0
    g = board.sides[side]
    if g.kind not in ('天气', '环境') or g.left <= 0:
        return 0.0
    fav = _FIELD_FAVOR.get(g.name)
    pen = _FIELD_PENALTY.get(g.name)
    if not fav and not pen:
        return 0.0
    dur = min(5, g.left) / 5.0
    own = game.battle.teams[side]
    val = 0.0
    if own.front.hp > 0:
        ft = set(own.front.types)
        if fav and (ft & fav):
            val += 1.0
        if pen and (ft & pen):
            val -= 0.5
    alive_b = [k for k in own.bench() if own.members[k].hp > 0]
    if alive_b and fav:
        b_match = sum(1 for k in alive_b if set(own.members[k].types) & fav)
        val += 0.25 * (b_match / len(alive_b))
    return val * dur


class Progress(NamedTuple):
    # Progress towards conversions, realized milestones, spendable stock and commitments.
    built: float
    marks: float
    stock: float
    follow: int
    locked: int
    guard: int
    critical: float
    pp: float
    usable: int
    health: float
    shield: float
    aura: int = 0
    field_syn: float = 0.0
    guard_ext: int = 0

    def utility(self):
        return (.030*self.built + .020*self.marks + .010*self.stock
                + .006*self.follow - .016*self.locked + .003*self.guard
                + .0015*self.guard_ext + .028*self.aura + .013*self.field_syn
                - .024*self.critical + .009*self.pp + .007*self.usable
                + .018*self.health + .015*self.shield)


def milestones(game, side):
    """Visible resource distances for inspection. No recommendation or action lookup."""
    team = game.battle.teams[side]
    out = []
    for i, subject in enumerate(team.members):
        mem, pet = game.memory[side][i], game.spec[side][i]
        row = {}
        if subject.hp > 0:
            if pet.awake and pet.talent in ('咏叹调', '宣叙调'):
                need = 3 if pet.talent == '咏叹调' else 5
                count = mem.get('songs', 0)
                row['songs'] = count
                row['melody'] = mem.get('melody', 0)
                row['to_song'] = max(0, need-row['melody']) if count < 3 else None
            for key, limit in (('mana', 4), ('resonance', 4), ('baiduo', 5), ('douqi', 100)):
                if key in mem:
                    row[key] = mem[key]
                    row['to_cap_'+key] = max(0, limit-mem[key])
            if 'foe_buds' in mem:
                row['to_pluck'] = {k: max(0, 3-v['nourished']) for k,v in mem['foe_buds'].items()
                                   if not v['plucked']}
            if 'gangqi' in mem:
                row['gangqi'] = mem['gangqi']
                row['injected'] = dict(mem.get('gangqi_targets', {}))
        out.append(row)
    return out


def snapshot(game, side):
    """Team-wide totals: moving a developed pet to the bench does not erase its progress."""
    own, foe = game.battle.teams[side], game.battle.teams[1-side]
    built = marks = stock = critical = pp = health = 0.
    usable = 0
    for slot, unit in enumerate(own.members):
        w = unit_weight(game, side, slot)
        if unit.hp <= 0:
            # Death must never look like a recovery from critical health.
            critical += w
            continue
        ratio = min(1., unit.hp / max(unit.maximum, 1))
        health += w * ratio
        crit_sev = 0.70 * max(0., 1. - ratio / .35)
        crit_mod = 0.30 * max(0., 1. - ratio / .65)
        critical += w * (crit_sev + crit_mod)
        pet = game.spec[side][slot]
        for left, sk in zip(game.pp[side][slot], pet.skills):
            pp += min(1., max(0, left) / max(1, sk.pp))
            usable += int(left > 0)
        mem = game.memory[side][slot]
        # Public badges. A completed conversion is worth at least its input.
        if pet.awake and pet.talent in ('咏叹调','宣叙调'):
            threshold = 3 if pet.talent == '咏叹调' else 5
            songs = min(3, mem.get('songs', 0))
            built += songs + (0.8 * min(1., mem.get('melody', 0) / threshold) if songs < 3 else 0.)
        if 'foe_buds' in mem:
            built += mem.get('plucked_count', 0)
            for target, bud in mem['foe_buds'].items():
                if not bud['plucked'] and foe.members[int(target)].hp > 0:
                    marks += min(3, bud['nourished']) / 3
        for target, count in mem.get('gangqi_targets', {}).items():
            if foe.members[int(target)].hp > 0:
                marks += count
        stock += (min(4, mem.get('mana', 0))/4 + min(4, mem.get('resonance', 0))/4
                  + min(5, mem.get('baiduo', 0))/5 + min(100, mem.get('douqi', 0))/100
                  + min(6, mem.get('gangqi', 0))/6)
        marks -= min(8, mem.get('local', {}).get('hunt_mark', 0))/8
    front = own.front
    loc = game.memory[side][own.active]['local'] if front.hp else {}
    raw_g = max(0, loc.get('immune', -1) - game.turn + 1) if front.hp else 0
    auras = getattr(game, 'team_auras', ({}, {}))[side]
    aura_cnt = int(bool(auras.get('atk'))) + int(bool(auras.get('def')))
    return Progress(built, marks, stock, min(2, len(loc.get('follow', ()))),
                    int(bool(front.hp and front.locked)),
                    min(3, raw_g),
                    critical, pp, usable, health,
                    min(.5, front.shield / max(1, front.maximum)) if front.hp else 0.,
                    aura_cnt, field_synergy(game, side), max(0, min(6, raw_g) - 3))


def pair(game, side):
    return snapshot(game, side), snapshot(game, 1-side)


def adjustment(start, end):
    # A bounded change of potential, never a recurring bonus for holding a resource.
    gains = [b.utility() - a.utility() for a, b in zip(start, end)]
    return max(-.065, min(.065, gains[0] - gains[1]))


def describe(start, end, field_before, field_after):
    out = {key: b-a for key, a, b in zip(Progress._fields, start[0], end[0])}
    out.update({'foe_'+key: b-a for key, a, b in zip(Progress._fields, start[1], end[1])})
    out['field_change'] = float(field_before != field_after)
    out['clear_field'] = float(bool(field_before) and not field_after)
    out['empty_field'] = float(not field_after)
    return out
