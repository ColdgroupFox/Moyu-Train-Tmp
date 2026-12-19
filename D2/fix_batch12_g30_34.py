"""五局原文、校正结算与双轨审计。"""
from fix_batch11 import ar,Audit,ObservedReplay,save
from pathlib import Path
import os,json,sys,runpy,re
ROOT=Path('results/fix_batch12_g30_34')
IDS=range(30,35)
def dump(p,x):
    p.write_text(json.dumps(x,ensure_ascii=False,default=str),encoding='utf8')
def evidence():
    root=ROOT/'evidence'
    root.mkdir(parents=True)
    def load(k):
        return json.loads((Path(os.environ['APPDATA'])/'Moyu/data/current'/(k+'.json')).read_text('utf-8-sig'))
    skills={r['id']:r for r in load('spirit_skills')}
    pets={r['id']:r for r in load('spirits')}
    desc=load('skill_desc')
    blood=load('talents')
    weather={r['id']:r['tooltip'] for r in load('weathers')}
    games=[(d,m) for _,_,d,m,_ in ar.p11.inputs(ar.paths) if m]
    alltext={}
    for j in IDS:
        d,m=games[j-1]
        post={x['resultRound']:x for x in d['events'] if x['phase']=='result'}
        views={n:v for n,v,_,_ in ar.p11.q.contexts(d,m)}
        events=ar.p11.raw.settlements(m)
        lines=[f'# 局 {j} 配招与原文','来源为本机 Moyu 的 spirits、talents、spirit_skills、skill_desc、weathers。技能按录像开场槽位列出，血脉按录像等级记录。']
        extra=set()
        for side,t in m['opening']['teams'].items():
            for p in t['pets']:
                item=pets[p['id']]
                name=item['name']
                talent=blood.get(str(p['blood']['id']),{})
                title=f"{name} · {'/'.join(ar.ladder.TYPES[k] for k in item['features'])} · {talent.get('name','缺')} Lv{p['blood']['level']} {talent.get('des','')}"
                lines.append(f"## {side} {p['slot']} 号 "+title)
                alltext[title]=title
                for s in p['skills']:
                    sid=s['id']
                    extra.add(sid)
                    a=skills.get(sid,{})
                    b=desc.get(str(sid),{})
                    words=list(dict.fromkeys(v for v in [a.get('description'),a.get('description2'),b.get('desc'),b.get('desc2')] if v))
                    line=f"{sid} {a.get('name','缺')} "+(' '.join(words) or '缺原文')
                    lines.append(line)
                    alltext[sid]=line
        for k in sorted({v['clientField']['weatherId'] for v in [*post.values(),*views.values()] if v}):
            if k:lines.append(weather.get(k,f'{k} 缺场地原文'))
        print(j,[b['skillId'] for e in events for b in e['blocks'] if b.get('skillType')==1 and b['skillId'] not in extra][:10])
        (root/f'{j}.md').write_text('\n\n'.join(lines),encoding='utf8')
        dump(root/f'{j}.json',[dict(回合=e['round'],前态=views.get(e['round']),动作=e['blocks'],末态=post[e['round']]) for e in events])
    (root/'去重原文.txt').write_text('\n'.join(alltext.values()),encoding='utf8')
class Capture:
    def finish(self,tr,trace,event,post,base,tables):
        super().finish(tr,trace,event,post,base,tables)
        self.records[-1]['trace']=trace
class On(Capture,Audit):pass
class Off(Capture,ar.Audit):pass
def run(label,on):
    dst=ROOT/label/('obs' if on else 'default')
    data=dst/'data'
    audit=On() if on else Off()
    t,s=ar.p11.run(ar.paths,replay_type=ObservedReplay if on else ar.FullReplay,diagnostics=audit,game_ids=IDS)
    assert s['局']==5 and {r['局'] for r in t['逐局']}==set(IDS)
    ar.p11.q.p.write(t,s,data)
    dump(data/'trace.json',audit.records)
    if on:
        for key,rows in [('rng_events',audit.decisions),('rng_rule_conflicts',[r for r in audit.decisions if r['处理']=='规则冲突'])]:
            save(dst/(key+'.csv'),rows,list(audit.decisions[0]))
    ar.OUT=data
    runpy.run_path('report_all_rounds.py',init_globals={'game_ids':IDS})
if __name__=='__main__':
    if sys.argv[1]=='sources':evidence()
    else:
        for on in [True,False]:run(sys.argv[1],on)
