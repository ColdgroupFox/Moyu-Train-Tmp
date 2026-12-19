"""离线复核已获成功回执的技能是否出现对应动作。只记录可见证据。"""
from collections import Counter
from pathlib import Path
import argparse

from replay_p75 import choice, matches, paired, source, write

# 微端 GameForm.MarkDescriptions.cs 的 GetBuffLabel，仅取硬控制。
HARD = {1:'睡眠',4:'冰冻',8:'恐惧'}


def audit(folder, archive=source.SAMPLE):
    records=[]
    for j,sample,match in paired(folder,archive):
        rows=iter(sample['rounds'])
        pending=[]
        for event in match['events']:
            if event['kind']!='settlement':
                pending.append(event)
                continue
            row=next(rows)
            own=row['sides']['clientOwn']
            selected=choice(pending,own['before'])
            if not selected and any(e['kind']=='ack' and e['requestType']==1 and not e['code'] for e in pending):
                raise ValueError('有成功回执但无法识别选招')
            pending=[]
            if not selected:
                continue
            sid,ack,_=selected
            slot=ack['slot']
            blocks=event['blocks']
            actions=[b for b in blocks if b['kind']=='action']
            count=len(matches(actions,selected))
            same=own['before']['slot']==own['after']['slot']
            ending=next((b['finished'] for b in blocks if b['kind']=='result'),None)
            zero=any(i['side']=='self' and i['slot']==slot and i['hpObserved'] and i['hpLeft']==0
                     for b in actions for i in b['impacts'])
            control=[HARD[b['buffId']] for b in blocks if b['kind']=='buff' and b['buffId'] in HARD
                     and b['target']['side']=='self' and b['target']['slot']==slot and not b['remove']]
            implicit=sum(b['skillType']==5 and b['actor']['side']=='self' and b['actor']['slot']==slot
                         for b in actions)
            if count:
                label='有同技动作'
            elif same and zero and own['after']['hp']==0:
                label='同位精力归零'
            elif ending and any(b['skillType']==4 and b['actor']['side']=='rival' for b in actions):
                label='对方类型4且终局'
            elif same and control:
                label='同位硬控记录'
            else:
                label='待核'
            records.append(dict(局=j,回合=row['round'],队位=slot,技能=sid,回执行=ack['line'],
                                结算行=event['line'],同技块=count,原位类型5=implicit,前精力=own['before']['hp'],
                                同位末精力=own['after']['hp'] if same else None,硬控记录='/'.join(control),
                                终局标记=ending,分类=label))
    return {'回执对照':records,'缺少同技动作':[r for r in records if not r['同技块']]},dict(
        样本=len(records),分类=dict(Counter(r['分类'] for r in records)))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('--zip',type=Path,default=source.SAMPLE)
    parser.add_argument('-o',type=Path,required=True)
    args=parser.parse_args()
    write(*audit(args.folder,args.zip),args.o)
