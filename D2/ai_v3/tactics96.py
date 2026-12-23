"""Frozen Run G, exact B95 scenarios. No training, no writes into older results."""
import argparse
import hashlib
import json
from pathlib import Path

import torch

from ai_v3 import tactics95 as suite


def key(row):
    return (row['group'], row['goal'], row['side'], row['seed'])


def compare(rows, reference):
    if list(map(key, rows)) != list(map(key, reference)):
        raise ValueError('Unpaired tests')
    changes = {k: [] for k in ('won','lost')}
    for new, old in zip(rows, reference):
        if old['passed'] != new['passed']:
            changes['won' if new['passed'] else 'lost'].append(key(new))
    return changes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--fresh', action='store_true', help='one new seed, both seats')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(1)
    model = suite.load_actor_bundle_v3(str(suite.RUN_G), device='cpu')
    seeds = (960347,) if args.fresh else suite.SEEDS
    plan = [(q,s,sd) for q in suite.tasks() for sd in seeds for s in (0,1)]
    for q,s,sd in plan:
        suite.certificate(q,s,sd)
    summary = dict(model=hashlib.sha256(suite.RUN_G.read_bytes()).hexdigest(),
                   certified=len(plan), seeds=seeds)
    def dump(name, data):
        with (args.out / (name+'.json')).open('x', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    for name, cover, mode in [('base',False,'off'), ('moves',True,'off'),
                              ('progress',True,'progress'), ('forecast',True,'forecast')]:
        rows = [suite.run_task(model,q,s,sd,cover,'legacy',development=mode) for q,s,sd in plan]
        if name == 'base':
            base = rows
        if name == 'moves':
            control = rows
        stats = suite.summarize(rows)
        stats['vs_base'] = compare(rows, base)
        if name != 'base':
            stats['vs_moves'] = compare(rows, control)
        actions = [x for r in rows for x in r['trace']]
        stats.update(actions=len(actions), probes=sum(a.get('probes',0) for a in actions),
                     aborted=sum(a.get('aborted',False) for a in actions),
                     over_250=sum(a['ms']>250 for a in actions))
        summary[name] = stats
        dump(name, rows)
        print(name, stats['passed'], stats['by_group'], stats['median_ms'], stats['aborted'], flush=True)
    dump('summary', summary)


if __name__ == '__main__':
    main()
