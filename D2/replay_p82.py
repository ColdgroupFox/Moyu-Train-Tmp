"""P8.2 事后归因。保留基础预测，候选触发不写入战斗引擎。"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

import pp_core
from mechanics import boosted,stat
import replay_p81 as p
from replay_p7_final import levels, changes
from moyu_frames import SIDES
from replay_p74 import NAMES
from audit import Subject
from stage_core import decide


def order_probe(row,previous,skills):
    actions=[a for a in row['actions'] if a['skillType']==1]
    baseline,why=p.source.first(actions,skills,row['field'][0])
    if baseline is None:
        return None
    by_side={a['mine']:a for a in actions}
    values=[]
    reasons=[]
    for mine,key in zip((True,False),p.source.SIDES):
        actor=by_side[mine]
        pre=row['sides'][key]['before']
        base=skills[actor['skillId']][1]
        bonus=0
        same=(actor['offenseIndex'],actor['actorSpecies'])==pre['slot']
        if same and '3497' in pre['pp'] and pre['stages'][4]>0:
            bonus+=1
            reasons.append('浮影撷秀携带且速度为正')
        # 只核对紧邻两轮的主动候选，避免把类型 5 当成主动使用。
        if same and previous and actor['skillId']==3812:
            prior=[a for a in previous['actions'] if a['mine']==mine and a['skillType']==1]
            if (prior and prior[-1]['skillId']==3813 and
                    all(v['slot']==pre['slot'] for v in previous['sides'][key].values())):
                bonus+=1
                reasons.append('上轮同位萦空咏叹后流云天籁')
        values.extend((base,base+bonus))
    return dict(己基础=values[0],敌基础=values[2],己候选=values[1],敌候选=values[3],
                基础相符=baseline==actions[0]['mine'],实际先动='己' if actions[0]['mine'] else '敌',
                规则=why,候选='、'.join(reasons),同先手待核=values[1]==values[3])


def speed_range(row,panel,pets):
    own,enemy=[row['sides'][key]['before'] for key in p.source.SIDES]
    speed=panel.get(own['slot'])
    pet=pets.get(enemy['slot'][1])
    if not speed or not pet:
        return {}
    base=int(pet['spd'])
    mine=boosted(speed,own['stages'][4])
    lo,hi=[boosted(stat(base,i,e,100,nature=n),enemy['stages'][4])
           for i,e,n in [(0,0,90),(31,252,110)]]
    return dict(己速度=str(mine),敌速度下界=str(lo),敌速度上界=str(hi),
                仅等级快方='己' if mine>hi else '敌' if mine<lo else '无法区分')


def stage_probe(row,event,side,key):
    pre,post=(row['sides'][key][k] for k in ('before','after'))
    if pre['slot']!=post['slot']:
        return None
    events=[]
    for n,target,props in changes(event['blocks']):
        if (target['side'] not in SIDES or not target['slot']) and any(props.values()):
            return None
        if (target['side'],target['slot'])==(side,pre['slot'][0]):
            events.append((n,props))
    predicted,trace=levels(pre['stages'],events)
    if predicted==post['stages']:
        return None
    # 用通用清除规则试算普通等级，暴击仍走独立分支。
    subject=Subject(1,1,stages=dict(zip(NAMES[:-1],predicted)),critical=predicted[-1])
    variants={}
    for label,negative in [('净化负面',True),('重置普通',False)]:
        v=[decide(subject,k,mode='reset',own=True)['new'] if not negative or x<0 else x
           for k,x in zip(NAMES,predicted)]
        variants[label]=v==post['stages']
    return dict(侧=side,前态=pre['stages'],增量=trace,推算=predicted,观测=post['stages'],**variants)


def run(path,indices):
    raw={}
    docs=p.raw.exported_attachments(path,raw)
    pets,skills=p.source.catalog()
    tables=defaultdict(list)
    c=Counter()
    if not indices or not set(indices)<=set(range(1,len(docs)+1)):
        raise ValueError('请提供清单内的有效局号')
    for j,(digest,data) in enumerate(docs.items(),1):
        if j not in indices:
            continue
        m=p.inspect(data,raw[digest])
        rows=p.source.compare(data,skills)
        panel=data['events'][0].get('panel') or {}
        speeds={p.source.identity(v):v.get('panelSpeed') for v in panel.get('pets',[])
                if panel.get('fresh') and v.get('matched')}
        previous=None
        for row,event in zip(rows,p.raw.settlements(m),strict=True):
            if row['round']!=event['round']:
                raise ValueError('结算错位')
            base=dict(局=j,回合=row['round'])
            c['回合']+=1
            result=order_probe(row,previous,skills)
            if result:
                speed=dict(己速度=None,敌速度下界=None,敌速度上界=None,仅等级快方=None)
                if result['同先手待核']:
                    speed.update(speed_range(row,speeds,pets))
                tables['先手'].append(dict(base,**result,**speed))
                c['先手可比']+=1
                if not result['基础相符']:
                    c['先手差异']+=1
                    c['差异转同先手']+=int(result['同先手待核'])
            for side,key in zip(SIDES,p.source.SIDES):
                stage=stage_probe(row,event,side,key)
                if stage:
                    c['强化差异']+=1
                    tables['强化反例'].append(dict(base,**stage))
            previous=row
        for f in p.fees(rows,m):
            if f['结论']=='不可评分':
                c['费用不可评分']+=1
                continue
            state=rows[f['回合']-1]['sides']
            before=state['clientOwn']['before']['pp'][str(f['技能'])]
            other=state['clientRival']['before']['slot'][1]
            extra=pp_core.payment(before,before,[(3,True)])['remaining']
            tag=('余量不足以区分' if extra==f['预测']==f['回执'] else '单扣' if f['预测']==f['回执']
                 else '双扣' if extra==f['回执'] else '两者均不符')
            c[tag]+=1
            tables['费用对照'].append(dict(局=j,**f,对手编号=other,原值=before,双扣试算=extra,归类=tag))
    return tables,dict(c)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--indices',type=int,nargs='+',required=True)
    parser.add_argument('-o',type=Path,required=True)
    args=parser.parse_args()
    p.write(*run(args.archive,args.indices),args.o)
