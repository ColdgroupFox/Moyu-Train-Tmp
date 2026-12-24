"""Opt-in search heuristic for turning visible resources into usable effects.

The resource adapter knows counter names, not skill IDs, lineups or correct moves.
Use only own counters, public flags, and successors from the existing belief worlds.
"""
from dataclasses import dataclass
import random
import time

import numpy as np

from ai_v3.development96 import milestones, unit_weight


@dataclass(frozen=True)
class Ledger:
    songs: int
    melody: int
    plucked: int
    injected: int
    half: int
    locked: bool
    marked: bool


def ledger(g, side, actor, target):
    m = g.memory[side][actor]
    foe = g.battle.teams[1-side].members[target]
    layers = m.get('gangqi_targets', {}).get(str(target), 0)
    return Ledger(m.get('songs', 0), m.get('melody', 0), m.get('plucked_count', 0),
                  layers, m.get('attack_counts', {}).get(str(target), 0),
                  bool(foe.locked), bool(layers or m.get('foe_buds', {}).get(
                      str(target), {}).get('plucked')))


def advance(before, after, field_hit):
    """Realized thresholds > usable intermediate steps. Never pay for idle stock."""
    if (after.songs > before.songs or after.plucked > before.plucked
            or after.injected > before.injected
            or (before.marked and not before.locked and after.locked)):
        return 1.
    if before.marked and field_hit:
        return .95
    if after.songs < 3 and after.melody > before.melody:
        return min(1., .8 + .2*(after.melody-before.melody-1))
    if not before.marked and after.half > before.half:
        return .5
    return 0.


def changes_field_on_hit(events, side, current):
    """Credit only the actor's own successful summon and hit in one effect block."""
    if not current:
        return False
    for event in events:
        if event.get('event') != '效果' or event.get('side') != side:
            continue
        effects = event['detail']['events']
        if (any(e.get('event') == '场地' and e.get('result') == current and e.get('rounds', 0) > 0
                for e in effects)
                and any(e.get('enemy') and e.get('hp_loss', 0) > 0 for e in effects)):
            return True
    return False


def window(g, side, *, pp_tactics: bool = False):
    """Never trade near-lethal or emergency decisions for speculative progress."""
    own, foe = g.battle.teams[side], g.battle.teams[1-side]
    if own.front.hp <= .4*own.front.maximum or foe.front.hp <= .3*foe.front.maximum:
        return 'urgent'
    if pp_tactics:
        from ai_v3.search_v3 import _front_pp_depletion_penalty
        if _front_pp_depletion_penalty(g, side) > 0.0:
            return 'urgent'
    if any(0 < p.hp < .15*p.maximum for p in own.members):
        return 'ally'
    key = milestones(g, side)[own.active]
    if not (key.get('to_song') is not None or 'to_pluck' in key or 'injected' in key):
        return 'no_track'
    foe_off_boost = max(int(foe.front.stages.get('攻击', 0) or 0), int(foe.front.stages.get('魔攻', 0) or 0))
    if foe_off_boost >= 3:
        # 已有可锁强/兑现标记时保留路线评估（便于反制高强化核）；纯发育窗口则视为紧急
        mem = g.memory[side][own.active]
        foe_key = str(foe.active)
        has_counter_mark = bool(
            mem.get('foe_buds', {}).get(foe_key, {}).get('plucked')
            or mem.get('gangqi_targets', {}).get(foe_key, 0) > 0
        )
        if not has_counter_mark:
            return 'urgent'
    return ''


def rescue(own, after, *, weights=None):
    """Fraction restored to the same living bench units already at risk."""
    total = 0.0
    for k, p in enumerate(own.members):
        if k == own.active or not (0 < p.hp < .15 * p.maximum):
            continue
        aft = after.members[k]
        if aft.hp <= p.hp:
            continue
        gain = (aft.hp - p.hp) / max(1, p.maximum)
        if weights is None:
            total += gain
        else:
            w = float(weights[k])
            aft_r = aft.hp / max(1, p.maximum)
            safe_bonus = 0.50 if aft_r >= 0.60 else 0.0
            urg = 1.40 if p.hp < 0.05 * p.maximum else 1.0
            total += w * urg * (gain + safe_bonus)
    cap = .04 if weights is None else .08
    return min(cap, .04 * total)


def safe_leaf(g, side, actor, terminal, pending):
    own = g.battle.teams[side]
    return (own.active == actor and own.front.hp > .3*own.front.maximum
            and not terminal(g) and not pending(g))


def project(agent, root, side, worlds, moves, replies, prior, deadline, field_hits, *, allow_probe=True, pp_tactics: bool = False):
    """Return aligned adjustments or discard the entire projection on timeout.

    Root effects use every world/column. When a field can unlock a counter, test
    the next legal moves in the central world, once under pressure and once
    against a switch if legal. That capability is an option, not a prediction.
    """
    from ai_v3 import search_v3 as sim
    m, n = len(moves), len(replies)
    probes = 0
    def skip(reason):
        return None, dict(reason=reason), probes, reason == 'budget'
    why = window(root, side, pp_tactics=pp_tactics)
    if why and why != 'ally':
        return skip(why)
    own, foe = root.battle.teams[side], root.battle.teams[1-side]
    actor = own.active
    shape = (len(worlds), m, n)
    viable = np.zeros(shape, dtype=bool)
    credit = np.zeros(shape)
    board = root.common_field()
    ally_weights = [unit_weight(root, side, k) for k in range(len(own.members))] if why == 'ally' else None
    paths = {}
    can_build = milestones(root, side)[actor].get('to_song') is not None
    for w, leaves in enumerate(worlds):
        for ix, leaf in enumerate(leaves):
            i, j = divmod(ix, n)
            if not moves[i].startswith('m'):
                continue
            other = leaf.battle.teams[1-side]
            if not other.members[foe.active].hp:
                return skip('finish_available')
            if not safe_leaf(leaf, side, actor, agent._is_terminal_leaf, sim._pending_sides):
                continue
            viable[w,i,j] = True
            if why == 'ally':
                credit[w,i,j] = rescue(own, leaf.battle.teams[side], weights=ally_weights)
                continue
            target = other.active
            before = ledger(root, side, actor, target)
            after = ledger(leaf, side, actor, target)
            field_hit = (w, ix) in field_hits and leaf.common_field() != board
            credit[w,i,j] = advance(before, after, field_hit)

    # Do not favor investing if it risks losing the active pet to a plausible reply.
    viable &= viable.all(axis=(0,2))[None,:,None]
    credit *= viable
    if why == 'ally':
        if time.perf_counter() >= deadline:
            return skip('budget')
        return credit, dict(reason=why), 0, False
    option = np.zeros(m)
    if allow_probe and can_build and not board and credit.max() < 1.:
        # Paired response types, with the same simulation random stream across rows.
        for swap in (False, True):
            candidates = [j for j,c in enumerate(replies) if c.startswith('s') == swap]
            if not candidates:
                continue
            j = max(candidates, key=lambda j: prior[j])
            for i, cmd in enumerate(moves):
                if not viable[0,i,j] or credit[0,i,j] > 0:
                    continue
                if time.perf_counter() >= deadline:
                    return skip('budget')
                state = worlds[0][i*n+j]
                seed = agent.seed + side*131 + state.turn*997 + int(swap)*4099
                branch = sim._fast_copy_game_shell(state)
                branch.rng = random.Random(seed)
                own_cmds = [c for c in sim._legal_cmds_for(branch, side) if c.startswith('m')]
                opp_cmds = [c for c in sim._legal_cmds_for(branch, 1-side) if c.startswith('s') == swap]
                if not own_cmds or not opp_cmds:
                    continue
                weights = sim._heuristic_opp_action_probs(branch, 1-side, opp_cmds)
                reply = max(opp_cmds, key=lambda c: weights[sim.action_to_idx(c)])
                best = 0.
                for follow in own_cmds:
                    if time.perf_counter() >= deadline:
                        return skip('budget')
                    child = sim._fast_copy_game_shell(branch)
                    child.rng = random.Random(seed)
                    pair = (reply, follow) if side else (follow, reply)
                    probes += 1
                    try:
                        sim._step_sim(child, *pair)
                    except Exception as exc:
                        # Discard all rows, and surface the fault to the audit runner.
                        return None, dict(reason='simulation_error', error=type(exc).__name__), probes, True
                    if not safe_leaf(child, side, actor, agent._is_terminal_leaf, sim._pending_sides):
                        continue
                    target = child.battle.teams[1-side].active
                    gain = advance(ledger(state,side,actor,target), ledger(child,side,actor,target), False)
                    if gain > best:
                        best = gain
                        paths.setdefault(cmd, []).append([replies[j], follow, reply, gain])
                option[i] += .5 * best
    if time.perf_counter() >= deadline:
        return skip('budget')
    # The solver still prices each actual counterplay. The smaller row term values
    # having an opening under some responses, with a strict cap on tactical cost.
    available = credit.mean(axis=0).max(axis=1)
    bonus = np.minimum(.10, .05*credit + viable*(.05*available + .05*option)[None,:,None])
    info = {'reason':'evaluated', 'paths':paths, 'actions':{
        c:dict(availability=float(available[i]), next_step=float(option[i]),
               viable=bool(viable[:,i,:].all())) for i,c in enumerate(moves)}}
    return bonus, info, probes, False


def robust_margin(payoff, preferred, previous, old_response, new_response):
    """Compare each pure move's lower score against both response mixtures.

    The new solver may mix until two moves are indifferent. Comparing them only
    at that indifference point discards protection against the old best reply.
    """
    rows = payoff[[preferred, previous]]
    floor = np.minimum(rows @ old_response, rows @ new_response)
    return float(floor[0]-floor[1])
