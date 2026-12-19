"""只读五局各轨，汇出同口径对照和逐轮证据索引。"""
from fix_batch12_g30_34 import ROOT,IDS,save
from collections import Counter,defaultdict
import csv,json

def read(d,name):
    f=d/(name+'.csv')
    if not f.exists():return []
    with f.open(encoding='utf-8-sig',newline='') as fp:return list(csv.DictReader(fp))

def write(name,header,rows):
    with (ROOT/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as fp:
        w=csv.writer(fp)
        w.writerow(header.split())
        w.writerows(rows)

def k(r):return int(r['局']),int(r['回合'])
def events(rows):
    out=defaultdict(list)
    for r in rows:out[k(r)].append(r)
    return out

def compare():
    stats=[];delta=[];rounds=[];statuses=[];free=[];rules=[]
    labels='校正完成 差异回合 排除待核 规则冲突 行动顺序 先手硬冲突 场地 场地余期 阵亡 命中 暴击 异常 前排身份 动作执行 强化 PP 支付后PP 精力 连续推进'.split()
    uncertain={'指令合法性','场下快照待核','技能序列待核'}
    for mode in ('obs','default'):
        sets=[];flows=[];tables=[];bounds=[];confs=[]
        for stage in ('before','after'):
            d=ROOT/stage/mode/'data'
            raw=read(d,'差异逐项')
            assert set(int(r['局']) for r in read(d,'逐局'))==set(IDS)
            details=events(raw)
            frames={k(r):r for r in read(d,'逐轮全表')}
            conf=read(d.parent,'rng_rule_conflicts')
            for r in conf:rules.append(dict(版本=stage,**r))
            groups=read(d,'逐局')
            table={}
            for j in IDS:
                a=Counter(x['类别'] for x in raw if int(x['局'])==j)
                a['差异回合']=sum(i==j for i,n in details)
                a['排除待核']=sum(i==j and any(z['类别'] not in uncertain for z in xs) for (i,n),xs in details.items())
                a['规则冲突']=sum(int(x['局'])==j for x in conf)
                a['先手硬冲突']=sum(int(x['局'])==j for x in read(d,'先手差异'))
                for x in groups:
                    if int(x['局'])==j:a['校正完成' if x['轨道']=='校正' else '连续推进']=int(x['完成'])
                table[j]=a
            tables.append(table)
            bounds.append({k(x):x for x in read(d,'先手边界')})
            confs.append(events(conf))
            sets.append(frames)
            flows.append({k(x):x for x in read(d,'回合') if x['轨道']=='连续'})
            if stage=='before':baseline=details
        assert sets[0].keys()==sets[1].keys() and len(sets[0])==185
        for j in [*IDS,'合计']:
            a,b=[t[j] if j in IDS else sum(t.values(),Counter()) for t in tables]
            row=[mode,j,*[f'{a[l]}→{b[l]}' if mode=='obs' or l!='规则冲突' else '未注入' for l in labels]]
            print(*row)
            stats.append(row)
        for pos in sorted(sets[0]):
            x,y=[s[pos] for s in sets]
            aa,bb=[flow[pos] for flow in flows]
            if aa!=bb:free.append([mode,*pos,aa['推演'],bb['推演'],aa['差异项'],bb['差异项']])
            changes=[]
            def group(xs):
                result=defaultdict(list)
                for r in xs:result[r['类别'],r['方'],r['目标']].append((r['录像'],r['模拟']))
                return result
            a,b=map(group,[baseline.get(pos,[]),details.get(pos,[])])
            for name in sorted(a.keys()|b.keys()):
                for idx in range(max(len(a[name]),len(b[name]))):
                    pre=a[name][idx] if idx<len(a[name]) else None
                    post=b[name][idx] if idx<len(b[name]) else None
                    if pre==post:continue
                    flag='新增' if not pre else '消除' if not post else '数值变化'
                    delta.append([mode,*pos,flag,*name,*(pre or ('','')),*(post or ('',''))])
                    changes.append(flag+name[0])
            hard={name[0] for name in b}-uncertain
            if y['状态'] not in ('有差异','仅浮动','可比项一致'):tag=y['状态']
            elif not hard:tag='仅待核' if b else y['状态']
            elif '前排身份' in hard:tag='前排不同，跳过错位比较'
            elif '行动顺序' in hard:tag='先查排序，其他项可能连锁'
            elif '阵亡' in hard or '动作执行' in hard:tag='先查致死与行动中断'
            elif confs[1].get(pos):tag='确定规则冲突，查前态'
            elif '指令合法性' in y['类型']:tag='指令存疑，不归因'
            else:tag='数值或状态待核'
            def order(t):
                r=t.get(pos,{})
                return ' '.join(r.get(k,'') for k in ['己先手','敌先手','推算','实际','结果']).strip()
            rounds.append([mode,*pos,f'evidence/{pos[0]}.md',y['己初'],y['敌初'],y['场地初'],y['己录像动作'],y['敌录像动作'],x['己模拟动作'],x['敌模拟动作'],y['己模拟动作'],y['敌模拟动作'],y['录像精力流水'],y['模拟伤害流水'],y['模拟回复流水'],order(bounds[0]),order(bounds[1]),y['场地录像'],y['场地模拟'],y['己录像末'],y['敌录像末'],y['己模拟末'],y['敌模拟末'],x['差异'],y['差异'],'、'.join(changes),tag])
    write('逐局对照','模式 局 '+' '.join(labels),stats)
    write('逐项变化','模式 局 回合 变化 类别 方 目标 修前录像 修前模拟 修后录像 修后模拟',delta)
    write('连续变化','模式 局 回合 修前推进 修后推进 修前差异 修后差异',free)
    write('逐轮核对','模式 局 回合 原文 己前态 敌前态 场地初 己录像动作 敌录像动作 己修前动作 敌修前动作 己修后动作 敌修后动作 录像精力流水 模拟伤害流水 模拟回复流水 修前先手 修后先手 场地录像 场地模拟 己录像末 敌录像末 己模拟末 敌模拟末 修前差异 修后差异 变化 复核入口',rounds)
    save(ROOT/'规则冲突.csv',rules,list(rules[0]))
    print(Counter((r[0],r[3]) for r in delta))
    print([r[1:6] for r in delta if r[0]=='obs' and r[3]=='新增'])
if __name__=='__main__':compare()
