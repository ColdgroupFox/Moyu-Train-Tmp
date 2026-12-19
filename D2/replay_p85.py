"""P8.5 保留 P8.3 基线，分开输出前态预测、同场刷新、事后强化试算。"""
import argparse
from collections import Counter
from pathlib import Path
import replay_p83 as q
from replay_p7_final import changes, levels


def before_loss(x,event,view):
    """只在唯一可评分动作中调用。按帧内顺序截断，不含扣血同条的增量。"""
    magic=x['类别']=='魔法'
    sides=[('self',x['己格'],view['clientOwn']['stages'],2 if magic else 0,'magic' if magic else 'attack'),
           ('rival',x['敌格'],view['clientRival']['stages'],3 if magic else 1,'magicDefense' if magic else 'defense')]
    events=[[],[]]
    trace=[]
    for b in event['blocks']:
        own=(b['kind']=='action' and b['actor']['side']=='self' and b['actor']['slot']==x['己格']
             and b['skillType']==1 and b['skillId']==x['技能'])
        for block,target,props in changes([b]):
            if own and target['side']=='rival' and target['slot']==x['敌格'] and target['hpObserved'] and target['hpDelta']<0:
                deltas=[levels(s[2],ev)[0][s[3]]-s[2][s[3]] for s,ev in zip(sides,events)]
                return dict(攻阶变化=deltas[0],防阶变化=deltas[1]),' '.join(trace),target['restrain']
            for i,(side,slot,_,_,key) in enumerate(sides):
                if target['side']==side and target['slot']==slot and props[key]:
                    events[i].append((block,props))
                    trace.append(f"{block}/{'攻防'[i]}{props[key]:+d}")
    raise ValueError('找不到已评分扣血')


def diagnostic(x,event,ctx,pets,skills,refresh_id):
    view,panel,requests=ctx
    case,trace,flag=before_loss(x,event,view)
    trial=q.predict(view,panel,requests,pets,skills,power_pct=case)
    test=q.score(trial,event,refresh_id=refresh_id)
    rival=view['clientRival']
    return dict(局=x['局'],回合=x['回合'],技能=x['名称'],对手=pets[x['对手']]['pet'],
                场地=x['场地'],倍率=x['倍率'],克制帧值=flag,分支=x['分支'],实际扣血=x['实际扣血'],
                下限=x['下限'],上限=x['上限'],结果=x['结果'],扣血前变化=trace,**case,
                试算下限=test['下限'],试算上限=test['上限'],试算结果=test['结果'],
                前态防控技能=','.join(str(g['skillId']) for g in rival.get('guards',[])),
                剩余精力=x['前血']-x['实际扣血'])


def run(path):
    raw={}
    docs=q.p.raw.exported_attachments(path,raw)
    pets=q.p.source.catalog()[0]
    skills=q.catalog()
    forecast,skips,details,extra,changed,scored=[],[],[],[],[],[]
    refresh=Counter()
    pending=[]
    for j,(k,d) in enumerate(docs.items(),1):
        m=q.p.inspect(d,raw[k])
        observed={e['round']:e for e in q.p.raw.settlements(m)}
        for n,view,panel,requests in q.contexts(d,m):
            key=dict(局=j,回合=n)
            ctx=view,panel,requests
            x=q.predict(*ctx,pets,skills) if view else '缺前态'
            if isinstance(x,str):
                skips.append(dict(**key,阶段='预测',原因=x))
                continue
            old=q.predict(*ctx,pets,skills,legacy=True)
            if old['倍率']!=x['倍率']:
                changed.append(dict(**key,名称=x['名称'],场地=x['场地'],旧倍率=old['倍率'],新倍率=x['倍率']))
            forecast.append(dict(**key,**x))
            pending.append((forecast[-1],ctx,observed[n]))
    for x,ctx,event in pending:
        view=ctx[0]
        key=dict(局=x['局'],回合=x['回合'])
        result=q.score(x,event)
        if isinstance(result,str):
            skips.append(dict(**key,阶段='评分',原因=result))
            if result!='场地写入':continue
            f=view['clientField']
            fid=f['weatherId'] if f['visible'] and x['场地'] else None
            again=q.score(x,event,refresh_id=fid)
            if isinstance(again,str):
                refresh[again]+=1
                continue
            refresh['同场可比']+=1
            extra.append(diagnostic(dict(x,**again),event,ctx,pets,skills,fid))
        else:
            row=dict(x,**result)
            scored.append(row)
            details.append(diagnostic(row,event,ctx,pets,skills,None))
    def counts(rows,key='结果'):return dict(Counter(x[key] for x in rows))
    outside=[x for x in details if x['结果']!='区间内']
    tables={'冻结预测':forecast,'倍率变化':changed,'逐击评分':scored,'未评分':skips,
            '强化时点试算':details,'区间外复核':outside,'同场刷新补充':extra}
    return tables,dict(局数=len(docs),回合=len(skips)+len(details),预测=len(forecast),倍率变化=len(changed),
                       可比=len(details),结果=counts(details),未评分=counts(skips,'原因'),
                       原区间外按帧试算=counts(outside,'试算结果'),全部按帧试算=counts(details,'试算结果'),
                       场地写入复核=dict(refresh),同场刷新补充=counts(extra))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('-o',type=Path,required=True)
    args=parser.parse_args()
    q.p.write(*run(args.archive),args.o)
