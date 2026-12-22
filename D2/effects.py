"""针对已给定的机制片段做复算。仅使用外部明确提供的技能属性。"""
from dataclasses import dataclass,replace
from fractions import Fraction
import random
from mechanics import integer
import pp_core
from replay import NeedEvidence
from audit import Fields,Slot,KNOWN

@dataclass(frozen=True)
class Ground:
    kind:str='无'
    name:str=''
    left:int=0
    def __post_init__(self):
        integer(self.left)
        if self.kind not in ('无','天气','环境','锁定') or (self.kind=='无')!= (self.left==0) or bool(self.name)!=bool(self.left):
            raise ValueError('场地不完整')
    def end(self):
        return replace(self,left=self.left-1) if self.left>1 else Ground()
    def accepts(self,n):
        return n.kind!='无' and self.kind!='锁定' and (self.kind=='无' or n.kind in ('锁定',self.kind))

@dataclass(frozen=True)
class Board:
    sides:tuple=(Ground(),Ground())
    def __post_init__(self):
        if len(self.sides)!=2 or not all(isinstance(x,Ground) for x in self.sides):raise ValueError('两侧场地')
    def cast(self,new,only=None):
        if only is not None:integer(only,0,1)
        if new.kind=='无':raise ValueError('清除需使用 clear')
        indices=(0,1) if only is None else (only,)
        if not all(self.sides[i].accepts(new) for i in indices):return self
        return Board(tuple(new if i in indices else x for i,x in enumerate(self.sides)))
    def clear(self,policy,only=None,*,actor=0,exclude=()):
        if only is not None:integer(only,0,1)
        a,b=self.sides if only is None else (self.sides[only],)*2
        same=(a.kind,a.name)==(b.kind,b.name)
        protected=same and (a.kind=='锁定' or a.name in exclude)
        allowed={'无条件':True,'双方有场地':'无' not in (a.kind,b.kind),
                 '非双指定或双锁':not protected,
                 '一致且非指定非锁':same and not protected,
                 '己方非指定':self.sides[integer(actor,0,1)].name not in exclude,
                 '均非锁定':'锁定' not in (a.kind,b.kind),
                 '非双锁':not a.kind==b.kind=='锁定',
                 '同类非锁定':a.kind==b.kind!='锁定'}
        if policy not in allowed:raise NeedEvidence(policy)
        if not allowed[policy]:return self
        return Board(tuple(Ground() if only in (None,i) else x for i,x in enumerate(self.sides)))
    def end(self):return Board(tuple(x.end() for x in self.sides))
    def local(self,i):
        g=self.sides[integer(i,0,1)]
        if self.sides[0].name==self.sides[1].name and g.kind!='锁定':return g.name
        if self.sides[0]!=self.sides[1] and g.name not in ('圣光','迷雾','龙阵','瘴气','风林火山'):return ''
        return g.name if g.kind in ('天气','环境') else ''
    def common(self):
        a,b=self.sides
        if a!=b:raise NeedEvidence('非对称场地不可折叠为公共场地')
        s=Slot(a.name,a.left,a.kind=='锁定')
        return Fields(environment=s) if a.kind=='环境' else Fields(weather=s)

@dataclass(frozen=True)
class Accuracy:
    """《初等洛学》脚注64的半必中模型，装备值为双方各自的合计。"""
    hit_gear:int=0
    dodge_gear:int=0
    hit_stage:int=0
    dodge_stage:int=0
    base:int=100
    extrapolate:bool=False

    def probability(self):
        integer(self.hit_gear)
        integer(self.dodge_gear)
        integer(self.hit_stage,-6,6)
        integer(self.dodge_stage,-6,6)
        if not self.extrapolate and (self.hit_stage<0 or self.dodge_stage<0):
            raise NeedEvidence('民间命中公式未覆盖负强化，请提供实际命中结果')
        def scale(step,level):
            return 450+step*level if level>=0 else Fraction(450*450,450-step*level)
        return min(Fraction(1),Fraction(integer(self.base),100)*
                   (scale(225,self.hit_stage)+self.hit_gear)/(scale(150,self.dodge_stage)+self.dodge_gear))

@dataclass(frozen=True)
class Move:
    pp:int
    maximum:int
    protected:bool=False
    sealed:bool=False
    blind:int=0
    def __post_init__(self):
        integer(self.pp,0,integer(self.maximum,1));integer(self.blind)
    def adjust(self,delta,*,exception=False):
        integer(delta,-999,999)
        row=pp_core.adjust(self.pp,self.maximum,delta,protected=self.protected,exception=exception)
        return replace(self,pp=row['after'])
    def choose(self,pressures=(),*,induced=False):
        row=pp_core.payment(self.pp,self.maximum,pressures,induced=induced,sealed=self.sealed)
        return replace(self,pp=row['remaining'])
    def cast(self,*,target='对方',sure=False,dodge='',later=False,observed=None,independent=(),
             accuracy=None,rng=None,invalid=False,perfect=False,elemental=False,miss_on_dodge=False,status_move=True,blind_self=False):
        details={}
        if target not in ('自身','对方','全场') or dodge not in ('','必闪','闪避后手'):raise ValueError('命中参数')
        if observed is not None and type(observed)!=bool:raise ValueError('观测须为布尔值')
        # 回合型必闪仅针对对敌技能；必闪后手与属性闪避可拦截对自身非必中变化技。
        if target!='对方' and dodge=='必闪':
            dodge=''
        if invalid:hit,why=False,'无效'
        elif sure:hit,why=True,'必中'
        elif target=='对方' and self.blind:hit,why=False,'致盲'
        elif dodge=='闪避后手' and later:hit,why=False,'闪避后手'
        elif dodge=='必闪':hit,why=False,'必闪'
        elif elemental:hit,why=False,'属性闪避'
        elif observed is not None:hit,why=observed,'外部结果'
        elif perfect:hit,why=True,'无概率闪避'
        elif target=='自身' and status_move:
            if accuracy is None or not accuracy.extrapolate:
                raise NeedEvidence('命中率未知，请提供实际命中结果')
            p=min(Fraction(1),Fraction(integer(accuracy.base),100))
            if p==1:hit,why=True,'无概率闪避'
            else:
                draw=(random if rng is None else rng).randrange(p.denominator)
                hit,why=draw<p.numerator,'基础命中率'
                details=dict(probability=float(p),draw=draw,draw_range=p.denominator)
        elif accuracy is not None:
            p=accuracy.probability()
            draw=None if p==1 else (random if rng is None else rng).randrange(p.denominator)
            hit,why=draw is None or draw<p.numerator,'民间公式'
            details=dict(probability=float(p),draw=draw,draw_range=p.denominator)
        else:raise NeedEvidence('命中率未知，请提供实际命中结果')
        apparent=target=='对方' and hit and miss_on_dodge and (elemental or dodge=='闪避后手' and later or dodge=='必闪')
        evaded=bool(apparent or not hit and why not in ('无效','致盲'))
        return replace(self,blind=max(0,self.blind-1)),dict(hit=hit,reason=why,evaded=evaded,display_miss=bool(apparent or not hit),
            conflict=observed is not None and observed!=hit,guaranteed_parts=[] if invalid else list(independent),**details)

def group_pp(moves,delta,skip=None):
    if skip is not None:integer(skip,0,len(moves)-1)
    return tuple(m if i==skip else m.adjust(delta) for i,m in enumerate(moves))

def recipient(caster,*,later=False,reflect=False,confused=False,pierce=False,boss=False):
    """原始目标为对方的单项效果。"""
    integer(caster,0,1)
    return caster if not pierce and (confused or later and reflect and not boss) else 1-caster

def apply_status(ps,board,caster,kind,*,immune=(),**routing):
    if kind not in KNOWN:raise ValueError(kind)
    i=recipient(caster,**routing)
    if board.local(i)=='圣光' or (i,kind) in immune:return i,'免疫'
    return i,Fields().add_status(ps[i],kind)

def purify(p,*,statuses=(),negative=False,force=False):
    if not set(statuses)<=KNOWN:raise ValueError('未知异常')
    removed=[k for k in list(p.ticks) if k in statuses]
    from status_core import remove
    for k in removed:remove(p,k)
    if '睡眠' in removed:p.deep_sleep=False
    return dict(removed=removed,stages=p.cleanse_down(force) if negative else [])

def advance(left,trace):
    """剩余次数键为 (方,技能格)。仅扣除轨迹中已出招的后续格。"""
    remaining=dict(left)
    for (i,s),n in remaining.items():integer(i,0,1);integer(s,1,4);integer(n,1)
    for row in trace:
        if row['event']!='出招' or not row['slot'] or row['masked']:continue
        key=(row['side'],row['slot'])
        if key not in remaining:raise NeedEvidence('无对应后续计数')
        remaining[key]-=1
        if remaining[key]==0:del remaining[key]
    return remaining


def audit_moves(trace,moves,selected,checks,*,pressure=None,induced=()):
    """从 D2.2 轨迹核账，选招扣费，实际发动消耗致盲。不会反写历史伤害。"""
    ledger=dict(moves);rows=[]
    for row in trace:
        i=row['side']
        if row['event']=='选招' and not row['empty'] and i in selected:
            key=(i,integer(selected[i],1,4))
            old=ledger[key]
            ledger[key]=old.choose((pressure or {}).get(i,()),induced=i in induced)
            rows.append(dict(side=i,slot=key[1],spent=old.pp-ledger[key].pp))
        elif row['event']=='出招' and not row['masked']:
            if not row['slot'] and i not in selected:continue
            key=(i,row['slot'] or selected[i])
            if key not in ledger:raise NeedEvidence('缺少技能格')
            ref=(i,row['slot'])
            if ref not in checks:raise NeedEvidence('缺少命中记录')
            ledger[key],info=ledger[key].cast(**checks[ref])
            rows.append(dict(side=i,slot=key[1],blind_left=ledger[key].blind,**info))
    return ledger,rows
