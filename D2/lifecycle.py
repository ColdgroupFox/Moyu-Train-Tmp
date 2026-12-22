"""D2.4 教材局部规则。队伍槽位固定，显式输入技能效果。"""
from copy import deepcopy
from dataclasses import dataclass, field, replace
from audit import received
from hp_core import recovery,SOURCES,damage_share
from mechanics import integer,hp_change
from replay import Entry, replacement, review_round, NeedEvidence


@dataclass(frozen=True)
class Healing:
    reduction: int = 0
    blocked: bool = False
    reversed: bool = False
    chain: int = 0

    def effective_down(self, p, *, extra_down=0, immune_down=False):
        if immune_down or p.has_buff('免疫减疗'):
            return 0
        rates = p.rates('减疗')
        if rates:
            return max(rates[-1], extra_down)
        if extra_down:
            return extra_down
        return self.reduction

    def apply(self, p, amount, *, source='技能', miasma=False, paradise=False, overflow=None, ceiling_overflow=None, extra_up=0, extra_down=0, immune_down=False, extra_flat=0, flat_floor=0, extra_ceiling=100):
        """返回精力净变化。场地覆盖百分比，定额修正仍有效。"""
        if source not in SOURCES:raise NeedEvidence(source)
        from field_core import healing_rate
        env=healing_rate(p.types,miasma,paradise)
        detail=recovery(p.hp,p.maximum,amount,source=source,blocked=self.blocked,reversed=self.reversed,
            environment=env,up=sum(p.rates('增疗'))+extra_up,chain=self.chain,
            down=self.effective_down(p,extra_down=extra_down,immune_down=immune_down),
            flat=sum(p.rates('定额增疗'))-sum(p.rates('定额减疗'))+extra_flat,
            flat_floor=max([flat_floor, *p.rates('定额减疗下限')]),
            ceiling=min([*p.rates('压低血限'),extra_ceiling],default=100))
        if overflow is not None and p.hp and detail['reason']=='常规回复':overflow.append(detail['overflow'])
        if ceiling_overflow is not None and p.hp and detail['reason']=='常规回复':ceiling_overflow.append(detail['ceiling_overflow'])
        p.hp=detail['after']
        if detail['actual']<0 and not p.hp:p.reversal_ko=True
        return detail['actual']


def drain(user, power_output, percent=100, *, healing=Healing(), miasma=False):
    # 第66–69页，取威力部分的首次输出，不含混合固伤。
    return healing.apply(user, damage_share(dict(power_output=power_output),'威力输出',percent),
                         source='吸血', miasma=miasma)


def reflect(attacker, power_output, percent=100, **modifiers):
    return received(attacker, damage_share(dict(power_output=power_output),'威力输出',percent), **modifiers)


@dataclass
class LastStand:
    """第96–97页，单次持续锁血型。伤害来源由调用者指定。"""
    recovery: int
    immediate: bool = False
    pending: bool = field(default=False, init=False)
    used: bool = field(default=False, init=False)

    def strike(self, p, output, *, enemy_skill, healing=Healing(), miasma=False, **mods):
        integer(self.recovery)
        if not p.hp or 'keep' in mods or 'transfer' in mods:
            raise NeedEvidence('仅支持存活目标的单次锁血，不含转移')
        before = p.hp
        r = received(p, output, keep=int(not self.used), **mods)
        if not self.used and not p.hp_floor() and 'converted' not in r and r['limited'] >= before:
            self.pending = True
        trigger = self.pending and (enemy_skill or self.immediate)
        net = 0
        if trigger:
            self.used, self.pending = True, False
            net = healing.apply(p, self.recovery, source='复活', miasma=miasma)
        return dict(r, pending=self.pending, triggered=trigger, recovery=net, hp=p.hp,
                    hp_delta=p.hp-before,knocked_out=not p.hp)


@dataclass
class Team:
    members: list
    active: int = 0
    immune: bool = False
    entry: Entry = field(default_factory=Entry)
    free_switch: bool = False
    next_status: str = ''
    expelled_ko: bool = False
    forced_slot: int | None = None
    immune_left: int | None = None
    immune_source: int | None = None
    shared: dict = field(default_factory=dict)
    shared_immunity: dict = field(default_factory=dict)
    stage_locks: dict = field(default_factory=dict)

    def expel_guard(self,enabled,duration=None,*,source=None):
        if duration is not None:integer(duration,1,999)
        if not enabled:
            self.immune=False
            self.immune_left=None
            self.immune_source=None
            return
        if self.immune and self.immune_left is None:return
        if duration is not None:
            if self.immune and self.immune_left is not None and duration<=self.immune_left:return
            self.immune=True
            self.immune_left=duration
            self.immune_source=source
            return
        self.immune=True
        self.immune_left=None
        self.immune_source=None

    def detach_guard(self,exiting_slot):
        if self.immune and self.immune_left is not None and self.immune_source==exiting_slot:
            self.immune_left=None
            self.immune_source=None

    def tick_guard(self):
        if self.immune_left is None:return
        self.immune_left-=1
        if not self.immune_left:self.expel_guard(False)

    def lock_stage(self,key,*,holy=False,duration=None,source='',remove=False):
        old=self.stage_locks.get(key)
        if old and old['holy'] and not holy:return False
        if not remove and old and old['left'] is None and duration is not None:return False
        if remove:
            if old and old['holy']!=holy:return False
            self.stage_locks.pop(key,None)
        else:
            self.stage_locks[key]=dict(holy=holy,left=duration,source=source)
        # 前排在回合复算时单独复制，不能依赖共享列表的对象身份。
        for member in self.members:
            for keys in (member.locks,member.holy_locks):
                if key in keys:keys.remove(key)
            if not remove:(member.holy_locks if holy else member.locks).append(key)
        return True

    def tick_locks(self):
        for key,item in list(self.stage_locks.items()):
            if item['left'] is None:continue
            item['left']-=1
            if not item['left']:self.lock_stage(key,holy=item['holy'],remove=True)


    def __post_init__(self):
        self.members = list(self.members)
        integer(self.active, 0, len(self.members)-1)
        if len({id(p) for p in self.members}) != len(self.members):
            raise ValueError('重复个体')

    @property
    def front(self):
        return self.members[self.active]

    def bench(self):
        return [i for i,p in enumerate(self.members) if i != self.active and p.hp]

    def revive(self, amount, eligible=None):
        integer(amount,1)
        for i,p in enumerate(self.members):
            if i != self.active and not p.hp and (eligible is None or i in eligible):
                p.hp = hp_change(p.hp,p.maximum,amount,revive=True).after
                p.pending.clear()
                p.reversal_ko=False
                p.blocked_status=''
                p.ticks.pop('诅咒',None)
                return i

    def bench_damage(self, amount, *, targets=None, reduction=0, lethal=False):
        """targets=None 表示群体波及。指定槽位即为非波及。"""
        integer(amount)
        slots = self.bench()
        if targets is None:
            amount = amount*(100-integer(reduction,0,100))//100
        else:
            slots = [i for i in slots if i in targets]
        losses = {i:self.members[i].lose(min(amount,self.members[i].hp-int(not lethal))) for i in slots}
        return dict(splash=targets is None, losses=losses)


@dataclass
class Mark:
    name: str
    stacks: int
    owner: tuple  # (阵营, 槽位)，槽位 None 表示队伍共享
    expires_on_exit: tuple = ()
    remaining: int | None = None
    source: tuple | None = None
    pid: int | None = None
    source_slot: int | None = None

    def __post_init__(self):
        integer(self.stacks,1)
        if self.remaining is not None:
            integer(self.remaining,1)


@dataclass
class Battle:
    teams: tuple
    marks: list = field(default_factory=list)
    confined: list = field(default_factory=lambda:[0,0])
    restricted: list = field(default_factory=lambda:[0,0])
    healing: list = field(default_factory=lambda:[Healing(),Healing()])
    expelled: set = field(default_factory=set)
    suppressed: int | None = None
    expel_targets: dict = field(default_factory=dict)

    def __post_init__(self):
        pets = [id(p) for t in self.teams for p in t.members]
        if len(self.teams)!=2 or len(set(pets))!=len(pets):
            raise ValueError('需要两支独立队伍')

    def readable(self,m,side,name,member=None):
        t=self.teams[side]
        slot=t.active if member is None else member
        return (m.name==name and m.owner in ((side,None),(side,slot))
                and (m.pid is None or m.pid==t.members[slot].pid))

    def stacks(self, side, name, member=None):
        return sum(m.stacks for m in self.marks if self.readable(m,side,name,member))

    def consume(self, side, name, amount, member=None):
        left=integer(amount)
        for m in self.marks:
            if self.readable(m,side,name,member):
                take=min(left,m.stacks)
                m.stacks-=take
                left-=take
        self.marks=[m for m in self.marks if m.stacks]
        return amount-left

    def tick_marks(self,source=None,slot=None):
        # 由技能定义计时点，调用一次扣一次。
        for m in self.marks:
            if m.source_slot!=slot:continue
            if m.remaining is not None and (source is None or m.source==source):
                m.remaining -= 1
        self.marks = [m for m in self.marks if m.remaining!=0]

    def after_active(self, side, fields):
        p = self.teams[side].front
        if fields.weather.active=='血月' and '恶魔' in p.types:
            return self.healing[side].apply(p,80,source='场地')
        return 0

    def expel(self, actor, target, member=None):
        from special_core import departure
        t=self.teams[target]
        if member is not None:integer(member,0,5)
        immune=t.immune or bool(t.front.defence.get('self_expel_immune'))
        reason=departure(t.bench(),immune,member)
        if member is None or member in t.bench():
            self.expelled.add(target)
            self.expel_targets[target]=(t.active,member)
            if actor!=target and not reason:self.suppressed=target
        return dict(expel=target,immune=immune,reserve=len(t.bench()),member=member,reason=reason)

    def finish_expels(self,dead,rng,engine=None):
        from special_core import departure
        events=[]
        waiting=self.expel_targets
        self.expel_targets={}
        self.expelled.clear()
        self.suppressed=None
        for side,(outgoing,member) in sorted(waiting.items()):
            t=self.teams[side]
            immune=t.immune or bool(t.front.defence.get('self_expel_immune'))
            reason=departure(t.bench(),immune,member)
            if outgoing!=t.active:reason='目标已离场'
            slot=None
            if not reason:
                if side in dead:
                    t.expelled_ko=True
                    t.forced_slot=member
                else:
                    slot=self.switch(side,member,rng=rng,forced=True,engine=engine)
                    if slot is not None and engine is not None and hasattr(engine, 'spec'):
                        import pets as _pets_mod
                        _ep = engine.spec[side][outgoing]
                        _epl = _pets_mod.get_plugin(_ep.name)
                        if _epl is not None:
                            _epl.on_expelled(engine, side, outgoing, _ep, engine.memory[side][outgoing])
            events.append(dict(event='驱逐结算',side=side,slot=slot,reason=reason))
        return events

    def tick_restriction(self, target):
        """施加技能完成一个技能回合时调用。"""
        self.restricted[target] = max(0,self.restricted[target]-1)

    def on_ko(self, side):
        # 阵亡立即解除禁锢并终止未完成的锁血，不提前移除退场标记。
        t=self.teams[side]
        t.detach_guard(t.active)
        p=t.front
        p.pending.clear()
        p.ticks.pop('诅咒',None)
        p.reversal_ko=False
        self.confined=[0,0]

    def _exit(self, side):
        t=self.teams[side]
        t.detach_guard(t.active)
        t.front.modifiers.clear()
        t.front.buffs={k:v for k,v in t.front.buffs.items() if v.get('permanent')}
        t.front.ticks.pop('诅咒',None)
        if '剧毒' in t.front.ticks:
            t.front.ticks['剧毒']=0
        t.front.deep_sleep=False
        t.front.blocked_status=''
        if t.front.hp:
            t.front.pending.clear()
            t.front.reversal_ko=False
            self.confined=[0,0]
        self.restricted[1-side]=0
        self.healing[side] = Healing()
        self.marks = [m for m in self.marks if (side,t.active) not in m.expires_on_exit]

    def switch(self, side, slot=None, *, rng, forced=False,engine=None):
        t = self.teams[side]
        dead = not t.front.hp
        if forced and (dead or t.immune or bool(t.front.defence.get('self_expel_immune')) or not t.bench()):
            return None
        if dead:
            if not t.bench():
                return None
            if t.expelled_ko and t.forced_slot in t.bench():slot=t.forced_slot
            elif self.restricted[side] or t.expelled_ko:slot=rng.choice(t.bench())
        elif forced:
            if slot is None:slot = rng.choice(t.bench())
        elif self.restricted[side] and not t.free_switch:
            raise ValueError('禁止主动换宠')
        if slot not in t.bench():
            raise ValueError('无效的替补')
        t.entry = replacement(t.front,t.members[slot],expelled=t.expelled_ko) if dead else Entry()
        t.expelled_ko=False
        t.forced_slot=None
        if dead:
            for key in ('冰冻','恐惧'):
                if key in t.members[slot].ticks:t.members[slot].ticks[key]=0
        t.free_switch = dead
        if engine is not None and not dead:
            from rules215 import broadcast
            broadcast(engine,side,'离场')
        self._exit(side)
        t.active = slot
        return slot

    def play(self, actions, fields, *, rng, effects=None, **kwargs):
        """回调接收战局副本。返回新战局、场地及轨迹。"""
        b = deepcopy(self)
        entries = []
        for i,t in enumerate(b.teams):
            entries.append(replace(t.entry,confined=bool(b.confined[i])))
            t.entry = Entry()
            b.confined[i] = max(0,b.confined[i]-1)
        callbacks = {key:(lambda ps,f=f:f(b)) for key,f in (effects or {}).items()}
        _, fields, log = review_round([t.front for t in b.teams],actions,fields,
            entries=entries, effects=callbacks, party=b, **kwargs)
        for t in b.teams:t.free_switch=False
        dead = log[-1]['replace_sides']
        for side in dead:b.on_ko(side)
        log.extend(b.finish_expels(dead,rng,kwargs.get('engine')))
        for t in b.teams:t.tick_guard()
        return b, fields, log
