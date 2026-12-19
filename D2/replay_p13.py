"""P13 两队全员追溯，回放结果仅用于校正和对照。"""
import argparse
from collections import Counter, defaultdict
from copy import copy, deepcopy
import csv
from pathlib import Path

from replay_p12 import HealthAudit, p11
from replay_roster import FullReplay, executable
from replay_state import SIDES, KEYS, alias, compact
from replay_lineup import plans

BASE=Path(__file__).parent/'results'/'p12'

# 只标注已能由插件中的判据直接定位的来源，其他来源保留队格和修正类型。
SOURCE={'圣灵草王':'自然之友','弥迹辛西娅':'花蕾滋养','光之雪莉':'圣光祝福',
        '墨菲斯':'写生与着色','美狄亚':'怅语别吟','朝曦冰夕':'太初觉醒','龙之飞儿':'真龙水晶'}


def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def baseline(folder=BASE):
    cases=defaultdict(list)
    for row in read_csv(folder/'阵亡差异.csv'):
        cases[int(row['局']),int(row['回合'])].append(row)
    return cases


def state(g,i,k):
    t=g.battle.teams[i]
    p=t.members[k]
    return dict(在场=t.active==k,精力=p.hp,护盾=p.shield,强化=compact(p.stages),
        异常=compact(p.ticks),PP=compact(g.pp[i][k]),防护=compact(p.defence),
        修正=compact(p.modifiers),效果=compact(p.buffs),技能与血脉状态=compact(g.memory[i][k]),
        标记=compact([vars(x) for x in g.battle.marks if x.owner==(i,k)]))


def shared(g,i):
    t=g.battle.teams[i]
    return compact(dict(共享=t.shared,队伍效果=g.team_auras[i],场地=vars(g.board.sides[i]),
        过期=vars(g.expired.sides[i]),锁强=t.stage_locks,
        标记=[vars(x) for x in g.battle.marks if x.owner==(i,None)]))


def actions(event):
    for b in event['blocks']:
        if b['kind']=='action' and b['skillType'] in (1,5) and b['actor']['side'] in SIDES:
            yield SIDES.index(b['actor']['side']),b['actor']['slot']-1,b['skillId'],b['skillType']


def simulate_without(d,m,cat,owner,rounds,replay_type=FullReplay):
    """从开场重新推演，只将一个来源的攻防及治疗队伍修正还原为中性值。"""
    posts={e['resultRound']:e for e in d['events'] if e['phase']=='result'}
    ctx={n:v for n,v,_,_ in p11.q.contexts(d,m)}
    events={e['round']:e for e in p11.raw.settlements(m)}
    tr=None
    audit=HealthAudit()
    out={}
    for plan in plans(m['events']):
        n=plan.number
        if n>max(rounds):
            break
        if any(a and a.kind==4 for a in plan.actions):
            continue
        try:
            if not ctx[n]:
                raise ValueError('缺前态')
            if tr is None:
                tr=replay_type(m['opening'],cat)
                tr.g.disabled=owner
            audit.prepare(tr,plan,ctx[n],posts.get(n-1),{},defaultdict(list))
            tr.correct(n,ctx[n])
            tr.advance(tr.commands_for(plan,False))
            if n in rounds:
                out[n]=[(t.active+1,t.front.hp) for t in tr.g.battle.teams]
            p11.update_bench(tr,events[n])
        except (ValueError,NotImplementedError):
            tr=None
    return out


class SquadAudit(HealthAudit):
    def __init__(self,cases):
        self.cases=cases
        self.rounds={}
        self.sources=defaultdict(set)

    def prepare(self,tr,plan,view,prev,base,tables):
        self.key=base['局'],plan.number
        self.plan=plan
        tr.g.modifiers_log.clear()
        super().prepare(tr,plan,view,prev,base,tables)

    def start(self,tr):
        super().start(tr)
        self.start_round=tr.g.turn+1-tr.chain
        self.entry_mods=tr.g.modifiers_log[:]
        self.anchor=copy(tr)
        self.anchor.g=deepcopy(tr.g)

    def finish(self,tr,trace,event,post,base,tables):
        super().finish(tr,trace,event,post,base,tables)
        g=tr.g
        j,n=self.key
        for kind,i,k,target,value,active in self.entry_mods+g.modifiers_log:
            self.sources[j].add((i,k))
            tables['队伍修正'].append(dict(base,来源方=SIDES[i],来源格=k+1,宠物=g.spec[i][k].name,
                效果来源=SOURCE.get(g.spec[i][k].name,''),当时在场=active==k,类别=kind,目标方=SIDES[target],修正=compact(value)))
        for i,row in enumerate(g.spec):
            for k,f in enumerate(row):
                if g.battle.teams[i].active==k or k+1==self.active[i]:
                    continue
                old=self.before[i,k+1]
                p=g.battle.teams[i].members[k]
                if (old[0],old[2])!=(p.hp,p.shield):
                    tables['场下精力与盾'].append(dict(base,方=SIDES[i],格=k+1,宠物=f.name,
                        初血=old[0],末血=p.hp,初盾=old[2],末盾=p.shield))
        new_case=any(real and real['index']==t.active+1 and real['id']==g.info(i)[0].pid
                     and (real['hp']==0)!=(t.front.hp==0)
                     for i,t in enumerate(g.battle.teams) for real in [post[KEYS[i]]])
        if self.key not in self.cases and not new_case:
            return
        initial=self.anchor.g
        self.pre={(i,k):state(initial,i,k) for i,row in enumerate(initial.spec) for k in range(len(row))}
        self.shared_pre=[shared(initial,i) for i in (0,1)]
        self.rounds[self.key]=[(t.active+1,t.front.hp) for t in g.battle.teams]
        # 同一份回合前态和 RNG，保留此前累积的盾、PP、印记等，仅隔离本轮修正。
        for owner,k in sorted({(i,k) for _,i,k,_,_,_ in g.modifiers_log}):
            trial=copy(self.anchor)
            trial.g=deepcopy(self.anchor.g)
            trial.g.disabled=(owner,k)
            trial.advance(trial.commands_for(self.plan,False))
            for side,t in enumerate(trial.g.battle.teams):
                slot,hp=self.rounds[self.key][side]
                same=slot==t.active+1
                real=post[KEYS[side]]
                tables['同轮对照'].append(dict(base,来源方=SIDES[owner],来源格=k+1,宠物=g.spec[owner][k].name,
                    效果来源=SOURCE.get(g.spec[owner][k].name,''),比较方=SIDES[side],正常格=slot,停用格=t.active+1,
                    正常血=hp,停用血=t.front.hp,录像血=real['hp'] if real and real['index']==slot else None,
                    阵亡变化=(hp==0)!=(t.front.hp==0) if same else None))
        for i,row in enumerate(g.spec):
            tables['队伍状态'].append(dict(base,方=SIDES[i],前态=self.shared_pre[i],末态=shared(g,i)))
            for k,f in enumerate(row):
                a=self.pre[i,k]
                b=state(g,i,k)
                pet=tr.roster[i][k+1]
                unknown=[s['id'] for s in pet['skills'] if not executable(f,alias(s['id']))]
                tables['十二格'].append(dict(base,原分歧回合=self.key in self.cases,方=SIDES[i],队格=k+1,编号=f.pid,宠物=f.name,
                    开场配招=compact([(s['id'],v.name) for s,v in zip(pet['skills'],f.skills,strict=True)]),
                    血脉=f.talent if f.awake else '未启用',仅资料技能=compact(unknown),
                    引擎连续起点=self.start_round,前排=a['在场'],初血=a['精力'],末血=b['精力'],
                    初盾=a['护盾'],末盾=b['护盾'],前态=compact(a),末态变化=compact({x:v for x,v in b.items() if v!=a[x]}),
                    本轮录像动作=compact([(s,ty) for side,slot,s,ty in actions(event) if (side,slot)==(i,k)]),
                    本轮引擎出招=compact([(s,follow) for side,slot,s,follow in g.casts if (side,slot)==(i,k)])))


def review(paths,tests,diag,tables):
    tables['单来源对照']=[]
    tables['对照中断']=[]
    cat,_=p11.q.p.source.catalog()
    j=0
    for _,_,d,m,_ in p11.inputs(paths):
        if not m:
            continue
        j+=1
        rounds={n for match,n in tests if match==j}
        if not rounds:
            continue
        history=defaultdict(list)
        slots={(r['回合'],r['方'],r['队格']):r for r in tables['十二格'] if r['局']==j}
        for event in p11.raw.settlements(m):
            n=event['round']
            if n in rounds:
                for (num,side,slot),row in slots.items():
                    if num==n:
                        row['此前录像动作']=compact(history[side,slot])
            for i,k,sid,ty in actions(event):
                history[SIDES[i],k+1].append([n,sid,ty])
        for i,k in sorted(diag.sources[j]):
            affected={r['回合'] for r in tables['队伍修正'] if r['局']==j and
                      r['来源方']==SIDES[i] and r['来源格']==k+1}
            targets={n for n in rounds if n>=min(affected) and (j,n) in diag.rounds}
            if not targets:
                continue
            alt=simulate_without(d,m,cat,(i,k),targets)
            for n in sorted(targets):
                base=diag.rounds[j,n]
                if n not in alt:
                    tables['对照中断'].append(dict(局=j,回合=n,来源方=SIDES[i],来源格=k+1))
                    continue
                for side,(normal,muted) in enumerate(zip(base,alt[n])):
                    tables['单来源对照'].append(dict(局=j,回合=n,来源方=SIDES[i],来源格=k+1,
                        来源宠物=slots[n,SIDES[i],k+1]['宠物'],本轮有修正=n in affected,比较方=SIDES[side],
                        正常格=normal[0],停用格=muted[0],正常血=normal[1],停用血=muted[1],
                        同格差额=normal[1]-muted[1] if normal[0]==muted[0] else None,
                        阵亡变化=(normal[1]==0)!=(muted[1]==0) if normal[0]==muted[0] else None))


def run(paths,folder=BASE,*,replay_type=FullReplay,audit_type=SquadAudit):
    cases=baseline(folder)
    diag=audit_type(cases)
    tables,s=p11.run(paths,replay_type=replay_type,diagnostics=diag)
    prior=read_csv(folder/'阵容.csv')
    if len(prior)!=len(tables['阵容']) or any(any(str(row[key])!=v for key,v in old.items())
            for row,old in zip(tables['阵容'],prior)):
        raise ValueError('与原始对照批次阵容或顺序不符')
    health={(r['局'],r['回合'],r['方']):r for r in tables['精力对照']}
    roster=defaultdict(list)
    for r in tables.get('十二格',[]):
        roster[r['局'],r['回合']].append(r)
    for key,group in cases.items():
        j,n=key
        rows=roster[key]
        for old in group:
            r=health.get((j,n,old['方']))
            if r and (r['格']!=int(old['格']) or r['宠物']!=old['宠物'] or r['录像末血']!=int(old['录像末血'])):
                raise ValueError('对照身份或录像末血不一致')
            missing=[a['宠物'] for a in rows if a['仅资料技能']!='[]']
            tables.setdefault('原分歧复核',[]).append(dict(局=j,回合=n,方=old['方'],格=old['格'],宠物=old['宠物'],
                录像末血=old['录像末血'],原模拟末血=old['模拟末血'],现模拟末血=r['模拟末血'] if r else None,
                结果=('仍有分歧' if not r['阵亡一致'] else '阵亡判断吻合') if r else '无法对齐',
                队格数=len(rows),含资料槽=compact(missing),连续起点=rows[0]['引擎连续起点'] if rows else None))
    review(paths,diag.rounds,diag,tables)
    tables['阵亡差异']=[r for r in health.values() if not r['阵亡一致']]
    prior_keys={(r['局'],r['回合'],r['方']) for r in tables['原分歧复核']}
    tables['新增分歧']=[r for r in tables['阵亡差异'] if (r['局'],r['回合'],r['方']) not in prior_keys]
    s['阵亡复核']=dict(原分歧=Counter(r['结果'] for r in tables['原分歧复核']),当前分歧=len(tables['阵亡差异']),
        新增分歧=len(tables['新增分歧']),同轮停用改变阵亡=sum(bool(r['阵亡变化']) for r in tables.get('同轮对照',[])),
        分歧回合=len(cases),十二格覆盖=sum(len(roster[key])==12 for key in cases),
        新旧合计回合=len(diag.rounds),
        资料不全回合=sum(any(a['仅资料技能']!='[]' for a in roster[key]) for key in cases),
        历史中断回合=sum(bool(roster[key]) and roster[key][0]['引擎连续起点']>1 for key in cases),
        修正来源=Counter(r['宠物'] for r in tables.get('队伍修正',[])),
        场下修正=sum(not r['当时在场'] for r in tables.get('队伍修正',[])),
        停用后末血变化=sum(bool(r['同格差额']) for r in tables.get('单来源对照',[])))
    return tables,s


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives',nargs='+',type=Path)
    parser.add_argument('-o',type=Path,required=True)
    args=parser.parse_args()
    p11.q.p.write(*run(args.archives),args.o)
