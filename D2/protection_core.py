"""P6.4 以真实伤害段计次。显示拆分不改变次数。"""
from mechanics import integer

def queue(p):
    p.spend_lock()
    p.pending.append({k:p.defence[k] for k in ('mode','immediate','hp','pp')})

def block_lethal(p):
    if not p.defence.get('block_lethal'):return False
    if p.pending and p.pending[0]['mode']=='持续':return True
    if p.locks_left() and (not p.pending or p.defence['mode']=='排队'):
        queue(p)
        return True
    return False

def consume_floor(p,amount,floor):
    # 仅严格截断了扣血量才消费最高的锁血线。常驻下限优先。
    if not floor or not amount or not p.hp or amount<=max(0,p.hp-floor):return
    from rules215 import active,spend
    rows=[x for x in active(p,'锁血') if x.get('amount',1)==floor]
    if p.defence.get('floor',0)<floor and rows and all('uses' in x for x in rows):
        spend(p,rows[:1])

def cap_plan(p,local,turn,special=None):
    options=[]
    for label,value in [('常驻',p.defence.get('cap')),('专属',special)]:
        if value is not None:options.append((label,value,None))
    for key,row in local.get('limits',{}).items():
        limit,until,uses=row
        if until>=turn and uses!=0:options.append(('技能/'+str(key),limit,row))
    if 'first_cap' in p.defence and local.get('first_cap_turn')!=turn:
        options.append(('每回合一次',p.defence['first_cap'],None))
    # 同额先用不限次来源，再按登记顺序选一个。一次截断只扣一次。
    def order(item):
        label,n,row=item
        return n,label=='每回合一次' or (row is not None and row[2] is not None)
    return min(options,key=order,default=('',None,None))

def settle_cap(result,plan,local,turn):
    label,n,row=plan
    result.update(cap_value=n,cap_source='',excess=0)
    if not result['capped']:return
    result.update(cap_source=label,excess=result['after_shield']-result['limited'])
    if label=='每回合一次':local['first_cap_turn']=turn
    if row is not None and row[2] is not None:
        row[2]-=1
        result['cap_uses_left']=row[2]

def entry_shield(pet):
    import pets
    return max(pet.entry_shield,pets.get_entry_shield(pet))

def worksheet(pet,initial,sheet):
    """独立副本上连续试算同一回合内的若干段。无行动、无随机数。"""
    from audit import Subject
    from lifecycle import Team,Healing
    from hp_core import split_loss
    from configuration import defence,validate_effects
    from pp_core import initial_values
    from rules215 import attach
    from rules28 import take,first_output,recover_pet,delta_display
    d=defence(initial.get('defence',{}))
    hp=initial.get('hp',-1)
    shield=initial.get('shield',-1)
    integer(hp,-1,pet.hp)
    integer(shield,-1,65535)
    p=Subject(pet.hp,pet.hp if hp==-1 else hp,types=pet.types,
              shield=entry_shield(pet) if shield==-1 else shield,defence=d)
    for i,x in enumerate(initial.get('modifiers',[])):
        if x['op'] in ('锁血','段减','减伤','易伤'):
            validate_effects([x])
            attach(p,x,str(i))
    team=Team([p])
    target=d.get('transfer')
    if target is not None:
        # 固定用零号位作为被测对象，转移仅引用试算给定的接收者。
        d['transfer']=1
        mate=integer(sheet.get('mate',0),0,65535)
        team.members.append(Subject(max(1,mate),mate))
    values=initial_values(pet.skills,initial['pp'])
    local={}
    parts=integer(sheet.get('parts',1),1,255)
    bypass=sheet.get('bypass',False)
    if type(bypass)!=bool:raise ValueError('穿盾选项无效')
    source=sheet.get('source','敌方')
    if source not in ('敌方','环境'):raise ValueError('来源无效')
    enemy=source=='敌方'
    raw=initial.get('healing',{})
    healing=Healing(**{k:raw[k] for k in ('reduction','chain','blocked','reversed') if k in raw})
    rows=[]
    for i in range(integer(sheet.get('count',3),1,8)):
        if not p.hp:break
        main=first_output(integer(sheet.get('power',0),0,65535),None,p,True)
        fixed=first_output(integer(sheet.get('fixed',0),0,65535),None,p,False)
        if main+fixed and d.get('pre_heal'):healing.apply(p,d['pre_heal'])
        plan=cap_plan(p,local,1)
        before=p.locks_left()
        r=take(team,main+fixed,power=bool(main),cap=plan[1],bypass=bypass,enemy=enemy,
               rescue=lambda:block_lethal(p))
        settle_cap(r,plan,local,1)
        r.update(split_loss(main,fixed,r['hp_loss']))
        gains=recover_pet(p,values,enemy and bool(r['output']),lambda n:healing.apply(p,n,source='复活'))
        rows.append(dict(r,index=i+1,display=delta_display(-r['hp_loss'],parts),
                         used=before-p.locks_left(),charges=p.locks_left(),pending=len(p.pending),
                         recovery=sum(x['recovery'] for x in gains),final=p.hp,pp=values[:]))
    return rows
