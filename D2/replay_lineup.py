"""P11 从录像开场和双方指令构造可重复推演的输入。"""
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache

import ladder
import field_core
from rules28 import project
from replay_state import RecordingGame, Tracker, SIDES, alias, p9
from mechanics import stat


@lru_cache(None)
def load_pet(name, skills, blood):
    return ladder.load(name, skills=skills, talent_id=blood or None)


def gear(pet):
    values=Counter()
    for item in pet['equipment']:
        for part in ('main','sub'):
            values[item[part+'Attr']]+=item[part+'Value']
    return values


def build(pet, guardian, catalog, own, *, allow_common_only=False):
    pid=pet['id']
    name=catalog[pid]['pet']
    plugin=p9.pet_reg.get_plugin(name)
    if not plugin:
        raise ValueError('缺插件')
    ids=tuple(alias(s['id']) for s in pet['skills'] if alias(s['id']) in plugin.allowed_skills())
    if (not ids and not allow_common_only) or len(set(ids))!=len(ids):
        raise ValueError('配招不可用')
    blood=pet['blood']
    tid=blood['id']
    if (pid,tid)==(3447,137):
        tid=9901
    f=load_pet(name,ids or tuple(plugin.default_skills),tid)
    equip=gear(pet)
    panel=(pet.get('panel') or {}) if own else {}
    attrs={}
    for code,key,bag,gk in ((1,'attack','panelAttack','attack'),(2,'defense','panelDefense','defense'),
                            (3,'magic','panelMagic','magic'),(4,'resist','panelMagicDefense','magicDefense')):
        attrs[key]=(panel.get(bag) or getattr(f,key))+equip[code]+guardian[gk]
    # maxHp 已含装备与守护兽。速度直接取面板，守护兽没有速度项。
    return replace(f,hp=pet['maxHp'],speed=panel.get('panelSpeed') or f.speed,**attrs,
                   hit=equip[7],dodge=equip[8],gear_crit=equip[9],gear_anti_crit=equip[10],
                   awake=bool(blood['level'] and blood['id']),
                   guardian=tuple(guardian[k] for k in ('hp','attack','defense','magic','magicDefense'))+(0,))


@dataclass(frozen=True)
class Action:
    kind:int
    slot:int
    value:int
    source:str


@dataclass(frozen=True)
class Plan:
    number:int
    replacements:tuple
    actions:tuple


def plans(events):
    """拆出指令。舍弃行动先后、命中、暴击、伤害、PP 回复和状态。"""
    own=None
    replacements=[]
    for e in events:
        if e['kind']=='request':
            own=Action(e['skillType'],e['slot'],e['skillId'],'请求')
        elif e['kind']=='switch':
            replacements.append((SIDES.index(e['side']),e['oldSlot'],e['newSlot']))
            if e['side']=='self' and own and own.kind==2 and own.value==e['newSlot']:
                own=None
        elif e['kind']=='settlement':
            pair=[own,None]
            for b in e['blocks']:
                if b['kind']!='action' or b['skillType'] not in (1,2,4):
                    continue
                actor=b['actor']
                i=SIDES.index(actor['side'])
                if pair[i] is None:
                    pair[i]=Action(b['skillType'],actor['slot'],b['skillId'],'执行反推')
            yield Plan(e['round'],tuple(replacements),tuple(pair))
            own=None
            replacements=[]


class Replay(Tracker):
    def __init__(self,opening,catalog,seed=42):
        super().__init__(catalog)
        self.roster=[]
        self.omitted=[]
        self.initial=[]
        rows=[[],[]]
        for i,side in enumerate(SIDES):
            team=opening['teams'][side]
            self.initial.append(team['active'])
            group={p['slot']:p for p in team['pets']}
            if len(group)!=len(team['pets']) or team['active'] not in group:
                raise ValueError('开场队格异常')
            self.roster.append(group)
            for slot in sorted(group,key=lambda s:(s!=team['active'],s)):
                pet=group[slot]
                if pet['id'] not in catalog:
                    self.omitted.append((i,slot,pet['id']))
                    continue
                f=build(pet,team['guardian'],catalog,i==0)
                rows[i].append(f)
                self.slots[i].append(slot)
        if not all(rows):
            raise ValueError('整队缺种族')
        self.g=RecordingGame(rows,seed=seed)
        self.g.auto_replace=False
        for i,row in enumerate(rows):
            for k,f in enumerate(row):
                pet=self.roster[i][self.slots[i][k]]
                pp={alias(s['id']):s['pp'] for s in pet['skills']}
                self.g.pp[i][k]=[pp[s.sid] for s in f.skills]
                self.g.battle.teams[i].members[k].hp=pet['hp']

    def index(self,i,slot):
        if slot not in self.slots[i]:
            raise ValueError('缺队员/'+SIDES[i]+'/'+str(slot))
        return self.slots[i].index(slot)

    def include(self,i,v,panel):
        k=self.index(i,v['index'])
        if self.g.spec[i][k].pid!=v['id']:
            raise ValueError('同格变身')
        return k

    def correct(self,n,view):
        # 继承校正流程，禁用 P10 的动态增员和默认面板。
        self.last=n-1
        self.start(n,view,{})
        # ready 沿用上一结算的显示值。引擎已在上轮末自然计时一次。
        # 显示 1 回合时仅供排序，随后交给引擎自然清场。
        g=self.g
        g.board,g.expired=field_core.finish(g.board,lambda f:0)
        g.sort_board=g.order_board()
        g.fields=project(g.board)
        g.sync_enhanced_fields(keep_expired=True)

    def visible_field(self):
        g=self.g
        return tuple((now.name,now.left+1) if now.left else (old.name,old.left)
                     for now,old in zip(g.board.sides,g.expired.sides))

    def bounds(self):
        t=self.g.battle.teams[1]
        pet=self.roster[1][self.slots[1][t.active]]
        equip=gear(pet)
        f=self.g.spec[1][t.active]
        def span(key,code):
            base=int(self.pets[pet['id']][key])
            return (stat(base,0,0,100,nature=90,gear=equip[code],guardian=f.guardian[code]),
                    stat(base,31,252,100,nature=110,bond=30,gear=equip[code],guardian=f.guardian[code]))
        return span('def',2),span('md',4)

    def commands_for(self,plan,strict):
        commands=[]
        for i,a in enumerate(plan.actions):
            t=self.g.battle.teams[i]
            if a is None:
                if strict and 'wait' not in self.g.legal(i):
                    raise ValueError('缺指令/'+SIDES[i])
                commands.append('wait')
                continue
            if a.kind==4:
                raise ValueError('退出')
            if (a.kind==1 or a.source=='请求') and self.slots[i][t.active]!=a.slot:
                raise ValueError('出手队格不同/'+SIDES[i])
            if a.kind==2:
                cmd='s'+str(self.index(i,a.value))
            elif a.kind==1:
                k=next((k for k,s in enumerate(self.g.info(i)[0].skills) if s.sid==alias(a.value)),None)
                if k is None:
                    raise ValueError('技能未映射/'+str(a.value))
                # 续段也能出现在 type=1 块。零 PP 且已有同槽待发动时，
                # 不虚构一次主动支付。连续轨仍须通过合法指令检查。
                if (a.source=='执行反推' and not self.g.pp[i][t.active][k]
                        and k in self.g.info(i)[1]['local'].get('follow',())):
                    if strict and 'wait' not in self.g.legal(i):
                        raise ValueError('续段缺主动指令/'+SIDES[i])
                    commands.append('wait')
                    continue
                cmd='m'+str(k)
            else:
                raise ValueError('未知指令')
            if strict and cmd not in self.g.legal(i):
                raise ValueError('指令不可用/'+SIDES[i]+'/'+cmd)
            commands.append(cmd)
        return commands

    def forward(self,plan):
        """连续模式仅接受指令。替补请求不能反过来把模拟前排判死。"""
        g=self.g
        if plan.number!=g.turn+1:
            raise ValueError('回合断档')
        for i,t in enumerate(g.battle.teams):
            if not g.turn and self.slots[i][t.active]!=self.initial[i]:
                raise ValueError('缺首发/'+SIDES[i])
        for i,old,new in plan.replacements:
            t=g.battle.teams[i]
            if t.front.hp or t.active!=self.index(i,old):
                raise ValueError('补位时机不同/'+SIDES[i])
            k=t.active
            dest=self.index(i,new)
            if g.battle.switch(i,dest,rng=g.rng,engine=g)!=dest:
                raise ValueError('补位目标不同/'+SIDES[i])
            g.enter(i,k,plan.number)
        if any(not t.front.hp for t in g.battle.teams):
            raise ValueError('缺补位或提前阵亡')
        return g.step_fast(*self.commands_for(plan,True))
