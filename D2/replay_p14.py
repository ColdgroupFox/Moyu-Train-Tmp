"""P14 全队威力修正逐次追溯和失效假设对照。"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import replay_p13 as prev
from replay_roster import FullReplay, RosterGame
from replay_state import SIDES, compact, alias
from copy import copy, deepcopy

ROOT=Path(__file__).parent
TIMED={'圣灵草王','龙之飞儿','光之雪莉','朝曦冰夕'}


class TraceGame(RosterGame):
    def team_modifier(self,kind,owner,slot,target,value):
        value=super().team_modifier(kind,owner,slot,target,value)
        if kind in ('攻击','防御') and (owner,slot) in getattr(self,'muted_power',()):
            return 100
        return value

    def _advance(self,commands):
        self.hits=[]
        return super()._advance(commands)

    def record_team_scale(self,side,skill,before,after,start):
        sources=[]
        for kind,i,k,_,value,_ in self.modifiers_log[start:]:
            team=self.battle.teams[i]
            name=self.spec[i][k].name
            sources.append([kind,SIDES[i],k+1,name,value,team.active==k,team.members[k].hp])
        if hasattr(self,'hits'):
            self.hits.append(dict(攻方=SIDES[side],技能=skill.name,修正前=before,修正后=after,
                来源数=len(sources),来源=compact(sources),占用=compact(self.aura_sources)))


class TraceReplay(FullReplay):
    game_type=TraceGame


class Audit(prev.SquadAudit):
    def finish(self,tr,trace,event,post,base,tables):
        super().finish(tr,trace,event,post,base,tables)
        for idx,hit in enumerate(tr.g.hits,1):
            tables['威力修正'].append(dict(base,序号=idx,**hit))
        if any(hit['来源数']>1 for hit in tr.g.hits):
            owners=sorted({(i,k) for kind,i,k,*_ in tr.g.modifiers_log if kind in ('攻击','防御')})
            for muted in [[o] for o in owners]+[owners]:
                trial=copy(self.anchor)
                trial.g=deepcopy(self.anchor.g)
                trial.g.muted_power=muted
                trial.advance(trial.commands_for(self.plan,False))
                for i,t in enumerate(trial.g.battle.teams):
                    obs=post[prev.KEYS[i]]
                    actual=tr.g.battle.teams[i]
                    if not obs or obs['index']!=actual.active+1 or t.active!=actual.active:
                        continue
                    tables['叠加隔离'].append(dict(base,方=SIDES[i],格=t.active+1,
                        停用=compact([[SIDES[a],k+1,tr.g.spec[a][k].name] for a,k in muted]),
                        正常血=actual.front.hp,试算血=t.front.hp,录像血=obs['hp']))
        if self.key not in self.rounds:
            return
        for r in reversed(tables['核对']):
            if (r['局'],r['回合'])!=self.key or r['轨道']!=base['轨道']:
                break
            if r['项目']!='暴击' or r['一致']:
                continue
            trial=copy(self.anchor)
            trial.g=deepcopy(self.anchor.g)
            trial.g.trial_crit={(SIDES.index(r['方']),alias(int(r['标识']))):r['录像']=='true'}
            trial.advance(trial.commands_for(self.plan,False))
            if trial.g.trial_crit:
                continue
            for i,t in enumerate(trial.g.battle.teams):
                slot,hp=self.rounds[self.key][i]
                obs=post[prev.KEYS[i]]
                if not obs or obs['index']!=slot or t.active+1!=slot:
                    continue
                tables['暴击条件复算'].append(dict(base,出手方=r['方'],技能=r['标识'],录像暴击=r['录像'],
                    方=SIDES[i],格=slot,正常血=hp,条件末血=t.front.hp,录像末血=obs['hp'],
                    原判一致=(hp==0)==(obs['hp']==0),条件一致=(t.front.hp==0)==(obs['hp']==0)))


def alternative(policy):
    class Variant(RosterGame):
        def team_modifier(self,kind,owner,slot,target,value):
            result=super().team_modifier(kind,owner,slot,target,value)
            if kind in ('攻击','防御') and self.spec[owner][slot].name in TIMED:
                team=self.battle.teams[owner]
                if (policy=='阵亡失效' and team.members[slot].hp<=0 or
                        policy=='仅在场' and team.active!=slot):
                    return 100
            return result
    class Trial(FullReplay):
        game_type=Variant
    return Trial


def compare(r,alt):
    if not alt:
        return '中断',None
    slot,hp=alt[SIDES.index(r['方'])]
    if slot!=r['格']:
        return '换位',None
    ok=(hp==0)==(r['录像末血']==0)
    return ('不变' if ok==r['阵亡一致'] else '改善' if ok else '恶化'),hp


def run(paths,folder=ROOT/'results/p13'):
    tables,s=prev.run(paths,folder,replay_type=TraceReplay,audit_type=Audit)
    mods=tables['队伍修正']
    affected={r['局'] for r in mods if r['宠物'] in TIMED}
    cat,_=prev.p11.q.p.source.catalog()
    trials=defaultdict(dict)
    j=0
    for _,_,d,m,_ in prev.p11.inputs(paths):
        if not m:
            continue
        j+=1
        if j not in affected:
            continue
        rows=[r for r in tables['精力对照'] if r['局']==j]
        for policy in ('阵亡失效','仅在场'):
            out=prev.simulate_without(d,m,cat,None,{r['回合'] for r in rows},alternative(policy))
            for r in rows:
                verdict,hp=compare(r,out.get(r['回合']))
                trials[j,r['回合'],r['方']][policy]=verdict
                tables.setdefault('失效对照',[]).append(dict(r,假设=policy,试算末血=hp,阵亡判定=verdict))
    rounds={(r['局'],r['回合']):r for r in tables['回合'] if r['轨道']=='校正'}
    for r in tables['原分歧复核']:
        j,n,side=r['局'],r['回合'],r['方']
        def sources(table):
            return sorted({a['来源宠物'] if '来源宠物' in a else a['宠物']
                for a in tables.get(table,[]) if (a['局'],a['回合'],a['比较方'])==(j,n,side)
                and a['阵亡变化']})
        local=[a for a in mods if (a['局'],a['回合'])==(j,n) and a['类别']!='治疗']
        checks=rounds[j,n]
        crit=[a for a in tables.get('暴击条件复算',[]) if (a['局'],a['回合'],a['方'])==(j,n,side)]
        if r['结果']!='仍有分歧':
            group=r['结果']
        elif any(a['条件一致'] for a in crit):
            group='暴击条件下吻合'
        elif sources('同轮对照'):
            group='当轮来源敏感'
        elif checks['首差'] in ('行动顺序','动作执行','暴击','命中'):
            group='先核'+checks['首差']
        else:
            group='分段伤害与回复待核'
        tables.setdefault('逐处判定',[]).append(dict(r,分类=group,首差=checks['首差'],差异项=checks['差异项'],
            暴击条件末血=compact([a['条件末血'] for a in crit]),本轮攻防=compact(sorted({a['宠物'] for a in local})),
            同轮停用翻转=compact(sources('同轮对照')),历史停用翻转=compact(sources('单来源对照')),
            **{k:trials[j,n,side].get(k,'无对应来源') for k in ('阵亡失效','仅在场')}))
    s['全队复核']=dict(涉及局数=len(affected),每次来源数=Counter(a['来源数'] for a in tables['威力修正']),
        假设对照=Counter(a['假设']+a['阵亡判定'] for a in tables.get('失效对照',[])))
    s['全队复核']['暴击条件复算']=Counter('改善' if a['条件一致'] else '恶化'
        for a in tables.get('暴击条件复算',[]) if a['原判一致']!=a['条件一致'])
    s['全队复核']['逐处分类']=Counter(a['分类'] for a in tables['逐处判定'])
    return tables,s


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives',nargs='+',type=Path)
    parser.add_argument('-o',type=Path,required=True)
    args=parser.parse_args()
    prev.p11.q.p.write(*run(args.archives),args.o)
