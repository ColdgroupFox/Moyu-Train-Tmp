"""D2.6. 从随包数据库读取三费阵容。技能 ID 固定，数值由数据库提供。"""
from dataclasses import dataclass,replace
import rules215 as fx
from pathlib import Path
from conditions import matches_field
import damage_core
import pp_core
import sqlite3
import sys
from contextlib import closing
from math import ceil
from game import Game, Skill, Pet
from audit import STATS
from mechanics import stat,boosted,pp_change
from effects import Move,Accuracy,recipient
from phases import Phases,sustain,remaining_sustain,pending_slots,consume_blind
from timing import entry_status,release_gaze,combo_sure,settle_combo,selection_plan,detach_pressures
from operations import run_effects,notify,notify_damage,indirect_reactions,REACTIONS
from segments import segment
import protection_core
import field_core
from extensions214 import cast_ground
from rules28 import project,first_output,field_damage,critical,delta_display
import pets
from pets.base import positive,cleanse,reset

DB=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent.parent))/'output'/'ladder.sqlite'
SETS=pets.registered_sets()
# 玩家确认的全段必中。3999 的内部编号 90052 已由补充技能表提供必中标记。
ALL_ROUNDS_SURE=frozenset({1870, 2125, 2134, 3496, 3913, 90052})
# 仅首段必中由插件按实际发动阶段决定，不能给整个技能设必中。
FIRST_ONLY_SURE=frozenset({3813,3268,3351,3667,3599})

def skill_sure(sid,hint=''):
    if sid in ALL_ROUNDS_SURE:
        return True
    if sid in FIRST_ONLY_SURE:
        return False
    return not any(tag in (hint or '') for tag in ('非必中','可被闪避','首回合必中'))

TYPES={1:'普通',2:'火',3:'水',4:'电',5:'草',6:'冰',7:'武',8:'毒',9:'土',10:'翼',
       11:'萌',12:'虫',13:'石',14:'幽灵',15:'龙',16:'恶魔',17:'机械',18:'光',
       19:'神火',20:'神草',21:'神水'}
PAN,TEA,INK,QUEEN,DRAGON,MECH='厄影潘多拉','泷景','墨菲斯','御械女帝','圣裁战龙王','噬元械龙'

@dataclass(frozen=True)
class Technique(Skill):
    sid:int=0
    element:str=''
    category:str=''
    attack_type:int=0
    base_accuracy:int=100
    force_crit:bool=False
    fixed_formula:bool=False
    fixed_roll:int=100
    inducible:bool=True
    pierce:bool=False
    bypass:bool=False
    hidden:bool=False
    parts:int=1
    hits:int=1
    extra:int=0
    target:str=''
    independent:tuple=()
    repeats:int=0
    automatic:bool=False
    combo:int=0
    attack_pct:int=100
    defense_pct:int=100
    invalid_types:tuple=()
    silent:bool=False
    hide_numbers:bool=False
    blind_over_sure:bool=False
    miss_on_dodge:bool=False
    shield_mercy:bool=False
    effects:tuple=()
    replace_script:bool=False
    early_force:bool=False

    @property
    def targets_enemy(self):
        if self.target:return self.target in ('对方','全场')
        return not pets.is_self_target_skill(self.sid)

    def __post_init__(self):
        if self.pp<1 or not 1<=self.priority<=15 or self.power<0:
            raise ValueError('技能参数无效')


@dataclass(frozen=True)
class Fighter(Pet):
    pid:int=0
    cost:int=3
    talent:str=''
    talent_id:int=0
    source:str=''
    awake:bool=True
    intimacy:int=0
    guardian:tuple=(0,0,0,0,0,0)
    entry_shield:int=0
    crit_bonus:int=0
    gear_crit:int=0
    gear_anti_crit:int=0
    ev:tuple=(0,0,0,0,0,0)


from functools import lru_cache


@lru_cache(maxsize=1)
def _replay_catalog():
    import json
    path=Path(__file__).with_name('replay_p13_metadata.json')
    if not path.exists():
        return {}, {}
    src=json.loads(path.read_text(encoding='utf-8'))
    species={sp['name']:dict(sp['stats'],pet_id=int(pid),pet=sp['name'],
             types=','.join(map(str,sp['features'])),magic=0,nav_link=path.name)
             for pid,sp in src['species'].items()}
    return species,src['moves']


def fallback_species(name):
    return _replay_catalog()[0].get(name)


def _load_with_con(con,name,*,hit=0,dodge=0,skills=None,talent_id=None,ev=(0,0,0,0,0,0)):
    plugin=pets.get_plugin(name)
    if plugin is None:
        raise ValueError('未接入的宠物')
    chosen=tuple(plugin.default_skills if skills is None else skills)
    if not 1<=len(chosen)<=4 or not set(chosen)<=plugin.allowed_skills():
        raise ValueError('技能不属于该宠物')
    p=con.execute('SELECT * FROM pets WHERE pet=?',(name,)).fetchone()
    _p13_moves={}
    if not p:
        p=fallback_species(name)
        _p13_moves=_replay_catalog()[1]
        if not p:
            raise ValueError('未接入的宠物')
    talents=list(con.execute('SELECT * FROM talents WHERE pet=? ORDER BY talent_id',(name,)))
    if talent_id is not None:
        matched=next((r for r in talents if r['talent_id']==talent_id or r['bloodline']==talent_id),None)
        if matched is not None:
            talent_name,talent_id=matched['bloodline'],matched['talent_id']
        elif plugin.talent_override is not None and talent_id in plugin.talent_override:
            talent_name,talent_id=plugin.talent_override
        else:
            raise ValueError('血脉不属于该宠物')
    elif len(talents)==1:
        talent_name,talent_id=talents[0]['bloodline'],talents[0]['talent_id']
    elif plugin.talent_override is not None:
        talent_name,talent_id=plugin.talent_override
    elif len(talents)>1:
        matched=next((r for r in talents if r['talent_id']==plugin.default_talent or r['bloodline']==plugin.default_talent),talents[0])
        talent_name,talent_id=matched['bloodline'],matched['talent_id']
    else:
        raise ValueError('血脉未唯一确定')
    techs=[]
    for sid in chosen:
        row=con.execute('SELECT * FROM skills WHERE pet_id=? AND skill_id=?',
                        (p['pet_id'],sid)).fetchone()
        if not row or row['pet']!=name:
            if sid in plugin.extra_skill_meta:
                row=plugin.extra_skill_meta[sid]
            elif sid in plugin.supplemental_skills:
                row=con.execute('SELECT * FROM skills WHERE skill_id=? LIMIT 1',(sid,)).fetchone()
            elif _p13_moves and str(sid) in _p13_moves:
                _mv=_p13_moves[str(sid)]
                _pwr=_mv.get('power')
                _pwr_i=int(_pwr) if isinstance(_pwr,(int,float)) or (isinstance(_pwr,str) and _pwr.isdigit()) else None
                _prop=int(_mv.get('property') or 0)
                _kind=TYPES.get(_prop,'普通')+('系变化' if int(_mv.get('damageType',3))==3 else ('系物理' if int(_mv.get('damageType',3))==1 else '系魔法'))
                row={'skill_id':sid,'skill':_mv['name'],'pp_max':int(_mv['ppMax']),'priority':int(_mv.get('speed',0)),
                     'power':_pwr_i,'damage_type':int(_mv.get('damageType',3)),'attack_type':int(_mv.get('attackType',1)),
                     'kind':_kind,'hit_hints':''}
            elif _p13_moves:
                row=con.execute('SELECT * FROM skills WHERE skill_id=? LIMIT 1',(sid,)).fetchone()
            else:
                row=None
        if not row:
            raise ValueError((name,sid))
        reg=pets.get_skill(sid)
        indep=plugin.independent_skills.get(sid,reg.independent if reg else ())
        reps=plugin.repeat_skills.get(sid,reg.repeats if reg else 0)
        hits=reg.hits if reg else 1
        target=reg.target if reg and reg.target else ''
        automatic=(reg.automatic if reg else False) or pets.is_automatic_skill(sid)
        inducible=(not automatic) and (sid not in plugin.non_inducible_skills) and (reg.inducible if reg is not None else True)
        hint=row['hit_hints']
        if not hint:
            # 同一技能可能只有部分宠物的记录带有命中标记。
            other=con.execute("SELECT hit_hints FROM skills WHERE skill_id=? AND hit_hints<>'' LIMIT 1",(sid,)).fetchone()
            if other:hint=other[0]
        techs.append(Technique(row['skill'],row['pp_max'],row['priority'],
            row['power'] or 0,row['damage_type']==2,
            skill_sure(sid,hint),
            sid=sid,element=row['kind'].split('系')[0],
            attack_type=row['attack_type'],category={1:'物理',2:'魔法'}.get(row['damage_type'],'变化'),
            base_accuracy=plugin.skill_base_accuracy.get(sid,reg.base_accuracy if reg else 100),
            independent=indep,repeats=reps,hits=hits,target=target,inducible=inducible,
            automatic=automatic,combo=reg.combo if reg else 0,
            pierce=(sid in plugin.pierce_skills) or bool(reg and reg.pierce),
            hide_numbers=sid in plugin.hide_number_skills))
    hp,atk,df,ma,md,spd=[stat(p[k],31,ev[idx],100,hp=k=='hp')
                         for idx,k in enumerate(('hp','atk','def','ma','md','spd'))]
    return Fighter(name,hp,spd,techs,atk,df,ma,md,hit=hit,dodge=dodge,
        types=tuple(TYPES[int(x)] for x in str(p['types']).split(',')),
        pid=p['pet_id'],cost=p['magic'],talent=talent_name,
        talent_id=talent_id,source=p['nav_link'],ev=tuple(ev))

def load(name, *, db=DB, hit=0, dodge=0, skills=None, talent_id=None, con=None, ev=(0,0,0,0,0,0)):
    if con is not None:
        return _load_with_con(con,name,hit=hit,dodge=dodge,skills=skills,talent_id=talent_id,ev=ev)
    with closing(sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro',uri=True)) as conn:
        conn.row_factory=sqlite3.Row
        return _load_with_con(conn,name,hit=hit,dodge=dodge,skills=skills,talent_id=talent_id,ev=ev)


class LadderGame(Phases,Game):
    VERSION='D2.26-three'
    skill_type=Technique
    pet_type=Fighter

    def __init__(self,teams,**kw):
        super().__init__(teams,**kw)
        for row in self.spec:
            for pet in row:
                plugin=pets.get_plugin(pet.name) if isinstance(pet,Fighter) else None
                if plugin is None or not 1<=len(pet.skills)<=4 or not {s.sid for s in pet.skills}<=plugin.allowed_skills():
                    raise ValueError('仅支持已接入宠物的配招')
        self._initialize_lineup()

    def _initialize_lineup(self,initial_memory=None):
        self.init_rules()
        self.alive_before=fx.living(self)
        self.memory=initial_memory if initial_memory is not None else [[{'local':{}} for p in row] for row in self.spec]
        for i in (0,1):
            self.enter(i,None,1)

    def observe(self):
        from copy import deepcopy
        from dataclasses import asdict
        from game import plain
        return dict(super().observe(),memory=deepcopy(self.memory),board=plain(asdict(self.board)),
                    expired=plain(asdict(self.expired)),inventory=deepcopy(self.inventory))

    def info(self,i):
        slot=self.battle.teams[i].active
        pet,m=self.spec[i][slot],self.memory[i][slot]
        m.setdefault('local',{})
        p=self.battle.teams[i].front
        l=m.get('local',{})
        if l.get('shape') or p.has_buff('强化技能'):
            pet=replace(pet,skills=tuple(fx.skill_view(s,p,l,k) for k,s in enumerate(pet.skills)))
        return pet,m

    def enter(self,i,old,turn):
        a=self.battle.teams[i]
        pet,m=self.info(i)
        if old is not None:
            prev=self.memory[i][old]
            # 只移除绑定到离场者的锁，保留其他来源的全队锁强。
            for key,lock in list(a.stage_locks.items()):
                if lock.get('until_exit_slot')==old:
                    a.lock_stage(key,holy=lock['holy'],remove=True)
            exit_pet=self.spec[i][old]
            exit_plugin=pets.get_plugin(exit_pet.name)
            if exit_plugin is not None:
                exit_plugin.on_exit(self,i,old,exit_pet,prev)
            if self.battle.teams[1-i].front.hp>0:
                detach_pressures(prev.get('local',{}),self.info(1-i)[1].get('local',{}),[1-i,self.battle.teams[1-i].active])
            if prev.get('local',{}).get('cynthia_locked') or prev.get('local',{}).get('bore_locked') or prev.get('local',{}).get('nanyan_locked') or prev.get('local',{}).get('pijia_locked') or prev.get('local',{}).get('bubian_locked'):
                a.members[old].locked=False
            if prev.get('local',{}).get('lose_pos_on_exit'):
                reset(a.members[old],True)
            opp_pw=self.info(1-i)[1].get('local',{}).get('power_weak')
            if opp_pw and opp_pw.get('source')==[i,old] and (prev.get('local',{}).get('power_weak_timer',-1)>=turn or opp_pw.get('until',-1)>=turn):
                opp_pw['perm']=True
            self.battle.confined[i]=0
            prev['local']={}
            opp=self.info(1-i)[1].get('local',{})
            lock=opp.get('induce')
            if not opp.get('induce_detached'):
                release_gaze(self.info(1-i)[1],opp)
                if lock and not a.members[old].hp:lock[1]=min(1,lock[1])
                else:opp.pop('induce',None)
            if prev['local'].get('power_weak_persist_on_exit'):
                _pwt=prev['local'].get('power_weak_target')
                if _pwt is not None:
                    _fs,_fslot=_pwt
                    if self.battle.teams[_fs].active==_fslot:
                        _pw=self.memory[_fs][_fslot].get('local',{}).get('power_weak')
                        if _pw:_pw['perm']=True
            a.members[old].immune_down=False
            a.members[old].modifiers.pop('time_rewound_half',None)
            a.members[old].defence.pop('self_expel_immune',None)
            a.members[old].modifiers.pop('miaowu_base_spd',None)
            a.members[old].modifiers.pop('feilong_atk',None)
            a.members[old].modifiers.pop('xinghe_neg_half',None)
            a.members[old].defence.pop('status_convert',None)
            a.members[old].modifiers.pop('shuiwu_type',None)
            a.members[old].modifiers.pop('xunjie_spd',None)
            a.members[old].defence.pop('dot_keep_1',None)
            opp_pet,opp_mem=self.info(1-i)
            opp_mem.get('local',{}).pop('dodge_foe_slots',None)
            opp_pl=pets.get_plugin(opp_pet.name)
            if opp_pl is not None:opp_pl.on_foe_exit(self,1-i,i,old,opp_pet,opp_mem)
        m['local']={'odd':bool(turn%2)}
        m['entries']=m.get('entries',0)+1
        shield=protection_core.entry_shield(pet)
        if shield:a.front.shield=max(shield,a.front.shield)
        if old is not None:
            self.before[i]=a.active
            fx.entry(self,i,turn)
        if a.next_status:
            self.apply_status(i,a.next_status)
            a.next_status=''
        if old is not None:
            next_sh=a.shared.pop('next_entry_shield',0)
            if next_sh>0:
                a.front.shield+=next_sh
            changyu_sh=a.shared.pop('changyu_next_shield',0)
            if changyu_sh>0:
                a.front.give_shield(changyu_sh,stack=True)
            if a.shared.pop('next_entry_extra_pp',False):
                m['local'].setdefault('pressure',[]).append((3,''))
            prio_b=a.shared.pop('next_entry_prio_bonus',0)
            if prio_b:
                m['local']['entry_first_prio']=prio_b
            if a.shared.pop('next_entry_immune_1t',False):
                m['local']['entry_immune_1t']=True
            if a.shared.pop('next_entry_qingdian',False) and len(pet.types)==1:
                m['local']['qingdian_state']=True
            hg_info=a.shared.pop('next_entry_huiguang',None)
            if hg_info and ('光' in pet.types or '电' in pet.types):
                if hg_info.get('has_ami') and pet.name=='协律艾米':
                    a.front.shield+=500
                else:
                    a.front.shield+=a.front.maximum*25//100
            pass_st=a.shared.pop('liuguang_pass_stages',None)
            if pass_st:
                for _st in pass_st:
                    a.front.change(_st,1)
            next_st=a.shared.pop('next_entry_status',None)
            if next_st:
                self.apply_status(i,next_st)
        a.entry=entry_status(a)
        plugin=pets.get_plugin(pet.name)
        if plugin is not None:
            plugin.on_enter_always(self,i,old,turn)
        if pet.awake and plugin is not None:
            plugin.on_enter(self,i,old,turn)
        for k,q in enumerate(self.spec[i]):
            ally_plugin=pets.get_plugin(q.name)
            if q.awake and ally_plugin is not None:
                ally_plugin.on_ally_enter(self,i,k,a.active,old,turn)
        if m.get('time_rewound'):
            a.front.modify('time_rewound_half','强化减效正向','全部',50,9999)
        if m.get('mozhang'):
            a.front.change('防御',-1)
        if m.get('xilun_shorten'):
            a.front.modify('xilun_shorten','召唤缩短','全部',5 if m.get('time_rewound') else 3,9999)
        if old is not None:
            opp_pet,opp_mem=self.info(1-i)
            opp_pl=pets.get_plugin(opp_pet.name)
            if opp_pl is not None:
                opp_pl.on_foe_enter(self,1-i,i,a.active,opp_pet,opp_mem)



    @staticmethod
    def charge(m):
        m['mana']=min(4,m.get('mana',0)+1)

    def _advance(self,commands):
        self.selected=[int(c[1]) if c.startswith('m') else None for c in commands]
        self.before=[t.active for t in self.battle.teams]
        self.selection=selection_plan(self.battle.teams,self.rng,commit=True)
        self.sort_board=self.order_board()
        self.fields=project(self.sort_board)
        self.fresh_restrictions=set()
        self.alive_before=fx.living(self)
        self.prepare_history(commands)
        self.hurt=[0,0]
        self.dragon_hit_turn=[-1,-1]
        self.hurt_power=[0,0]
        self.hurt_fixed=[0,0]
        self.last_hurt=[0,0]
        self.switching=[c.startswith('s') for c in commands]
        for i,c in enumerate(commands):
            t=self.battle.teams[i]
            if not t.front.hp:continue
            p,m=self.info(i)
            local=m['local']
            t.front.immune_down=bool(local.get('negative',0)>self.turn)
            plugin=pets.get_plugin(p.name)
            if plugin is not None:plugin.on_round_prepare(self,i,p,m)
            if local.pop('clear_shield',False):
                t.front.shield=0
            if any(not team.front.hp for team in self.battle.teams):
                break
        if any(not team.front.hp for team in self.battle.teams):
            events=self._settle_prepare_ko()
        else:
            events=super()._advance(commands)
        for i,t in enumerate(self.battle.teams):
            old=self.before[i]
            seen=set()
            for q in self.spec[i]:
                if q.name in seen:continue
                seen.add(q.name)
                plugin=pets.get_plugin(q.name)
                if plugin is not None:plugin.on_round_end_team(self,i,old)
            if t.active!=old:
                self.enter(i,old,self.turn+1)
            t.front.immune_down=False
        if self.outcome is None:
            from turn_core import elimination
            self.outcome=elimination(self.battle.teams)
        return events

    def _settle_prepare_ko(self):
        from turn_core import elimination
        from lifecycle import Entry
        b=self.battle
        self.turn+=1
        for i,t in enumerate(b.teams):
            t.entry=Entry()
            t.free_switch=False
            b.confined[i]=max(0,b.confined[i]-1)
        events=[]
        def emit(event,side=None,**kw):
            events.append(dict(event=event,side=side,hp=[t.front.hp for t in b.teams],**kw))
        dead=[i for i,t in enumerate(b.teams) if not t.front.hp]
        emit('准备阶段阵亡',sides=dead)
        done=set()
        while True:
            side=next((i for i,t in enumerate(b.teams) if not t.front.hp and i not in done),None)
            if side is None:break
            done.add(side)
            self.action_hook(side,'亡语',emit)
        for side in (i for i,t in enumerate(b.teams) if not t.front.hp):
            b.on_ko(side)
        for t in b.teams:t.tick_guard()
        self.outcome=elimination(b.teams)
        if self.outcome is None:
            for i,t in enumerate(b.teams):
                if not t.front.hp and self.auto_replace:
                    slot=b.switch(i,t.bench()[0],rng=self.rng,engine=self)
                    events.append(dict(event='自动补位',side=i,slot=slot))
            if self.turn>=self.limit:
                self.outcome='limit'
        for i in (0,1):
            timed='restriction' in self.info(1-i)[1].get('local',{}).get('durations',{})
            if all(not team.front.hp for team in b.teams):continue
            if not timed and i not in getattr(self,'fresh_restrictions',()):
                b.tick_restriction(i)
        if self.outcome is not None:
            events.append(dict(event='对战结束',outcome=self.outcome))
        return events

    def _switched(self,i,old):
        self.enter(i,old,self.turn)
        self.before[i]=self.battle.teams[i].active
        self.selected[i]=None

    def final_priority(self,i,skill):
        value=fx.priority(self.battle.teams[i].front,skill,self._priority(i,skill))
        if '束缚' in self.battle.teams[i].front.ticks and not pets.is_ignore_bind_skill(skill.sid):value=(value+1)//2
        value=min(15,value+int(self.order_board().local(i)=='迷雾' and skill.element=='幽灵'))
        foe_pet=self.info(1-i)[0]
        foe_pl=pets.get_plugin(foe_pet.name)
        if foe_pl is not None:value=foe_pl.foe_priority_adjust(self,1-i,i,skill,value)
        return max(1,min(15,value))

    def _priority(self,i,skill):
        p,m=self.info(i)
        plugin=pets.get_plugin(p.name)
        bonus=plugin.priority_bonus(self,i,p,m,skill) if plugin is not None else 0
        if m.get('local',{}).get('guaci_prio_turn')==self.turn:
            bonus+=2
        bonus+=m.get('local',{}).get('entry_first_prio',0)
        if m.get('local',{}).get('lianyu_prio_minus'):
            bonus-=1
        if m.get('local',{}).get('hexuan_prio_turn')==self.turn:
            bonus-=1
        return max(1,min(15,skill.priority+bonus))

    def _round_options(self,effects):
        follow=[[],[]]
        for i in (0,1):
            p,m=self.info(i)
            self.before[i]=self.battle.teams[i].active
            for k in pending_slots(m['local'],self.selected[i]):
                follow[i].append(k+1)
                for phase in ('效果','改向效果'):
                    def run(world,i=i,s=p.skills[k],redirect=phase=='改向效果'):
                        return self.resolve(world,i,s,True,redirect)
                    effects[i,k+1,phase]=run
        def order(first,ps):
            self.first=first
            for i in (0,1):
                if self.selected[i] is not None:
                    fx.priority(ps[i],self.info(i)[0].skills[self.selected[i]],1,consume=True)
                ps[i].expire_modifiers(ordering=True)
                fx.tick(ps[i],True)
                pet,m=self.info(i)
                plugin=pets.get_plugin(pet.name)
                if plugin is not None:plugin.on_order(self,i,first,ps[i],pet,m)
        return dict(engine=self,on_order=order,current_fields=lambda:self.fields,followups=follow)

    def _cast(self,b,i,s,redirect):
        return self.resolve(b,i,s,False,redirect)

    def change_pp(self,i,n,*,slots=None,exclude=None,own=False,member=None,potion=False,allow_protected=False,exclude_ids=(),basis=None,ignore_half=False):
        k=self.before[i] if member is None else member
        values=self.pp[i][k]
        t=self.battle.teams[i]
        p=t.members[k]
        half=n>0 and not potion and not ignore_half and k==t.active and self.board.local(i)=='风林火山' and p.hp*10<p.maximum*(4 if '神火' in p.types else 5)
        if not half and n > 0 and not potion and not ignore_half and k == t.active and hasattr(self, 'spec'):
            _fp, _fm = self.info(1 - i)
            _fpl = pets.get_plugin(_fp.name)
            if _fpl is not None and _fpl.foe_pp_restore_half(self, i, 1 - i, _fp, _fm):
                half = True
        if potion and p.defence.get('no_potion'):return {}
        changes={}
        for x,skill in enumerate(self.spec[i][k].skills):
            if skill.sid in exclude_ids or x==exclude or slots is not None and x not in slots:continue
            temporary=any(rule.get('all_slots') or rule.get('slot',0)==x for rule in fx.active(p,'免删'))
            is_prot=pp_core.protected_slot(skill.sid,x,p.defence)
            if n>0 and not potion and not allow_protected and not is_prot and not temporary and x in self.memory[i][k].get('local',{}).get('no_restore_slots',()):
                owner_side=self.memory[i][k].get('local',{}).get('no_restore_owner')
                if owner_side is not None:
                    owner_pl=pets.get_plugin(self.info(owner_side)[0].name)
                    if owner_pl is not None:
                        owner_pl.on_no_restore_attempt(self,i,k,x,owner_side)
                continue
            exception=allow_protected or n>0 and (own and pets.is_own_restore_exception(skill.sid) or potion and x in p.defence.get('potion_allow',[]))
            amount=n
            if basis is not None:
                amount=pp_core.percent(values[x],skill.pp,abs(n),basis)*(-1 if n<0 else 1)
            changes[x]=pp_core.adjust(values[x],skill.pp,amount,protected=pp_core.protected_slot(skill.sid,x,p.defence),
                                      temporary=temporary,exception=exception,half=half)
        pp_core.apply_group(self.pp_book,i,k,values,changes,'药剂' if potion else '回复' if n>0 else '删除')
        if k==t.active:fx.check_shape(self,i)
        return changes

    def resolve(self,b,i,s,follow,redirect=False):
        target=b.teams[1-i].front
        j=recipient(i,later=i!=self.first,reflect=bool(target.defence.get('reflect') or self.info(1-i)[1]['local'].get('bounce',-1)>=self.turn),
                    confused=redirect and s.targets_enemy and s.target!='全场',pierce=s.pierce)
        from copy import deepcopy
        prev=deepcopy(self.pp)
        stages=[dict(t.front.stages) for t in b.teams]
        previous_loss=self.hurt[:]
        k=next(k for k,z in enumerate(self.spec[i][b.teams[i].active].skills) if z.sid==s.sid)
        cast=Cast(self,b,i,self.info(i)[0].skills[k],follow,j)
        alive=bool(cast.v.hp)
        out=cast.run()
        if getattr(cast,'was_hit',False):notify(cast,'受击结算')
        if alive and i!=j and not cast.v.hp and cast.u.hp:
            self.action_hook(i,'击败',lambda event,owner,**kw:out['events'].append(dict(event=event,side=owner,**kw)))
        if not follow:fx.check_shape(self,i,k)
        for side in (0,1):
            if self.hurt[side]>previous_loss[side] and b.teams[side].front.hp:
                self.action_hook(side,'行动受伤后',lambda event,owner,**kw:out['events'].append(dict(event=event,side=owner,**kw)))
        for side,t in enumerate(b.teams):
            for k,row in enumerate(self.pp[side]):
                if prev[side][k]!=row:out['events'].append(dict(event='PP变化',side=side,member=k,old=prev[side][k],new=row[:]))
            if stages[side]!=t.front.stages:out['events'].append(dict(event='强化变化',side=side,old=stages[side],new=dict(t.front.stages)))
        for _cs in (0,1):
            _cloc=self.info(_cs)[1].get('local',{})
            if _cloc.get('corrupt_heal_turn')==self.turn and self.first==_cs and b.teams[_cs].front.hp>0 and b.teams[1-_cs].front.hp>0:
                _cfront=b.teams[_cs].front
                _ffront=b.teams[1-_cs].front
                for _sk,_sv in list(_cfront.stages.items()):
                    if _sv<0 and _sv<stages[_cs].get(_sk,0):
                        _cfront.change(_sk,-_sv,force=True)
                        _ffront.change(_sk,_sv,force=False)
        if any(stages[s]!=b.teams[s].front.stages for s in (0,1)):
            for s in (0,1):
                if b.teams[s].front.hp>0:
                    _p,_m=self.info(s)
                    _pl=pets.get_plugin(_p.name)
                    if _pl is not None:
                        _pl.on_stages_changed(self,s,_p,_m,stages[s],dict(b.teams[s].front.stages),stages[1-s],dict(b.teams[1-s].front.stages))
        return out


class Cast:
    """一次主动出招或追击。顺序为命中、前置、威力、后置、血脉。"""
    def __init__(self,g,b,i,s,follow,j):
        self.g,self.b,self.i,self.j,self.s,self.follow=g,b,i,j,s,follow
        self.a,self.d=b.teams[i],b.teams[j]
        self.u,self.v=self.a.front,self.d.front
        self.p,self.m=g.info(i)
        self.q,self.n=g.info(j)
        self.l,self.r=self.m['local'],self.n['local']
        self.turn=g.turn
        self.k=next(k for k,z in enumerate(self.p.skills) if z.sid==s.sid)
        self.first=g.first==i
        self.own=g.pp[i][self.a.active]
        self.enemy=g.pp[j][self.d.active]
        self.out=dict(silent=s.silent,skill=s.name,id=s.sid,pet=self.p.name,target=j if s.targets_enemy else i,redirected=j==i,
                      talent=self.p.talent,follow=follow,events=[])
        self.power=s.power
        self.scale=100
        self.hit_targets=[]
        self.output=0
        self.power_landed=0
        self.power_loss=0
        self.energy=self.l.get('energy',0)
        self.fire=self.m.get('fire',0)
        self.near=[x for x in self.a.bench() if abs(x-self.a.active)==1]
        self.dragon=sum('龙' in x.types for x in g.spec[i])
        self.plugin=pets.get_plugin(self.p.name)
        self.foe_plugin=pets.get_plugin(self.q.name)
        self.colored=self.m.setdefault('colors',[]) if self.p.name==INK else []
        self.last=self.r.get('last')
        defaults=self.plugin.default_skills if self.plugin is not None else ()
        self.original=[next((k for k,skill in enumerate(self.p.skills) if skill.sid==sid),idx) for idx,sid in enumerate(defaults)]
        self.key=s.sid
        self.routed=j==i

    def log(self,kind,**kw):
        self.out['events'].append(dict(event=kind,**kw))

    def heal(self,n):
        if self.plugin is not None:n=self.plugin.on_heal_scale(self,n)
        gain=self.g.heal(self.i,n)
        self.log('回复',amount=gain,display=[] if self.s.hide_numbers or self.s.silent else delta_display(gain))
        return gain

    def restore(self,n,**kw):
        self.g.change_pp(self.i,n,**kw)

    def delete(self,n,slots=None):
        self.g.change_pp(self.j,-n,slots=slots)

    def field(self,name,rounds,weather=False):
        g=self.g
        ok=cast_ground(g,self.i,name,rounds,self.first,self.i if self.routed else None)
        actual=g.board.sides[self.i].left if ok else 0
        self.log('场地',name=name,rounds=actual,base_rounds=rounds,
                 result=(name if actual else '时长归零') if ok else name+'召唤失败')
        return ok and actual>0

    def consume(self,amount):
        total=0
        for k in self.near:
            p=self.a.members[k]
            actual=p.lose(min(max(0,p.hp-1),amount))
            total+=actual
            if actual and self.p.awake and p.hp*2<=p.maximum:
                p.change('速度',-1)
                self.g.memory[self.i][k]['shadow']=True
        self.log('相邻消耗',amount=total)
        return total

    def immune(self,status):
        return self.g.immune(self.j,status)

    def status(self,k):
        res=self.g.apply_status(self.j,k,source=self.i)
        self.log(k,result=res)
        return res

    def splash(self,n,*,lethal=False,targets=None,is_splash=None):
        if n<=0:return
        real_splash=(targets is None) if is_splash is None else bool(is_splash)
        if not real_splash:
            res=self.d.bench_damage(n,lethal=lethal,targets=targets)
            self.log('定向场下伤害',**res)
            return
        if self.foe_plugin is not None and self.foe_plugin.on_splash_intercept(self,n):
            pass
        else:
            res=self.d.bench_damage(n,lethal=lethal,targets=targets,reduction=self.v.defence.get('splash_reduction',0))
            self.log('波及',**res)
            for slot,loss in res.get('losses',{}).items():
                if slot<len(self.g.spec[self.j]):
                    pl=pets.get_plugin(self.g.spec[self.j][slot].name)
                    if pl is not None:
                        pl.on_bench_splash(self.g,self.j,slot,self.g.spec[self.j][slot],self.g.memory[self.j][slot],loss)

        notify(self,'受到波及')

    def strike(self,n,power=False,*,environment=False,skill_element=None,bypass=None,skip_weak=False):
        if not n and not (power and (self.s.hidden or self.s.extra)):return
        if not self.v.hp and not self.v.reversal_ko:return
        def fixed(value):
            return value
        extra=self.s.extra if power else 0
        hidden=power and self.s.hidden
        if hidden and not extra:
            result=dict(output=0,hp_loss=0,hidden=True,display=[])
        else:
            amount=extra if hidden else n
            use_bypass=(self.s.bypass if bypass is None else bypass) and not environment
            result=segment(self.g,self.j,amount,source=None if environment else self.i,power=power and not hidden,
                           extra=0 if hidden else extra,bypass=use_bypass,
                           mercy=power and not hidden and self.s.shield_mercy,
                           parts=self.s.parts if power and not hidden else 1,
                           skill_element='' if (environment or skill_element=='无') else (skill_element or self.s.element),
                           enemy_skill=(not environment and self.i!=self.j),
                           skip_weak=skip_weak,
                           effective=bool(power and self.out.get('effective')),
                           critical=bool(power and getattr(self,'out',{}).get('critical')),
                           follow=getattr(self,'follow',False))
            if hidden:result['hidden']=True
        if 'substitute' in result:
            if isinstance(result['substitute'],int):self.log('厄影替死',slot=result['substitute'])
            else:self.log('假死复活',name=result['substitute'])
        if result.get('output'):
            self.g.recover(not environment and self.i!=self.j,self.j)
            # 复活或其回调可改变精力，不能覆盖本段实际扣血。
            result['hp_after_recovery']=self.v.hp
        if not environment and (self.s.hide_numbers or self.s.silent):result['display']=[]
        self.log('场地固伤' if environment else '威力' if power else '固伤',raw=n,**result)
        if not environment and result.get('fixed_output'):
            self.fixed_loss=getattr(self,'fixed_loss',0)+result['fixed_loss']
        if power:
            self.power_loss=getattr(self,'power_loss',0)+result.get('power_loss',0)
            landed=0 if result.get('hidden') else result.get('limited',result.get('hp_loss',0))
            self.power_landed=getattr(self,'power_landed',0)+landed
        if power:field_core.power_event(self,result)
        notify_damage(self,result,power,False)
        if not environment and self.i!=self.j and self.plugin is not None:
            self.plugin.on_strike_post(self,result,power)
        if power and self.foe_plugin is not None:
            self.foe_plugin.on_power_hit_reflect(self,n,result)
        if power and self.i!=self.j and result.get('power_output',0)>0:
            if self.l.get('qingdian_state') and self.out.get('effective'):
                sh_add=result['power_output']*30//100
                if sh_add>0 and self.u.shield<350:
                    self.u.shield=min(350,self.u.shield+sh_add)
            if not self.follow and self.r.get('canyan_burn',-1)>=self.turn and self.r.get('canyan_burn_trig_turn')!=self.turn:
                self.r['canyan_burn_trig_turn']=self.turn
                res_b=self.g.apply_status(self.i,'烧伤',source=self.j)
                self.log('残焰幻影烧伤',result=res_b)
                if res_b=='免疫':
                    self.g.change_pp(self.i,-1)
                    self.g.change_pp(self.j,1)
        if power and self.i!=self.j and result.get('power_output',0)>0 and self.r.get('dragon_scale_armor',-1)>=self.turn:
            if self.u.hp>0:
                loss=segment(self.g,self.i,result['power_output'],source=self.j,skill_element='龙',enemy_skill=False)
                self.log('龙鳞反伤',**loss)
                indirect_reactions(self.g,self.i,loss,lambda event,side,**kw:self.log(event,side=side,**kw))
        if power and not self.follow and self.i!=self.j and not self.s.magic and result.get('power_output',0)>0 and self.r.get('stone_skin_turn')==self.turn:
            self.r.pop('stone_skin_turn',None)
            if self.u.hp>0:
                ref=result['power_output']*65//100
                if ref>0:
                    loss=segment(self.g,self.i,ref,source=self.j,enemy_skill=False)
                    self.log('护体石肤反伤',**loss)

    def _roll_critical(self):
        u,v,p,q=self.u,self.v,self.p,self.q
        rules=self.g.rules
        rate=rules['crit']
        suppress=any(pl is not None and pl.suppress_gear_stats(self) for pl in (self.plugin,self.foe_plugin))
        atk_gear_crit=0 if suppress and '武' not in u.types else p.gear_crit
        def_gear_anti=0 if (suppress and '武' not in v.types) or self.l.get('ignore_foe_anti_crit') else q.gear_anti_crit
        _nc=getattr(self.g,'team_no_crit',[None,None])[self.j]
        _team_no_crit=bool(_nc and (_nc.get('perm') or _nc.get('until',-1)>=self.turn))
        chance,crit=critical(rate,u.critical,self.g.rng,
                             attack=atk_gear_crit,resistance=def_gear_anti,
                             step=rules['crit_step'],grades=rules['crit_grades'],
                             force=self.s.force_crit or bool(self.out.get('force_crit')) or u.defence.get('force_crit') or u.rates('必暴'),
                             immune=v.defence.get('no_crit') or v.rates('免疫概率暴击') or _team_no_crit or (self.plugin is not None and self.plugin.no_random_crit(self)) or (self.foe_plugin is not None and self.foe_plugin.defend_no_random_crit(self)))
        hook=getattr(self.g,'decision_hook',None)
        if hook is not None:
            crit=hook.critical(self,chance,crit)
        if not self.follow and hasattr(self.g,'trial_crit'):
            crit=self.g.trial_crit.pop((self.i,self.s.sid),crit)
        self.out.update(base_crit=rate,gear_crit=atk_gear_crit,gear_anti_crit=def_gear_anti,
                        net_crit=max(0,atk_gear_crit-def_gear_anti),crit_grade=u.critical)
        return chance,crit

    def _attack_inputs(self,real):
        u,v,p,q=self.u,self.v,self.p,self.q
        params=dict(self.plugin.on_attack_params(self) if self.plugin is not None else {})
        foe_params=self.foe_plugin.on_defend_params(self) if self.foe_plugin is not None else {}
        if real:
            # 采撷保留技能实际威力，但不沿用受击物魔切换、虚拟等级或临时克制。
            from affinity import calculate
            atk,df=('魔攻','魔防') if self.s.magic else ('攻击','防御')
            levels=dict(atk_stage_override=u.stages.get(atk,0),def_stage_override=v.stages.get(df,0))
            stats=damage_core.inputs(self.s,p,q,u,v,**levels)
            return self.s,self.s.magic,levels,stats,calculate(self.s.element,q.types)
        override=params.get('override')
        eff_skill=self.s
        if params.get('skill_element'):
            from dataclasses import replace as _dc_replace
            eff_skill=_dc_replace(self.s,element=params['skill_element'])
        if foe_params.get('skill_element'):
            from dataclasses import replace as _dc_replace
            eff_skill=_dc_replace(eff_skill,element=foe_params['skill_element'])
        if not self.s.fixed_formula:
            if getattr(self,'_invade_mech',None) is None:
                self._invade_mech=bool(self.l.pop('invade_mech_next',False))
            if self._invade_mech:
                from dataclasses import replace as _dc_replace
                eff_skill=_dc_replace(eff_skill,element='机械')
            if self.l.get('hanbing_to_ice',{}).pop(str(self.k),False):
                from dataclasses import replace as _dc_replace
                eff_skill=_dc_replace(eff_skill,element='冰')
        eff_magic=self.s.magic
        if params.get('force_magic') is not None:
            eff_magic=params['force_magic']
        if foe_params.get('force_magic') is not None:
            eff_magic=foe_params['force_magic']
        if self.l.get('qudu_phys_slots',{}).get(str(self.k),-1)>=self.turn:
            eff_magic=False
        f=self.g.common_field()
        _shuiwu_tmp=False
        _def_types=foe_params.get('def_types') or params.get('foe_def_types')
        if _def_types:
            v.modify('shuiwu_tmp','修改属性宠物','全部',_def_types[0],1)
            _shuiwu_tmp=True
        try:
            _force_eff=bool(self.out.get('special_force') or params.get('force_effective') or foe_params.get('force_effective'))
            _allow_god=bool(params.get('allow_god_effective') or foe_params.get('allow_god_effective'))
            _deny_eff=bool(foe_params.get('deny_effective') or params.get('deny_effective'))
            _force_res=bool(params.get('force_resist') or foe_params.get('force_resist') or (self.l.get('guhuo') and not _force_eff))
            result=fx.skill_affinity(u,v,eff_skill,f,force=_force_eff,commit=True,
                                     force_neutral=bool(foe_params.get('neutral_attack') or params.get('neutral_attack')),
                                     allow_god_effective=_allow_god,
                                     force_deny_effective=_deny_eff,
                                     force_cancel_resist=bool(params.get('cancel_resist')),
                                     force_resist=_force_res,
                                     step_up=int(params.get('step_up',0)))
        finally:
            if _shuiwu_tmp:
                v.modifiers.pop('shuiwu_tmp',None)
        mult=result.multiplier
        import affinity as _aff_mod
        atk_ign_pos=bool(foe_params.get('atk_ignore_positive')) or (
            bool(foe_params.get('atk_ignore_positive_non_god_eff')) and mult>1 and result.element not in _aff_mod.GODS
        )
        stats=damage_core.inputs(eff_skill,p,q,u,v,override=override,
            guard=50*(self.r.get('guard',-1)>=self.turn)+int(foe_params.get('def_flat',0)),
            ignore_positive=bool(params.get('ignore_positive')),
            atk_ignore_positive=atk_ign_pos,
            atk_ignore_negative=bool(params.get('atk_ignore_negative')),
            def_ignore_negative=bool(foe_params.get('def_ignore_negative')),
            def_max_stage=params.get('def_max_stage'),
            atk_stage_override=params.get('atk_stage_override') if params.get('atk_stage_override') is not None else foe_params.get('atk_stage_override'),
            def_pct=foe_params.get('def_pct',100)*params.get('foe_def_pct',100)//100,
            use_magic=eff_magic,
            atk_flat=int(params.get('atk_flat',0)),
            atk_ignore_positive_high=bool(foe_params.get('atk_ignore_positive_high')),
            def_stage_override=params.get('def_stage_override') if params.get('def_stage_override') is not None else foe_params.get('def_stage_override'),
            atk_stat=params.get('atk_stat'),
            def_stat=params.get('def_stat'))
        return eff_skill,eff_magic,params,stats,result

    def attack(self,hit_power=None):
        u,v,p,q=self.u,self.v,self.p,self.q
        power=self.power if hit_power is None else hit_power
        p2f=None if self.s.fixed_formula else next((pl for pl in (self.plugin,self.foe_plugin)
            if pl is not None and pl.is_power_to_fixed(self)),None)
        eff_skill,eff_magic,params,stats,result=self._attack_inputs(p2f is not None and p2f.converted_real_stats)
        override=params.get('override')
        mult=result.multiplier
        f=self.g.common_field()
        self.out.update(relation_element=result.element,relation_types=list(result.types),
                        relation=str(mult),effective=mult>1,affinity=result.report())
        if self.plugin is not None:self.plugin.on_attack_scale(self)
        if self.foe_plugin is not None:self.foe_plugin.on_defend_scale(self)
        _dz=self.r.get('foe_dianzi')
        if _dz and (_dz.get('perm') or _dz.get('until',-1)>=self.turn) and (set(self.p.types)&{'电','机械'}):
            self.scale=self.scale*125//100
        _audit=getattr(self.g,'record_team_scale',None)
        if _audit:
            _start_scale=self.scale
            _start_log=len(self.g.modifiers_log)
        for _k,_m in enumerate(self.g.memory[self.i]):
            _pet_obj=self.g.spec[self.i][_k] if hasattr(self.g,'spec') and _k<len(self.g.spec[self.i]) else None
            if _pet_obj is None:continue
            _pl=pets.get_plugin(_pet_obj.name)
            if _pl is not None:
                _sc=_pl.on_team_attack_scale(self.g,self.i,_k,_m,u,v,eff_skill)
                if _sc!=100:
                    _sc=self.g.team_modifier('攻击',self.i,_k,self.i,_sc)
                    self.scale=self.scale*_sc//100
        for _k,_m in enumerate(self.g.memory[self.j]):
            _pet_obj=self.g.spec[self.j][_k] if hasattr(self.g,'spec') and _k<len(self.g.spec[self.j]) else None
            if _pet_obj is None:continue
            _pl=pets.get_plugin(_pet_obj.name)
            if _pl is not None:
                _sc=_pl.on_team_defend_scale(self.g,self.j,_k,_m,u,v,eff_skill)
                if _sc!=100:
                    _sc=self.g.team_modifier('防御',self.j,_k,self.j,_sc)
                    self.scale=self.scale*_sc//100
        if _audit:
            _audit(self.i,eff_skill,_start_scale,self.scale,_start_log)
        _rd=self.l.get('ruomu_down',{}).get(str(self.k))
        if _rd and _rd[1]>=self.turn:
            self.scale=max(0,self.scale*(100-_rd[0])//100)
        _yw=self.l.get('yinxin_weak')
        if _yw and (_yw.get('perm') or _yw.get('until',-1)>=self.turn):
            self.scale=max(0,self.scale*(100-_yw['pct'])//100)
        _zw=self.l.get('zherui_weak')
        if _zw and _zw[1]>=self.turn:
            self.scale=max(0,self.scale*(100-_zw[0])//100)
        _yw2=self.l.get('yiyue_weak')
        if _yw2 and _yw2[1]>=self.turn and (self.j,self.d.active)!=(_yw2[2],_yw2[3]):
            self.scale=max(0,self.scale*(100-_yw2[0])//100)
        _pw=self.l.get('power_weak')
        if _pw and (_pw.get('perm') or _pw.get('until',-1)>=self.turn):
            self.scale=max(0,self.scale*(100-_pw['pct'])//100)
        if self.l.get('yunling_up_until',-1)>=self.turn:
            self.scale=self.scale*130//100
        _pv=self.r.get('power_vuln_pct',0)
        if _pv:
            self.scale=self.scale*(100+_pv)//100
        _epv=self.n.get('elem_power_vuln',{}).get(eff_skill.element,0)+self.r.get('elem_power_vuln',{}).get(eff_skill.element,0)
        if _epv:
            self.scale=self.scale*(100+_epv)//100
        roll=self.s.fixed_roll if self.s.fixed_formula else self.g.rng.randint(80,100)
        if self.s.fixed_formula:
            trace=damage_core.formula(self.s,p.level,power,stats,mult,roll)
            self.out['calculation']=trace
            n=trace['result']
            self.out.update(roll=roll,base_power=power,formula_fixed=n,output=0,critical=False,
                            relation='1',effective=False)
            self.strike(n*self.scale//100+self.s.extra)
            return
        if p2f:
            trace=damage_core.formula(self.s,p.level,power,stats,mult,roll,False,100)
            atk,df=('魔攻','魔防') if eff_magic else ('攻击','防御')
            trace['stages']=dict(attack=params['atk_stage_override'] if params.get('atk_stage_override') is not None else u.combat_stage(atk),defense=params['def_stage_override'] if params.get('def_stage_override') is not None else v.combat_stage(df),
                                 ignore_positive=bool(params.get('ignore_positive')),override_attack=override is not None)
            self.out['calculation']=trace
            raw=trace['result']
            out_dmg=raw*self.scale//100
            self.output=out_dmg
            # 采撷保留暴击标记，转化后的固伤仍按无暴击倍率结算。
            chance,crit=self._roll_critical() if p2f.converted_crit_flag else (0,False)
            self.out.update(roll=roll,base_power=power,output=out_dmg,critical=crit,crit_rate=chance,crit_factor=100,theory=raw,power_to_fixed=True)
            self.strike(out_dmg,False,skip_weak=True)
            return
        chance,crit=self._roll_critical()
        crit_delta=0
        if self.plugin is not None:
            crit_delta+=self.plugin.crit_factor_delta(self,self.i)
        if self.j!=self.i and self.foe_plugin is not None:
            crit_delta+=self.foe_plugin.crit_factor_delta(self,self.j)
        factor=max(0,200+fx.crit_bonus(u,v,q)+self.g.rules['crit_bonus']+p.crit_bonus-v.defence.get('crit_reduce',0)+crit_delta)
        if self.m.get('crit_damage_mult'):
            factor=factor*self.m['crit_damage_mult']//100
        if self.foe_plugin is not None:
            dm=self.foe_plugin.defend_crit_mult(self)
            if dm!=100:
                factor=factor*dm//100
        trace=damage_core.formula(self.s,p.level,power,stats,mult,roll,crit,factor)
        atk,df=(params.get('atk_stat') or ('魔攻' if eff_magic else '攻击')),(params.get('def_stat') or ('魔防' if eff_magic else '防御'))
        trace['stages']=dict(attack=params['atk_stage_override'] if params.get('atk_stage_override') is not None else u.combat_stage(atk),defense=v.combat_stage(df),
                             ignore_positive=bool(params.get('ignore_positive')),
                             override_attack=override is not None)
        self.out['calculation']=trace
        raw=trace['result']
        self.out.update(critical=crit,crit_rate=chance,crit_factor=factor,theory=raw)

        if self.s.hidden:
            self.out.update(roll=roll,base_power=power,output=0)
            self.strike(0,True)
            return
        if self.l.get('zero_next_power'):
            zp=self.l.pop('zero_next_power')
            self.output=0
            self.out.update(roll=roll,base_power=power,output=0,power_zeroed=True)
            if zp.get('record_turn')==self.turn:
                from affinity import calculate as calc_aff
                rec_mult=calc_aff(zp['element'],self.u.types).multiplier
                self.g.memory[zp['side']][zp['slot']][zp['store_key']]={'power':self.s.power,'mult':str(rec_mult)}
                self.log('记录威力',power=self.s.power,relation=str(rec_mult))
            return
        if self.l.pop('weaken',False):
            self.l['debt']=raw*30//100
            self.scale=self.scale*70//100
        else:self.strike(self.l.pop('debt',0))
        trace.update(damage_core.power_output(raw,self.scale,f,eff_skill.element,u,v,
                     physical=not eff_magic,effective=mult>1,first=self.first,
                     no_power=bool(self.r.get('no_power',-1)>=self.turn)))
        self.output=trace['output']
        if self.output>0 and self.foe_plugin is not None and self.foe_plugin.on_power_immune_intercept(self,self.output):
            self.output=0
            self.out.update(roll=roll,base_power=power,output=0,power_immune=True)
            return
        _ocap=params.get('power_output_cap')
        if _ocap is not None and self.output>_ocap:
            self.out['power_cap_reduced']=self.output-_ocap
            self.output=_ocap
        if params.get('power_flat_bonus',0)>0 and self.output>0:
            self.output+=int(params['power_flat_bonus'])
        self.out.update(roll=roll,base_power=power,output=self.output)
        if self.i!=self.j and self.m.get('nizhuan',0)>=8 and self.output>0:
            segment(self.g,self.i,self.output,source=self.i,power=True,skill_element=eff_skill.element,enemy_skill=False)
            self.output=0
            return
        segs=max(1,int(params.get('split_segments',1)))
        if segs>1 and self.output>0:
            each,rem=divmod(self.output,segs)
            for idx in range(segs):
                if not self.v.hp and not self.v.reversal_ko:
                    break
                self.strike(each+(1 if idx<rem else 0),True,skill_element=eff_skill.element)
        else:
            self.strike(self.output,True,skill_element=eff_skill.element)

    def power_hit(self,base_power=None):
        start_power=self.power if base_power is None else base_power
        resolved=False
        hit_power=start_power
        try:
            if not self.s.fixed_formula:
                run_effects(self,'威力计算前',own_passives=True)
                if self.u.hp and self.v.hp:run_effects(self,'威力计算前')
                if self.u.hp and self.v.hp:notify(self,'威力受击前')
                plan=damage_core.actual_power(start_power,self.u,lambda key:self.b.stacks(self.i,key),follow=self.follow)
                self.out['power_plan']=dict(plan,listed=self.s.power)
                hit_power=plan['result']
            if hit_power and self.u.hp and self.v.hp:
                if self.m.pop('xikeli_power_20',False):
                    hit_power+=20
                if self.plugin is not None:
                    hit_power=self.plugin.on_attack_power(self,hit_power)
                if self.foe_plugin is not None:
                    hit_power=self.foe_plugin.on_defend_power(self,hit_power)
                self.power=hit_power
                self.attack(hit_power)
                resolved=True
        finally:
            for member,key,buff in self.hit_targets:
                if member.buffs.get(key) is buff:del member.buffs[key]
            self.hit_targets.clear()
        if resolved and not self.s.fixed_formula and self.u.hp:
            run_effects(self,'威力结算后')
            run_effects(self,'威力结算后',own_passives=True)
        if not resolved:return None
        return {k:self.out[k] for k in ('roll','base_power','output','critical','calculation','power_plan') if k in self.out}

    def check(self):
        sid=self.key
        first_hit=self.l.get('first_hit',{}).get(str(self.k),False)
        certain=combo_sure(self.s.combo,self.follow,first_hit) or self.s.sure
        certain=pets.check_registered_skill_certain(self,sid,certain)
        if self.plugin is not None:certain=self.plugin.on_check_certain(self,certain)
        force_invalid=pets.check_registered_skill_force_miss(self,sid)
        blocked=consume_blind(self.m,self.k)
        if self.m.get('blind_turns',{}).get(str(self.k),-1)>=self.turn:
            blocked=max(blocked,1)
        if self.s.category=='变化':
            bs=self.m.get('blind_self_slots',{})
            if bs.get(str(self.k),0)>0:
                bs[str(self.k)]-=1
        dodge='必闪' if self.r.get('dodge',-1)>=self.turn else ''
        if not dodge and self.r.get('dodge_foe_slots',{}).get(str(self.k),-1)>=self.turn:
            dodge='必闪'
        if not dodge and self.foe_plugin is not None:
            dodge=self.foe_plugin.on_defend_dodge(self)
        if self.r.get('later',-1)>=self.turn and not self.first:dodge='闪避后手'
        f=self.g.common_field()
        base=self.s.base_accuracy
        if self.s.element=='电':base+=dict(暴晒=-5,阴雨=5).get(f,0)
        suppress=any(pl is not None and pl.suppress_gear_stats(self) for pl in (self.plugin,self.foe_plugin))
        hit_gear=0 if suppress and '武' not in self.u.types else self.p.hit
        dodge_gear=0 if suppress and '武' not in self.v.types else self.q.dodge
        foe_evade=0 if (self.plugin is not None and self.plugin.ignores_evasion(self)) else self.v.stages.get('闪避',0)
        acc=Accuracy(hit_gear,dodge_gear,self.u.stages.get('命中',0),
                     foe_evade,max(0,base),True)
        target=self.s.target or ('对方' if self.s.targets_enemy else '自身')
        if target=='对方' and blocked and self.s.blind_over_sure and not self.s.sure:certain=False
        if sid==614 and self.follow:certain=True
        if sid==1978 and not self.first and any({'毒','幽灵','恶魔'}&set(self.g.spec[self.i][idx].types) for idx in self.a.bench()):certain=True
        if target=='对方' and self.l.get('all_miss_until',-1)>=self.turn:
            certain=False
            blocked=max(blocked,1)
        ice_invalid=sid==614 and '冰' in self.v.types
        if not self.first and self.r.get('legacy_later',-1)>=self.turn and target=='对方':dodge='闪避后手'
        elemental=self.r.get('element_dodge',{}).get(self.s.element,-1)>=self.turn
        _,info=Move(1,1,blind=blocked).cast(sure=certain,target=target,
            accuracy=acc,dodge=dodge,later=not self.first,rng=self.g.rng,
            independent=self.s.independent,invalid=force_invalid or ice_invalid or self.s.element in self.v.defence.get('invalid',[]) or bool(set(self.s.invalid_types)&set(self.v.types)),
            elemental=elemental,miss_on_dodge=self.s.miss_on_dodge,
            perfect=f=='化境' and '武' in self.u.types,
            status_move=self.s.category=='变化')

        hook=getattr(self.g,'decision_hook',None)
        if hook is not None:
            hook.accuracy(self,info)
        self.out.update(check=info,declared_target=target,combo=self.s.combo)
        if info['evaded']:notify(self,'闪避成功')
        return info['hit']

    def run(self):
        prev_cast=getattr(self.g,'_active_cast',None)
        self.g._active_cast=self
        try:
            return self._run_impl()
        finally:
            self.g._active_cast=prev_cast

    def _run_impl(self):
        self.g._active_cast_seq=getattr(self.g,'_active_cast_seq',0)+1
        sid=self.key
        if not self.follow:
            self.l.pop('entry_first_prio',None)
            self.l.pop('lianyu_prio_minus',None)
            self.l.pop('entry_immune_1t',None)
            if self.m.get('bud'):self.l['dew']=min(3,self.l.get('dew',0)+1)
        fx.first_use(self)
        hit=self.check()
        settle_combo(self.l,self.k,self.s.repeats,self.s.combo,self.follow,hit)
        if self.out['check']['reason']=='无效':
            if pets.check_registered_skill_force_miss(self,sid):
                pets.run_registered_skill_miss(self,sid)
            elif sid==614 and self.follow:
                turns=self.l.get('bingtian_hits',0)+1
                if turns<6:
                    self.l['bingtian_hits']=turns
                    from phases import restart_follow
                    restart_follow(self.l,self.k,1)
                else:
                    self.l.pop('bingtian_hits',None)
            return self.out
        field_core.volcano_mark(self,hit)
        run_effects(self,'前置')
        if hit:
            self.l['effective_slot']=self.k
            reactions=[dict(x,_slot=self.k,_sid=sid,_index=index,_until=self.turn+x.get('duration',1001)-1)
                       for index,x in enumerate(self.s.effects) if x.get('when') in REACTIONS and x.get('when')!='首用']
            if reactions:
                prior=self.l.get('reactions',[])
                self.l['reactions']=[x for x in prior if x['_sid']!=sid and x['_until']>=self.turn]+reactions
        run_effects(self,'命中' if hit else '未命中')
        if not self.follow and self.plugin is not None:
            self.plugin.on_cast_before_script(self,hit)
        elif self.follow and self.plugin is not None and sid==2195:
            self.plugin.on_cast_before_script(self,hit)
        if not self.s.replace_script:
            if hit or '效果' in self.s.independent:
                if self.plugin is not None:self.plugin.on_skill(self,sid)
            else:
                if not self.follow and self.power:
                    self.l.pop('xuexian_next_nebula',False)
                if self.plugin is not None:self.plugin.on_cast_miss(self)
                pets.run_registered_skill_miss(self,sid)
        if (hit or '威力' in self.s.independent) and self.power and self.u.hp and self.v.hp:
            if not self.follow and self.l.pop('xuexian_next_nebula',False):
                if not self.field('星云',3,True):
                    self.restore(1,exclude=self.k)
            if not self.follow and self.plugin is not None:
                self.plugin.on_before_power_hit(self)
            count=max(1,self.s.hits)
            base_power=self.power
            hits=[]
            for _ in range(count):
                if not (self.u.hp and self.v.hp):break
                row=self.power_hit(base_power)
                if row is not None:hits.append(row)
            if count>1 and hits:self.out['hits']=hits
        if not self.s.replace_script and (hit or '效果' in self.s.independent):
            if self.plugin is not None:self.plugin.on_cast_after(self)
            pets.run_registered_skill_after(self,sid)
        run_effects(self,'后置')
        if not self.s.replace_script and self.plugin is not None:self.plugin.on_post_follow_clear(self)
        if not self.follow:
            if self.l.pop('yinli_king_first_pp',False):
                self.restore(1)
            if self.p.awake and self.plugin is not None:self.plugin.on_cast_passive(self)
            bonus=field_core.volcano_loss(self)
            if bonus:self.strike(bonus,environment=True)
            if not self.v.hp:
                for k,mem in enumerate(self.g.memory[self.i]):
                    ally_plugin=pets.get_plugin(self.g.spec[self.i][k].name)
                    if ally_plugin is not None:ally_plugin.on_cast_ko_ally(self,k,mem)
            for k,mem in enumerate(self.g.memory[self.i]):
                ally_plugin=pets.get_plugin(self.g.spec[self.i][k].name)
                if ally_plugin is not None:ally_plugin.on_ally_active_cast(self,k,mem)
            if self.first and self.m.get('qingfu',0)>0:
                self.m['qingfu']=min(4,self.m['qingfu']+1)
        if self.foe_plugin is not None:self.foe_plugin.on_cast_reaction(self,hit)
        if self.l.get('lost_mark') and self.u.hp>0 and self.g.battle.teams[1-self.i].front.hp>0:
            self.g.apply_status(1-self.i,'混乱',source=self.i)
        if not self.follow:
            if self.l.get('qianlu_status_del') and self.s.category=='变化':
                self.l.pop('qianlu_status_del',None)
                self.g.change_pp(self.i,-1,slots=[self.k])
            if self.l.get('nanyan_confuse_until',-1)>=self.turn:
                self.g.apply_status(1-self.i,'混乱',source=self.i)
            opp_side=1-self.i
            opp_pet,_=self.g.info(opp_side)
            opp_pl=pets.get_plugin(opp_pet.name)
            if opp_pl is not None:opp_pl.on_foe_active_cast(self,hit,opp_side)
        return self.out

    def dragon_reaction(self,hit):
        if hit and not self.first and self.s.targets_enemy and self.r.get('dragon_reset')==self.turn:
            reset(self.v)
            reset(self.u)

    def sustain(self,key,count):
        sustain(self.l,key,count,self.k,self.turn)

    def extend_sustain(self,key,count):
        if remaining_sustain(self.l,key,self.turn)<count:
            self.sustain(key,count)

    def protect(self,duration,percent):
        cleanse(self.u)
        self.heal(self.u.maximum*percent//100)
        self.extend_sustain('immune',duration)
