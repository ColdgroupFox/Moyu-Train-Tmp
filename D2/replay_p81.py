"""P8.1 先隔离历史对局，再分别计算前态预测和事后重建。"""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path

import replay_p76
from replay_p75 import source,raw,write
from replay_p7_final import audit


def signature(data):
    # 视角互换不改变动作的相对归属。相同短局也保守隔离。
    first=None
    trace=[]
    for event in data['events']:
        if event['phase']!='result':
            continue
        actions=[]
        for a in event['rawActions']:
            if first is None:
                first=a['mine']
            actions.append((a['mine']==first,a['offenseIndex'],a['actorSpecies'],
                            a.get('skillType'),a['skillId']))
        trace.append((event['resultRound'],actions))
    if first is None:
        raise ValueError('无动作')
    return tuple((r,tuple(a)) for r,a in trace)


def health(data):
    panel=data['events'][0].get('panel') or {}
    if not panel.get('fresh'):
        return []
    expected={source.identity(p):p['bagMaxHp']+50 for p in panel['pets']
              if p.get('matched') and type(p.get('bagMaxHp')) is int and p['bagMaxHp']>0}
    rows=[]
    for e in data['events']:
        p=e.get('clientOwn')
        if not p or p.get('maxHp') is None:
            continue
        key=source.identity(p)
        if key in expected:
            n=expected.pop(key)
            rows.append(dict(队格=key[0],编号=key[1],预测=n,观测=p['maxHp'],相符=n==p['maxHp']))
    return rows


def fees(rows,m):
    pending=[]
    records=[]
    it=iter(rows)
    for event in m['events']:
        if event['kind']!='settlement':
            pending.append(event)
            continue
        row=next(it)
        pre=row['sides']['clientOwn']['before']
        requests=[e for e in pending if e['kind']=='request' and e['skillType']==1]
        acks=[e for e in pending if e['kind']=='ack' and e['requestType']==1]
        pending=[]
        if not requests and not acks:
            continue
        result=dict(回合=row['round'],技能=None,预测=None,回执=None,结论='不可评分')
        records.append(result)
        try:
            sid,pred=replay_p76.predict(pre,requests)
        except (ValueError,TypeError):
            continue
        if sid is None:
            continue
        result.update(技能=sid,预测=pred[str(sid)])
        if len(acks)!=1:
            continue
        a=acks[0]
        if (a['code'] or a['slot']!=pre['slot'][0] or
                a['skillSlot']!=list(pred).index(str(sid))+1 or a['ppLeft'] is None):
            continue
        result.update(回执=a['ppLeft'],结论='相符' if a['ppLeft']==result['预测'] else '差异')
    return records


def inspect(data,path):
    if (data['schema']!='moyu.local.v1' or data['complete'] is not True or
            not data['roundsEnabled'] or data['dropped'] or data['omitted'] or
            not data['resultCount'] or data['events'][0]['phase']!='start'):
        raise ValueError('附件不完整')
    if path is None:
        return None
    if isinstance(path,bytes):
        import io
        matches,errors=raw._decode(io.BytesIO(path),hashlib.sha256())
    else:
        matches,errors=raw.normalize(path)
    if errors or len(matches)!=1 or not matches[0]['finished']:
        raise ValueError('原始录像不完整')
    m=matches[0]
    if any(i['reason']!='unknown_side' for i in m['issues']):
        raise ValueError('原始解析异常')
    raw.attach(m,data)
    return m


def analyze(folder,archive=None,exclude=()):
    if hashlib.sha256(source.SAMPLE.read_bytes()).hexdigest()!=source.DIGEST:
        raise ValueError('P7 基准文件变动')
    history=set()
    for z in [source.SAMPLE,*exclude]:
        history.update(signature(d) for d in raw.exported_attachments(z).values())
    local=defaultdict(list)
    missing=0
    for p in sorted(folder.rglob('*.jsonl')):
        f=p.with_suffix('.evidence.json')
        if not f.is_file() or f.stat().st_size>4194304:
            missing+=1
            continue
        local[hashlib.sha256(f.read_bytes()).hexdigest().upper()].append(p)
    embedded={}
    exports=raw.exported_attachments(archive,embedded) if archive else {}
    keys=list(exports if archive else local)
    tables=defaultdict(list)
    seen=set()
    counts=Counter()
    replay=Counter()
    _,skills=source.catalog()
    for j,key in enumerate(keys,1):
        paths=local.get(key,[])
        record=dict(序号=j,包内录像=key in embedded,本地匹配=len(paths),回合=None,结果='格式或配对异常')
        tables['筛选'].append(record)
        try:
            data=exports[key] if archive else json.loads(paths[0].with_suffix('.evidence.json').read_bytes())
            sig=signature(data)
            record['回合']=data['resultCount']
            if sig in history or sig in seen:
                record['结果']='历史样本' if sig in history else '批内重复候选'
                continue
            m=inspect(data,embedded.get(key,paths[0] if len(paths)==1 else None))
            rows=source.compare(data,skills)
            hp=health(data)
            details=defaultdict(list)
            if m:
                stats=audit(rows,raw.settlements(m),j,details)
                costs=fees(rows,m)
        except (ValueError,KeyError,IndexError,TypeError,AttributeError,StopIteration):
            continue
        seen.add(sig)
        record['结果']='已配对' if m else '仅附件'
        counts['新局']+=1
        counts['新回合']+=len(rows)
        tables['上限预测'].extend(dict(局=j,**r) for r in hp)
        if m:
            replay.update(stats)
            tables['费用预测'].extend(dict(局=j,**r) for r in costs)
            for name,items in details.items():
                tables['重建_'+name].extend(items)
    status=Counter(r['结果'] for r in tables['筛选'])
    h=tables['上限预测']
    f=Counter(r['结论'] for r in tables['费用预测'])
    return dict(tables),dict(本地缺附件或超限=missing,筛选=dict(status),新局=counts['新局'],
        新回合=counts['新回合'],上限样本=len(h),上限相符=sum(r['相符'] for r in h),
        基础费用=dict(f),事后重建=dict(replay))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--zip',type=Path)
    parser.add_argument('--exclude',action='append',type=Path,default=[])
    parser.add_argument('-o',type=Path,required=True)
    args=parser.parse_args()
    if not args.folder.is_dir():
        parser.error('请指定已有的录像目录')
    tables,summary=analyze(args.folder,args.zip,args.exclude)
    write(tables,summary,args.o)
    print(json.dumps(summary,ensure_ascii=False))
