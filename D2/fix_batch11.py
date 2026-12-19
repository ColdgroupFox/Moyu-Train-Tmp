"""python -B fix_batch11.py [--observed] [--label NAME]。输出限新目录。"""
import argparse
import csv
import json
import runpy
from pathlib import Path
import all_rounds as ar
from replay_rng import Decisions, ObservedReplay

ROOT = Path('results/fix_batch11')
BASE = Path('results/fix_batch10/after/data')


class Audit(ar.Audit):
    def __init__(self):
        super().__init__()
        self.decisions = []

    def observe(self,tr,event,post,base):
        assert base['轨道']==ar.p11.SYNC
        self.hook = tr.g.decision_hook = Decisions(event,post,base)

    def finish(self,tr,trace,event,post,base,tables):
        super().finish(tr,trace,event,post,base,tables)
        self.decisions.extend(self.hook.rows)


def save(file,rows,fields):
    with file.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fields)
        w.writeheader()
        w.writerows(rows)


def run(observed=False,label=None):
    label=label or ('observed' if observed else 'control')
    if not label.isidentifier():
        raise ValueError('无效目录名')
    dst=ROOT/label
    data=dst/'data'
    if data.exists():
        raise FileExistsError(data)
    audit=Audit() if observed else ar.Audit()
    t,s=ar.p11.run(ar.paths,replay_type=ObservedReplay if observed else ar.FullReplay,diagnostics=audit)
    ar.p11.q.p.write(t,s,data)
    (data/'trace.json').write_text(json.dumps(audit.records,ensure_ascii=False),encoding='utf8')
    if observed:
        fields='局 轨道 回合 块 方 队格 技能 类别 依据 原判 观测 处理'.split()
        save(dst/'rng_events.csv',audit.decisions,fields)
        save(dst/'rng_rule_conflicts.csv',[x for x in audit.decisions if x['处理']=='规则冲突'],fields)
    old=ar.OUT
    try:
        ar.OUT=data
        runpy.run_path('report_all_rounds.py')
    finally:
        ar.OUT=old


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--observed',action='store_true')
    parser.add_argument('--label')
    args=parser.parse_args()
    run(args.observed,args.label)
