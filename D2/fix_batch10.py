import all_rounds as ar
from all_rounds import *
targets=[(4,1),(7,1),(10,3),(19,28),(24,4),(8,13),(8,14),(21,37),(7,9),(29,14)]+[(int(r['局']),int(r['回合'])) for r in p.prev.read_csv(ar.OUT/'先手差异.csv')]
from collections import defaultdict
from unittest.mock import patch
import turn_core,runpy,csv
ROOT=Path('results/fix_batch10')
def run(label,full):
 dst=ROOT/label
 dst.mkdir(parents=True)
 rows={}
 class Log(HealthAudit):
  def prepare(self,tr,plan,view,prev,base,tables):
   self.key=base['局'],plan.number
   self.view=view
   super().prepare(tr,plan,view,prev,base,tables)
  def start(self,tr):
   HealthAudit.start(self,tr)
   if self.key in targets:
    g=tr.g
    rows[self.key]=dict(录像前态=[self.view[x] for x in KEYS],场地=self.view['clientField'],模拟前态=[snap(tr,i) for i in range(2)],连续起点=g.turn+1-tr.chain)
    g.ident=self.key
   else:tr.g.ident=None
  def finish(self,tr,trace,event,post,base,tables):
   if self.key in rows:
    rows[self.key].update(录像块=event['blocks'],录像末态=[post[x] for x in KEYS],录像场地=post['clientField'],模拟事件=trace,模拟末态=[snap(tr,i) for i in range(2)],模拟场地=tr.visible_field())
   if full:ar.Audit.finish(self,tr,trace,event,post,base,tables)
 orig=turn_core.prepare
 def probe(g,cmd,fields):
  acts,kinds=orig(g,cmd,fields)
  if getattr(g,'ident',None) in rows:
   info=[]
   for i,c in enumerate(cmd):
    f,m=g.info(i);pl=ladder.pets.get_plugin(f.name);a=acts[i]
    x=dict(宠物=f.name,血脉=f.talent,启用=f.awake,努力=f.ev,裸速=f.speed,键=[a.priority,str(a.speed),a.force],指令=c)
    if c.startswith('m'):
     s=f.skills[int(c[1:])]
     x.update(技能=s.name,基础=s.priority,插件=pl.priority_bonus(g,i,f,m,s),自身=g._priority(i,s),最终=g.final_priority(i,s))
    info.append(x)
   rows[g.ident]['排序']=info
  return acts,kinds
 class Both(Log,ar.Audit):
  def start(self,tr):
   Log.start(self,tr)
   if full:
    ar.Audit.start(self,tr)
    self.anchor.g.ident=None
 diag=Both()
 with patch('game.prepare',probe):
  if full:
   t,s=p11.run(paths,replay_type=FullReplay,diagnostics=diag)
   ar.OUT=dst/'data'
   p11.q.p.write(t,s,ar.OUT)
   (ar.OUT/'trace.json').write_text(json.dumps(diag.records,ensure_ascii=False),encoding='utf8')
   runpy.run_path('report_all_rounds.py')
  else:
   cat,_=p11.q.p.source.catalog()
   for j,(d,m) in enumerate(((d,m) for _,_,d,m,_ in p11.inputs(paths) if m),1):
    if any(j==a for a,b in targets):
     p11.audit(j,d,m,cat,p11.q.catalog(),defaultdict(list),replay_type=FullReplay,diagnostics=diag)
 assert len(rows)==len(targets)
 for (j,n),r in rows.items():
  (dst/f'{j:02d}-{n:02d}.json').write_text(json.dumps(r,ensure_ascii=False,indent=2,default=str),encoding='utf8')
if __name__=='__main__':run(sys.argv[1],sys.argv[1]=='after')
