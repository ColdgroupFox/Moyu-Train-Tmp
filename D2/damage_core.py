"""P2 只读计算。调用者提供波动、暴击结果与已解析的属性倍率。"""
from fractions import Fraction
from mechanics import damage, integer
from affinity import calculate

def percent(value,rate,label,trace=None):
    """非负整数逐来源向下取整。日志只读，不参与后续决策。"""
    after=integer(value)*integer(rate)//100
    if trace is not None:
        trace.append(dict(step=label,before=value,percent=rate,after=after))
    return after

def actual_power(base,actor,stacks,*,follow=False):
    from rules215 import active,delta
    flat=delta(actor,'威力提升','威力降低')
    n=max(0,base+flat) if base else 0
    steps=[]
    for x in active(actor,'威力倍率'):
        if follow and x.get('active_only'):continue
        count=stacks(x['key']) if 'key' in x else 0
        if 'key' in x and count<x.get('minimum',1):continue
        rate=x['amount']+count*x.get('per_stack',0)
        n=percent(n,rate,'威力倍率',steps)
        steps[-1].update(stacks=count,key=x.get('key'))
    return dict(base=base,flat=flat,steps=steps,result=n)

def power_output(theory,scale,field,element,u,v,*,physical,effective,first,no_power=False):
    from rules28 import field_damage,first_output
    steps=[]
    scaled=percent(theory,scale,'技能伤害倍率',steps)
    value=field_damage(scaled,field,element,u,v,physical=physical,effective=effective,first=first)
    steps.append(dict(step='场地',field=field,before=scaled,after=value))
    if v.rates('免伤威力') or no_power:
        steps.append(dict(step='免伤威力',before=value,after=0))
        output=0
    else:
        output=first_output(value,u,v,True,trace=steps)
    return dict(scale=scale,after_field=value,steps=steps,output=output)

def share_plan(value,rate,portion,slots,mode):
    """按减免前的值计算分摊池，只在最后一次除法取整。"""
    integer(rate,0,100)
    integer(portion,0,100)
    if mode not in ('均分','各自'):raise ValueError('分摊方式错误')
    pool=integer(value)*rate*portion//10000
    left=percent(value,100-rate,'分摊减免')
    shares=[]
    for i,k in enumerate(slots):
        n=pool if mode=='各自' else pool//len(slots)+int(i<pool%len(slots))
        shares.append(dict(slot=k,requested=n))
    return dict(before=value,after=left,rate=rate,portion=portion,mode=mode,pool=pool,shares=shares)

def adjusted_stats(s,off,defense):
    if getattr(s,'fixed_formula',False):return off,defense
    return off*Fraction(s.attack_pct,100),defense*Fraction(s.defense_pct,100)

def inputs(s,p,q,u=None,v=None,*,guard=0,ignore_positive=False,atk_ignore_positive=False,atk_ignore_negative=False,def_ignore_negative=False,def_max_stage=None,atk_stage_override=None,def_pct=100,override=None,use_magic=None,atk_flat=0,atk_ignore_positive_high=False,def_stage_override=None,atk_stat=None,def_stat=None):
    """省略状态时使用配置面板。专属效果由调用方传入。"""
    from rules215 import ability,stat
    eff_magic=s.magic if use_magic is None else use_magic
    atk=atk_stat or ('魔攻' if eff_magic else '攻击')
    df=def_stat or ('魔防' if eff_magic else '防御')
    off=ability(u,p,atk,guard=atk_flat,ignore_positive=atk_ignore_positive or atk_ignore_positive_high,ignore_negative=atk_ignore_negative,stage_override=atk_stage_override) if override is None else override
    if override is not None and atk_ignore_positive_high:
        off=min(override,stat(u,p,atk))
    defense=ability(v,q,df,guard=guard,ignore_positive=ignore_positive,ignore_negative=def_ignore_negative,max_stage=def_max_stage,stage_override=def_stage_override)
    if def_pct!=100:defense=defense*Fraction(def_pct,100)
    return adjusted_stats(s,off,defense)

def formula(s,level,power,stats,relation,roll,critical=False,crit_factor=200):
    fixed=s.fixed_formula
    if fixed:relation,roll,critical=1,s.fixed_roll,False
    row=damage(level,power,*stats,relation=relation,roll=roll,critical=critical,crit_factor=crit_factor)
    return dict(row,kind=('魔法' if s.magic else '物理')+('固伤' if fixed else '威力'),
                offense=str(stats[0]),defense=str(stats[1]),power=power,relation=str(relation),
                roll=roll,critical=critical,crit_factor=crit_factor if critical else 100)

def preview(p,q,rules):
    factor=max(0,200+rules['crit_bonus']+p.crit_bonus)
    rows=[]
    for s in p.skills:
        row=dict(name=s.name,power=s.power,extra=s.extra)
        rows.append(row)
        if not s.power:continue
        stats=inputs(s,p,q)
        mult=calculate(s.element,q.types,fixed=s.fixed_formula,early_force=s.early_force).multiplier
        def span(crit):
            return [formula(s,p.level,s.power,stats,mult,r,crit,factor)['result'] for r in (80,100)]
        row.update(formula(s,p.level,s.power,stats,mult,100))
        row.update(ordinary=span(False),burst=None if s.fixed_formula else span(True),
                   forced=s.force_crit and not s.fixed_formula,hidden=s.hidden)
    return dict(target=q.name,rows=rows,factor=factor)
