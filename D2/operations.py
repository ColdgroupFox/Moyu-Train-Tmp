"""按顺序执行技能额外效果。受击回调只处理一层，避免反伤互相递归。"""
import rules215 as fx
import stage_core
import special_core
import status_core
from conditions import HOOKS,matches,fixed_amount
from rules28 import project
from extensions214 import TIMED,NOW,register,cast_ground,adjust_board,percent_delete,recycle,notify_board_change
from segments import segment

REACTIONS=(*HOOKS,'受击','威力受击','实扣','限伤','受到波及','破盾','复活后','固伤受击')

def trigger_once(local,phase,turn):
    history=local.setdefault('triggered',{})
    if history.get(phase)==turn:return False
    history[phase]=turn
    return True

def collect_passives(g,side,phase):
    t=g.battle.teams[side]
    rows=[dict(x,_listener=t.active) for x in g.info(side)[1].get('passives',[]) if x.get('when')==phase]
    if not hasattr(g,'memory'):return rows
    for k in t.bench():
        for x in g.memory[side][k].get('passives',[]):
            if x.get('when')==phase and x.get('bench_active'):
                rows.append(dict(x,_listener=k,_sid=f'bench/{k}/'+str(x.get('_sid','passive'))))
    return rows

def notify(cast,phase):
    effects=cast.r.get('reactions',[])
    if hasattr(cast.g,'info'):
        effects=effects+collect_passives(cast.g,cast.j,phase)
    if effects:run_effects(cast,phase,reactions=effects)

def notify_damage(cast,result,power,revived):
    cast.incoming=result
    if result.get('output') or result.get('hidden'):
        if hasattr(cast,'s') and hasattr(cast,'out'):cast.was_hit=True
        notify(cast,'受击')
        if power and (result.get('power_output',result.get('output')) or result.get('hidden')):notify(cast,'威力受击')
        if result.get('fixed_output'):notify(cast,'固伤受击')
    if result.get('capped'):notify(cast,'限伤')
    if result.get('shield_broken'):notify(cast,'破盾')
    if result.get('hp_loss'):notify(cast,'实扣')
    chain=result.get('chain')
    if chain:
        pair=cast.v.defence.get('chain_target')
        side=pair[0] if isinstance(pair,list) else cast.j
        if chain.get('splash'):
            if side==cast.j:notify(cast,'受到波及')
            else:notify(indirect_context(cast.g,side,cast.log),'受到波及')
        else:
            notify_damage(indirect_context(cast.g,side,cast.log),chain,False,False)
    if revived:notify(cast,'复活后')

from timing import reflect_window,pressure_cast

from field_core import CAST_OPS,cast_name

def run_effects(cast,phase,*,reactions=None,own_passives=False):
    g,b=cast.g,cast.b
    actor=cast.i if reactions is None else cast.j
    target=cast.j if reactions is None else cast.i
    effects=cast.s.effects if reactions is None else reactions
    if own_passives:effects=collect_passives(g,actor,phase) if hasattr(g,'info') else cast.m.get('passives',[])
    from phases import sustain
    for index,x in enumerate(effects):
        if x.get('when','命中')!=phase:continue
        if x.get('after_burst') and not getattr(cast,'burst',0):continue
        if 'skill_slot' in x and cast.k!=x['skill_slot']:continue
        if x.get('_until',g.turn)<g.turn:continue
        if not matches(cast,actor,target,x.get('if',{})):continue
        if 'requires' in x and b.stacks(actor,x['requires'])<x.get('minimum',1):continue
        if x.get('once'):
            # 换前排不应刷新同一监听者的每回合次数。普通技能仍按本次在场计。
            memory=g.memory[actor][x['_listener']] if '_listener' in x else g.info(actor)[1]['local']
            if not trigger_once(memory,str(x.get('_sid',cast.key))+'/'+phase+'/'+str(x.get('_index',index)),g.turn):continue
        if x.get('chance',100)<100 and g.rng.randrange(100)>=x['chance']:continue
        op=x['op']
        source_slot=x.get('_slot',cast.k)
        source_id=str(x.get('_sid',cast.key))
        j=special_core.effect_target(actor,target,x)
        default='自身' if op in fx.SELF or op in ('化奶','提升速度','限伤转怒','跟随回血','异常反弹','召唤延长','结算延长','结算缩短','修改属性') else '对方'
        listener_target=x.get('target')=='监听者'
        sides=[actor] if listener_target else {'自身':[actor],'对方':[j],'全场':[0,1]}[x.get('target',default)]
        if not listener_target and j==actor and not x.get('pierce') and x.get('redirect',True):sides=[actor]
        if op in ('清除天气','清除环境','自爆'):sides=[actor]
        if op in NOW or op in ('结算延长','结算缩短') and len(sides)==2:sides=[actor]
        for i in sides:
            t=b.teams[i]
            target_slot=x.get('_listener',t.active) if listener_target else t.active
            p=t.members[target_slot]
            l=g.memory[i][target_slot].setdefault('local',{}) if target_slot!=t.active else g.info(i)[1]['local']
            n=fx.amount(g,actor,x)
            name=x.get('key','睡眠')
            k=fx.select_slot(x,l)
            if k is None:continue
            result=None
            src=f"{actor}/{b.teams[actor].active}/{source_id}/{x.get('_index',index)}"
            if op in fx.OPS:
                if target_slot!=t.active and op=='转换印记':
                    result=special_core.mark_effect(b,actor,i,x,source_slot,n,target_slot=target_slot)
                else:
                    eff=dict(x,member=target_slot) if target_slot!=t.active else x
                    result=fx.apply(cast,eff,actor,i,src,n,k)
            elif op in TIMED:
                register(p,dict(x,amount=n) if 'energy_slot' in x else x,f"{actor}/{b.teams[actor].active}/{source_id}/{x.get('_index',index)}")
            elif op in NOW:
                result=adjust_board(g,x.get('key','全部'),n if op=='延长场效' else -n,actor if j==actor else None)
            elif op=='比例删':result=percent_delete(g,i,dict(x,slot=k),fx.targets(t,dict(x,member=target_slot) if target_slot!=t.active else x))
            elif op=='化奶':result=recycle(g,i,dict(x,slot=k))
            elif op in stage_core.MODIFIERS:
                stage_core.register(p,x,src)
            elif op in ('压低血限','增疗','减疗',
                      '定额增疗','定额减疗','免伤','必暴','免疫概率暴击'):
                src=f"{actor}/{b.teams[actor].active}/{source_id}/{x.get('_index',index)}"
                kind=op
                value=n
                if op=='免伤' and x.get('category','全部')!='全部':kind+=x['category']
                p.modify(src,kind,x.get('key','全部'),value,x.get('duration',1))
            elif op=='切换形态':fx.shape(l,x,g.pp[i][target_slot])
            elif op=='真实回血':result=p.heal(n) if target_slot!=t.active else g.heal(i,n,'真实回血')
            elif op=='异常':result=g.apply_status(i,name,source=actor)
            elif op=='转移异常':
                original=b.teams[actor].front
                if i!=actor and name in original.ticks:
                    result=g.apply_status(i,name,source=actor)
                    if result=='已记录':status_core.remove(original,name)
            elif op=='沉睡':result=g.apply_status(i,'睡眠',True,source=actor)
            elif op=='下只异常':t.next_status=name
            elif op=='净化':
                if x.get('only_if_present') and name not in p.ticks:continue
                if not (name=='睡眠' and p.deep_sleep and x.get('preserve_deep')):
                    if status_core.remove(p,name) and name=='睡眠':p.deep_sleep=False
            elif op in ('强化','重置','倒置'):
                sx=dict(x,amount=n,member=target_slot) if target_slot!=t.active else dict(x,amount=n)
                result=fx.stage_effect(t,sx,source_id,actor==i)
            elif op in ('锁强','解锁'):
                keys=stage_core.STATS if name=='全部' else (name,)
                results=[t.lock_stage(key,holy=x.get('stage_rule')=='圣光祝福',
                    duration=x.get('duration',1),source=f'{actor}/{b.teams[actor].active}/{source_id}',
                    remove=op=='解锁') for key in keys]
                result=results[0] if len(results)==1 else results
            elif op in ('诱导','凝视'):
                if i==actor and reactions is None and cast.j==actor and x.get('target','对方')=='对方':
                    # 第 86 页注 151。同一来源的诱导被反弹后，原目标收不到解除任务。
                    old=g.info(1-actor)[1]['local']
                    if old.get('induce') and old.get('induce_source')==[actor,t.active,source_slot]:
                        old['induce_detached']=True
                if not g.induce(i,g.selected[i],n,defer_pp=op=='诱导'):
                    if l.get('induce_source')==[actor,b.teams[actor].active,source_slot]:g.induce(i,None,0)
                    continue
                if l.get('induce'):l['induce_source']=[actor,b.teams[actor].active,source_slot]
                if op=='凝视' and l.get('induce'):
                    key=str(g.selected[i])
                    g.info(i)[1].setdefault('blind',{})[key]=n
                    l['gaze']=key
            elif op=='免驱':t.expel_guard(True,x.get('duration'),source=b.teams[actor].active if actor==i and source_slot is not None else None)
            elif op=='解免驱':t.expel_guard(False)
            elif op=='双损':
                result=pressure_cast(g.info(actor)[1]['local'],source_slot,[i,t.active],
                    g.turn,n,x.get('rank',3),x.get('except_type',''),x.get('new_only',False),
                    peers=[g.info(jj)[1]['local'] for jj in (0,1)])
            elif op=='清空PP':
                from pp_core import adjust, apply_group
                row=g.pp[i][t.active]
                indices=range(len(row)) if x.get('all_slots') else [k]
                changes={z:adjust(row[z],g.spec[i][t.active].skills[z].pp,-row[z],exception=True)
                         for z in indices}
                apply_group(getattr(g,'pp_book',None),i,t.active,row,changes,'清空')
                fx.check_shape(g,i)
            elif op=='必闪':
                if source_slot is None:l['dodge']=g.turn+n-1
                else:sustain(l,'dodge',n,source_slot,g.turn)
            elif op=='属性闪避':l.setdefault('element_dodge',{})[name]=g.turn+n-1
            elif op=='旧式闪避后手':l['legacy_later']=g.turn+n-1
            elif op=='闪避后手':l['later']=g.turn+n-1
            elif op=='禁锢':b.confined[i]=n
            elif op=='限换':
                b.restricted[i]=n
                g.fresh_restrictions.add(i)
                if actor!=i and source_slot is not None:sustain(g.info(actor)[1]['local'],'restriction',n,source_slot,g.turn)
            elif op=='驱逐':
                result=special_core.arrange(g,actor,i,x)
            elif op=='致盲':
                if l.get('gaze')==str(k):l.pop('gaze')
                g.info(i)[1].setdefault('blind',{})[str(k)]=n
            elif op=='封锁':
                if k not in l.setdefault('sealed',[]):l['sealed'].append(k)
                l.setdefault('seal_until',{})[str(k)]=g.turn+n
            elif op=='解除封锁':
                if k in l.get('sealed',[]):l['sealed'].remove(k)
            elif op=='复活':
                eligible=None if 'pid' not in x else [idx for idx,mate in enumerate(t.members) if mate.pid==x['pid']]
                if 'member' in x:eligible=[x['member']] if eligible is None or x['member'] in eligible else []
                if x.get('basis')=='自爆前':n=getattr(cast,'burst',0)*n//100
                if n:
                    result=t.revive(n,eligible)
                    if result is not None and hasattr(g,'alive_before'):g.alive_before.add((i,result))
            elif op=='清除护盾':
                result=p.shield
                p.shield=0
            elif op in ('护盾','刷新盾'):result=p.give_shield(n,stack=op=='护盾')
            elif op=='限伤':
                limits=l.setdefault('limits',{})
                for key in list(limits):
                    if limits[key][1]<g.turn:del limits[key]
                limits[src]=[n,g.turn+x.get('duration',1)-1,x.get('uses')]
                result=n
            elif op=='回复':result=p.heal(n) if target_slot!=t.active else g.heal(i,n)
            elif op=='吸血':result=fx.absorb(cast,x,actor,i,n)
            elif op=='威力增幅':cast.scale=cast.scale*n//100
            elif op=='定向伤害':
                if k in t.bench():result=t.bench_damage(n,targets=[k])
            elif op=='固伤':
                n=fixed_amount(cast,dict(x,amount=n),actor,i)
                if reactions is None and i==cast.j:cast.strike(n)
                else:
                    result=segment(g,i,n,source=actor)
                    if result.get('output'):g.recover(actor!=i,i)
            elif op=='波及':
                if reactions is None and i==cast.j:cast.splash(n,lethal=x.get('lethal',False))
                else:result=t.bench_damage(n,lethal=x.get('lethal',False),reduction=p.defence.get('splash_reduction',0))
            elif op=='PP':
                opts=dict(slots=None if x.get('all_slots') else [k])
                if x.get('exclude_ids'):opts['exclude_ids']=x['exclude_ids']
                if x.get('allow_protected'):opts['allow_protected']=True
                if target_slot!=t.active:g.change_pp(i,n,member=target_slot,**opts)
                elif 'members' in x or 'member' in x:
                    for member in fx.targets(t,x):g.change_pp(i,n,member=member,**opts)
                else:g.change_pp(i,n,**opts)
            elif op=='反弹':result=reflect_window(l,actor,i,g.first,g.turn,n)
            elif op=='免疫':
                if 'statuses' in x or x.get('scope')=='同编号':
                    from audit import KNOWN
                    dest=t.shared_immunity.setdefault(str(p.pid),{}) if x.get('scope')=='同编号' else l.setdefault('partial',{})
                    for status in x.get('statuses',KNOWN):dest[status]=g.turn+n-1
                elif actor==i and source_slot is not None:sustain(l,'immune',n,source_slot,g.turn)
                else:l['immune']=g.turn+n-1
            elif op=='禁疗':l['blocked']=g.turn+n-1
            elif op=='反转':l['reverse']=g.turn+n-1
            elif op in CAST_OPS or op=='清场':
                only=actor if j==actor else None
                if op in CAST_OPS:
                    result=cast_ground(g,actor,cast_name(x),n,actor==g.first,only,force=x.get('force',False))
                    if result:g.expired=g.expired.clear('无条件',only)
                    g.fields=project(g.board)
                else:
                    old=g.board
                    g.board=g.board.clear(x.get('key','无条件'),only,actor=actor,exclude=x.get('exclude',()))
                    result=g.board is not old
                    if result:
                        g.expired=g.expired.clear('无条件',only)
                        g.fields=project(g.board)
                        notify_board_change(g,old,'clear')
                    else:
                        g.fields=project(g.board)
            elif op=='标记':
                result=special_core.mark_effect(b,actor,i,x,source_slot,n,target_slot=target_slot if target_slot!=t.active else None)
            elif op=='消耗标记':result=b.consume(i,name,n,member=target_slot if target_slot!=t.active else None)
            else:raise ValueError('效果未定义')
            cast.log('附加效果',phase=phase,operation=op,side=i,detail=result)
            if op in CAST_OPS or op=='清场' or op in NOW:break


def indirect_reactions(game,side,result,emit):
    """无主动招式的受击事件。以当前受击者为反应拥有者，禁止触发敌方主动复活时机。"""
    game.recover(False,side)
    ctx=indirect_context(game,side,lambda event,**kw:emit(event,side,detail=kw))
    notify_damage(ctx,result,False,False)

def indirect_context(game,side,log):
    from types import SimpleNamespace
    team=game.battle.teams[side]
    return SimpleNamespace(g=game,b=game.battle,i=1-side,j=side,
        v=team.front,r=game.info(side)[1]['local'],first=game.first==1-side,
        key=0,k=0,output=0,scale=100,log=log,indirect=True)
