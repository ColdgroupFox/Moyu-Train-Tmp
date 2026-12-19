"""对比校正与连续结果，仅写 Batch 11 目录。"""
import csv, json, shutil
from collections import Counter, defaultdict
from fix_batch11 import ROOT, BASE

control=ROOT/'control/data'
final=ROOT/'final/data'
def read(d,name):
    with (d/(name+'.csv')).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def write(name,header,rows):
    with (ROOT/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(header.split())
        w.writerows(rows)

def key(r):
    return int(r['局']),int(r['回合'])

def js(d,name):
    return json.loads((d/(name+'.json')).read_text(encoding='utf8'))

def stats(d):
    t=read(d,'逐轮全表')
    k=Counter(r['状态'] for r in t)
    items=read(d,'差异逐项')
    s=js(d,'summary')
    assert s['局']==34 and len(t)==1308
    return dict(校正完成=s['校正']['完成'],可比项一致=k['可比项一致'],仅浮动=k['仅浮动'],有差异=k['有差异'],
                排除待核=len({key(r) for r in items if '待核' not in r['类别']}),
                再排除合法性=len({key(r) for r in items if '待核' not in r['类别'] and '待核' not in r['说明']}),
                **Counter(r['类别'] for r in items),先手硬冲突=len(read(d,'先手差异')),连续完成=s['连续']['完成'])

def check():
    rows=[]
    for p in sorted(BASE.iterdir()):
        if p.suffix not in ('.csv','.json'):
            continue
        rows.append(['默认',p.name,p.read_bytes()==(control/p.name).read_bytes()])
        if p.suffix=='.csv':
            a,b=[[r for r in read(d,p.stem) if r.get('轨道')=='连续'] for d in [BASE,final]]
            if a or b:
                rows.append(['连续',p.name,a==b])
    rows.append(['连续','summary.json',js(BASE,'summary')['连续']==js(final,'summary')['连续']])
    write('零回归核对','模式 表 一致',rows)
    print('回归',Counter(x[0] for x in rows))
    assert all(x[-1] for x in rows)
    a,b=stats(BASE),stats(final)
    statsrows=[[k,a.get(k,0),b.get(k,0),b.get(k,0)-a.get(k,0)] for k in dict.fromkeys([*a,*b])]
    write('同口径对照','项目 Batch10 Batch11 变化',statsrows)
    print(statsrows)

def delta():
    def items(d):
        return Counter(tuple(r[k] for k in ('局','回合','类别','方','目标')) for r in read(d,'差异逐项'))
    a,b=items(BASE),items(final)
    write('差异增减','变化 局 回合 类别 方 目标',[[tag,*row] for tag,x in [('新增',b-a),('消失',a-b)] for row in x.elements()])
    print('新增',Counter(r[2] for r in (b-a).elements()),'消失',sum((a-b).values()))
    a,b=[{key(x) for x in read(d,'差异回合')} for d in (BASE,final)]
    print('新增整轮',sorted(b-a),'移除',len(a-b))

def anchors():
    cases=[(18,n) for n in range(16,24)]+[(7,9),(29,14),(1,14),(1,16)]+[(9,n) for n in range(50,55)]+[(19,58),(30,12)]
    rows=[]
    for label,d in [('B10',BASE),('B11',final)]:
        trace={(r['j'],r['n']):r for r in js(d,'trace')}
        order={key(r):r for r in read(d,'先手边界')}
        turns={key(r):r for r in read(d,'逐轮全表')}
        def state(p):
            mem=json.loads(p['extra']['资源与被动'])
            return f"{p['name']} HP{p['hp']} 异常{p['status']} "+str({k:mem[k] for k in ['mana','mozhang','maodou_clothes','shadow'] if k in mem})
        for k in cases:
            r=trace[k]
            t=turns[k]
            seq=order.get(k,{})
            rows.append([*k,label,t['己录像动作'],t['敌录像动作'],t['己模拟动作'],t['敌模拟动作'],
                         *[state(p) for v in ('pre','ends') for p in r[v]],
                         *[seq.get(x) for x in ['己先手','敌先手','推算','实际','结果']],
                         t['类型'],t['差异'],t['己初'],t['敌初'],t['己录像末'],t['敌录像末'],t['己模拟末'],t['敌模拟末']])
    write('锚点逐轮对照','局 回合 版本 己录像动作 敌录像动作 己模拟动作 敌模拟动作 己前态 敌前态 己末态 敌末态 己先手 敌先手 推算 实际 结果 差异项 明细 己初 敌初 己录像末 敌录像末 己模拟末 敌模拟末',sorted(rows))

def rank():
    turns={key(r):r for r in read(final,'逐轮全表')}
    trace={(r['j'],r['n']):r for r in js(final,'trace')}
    groups=defaultdict(list)
    special=Counter()
    for x in read(final,'差异逐项'):
        k=key(x)
        t=turns[k]
        cat=x['类别']
        if '待核' in cat or cat=='指令合法性':
            continue
        side=x['方']
        if side in ('己','敌'):
            i='己敌'.index(side)
            pre=trace[k]['pre'][i]
            end=trace[k]['ends'][i]
            pet=end['name'] if cat in ('精力','异常','阵亡','强化','PP') else pre['name']
            skill=t[side+'指令'] or '缺指令'
            if cat in ('PP','支付后PP','命中','暴击'):
                skill=x['目标'].split(' 第')[0]
            elif pre['name']!=pet:
                skill='换入后'
            if pet=='塞勒姆':
                special[cat]+=1
        else:
            pet=' / '.join(p['name'] for p in trace[k]['pre'])
            skill=t['己指令']+' / '+t['敌指令']
        groups[pet,skill,cat].append(k)
    rows=[[*g,len(v),len(set(v)),'、'.join(f'{j}局R{n}' for j,n in dict.fromkeys(v))] for g,v in groups.items()]
    rows.sort(key=lambda r:(-r[3],-r[4],r[0],r[1]))
    print('塞勒姆',special,'Top10',[r[:5] for r in rows[:10]])
    write('硬差异聚类','宠物 技能 类别 条数 回合数 样本',rows)
    write('Top10','宠物 技能 类别 条数 回合数 样本',rows[:10])

if __name__=='__main__':
    check()
    delta()
    anchors()
    rank()
    for name in ('rng_rule_conflicts','rng_events'):
        shutil.copyfile(final.parent/(name+'.csv'),ROOT/(name+'.csv'))
    events=read(ROOT,'rng_events')
    print(Counter((r['处理'],r['类别']) for r in events))
    modes=Counter((r['类别'],r['依据']) for r in events if r['处理']=='规则冲突')
    write('冲突模式','类别 依据 条数',[[*k,n] for k,n in modes.most_common()])
    print(modes)
