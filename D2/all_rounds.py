from pathlib import Path
from collections import Counter
import replay_p14 as p
from replay_roster import *
paths=[Path.home()/'Downloads/battle-research-1797576137158.zip',Path('results/p81_1797238695144/paired-7.zip'),Path('../摸鱼战斗录像合集-20261213至14.zip'),*[Path.home()/'Downloads'/('battle-research-'+i+'.zip') for i in ['1797349178774','1797488169021','1797589783182']]]

import replay_p11 as p11
from replay_p12 import HealthAudit
from replay_state import statuses,field_name
from copy import deepcopy,copy
from random import Random
import sys
OUT=Path('results/all_rounds')
STAGES=(*p11.p9._STAGE_NAMES,'暴击')
def snap(tr,i):
 g=tr.g
 t=g.battle.teams[i]; f=g.info(i)[0]; u=t.front
 return dict(index=t.active+1,id=f.pid,name=f.name,hp=u.hp,maxHp=u.maximum,shield=u.shield,
  stages=[u.stages.get(k,0) for k in STAGES[:-1]]+[u.critical],
  skills=[dict(id=s.sid,pp=n) for s,n in zip(f.skills,g.pp[i][t.active])],status=sorted(set(u.ticks)&set(p11.STATUS.values())),
  extra=tr.snapshot(i))
def casts(trace):
 return [[e['side'],d['id'],d.get('follow',False),d.get('check',{}).get('hit'),d.get('critical'),d.get('roll')] for e in trace if e['event'] in ('效果','改向效果') for d in [e['detail']]]
class Fixed(Random):
 def randint(self,a,b):
  n=super().randint(a,b)
  if (a,b)==(80,100) and sys._getframe(1).f_code is ladder.Cast.attack.__code__:
   idx=self.idx; self.idx+=1
   return self.policy[idx%len(self.policy)]
  return n
class Audit(HealthAudit):
 def __init__(self):
  self.records=[]
 def prepare(self,tr,plan,view,prev,base,tables):
  self.plan=plan
  super().prepare(tr,plan,view,prev,base,tables)
 def start(self,tr):
  super().start(tr)
  self.anchor=copy(tr);self.anchor.g=deepcopy(tr.g)
 def finish(self,tr,trace,event,post,base,tables):
  super().finish(tr,trace,event,post,base,tables)
  moves=casts(trace)
  ends=[snap(tr,i) for i in range(2)]
  variants=[]
  if any(r[-1] is not None for r in moves) and (any(post[k] and post[k]['hp']!=ends[i]['hp'] for i,k in enumerate(KEYS)) or any(a!=b.hp for (i,k),(a,_,_) in self.before.items() for b in [tr.g.battle.teams[i].members[k-1]])):
   policies=[(80,),(100,)]
   if sum(r[-1]!=None for r in moves)>1:policies.extend([(80,100),(100,80)])
   for policy in policies:
    t=copy(self.anchor);t.g=deepcopy(self.anchor.g)
    rng=Fixed();rng.setstate(t.g.rng.getstate());rng.idx=0;rng.policy=policy;t.g.rng=rng
    try:events,_=t.advance(t.commands_for(self.plan,False))
    except (ValueError,NotImplementedError):continue
    if rng.idx and [x[:5] for x in casts(events)]==[x[:5] for x in moves] and all(team.active+1==ends[i]['index'] for i,team in enumerate(t.g.battle.teams)):
     variants.append([[u.hp for u in team.members] for team in t.g.battle.teams])
  self.records.append(dict(j=base['局'],n=base['回合'],ends=ends,moves=moves,variants=variants,field=tr.visible_field(),
    pre=[snap(self.anchor,i) for i in range(2)],start=base['回合']-tr.chain+1))
if __name__=='__main__':
 audit=Audit()
 t,s=p11.run(paths,replay_type=FullReplay,diagnostics=audit)
 p11.q.p.write(t,s,OUT)
 (OUT/'trace.json').write_text(json.dumps(audit.records,ensure_ascii=False),encoding='utf8')
 print(len(audit.records),len(t['核对']),s['局'])
