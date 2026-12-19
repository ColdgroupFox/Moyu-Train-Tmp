"""P10 离线跨回合验证。只输出脱离账号及原始报文的结构化诊断。"""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
import zipfile

import replay_p7_final as timeline
import replay_p78 as vitals
import replay_p79 as abnormal
from replay_state import Tracker,KEYS,SIDES,compact,dynamic_order,statuses,alias,p9

q=p9.q
raw=q.p.raw


def inputs(paths):
    """兼容服务端导出与原始录像合集。逐对验证，不解压到磁盘。"""
    seen=set()
    for batch,path in enumerate(paths,1):
        with zipfile.ZipFile(path) as z:
            embedded={}
            names=z.namelist()
            if 'manifest.json' in names:
                docs=raw.exported_attachments(path,embedded)
            else:
                if len(names)>200 or len(set(names))!=len(names) or any(x.file_size>4194304 for x in z.infolist()):
                    raise ValueError('合集超限或重名')
                docs={}
                for name in names:
                    if not name.endswith('.evidence.json'):continue
                    replay=name[:-14]+'.jsonl'
                    docs[name]=json.loads(z.read(name))
                    if replay in names:embedded[name]=z.read(replay)
                for name in names:
                    if name.endswith('.jsonl') and name[:-6]+'.evidence.json' not in names:
                        yield batch,0,None,None,'缺配对日志'
            for j,(key,d) in enumerate(docs.items(),1):
                if key not in embedded:
                    yield batch,j,None,None,'缺原录像'
                    continue
                data=embedded[key]
                digest=hashlib.sha256(data).digest()
                if digest in seen:
                    yield batch,j,None,None,'重复录像'
                    continue
                try:
                    match=q.p.inspect(d,data)
                except (ValueError,KeyError,IndexError,TypeError) as ex:
                    yield batch,j,None,None,'校验失败/'+type(ex).__name__
                    continue
                seen.add(digest)
                yield batch,j,d,match,'已配对'


def observed_segments(base,view,event,tables):
    """帧内保留每项及原始顺序。仅将同块扣血与回复标为候选关联。"""
    for b in event['blocks']:
        items=list(vitals.vitals([b]))
        actor=b.get('actor',{}).get('side')
        drain=any(t['side'] in SIDES and t['side']!=actor and x['hpDelta']<0 for _,_,_,t,x in items)
        for _,idx,src,t,x in items:
            side=t['side']
            delta=x['hpDelta']
            front=view[KEYS[SIDES.index(side)]] if side in SIDES and view else None
            switched=any(a.get('skillType')==2 and a['actor']['side']==side and a['block']<=b['block']
                         for a in event['blocks'])
            if not front or not t['slot']:label='未知队位'
            elif src!='动作':label=src
            elif delta>0:label='吸血候选' if actor==side and drain else '回复'
            elif not delta:label='零变化'
            elif switched:label='换位待核'
            elif t['slot']!=front['index']:label='场下扣血候选'
            else:label='前排扣血'
            tables['录像分段'].append(dict(base,块=b['block'],序=idx,来源=src,动作方=actor,
                    技能=b.get('skillId'),受方=side,队格=t['slot'],段数=x['hits'],变化=delta,
                    余量=x['hpLeft'],分类=label,同块变化项=len(items)))


def simulated_segments(base,events,tables):
    for event in events:
        if event['event'] not in ('效果','改向效果'):continue
        detail=event['detail']
        parts=detail.get('events',[])
        for i,x in enumerate(parts):
            kind=x['event']
            if kind not in ('威力','固伤','场地固伤','回复','波及','吸血','反伤','反甲') and 'hp_loss' not in x:continue
            tables['引擎分段'].append(dict(base,方=SIDES[event['side']],技能=detail.get('id'),
                追击=detail.get('follow'),序=i,类型=kind,原始量=x.get('raw'),威力实扣=x.get('power_loss'),
                固伤实扣=x.get('fixed_loss'),盾前=x.get('shield_before'),吸收=x.get('absorbed'),
                限伤=x.get('capped'),保留=x.get('kept'),锁血减免=x.get('prevented'),
                实扣=x.get('hp_loss'),回复=x.get('amount'),分摊=compact(x.get('shares',[])),
                波及=compact(x.get('losses',{})),详情=compact(x)))


def damage(base,view,panel,requests,event,tr,skills,tables):
    val=q.predict(view,panel,requests,tr.pets,skills)
    if isinstance(val,str):return val
    sc=q.score(val,event)
    mode='严格'
    if sc=='场地写入' and view['clientField']['visible']:
        sc=q.score(val,event,refresh_id=view['clientField']['weatherId'])
        mode='同场刷新'
    if isinstance(sc,str):return sc
    x=dict(val,**sc)
    old=p9._simulate_engine_span(view,panel,x,tr.pets)
    new=p9._simulate_engine_span(view,panel,dict(x,技能=alias(x['技能'])),tr.pets,tracked=tr.g) if tr.g else None
    loss=sc['实际扣血']
    def verdict(span):return p9._judge(loss,*span) if span else '未覆盖'
    tables['逐击对照'].append(dict(base,组=mode,技能=x['名称'],对手=tr.pets[x['对手']]['pet'],
        分支=sc['分支'],实扣=loss,P9区间=old,P9结果=verdict(old),连续区间=new,连续结果=verdict(new),
        已推演轮数=tr.chain if tr.g else None,敌盾推算=tr.g.battle.teams[1].front.shield if tr.g else None))
    return mode


def align_parts(base,event,events,tables):
    """按双方、技能及动作出现顺序对齐。实扣分项仅取自引擎。"""
    simulated=defaultdict(list)
    for e in events:
        if e['event'] in ('效果','改向效果'):
            detail=e['detail']
            simulated[SIDES[e['side']],detail.get('id')].append(detail)
    for b in event['blocks']:
        if b['kind']!='action' or b['skillType']!=1:continue
        side=b['actor']['side']
        if side not in SIDES:continue
        foe=SIDES[1-SIDES.index(side)]
        blocks=simulated[side,alias(b['skillId'])]
        detail=blocks.pop(0) if blocks else None
        targets=[i for i in b['impacts'] if i['hpObserved'] and i['side']==foe and i['hpDelta']<0]
        gains=[i['hpDelta'] for i in b['impacts'] if i['hpObserved'] and i['side']==side and i['hpDelta']>0]
        if not targets and not gains:continue
        effects=(detail or {}).get('events',[])
        losses=[x for x in effects if 'hp_loss' in x and x['event'] in ('威力','固伤','场地固伤')]
        actual=[-x['hpDelta'] for x in targets]
        predicted=[x['hp_loss'] for x in losses]
        tables['动作分段对照'].append(dict(base,块=b['block'],方=side,技能=b['skillId'],
            录像扣血=actual,录像段数=sum(x['hits'] for x in targets),录像回复=gains,
            引擎匹配=detail is not None,引擎追击=(detail or {}).get('follow'),
            引擎实扣=predicted,威力实扣=[x.get('power_loss') for x in losses],
            固伤实扣=[x.get('fixed_loss') for x in losses],吸收=[x.get('absorbed') for x in losses],
            引擎波及=compact([x['losses'] for x in effects if x.get('losses')]),
            引擎回复=[x.get('amount') for x in effects if x['event']=='回复']))


def run_match(j,d,m,pets,skills,common,tables):
    rows=q.p.source.compare(d,common)
    events=list(raw.settlements(m))
    timeline.audit(rows,events,j,tables)
    abnormal.inspect(j,{'rounds':rows},m,tables)
    tables['基础PP'].extend(dict(局=j,**r) for r in q.p.fees(rows,m))
    hp,_=vitals.compute((j,row,e) for row,e in zip(rows,events,strict=True))
    for key,rs in hp.items():tables[key].extend(rs)
    obs={e['round']:e for e in events}
    posts={e['resultRound']:e for e in d['events'] if e['phase']=='result'}
    if len(obs)!=len(events) or set(obs)!=set(posts):raise ValueError('回合编号不唯一或无法对齐')
    tr=Tracker(pets)
    runs=Counter()
    prev=set()
    prior_team={}
    for n,view,panel,requests in q.contexts(d,m):
        base=dict(局=j,回合=n)
        event=obs[n]
        post=posts[n]
        observed_segments(base,view,event,tables)
        record=dict(base,连续前序=tr.chain,伤害口径='缺前态',推演='缺前态',命令='',条件='',合法性差异='')
        record.update(缺种族编号=','.join(str(view[k]['id']) for k in KEYS if view[k]['id'] not in pets) if view else '')
        tables['逐回合'].append(record)
        if not view:
            tr.g=None
            tr.chain=0
            runs.clear()
            prev.clear()
            prior_team.clear()
            continue
        current=set()
        for side,key in zip(SIDES,KEYS):
            v=view[key]
            pair=(side,v['index'],v['id'])
            for status in statuses(v):
                token=pair+(status,)
                current.add(token)
                runs[token]=runs[token]+1 if token in prev else 1
            tables['前态'].append(dict(base,方=side,队格=v['index'],编号=v['id'],精力=v['hp'],
                上限=v['maxHp'],强化=v['stages'],技能PP=compact(v['skills']),防控与剩余=compact(v['guards']),
                异常连续观测次数=compact({s:runs[pair+(s,)] for s in statuses(v)}),异常原码=compact(v['buffs']),
                封印=v.get('sealTurns'),锁强=v.get('stageLockTurns')))
        prev=current
        for b in event['blocks']:
            for idx,hit in enumerate(b.get('impacts',[])):
                side=hit['side']
                if side not in SIDES or not hit['teamHp']:continue
                now=hit['teamHp']
                prior=prior_team.get(side)
                if prior and len(prior)==len(now):
                    for slot,(old,new) in enumerate(zip(prior,now),1):
                        if old!=new and slot!=view[KEYS[SIDES.index(side)]]['index']:
                            tables['队伍精力变化'].append(dict(base,块=b['block'],序=idx,方=side,队格=slot,
                                旧快照=old,新快照=new,变化=new-old,类型='跨快照扣血' if old>new else '跨快照回复'))
                prior_team[side]=now
        try:
            tr.start(n,view,panel)
        except (ValueError,NotImplementedError) as ex:
            record['推演']='前态/'+str(ex)
            tr.g=None
            tr.chain=0
        record['伤害口径']=damage(base,view,panel,requests,event,tr,skills,tables)
        if not tr.g:continue
        before=[tr.snapshot(i) for i in range(2)]
        try:
            cmds,conditions=tr.commands(view,post,event,requests,panel)
            record.update(命令=cmds,条件='、'.join(conditions))
            order=dynamic_order(tr.g,cmds,view,panel,pets)
            first,actual=p9._first_active_actions(event)
            if order and len(actual)==2 and '请求与执行不一致' not in conditions:
                tables['动态先手'].append(dict(base,己技能=first['self'],敌技能=first['rival'],**order,
                    多动作='多动作' in conditions,实际=actual[0],结果='待核' if not order['推算'] else
                    '一致' if actual[0]==order['推算'] else '差异'))
            trace,illegal=tr.advance(cmds)
            record.update(推演='完成',合法性差异=','.join(illegal))
        except (ValueError,NotImplementedError) as ex:
            record['推演']='中断/'+str(ex)
            tr.g=None
            tr.chain=0
            continue
        simulated_segments(base,trace,tables)
        align_parts(base,event,trace,tables)
        tables['引擎治疗与转盾'].extend(dict(base,**r) for r in tr.g.heals)
        for i,key in enumerate(KEYS):
            end=tr.snapshot(i)
            t=tr.g.battle.teams[i]
            real=post[key]
            same=real and (end['队格'],tr.g.info(i)[0].pid)==(real['index'],real['id'])
            if same:
                pp=dict(zip((s.sid for s in tr.g.info(i)[0].skills),tr.g.pp[i][t.active]))
                for s in real['skills']:
                    sid=alias(s['id'])
                    if sid in pp and s['pp'] is not None:
                        tables['末PP'].append(dict(base,方=SIDES[i],队格=end['队格'],技能=s['id'],
                            推算=pp[sid],观测=s['pp'],差额=pp[sid]-s['pp']))
            tables['跨回合状态'].append(dict(base,方=SIDES[i],**before[i],末格=end['队格'],末盾=end['盾'],
                末印记=end['印记'],末资源与被动=end['资源与被动'],末异常=end['异常推算'],
                推算末血=t.front.hp,观测末血=real['hp'] if same else None,末血差=t.front.hp-real['hp'] if same else None))
        # 队伍血量只在本轮完成后用于校正下一轮场下状态，禁止倒灌到当轮试算。
        for b in event['blocks']:
            for hit in b.get('impacts',[]):
                if hit['side'] not in SIDES or not hit['teamHp']:continue
                i=SIDES.index(hit['side'])
                team=tr.g.battle.teams[i]
                for k,slot in enumerate(tr.slots[i]):
                    if k!=team.active and 1<=slot<=len(hit['teamHp']):
                        team.members[k].hp=min(team.members[k].maximum,hit['teamHp'][slot-1])


def summarize(t):
    def counts(name,key):return dict(Counter(x[key] for x in t[name]))
    def equal(name,key):
        vals=[x[key] for x in t[name] if x[key] is not None]
        return [sum(v==0 for v in vals),len(vals)]
    result=dict(有效局数=sum(x['结论']=='已配对' for x in t['输入']),回合=len(t['逐回合']),
        输入=counts('输入','结论'),连续推演=counts('逐回合','推演'),动态先手=counts('动态先手','结果'),
        伤害筛选=counts('逐回合','伤害口径'),录像分段=counts('录像分段','分类'),引擎分段=counts('引擎分段','类型'),
        场地重建一致数与总数=[sum(x['相符'] for x in t['场地时序']),len(t['场地时序'])],
        强化重建=counts('强化','结论'),基础PP=counts('基础PP','结论'),异常结算=counts('异常结算','分类'),
        帧内精力一致数与总数=equal('逐项精力','单步差额'),推演末血一致数与总数=equal('跨回合状态','末血差'),
        末PP一致数与总数=equal('末PP','差额'),引擎转盾次数=sum(r['盾后']>r['盾前'] for r in t['引擎治疗与转盾']),
        动作分段匹配数与总数=[sum(x['引擎匹配'] for x in t['动作分段对照']),len(t['动作分段对照'])],
        多段或多次扣血=sum(x['录像段数']>1 or len(x['录像扣血'])>1 for x in t['动作分段对照']))
    for mode in ('严格','同场刷新'):
        rows=[x for x in t['逐击对照'] if x['组']==mode]
        result[mode]={key:dict(Counter(x[key] for x in rows)) for key in ('P9结果','连续结果')}
        paired=[x for x in rows if '未覆盖' not in (x['P9结果'],x['连续结果'])]
        result[mode]['新增覆盖']=sum(x['P9结果']!='区间内' and x['连续结果']=='区间内' for x in paired)
        result[mode]['失去覆盖']=sum(x['P9结果']=='区间内' and x['连续结果']!='区间内' for x in paired)
    result['合法性差异回合']=sum(bool(x['合法性差异']) for x in t['逐回合'])
    result['整局推进无中断']=sum(all(r['推演']=='完成' for r in t['逐回合'] if r['局']==j)
                              for j in range(1,result['有效局数']+1))
    return result


def run(paths):
    pets,common=q.p.source.catalog()
    skills=q.catalog()
    tables=defaultdict(list)
    j=0
    for batch,index,d,m,status in inputs(paths):
        if m:j+=1
        tables['输入'].append(dict(批次=batch,原序=index,局=j if m else None,结论=status,回合=d['resultCount'] if d else None))
        if m:run_match(j,d,m,pets,skills,common,tables)
    if not j:raise ValueError('没有可用的配对录像')
    tables['推演缺口']=[r for r in tables['逐回合'] if r['推演']!='完成' or r['合法性差异']]
    tables['先手差异']=[r for r in tables['动态先手'] if r['结果']=='差异']
    tables['伤害差异']=[r for r in tables['逐击对照'] if r['连续结果']!='区间内' or r['P9结果']!='区间内']
    tables['逐局统计']=[]
    for i in range(1,j+1):
        rounds=[r for r in tables['逐回合'] if r['局']==i]
        order=[r for r in tables['动态先手'] if r['局']==i and r['结果']!='待核']
        hits=[r for r in tables['逐击对照'] if r['局']==i and r['组']=='严格']
        tables['逐局统计'].append(dict(局=i,回合=len(rounds),完成=sum(r['推演']=='完成' for r in rounds),
            首次中断=next((r['回合'] for r in rounds if r['推演']!='完成'),None),
            先手可比=len(order),先手相符=sum(r['结果']=='一致' for r in order),
            严格样本=len(hits),P9覆盖=sum(r['P9结果']=='区间内' for r in hits),
            连续覆盖=sum(r['连续结果']=='区间内' for r in hits)))
    summary=summarize(tables)
    return dict(tables),summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives',nargs='+',type=Path)
    parser.add_argument('-o',type=Path,required=True)
    args=parser.parse_args()
    q.p.write(*run(args.archives),args.o)
