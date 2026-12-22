"""Independent, deterministic worksheet functions. See rules.json for scope."""
from fractions import Fraction as F
from dataclasses import dataclass
from affinity import CHART,GODS,relation

def integer(n,low=0,high=None):
    if type(n)!=int or n<low or high is not None and n>high:raise ValueError(n)
    return n

@dataclass(frozen=True)
class Change:
    before:int
    requested:int
    after:int

    @property
    def actual(self):
        return self.after-self.before

def pp_change(current,maximum,delta):
    """单格数值变化。费用和保护规则先由调用方确定。"""
    integer(current,0,integer(maximum))
    if type(delta)!=int:raise ValueError('PP 变化量须为整数')
    if delta<0:return pp_cost(current,-delta)
    return Change(current,delta,min(maximum,current+delta))

def pp_cost(current,cost):
    """只有扣费和清空时不需要知道本槽上限。"""
    integer(current)
    integer(cost)
    return Change(current,-cost,max(0,current-cost))

def hp_change(current,maximum,delta,*,floor=0,revive=False):
    """正数回复，负数扣血。锁血不能抬高已有精力，普通回复不能复活。"""
    integer(current,0,integer(maximum,1))
    integer(floor)
    if type(delta)!=int or type(revive)!=bool:raise ValueError('精力变化参数错误')
    lower=min(current,floor)
    upper=maximum if current or revive else 0
    return Change(current,delta,min(upper,max(lower,current+delta)))

def stat_steps(base,iv,ev,level,*,hp=False,bond=0,nature=100):
    """用整数分子与分母记录取整前数值，供面板和手算复查。"""
    integer(level,1,100)
    integer(iv,0,31)
    integer(ev,0,255)
    if integer(bond) not in (0,10,20,30) or integer(nature) not in (90,100,110):
        raise ValueError('亲密或性格')
    effort=ev//4
    scaled=(2*integer(base,1)+iv+effort)*level
    offset=level+10 if hp else 5
    factor=100 if hp else nature
    numerator=(scaled+100*(bond+offset))*factor
    return dict(effort=effort,scaled=scaled,offset=offset,factor=factor,
                numerator=numerator,denominator=10000,bag=numerator//10000)

def stat(base,iv,ev,level,*,hp=False,bond=0,nature=100,gear=0,guardian=0):
    row=stat_steps(base,iv,ev,level,hp=hp,bond=bond,nature=nature)
    return row['bag']+integer(gear)+integer(guardian,0,50)

def boosted(value,stage):
    integer(stage,-6,6)
    return integer(value,1)* (F(2+stage,2) if stage>=0 else F(2,2-stage))

def damage(level,power,offense,defense,*,relation='1',roll,critical=False,crit_factor=200):
    integer(level,1,100);integer(power,1);integer(roll,80,100)
    if any(not isinstance(x,(int,F)) or x<=0 for x in [offense,defense]):raise ValueError('能力值')
    mult=F(relation)
    if mult not in (F(1,3),F(1,2),1,2,3):raise ValueError('克制倍率')
    factor=level*2//5+2
    base=int(factor*power*F(offense)/defense/50+2)
    normal=int(base*mult*roll/100)
    integer(crit_factor)
    return dict(level_factor=factor,base=base,normal=normal,result=normal*crit_factor//100 if critical else normal)

@dataclass(frozen=True)
class Action:
    priority:int
    speed:object
    wing:bool=False
    ghost_move:bool=False
    force:int=0
    adjusted:bool=False
    def __post_init__(self):
        integer(self.priority,1,15);integer(self.force,-2,2)
        if not isinstance(self.speed,(int,F)) or self.speed<0:raise ValueError('速度')

def order(a,b,weather='',environment=''):
    if weather not in ('','疾风','迷雾') or environment not in ('','梦境'):raise NotImplementedError('未覆盖的场地')
    def key(x):return (x.priority+int(weather=='迷雾' and x.ghost_move),x.speed)
    ka,kb=key(a),key(b)
    if max(ka[0],kb[0])>15:return None,'先手越界待核'
    if weather=='疾风' and ka[0]==kb[0] and a.wing!=b.wing:
        if environment=='梦境':return None,'场地冲突'
        return (0 if a.wing else 1),'疾风'
    first=None if ka==kb else int(ka<kb)
    if max(abs(a.force),abs(b.force))==2:
        if a.force!=b.force:
            if a.force==2 or b.force==-2:return 0,'高优强制先手'
            if b.force==2 or a.force==-2:return 1,'高优强制先手'
    if environment=='梦境':return (None,'同速待核') if first is None else (1-first,'梦境')
    if a.force or b.force:
        if a.force==b.force:return first,('同速待核' if first is None else '相同强制顺序')
        return int(a.force<b.force),'外部强制'
    return first,('同速待核' if first is None else '先手值' if ka[0]!=kb[0] else '速度能力值')

def spend(pp,dragon_field=False,dragon=False):
    return pp_cost(integer(pp,1),1+int(dragon_field and not dragon)).after

def sequence(first,followups=((),()),active=(True,True)):
    integer(first,0,1)
    events=[('选择并扣PP',None,None),('排序',None,None)]
    for actor in (first,1-first):
        if active[actor]:
            events.extend((e,actor,None) for e in ('主动行动','主动附加','每次行动后'))
        slots=followups[actor]
        if len(set(slots))!=len(slots):raise ValueError('重复技能格')
        for i in sorted(slots):
            events.extend([(e,actor,integer(i,1,4)) for e in ('多回合行动','每次行动后')])
        events.append(('异常结算',1-actor,None))
    return events

def status_loss(kind,max_hp,tick):
    integer(max_hp,1);integer(tick,1)
    if kind=='剧毒':return min(500,max_hp*tick//16)
    if kind=='寄生' and tick>8:return 0
    if kind in ('中毒','烧伤'):return min(200,max_hp//8)
    if kind=='寄生':return max_hp//8
    if kind=='诅咒':return min(500,max_hp//4)
    raise NotImplementedError(kind)

def replace_field(current,incoming,locked=False):
    """One weather OR environment slot. Caller supplies the slot."""
    return current if locked else incoming

def pp_delta(pool,caps,change,skip=None):
    if len(pool)!=len(caps):raise ValueError('技能格数量不符')
    integer(change,-999,999)
    if skip is not None:integer(skip,0,len(pool)-1)
    return [pp_change(v,cap,0 if i==skip else change).after
            for i,(v,cap) in enumerate(zip(pool,caps))]

def before_power(positive_count,magic):
    integer(positive_count,0);integer(magic,1)
    return min(200,magic//10) if positive_count>=3 else 0

