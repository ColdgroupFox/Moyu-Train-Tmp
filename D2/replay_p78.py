"""逐项复算前排精力。只使用前态和有符号变化量推进，余量仅评分。"""
import argparse
from collections import Counter
from pathlib import Path

from mechanics import hp_change
from replay_p75 import paired, source, write
from replay_p72 import settlements


def vitals(blocks):
    for b in blocks:
        if b['kind']=='action':
            for n,item in enumerate(b['impacts']):
                if item['hpObserved']:
                    yield b,n,'动作',item,item
        elif b['kind']=='buff':
            for n,item in enumerate((b,b['other'])):
                if item and (item['hits'] or item['hpDelta']):
                    yield b,n,'异常关联' if n else '异常主体',item['target'],item


def compute(rows):
    details,ends,excluded=[],[],[]
    for j,row,event in rows:
        if row['round']!=event['round']:
            raise ValueError('回合无法对齐')
        base=dict(局=j,回合=row['round'])
        sides=dict(zip(('self','rival'),(row['sides'][key] for key in source.SIDES)))
        current={side:s['before']['hp'] for side,s in sides.items()}
        actions=current.copy()
        observed=current.copy()
        for b,n,kind,target,item in vitals(event['blocks']):
            side=target['side']
            info=dict(**base,块=b['block'],序=n,来源=kind,受方=side or '未知',队位=target['slot'])
            if side not in sides or target['slot']!=sides[side]['before']['slot'][0]:
                excluded.append(dict(**info,原因='队位或阵营无法对齐'))
                continue
            cap=sides[side]['before']['maximum']
            delta=item['hpDelta']
            start=current[side]
            # 普通精力变化不能越过零点复活。未记录的复活保留为差异。
            step=hp_change(start,cap,delta)
            local=hp_change(observed[side],cap,delta)
            if kind=='动作':
                actions[side]=hp_change(actions[side],cap,delta).after
            current[side]=step.after
            observed[side]=item['hpLeft']
            details.append(dict(**info,编号=item.get('buffId',b.get('skillId')),暴击=b.get('critical'),
                                未中=b.get('miss'),次数=item['hits'],上限=cap,推算前值=start,变化=delta,
                                推算实变=step.actual,推算余量=step.after,记录余量=item['hpLeft'],
                                单步前值=local.before,单步差额=item['hpLeft']-local.after,
                                超出零点=max(0,-local.before-delta),超出上限=max(0,local.before+delta-cap)))
        for side,s in sides.items():
            pre,post=s['before'],s['after']
            if (pre['slot'],pre['maximum'])!=(post['slot'],post['maximum']):
                excluded.append(dict(**base,块=None,序=None,来源='末值',受方=side,队位=pre['slot'][0],原因='换位或上限变化'))
                continue
            ends.append(dict(**base,受方=side,队位=pre['slot'][0],前值=pre['hp'],仅动作=actions[side],
                             含异常=current[side],记录末值=post['hp'],差额=post['hp']-current[side]))
    missing=[d for d in details if d['单步差额']]
    stats=dict(明细来源=dict(Counter(d['来源'] for d in details)),单步数=len(details),
               单步一致=len(details)-len(missing),超出零点=sum(bool(d['超出零点']) for d in details),
               超出上限=sum(bool(d['超出上限']) for d in details),末值样本=len(ends),
               仅动作一致=sum(d['仅动作']==d['记录末值'] for d in ends),
               含异常一致=sum(not d['差额'] for d in ends),隔离=len(excluded))
    return {'逐项精力':details,'末值':ends,'单步差异':missing,'隔离':excluded},stats


def audit(folder,archive=source.SAMPLE):
    return compute((j,row,event) for j,sample,match in paired(folder,archive)
                   for row,event in zip(sample['rounds'],settlements(match),strict=True))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('--zip',type=Path,default=source.SAMPLE)
    parser.add_argument('-o',type=Path,required=True)
    args=parser.parse_args()
    write(*audit(args.folder,args.zip),args.o)
