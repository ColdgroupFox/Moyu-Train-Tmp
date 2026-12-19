"""只读两轮结果，按相同随机模式比较地爆天星改动。"""
from compare_batch11 import read,key,js,stats,ROOT
from collections import Counter
from pathlib import Path
import csv,json

out=Path('results/fix_dibao')
def save(name,fields,rows):
    with (out/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(fields.split())
        w.writerows(rows)

def items(d):
    return Counter(tuple(r[k] for k in ('局','回合','类别','方','目标')) for r in read(d,'差异逐项'))

changes=[]
anchors=[]
totals=[]
for label,old,new in [('普通','control','control'),('观测','final','observed')]:
    a,b=ROOT/old/'data',out/new/'data'
    x,y=stats(a),stats(b)
    for k in dict.fromkeys([*x,*y]):
        totals.append([label,k,x.get(k,0),y.get(k,0),y.get(k,0)-x.get(k,0)])
    u,v=items(a),items(b)
    for change,c in [('新增',v-u),('消失',u-v)]:
        changes.extend([label,change,*row] for row in c.elements())
        print(label,change,sum(c.values()),Counter(k[0] for k in c.elements()))
    for ver,d in [('修前',a),('修后',b)]:
        turns={key(r):r for r in read(d,'逐轮全表')}
        orders={key(r):r for r in read(d,'先手边界')}
        for r in js(d,'trace'):
            j,n=r['j'],r['n']
            if j!=18 or not 16<=n<=23:continue
            t=turns[j,n]
            order=orders.get((j,n),{})
            p=r['ends'][0]
            anchors.append([label,ver,j,n,t['己录像动作'],t['敌录像动作'],t['己模拟动作'],t['敌模拟动作'],
                            json.loads(p['extra']['资源与被动']).get('maodou_clothes',[]),
                            *[order.get(x) for x in ['己先手','敌先手','推算','实际','结果']],
                            t['己录像末'].splitlines()[0],p['hp'],t['状态'],t['类型'],t['差异']])
    for name in ('回合','核对','逐局'):
        assert [r for r in read(a,name) if r['轨道']=='连续']==[r for r in read(b,name) if r['轨道']=='连续']
save('全局对照','模式 指标 修前 修后 变化',totals)
save('差异增减','模式 变化 局 回合 类别 方 目标',changes)
save('局18逐轮','模式 版本 局 回合 己录像动作 敌录像动作 己模拟动作 敌模拟动作 己方服饰 己先手 敌先手 模拟先动 录像先动 顺序结果 录像末态 模拟精力 状态 类别 差异',anchors)
for r in anchors:
    if r[1]=='修后':print(r[0],r[3],r[8:14],r[15:18])
