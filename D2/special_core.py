"""P6.5 通用效果。试算不建立对局，不抽取随机目标。"""
from mechanics import integer
from effects import recipient

BYPASS=('禁锢','限换','免伤')

def effect_target(actor,target,x):
    return 1-actor if x.get('pierce') or x.get('redirect') is False or x['op'] in BYPASS else target

def departure(bench,immune,member=None):
    if immune:return '免疫驱逐'
    if not bench:return '无存活替补'
    if member is not None and member not in bench:return '指定格不可用'
    return ''

def arrange(g,actor,i,x):
    team=g.battle.teams[i]
    member=x.get('member')
    if not x.get('immediate'):
        return g.battle.expel(actor,i,member)
    reason=departure(team.bench(),team.immune,member)
    if not reason:
        if team.front.hp:
            g.pending_exits[i]=member
        else:
            g.battle.expel(actor,i,member)
        if i!=actor:g.battle.suppressed=i
    return dict(expel=i,member=member,immediate=True,reason=reason)

def mark_room(b,i,x,key,member=None):
    return max(0,x['stack_limit']-b.stacks(i,key,member)) if 'stack_limit' in x else None

def mark_effect(b,actor,i,x,slot,amount,target_slot=None):
    from lifecycle import Mark
    t=b.teams[i]
    source=(actor,b.teams[actor].active)
    dest=t.active if target_slot is None else target_slot
    target=(i,dest)
    convert=x['op']=='转换印记'
    key=x['into'] if convert else x['key']
    room=mark_room(b,i,x,key,dest)
    if convert:
        held=b.stacks(i,x['key'],dest)
        amount=min(held,x.get('amount',held))
    if room is not None:amount=min(room,amount)
    if not amount:return 0
    ends={'保留':(),'来源':(source,),'目标':(target,),'双方':(source,target)}[x.get('exit','保留')]
    owner=(i,None) if x.get('scope') in ('队伍','同编号') else target
    pid=t.members[dest].pid if x.get('scope')=='同编号' else None
    row=Mark(key,amount,owner,ends,x.get('duration'),source,pid,slot)
    if convert:b.consume(i,x['key'],amount,dest)
    b.marks.append(row)
    return amount

def worksheet(pet,initial,options):
    from pp_core import initial_values
    def toggle(k):
        v=options.get(k,False)
        if type(v)!=bool:raise ValueError('开关错误')
        return v
    reflect=toggle('reflect')
    confused=toggle('confused')
    later=toggle('later')
    rows=[]
    for k,(s,pp) in enumerate(zip(pet.skills,initial_values(pet.skills,initial['pp']))):
        j=recipient(0,later=later,reflect=reflect,confused=confused and s.targets_enemy,pierce=s.pierce)
        target=s.target or ('对方' if s.targets_enemy else '自身')
        if not j:target='自身'
        label='不可诱导' if not s.inducible or s.automatic else 'PP 耗尽' if not pp else '已封锁' if k in initial.get('sealed',[]) else '可诱导'
        rows.append([k+1,s.name,pp,label,target,'对方' if effect_target(0,j,{'op':'禁锢'}) else '自身'])
    bench=[k for k in options.get('bench',[]) if type(k)==int and 0<=k<=5]
    member=integer(options.get('member',-1),-1,5)
    member=None if member<0 else member
    reason=departure(bench,toggle('immune'),member)
    choice=reason or ('随机选择存活替补' if member is None else f'换入第 {member+1} 格')
    return dict(rows=rows,choice=choice)

