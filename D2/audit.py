"""D2.1 逐事件复算工具。输入单个已裁定的效果，不自动推断技能。"""
from dataclasses import dataclass, field, replace
from hp_core import mitigation,damage_budget
from mechanics import integer, hp_change, status_loss, sequence, order

import protection_core
import stage_core
from stage_core import STATS,CRIT_CLEAR,HOLY_STEAL,STAGE_RULES
import status_core
from status_core import GROUPS,KNOWN
@dataclass
class Subject:
    maximum:int
    hp:int
    types:tuple=()
    shield:int=0
    locked:bool=False
    immune_down:bool=False
    stages:dict=field(default_factory=dict)
    ticks:dict=field(default_factory=dict)
    critical:int=0
    critical_source:str=''
    deep_sleep:bool=False
    blocked_status:str=''
    immunity:list=field(default_factory=list)
    locks:list=field(default_factory=list)
    defence:dict=field(default_factory=dict)
    pending:list=field(default_factory=list)
    pid:int=0
    pool:dict | None=None
    reversal_ko:bool=False
    holy_locks:list=field(default_factory=list)
    buffs:dict=field(default_factory=dict)
    modifiers:dict=field(default_factory=dict)

    def modify(self,source,op,key,amount,duration):
        # 同一来源刷新，重新插入使最新的覆盖型效果优先。常规比例减疗至多同时存在 1 个，后施加覆盖先施加。
        if op=='减疗':
            for src in [k for k,row in self.modifiers.items() if row[0]=='减疗']:
                del self.modifiers[src]
        self.modifiers.pop(source,None)
        self.modifiers[source]=[op,key,amount,duration]

    def expire_modifiers(self,*,ordering=False):
        for src,row in list(self.modifiers.items()):
            if (row[0]=='提升速度')!=ordering:continue
            row[3]-=1
            if not row[3]:del self.modifiers[src]

    def rates(self,op,key=None):
        return [n for kind,k,n,_ in self.modifiers.values()
                if kind==op and (key is None or k in ('全部',key))]

    def combat_stage(self,key):
        return stage_core.effective(self,key)

    def adjust_delta(self,key,delta):
        return stage_core.adjusted(self,key,delta)

    def __post_init__(self):
        integer(self.critical,0,2)
        integer(self.hp,0,integer(self.maximum,1));integer(self.shield,0,65535)
        for k,v in self.stages.items():
            if k not in STATS:raise ValueError(k)
            integer(v,-6,6)
        for k,v in self.ticks.items():
            if k not in KNOWN:raise ValueError(k)
            integer(v)
    def change(self,key,delta=0,*,mode='add',force=False,source='',bypass_lock=False,rule='',own=False,cap_stage=6):
        row=stage_core.decide(self,key,delta,mode=mode,force=force,bypass_lock=bypass_lock,
                              rule=rule,own=own,cap_stage=cap_stage)
        new=row['new']
        if key=='暴击':
            self.critical=new
            if not new:self.critical_source=''
            elif source and mode=='add':self.critical_source=source
        elif new:self.stages[key]=new
        else:self.stages.pop(key,None)
        if key!='暴击' and new<row['old']:
            self.defence['dropped_levels']=self.defence.get('dropped_levels',0)+(row['old']-new)
        if row['reason']=='负面免疫' and mode=='add' and delta<0 and self.defence.get('record_neg_drops'):
            self.defence.setdefault('blocked_neg_drops',[]).append([key,delta])
        return row

    def dawn_reset(self):
        return [self.change(k,mode='reset',rule='曙光') for k in list(self.stages)]

    def heal(self,n):
        integer(n)
        change=hp_change(self.hp,self.maximum,n)
        self.hp=change.after
        return change.actual
    def has_buff(self,*ops):
        return any(x['op'] in ops for x in self.buffs.values())
    def hp_floor(self):
        return max(self.defence.get('floor',0),max((x.get('amount',1) for x in self.buffs.values()
                                                  if x['op']=='锁血'),default=0))
    def true_loss(self,n):
        change=hp_change(self.hp,self.maximum,-integer(n))
        self.hp=change.after
        return -change.actual
    def lose(self,n):
        floor=self.hp_floor()
        actual=-hp_change(self.hp,self.maximum,-integer(n),floor=floor).actual
        protection_core.consume_floor(self,n,floor)
        if self.hp and actual==self.hp:
            if self.pending and self.pending[0]['mode']=='持续':
                actual-=1
            elif self.locks_left() and (not self.pending or self.defence['mode']=='排队'):
                protection_core.queue(self)
                actual-=1
        self.hp-=actual
        return actual
    def locks_left(self):
        return (self.pool if self.pool is not None else self.defence).get('charges',0)
    def spend_lock(self):
        pool=self.pool if self.pool is not None else self.defence
        pool['charges']-=1
    def protect_after_reversal(self):
        if self.hp or not self.reversal_ko or not self.defence.get('reversal_lock') or not self.locks_left():return False
        self.reversal_ko=False
        self.hp=1
        protection_core.queue(self)
        return True
    def give_shield(self,n,stack=True):
        self.shield=((self.shield if stack else 0)+integer(n))%65536
        return self.shield
    def clear_unlocked(self):
        for key in list(self.stages):
            if not self.locked and key not in self.locks and key not in self.holy_locks:
                self.stages.pop(key)

    def cleanse_down(self,force=False):
        if self.rates('强化减效正向','全部'):
            return [self.change(k,-self.stages[k],force=force) for k in STATS if self.stages.get(k,0)<0]
        return [self.change(k,mode='reset',force=force) for k in STATS if self.stages.get(k,0)<0]

@dataclass(frozen=True)
class Slot:
    name:str=''
    rounds:int=0
    locked:bool=False
    def __post_init__(self):
        integer(self.rounds)
        if bool(self.name)!=bool(self.rounds) or self.locked and not self.rounds:raise ValueError('场地与回合不符')
    def summon(self,name,rounds,lock=False):
        if not name:raise ValueError('空场地请显式清除')
        return self if self.locked else Slot(name,integer(rounds,1),lock)
    def end(self):
        return Slot() if self.rounds<=1 else replace(self,rounds=self.rounds-1)
    @property
    def active(self):return '' if self.locked else self.name

@dataclass(frozen=True)
class Fields:
    weather:Slot=Slot()
    environment:Slot=Slot()
    def end(self):return Fields(self.weather.end(),self.environment.end())
    def add_status(self,p,k):
        if k not in KNOWN:raise ValueError(k)
        if self.weather.active=='圣光':return '场地阻止'
        if k in p.immunity or status_core.innate(p.types,k):return '免疫'
        return status_core.grant(p,k)
    def after_active(self,p):
        if self.weather.active=='血月' and '恶魔' in p.types:return p.heal(80)
        return 0

def status_event(p,other,kind):
    """调用者确认此时应结算一次；不经护盾、限伤或比例减免。"""
    if kind not in p.ticks or not p.hp:raise ValueError('无有效异常结算')
    if kind not in ('中毒','剧毒','寄生','烧伤','麻醉','诅咒','束缚'):raise NotImplementedError(kind)
    tick=p.ticks[kind]+1
    change=None;amount=cost=0
    if tick==1:
        if kind=='烧伤':change=p.change('攻击',-2,mode='initial_status')
        if kind=='麻醉':change=p.change('速度',-1,mode='initial_status')
        if kind=='诅咒':cost=other.lose(status_core.curse_cost(other.hp,tick))
    if kind in status_core.DAMAGING:amount=status_loss(kind,p.maximum,tick)
    if amount and p.defence.get('dot_vuln_pct'):amount=amount*(100+p.defence['dot_vuln_pct'])//100
    converted=kind in status_core.DAMAGING and p.defence.get('status_convert',False)
    if converted:
        loss=0
    elif kind in status_core.DAMAGING and p.defence.get('dot_keep_1'):
        loss=p.lose(min(amount,max(0,p.hp-1)))
    else:
        loss=p.lose(amount)
    extra=dict(converted_heal=p.heal(amount)) if converted else {}
    gain=other.heal(loss) if kind=='寄生' else 0
    expired=status_core.advance(p,kind)
    return dict(status=kind,tick=tick,theory=amount,loss=loss,other_loss=cost,other_heal=gain,stage=change,expired=expired,**extra)

def compare(actions,subjects,fields):
    if len(actions)!=2 or len(subjects)!=2:raise ValueError('需要两方')
    w,e=fields.weather.active,fields.environment.active
    if w not in ('','血月','圣光','陨石','暴晒','阴雨','冰雹','雷暴','疾风','迷雾','星云','曙光') or e not in ('','梦境','化境','暗黑城','沃土','龙阵','铁壁','乐园','瘴气','迷宫','芬芳','海市蜃楼','风林火山'):
        raise NotImplementedError('场地顺序待核')
    selected=[]
    for a,p in zip(actions,subjects):
        if not a.adjusted and '束缚' in p.ticks:
            a=replace(a,priority=(a.priority+1)//2)
        selected.append(a)
    return order(*selected,weather=w if w in ('疾风','迷雾') else '',environment=e if e=='梦境' else '')

def field_power(n,element,physical,types,fields):
    """复算无额外攻击方属性或异常修正的场地威力。"""
    from rules28 import field_damage,WEATHER,ENV
    w,e=fields.weather.active,fields.environment.active
    if (w and e) or (w and w not in WEATHER) or (e and e not in ENV):
        raise ValueError('场地不合法')
    return field_damage(integer(n),w or e,element,Subject(1,1),Subject(1,1,types),physical=physical)

def received(p,output,*,override=None,percent=100,multipliers=(),block=0,bypass=False,cap=None,transfer=None,keep=0,cap_keep=0,cap_keep_min=None,convert=None,rescue=None,step6=None):
    """从第一次输出开始复算一段，调用方显式提供已裁定的修正。"""
    integer(keep,0,p.hp)
    if transfer is not None and (transfer is p or not isinstance(transfer,Subject) or not transfer.hp or keep):
        raise ValueError('转移目标或锁血组合无效')
    before=p.hp
    if convert is not None:integer(convert,0,100)
    row=mitigation(output,p.shield,override=override,percent=percent,multipliers=multipliers,block=block,bypass=bypass,cap=cap)
    p.shield-=row['absorbed']
    limited=row['limited']
    step6_meta={}
    step6_diverted=False
    if step6 is not None and limited>0 and transfer is None:
        limited,step6_diverted,step6_meta=step6(limited)
    moved=transfer.lose(limited) if transfer is not None else step6_meta.pop('transferred',0)
    diverted=transfer is not None or step6_diverted or convert is not None
    effective_keep=keep
    if cap_keep and not diverted and cap is not None:
        threshold=cap if cap_keep_min is None else max(cap,cap_keep_min)
        if row['after_shield']>threshold:
            effective_keep=max(effective_keep,min(before,cap_keep))
    details=damage_budget(before,0 if diverted else limited,effective_keep)
    details['diverted']=row['limited'] if diverted else 0
    final=details['payable']
    if convert is None and not p.hp_floor() and final and rescue is not None and final>=p.hp and rescue():
        final=0
        details['rescued']=True
    if convert is not None and transfer is None and not step6_diverted:
        details['converted']=p.heal(limited*integer(convert,0,100)//100)
        final=0
    floor=p.hp_floor()
    loss=p.lose(final)
    details.update(floor=floor,prevented=final-loss,rescue_prevented=details['payable']-final,
                   shield_before=p.shield+row['absorbed'],**step6_meta)
    return dict(**details,**row,transferred=moved,hp_loss=loss,hp=p.hp,shield=p.shield,
                hp_before=before,hp_delta=p.hp-before,knocked_out=bool(before and not p.hp))

def inspect_round(subjects,fields,first,events,followups=((),()),active=(True,True)):
    """已知行动顺序的复算。events 键为 (阶段,方,格号)，值为有序的零参数函数列表。"""
    if len(subjects)!=2 or subjects[0] is subjects[1]:raise ValueError('需要两个独立对象')
    plan=sequence(first,followups,active)
    if set(events)-set(plan):raise ValueError('存在无法归入本回合的事件')
    trace=[]
    for phase,side,slot in plan:
        key=(phase,side,slot)
        records=[]
        if side is not None and not subjects[side].hp:raise NotImplementedError('阵亡换人后请另起复算片段')
        if phase=='主动附加':
            records.append({'blood_moon_heal':fields.after_active(subjects[side])})
        for effect in events.get(key,()):records.append(effect())
        if phase=='异常结算':
            p=subjects[side]
            for group in GROUPS:
                for kind in group:
                    if kind in p.ticks and p.hp:
                        records.append(status_event(p,subjects[1-side],kind))
        trace.append(dict(phase=phase,side=side,slot=slot,records=records,hp=[p.hp for p in subjects]))
    return trace,fields.end()

