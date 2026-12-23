"""Compare frozen progress vs routes on the unmodified B95 test and matched controls."""
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path

import torch

from ai_v3 import tactics95 as t
from ai_v3.tactics96 import compare

MODES = ('progress', 'routes')
SEED = 971007


def controls(model):
    """Grading happens after the choice. Vary only HP within each fixed matchup."""
    rows = []
    for goal in ('轮换成歌', '空场成歌', '连续打入', '三层采撷'):
        task = next(q for q in t.tasks() if q.goal == goal)
        for side in (0, 1):
            for condition in ('safe', 'danger', 'finish', 'ally'):
                def position():
                    e = t.fixture(task, side, SEED)
                    own, foe = e.game.battle.teams[side], e.game.battle.teams[1-side]
                    if condition == 'danger':
                        own.front.hp = 20
                    elif condition == 'finish':
                        foe.front.hp = 20
                    elif condition == 'ally':
                        own.members[1].hp = 20
                    return e

                for mode in MODES:
                    if condition == 'safe':
                        result = t.run_task(model,task,side,SEED,True,'legacy',development=mode)
                        rows.append(dict(group=task.group, side=side, mode=mode, condition=condition,
                                         passed=result['passed'], seq=[x['chosen'] for x in result['trace']]))
                        continue
                    env = position()
                    agent = t.make_agent(model, SEED, side, True, development=mode)
                    info = t.decide(env, side, agent)
                    cmd = info['cmd']
                    # Score against two distinct attacks. A passive switch-out must
                    # not score as survival if it simply sacrifices another unit.
                    for reply in ('m1','m2'):
                        def outcome(c):
                            trial = position()
                            t.step(trial, side, c, reply)
                            own = trial.game.battle.teams[side]
                            foe = trial.game.battle.teams[1-side]
                            return (not foe.members[0].hp if condition == 'finish'
                                    else all(p.hp > 0 for p in own.members))
                        outcomes = {c:outcome(c) for c in env.legal_commands(side)}
                        rows.append(dict(group=task.group, side=side, mode=mode, condition=condition,
                                         reply=reply, cmd=cmd, skill=t.move_id(env.game,side,cmd),
                                         passed=outcomes[cmd], possible=any(outcomes.values()),
                                         discriminating=len(set(outcomes.values()))>1,
                                         successes=[c for c,v in outcomes.items() if v],
                                         reason=info.get('route_info',{}).get('reason')))
    return rows


def support(model):
    """One wounded teammate. Test both PP thresholds and both target positions."""
    rows = []
    q = next(q for q in t.tasks() if q.goal == '首口救最低上限')
    for side in (0,1):
        for pp in (3,2):
            for position in ('min_max','other'):
                def fresh():
                    env = t.fixture(q,side,SEED)
                    g = env.game
                    team = g.battle.teams[side]
                    order = sorted(team.bench(),key=lambda i:(team.members[i].maximum,i))
                    k = order[0 if position=='min_max' else -1]
                    for i in order:
                        pet = team.members[i]
                        pet.hp = 20 if i == k else pet.maximum
                    g.pp[side][0][2] = pp
                    return env,k
                e,k = fresh()
                result = {}
                for cmd in e.legal_commands(side):
                    trial,_ = fresh()
                    t.step(trial,side,cmd,'m3')
                    result[cmd] = trial.game.battle.teams[side].members[k].hp
                for mode in MODES:
                    env,_ = fresh()
                    info = t.decide(env,side,t.make_agent(model, SEED, side, True, development=mode))
                    cmd = info['cmd']
                    rows.append(dict(side=side, mode=mode, pp=pp, position=position,
                        slot=k, cmd=cmd, skill=t.move_id(env.game,side,cmd), hp=result[cmd],
                        best=max(result.values()), reached=result[cmd]==max(result.values()),
                        results=result))
    return rows


def alternate(model):
    """Vary reply order and attack pressure. Certify the reference independently."""
    rows = []
    for goal in ('轮换成歌','空场成歌','连续打入','三层采撷','已采撷锁强'):
        base = next(q for q in t.tasks() if q.goal == goal)
        h = len(base.replies)
        for sequence in [('m0',)*h, ('m1',)*h, ('m2',)*h, ('s4','s3','s2','s1')[:h],
                         ('s3','m0','s1','m1')[:h]]:
            q = replace(base, replies=sequence)
            seed = 973043
            row = dict(goal=goal,replies=sequence,seed=seed)
            try:
                t.certificate(q,0,seed)
                row['witness'] = True
            except (ValueError,StopIteration) as error:
                row.update(witness=False,reason=str(error) or 'reference command unavailable')
            for mode in MODES:
                r = t.run_task(model,q,0,seed,True,'legacy',development=mode)
                row[mode] = dict(passed=r['passed'],chosen=[x['chosen'] for x in r['trace']],
                                 actual=[x['opponent'] for x in r['trace']],
                                 fallback=any(x['fallback'] for x in r['trace']))
            rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--controls',action='store_true')
    parser.add_argument('--transfer',action='store_true')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(1)
    model = t.load_actor_bundle_v3(str(t.RUN_G), device='cpu')

    def dump(name, data):
        with (args.out / (name+'.json')).open('x', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)

    if args.transfer:
        dump('support', support(model))
        dump('alternate', alternate(model))
        return
    if args.controls:
        dump('controls', controls(model))
        return
    plan = [(q,s,sd) for q in t.tasks() for sd in t.SEEDS for s in (0,1)]
    for q,s,sd in plan:
        t.certificate(q,s,sd)
    summary = dict(model=hashlib.sha256(t.RUN_G.read_bytes()).hexdigest(),
                   certified=len(plan), seeds=t.SEEDS)
    for mode in MODES:
        rows = [t.run_task(model,q,s,sd,True,'legacy',development=mode) for q,s,sd in plan]
        if mode == MODES[0]:
            base = rows
        stats = t.summarize(rows)
        stats['vs_progress'] = compare(rows, base)
        steps = [x for r in rows for x in r['trace']]
        stats.update(actions=len(steps), probes=sum(a.get('probes',0) for a in steps),
                     aborted=sum(a.get('aborted',False) for a in steps),
                     over_250=sum(a['ms']>250 for a in steps))
        summary[mode] = stats
        dump(mode, rows)
        print(mode, stats['passed'], stats['by_group'], stats['median_ms'], stats['aborted'], flush=True)
    dump('summary', summary)


if __name__ == '__main__':
    main()
