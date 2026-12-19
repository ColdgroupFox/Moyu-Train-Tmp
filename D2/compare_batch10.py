"""离线差分，保留同一技能多条记录的重数。"""
from fix_batch10 import ROOT, ar, p, targets, json, csv
from collections import Counter

def read(d,k):
    return p.prev.read_csv(d/(k+'.csv'))

def write(name,header,rows):
    with (ROOT/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(header)
        w.writerows(rows)

def values(d):
    r=read(d,'逐轮全表')
    items=read(d,'差异逐项')
    s=json.loads((d/'summary.json').read_text('utf8'))
    assert s['局']==34 and len(r)==1308
    counts=Counter(v['状态'] for v in r)
    kinds=[set(v['类型'].split('、')) for v in r if v['状态']=='有差异']
    unsure={'场下快照待核','技能序列待核'}
    rng={'命中','暴击'}
    return dict(校正完成=s['校正']['完成'],**counts,含非待核非命暴项=sum(bool(k-unsure-rng) for k in kinds),
                整轮排除命暴=sum(bool(k-unsure) and not k&rng for k in kinds),
                再排除合法性=sum(bool(k-unsure-{'指令合法性'}) and not k&rng for k in kinds),
                **Counter(x['类别'] for x in items),先手硬冲突=len(read(d,'先手差异')),
                连续完成=s['连续']['完成'],首差=s['连续']['首差'])

old,new=ar.OUT,ROOT/'after/data'
stats=list(map(values,[old,new]))
print(stats)
(ROOT/'统计.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf8')
for table,fields in [('差异逐项','局 回合 类别 方 目标'),('先手差异','局 回合 己技能 敌技能'),('逐局','局 轨道 完成 首差轮 首差项 首次中断轮 中断原因')]:
    def counter(d):
        return Counter(tuple(r[k] for k in fields.split()) for r in read(d,table))
    a,b=counter(old),counter(new)
    print(table,'新增',b-a,'减少',sum((a-b).values()))
    write(table+'增减',['变化',*fields.split()],[[label,*k] for label,d in [('新增',b-a),('移除',a-b)] for k in d.elements()])

def bykey(d):
    data={}
    for x in read(d,'差异逐项'):
        key=tuple(x[a] for a in '局 回合 类别 方 目标'.split())
        data.setdefault(key,[]).append((x['录像'],x['模拟']))
    return data
a,b=bykey(old),bykey(new)
write('逐项变化','局 回合 类别 方 目标 原录像模拟 新录像模拟'.split(),
      [[*k,a.get(k),b.get(k)] for k in sorted(a.keys()|b.keys(),key=lambda k:(int(k[0]),int(k[1]),k[2:])) if a.get(k)!=b.get(k)])
def grab(j,n,sub):
    return json.loads((ROOT/sub/f'{j:02d}-{n:02d}.json').read_text('utf8'))
rows=[]
for j,n in targets:
    for sub in ('baseline','after'):
        x=grab(j,n,sub)
        for side,r in zip('己敌',x['排序']):
            rows.append([j,n,sub,side,*[r.get(k) for k in '宠物 技能 血脉 启用 努力 基础 插件 自身 最终 键'.split()]])
write('排序诊断','局 回合 版本 方 宠物 技能 血脉 启用 努力 基础 插件 自身 最终 键'.split(),rows)

def continuous(d):
    return Counter((r['局'],r['回合'],k) for r in read(d,'回合') if r['轨道']=='连续'
                   for k in r['差异项'].split(',') if k)
a,b=continuous(old),continuous(new)
print('连续新增',b-a)
write('连续增减',['变化','局','回合','差异项'],[[s,*k] for s,c in [('新增',b-a),('移除',a-b)] for k in c.elements()])

def rounds(d):
    return {(int(v['局']),int(v['回合'])):v for v in read(d,'逐轮全表')}
a,b=rounds(old),rounds(new)
assert a.keys()==b.keys()
def log(path,s):
    path.write_text(s,encoding='utf8')
parts=['# 21 处锚点逐回合记录','排序键按有效先手、速度、强制标记展示。基础和自身插件分列，最终先手包含对手修正。展开原始记录可查到双方前态、资源、录像动作块、模拟事件和末态。']
for j,n in targets:
    k=j,n
    parts.extend([f'## 局 {j} R{n}',a[k]['己录像动作']+' 对 '+a[k]['敌录像动作'],
                  (a[k]['类型'] or a[k]['状态'])+' → '+(b[k]['类型'] or b[k]['状态'])])
    for sub,title,table in [('baseline','修复前',a),('after','修复后',b)]:
        x=grab(j,n,sub)
        parts.extend([f'### [{title}]({sub}/{j:02d}-{n:02d}.json)',
                      '场地 '+table[k]['场地初']+' → 录像 '+table[k]['场地录像']+' / 模拟 '+table[k]['场地模拟'],
                      '~~~text',*[table[k][side+'初'] for side in '己敌'],'~~~',
                      '~~~json',json.dumps(x['排序'],ensure_ascii=False,indent=2),'~~~',
                      '<details><summary>双方前态、逐动作流水和结算</summary>','~~~json',
                      json.dumps(x,ensure_ascii=False,indent=2),'~~~','</details>'])
log(ROOT/'锚点流水.md','\n\n'.join(parts))
print('新增差异轮',[k for k in a if b[k]['状态']=='有差异' and a[k]['状态']!='有差异'])
print('消失差异轮',[k for k in a if a[k]['状态']=='有差异' and b[k]['状态']!='有差异'])
