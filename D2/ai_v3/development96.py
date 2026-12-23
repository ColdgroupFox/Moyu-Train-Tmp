"""Optional, bounded leaf features for the public search. No move or lineup lookup.

Numbers in utility() are search hyperparameters, never battle coefficients.
Only inspect visible progress counters, public combat stats and own PP expenditure.
"""
from typing import NamedTuple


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

    def utility(self):
        return (.030*self.built + .020*self.marks + .010*self.stock
                + .006*self.follow - .012*self.locked + .003*self.guard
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
        if unit.hp <= 0:
            # Death must never look like a recovery from critical health.
            critical += 1.
            continue
        ratio = min(1., unit.hp / max(unit.maximum, 1))
        health += ratio
        critical += max(0., 1. - ratio / .35)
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
    return Progress(built, marks, stock, min(2, len(loc.get('follow', ()))),
                    int(bool(front.hp and front.locked)),
                    min(3, max(0, loc.get('immune', -1) - game.turn + 1)),
                    critical, pp, usable, health, min(.5, front.shield / max(1, front.maximum)) if front.hp else 0.)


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
