"""D2.2 对给定片段复核，不自动产生技能、随机数或替补选择。"""
from copy import deepcopy
from dataclasses import dataclass, replace
from audit import GROUPS,status_event
from turn_core import order_pair,action_plan,interruption,masked,switch_block
from mechanics import integer

import status_core,field_core
from status_core import HARD
CONTROL=HARD+('混乱','迷惑')

class NeedEvidence(ValueError):pass

def decision(kind,phase,tick,*,roll=None,observed=None,sleep_rate=None):
    """tick 为结算前已完成次数，roll 取整数 0..99。"""
    rate=status_core.rate(kind,phase,tick,sleep_rate)
    if observed is not None and type(observed)!=bool:raise ValueError('观测须为布尔值')
    if roll is not None:integer(roll,0,99)
    if observed is None and (rate is None or roll is None and rate not in (0,100)):
        raise NeedEvidence((kind,phase,tick))
    predicted=None if rate is None or roll is None and rate not in (0,100) else (roll or 0)<rate
    return dict(kind=kind,phase=phase,rate=rate,roll=roll,observed=observed,
                result=observed if observed is not None else predicted,
                conflict=observed is not None and predicted is not None and observed!=predicted)

def resolve_tie(rng,fields):
    winner=rng.randrange(2)
    return 1-winner if fields.environment.active=='梦境' else winner

def active_control(p):
    return next((k for k in HARD if p.ticks.get(k,0)>0),None)

@dataclass(frozen=True)
class Entry:
    mask_first:bool=False
    sleeping:bool=False
    confined:bool=False

def replacement(outgoing,incoming,*,expelled=False,controlled=None):
    if outgoing.hp or incoming.hp<=0:raise ValueError('补位条件不符')
    if controlled is None:controlled=status_core.chained(outgoing)
    if type(controlled)!=bool:raise ValueError('控制标记无效')
    return Entry(controlled and not expelled,'睡眠' in incoming.ticks)

def death_hooks(engine,ps,status_deaths,emit):
    """阵亡确认后、补位前各处理一次。亡语反杀可带出另一侧亡语。"""
    if isinstance(getattr(engine,'alive_before',None),set):
        from rules215 import deaths
        return deaths(engine,status_deaths,emit)
    done=set(status_deaths)
    while True:
        side=next((i for i,p in enumerate(ps) if not p.hp and i not in done),None)
        if side is None:return
        done.add(side)
        engine.action_hook(side,'亡语',emit)


def review_round(subjects,actions,fields,*,entries=(Entry(),Entry()),followups=((),()),
                 effects=None,observations=None,party=None,simulation_rng=None,
                 passive=(None,None),engine=None,on_switch=None,on_select=None,on_order=None,current_fields=None,
                 switch_targets=(None,None)):
    """单回合输入副本；回调只改传入的副本。返回双方新状态、场地和轨迹。"""
    from timing import new_death,pressure_slots,pressure_expire
    if engine is not None:engine.battle=party
    ps=deepcopy(list(subjects))
    if len(ps)!=2 or ps[0] is ps[1] or not all(p.hp for p in ps):raise ValueError('需要两个存活个体')
    if party is not None:
        for team,p in zip(party.teams,ps):
            team.members[team.active]=p
            if p.pool is not None:p.pool=team.shared[str(p.pid)]
    if len(actions)!=2 or len(entries)!=2 or len(followups)!=2:raise ValueError('双方输入不完整')
    for p in ps:
        if any(len(set(g)&p.ticks.keys())>1 for g in GROUPS):raise ValueError('互斥异常同时存在')
    effects=effects or {};observations=observations or {}
    log=[];used=set();read=set();blocked=[];choices=list(actions)
    def emit(event,side=None,**kw):
        log.append(dict(event=event,side=side,hp=[p.hp for p in ps],**kw))
    def decide(i,k,when,slot=0):
        if k not in ps[i].ticks:return False
        key=(i,k,when,slot)
        read.add(key)
        args=observations.get(key,{})
        if simulation_rng is not None and not args:
            args=dict(roll=simulation_rng.randrange(100))
        if engine is not None and k=='睡眠' and 1<=ps[i].ticks[k]<=len(engine.rules['wake']):
            args=dict(args,sleep_rate=engine.rules['wake'][ps[i].ticks[k]-1])
        info=decision(k,when,ps[i].ticks[k],**args)
        emit('判定',i,slot=slot,**info)
        return info['result']
    for i,p in enumerate(ps):
        slots=followups[i]
        if len(set(slots))!=len(slots):raise ValueError('重复格号')
        for slot in slots:integer(slot,1,4)
        verdict=engine.selection[i] if engine is not None else None
        status_core.mark_block(p,verdict)
        if verdict:
            emit('判定',i,slot=0,**verdict)
            if verdict['result']:
                blocked.append(verdict['kind'])
                engine.cancel_selection(i)
                emit('选招',i,empty=True,reason=verdict['kind'],priority=8)
                continue
        if passive[i] and not (entries[i].sleeping and engine is not None):
            blocked.append(passive[i])
            emit('非技能行动',i,reason=passive[i])
            continue
        reason=active_control(p)
        if entries[i].confined:reason='禁锢'
        if entries[i].sleeping:
            if '睡眠' not in p.ticks:raise ValueError('睡眠补位记录不符')
            reason='睡眠补位，随机扣PP待外部确认'
            if engine is not None:
                reason='睡眠补位'
                emit('消耗PP',i,detail=engine.sleep_cost(i))
        if engine is None:
            k=status_core.selection_status(p.ticks)
            if k and decide(i,k,'禁行'):reason=p.blocked_status=k
        if engine is not None and reason:engine.cancel_selection(i)
        blocked.append(reason)
        if on_select is not None and not reason:
            emit('消耗PP',i,detail=on_select(i))
        if reason:choices[i]=replace(actions[i],priority=8,ghost_move=False,force=0)
        emit('选招',i,empty=bool(reason),reason=reason,priority=choices[i].priority)
    first,why=order_pair(choices,ps,fields,passive,entries=entries,engine=engine)
    if first is None and why=='同速待核' and simulation_rng is not None:
        first,why=resolve_tie(simulation_rng,fields),'同速随机（暂定）'
    if first is None:raise NeedEvidence(why)
    emit('排序',first,reason=why)
    if on_order is not None:on_order(first,ps)
    early_redirect=None
    fogged=[False,False]
    if engine is not None:
        if not blocked[first] and not entries[first].mask_first and not passive[first]:
            fogged[first]=field_core.fog(engine,first,emit)
        if not blocked[first] and not entries[first].mask_first and (fogged[first] or ps[first].ticks.get('混乱',0)>0) and status_core.may_redirect(engine,first,0):
            early_redirect=decide(first,'混乱','改向')
        engine.expire_before_effects(first,bool(early_redirect),emit)
    status_deaths=set()
    def finish(reason):
        if engine is not None:
            death_hooks(engine,ps,status_deaths,emit)
        dead=[i for i,p in enumerate(ps) if not p.hp]
        emit('结束',reason=reason,replace_sides=dead,unused_effects=sorted(set(effects)-used),
             unused_observations=sorted(set(observations)-read))
        next_fields=engine.end_fields() if engine is not None else (current_fields() if current_fields else fields).end()
        return ps,next_fields,log
    def statuses(i):
        p=ps[i]
        if not p.hp:return False
        for group in GROUPS:
            for k in group:
                if not p.hp:return False
                if k not in p.ticks:continue
                alive_before=[bool(x.hp) for x in ps]
                if k in CONTROL:
                    gone=k!='迷惑' and decide(i,k,'解除')
                    if not p.hp:return False
                    if k not in p.ticks:continue
                    status_core.advance(p,k,released=gone)
                    emit('控制结算',i,kind=k,released=gone)
                else:
                    emit('异常结算',i,**status_event(p,ps[1-i],k))
                    killed={j for j,q in enumerate(ps) if alive_before[j] and not q.hp}
                    if engine is not None:engine.recover(False)
                    status_deaths.update(j for j in killed if not ps[j].hp)
                if new_death(alive_before,ps) or not p.hp:return False
                # 回调可能替换当前组的异常。同一组在本次结算中只推进一次。
                break
        return True
    def run(i,slot,phase):
        key=(i,slot,phase)
        if key in effects:
            used.add(key)
            result=effects[key](ps)
            emit(phase,i,slot=slot,detail=result)
    def stop_after_action(i):
        reason=interruption(ps[i].hp,ps[1-i].hp)
        if reason=='行动方阵亡':
            statuses(1-i)
            reason=interruption(ps[i].hp,ps[1-i].hp)
        return reason

    try:
        for i in (first,1-first):
            if engine is not None:engine._acting_side=i
            j=1-i
            if passive[i]=='逃跑':
                if masked(entries[i],i,first,0):
                    emit('出招',i,slot=0,masked=True,kind='逃跑')
                    continue
                emit('逃跑',i)
                return finish('逃跑')
            switched=False
            cancel=None
            if passive[i] in ('换宠','药剂'):
                cancel='禁锢' if entries[i].confined else active_control(ps[i])
                if not cancel and passive[i]=='换宠' and party is not None and switch_targets[i] is not None:
                    cancel=switch_block(party.teams[i],party.restricted[i],switch_targets[i])
            if cancel:
                emit('主动取消',i,reason=cancel,target=switch_targets[i])
                if engine is not None:engine.notify_cannot_act(i)
            elif passive[i] in ('换宠','药剂') and masked(entries[i],i,first,0):
                emit('出招',i,slot=0,masked=True,kind=passive[i])
            elif passive[i] in ('换宠','药剂') and on_switch:
                switched=passive[i]=='换宠'
                detail=on_switch(party,i)
                ps[i]=party.teams[i].front
                emit('主动换宠' if passive[i]=='换宠' else '药剂',i,**detail)
                if engine is not None:
                    if switched:
                        engine.action_hook(i,'主动换入',emit)
                        # 初等洛学 p53 注69。主动换宠的自身判定落在换入者，另一侧由 finished 处理。
                        field_core.fog(engine,i,emit,switch_in=True)
                    engine.finished(i,0,emit)
                reason=stop_after_action(i)
                if reason:return finish(reason)
            timer_slots=set()
            if engine is not None and not switched:
                local=engine.info(i)[1]['local']
                timer_slots={k+1 for k,left,prev in local.get('durations',{}).values()
                             if k!=engine.selected[i] and prev<engine.turn}
                timer_slots.update(m.source_slot+1 for m in party.marks if m.remaining is not None
                                   and m.source==(i,party.teams[i].active) and m.source_slot is not None
                                   and m.source_slot!=engine.selected[i])
                timer_slots.update(pressure_slots(local,engine.turn,engine.selected[i]))
            sequence=action_plan(followups[i],switched=switched,kind=passive[i],timers=timer_slots)
            for slot,task in sequence:
                if task=='带出' and engine is not None and engine.delay_follow(i,slot):
                    emit('追击延后',i,slot=slot)
                    continue
                if slot and engine is not None:
                    if pressure_expire(local,slot-1,engine.turn):emit('双损解除',i,slot=slot)
                    engine.tick_slot(i,slot-1,emit)
                    if task=='计时':
                        engine.silent_follow(i,slot-1,emit)
                        continue
                if not slot and (blocked[i] or active_control(ps[i])):
                    emit('主动取消',i,reason=blocked[i] or active_control(ps[i]))
                    if engine is not None and blocked[i] not in ('换宠','药剂','逃跑'):engine.notify_cannot_act(i)
                    continue
                mask=masked(entries[i],i,first,slot)
                emit('出招',i,slot=slot,masked=mask)
                if engine is not None:engine.started(i,slot,mask,emit)
                if not mask:
                    if engine is not None and not slot and i!=first:fogged[i]=field_core.fog(engine,i,emit)
                    if (fogged[i] or ps[i].ticks.get('混乱',0)>0) and status_core.may_redirect(engine,i,slot):
                        redirected=early_redirect if i==first and not slot and early_redirect is not None else decide(i,'混乱','改向',slot)
                        emit('目标复核',i,slot=slot,self_target=redirected)
                        if redirected and (i,slot,'效果') in effects and (i,slot,'改向效果') not in effects:raise NeedEvidence('需要改向后的效果')
                        run(i,slot,'改向效果' if redirected else '效果')
                    else:run(i,slot,'效果')
                    if not slot:
                        active_fields=current_fields() if current_fields else fields
                        heal=0 if engine is not None else (active_fields.after_active(ps[i]) if party is None else party.after_active(i,active_fields))
                        if heal:emit('场地回复',i,amount=heal)
                        run(i,slot,'主动附加')
                    if engine is not None:
                        engine.finished(i,slot,emit)
                        if engine.pending_exits:
                            from rules215 import flush_exits
                            old=party.teams[i].active
                            flush_exits(engine,ps,emit)
                            if old!=party.teams[i].active and all(p.hp for p in ps):break
                if ps[j].hp and ps[i].hp and not mask:run(i,slot,'行动后')
                reason=stop_after_action(i)
                if reason:return finish(reason)
            if not ps[j].hp:return finish('对方阵亡' if ps[i].hp else '双方阵亡')
            if not statuses(j):return finish('异常致死')
            if party is not None and i==first and party.suppressed==j:
                emit('驱逐压制',j)
                return finish('驱逐压制')
    finally:
        if engine is not None:engine._acting_side=None
    return finish('正常')


