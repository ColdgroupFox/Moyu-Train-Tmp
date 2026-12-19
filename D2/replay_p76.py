"""P7.6 只从前态和本地请求预测基础费用，结算数据仅参与评分。"""
import argparse
from collections import Counter
from pathlib import Path

import pp_core
from replay_p75 import paired, write, source


def predict(pre, pending):
    requests = [e for e in pending if e['kind']=='request' and e['skillType']==1]
    ids = {(e['slot'],e['skillId']) for e in requests}
    if len(ids)>1:
        raise ValueError('同一窗口有不同技能请求')
    keys = list(pre['pp'])
    values = list(pre['pp'].values())
    if not ids:
        return None,dict(pre['pp'])
    member,sid = ids.pop()
    if member!=pre['slot'][0] or str(sid) not in keys:
        raise ValueError('请求与前态不符')
    k = keys.index(str(sid))
    # 费用只需要当前值，前值作为临时上界，不能用于预测回复。
    pp_core.charge(None,0,member-1,values,k,values[k])
    return sid,dict(zip(keys,values))


def audit(folder, archive=source.SAMPLE):
    fees, slots = [], []
    for j,sample,match in paired(folder,archive):
        pending = []
        rows = iter(sample['rounds'])
        for e in match['events']:
            if e['kind']!='settlement':
                pending.append(e)
                continue
            row = next(rows)
            own = row['sides']['clientOwn']
            pre = own['before']
            sid,expected = predict(pre,pending)
            acks = [a for a in pending if a['kind']=='ack' and a['requestType']==1]
            pending = []
            base = dict(局=j,回合=row['round'])
            if sid is not None or acks:
                if sid is None or len(acks)!=1 or acks[0]['code'] or acks[0]['slot']!=pre['slot'][0] or (
                        acks[0]['skillSlot']!=list(expected).index(str(sid))+1):
                    raise ValueError(f'{base} 回执不能唯一评分')
                left = acks[0]['ppLeft']
                fees.append(dict(**base,技能=sid,预测=expected[str(sid)],回执=left,一致=expected[str(sid)]==left))
            after = own['after']
            if after['slot']!=pre['slot']:
                continue
            # 快照有无只用于分组，绝不回填预测值。
            snap = any(i['side']=='self' and i['slot']==pre['slot'][0] and i['pp'] is not None
                       for b in e['blocks'] if b['kind']=='action' for i in b['impacts'])
            for k,v in expected.items():
                actual = after['pp'].get(k)
                if v is None or actual is None:
                    continue
                slots.append(dict(**base,技能=int(k),有快照=snap,预测=v,末值=actual,差额=actual-v,一致=v==actual))
    groups = Counter(('有快照' if r['有快照'] else '无快照')+('一致' if r['一致'] else '差异') for r in slots)
    return {'费用':fees,'槽位':slots},dict(费用样本=len(fees),费用一致=sum(r['一致'] for r in fees),
                                    末值样本=len(slots),末值一致=sum(r['一致'] for r in slots),分组=dict(groups))


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('--zip',type=Path,default=source.SAMPLE)
    parser.add_argument('-o',type=Path,required=True)
    args = parser.parse_args()
    write(*audit(args.folder,args.zip),args.o)
