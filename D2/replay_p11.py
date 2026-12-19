"""P11 离线双轨验证。连续轨只接收开场与逐轮指令，校正轨允许使用已结束回合的可见状态。"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from replay_p10 import inputs, q, raw, p9
from replay_state import KEYS, SIDES, alias, dynamic_order, field_name, statuses, STATUS, compact
from replay_lineup import Replay, plans

SYNC='校正'
FREE='连续'


def acknowledgements(events):
    ack=None
    for e in events:
        if e['kind']=='request':
            ack=None
        if e['kind']=='ack' and e['requestType']==1 and e['code']==0:
            ack=e
        if e['kind']=='settlement':
            yield e['round'],ack
            ack=None


def team_hp(event):
    latest={}
    for block in event['blocks']:
        for item in block.get('impacts',[]):
            if item['side'] in SIDES and item['teamHp']:
                latest[SIDES.index(item['side'])]=item['teamHp']
    return latest


def update_bench(tr,event):
    # 在本轮比较完成后按包序更新。换下前末次实测余血也有效，不能将无血量帧的 0 当作阵亡。
    latest={}
    for block in event['blocks']:
        for h in block.get('impacts',[]):
            if h.get('side') not in SIDES:continue
            i=SIDES.index(h['side'])
            if h.get('hpObserved') and h.get('slot') and h.get('hpLeft') is not None:
                latest[i,h['slot']]=h['hpLeft']
            for slot,hp in enumerate(h.get('teamHp') or (),1):
                latest[i,slot]=hp
    for (i,slot),hp in latest.items():
        if slot not in tr.slots[i]:continue
        k=tr.slots[i].index(slot)
        t=tr.g.battle.teams[i]
        if k!=t.active:
            p=t.members[k]
            p.hp=max(0,min(p.maximum,hp))


def compare(tr,plan,trace,event,post,ack,base,tables,before):
    """先检查支付和排序，再对齐主动动作，最后比较回合末状态。同快照字段不代表因果先后。"""
    differences=[]
    def check(label,side,calc,obs,tag=''):
        ok=calc==obs
        if not ok:
            differences.append(label)
        tables['核对'].append(dict(base,项目=label,方=side,标识=tag,模拟=compact(calc),录像=compact(obs),一致=ok))
    g=tr.g
    if ack and plan.actions[0] and plan.actions[0].kind==1:
        paid=next((e['detail'] for e in trace if e['event']=='消耗PP' and e['side']==0),None)
        if paid:
            slot=tr.slots[0][paid['pet']]
            sid=g.spec[0][paid['pet']].skills[paid['skill']].sid
            skills=tr.roster[0][slot]['skills']
            pos=ack['skillSlot']-1
            if slot==ack['slot'] and 0<=pos<len(skills) and sid==alias(skills[pos]['id']):
                check('支付后PP','self',paid['remaining'],ack['ppLeft'],sid)
    actual,order=p9._first_active_actions(event)
    if len(order)==2 and all(a and a.kind==1 and a.value==actual[side] for a,side in zip(plan.actions,SIDES)):
        first=next((e['side'] for e in trace if e['event']=='排序'),None)
        if first is not None:
            check('行动顺序','',SIDES[first],order[0])
    used=set()
    for b in event['blocks']:
        if b['kind']!='action' or b['skillType']!=1:
            continue
        side=b['actor']['side']
        a=plan.actions[SIDES.index(side)]
        if side in used or not a or a.kind!=1 or a.value!=b['skillId']:
            continue
        used.add(side)
        de=next((e['detail'] for e in trace if e['event'] in ('效果','改向效果') and SIDES[e['side']]==side
                 and e['detail']['id']==alias(a.value) and (a.source!='请求' or not e['detail'].get('follow'))),None)
        check('动作执行',side,de is not None,True,a.value)
        if de and de.get('check') and b['miss'] in (0,1):
            check('命中',side,de['check']['hit'],not b['miss'],a.value)
        if de and de.get('critical') is not None and b['critical'] in (0,1) and not b['miss']:
            check('暴击',side,de['critical'],bool(b['critical']),a.value)
    for i,key in enumerate(KEYS):
        real=post[key]
        if not real:
            continue
        side=SIDES[i]
        t=g.battle.teams[i]
        p=t.front
        f=g.info(i)[0]
        slot=tr.slots[i][t.active]
        check('前排身份',side,(slot,f.pid),(real['index'],real['id']))
        if (slot,f.pid)!=(real['index'],real['id']):
            continue
        check('末血',side,p.hp,real['hp'],f.name)
        check('强化',side,[p.stages.get(k,0) for k in p9._STAGE_NAMES]+[p.critical],real['stages'][:8],f.name)
        if 'buffs' in real:
            check('异常',side,set(p.ticks)&set(STATUS.values()),statuses(real),f.name)
        pp={s.sid:n for s,n in zip(f.skills,g.pp[i][t.active])}
        for s in real['skills']:
            if alias(s['id']) in pp and s['pp'] is not None:
                check('末PP',side,pp[alias(s['id'])],s['pp'],s['id'])
                start=before.get((i,slot,alias(s['id'])))
                if start is not None and (start!=s['pp'] or start!=pp[alias(s['id'])]):
                    check('变动槽PP',side,pp[alias(s['id'])],s['pp'],s['id'])
    if field_name(post)!='锁定':
        display=tr.visible_field()
        check('场地','',tuple(name for name,_ in display),(field_name(post),)*2)
        if field_name(post) and post['clientField'].get('weatherLeft'):
            check('场地余期','',tuple(left for _,left in display),(post['clientField']['weatherLeft'],)*2)
    return differences


def pp_before(tr):
    return {(i,tr.slots[i][k],s.sid):n for i,row in enumerate(tr.g.spec) for k,f in enumerate(row)
            for s,n in zip(f.skills,tr.g.pp[i][k])}


def hit_range(tr,ctx,event,pets,skills,base,tables):
    view,panel,reqs=ctx
    val=q.predict(view,panel,reqs,pets,skills)
    if isinstance(val,str):
        return
    score=q.score(val,event)
    group='严格'
    if score=='场地写入' and view['clientField']['visible']:
        score=q.score(val,event,refresh_id=view['clientField']['weatherId'])
        group='同场刷新'
    if isinstance(score,str):
        return
    x=dict(val,**score)
    x['技能']=alias(x['技能'])
    span=None
    if tr is not None:
        span=p9._simulate_engine_span(view,panel,x,pets,tracked=tr.g,defense_bounds=tr.bounds())
    loss=x['实际扣血']
    tables['逐击'].append(dict(base,组=group,技能=x['名称'],对手=pets[x['对手']]['pet'],分支=x['分支'],
        实扣=loss,盾前推算=tr.g.battle.teams[1].front.shield if tr else None,
        区间=span,结果=p9._judge(loss,*span) if span else '未覆盖'))


def order_range(tr,cmds,ctx,event,base,tables):
    view,panel,_=ctx
    actual,order=p9._first_active_actions(event)
    if len(order)!=2 or not all(c.startswith('m') for c in cmds):
        return
    if any(tr.g.info(i)[0].skills[int(cmds[i][1:])].sid!=alias(actual[s]) for i,s in enumerate(SIDES)):
        return
    info=dynamic_order(tr.g,cmds,view,panel,tr.pets)
    if info:
        multi=sum(b['kind']=='action' and b['skillType']==1 for b in event['blocks'])>2
        tables['先手边界'].append(dict(base,己技能=actual['self'],敌技能=actual['rival'],多动作=multi,
            **info,实际=order[0],结果='待核' if not info['推算'] else
            '一致' if info['推算']==order[0] else '差异'))


def audit(j,d,m,pets,skills,tables,*,replay_type=Replay,diagnostics=None):
    events={e['round']:e for e in raw.settlements(m)}
    posts={e['resultRound']:e for e in d['events'] if e['phase']=='result'}
    ctx={n:(view,panel,reqs) for n,view,panel,reqs in q.contexts(d,m)}
    ack=dict(acknowledgements(m['events']))
    script=tuple(plans(m['events']))
    exits={p.number for p in script if any(a and a.kind==4 for a in p.actions)}
    if len(script)!=len(events) or set(events)!=set(posts) or set(ctx)!=set(events):
        raise ValueError('回合无法唯一对齐')
    for i,side in enumerate(SIDES):
        team=m['opening']['teams'][side]
        for p in team['pets']:
            tables['阵容'].append(dict(局=j,方=side,格=p['slot'],编号=p['id'],种族=pets.get(p['id'],{}).get('pet','缺种族'),
                有背包面板=bool(p['panel'] and not i),上限=p['maxHp'],守护兽=compact(team['guardian']),
                血脉=compact(p['blood']),装备=compact(p['equipment']),技能PP=compact([(s['id'],s['pp']) for s in p['skills']])))
    for mode in (FREE,SYNC):
        tr=None
        first=None
        stopped=None
        completed=0
        for plan in script:
            n=plan.number
            view=ctx[n][0]
            base=dict(局=j,轨道=mode,回合=n)
            row=dict(base,推演='',缺指令=','.join(s for s,a in zip(SIDES,plan.actions) if not a),
                     反推=','.join(s for s,a in zip(SIDES,plan.actions) if a and a.source=='执行反推'),
                     指令=compact([a.value if a else None for a in plan.actions]),合法性差异='',首差='',差异项='')
            tables['回合'].append(row)
            if stopped and mode==FREE:
                row['推演']='中断后未推演'
                continue
            if n in exits:
                row['推演']='退出帧'
                continue
            ready=False
            try:
                if tr is None:
                    tr=replay_type(m['opening'],pets)
                if mode==FREE:
                    before=pp_before(tr)
                    trace=tr.forward(plan)
                else:
                    if not view:
                        raise ValueError('缺前态')
                    if diagnostics:
                        diagnostics.prepare(tr,plan,view,posts.get(n-1),base,tables)
                    tr.correct(n,view)
                    ready=True
                    hit_range(tr,ctx[n],events[n],pets,skills,base,tables)
                    cmds=tr.commands_for(plan,False)
                    order_range(tr,cmds,ctx[n],events[n],base,tables)
                    before=pp_before(tr)
                    if diagnostics:
                        if hasattr(diagnostics,'observe'):
                            diagnostics.observe(tr,events[n],posts[n],base)
                        diagnostics.start(tr)
                    trace,illegal=tr.advance(cmds)
                    row['合法性差异']=','.join(illegal)
            except (ValueError,NotImplementedError) as ex:
                row['推演']=str(ex) or type(ex).__name__
                if not stopped:
                    stopped=(n,row['推演'])
                if mode==SYNC and not ready and view:
                    hit_range(None,ctx[n],events[n],pets,skills,base,tables)
                tr=None
                continue
            completed+=1
            row['推演']='完成'
            diff=compare(tr,plan,trace,events[n],posts[n],ack[n],base,tables,before)
            if diff:
                row['首差']=diff[0]
                row['差异项']=','.join(dict.fromkeys(diff))
                if first is None:
                    first=(n,diff[0])
            if mode==SYNC:
                if diagnostics:
                    diagnostics.finish(tr,trace,events[n],posts[n],base,tables)
                update_bench(tr,events[n])
        tables['逐局'].append(dict(局=j,轨道=mode,总轮=len(script),退出帧=len(exits),战斗轮=len(script)-len(exits),完成=completed,
            首差轮=(first or ('',''))[0],首差项=(first or ('',''))[1],
            首次中断轮=(stopped or ('',''))[0],中断原因=(stopped or ('',''))[1]))


def run(paths,*,replay_type=Replay,diagnostics=None,game_ids=None):
    pets,_=q.p.source.catalog()
    skills=q.catalog()
    tables=defaultdict(list)
    j=0
    for batch,index,d,m,status in inputs(paths):
        if m:
            j+=1
            if game_ids is not None and j not in game_ids:continue
            audit(j,d,m,pets,skills,tables,replay_type=replay_type,diagnostics=diagnostics)
        elif game_ids is not None:continue
        tables['输入'].append(dict(批次=batch,原序=index,局=j if m else None,结论=status))
    if not j:
        raise ValueError('没有可用的配对录像')
    summary=dict(局=sum(r['轨道']==FREE for r in tables['逐局']),回合=sum(r['总轮'] for r in tables['逐局'] if r['轨道']==FREE))
    for mode in (FREE,SYNC):
        rows=[r for r in tables['逐局'] if r['轨道']==mode]
        counts=defaultdict(Counter)
        for r in tables['核对']:
            if r['轨道']==mode:
                counts[r['项目']]['一致' if r['一致'] else '差异']+=1
        done=[r for r in tables['回合'] if r['轨道']==mode and r['推演']=='完成']
        summary[mode]=dict(战斗轮=sum(r['战斗轮'] for r in rows),完成=len(done),
                           完整推演局=sum(r['完成']==r['战斗轮'] for r in rows),
                           有指令缺失=sum(bool(r['缺指令']) for r in done),
                           有合法性差异=sum(bool(r['合法性差异']) for r in done),
                           首差=Counter(r['首差项'] or ('未推演' if not r['完成'] else '已推演部分无可见差异') for r in rows),
                           核对=counts)
    summary['先手边界']=Counter(r['结果'] for r in tables['先手边界'])
    for key in ('严格','同场刷新'):
        summary[key]=Counter(r['结果'] for r in tables['逐击'] if r['组']==key)
    tables['中断']=[r for r in tables['回合'] if r['推演'] not in ('完成','中断后未推演','退出帧')]
    first={(t['局'],t['轨道'],t['首差轮']) for t in tables['逐局']}
    tables['首差明细']=[r for r in tables['核对'] if not r['一致'] and
        (r['局'],r['轨道'],r['回合']) in first]
    tables['先手差异']=[r for r in tables['先手边界'] if r['结果']=='差异']
    tables['伤害差异']=[r for r in tables['逐击'] if r['结果']!='区间内']
    return dict(tables),summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives',nargs='+',type=Path)
    parser.add_argument('-o',type=Path,required=True)
    args=parser.parse_args()
    q.p.write(*run(args.archives),args.o)
