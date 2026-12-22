"""P6.2 异常状态表。tick 是已完成的异常结算次数。"""
from mechanics import integer,status_loss

HARD=('恐惧','睡眠','冰冻')
CONTROL=HARD+('麻醉','迷惑','混乱','束缚')
GROUPS=(CONTROL[:-1]+('烧伤',),('中毒','剧毒','寄生','诅咒'),('束缚',))
KNOWN=set().union(*GROUPS)
DAMAGING=KNOWN-set(CONTROL)
DOT=DAMAGING
LIMIT={'睡眠':4,'恐惧':4,'混乱':4,'寄生':8,'束缚':4}
IMMUNE={'烧伤':('火','神火'),'寄生':('草','神草'),'冰冻':('冰',),
        '中毒':('毒','机械'),'剧毒':('毒','机械')}

def innate(types,k):
    return bool(set(types).intersection(IMMUNE.get(k,())))

def validate_ticks(ticks):
    if not set(ticks)<=KNOWN:raise ValueError('未知异常')
    if any(len(set(group)&ticks.keys())>1 for group in GROUPS):raise ValueError('初始异常互斥')
    for k,n in ticks.items():
        if type(n)!=int or n<0:raise ValueError(f"{k}已结算次数必须是非负整数")
        if k in LIMIT and n>=LIMIT[k]:raise ValueError(f'{k}最多持续 {LIMIT[k]} 次，初始已结算次数不能超过 {LIMIT[k]-1}')

def rate(kind,phase,tick,sleep_rate=None):
    integer(tick)
    if phase=='解除' and kind in HARD+('混乱',):
        if kind in LIMIT and tick+1>=LIMIT[kind]:return 100
        if kind=='混乱':return 70 if tick==0 else 50
        if kind=='冰冻':return 10
        if not tick:return 0
        return 40 if kind=='恐惧' else sleep_rate
    if phase=='禁行' and kind in ('麻醉','迷惑'):return 50
    if phase=='改向' and kind=='混乱':return 50
    raise ValueError((kind,phase,tick))

def selection_status(ticks):
    """麻醉和迷惑只要存在（含 ticks == 0 未结算状态），次回合选招即参与禁行判定。"""
    return next((k for k in ('麻醉','迷惑') if k in ticks),None)

def may_redirect(engine,i,slot):
    if engine is None:return True
    k=slot-1 if slot else engine.selected[i]
    if k is None:return False
    s=engine.info(i)[0].skills[k]
    import pets
    return s.targets_enemy and getattr(s,'target','')!='全场' and not pets.is_confusion_immune_skill(getattr(s,'sid',0))

def mark_block(p,verdict):
    p.blocked_status=verdict['kind'] if verdict and verdict['result'] else ''

def chained(p):
    return any(p.ticks.get(k,0)>0 for k in HARD) or (
        p.blocked_status in ('麻醉','迷惑') and p.blocked_status in p.ticks)

def remove(p,k):
    if p.blocked_status==k:p.blocked_status=''
    return p.ticks.pop(k,None) is not None

def advance(p,k,*,released=None):
    """完成一次实际结算，解除时连同附属标记一起清除。"""
    tick=p.ticks[k]+1
    expired=(k in LIMIT and tick>=LIMIT[k]) if released is None else released
    if expired:remove(p,k)
    else:p.ticks[k]=tick
    return expired

def curse_cost(current,tick):
    return integer(current)//8 if integer(tick,1)==1 else 0

def grant(p,k):
    if k in p.ticks:
        if k not in LIMIT and p.defence.get('repeat_status')=='刷新':
            p.ticks[k]=0
            return '已刷新'
        return '已保留'
    for old in next(g for g in GROUPS if k in g):remove(p,old)
    p.ticks[k]=0
    return '已记录'

def release_on_hit(target,types):
    if not target.deep_sleep and tuple(types)!=('光',) and '睡眠' in target.ticks:return '睡眠'
    if {'火','神火'}.intersection(types) and '冰冻' in target.ticks:return '冰冻'
    if {'水','神水'}.intersection(types) and '烧伤' in target.ticks:return '烧伤'

def worksheet(pet,initial,wake):
    ticks=initial['ticks']
    validate_ticks(ticks)
    rows=[]
    for i,group in enumerate(GROUPS,1):
        for k in group:
            n=ticks.get(k,0)
            old=next((x for x in group if x in ticks),None)
            result='保留计数' if old==k else '替换'+old if old else '可施加'
            if old==k and k not in LIMIT and initial.get('defence',{}).get('repeat_status')=='刷新':result='刷新计数'
            if innate(pet.types,k) or k in initial.get('immunity',[]):result='免疫'
            loss=0 if k in CONTROL else status_loss(k,pet.hp,n+1)
            if k in HARD+('混乱',):
                val=rate(k,'解除',n,wake[n-1] if 1<=n<=len(wake) else None)
                note=f'下次解除 {val}%'
            elif k in ('麻醉','迷惑'):note=f"选招禁行 {rate(k,'禁行',n)}%"
            elif k=='束缚':note='主动先手减半，向上取整'
            elif initial.get('defence',{}).get('status_convert'):note=f'下次理论回 {loss}'
            else:note=f'下次理论扣 {loss}'
            rows.append(dict(group=i,name=k,category='控制' if k in CONTROL else '掉血',
                             count=ticks.get(k),limit=LIMIT.get(k),result=result,note=note))
    return rows
