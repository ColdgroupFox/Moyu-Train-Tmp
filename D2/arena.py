"""对战工作台的无界面接口。两方同时提交动作，补位阶段不推进自然回合。"""
from copy import copy, deepcopy
from dataclasses import asdict, replace
from contextlib import closing
import sqlite3
from ladder import LadderGame, DB, load, fallback_species
import pets
from affinity import ELEMENTS
import turn_core
from mechanics import integer
from base_panel import STATS,ATTRS,NATURE,BONDS,GEAR_SLOTS,calculate_panel,intimacy_points,number,require

from configuration import configure,initial,techniques
from rules28 import default_rules
from game import plain
VERSION='D2.26'
TYPES=list(ELEMENTS)
ACTIONS=['m0','m1','m2','m3',*(f's{k}' for k in range(6)),'wait','p0','p1','p2','p3','escape']
BASE={}
PETS={}
TALENTS={}

def refresh_catalog():
    with closing(sqlite3.connect(DB.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        BASE.clear()
        PETS.clear()
        TALENTS.clear()
        for name in pets.REGISTRY:
            row=db.execute('select hp,atk,def,ma,md,spd from pets where pet=?',(name,)).fetchone()
            if row is None:
                row=fallback_species(name)
            if row:
                BASE[name]=[row['hp'],row['atk'],row['def'],row['ma'],row['md'],row['spd']]
                PETS[name]=load(name,con=db)
                TALENTS[name]=[(r['bloodline'],r['talent_id']) for r in db.execute('select bloodline,talent_id from talents where pet=? order by talent_id',(name,))]
                if not TALENTS[name] and PETS[name].talent_id and PETS[name].source=="replay_p13_metadata.json" and pets.get_plugin(name).talent_override:
                    TALENTS[name]=[pets.get_plugin(name).talent_override]

refresh_catalog()


def build(name):
    return dict(name=name,level=100,iv=[31]*6,ev=[0]*6,base=BASE[name].copy(),
                nature='认真',bond='友好',intimacy=0,bonus=[0]*5,
                guardian=[0]*6,types=list(PETS[name].types),
                initial=initial(),awake=True,blood=[0]*6,slots=list(range(4)),talent_id=PETS[name].talent_id,
                accuracy=[s.base_accuracy for s in PETS[name].skills]+[100]*(4-len(PETS[name].skills)),entry_shield=0,crit_bonus=0,profiles=[{} for _ in range(4)],
                gear=[dict(id=0,enabled=True,name='',sub='命中') for _ in range(3)])


def defaults():
    names=list(pets.DEFAULT_ROSTER)
    return dict(teams=[[build(n) for n in names[:3]],[build(n) for n in names[3:]]],seed=42,limit=200,rules=default_rules())


def migrate_panel_config(config):
    """仅处理旧版配置副本，不动原记录和历史指令。"""
    cfg=deepcopy(config)
    if 'wake' in cfg.get('rules',{}):
        w=cfg['rules']['wake']
        cfg['rules']['wake']=w[:2]
    for team in cfg['teams']:
        for pet in team:
            pet['level']=100
            guardian=pet['guardian']
            require(isinstance(guardian,list) and len(guardian)==6,'守护兽配置必须包含六项')
            guardian[5]=0
    return cfg


def compile_pet(b):
    require(isinstance(b,dict) and isinstance(b.get('name'),str),'预设格式错误')
    name=b['name']
    require(name in PETS,'未接入的宠物')
    report=calculate_panel(b)
    types=b['types']
    require(isinstance(types,list) and 1<=len(types)<=2 and len(set(types))==len(types)
            and all(t in TYPES for t in types),'主、副属性无效或重复')
    awake=b.get('awake',True)
    tid=b.get('talent_id')
    base_pet=load(name,skills=b.get('skill_ids'),talent_id=tid) if (b.get('skill_ids') or tid not in (None,PETS[name].talent_id)) else PETS[name]
    pet=replace(base_pet,skills=techniques(base_pet,b),awake=awake,
                guardian=tuple(b['guardian']),intimacy=b['intimacy'],
                gear_crit=report['gear_crit'],gear_anti_crit=report['gear_anti_crit'],
                entry_shield=integer(b.get('entry_shield',0),0,65535),
                crit_bonus=integer(b.get('crit_bonus',0),-200,999),
                talent=base_pet.talent if awake else '未觉醒',
                talent_id=base_pet.talent_id if awake else 0,
                ev=tuple(b['ev']),
                **dict(zip(ATTRS,report['values'])),types=tuple(types),level=b['level'],hit=report['hit'],dodge=report['dodge'])
    return pet,report


class ManualGame(LadderGame):
    auto_replace=False


class Arena:
    """快照保留 PRNG 和所有隐藏计时。关闭 keep 可用于长批次无界面推演。"""
    def __init__(self,config=None,*,keep=True):
        cfg=deepcopy(defaults() if config is None else config)
        number(cfg['seed'],0,2**32-1,'随机种子')
        number(cfg['limit'],1,1000,'回合上限')
        require(len(cfg['teams'])==2 and all(1<=len(r)<=6 for r in cfg['teams']),'双方各需 1–6 只宠物')
        teams=[[compile_pet(x)[0] for x in row] for row in cfg['teams']]
        cfg['rules']=default_rules()|cfg.get('rules',{})
        for row in cfg['teams']:
            for b in row:
                for key,val in build(b['name']).items():b.setdefault(key,val)
                b['bonus']=intimacy_points(b['bonus'])
                b['initial']=initial()|b['initial']
                b['initial']['stages']=initial()['stages']|b['initial']['stages']
                for item in b['gear']:
                    item.setdefault('id',0)
                    item.setdefault('enabled',True)
        self.config=cfg
        self.game=ManualGame(teams,seed=cfg['seed'],limit=cfg['limit'])
        configure(self.game,cfg)
        cfg['rules']['wake']=self.game.rules['wake'][:]
        self.keep=keep
        self.snapshots=[self.game] if keep else []
        self.steps=[]
        self.cursor=0

    def pending(self):
        return [] if self.game.outcome is not None else [
            i for i in self.game.rules['order'] if not self.game.battle.teams[i].front.hp]

    def legal(self,i):
        integer(i,0,1)
        if not self.pending():return self.game.legal(i)
        b=self.game.battle
        return turn_core.replacement_options(b.teams[i],i,self.pending(),b.restricted[i])

    def preview(self,left,right):
        return turn_core.preview(self,[left,right])

    def observe(self):
        g=self.game
        state=g.observe()
        state.update(legal=[self.legal(i) for i in range(2)],pending=self.pending())
        state['mask']=[[int(c in row) for c in ACTIONS] for row in state['legal']]
        state['priority']=[[g.final_priority(i,s) for s in g.info(i)[0].skills] for i in range(2)]
        state['spec']=plain([[asdict(p) for p in row] for row in g.spec])
        state['rules']=deepcopy(g.rules)
        state['order_board']=plain(asdict(g.order_board()))
        import rules215 as fx
        state['actual']=[]
        state['effective_stats']=[]
        state['badges']=[]
        from rules28 import project
        field=project(g.order_board()).environment.active
        for i,t in enumerate(g.battle.teams):
            pet=g.info(i)[0]
            speed=float(turn_core.speed_for_order(t.front,pet,field))
            for target,real in [('actual',True),('effective_stats',False)]:
                state[target].append([float(fx.ability(t.front,pet,k,real=real))
                                      for k in ('攻击','防御','魔攻','魔防')]+[speed])
            plugin=pets.get_plugin(pet.name)
            badges=list(plugin.status_badges(g,i,t.active,g.memory[i][t.active]) if plugin is not None else [])
            other=1-i
            foe_active=g.battle.teams[other].active
            for o_slot,o_pet in enumerate(g.spec[other]):
                o_plugin=pets.get_plugin(o_pet.name)
                if o_plugin is not None:
                    for b_text in o_plugin.foe_status_badges(g,other,o_slot,g.memory[other][o_slot],i,t.active):
                        if b_text not in badges:
                            badges.append(b_text)
            state['badges'].append(badges)
            state['spec'][i][t.active]=plain(asdict(pet))
        return state

    def policy(self,side):
        integer(side,0,1)
        s=self.observe()
        other=1-side
        foe=s['battle']['teams'][other]
        k=foe['active']
        front=foe['members'][k]
        pet=s['spec'][other][k]
        return dict(turn=s['turn'],outcome=s['outcome'],side=side,mask=s['mask'][side],
                    board=s['board'],order_board=s['order_board'],pending=s['pending'],inventory=s['inventory'][side],
                    own=dict(spec=s['spec'][side],actual=s['actual'][side],team=s['battle']['teams'][side],
                             memory=s['memory'][side],pp=s['pp'][side],priority=s['priority'][side],
                             badges=s['badges'][side],
                             confined=s['battle']['confined'][side],restricted=s['battle']['restricted'][side],
                             marks=[{k:m[k] for k in ('name','stacks','owner','remaining','pid')}
                                    for m in s['battle']['marks'] if m['owner'][0]==side]),
                    opponent=dict(active=k,name=pet['name'],level=pet['level'],types=pet['types'],
                                  alive=sum(bool(x['hp']) for x in foe['members']),
                                  **{x:front[x] for x in ('hp','maximum','stages','critical','ticks','shield')}))

    def step(self,left,right):
        commands=[left,right]
        for i,c in enumerate(commands):
            require(c in self.legal(i),'非法行动或对战已结束')
        pending=self.pending()
        # Game.step 先复制局面再提交，历史在本接口独立管理。
        g=copy(self.game)
        g.history=[]
        if pending:
            g=deepcopy(g)
            from pp_core import RoundPP
            g.pp_book=RoundPP(g.pp)
            events=[]
            for i in pending:
                t=g.battle.teams[i]
                old=t.active
                choice=None if commands[i]=='wait' else int(commands[i][1])
                # 双方同时补位时，前一侧的登场效果可能改变后一侧的候选。
                if t.front.hp or (choice is not None and choice not in t.bench()):
                    events.append(dict(event='补位取消',side=i,target=choice,
                                       reason='前排已存活' if t.front.hp else '指定替补不可用'))
                    continue
                slot=g.battle.switch(i,choice,rng=g.rng,engine=g)
                g.enter(i,old,g.turn+1)
                events.append(dict(event='阵亡补位',side=i,slot=slot,old=old))
                # 离场或登场效果可能使最后一只存活宠物阵亡。
                g.outcome=turn_core.elimination(g.battle.teams)
                if g.outcome is not None:
                    events.append(dict(event='对战结束',outcome=g.outcome))
                    break
            g.last_pp=g.pp_book.finish(g.pp)
            g.pp_book=None
        else:
            g.step(*commands)
            events=g.history.pop()['events']
        self.game=g
        if self.keep:
            self.steps[self.cursor:]=[dict(turn=g.turn,commands=commands,events=events,pp=deepcopy(g.last_pp),
                                           phase='补位' if pending else '行动')]
            self.cursor+=1
            self.snapshots[self.cursor:]=[g]
        return self.observe()

    def seek(self,index):
        require(self.keep,'没有开启历史快照')
        self.cursor=number(index,0,len(self.steps),'历史位置')
        self.game=self.snapshots[index]
        return self.observe()

    def record(self):
        require(self.keep,'没有开启历史快照')
        return dict(version=VERSION,config=deepcopy(self.config),cursor=self.cursor,
                    actions=[s['commands'][:] for s in self.steps])

    @classmethod
    def replay(cls,data):
        require(data['version']==VERSION,'不兼容的工作台版本')
        a=cls(data['config'])
        require(len(data['actions'])<=2*a.game.limit,'行动记录过长')
        for step in data['actions']:a.step(*step)
        a.seek(data['cursor'])
        return a

    def snapshot(self):
        state=self.observe()
        return dict(config=self.config,state=state,spec=state['spec'],
                    cursor=self.cursor,steps=self.steps)
