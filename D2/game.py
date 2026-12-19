"""D2.5 双方同时提交动作的本地模拟。所有技能由配置定义。"""
from dataclasses import dataclass, asdict
from copy import deepcopy
from random import Random
from audit import Subject, Fields, received
from pp_core import available, charge, RoundPP
from turn_core import prepare,elimination
from mechanics import boosted, damage, integer
from effects import Accuracy, Move
from lifecycle import Team, Battle, drain
from replay import active_control


@dataclass(frozen=True)
class Skill:
    name: str
    pp: int
    priority: int = 8
    power: int = 0
    magic: bool = False
    sure: bool = True
    fixed: int = 0
    absorb: int = 0
    heal: int = 0
    shield: int = 0
    status: str = ''
    expel: bool = False
    confine: int = 0
    restrict: int = 0
    splash: int = 0

    def __post_init__(self):
        integer(self.pp,1)
        integer(self.priority,1,15)
        for n in (self.power,self.fixed,self.absorb,self.heal,self.shield,
                  self.confine,self.restrict,self.splash):
            integer(n)
        if self.status not in ('','中毒','剧毒','寄生','烧伤','麻醉','诅咒',
                               '束缚','恐惧','冰冻','睡眠','混乱','迷惑'):
            raise ValueError('未支持的异常')
        if not self.targets_enemy and not (self.heal or self.shield):
            raise ValueError('技能没有效果')

    @property
    def targets_enemy(self):
        return bool(self.power or self.fixed or self.status or self.expel or
                    self.confine or self.restrict or self.splash)


@dataclass(frozen=True)
class Pet:
    name: str
    hp: int
    speed: int
    skills: tuple
    attack: int = 100
    defense: int = 100
    magic: int = 100
    resist: int = 100
    level: int = 100
    hit: int = 0
    dodge: int = 0
    types: tuple = ()

    def __post_init__(self):
        for n in (self.hp,self.speed,self.attack,self.defense,self.magic,self.resist):
            integer(n,1)
        integer(self.level,1,100)
        integer(self.hit)
        integer(self.dodge)
        integer(len(self.skills),1,4)
        if not all(isinstance(s,Skill) for s in self.skills):
            raise ValueError('技能配置无效')
        object.__setattr__(self,'skills',tuple(self.skills))
        object.__setattr__(self,'types',tuple(self.types))


def plain(obj):
    """元组转 JSON 数组，确保内存和磁盘回放一致。"""
    import json
    return json.loads(json.dumps(obj,ensure_ascii=False))


def legacy_damage_events(value):
    """旧回放仅缺新增的伤害明细，原始事件字段与状态仍须精确匹配。"""
    if isinstance(value,list):
        return [legacy_damage_events(v) for v in value]
    if not isinstance(value,dict):
        return value
    skip=set()
    if 'hp_loss' in value and 'hp_before' in value:
        if 'payable' in value:
            skip.update(('overkill','kept','payable','diverted','rescue_prevented'))
        elif value.get('output')==0 and 'fixed_loss' in value:
            skip.update(('power_output','fixed_output','mixed_estimate'))
        skip.add('hp_after_recovery')
    return {k:legacy_damage_events(v) for k,v in value.items() if k not in skip}


class Game:
    VERSION = 'D2.5'
    auto_replace = True
    skill_type = Skill
    pet_type = Pet

    def __init__(self, teams, *, seed=0, limit=200):
        self.spec = tuple(tuple(row) for row in teams)
        if len(self.spec)!=2 or any(not 1<=len(row)<=6 for row in self.spec):
            raise ValueError('双方各需1至6只宠物')
        self.seed = integer(seed)
        self.limit = integer(limit,1)
        self.rng = Random(seed)
        self.battle = Battle(tuple(Team([Subject(p.hp,p.hp,p.types) for p in row])
                                   for row in self.spec))
        self.pp = [[[s.pp for s in p.skills] for p in row] for row in self.spec]
        self.fields = Fields()
        self.history = []
        self.last_pp = []
        self.pp_book = None
        self.outcome = None
        self.turn = 0

    def legal(self, side):
        integer(side,0,1)
        if self.outcome is not None:
            return []
        b = self.battle
        t = b.teams[side]
        moves = []
        if not (b.confined[side] or active_control(t.front) or t.entry.sleeping):
            moves = ['m'+str(k) for k,n in enumerate(self.pp[side][t.active]) if available(n)]
        swaps = [] if (b.restricted[side] and not t.free_switch or b.confined[side] or active_control(t.front) or t.entry.sleeping) else [
            's'+str(k) for k in t.bench()]
        return (moves or ['wait']) + swaps

    def observe(self):
        return plain(dict(turn=self.turn,outcome=self.outcome,pp=self.pp,
                          battle=asdict(self.battle) | {'expelled':sorted(self.battle.expelled)},
                          fields=asdict(self.fields),legal=[self.legal(i) for i in range(2)]))

    def step(self, left, right):
        commands = [left,right]
        if any(cmd not in self.legal(i) for i,cmd in enumerate(commands)):
            raise ValueError('非法行动或对战已结束')
        # 只复制当前局面，不复制整场历史。失败时不提交局面或随机数状态。
        trial = type(self).__new__(type(self))
        trial.__dict__ = deepcopy({k:v for k,v in vars(self).items() if k!='history'})
        trial.pp_book = RoundPP(trial.pp)
        events = trial._advance(commands)
        trial.last_pp = trial.pp_book.finish(trial.pp)
        trial.pp_book = None
        state = trial.observe()
        self.__dict__.update(vars(trial))
        self.history.append(plain(dict(commands=commands,events=events,state=state)))
        return state

    def step_fast(self, left, right):
        """无回滚拷贝与历史记录的快速步进，专供 AI 训练吞吐使用。"""
        commands = [left, right]
        if any(cmd not in self.legal(i) for i, cmd in enumerate(commands)):
            raise ValueError('非法行动或对战已结束')
        self.pp_book = RoundPP(self.pp)
        events = self._advance(commands)
        self.last_pp = self.pp_book.finish(self.pp)
        self.pp_book = None
        return events

    def _advance(self, commands):
        b = self.battle
        self.turn += 1
        events,effects=[],{}
        actions,passive=prepare(self,commands,self.fields)
        for i,c in enumerate(commands):
            if passive[i]:continue
            t=b.teams[i]
            pet=self.info(i)[0] if hasattr(self,'info') else self.spec[i][t.active]
            skill=pet.skills[int(c[1])]
            for phase in ('效果','改向效果'):
                def apply(world,actor=i,s=skill,redirect=phase=='改向效果'):
                    return self._cast(world,actor,s,redirect)
                effects[i,0,phase] = apply

        def pay(i):
            if hasattr(self,'pay'):return self.pay(i)
            slot = b.teams[i].active
            k = int(commands[i][1])
            values = self.pp[i][slot]
            charge(self.pp_book,i,slot,values,k,self.spec[i][slot].skills[k].pp,
                   [(3,True)] if self._extra_pp(i) else ())
            return dict(pet=slot,skill=k,remaining=values[k])

        def switch(party,i):
            if commands[i].startswith('p'):
                return self.use_item(i,int(commands[i][1:]))
            team=party.teams[i]
            old=team.active
            slot=party.switch(i,int(commands[i][1]),rng=self.rng,engine=self if hasattr(self,'info') else None)
            self.battle=party
            self._active_switch=True
            try:self._switched(i,old)
            finally:self._active_switch=False
            return dict(old=old,slot=slot)

        world,self.fields,trace = b.play(actions,self.fields,rng=self.rng,effects=effects,
            passive=passive,on_switch=switch,on_select=pay,simulation_rng=self.rng,
            switch_targets=tuple(int(c[1:]) if c.startswith('s') else None for c in commands),
            **self._round_options(effects))
        refreshed = {e['detail']['target'] for e in trace
                     if e['event'] in ('效果','改向效果') and 'restrict' in e['detail']}
        self.battle = world
        events.extend(trace)
        escaped=next((e['side'] for e in trace if e['event']=='逃跑'),None)
        if escaped is not None:
            self.outcome=1-escaped
            events.append(dict(event='对战结束',outcome=self.outcome))
            return events
        self.outcome=elimination(world.teams)
        if self.outcome is None:
            for i,t in enumerate(world.teams):
                if not t.front.hp and self.auto_replace:
                    slot = world.switch(i,t.bench()[0],rng=self.rng,engine=self if hasattr(self,'info') else None)
                    events.append(dict(event='自动补位',side=i,slot=slot))
            if self.turn>=self.limit:
                self.outcome = 'limit'
        for i in (0,1):
            timed=hasattr(self,'info') and 'restriction' in self.info(1-i)[1].get('local',{}).get('durations',{})
            if all(not team.front.hp for team in world.teams):continue
            if not timed and i not in refreshed and i not in getattr(self,'fresh_restrictions',()):
                world.tick_restriction(i)
        if self.outcome is not None:
            events.append(dict(event='对战结束',outcome=self.outcome))
        return events

    def _priority(self,i,skill):
        return skill.priority

    def _extra_pp(self,i):
        return False

    def _switched(self,i,old):
        """供带入场效果的规则集扩展。"""

    def _round_options(self,effects):
        return {}

    def _cast(self,b,i,s,redirect):
        j = i if redirect or not s.targets_enemy else 1-i
        a,d = b.teams[i],b.teams[j]
        u,v = a.front,d.front
        actor,target = self.spec[i][a.active],self.spec[j][d.active]
        acc = Accuracy(actor.hit,target.dodge,u.stages.get('命中',0),v.stages.get('闪避',0))
        _,check = Move(1,1).cast(sure=s.sure or not s.targets_enemy,accuracy=acc,rng=self.rng)
        r = dict(skill=s.name,target=j,check=check)
        if not check['hit']:
            return r
        if s.power:
            atk,df = (('魔攻','魔防') if s.magic else ('攻击','防御'))
            offense = boosted(actor.magic if s.magic else actor.attack,u.stages.get(atk,0))
            defense = boosted(target.resist if s.magic else target.defense,v.stages.get(df,0))
            roll = self.rng.randint(80,100)
            output = damage(actor.level,s.power,offense,defense,roll=roll)['result']
            r.update(roll=roll,power=received(v,output))
            if s.absorb and u.hp:
                r['drain'] = drain(u,output,s.absorb,healing=b.healing[i])
        if s.fixed and v.hp:
            r['fixed'] = received(v,s.fixed)
        if s.heal and u.hp:
            r['heal'] = b.healing[i].apply(u,s.heal)
        if s.shield and u.hp:
            r['shield'] = u.give_shield(s.shield)
        if s.splash:
            r['splash'] = d.bench_damage(s.splash)
        if v.hp and u.hp:
            if s.status:
                r['status'] = self.fields.add_status(v,s.status)
            if s.expel:
                r['expel'] = b.expel(i,j)
            if s.confine:
                b.confined[1-i] = r['confine'] = s.confine
            if s.restrict:
                b.restricted[1-i] = r['restrict'] = s.restrict
        return r

    def record(self):
        return plain(dict(version=self.VERSION,damage_trace=1,seed=self.seed,limit=self.limit,
                          teams=[[asdict(p) for p in row] for row in self.spec],
                          turns=self.history))

    @classmethod
    def replay(cls,record):
        if record['version']!=cls.VERSION:
            raise ValueError('回放版本不匹配')
        teams = [[cls.pet_type(**(p | dict(skills=[cls.skill_type(**s) for s in p['skills']])))
                  for p in row] for row in record['teams']]
        game = cls(teams,seed=record['seed'],limit=record['limit'])
        for n,turn in enumerate(record['turns'],1):
            game.step(*turn['commands'])
            actual=game.history[-1]
            if 'damage_trace' not in record and actual!=turn:
                actual=dict(actual,events=legacy_damage_events(actual['events']))
            if actual!=turn:
                raise ValueError(f'回放不一致，第{n}回合')
        return game
