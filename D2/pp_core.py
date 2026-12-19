"""P4 单格 PP 规则。只读输入，调用者提交 after。"""
from mechanics import integer,pp_change,pp_cost
from replay import NeedEvidence

IMMUNE_IDS={3147,3748}

def available(current,sealed=False):
    return integer(current)>0 and not sealed

def payment(current,maximum,pressures=(),*,sealed=False,induced=False,automatic=False):
    integer(current,0,integer(maximum,1))
    if not available(current,sealed):raise ValueError('技能不可选')
    top=None
    extra=False
    if not induced and not automatic:
        levels={}
        for rank,applies in pressures:
            integer(rank,1,3)
            if type(applies)!=bool:raise ValueError('双损条件')
            levels.setdefault(rank,[]).append(applies)
        top=min(levels,default=None)
        if top and top!=3 and len(set(levels[top]))>1:raise NeedEvidence('同级双损冲突')
        extra=bool(top and levels[top][-1])
    fee=0 if induced else 1+int(extra)
    change=pp_cost(current,fee)
    return dict(before=current,requested=fee,remaining=change.after,spent=-change.actual,
                pressure_rank=top,extra=extra,induced=induced)

def adjust(current,maximum,delta,*,protected=False,temporary=False,exception=False,half=False):
    integer(current,0,integer(maximum,1))
    if type(delta)!=int:raise ValueError('PP 变化量须为整数')
    stopped=not exception and (protected or (temporary and delta<0))
    amount=0 if stopped else delta//2 if delta>0 and half else delta
    change=pp_change(current,maximum,amount)
    return dict(before=current,requested=delta,adjusted=amount,after=change.after,
                actual=change.actual,blocked=stopped)

def protected_slot(sid,slot,defence):
    import pets
    return sid in IMMUNE_IDS or pets.is_protected_skill(sid) or slot in defence.get('protected',())


class RoundPP:
    """一次行动提交的费用与变动。队位、技能格均从 0 起算。"""
    def __init__(self, teams):
        self.rows = [[row[:] for row in team] for team in teams]
        self.paid = set()
        self.events = []

    def sync(self, side, member, values, kind='其他变化', details=None):
        old = self.rows[side][member]
        if details is None:
            details = {k:dict(before=v, after=values[k], actual=values[k]-v)
                       for k,v in enumerate(old) if v!=values[k]}
        if details:
            self.events.append(dict(kind=kind,side=side,member=member,
                                    slots=[dict(slot=k,**d) for k,d in details.items()]))
        old[:] = values

    def finish(self, teams):
        for side,team in enumerate(teams):
            for member,values in enumerate(team):
                self.sync(side,member,values)
        return self.events


def charge(book, side, member, values, slot, maximum, pressures=(), **options):
    """只在已通过选招检查或睡眠补位时调用，续段和被动不重复提交。"""
    if book is not None and side in book.paid:
        raise ValueError('本方本轮已结算选招费用')
    detail = payment(values[slot],maximum,pressures,**options)
    if book is not None:
        book.sync(side,member,values)
        book.paid.add(side)
    values[slot] = detail['remaining']
    if book is not None:
        kind = '睡眠补位' if options.get('automatic') else '诱导' if detail['induced'] else '主动选择'
        book.sync(side,member,values,kind,{slot:detail})
    return detail


def apply_group(book, side, member, values, changes, kind):
    """先校验整组前值，再同时提交各格，返回值保持原接口。"""
    for k,d in changes.items():
        integer(k,0,len(values)-1)
        if values[k]!=d['before']:
            raise ValueError('PP 前值已改变')
    if book is not None:
        book.sync(side,member,values)
    for k,d in changes.items():
        values[k] = d['after']
    if book is not None:
        book.sync(side,member,values,kind,changes)
    return changes

def percent(current,maximum,rate,basis):
    integer(current,0,integer(maximum,1))
    if basis not in ('剩余PP','最大PP'):raise ValueError('PP 比例基数错误')
    return (current if basis=='剩余PP' else maximum)*integer(rate)//100

def initial_values(skills,values):
    if len(values)!=len(skills):raise ValueError('技能格数量与 PP 不符')
    result=[]
    for k,(s,n) in enumerate(zip(skills,values)):
        if type(n)!=int or not -1<=n<=s.pp:
            raise ValueError(f'第 {k+1} 格「{s.name}」初始 PP 须为 -1 或 0 至 {s.pp}')
        result.append(s.pp if n==-1 else n)
    return result

def worksheet(pet,initial,options):
    values=initial_values(pet.skills,initial['pp'][:len(pet.skills)])
    n=integer(options.get('amount',2),0,65535)
    rate=integer(options.get('rate',50),0,100)
    rows=[]
    for k,(s,v) in enumerate(zip(pet.skills,values)):
        sealed=k in initial.get('sealed',[])
        protected=protected_slot(s.sid,k,initial.get('defence',{}))
        temporary=any(x.get('op')=='免删' and (x.get('all_slots') or x.get('slot',0)==k)
                      for x in initial.get('modifiers',[]))
        def remaining(delta):
            return adjust(v,s.pp,delta,protected=protected,temporary=temporary)['after']
        def cost(pressure=False,induced=False):
            if not available(v,sealed) or induced and not s.inducible:return None
            return payment(v,s.pp,[(3,pressure)],induced=induced)['remaining']
        rows.append(dict(name=s.name,current=v,maximum=s.pp,sealed=sealed,
            protection='固有保护' if protected else '临时免删' if temporary else '无',
            normal=cost(),double=cost(True),induced=cost(induced=True),delete=remaining(-n),
            restore=remaining(n),by_max=remaining(-percent(v,s.pp,rate,'最大PP')),
            by_left=remaining(-percent(v,s.pp,rate,'剩余PP'))))
    return rows
