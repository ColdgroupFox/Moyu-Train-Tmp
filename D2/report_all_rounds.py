from all_rounds import *
import csv,html
import hashlib,os,zipfile
from collections import defaultdict
root=Path(os.environ['APPDATA'])/'Moyu/replays'
sources=defaultdict(list); raws={};logs={}
def ingest(src,name,data):
 if name.endswith('.jsonl'):
  key=hashlib.sha256(data).hexdigest()[:14];sources[key].append(src);raws[key]=data
 if name.endswith('.evidence.json'):
  logs[hashlib.sha256(data).hexdigest()[:14]]=json.loads(data)
archives=paths+[Path('fixtures/p73/four.zip'),*Path.home().joinpath('Downloads').glob('*回合.zip'),Path.home()/'Downloads/battle-research-1797238695144.zip']
selected=globals().get('game_ids')
for i,z in enumerate(archives if selected is None else [],1):
 with zipfile.ZipFile(z) as f:
  for name in f.namelist():ingest(str(i),name,f.read(name))
for file in (root.rglob('*') if selected is None else []):
 if file.is_file():ingest('local',file.name,file.read_bytes())

src=root.parent/'data/current'
lib={x['id']:x for x in json.loads((src/'spirits.json').read_text('utf-8-sig'))}
skill={x['id']:x for x in json.loads((src/'spirit_skills.json').read_text('utf-8-sig'))}
cat,_=p11.q.p.source.catalog()
def name(pid):return lib.get(pid,{}).get('name') or cat.get(pid,{}).get('pet') or str(pid)
def move(id):
 id=int(id)
 reg=ladder.pets.get_skill(id)
 return (skill.get(id,{}).get('name') or (reg.name if reg else '?'))+f'({id})'
def read(s):return p.prev.read_csv(OUT/(s+'.csv'))
def write(s,rows):
 if not rows:return
 with (OUT/(s+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
def by(s):
 a=defaultdict(list)
 for r in read(s):
  if r.get('轨道')=='校正':a[int(r['局']),int(r['回合'])].append(r)
 return a
def stages(st):return ' '.join(k+format(v,'+d') for k,v in zip(STAGES,st) if v) or '无'
def state(a):
 if not a:return '未提供'
 pp=' '.join(move(s['id'])+' '+str(s['pp']) for s in a['skills'])
 ab=' '.join(a['status'] if 'status' in a else sorted(statuses(a))) or ('无' if 'buffs' in a or 'status' in a else '未知')
 extra=[]
 if 'shield' in a:extra.append('盾 '+str(a['shield']))
 for v in a.get('guards',[]):extra.append('防控 '+move(v['skillId'])+' '+('永久' if v.get('permanent') else str(v.get('turns'))))
 for k,title in [('stageLockTurns','锁强'),('stageLockUntilTargetLeaves','换下解锁'),('sealTurns','封锁')]:
  if a.get(k):extra.append(title+str(a[k]))
 return f"{a['index']}号 {name(a['id'])} {a['hp']}/{a['maxHp']}  "+' '.join(extra)+'\n强化 '+stages(a['stages'])+'　异常 '+ab+'\nPP '+pp
def field(v):
 a=v['clientField']
 return (field_name(v) or '无')+' '+str(a.get('weatherLeft') or 0)
def act(b):
 typ=b['skillType'];id=b['skillId']
 if typ==2:return f'换到{id}号'
 if typ==4:return '退出'
 return ('附加 ' if typ==5 else '')+move(id)+(' 未命中' if b['miss']==1 else ' 暴击' if b['critical']==1 else '')
def blocks(e):return [b for b in e['blocks'] if b['kind']=='action' and b['actor']['side'] in SIDES]
def actions(e,i):return ' → '.join(str(b['actor']['slot'])+'号 '+act(b) for b in blocks(e) if b['actor']['side']==SIDES[i]) or '未见动作'
def simact(rec,i):return ' → '.join(('续段 ' if f else '')+move(id)+(' 未命中' if hit==False else ' 暴击' if crit else '') for j,id,f,hit,crit,_ in rec['moves'] if j==i) or '未见技能'
def val(s):
 try:return json.loads(s)
 except ValueError:return s
def show(x):
 if isinstance(x,list):return '、'.join(str(v) or '无' for v in x) or '无'
 if type(x)==bool:return '是' if x else '否'
 return {'self':'己','rival':'敌'}.get(str(x),str(x))
def rnd(rec,i,slot,sim,obs):
 vals=[sim]+[v[i][slot-1] for v in rec['variants']]
 lo,hi=min(vals),max(vals)
 return (lo<=obs<=hi and bool(obs)==bool(sim)),f'{lo}–{hi}'
records={(r['j'],r['n']):r for r in json.loads((OUT/'trace.json').read_text('utf8'))}
checks,turns,bench,damages,heals,realhp=map(by,['核对','回合','场下变化','伤害与吸收','治疗与转盾','录像精力'])
cases=[]; detail=[]; noise=[]; other=[]; coverage=[]
def keyed(row):return (row['局'],row['回合'])
def one(j,plan,e,view,post,m):
 n=plan.number;k=j,n
 rec=records.get(k)
 t=turns[k][0]
 a=dict(局=j,回合=n,状态=t['推演'],类型='',差异='',指令来源=' / '.join('未提供' if not x else x.source for x in plan.actions),合法性差异=t['合法性差异'],场地初=field(view) if view else '?',场地录像=field(post),场地模拟=' / '.join(f'{v or "无"} {l}' for v,l in rec['field']) if rec else '')
 for i,prefix in enumerate(['己','敌']):
  x=plan.actions[i]
  a[prefix+'指令']='未提供' if x is None else move(x.value) if x.kind==1 else '换到'+str(x.value)+'号' if x.kind==2 else '退出'
  a[prefix+'录像动作']=actions(e,i)
  a[prefix+'模拟动作']=simact(rec,i) if rec else '未推演'
  a[prefix+'初']=state(view[KEYS[i]]) if view else '?'
  a[prefix+'录像末']=state(post[KEYS[i]])
  a[prefix+'模拟末']=state(rec['ends'][i]) if rec else '未推演'
 cats=[];lines=[];filtered=[]
 def add(label,side,obj,obs,sim,notes='',skip=False):
  r=dict(局=j,回合=n,类别=label,方=side,目标=obj,录像=obs,模拟=sim,说明=notes)
  (noise if skip else detail).append(r)
  message=f'{side} {label} {obj}　录像 {obs}　模拟 {sim}  {notes}'
  if skip:filtered.append(message)
  else:cats.append(label);lines.append(message)
 if rec:
  for r in checks[k]:
   lab=r['项目']
   if r['一致']=='True' or lab=='变动槽PP':continue
   i=SIDES.index(r['方']) if r['方'] else None
   side='己敌'[i] if i!=None else '全场'
   tag=r['标识'];obs=val(r['录像']);sim=val(r['模拟'])
   if lab=='强化':
    for attr,l,h in zip(STAGES,obs,sim):
     if l!=h:add(lab,side,tag+' '+attr,l,h)
   elif lab=='末血':
    end=rec['ends'][i];slot=end['index']
    ok,span=rnd(rec,i,slot,sim,obs)
    start=next(h['初血'] for h in hp[k] if h['方']==r['方'])
    add('阵亡' if bool(obs)!=bool(sim) else '精力',side,tag,f'{start}→{obs}',f'{start}→{sim}','浮动试算末血 '+span,ok)
   elif lab=='末PP':
    raw=int(tag);slot=rec['ends'][i]['index']
    pre=rec['pre'][i]
    start=next((s['pp'] for s in pre['skills'] if alias(raw)==s['id'] and pre['index']==slot),'?')
    add('PP',side,move(raw),f'{start}→{obs}',f'{start}→{sim}')
   else:add(lab,side,move(tag) if tag.isdigit() else tag,show(obs),show(sim))
  for r in bench[k]:
   if r['一致']=='True':continue
   i=SIDES.index(r['方']);slot=int(r['格']);sim=int(r['模拟末血']);obs=int(r['录像末次快照'])
   ok,span=rnd(rec,i,slot,sim,obs)
   nm=name(next(x['id'] for x in m['opening']['teams'][SIDES[i]]['pets'] if x['slot']==slot))
   add('场下快照待核','己敌'[i],str(slot)+'号 '+nm,r['初血']+'→'+str(obs),r['初血']+'→'+str(sim),'末次快照非必然末血，试算 '+span,ok)
  if t['合法性差异']:add('指令合法性','全场','可选动作','已记录',t['合法性差异']+' 不可选','含反推动作，待核')
  for i in range(2):
   left=[alias(b['skillId']) for b in blocks(e) if b['actor']['side']==SIDES[i] and b['skillType']==1]
   right=[v[1] for v in rec['moves'] if v[0]==i]
   if left!=right and not any(x['项目']=='动作执行' and x['一致']=='False' and x['方']==SIDES[i] for x in checks[k]):
    add('技能序列待核','己敌'[i],'主动及续段','、'.join(map(move,left)) or '无','、'.join(map(move,right)) or '无','附加动作编码可能不同')
   if left==right:
    rb=[b for b in blocks(e) if b['actor']['side']==SIDES[i] and b['skillType']==1]
    sm=[v for v in rec['moves'] if v[0]==i]
    for seq,(b,v) in enumerate(zip(rb,sm),1):
     if seq==1 and any(z['项目']=='命中' and z['方']==SIDES[i] for z in checks[k]):continue
     if b['miss'] in (0,1) and v[3]!=None and bool(v[3])!=bool(not b['miss']):
      add('命中','己敌'[i],move(b['skillId'])+f' 第{seq}段',show(not b['miss']),show(v[3]))
     elif b['miss']==0 and b['critical'] in (0,1) and v[4]!=None and bool(b['critical'])!=bool(v[4]):
      add('暴击','己敌'[i],move(b['skillId'])+f' 第{seq}段',show(bool(b['critical'])),show(v[4]))
  a['状态']='有差异' if cats else '仅浮动' if filtered else '可比项一致'
 a['类型']='、'.join(dict.fromkeys(cats));a['差异']='\n'.join(lines);a['浮动剔除']='\n'.join(filtered)
 a['录像精力流水']='\n'.join(f"{r['方']} {r['格']}号 {r['技能']} {r['前值']} {int(r['变化']):+} 余{r['录像余量']}" for r in realhp[k])
 a['模拟伤害流水']='\n'.join(f"{r['出手方']} {r['技能']} {r['类型']} 减免后{r['减免后']} 吸收{r['吸收']} 实扣{r['实扣']}" for r in damages[k])
 a['模拟回复流水']='\n'.join(f"{r['方']} {r['宠物']} {r['来源']} 请求{r['请求']} 实变{r['实际变化']}" for r in heals[k])
 cases.append(a)
hp=by('精力对照')
games=[(d,m) for _,_,d,m,_ in p11.inputs(paths) if m]
for j,(d,m) in enumerate(games,1):
 if selected is not None and j not in selected:continue
 posts={v['resultRound']:v for v in d['events'] if v['phase']=='result'}
 views={n:v for n,v,_,_ in p11.q.contexts(d,m)}
 events={e['round']:e for e in p11.raw.settlements(m)}
 for plan in p.prev.plans(m['events']):one(j,plan,events[plan.number],views[plan.number],posts[plan.number],m)
 group=[r for r in cases if r['局']==j]
 coverage.append(dict(局=j,记录回合=len(group),完成=sum((j,r['回合']) in records for r in group),差异回合=sum(bool(r['类型']) for r in group),说明='配对校正'))
write('逐轮全表',cases)
write('差异回合',[r for r in cases if r['类型']])
write('差异逐项',detail)
write('浮动排除',noise)
print(Counter(x['状态'] for x in cases),Counter(x['类别'] for x in detail),len(noise))
for key,vs in [('species',lib),('moves',skill)]:
 for id,v in vs.items():
  if str(id) not in META[key]:META[key][str(id)]={k:v[k] for k in next(iter(META[key].values())) if k in v}
rawmatches=[]
import io
p11=p.prev.p11
for k,v in sources.items():
 if v==['local'] or v==['3','8']:
  matches,errors=p11.raw._decode(io.BytesIO(raws[k]),hashlib.sha256())
  rawmatches.extend(matches)
rawmatches.sort(key=lambda m:-len(p11.raw.settlements(m)))
for j,m in enumerate(rawmatches,35):
 ev=p11.raw.settlements(m);tr=None
 note='只有开场' if not ev else ''
 try:tr=FullReplay(m['opening'],cat)
 except (ValueError,KeyError,IndexError) as ex:note='首发配招超过四个技能' if str(ex)=='10' else str(ex)
 done=0
 for e,plan in zip(ev,p.prev.plans(m['events']),strict=True):
  r=dict(局=j,回合=e['round'],己录像动作=actions(e,0),敌录像动作=actions(e,1),己模拟初='',敌模拟初='',己模拟末='',敌模拟末='',可见末次影响='',推演='')
  impacts={}
  for b in e['blocks']:
   for imp in b.get('impacts',[]):
    if imp.get('side') not in SIDES:continue
    label='己敌'[SIDES.index(imp['side'])]+str(imp['slot'])+'号'
    if imp.get('hpObserved'):impacts[label+'精力']=imp['hpLeft']
    if imp.get('pp'):impacts[label+'PP']=imp['pp']
  r['可见末次影响']=' '.join(k+str(v) for k,v in impacts.items())
  if tr and not note:
   try:
    for i in range(2):r['己敌'[i]+'模拟初']=state(snap(tr,i))
    tr.forward(plan)
    for i in range(2):r['己敌'[i]+'模拟末']=state(snap(tr,i))
    done+=1
   except (ValueError,NotImplementedError,IndexError,KeyError) as ex:note=str(ex)
  r['推演']=note or '仅连续，无配对快照'
  other.append(r)
 coverage.append(dict(局=j,记录回合=len(ev),完成=done,差异回合='不可判定',说明='缺附件 '+note+(' · 双视角候选' if j in (36,37) and p11.raw.candidate(*rawmatches[1:3]) else '')))
print(coverage[-6:])
write('未配对录像',other)
write('覆盖',coverage)
def save_page():
 data=json.dumps([cases,detail,other,coverage],ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
 page=Path('all_rounds_template.html').read_text('utf8').replace('__COUNT__',str(sum(bool(x['类型']) for x in cases)))
 if selected is not None:
  import re
  page=re.sub(r'<h1>逐回合差异审阅</h1><p>.*?</p>',f'<h1>逐回合差异审阅</h1><p>{len(coverage)} 局配对 · {len(records)} 轮完成校正 · {sum(bool(x["类型"]) for x in cases)} 轮有差异 · {sum(x["类别"]=="阵亡" for x in detail)} 处阵亡分歧</p>',page)
  page=re.sub(r'<p>1–34 .*?</p>','<p>仅含所选配对录像，保留原局号。self 为己方，rival 为敌方。</p>',page)
 (OUT/'逐回合审阅.html').write_text(page.replace('__DATA__',data),encoding='utf8')
save_page()
write('未完成回合',[r for r in cases if keyed(r) not in records and r['状态']!='退出帧'])
write('分项统计',[dict(类别=k,涉及回合=len({keyed(r) for r in detail if r['类别']==k}),条数=v) for k,v in Counter(r['类别'] for r in detail).most_common()])
with zipfile.ZipFile(OUT.parent/'全部录像逐回合差异.zip','w',zipfile.ZIP_DEFLATED) as z:
 for f in sorted(OUT.iterdir()):
  if f.is_file():z.write(f,f.name)
