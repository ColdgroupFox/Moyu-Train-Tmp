"""P10 按录像可见信息校正独立模拟局面。推算状态仅用于离线诊断。"""
from copy import deepcopy
from functools import lru_cache
from dataclasses import replace
import json

import ladder
import turn_core
import status_core
import replay_p9_calibrate as p9
from effects import Board
from rules28 import ground, project
from audit import Subject
from mechanics import stat

SIDES=('self','rival')
KEYS=('clientOwn','clientRival')
# Moyu Business/src/Moyu/MxClient/Core/Combat/BuffNames.cs
STATUS=dict(enumerate('睡眠 麻醉 烧伤 冰冻 中毒 剧毒 混乱 恐惧 寄生 诅咒 迷惑 恶梦 束缚'.split(),1))


def compact(value):
    def safe(v):
        if isinstance(v,dict):return {str(k):safe(x) for k,x in v.items()}
        if isinstance(v,(set,frozenset)):return sorted(map(str,v))
        if isinstance(v,(tuple,list)):return [safe(x) for x in v]
        return v
    return json.dumps(safe(value),ensure_ascii=False,sort_keys=True,default=str,separators=(',',':'))


def field_name(view):
    f=view['clientField']
    name=(f.get('name') or '').removesuffix('天气').removesuffix('环境')
    return name if f['visible'] and name!='无' else ''


def statuses(v):
    return {STATUS[b['id']] for b in v.get('buffs',[]) if b['id'] in STATUS and b.get('buffType',1)==1}


# Moyu spirit_skills.json 与 pets/common_skills.py 同名同威力、PP、先手。
ICE_SKILLS={3997:90050,3998:90051,3999:90052,4000:90053,4001:90054}
# 按原始技能编号对应已有补充技能，保留原始录像编号作核对。
SUPPLEMENTAL_IDS={101:90002,437:90021,1252:90037,1554:90039,1433:90040,1445:90011,1657:90041,1698:90042}


def alias(sid):
    return SUPPLEMENTAL_IDS.get(sid,ICE_SKILLS.get(sid,p9._REPLAY_SKILL_ALIAS.get(sid,sid)))


@lru_cache(None)
def fighter(name,ids):
    plugin=p9.pet_reg.get_plugin(name)
    if not plugin:raise ValueError('宠物缺插件')
    known=tuple(dict.fromkeys(i for i in ids if i in plugin.allowed_skills()))
    return ladder.load(name,skills=known or None)


def observed_pet(v,pets,panel):
    pid=v['id']
    if pid not in pets:raise ValueError('缺种族')
    f=fighter(pets[pid]['pet'],tuple(alias(s['id']) for s in v.get('skills',[])))
    values={'hp':v['maxHp']} if v.get('maxHp') else {}
    for attr,key in [('attack','panelAttack'),('defense','panelDefense'),('magic','panelMagic'),
                     ('resist','panelMagicDefense'),('speed','panelSpeed')]:
        if panel.get(key):values[attr]=panel[key]+(0 if attr=='speed' else 50)
    return replace(f,**values)


def sync_front(g,i,v):
    t=g.battle.teams[i]
    p=t.front
    p.maximum=v['maxHp']
    p.hp=v['hp']
    p.stages=dict(zip(p9._STAGE_NAMES,v['stages'][:7],strict=True))
    p.critical=v['stages'][7]
    if 'buffs' in v:
        current=statuses(v)
        for name in STATUS.values():
            if name not in current:p.ticks.pop(name,None)
        for name in sorted(current & status_core.KNOWN):p.ticks.setdefault(name,0)
    pp={alias(s['id']):s['pp'] for s in v['skills'] if s['pp'] is not None}
    for k,s in enumerate(g.info(i)[0].skills):
        if s.sid in pp:g.pp[i][t.active][k]=pp[s.sid]


def dynamic_order(g,commands,v,panel,pets):
    """只读模拟两个对方裸速边界。双方招式已知，不读取实际行动次序。"""
    if any(not c.startswith('m') for c in commands):return None
    probe=deepcopy(g)
    probe.turn+=1
    probe.selected=[int(c[1:]) for c in commands]
    probe.before=[t.active for t in probe.battle.teams]
    probe.prepare_history(commands)
    for i in (0,1):
        f,m=probe.info(i)
        p9.pet_reg.get_plugin(f.name).on_round_prepare(probe,i,f,m)
    a,b=(v[k] for k in KEYS)
    sp=panel.get((a['index'],a['id']),{}).get('panelSpeed')
    base=int(pets[b['id']]['spd'])
    endpoints=[]
    for ev,speed in ((0,stat(base,0,0,100,nature=90)),(252,stat(base,31,252,100,nature=110))):
        trial=deepcopy(probe)
        k=trial.battle.teams[1].active
        row=list(trial.spec[1])
        # d26-1 数据演算等血脉会读取速度努力。仅在探针内同步边界，勿写回对局。
        row[k]=replace(row[k],speed=speed,ev=(*row[k].ev[:5],ev))
        trial.spec=(trial.spec[0],tuple(row))
        fields=project(trial.order_board())
        acts,kinds=turn_core.prepare(trial,commands,fields)
        first,why=turn_core.order_pair(acts,[t.front for t in trial.battle.teams],fields,kinds,engine=trial)
        if not sp and acts[0].priority==acts[1].priority and why!='疾风':first=None
        endpoints.append((first,why,acts))
    lo,hi=endpoints
    first=lo[0] if lo[0]==hi[0] else None
    return dict(己先手=lo[2][0].priority,敌先手=lo[2][1].priority,己速度=str(lo[2][0].speed) if sp else None,
                敌速度下界=str(lo[2][1].speed),敌速度上界=str(hi[2][1].speed),
                规则=lo[1] if first is not None else '速度或条件不确定',推算=SIDES[first] if first is not None else '')


class RecordingGame(ladder.LadderGame):
    """记录每次治疗的实回与盾增量，包括血脉触发的额外回复。"""
    def __init__(self,*args,**kwargs):
        self.heals=[]
        super().__init__(*args,**kwargs)

    def heal(self,i,amount,source='技能'):
        team=self.battle.teams[i]
        p=team.front
        hp,shield=p.hp,p.shield
        value=super().heal(i,amount,source)
        self.heals.append(dict(方=SIDES[i],宠物=self.info(i)[0].name,来源=source,
            请求=amount,回传=value,精力前=hp,精力后=p.hp,实际变化=p.hp-hp,盾前=shield,盾后=p.shield))
        return value


class Tracker:
    """以队格定位，不按宠物名合并。仅在首次观测时加入对方新成员。"""
    def __init__(self,pets):
        self.pets=pets
        self.slots=[[],[]]
        self.g=None
        self.last=0
        self.chain=0
        self.ticks={}

    def include(self,i,v,panel):
        g=self.g
        slot=v['index']
        f=observed_pet(v,self.pets,panel.get((slot,v['id']),{}) if i==0 else {})
        row=list(g.spec[i])
        if slot not in self.slots[i]:
            if len(row)>=6:raise ValueError('队格超限')
            self.slots[i].append(slot)
            row.append(f)
            g.battle.teams[i].members.append(Subject(f.hp,f.hp,f.types))
            g.memory[i].append({'local':{}})
            g.pp[i].append([s.pp for s in f.skills])
        k=self.slots[i].index(slot)
        if row[k].pid!=f.pid:raise ValueError('同格变身')
        if tuple(s.sid for s in row[k].skills)!=tuple(s.sid for s in f.skills):
            g.pp[i][k]=[s.pp for s in f.skills]
        row[k]=f
        g.spec=tuple(tuple(row) if j==i else g.spec[j] for j in (0,1))
        return k

    def start(self,n,view,panel):
        fronts=[view[k] for k in KEYS]
        if self.g is None or n!=self.last+1:
            self.ticks.clear()
            left,right=fronts
            self.slots=[[left['index']],[right['index']]]
            teams=[[observed_pet(left,self.pets,panel.get((left['index'],left['id']),{}))],
                   [observed_pet(right,self.pets,{})]]
            for (slot,pid),p in sorted(panel.items()):
                if slot in self.slots[0] or pid not in self.pets:continue
                if self.pets[pid]['pet'] not in p9.pet_reg.REGISTRY:continue
                teams[0].append(observed_pet(dict(id=pid,maxHp=p['bagMaxHp']+50 if p.get('bagMaxHp') else None),self.pets,p))
                self.slots[0].append(slot)
            self.g=RecordingGame(teams,seed=42)
            self.g.auto_replace=False
            self.chain=0
        g=self.g
        g.heals.clear()
        g.outcome=None
        g.turn=n-1
        for i,v in enumerate(fronts):
            t=g.battle.teams[i]
            k=self.include(i,v,panel)
            if k!=t.active:
                old=t.active
                g.battle._exit(i)
                t.active=k
                g.enter(i,old,n)
            sync_front(g,i,v)
        self.ticks={token:self.ticks.get(token,-1)+1 for i,v in enumerate(fronts)
                    for token in ((i,v['index'],v['id'],s) for s in statuses(v)&status_core.KNOWN)}
        for (i,_,_,s),age in self.ticks.items():
            g.battle.teams[i].front.ticks[s]=min(age,status_core.LIMIT.get(s,age+1)-1)
        name=field_name(view)
        count=view['clientField'].get('weatherLeft') or 0
        if name and count<=0:raise ValueError('场地期限未知')
        f=ground(name,count if name else 0)
        if any((s.name,s.left)!=(f.name,f.left) for s in g.board.sides):
            g.board=Board((f,f))
            g.expired=Board()
        g.fields=project(g.board)
        g.sort_board=g.board
        g.sync_enhanced_fields()
        self.last=n

    def commands(self,view,post,event,requests,panel):
        """动作条件重放。换宠只用目标身份与技能，禁止读取目标结算血量或等级。"""
        cmds=[]
        reasons=[]
        for i,side in enumerate(SIDES):
            v=view[KEYS[i]]
            actions=[b for b in event['blocks'] if b['kind']=='action' and
                     b['actor']['side']==side and b['skillType'] in (1,2)]
            first=actions[0] if actions else None
            if first and first['skillType']==2:
                slot=first['actor']['slot']
                if slot not in self.slots[i]:
                    target=post[KEYS[i]]
                    if not target or target['index']!=slot:raise ValueError('换宠身份未知')
                    self.include(i,dict(index=slot,id=target['id'],skills=[dict(id=s['id']) for s in target['skills']]),panel)
                k=self.slots[i].index(slot)
                cmds.append('s'+str(k))
                reasons.append('换宠')
                continue
            ids={r['skillId'] for r in requests if r['slot']==v['index']} if i==0 else set()
            sid=next(iter(ids)) if len(ids)==1 else first['skillId'] if first else None
            if sid is None:
                cmds.append('wait')
                reasons.append('无动作')
                continue
            if first and (first['actor']['slot']!=v['index'] or first['skillId']!=sid):
                reasons.append('请求与执行不一致')
            if len(actions)>1:reasons.append('多动作')
            k=next((k for k,s in enumerate(self.g.info(i)[0].skills) if s.sid==alias(sid)),None)
            if k is None:raise ValueError(f'技能未映射/{sid}')
            cmds.append('m'+str(k))
        return cmds,reasons

    def snapshot(self,i):
        g=self.g
        t=g.battle.teams[i]
        f,m=g.info(i)
        p=t.front
        return dict(队格=self.slots[i][t.active],宠物=f.name,血脉假设=f.talent,盾=p.shield,
                    防护=compact(p.defence),效果=compact(p.buffs),异常推算=compact(p.ticks),
                    资源与被动=compact(m),印记=compact([vars(x) for x in g.battle.marks if x.owner[0]==i]))

    def advance(self,commands):
        # 指令来自动作记录，等待、续段等允许与引擎合法动作集合不同，单列。
        g=self.g
        deviations=[SIDES[i] for i,c in enumerate(commands) if c not in g.legal(i)]
        from game import RoundPP
        g.pp_book=RoundPP(g.pp)
        events=g._advance(commands)
        g.last_pp=g.pp_book.finish(g.pp)
        g.pp_book=None
        self.chain+=1
        return events,deviations
