"""P7.10–13 原始结算与导出快照对照。只读，不输出账号或原始报文。"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from moyu_frames import SIDES, STAGES
from replay_p74 import NAMES, field_step
from replay_p75 import paired, source, raw, write
from stage_core import bounded


def changes(blocks):
    for b in blocks:
        if b['kind']=='action':
            for p in b['impacts']:
                yield b['block'], p, p['props']
        elif b['kind']=='buff':
            for p in (b,b.get('other')):
                if p:
                    yield b['block'], p['target'], p['props']


def levels(before, events):
    if len(before)!=len(STAGES):
        raise ValueError('强化维度错误')
    result=list(before)
    trace=[]
    for block, props in events:
        for i,(key,name) in enumerate(zip(STAGES,NAMES,strict=True)):
            delta=props[key]
            if delta:
                result[i]=bounded(name,result[i]+delta)
                trace.append(f'{block}/{name}{delta:+d}')
    return result,' '.join(trace)


def transition(old,new):
    if old is None:
        return '首个快照'
    if old['slot'][0]!=new['slot'][0]:
        return '零血后换位' if old['hp']==0 else '换位'
    if old['slot']!=new['slot']:
        return '同格编号变化'
    if old['hp'] and not new['hp']:
        return '降至零血'
    if not old['hp'] and new['hp']:
        return '零血后恢复'
    return '留场'


def visible(f):
    return (f['weatherId'],f['weatherLeft']) if f['visible'] else (0,0)


def audit(rows,events,j,tables):
    c=Counter()
    field=(0,0)
    last={}
    for row,event in zip(rows,events,strict=True):
        if row['round']!=event['round']:
            raise ValueError('回合错位')
        base=dict(局=j,回合=row['round'])
        c['回合']+=1
        blocks=event['blocks']
        acts=[b for b in blocks if b['kind']=='action']
        for a in acts:
            kind=a['skillType']
            c[f'动作{kind}']+=1
            tables['动作顺序'].append(dict(base,块=a['block'],侧=a['actor']['side'],
                队格=a['actor']['slot'],类型=kind,技能=a['skillId'],影响数=len(a['impacts'])))
        old,now=row['field']
        prior=field
        field,steps=field_step(prior,acts)
        ok=field==visible(now)
        c['场地相符' if ok else '场地差异']+=1
        c['场地写入']+=len(steps)
        c['多次写入']+=int(len(steps)>1)
        c['前态差异']+=int(prior!=visible(old))
        tables['场地时序'].append(dict(base,上轮重建=prior,前态=visible(old),
            写入=' → '.join(steps),重建=field,观测=visible(now),原码=now['weatherId'],
            己锁=now.get('myHolyBlessingLock'),敌锁=now.get('rivalHolyBlessingLock'),相符=ok))
        grouped=defaultdict(list)
        uncertain=False
        for block,p,props in changes(blocks):
            side,k=p['side'],p['slot']
            if side not in SIDES or not k:
                reason='目标不明'
                uncertain |= any(props.values())
            else:
                pair=row['sides'][source.SIDES[SIDES.index(side)]]
                if pair['before']['slot']!=pair['after']['slot']:
                    reason='换位或变身'
                elif k!=pair['before']['slot'][0]:
                    reason='非前排'
                else:
                    grouped[side].append((block,props))
                    continue
            if any(props.values()) or reason=='目标不明':
                c['隔离影响']+=1
                tables['隔离影响'].append(dict(base,块=block,侧=side,队格=k,原因=reason,
                                              变化=[props[x] for x in STAGES]))
        for side,key in zip(SIDES,source.SIDES,strict=True):
            pair=row['sides'][key]
            pre,post=pair['before'],pair['after']
            for point,a,b in [('回合前',last.get(side),pre),('结算',pre,post)]:
                label=transition(a,b)
                c[label]+=1
                tables['生命周期'].append(dict(base,侧=side,时点=point,事件=label,
                    前格与编号=a['slot'] if a else None,后格与编号=b['slot'],
                    前血=a['hp'] if a else None,后血=b['hp'],前态来源=row['source']))
            last[side]=post
            prediction,trace=levels(pre['stages'],grouped[side])
            if pre['slot']!=post['slot'] or uncertain:
                label='强化跳过'
                prediction=None
            elif prediction!=post['stages']:
                label='强化差异'
            else:
                label='有变动相符' if trace else '无变动相符'
            c[label]+=1
            tables['强化'].append(dict(base,侧=side,格与编号=pre['slot'],前态=pre['stages'],
                块与增量=trace,预测=prediction,后态=post['stages'],结论=label))
    return c


def analyze(folder,archive=source.SAMPLE,*,all_reviews=False):
    tables=defaultdict(list)
    total=Counter()
    per=[]
    for j,s,m in paired(folder,archive):
        counts=audit(s['rounds'],raw.settlements(m),j,tables)
        per.append(counts)
        total.update(counts)
    if not total['回合']:
        raise ValueError('没有结算帧')
    tables['逐局汇总']=[dict(局=j,**{k:c[k] for k in total}) for j,c in enumerate(per,1)]
    stats=dict(局数=len(per),**total)
    if all_reviews:
        import replay_p75,replay_p76,replay_p77,replay_p78,replay_p79
        for num,review in enumerate((replay_p75.analyze,replay_p76.audit,replay_p77.audit,
                                     replay_p78.audit,replay_p79.audit),5):
            _,stats[f'P7.{num}']=review(folder,archive)
    return dict(tables),stats


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--zip',type=Path,default=source.SAMPLE)
    parser.add_argument('--all',action='store_true',help='同批次重算并收录 P7.5–9 汇总')
    parser.add_argument('-o',type=Path,required=True)
    args=parser.parse_args()
    write(*analyze(args.folder,args.zip,all_reviews=args.all),args.o)
