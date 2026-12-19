"""将 P13 的离线 CSV 转为独立审阅页，不加载外部资源。"""
from collections import defaultdict
from html import escape
from pathlib import Path
import json
from replay_p13 import read_csv

ROOT=Path(__file__).parent
NAMES={'self':'己方','rival':'对方'}


def groups(folder,name):
    out=defaultdict(list)
    if name=='新增分歧' and not (folder/(name+'.csv')).exists():
        return out
    for r in read_csv(folder/(name+'.csv')):
        out[int(r['局']),int(r['回合'])].append(r)
    return out


def show(x):
    return escape(str(x),quote=True)


def number(hp):
    return hp if hp!='0' else '阵亡'


def detail(title,value):
    return '<details><summary>'+show(title)+'</summary><pre>'+show(value)+'</pre></details>'


def member(r):
    skills=json.loads(r['开场配招'])
    missing=set(json.loads(r['仅资料技能']))
    labels='　'.join(show(n)+(' *' if k in missing else '') for k,n in skills)
    now=json.loads(r['本轮录像动作'])
    names=dict(skills)
    casts='、'.join(show(names.get(k,k))+('（附加）' if ty==5 else '') for k,ty in now)
    hist=json.loads(r['此前录像动作'])
    text='\n'.join(f"第 {n} 回合   {names.get(k,k)}  [{k}]  类型 {ty}" for n,k,ty in hist)
    state=json.loads(r['前态'])
    for k,v in state.items():
        if isinstance(v,str):
            state[k]=json.loads(v)
    status='前排' if r['前排']=='True' else '已阵亡' if r['初血']=='0' else '场下'
    cls='front' if status=='前排' else 'bench'
    return (f'<tr class="{cls}"><td>{show(r["队格"])}　{show(r["宠物"])}<small>{status} · 血脉 {show(r["血脉"])}</small></td>'
            f'<td>{labels}<small>{casts or "本轮无录像动作块"}</small></td>'
            f'<td>{show(r["初血"])} → {show(r["末血"])}<small>盾 {show(r["初盾"])} → {show(r["末盾"])}</small></td>'
            '<td>'+detail('此前动作 '+str(len(hist)),text or '无')+
            detail('回合前状态',json.dumps(state,ensure_ascii=False,indent=2))+
            detail('本轮变化',r['末态变化'])+'</td></tr>')


def render(folder,phase=13):
    roster=groups(folder,'十二格')
    old=groups(folder,'原分歧复核')
    new=groups(folder,'新增分歧')
    tests=groups(folder,'同轮对照')
    history=groups(folder,'单来源对照')
    shared=groups(folder,'队伍状态')
    cases=groups(folder,'逐处判定') if phase==14 else {}
    hits=groups(folder,'威力修正') if phase==14 else {}
    nav=[]
    body=[]
    for j,n in sorted(roster):
        key=j,n
        rows=roster[key]
        assert len({(r['方'],r['队格']) for r in rows})==12
        anchor=f'g{j}r{n}'
        nav.append(f'<a href="#{anchor}">{j} · {n}</a>')
        body.append(f'<section id="{anchor}"><a href="#top" class="back">返回索引 ↑</a><h2>第 {j} 局　回合 {n}</h2>')
        for r in old[key]+new[key]:
            result=r.get('结果','新增分歧')
            val=r.get('现模拟末血',r.get('模拟末血',''))
            prior=f'　P{phase-1} 余血 '+r['原模拟末血'] if '原模拟末血' in r else ''
            body.append('<p class="case">'+show(f"{NAMES[r['方']]} · {r['宠物']}　{result}　　 录像 {number(r['录像末血'])}　模拟 {number(val)}{prior}")+'</p>')
        for r in cases.get(key,[]):
            body.append('<p>'+show(f"{NAMES[r['方']]} · {r['分类']}　首差 {r['首差']}　暴击条件末血 {r['暴击条件末血']}　阵亡失效假设 {r['阵亡失效']}　仅在场假设 {r['仅在场']}")+'</p>')
        for h in hits.get(key,[]):
            if int(h['来源数']):
                body.append('<p>'+show(f"{NAMES[h['攻方']]} · {h['技能']}　队伍倍率修正 {h['修正前']} → {h['修正后']}　{h['来源']}")+'</p>')
        start=rows[0]['引擎连续起点']
        if start!='1':
            body.append('<p>此前推演出现缺口，本段从第 '+show(start)+' 回合恢复。</p>')
        for group,title in [(tests,'仅本轮停用'),(history,'从开场停用')]:
            for r in group[key]:
                if r['正常格']==r['停用格'] and r['正常血']==r['停用血']:
                    continue
                name=r.get('宠物',r.get('来源宠物'))
                body.append('<p>'+show(f"{title} {NAMES[r['来源方']]} {r['来源格']} 号 {name} 的队伍修正　{NAMES[r['比较方']]} {r['正常格']} 号余血 {r['正常血']} → {r['停用格']} 号余血 {r['停用血']}")+'</p>')
        for side in NAMES:
            body.append('<h3>'+NAMES[side]+'</h3><div><table><thead><tr><th>队格与宠物</th><th>开场配招与本轮录像动作</th><th>模拟精力与盾</th><th>展开核查</th></tr></thead><tbody>')
            body.extend(member(r) for r in rows if r['方']==side)
            body.append('</tbody></table></div>')
            for r in shared[key]:
                if r['方']==side:
                    body.append(detail('队伍共享效果与场地','回合前\n'+r['前态']+'\n回合末\n'+r['末态']))
        body.append('</section>')
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>P13 · 阵亡分歧复核</title><style>
body{font:15px/1.65 system-ui,"Microsoft YaHei";background:#f1f5f8;color:#172f42;margin:auto;padding:3vw;max-width:1180px}
h1,h2{letter-spacing:.04em}h3,summary,a{color:#006e70}a{text-decoration:none}
nav{display:flex;flex-wrap:wrap;gap:6px}nav a{padding:5px 12px;background:white;border-radius:5px}
nav a:hover{background:#c3ede8}section{background:white;margin:26px auto;padding:2vw;border-radius:12px}
.case{background:#fff4df;padding:8px 14px;border-left:4px solid #c47821}.back{float:right}
table{border-collapse:collapse;min-width:800px;width:100%;table-layout:fixed}div{overflow:auto}
td,th{padding:8px 10px;text-align:left;border-bottom:1px solid #dae6eb;vertical-align:top}
th{background:#19394f;color:white;font-weight:500}th:nth-child(2){width:39%}
.front{background:#e6f6f2}small{display:block;color:#546979}summary{cursor:pointer}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px;max-height:320px;overflow:auto}
</style><body id="top"><h1>P13　阵亡分歧复核</h1>
<p>点选局号与回合。浅绿色标出回合开始时的前排，星号表示技能仅有资料或部分分支。展开查看此前录像动作和模拟状态，内部队格索引从 0 开始。</p>
<p>表内精力和盾为逐轮校正模式的模拟值。停用对照只关闭指定来源的队伍攻防与治疗修正，只列末血或队格发生变化的对照。阵亡判断吻合仍可能有精力差。</p>
<nav>'''+''.join(nav)+'</nav>'+''.join(body)+'</body></html>'
    if phase==14:
        page=page.replace('P13 · 阵亡','P14 · 阵亡').replace('P13　阵亡','P14　阵亡')
        page=page.replace('<nav>','<p>暴击条件复算和失效假设仅作对照，空数组表示无对应试算。倍率来源依次为方向、方、队格、宠物、百分数、是否在场、当时精力。</p><nav>')
    return page


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--phase',type=int,choices=(13,14),default=13)
    phase=parser.parse_args().phase
    (ROOT/f'P{phase}-十二格复核.html').write_text(render(ROOT/f'results/p{phase}',phase),encoding='utf8')
