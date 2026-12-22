"""P6.1 强化只读判定。真实等级与攻防计算等级分开。"""
from mechanics import integer,boosted

STATS=('攻击','魔攻','防御','魔防','速度','闪避','命中')
COMBAT=STATS[:4]
CRIT_CLEAR={'纯白','白之雾','雪吟','圣光祝福','缠绕之根'}
HOLY_STEAL={'云隐','金秋路霸'}
STAGE_RULES=CRIT_CLEAR|HOLY_STEAL|{'荒海降临','轻雷霁光','寂灭封印','克敌制衡','怒气中烧','衔烛移星','曙光'}
MODIFIERS=('隐藏强化','无视强化','强化反转','强化增效','强化减效')

def register(p,x,source):
    op=x['op']
    key=x.get('key','全部')
    direction=x.get('direction','全部')
    n=x.get('amount',1)
    if op in ('隐藏强化','无视强化'):
        n={k:x[k] for k in ('copy_stage','add_stage') if k in x} if op=='隐藏强化' else {}
        if not n:n['value']=x.get('amount',0) if op=='隐藏强化' else 0
        n['direction']=direction
        op='隐藏强化'
    elif direction!='全部':op+=direction
    p.modify(source,op,key,n,x.get('duration',1))

def bounded(key,level):
    if key=='暴击':return max(0,min(2,level))
    if key not in STATS:raise ValueError(key)
    return max(-6,min(6,level))

def effective(p,key):
    old=p.stages.get(key,0)
    if key not in COMBAT:return old
    for x in reversed(p.rates('隐藏强化',key)):
        if type(x)==int:return x
        direction=x.get('direction','全部')
        if direction=='正向' and old<=0 or direction=='负向' and old>=0:continue
        if 'value' in x:return x['value']
        return bounded(key,p.stages.get(x.get('copy_stage',key),0)+x.get('add_stage',0))
    return old

def adjusted(p,key,delta):
    if not delta:return 0
    sign=1 if delta>0 else -1
    suffix='正向' if sign>0 else '负向'
    def rates(op):return p.rates(op,key)+p.rates(op+suffix,key)
    if rates('强化反转'):sign=-sign
    pct=max(0,100+sum(rates('强化增效'))-sum(rates('强化减效')))
    return sign*(abs(delta)*pct//100)

def decide(p,key,delta=0,*,mode='add',force=False,bypass_lock=False,rule='',own=False,cap_stage=6):
    if key=='暴击':
        old=new=p.critical
        if mode=='add':new=bounded(key,old+integer(delta,-2,2))
        elif mode=='reset' and (force or (not own and rule in CRIT_CLEAR) or (own and rule=='怒气中烧')):new=0
        return dict(stat=key,old=old,new=new,reason='独立暴击等级')
    if key not in STATS:raise ValueError(key)
    integer(delta,-99,99)
    integer(cap_stage,0,6)
    old=p.stages.get(key,0)
    if mode=='add':
        new=bounded(key,min(max(old,cap_stage),old+adjusted(p,key,delta)))
        cap_abs=p.defence.get('stage_abs_cap')
        if cap_abs is not None:
            new=max(-cap_abs,min(cap_abs,new))
    elif mode=='reset':
        if old>0 and (p.rates('强化反转',key)+p.rates('强化反转负向',key)):
            new=bounded(key,old+old)
        elif old<0 and rule not in CRIT_CLEAR and (p.rates('强化减效',key)+p.rates('强化减效正向',key)):
            pct=max(0,100+sum(p.rates('强化增效',key)+p.rates('强化增效正向',key))-sum(p.rates('强化减效',key)+p.rates('强化减效正向',key)))
            new=bounded(key,old+(-old)*pct//100)
        else:
            new=0
    elif mode=='invert':new=-old
    elif mode=='initial_status' and (key,delta) in [('攻击',-2),('速度',-1)]:
        return dict(stat=key,old=old,new=max(-6,old+delta),reason='已处理')
    else:raise ValueError(mode)
    if rule in ('寂灭封印','衔烛移星') and mode in ('invert','reset') and old<=0:
        return dict(stat=key,old=old,new=old,reason='仅正面强化')
    if rule=='荒海降临' and key=='魔攻' and mode=='add' and delta>0:bypass_lock=True
    if rule in ('轻雷霁光','曙光') and mode=='reset' or rule=='寂灭封印' and mode=='invert' and old>0:force=True
    holy_pass=(rule in HOLY_STEAL and old>0 and mode=='reset' or
               rule=='克敌制衡' and key in ('防御','魔防') and mode=='add' and delta<0)
    locked=p.locked or key in p.locks or (key in p.holy_locks and not holy_pass)
    skip_immunity=force or (rule=='衔烛移星' and mode=='reset' and old>0)
    reason='已处理'
    if locked and not bypass_lock and not(force and (mode=='reset' or mode=='invert' and old>0)):
        reason='锁强';new=old
    elif (p.immune_down or p.has_buff('免疫负面','双免')) and new<old and not skip_immunity:
        reason='负面免疫';new=old
    return dict(stat=key,old=old,new=new,reason=reason)

def worksheet(initial,locks,amount):
    from audit import Subject
    from configuration import validate_effects
    integer(amount,1,6)
    p=Subject(1,1,stages=dict(initial['stages']),critical=initial['critical'],locks=locks)
    for j,x in enumerate(initial.get('modifiers',())):
        if x['op'] in MODIFIERS:
            validate_effects([x])
            register(p,x,str(j))
        if x['op'] in ('免疫负面','双免'):p.immune_down=True
    rows=[]
    for k in STATS:
        level=effective(p,k)
        rows.append(dict(key=k,real=p.stages.get(k,0),effective=level,
            factor=str(boosted(1,level)) if k in STATS[:5] else '—',
            changes=[decide(p,k,amount),decide(p,k,-amount),decide(p,k,mode='reset'),decide(p,k,mode='invert')]))
    return rows
