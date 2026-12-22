"""共享可配置效果。预览函数只读，消费次数和事件结算分开。"""
from dataclasses import replace
from mechanics import integer,boosted
from audit import STATS,KNOWN

ORDER=set('提升先手 降低先手 降低速度 必定先手 必定后手'.split())
DAMAGE=set('增伤 减伤 易伤 虚弱'.split())
ATTR=dict(zip(('攻击','防御','魔攻','魔防','速度'),('attack','defense','magic','resist','speed')))
BUFF=ORDER|DAMAGE|set('免疫负面 双免 失去属性 消除克制 消除抵抗 暴伤提升 暴伤降低 段减 锁血 威力提升 威力降低 免疫减疗 免删 能力提升 能力降低 强化技能'.split())
OPS=BUFF|set('净化负面 清除天气 清除环境 真实伤害 抬血 转换印记 自爆 反甲 奶PP 吸PP'.split())
EVENTS=('登场','队友登场','敌方登场','离场','队友离场','敌方离场','队友阵亡','敌方阵亡','击败','受击结算','首用')
FIELDS=set('stack_limit revert_pp base_gap direction cap_stage copy_stage add_stage group priority permanent category gap per_speed per_stage energy_slot per_pp member selector dest_slot into after_burst immediate patches watch_slot revert_after skill_slot redirect role accumulate'.split())
SELF=set('反弹 免驱 免疫负面 双免 提升先手 必定先手 暴伤提升 增伤 减伤 段减 锁血 威力提升 抬血 免疫减疗 免删 转换印记 自爆 奶PP 能力提升 强化技能 净化负面'.split())

BUFF.update(('威力倍率','伤害分摊'))
OPS.update(BUFF)
SELF.update(('威力倍率','伤害分摊'))
FIELDS.update(('active_only','per_stack','portion','distribution','recipient','bench_active'))

def validate(x):
    op=x['op']
    if {'per_stack','active_only'} & x.keys() and op!='威力倍率':raise ValueError('仅威力倍率支持层数和主动限制')
    if {'portion','distribution','recipient'} & x.keys() and op!='伤害分摊':raise ValueError('仅分摊支持转移参数')
    if op=='威力倍率':
        if x.get('category')=='固伤':raise ValueError('威力倍率不作用于固伤')
        integer(x.get('amount'),1,10000)
        integer(x.get('per_stack',0),0,10000)
        if type(x.get('active_only',False))!=bool:raise ValueError('主动限制须为布尔值')
        if 'key' in x or 'per_stack' in x:
            if not isinstance(x.get('key'),str) or not x['key']:raise ValueError('缺少印记名')
    if op=='伤害分摊':
        integer(x.get('amount'),1,100)
        integer(x.get('portion',100),0,100)
        if x.get('distribution','均分') not in ('均分','各自'):raise ValueError('分摊方式错误')
        if x.get('recipient','相邻') not in ('相邻','场下'):raise ValueError('分摊范围错误')
    for key in ('permanent','after_burst','immediate','redirect','accumulate','bench_active'):
        if key in x and type(x[key])!=bool:raise ValueError(key)
    for key in ('energy_slot','dest_slot','watch_slot','skill_slot'):
        if key in x:integer(x[key],0,3)
    if 'stack_limit' in x:
        if op not in ('标记','转换印记'):raise ValueError('层数上限仅用于印记')
        integer(x['stack_limit'],1,65535)
    if op=='转换印记':
        if x.get('key')==x.get('into'):raise ValueError('转换前后的印记须不同')
        if x.get('scope','个体') not in ('个体','队伍','同编号'):raise ValueError('印记归属错误')
        if x.get('exit','保留') not in ('保留','来源','目标','双方'):raise ValueError('退场策略错误')
    if 'revert_pp' in x:
        if op!='切换形态' or 'watch_slot' not in x or 'revert_after' not in x:raise ValueError('退形回 PP 需要监测格和退形次数')
        integer(x['revert_pp'],1,65535)
    if 'member' in x:integer(x['member'],0,5)
    if 'cap_stage' in x:integer(x['cap_stage'],0,6)
    if 'add_stage' in x:integer(x['add_stage'],-6,6)
    for key in ('priority','gap','per_speed','per_stage','per_pp','revert_after'):
        if key in x:integer(x[key],int(key in ('per_speed','revert_after')),65535)
    if x.get('direction','全部') not in ('全部','正向','负向'):raise ValueError('强化方向错误')
    if x.get('copy_stage','攻击') not in STATS:raise ValueError('读取等级错误')
    if op in ('能力提升','能力降低') and x.get('key') not in ATTR:raise ValueError('能力项错误')
    if x.get('category','全部') not in ('全部','威力','固伤','变化'):raise ValueError('类别错误')
    if x.get('selector','最近') not in ('本回合','上回合','最近'):raise ValueError('动态槽错误')
    if op=='转换印记' and not all(isinstance(x.get(k),str) and 0<len(x[k])<=32 for k in ('key','into')):raise ValueError('印记名称错误')
    if x.get('role','双方') not in ('攻方','受方','双方'):raise ValueError('作用端错误')
    if 'accumulate' in x and op!='暴伤提升':raise ValueError('仅暴伤提升支持累加')
    if 'energy_slot' in x and op not in ('固伤','真实伤害','回复','护盾','刷新盾','抬血','威力提升','威力降低','威力增幅','增伤','减伤','暴伤提升','暴伤降低'):
        raise ValueError('该操作不支持储能')
    if 'per_pp' in x and 'energy_slot' not in x:raise ValueError('请指定储能槽')
    if 'base_gap' in x:
        if op not in ('必定先手','必定后手') or 'gap' in x:raise ValueError('基础先手差必须单独用于强制顺序')
        integer(x['base_gap'],0,14)
    if op=='段减' and x.get('category','全部')!='全部':raise ValueError('公共段减只支持全部伤害')
    if 'category' in x:
        allowed=('全部','威力','变化') if op in ('提升先手','降低先手') else ('全部','威力','固伤')
        if x['category'] not in allowed:raise ValueError('类别与操作不匹配')
    if 'group' in x and not isinstance(x['group'],str):raise ValueError('互斥组名称错误')
    if op in OPS:integer(x.get('amount',1),1,65535)
    if 'patches' in x:
        if op not in ('切换形态','强化技能') or not isinstance(x['patches'],dict):raise ValueError('技能组错误')
        for k,patch in x['patches'].items():
            if k not in ('0','1','2','3') or not isinstance(patch,dict):raise ValueError('技能格错误')
            for key,n in patch.items():
                if key in ('sure','magic','force_crit','pierce','bypass','replace_script') and type(n)==bool:continue
                if key=='effects' and isinstance(n,list):
                    from configuration import validate_effects
                    validate_effects(n)
                    continue
                if key=='priority':integer(n,1,15)
                elif key in ('power','extra','base_accuracy'):integer(n,0,65535)
                else:raise ValueError('技能覆盖参数错误')
    if 'watch_slot' in x and x.get('key')!='狂暴':raise ValueError('监测耗尽只用于狂暴')

def attach(p,x,src):
    op=x['op']
    if op=='虚弱':
        # 新虚弱永久覆盖相交分量，不能在到期时恢复已被覆盖的旧效果。
        cat=x.get('category','全部')
        for key,old in list(p.buffs.items()):
            if old['op']!='虚弱':continue
            prior=old.get('category','全部')
            if cat=='全部' or cat==prior:del p.buffs[key]
            elif prior=='全部':old['category']='固伤' if cat=='威力' else '威力'
        src=str(src)+'/虚弱/'+cat
        group=''
    else:group=x.get('group','')
    if group:
        conflicts=[k for k,v in p.buffs.items() if v.get('group')==group]
        if any(p.buffs[k].get('priority',0)>x.get('priority',0) for k in conflicts):return False
        for k in conflicts:del p.buffs[k]
    if x.get('accumulate') and src in p.buffs:x=dict(x,amount=x.get('amount',1)+p.buffs[src].get('amount',1))
    p.buffs.pop(src,None)
    p.buffs[src]=dict(x,group=group,left=None if x.get('permanent') else x.get('duration',1))
    return True

def active(p,op,category=None):
    return [x for x in p.buffs.values() if x['op']==op and (category is None or x.get('category','全部') in ('全部',category))]

def tick(p,order=False):
    for k,x in list(p.buffs.items()):
        if (x['op'] in ORDER)!=order or x['left'] is None:continue
        x['left']-=1
        if not x['left']:del p.buffs[k]

def spend(p,rows):
    for k,x in list(p.buffs.items()):
        if 'uses' in x and any(x is a for a in rows):
            x['uses']-=1
            if not x['uses']:del p.buffs[k]

def delta(p,pos,neg,category=None,key=None):
    def total(op):
        return sum(x.get('amount',1) for x in active(p,op,category) if key is None or x['key']==key)
    return total(pos)-total(neg)

def stat(p,pet,key):
    return max(1,getattr(pet,ATTR[key])+delta(p,'能力提升','能力降低',key=key)+(sum(p.rates('基础提升',key)) if p is not None else 0))

def ability(p,pet,key,*,guard=0,ignore_positive=False,ignore_negative=False,max_stage=None,stage_override=None,real=False):
    """面板修正后再应用等级。real 保留展示等级，隐藏强化只进入计算。"""
    if p is None:
        base,level=getattr(pet,ATTR[key]),0
    else:
        base=stat(p,pet,key)
        level=stage_override if stage_override is not None else (p.stages.get(key,0) if real or key=='速度' else p.combat_stage(key))
    if ignore_positive:level=min(0,level)
    if ignore_negative:level=max(0,level)
    if max_stage is not None:level=min(max_stage,level)
    return boosted(base+guard,level)

def speed(p,pet):
    base=ability(p,pet,'速度')
    val=base+sum(p.rates('提升速度'))-sum(x.get('amount',1) for x in active(p,'降低速度'))
    return max(1 if base>0 else 0,val)

def priority(p,s,base,consume=False):
    category='变化' if s.category=='变化' else '威力'
    n=delta(p,'提升先手','降低先手',category)
    if consume:
        for op in ('提升先手','降低先手'):spend(p,active(p,op,category))
    return min(15,max(1,base+n))

def force_order(p,a,b,*,base_gap=None):
    forced=a.force
    for x in p.buffs.values():
        if x['op'] not in ('必定先手','必定后手'):continue
        if 'base_gap' in x and x['base_gap']!=base_gap:continue
        if 'gap' in x and abs(a.priority-b.priority)!=x['gap']:continue
        forced=1 if x['op']=='必定先手' else -1
    return replace(a,force=forced)

def neutral(p,role):
    return any(x.get('role','双方') in ('双方',role) for x in active(p,'失去属性'))

def cancellation(u,v,op):
    for p,role in ((u,'攻方'),(v,'受方')):
        for row in active(p,op):
            if row.get('role','双方') in ('双方',role):return p,row

def neutralize(u,v,mult):
    op='消除克制' if mult>1 else '消除抵抗' if mult<1 else None
    found=cancellation(u,v,op) if op else None
    if not found:return mult
    p,row=found
    spend(p,[row])
    return 1

def skill_affinity(u,v,skill,field,*,force=False,commit=False,force_neutral=False,allow_god_effective=False,force_deny_effective=False,force_cancel_resist=False,force_resist=False,step_up=0):
    from affinity import calculate
    from extensions214 import relation_types
    element,types=relation_types(u,v,skill.element)
    a,d=u.defence,v.defence
    sources={op:cancellation(u,v,op) for op in ('消除克制','消除抵抗')}
    result=calculate(element,types,
        fixed=skill.fixed_formula,early_force=skill.early_force,force=force,
        paradise=field=='乐园',reverse=field=='星云' or d.get('reverse_type'),neutral=d.get('neutral') or force_neutral,
        lost=neutral(u,'攻方') or neutral(v,'受方'),immune=d.get('type_immune'),
        convert_effective=d.get('convert_effective'),resist=d.get('resist') or force_resist,
        deny_effective=a.get('deny_effective') or d.get('deny_effective') or force_deny_effective,
        cancel_effective=bool(sources['消除克制']),cancel_resist=bool(sources['消除抵抗']) or force_cancel_resist,
        hp_cancel_effective=d.get('cancel_weakness_low') and v.hp<u.hp,
        hp_cancel_resist=a.get('cancel_resist_high') and u.hp>v.hp,
        allow_god_effective=allow_god_effective,
        step_up=step_up)
    if commit and result.consumed and sources.get(result.consumed):
        p,row=sources[result.consumed]
        spend(p,[row])
    return result

def crit_bonus(u,v,q):
    n=sum(x.get('amount',1) for x in active(u,'暴伤提升'))
    for x in active(v,'暴伤降低'):
        n-=x.get('amount',1)+x.get('per_stage',0)*sum(max(0,k) for k in v.stages.values())
        if 'per_speed' in x:n-=int(speed(v,q)//x['per_speed'])
    return n

def scale_damage(n,u,v,power,*,trace=None):
    from damage_core import percent
    cat='威力' if power else '固伤'
    if u is not None:
        for op,sign in (('增伤',1),('虚弱',-1)):
            for x in active(u,op,cat):
                n=percent(n,max(0,100+sign*x.get('amount',1)),op,trace)
    if v is not None:
        for op,sign in (('减伤',-1),('易伤',1)):
            for x in active(v,op):
                if x.get('category','全部')!=cat:continue
                n=percent(n,max(0,100+sign*x.get('amount',1)),op,trace)
    return n

def received_rates(v):
    if v is None:return []
    rates=[]
    for op,sign in (('减伤',-1),('易伤',1)):
        for x in active(v,op):
            if x.get('category','全部')=='全部':
                rates.append(max(0,100+sign*x.get('amount',1)))
    return rates

def skill_view(s,p,l,k):
    for obj in [l.get('shape',{}),*active(p,'强化技能')]:
        patch=obj.get('patches',{}).get(str(k))
        if patch:
            s=replace(s,**patch)
            if any(x.get('op') in ('诱导','凝视') for x in s.effects):s=replace(s,inducible=False)
    return s

def shape(l,x,pp):
    if 'watch_slot' in x:
        l['watch']=dict(x)
        if pp[x['watch_slot']]:return
        l.pop('watch')
    l['form']=x['key']
    l['shape']=dict(x) if x['key']!='常态' else {}
    l['remaining']=x.get('revert_after')

def check_shape(g,i,used=None):
    l=g.info(i)[1]['local']
    pp=g.pp[i][g.battle.teams[i].active]
    if used is not None and l.get('remaining') and used!=l['shape'].get('watch_slot'):
        l['remaining']-=1
        if not l['remaining']:
            old=l['shape']
            shape(l,dict(key='常态'),pp)
            if old.get('revert_pp'):
                slot=old['watch_slot']
                maximum=g.spec[i][g.battle.teams[i].active].skills[slot].pp
                pp[slot]=min(maximum,pp[slot]+old['revert_pp'])
                if getattr(g,'pp_book',None) is not None:
                    g.pp_book.sync(i,g.battle.teams[i].active,pp,'形态还原')
                l['watch']=old
    if 'watch' in l and not pp[l['watch']['watch_slot']]:shape(l,l['watch'],pp)

def select_slot(x,l):
    if 'selector' not in x:return x.get('slot',0)
    return l.get({'本回合':'selected','上回合':'previous_selected','最近':'last'}[x['selector']])

def amount(g,i,x):
    n=x.get('amount',1)
    if 'energy_slot' in x:n+=g.pp[i][g.battle.teams[i].active][x['energy_slot']]*x.get('per_pp',1)
    return n


def targets(t,x,mode='场上'):
    from conditions import pp_targets
    if 'member' in x:return [x['member']] if x['member']<len(t.members) else []
    return pp_targets(t,x.get('members',mode))

def stage_effect(t,x,source,own):
    op=x['op']
    results=[]
    for k in targets(t,x):
        p=t.members[k]
        keys=STATS if op=='净化负面' or x['key']=='全部' else (x['key'],)
        for key in keys:
            old=p.critical if key=='暴击' else p.stages.get(key,0)
            if op=='净化负面' and old>=0:continue
            if op in ('重置','倒置'):
                direction=x.get('direction','全部')
                if direction=='正向' and old<=0 or direction=='负向' and old>=0:continue
            mode={'强化':'add','倒置':'invert'}.get(op,'reset')
            results.append(p.change(key,x.get('amount',1) if mode=='add' else 0,mode=mode,source=source,
                force=x.get('force',False),bypass_lock=x.get('bypass_lock',False),rule=x.get('stage_rule',''),
                own=own,cap_stage=x.get('cap_stage',6)))
    return results[0] if len(results)==1 else results

def apply(c,x,actor,i,src,n,k):
    from extensions214 import adjust_board
    from segments import segment
    b,g=c.b,c.g
    t,a=b.teams[i],b.teams[actor]
    p=t.front
    op=x['op']
    if op in BUFF:
        effect=dict(x,amount=n)
        if op=='免删' and 'selector' in x:effect['slot']=k
        temporary=(x.get('when') in ('威力计算前','威力受击前') and
                   op in DAMAGE|{'威力倍率','威力提升','威力降低','伤害分摊','暴伤提升','暴伤降低'} and
                   'duration' not in x and not x.get('permanent'))
        if temporary:effect['_this_hit']=True
        applied=[]
        for j in targets(t,x):
            member=t.members[j]
            applied.append(attach(member,effect,src))
            if temporary and applied[-1]:
                key=next(reversed(member.buffs))
                c.hit_targets.append((member,key,member.buffs[key]))
        return applied
    if op=='净化负面':return stage_effect(t,x,src,actor==i)
    if op in ('清除天气','清除环境'):
        return adjust_board(g,op[2:],-999,actor if c.i==c.j and not x.get('pierce') and x.get('redirect',True) else None)
    if op=='转换印记':
        from special_core import mark_effect
        return mark_effect(b,actor,i,x,x.get('_slot',c.k),n)
    if op=='自爆':
        c.burst=a.front.hp
        a.front.true_loss(c.burst)
        b.on_ko(actor)
        return c.burst
    if op=='真实伤害':
        loss=p.true_loss(n)
        c.fixed_loss=getattr(c,'fixed_loss',0)+loss
        if hasattr(g,'hurt'):g.hurt[i]+=loss
        g.recover(actor!=i,i)
        return loss
    if op=='反甲':
        from hp_core import damage_share
        r=getattr(c,'incoming',{})
        value=damage_share(r,x.get('basis','实扣'),n)
        if not value or actor==i or not r.get('enemy',True) or getattr(c,'indirect',False):return 0
        detail=segment(g,i,value,source=actor,enemy_skill=False)
        g.recover(False,i)
        return detail
    if op=='抬血':
        value=a.front.maximum*n//100 if x.get('basis') else n
        return {str(j):t.members[j].heal(value) for j in targets(t,x,'场下存活') if j in t.bench()}
    if op=='奶PP':
        for j in targets(t,x,'场下存活'):
            g.change_pp(i,n,basis='最大PP' if x.get('basis') else None,member=j,
                        slots=None if x.get('all_slots') else [k],allow_protected=x.get('allow_protected',False))
    if op=='吸PP':
        row=g.pp[i][t.active]
        before=sum(row)
        g.change_pp(i,-n,member=t.active,slots=None if x.get('all_slots') else [k],allow_protected=x.get('allow_protected',False))
        removed=before-sum(row)
        dest=x.get('dest_slot',0)
        old=g.pp[actor][a.active][dest]
        if removed:g.change_pp(actor,removed,member=a.active,slots=[dest],own=True)
        return dict(removed=removed,gain=g.pp[actor][a.active][dest]-old)

def absorb(c,x,actor,i,n):
    a=c.b.teams[actor]
    if x.get('basis')=='己方场下':
        donor=x.get('member')
        if donor not in a.bench():return 0
        p=a.members[donor]
        value=p.lose(min(p.hp-1,p.maximum*n//100))
    else:
        from hp_core import damage_share
        value=damage_share(dict(fixed_loss=getattr(c,'fixed_loss',0),power_output=c.output),
                           '固伤实扣' if x.get('basis')=='固伤实扣' else '威力输出',n)
    if 'dest_slot' in x:
        dest=x['dest_slot']
        return a.members[dest].heal(value) if dest in a.bench() else 0
    return c.g.heal(i,value,'吸血')


def broadcast(g,side,kind,index=None,emit=None):
    """队友和敌方被动由所属方前排执行，保留实际监听者编号。"""
    from operations import indirect_context,run_effects
    team=g.battle.teams[side]
    index=team.active if index is None else index
    def log(event,**kw):
        if emit:emit(event,owner,listener=j,detail=kw)
    for owner in (side,1-side):
        t=g.battle.teams[owner]
        for j,m in enumerate(g.memory[owner]):
            same=owner==side and j==index
            phase=('亡语' if kind=='阵亡' else kind) if same else ('队友' if owner==side else '敌方')+kind
            if not same and not t.members[j].hp:continue
            rules=m.get('passives',[])+m.get('local',{}).get('reactions',[])
            rules=[dict(x,_sid=str(j)+'/'+str(x['_sid']),_listener=j) for x in rules if x['when']==phase]
            if rules:run_effects(indirect_context(g,owner,log),phase,reactions=rules)

def living(g):
    return {(i,k) for i,t in enumerate(g.battle.teams) for k,p in enumerate(t.members) if p.hp}

def deaths(g,excluded,emit):
    done=set()
    while True:
        gone=sorted(g.alive_before-living(g)-done)
        if not gone:break
        for i,k in gone:
            done.add((i,k))
            if g.battle.teams[i].members[k].hp:continue
            g.battle.teams[i].members[k].ticks.pop('诅咒',None)
            if i in excluded and k==g.battle.teams[i].active:continue
            broadcast(g,i,'阵亡',k,emit)
            if k==g.battle.teams[i].active and hasattr(g,'spec'):
                import pets
                d_pet=g.spec[i][k]
                d_pl=pets.get_plugin(d_pet.name)
                if d_pl is not None:
                    d_pl.on_ko(g,i,k,d_pet,g.memory[i][k],emit)
    g.alive_before=living(g)

def entry(g,i,turn=1):
    m=g.info(i)[1]
    if m.get('rage'):shape(m['local'],m['rage'],g.pp[i][g.battle.teams[i].active])
    previous=g.turn
    try:
        # 首发和回合间补位从接下来可行动的回合起计算到期点。
        g.turn=turn
        broadcast(g,i,'登场')
    finally:g.turn=previous

def first_use(c):
    from operations import run_effects
    used=c.l.setdefault('used_ids',[])
    if c.follow or c.key in used:return
    used.append(c.key)
    run_effects(c,'首用')
    rules=c.m.get('passives',[])
    if rules:
        from operations import indirect_context
        ctx=indirect_context(c.g,c.i,c.log)
        ctx.k=c.k
        run_effects(ctx,'首用',reactions=rules)

def flush_exits(g,ps,emit):
    pending=g.pending_exits
    g.pending_exits={}
    for side,k in pending.items():
        t=g.battle.teams[side]
        old=t.active
        if k is not None and k not in t.bench():continue
        if not t.front.hp:
            g.battle.expel(side,side,k)
            continue
        slot=g.battle.switch(side,k,rng=g.rng,forced=True,engine=g)
        if slot is None:continue
        g._switched(side,old)
        ps[side]=t.front
        emit('即时驱逐',side,old=old,slot=slot)

