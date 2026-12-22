"""一次威力或固伤输出。普通攻击、环境、反伤、传递共用受方处理。"""
import protection_core
from damage_core import share_plan
from hp_core import split_loss
from rules28 import take,first_output,linked_splash,delta_display,thaw

def linked_damage(g,side,result):
    d=g.battle.teams[side].front.defence
    pair=d.get('chain_target')
    if not isinstance(pair,list) or not result['hp_loss'] or result.get('transferred'):return
    j,k=pair
    team=g.battle.teams[j]
    n=result['hp_loss']*d.get('chain_percent',25)//100
    if j==side and k==team.active:return
    if k in team.bench():
        result['chain']=linked_splash(team,k,n)
    elif k==team.active and team.front.hp:
        result['chain']=segment(g,j,n)
        g.recover(False,j)

def share_damage(team,value,rate,portion,slots,mode):
    plan=share_plan(value,rate,portion,slots,mode)
    for row in plan['shares']:
        mate=team.members[row['slot']]
        row['before']=mate.hp
        row['loss']=mate.lose(min(max(0,mate.hp-1),row['requested'])) if row['requested'] else 0
        row['after']=mate.hp
    return plan

def segment(g,side,amount,*,source=None,power=False,extra=0,bypass=False,parts=1,mercy=False,skill_element='',enemy_skill=None,skip_weak=False,effective=False,critical=False,follow=False):
    """power 表示传入已完成威力端修正的值。固伤尚须单独结算。"""
    prev_el=getattr(g,'_segment_element','')
    prev_en=getattr(g,'_segment_enemy',False)
    prev_es=getattr(g,'_segment_enemy_skill',False)
    prev_sw=getattr(g,'_segment_skip_weak',False)
    prev_ef=getattr(g,'_segment_effective',False)
    prev_pw=getattr(g,'_segment_power',False)
    prev_cr=getattr(g,'_segment_critical',False)
    prev_fl=getattr(g,'_segment_follow',False)
    prev_pn=getattr(g,'_segment_pending_n',0)
    g._segment_element=skill_element
    g._segment_enemy=source is not None and source!=side
    g._segment_enemy_skill=(source is not None and source!=side) if enemy_skill is None else bool(enemy_skill)
    g._segment_skip_weak=bool(skip_weak)
    g._segment_effective=bool(effective)
    g._segment_power=bool(power)
    g._segment_critical=bool(critical)
    g._segment_follow=bool(follow)
    g._segment_pending_n=0
    try:
        return _segment_impl(g,side,amount,source=source,power=power,extra=extra,bypass=bypass,parts=parts,mercy=mercy)
    finally:
        g._segment_element=prev_el
        g._segment_enemy=prev_en
        g._segment_enemy_skill=prev_es
        g._segment_skip_weak=prev_sw
        g._segment_effective=prev_ef
        g._segment_power=prev_pw
        g._segment_critical=prev_cr
        g._segment_follow=prev_fl
        g._segment_pending_n=prev_pn

def _segment_impl(g,side,amount,*,source=None,power=False,extra=0,bypass=False,parts=1,mercy=False):
    team=g.battle.teams[side]
    p=team.front
    defender,m=g.info(side)
    local=m['local']
    name=defender.name if defender.awake else ''
    attacker=None if source is None else g.battle.teams[source].front
    enemy=source is not None and source!=side
    def empty():
        return dict(output=0,hp_loss=0,hp=p.hp,hp_before=p.hp,hp_delta=0,knocked_out=False,
                    shield=p.shield,capped=False,display=[0],**split_loss(0,0,0))
    if local.get('invincible')==g.turn or p.rates('免伤'):return empty()
    if not p.hp and not p.reversal_ko:return empty()
    fixed=0 if p.rates('免伤固伤') else extra if power else amount
    fixed_steps=[]
    fixed=first_output(fixed,attacker,p,False,trace=fixed_steps) if fixed else 0
    if fixed and source is not None and hasattr(g,'info'):
        import pets
        atk_pet,atk_mem=g.info(source)
        atk_pl=pets.get_plugin(atk_pet.name)
        if atk_pl is not None:
            fixed=atk_pl.on_fixed_scale(g,source,side,atk_pet,atk_mem,fixed)
    if fixed and source is not None and hasattr(g,'info') and not getattr(g,'_segment_skip_weak',False):
        _yw=g.info(source)[1]['local'].get('yinxin_weak')
        if _yw and (_yw.get('perm') or _yw.get('until',-1)>=g.turn):
            fixed=fixed*(100-_yw['pct'])//100
        _fw=g.info(source)[1]['local'].get('fixed_weak')
        if _fw and (_fw.get('perm') or _fw.get('until',-1)>=g.turn):
            fixed=fixed*(100-_fw['pct'])//100
    if fixed and source is not None and hasattr(g,'info') and getattr(g,'_segment_enemy_skill',False):
        if g.info(source)[1]['local'].get('invade_fixed_down',-1)>=g.turn:
            fixed=fixed*70//100
    if fixed and source is not None and hasattr(g,'info') and source!=side:
        if g.info(source)[1]['local'].get('xuexian_fixed_up_turn')==g.turn:
            fixed=fixed*125//100
    if fixed and hasattr(g,'info'):
        import pets as _pets_mod
        for _os in (0,1):
            _op,_om=g.info(_os)
            _opl=_pets_mod.get_plugin(_op.name)
            if _opl is not None:
                fixed=_opl.on_segment_fixed_bonus(g,_os,side,_op,_om,fixed)
    if fixed and hasattr(g,'memory'):
        if source is not None:
            cj=g.info(source)[1].get('cunjin')
            if cj:
                dealt_red=cj['vs_dealt'] if (side,team.active)==tuple(cj['owner']) else cj['dealt']
                fixed=max(0,fixed-dealt_red)
        if fixed:
            cj=m.get('cunjin')
            if cj:
                foe_side=1-side
                foe_t=g.battle.teams[foe_side]
                taken_inc=cj['vs_taken'] if foe_t.front.hp and (foe_side,foe_t.active)==tuple(cj['owner']) else cj['taken']
                fixed+=taken_inc
    if fixed and hasattr(g,'info') and source is not None and source!=side:
        _dz=local.get('foe_dianzi')
        if _dz and (_dz.get('perm') or _dz.get('until',-1)>=g.turn):
            if set(g.info(source)[0].types)&{'电','机械'}:
                fixed=fixed*125//100
    main=amount if power and not (p.rates('免伤威力') or local.get('no_power',-1)>=g.turn) else 0
    cap=None
    import pets
    plugin=pets.get_plugin(defender.name) if defender.name else None
    near=[k for k in team.bench() if abs(k-team.active)==1]
    shares=[]
    if plugin is not None:
        main,fixed,cap=plugin.on_segment_pre(g,side,defender,m,main,fixed,cap,near,shares)
    if enemy:
        from rules215 import active
        for kind in ('威力','固伤'):
            value=main if kind=='威力' else fixed
            for x in active(p,'伤害分摊',kind):
                slots=near if x.get('recipient','相邻')=='相邻' else team.bench()
                if not value or not slots:continue
                plan=share_damage(team,value,x['amount'],x.get('portion',100),slots,x.get('distribution','均分'))
                shares.append(dict(plan,category=kind))
                value=plan['after']
            if kind=='威力':main=value
            else:fixed=value
    n=main+fixed
    if not n:
        result=empty()
        if shares:result['shares']=shares
        if fixed_steps:result['fixed_steps']=fixed_steps
        return result
    if plugin is not None:
        n,cap=plugin.on_segment_after_merge(g,side,defender,m,n,cap)
    if power and n>0 and local.get('bumie_cnt',0)>0:
        local['bumie_cnt']-=1
        n=n*50//100
    if m.get('time_rewound'):
        n=n*125//100
    if m.get('zhengui_vuln_pct'):
        n=n*(100+m['zhengui_vuln_pct'])//100
    if local.get('vuln_pct'):
        n=n*(100+local['vuln_pct'])//100
    g._segment_pending_n=n
    pre_events=[]
    if p.hp and p.defence.get('pre_heal'):
        pre_events.append(dict(event='受击前回复',amount=g.heal(side,p.defence['pre_heal'])))
    if p.hp and plugin is not None:
        plugin.on_segment_pre_hit(g,side,defender,m,pre_events)
    if p.hp and not getattr(g,'in_pre_hit',False) and hasattr(g,'action_hook'):
        g.in_pre_hit=True
        try:g.action_hook(side,'受击前',lambda event,owner,**kw:pre_events.append(dict(event=event,side=owner,**kw)))
        finally:g.in_pre_hit=False
    own_cap=cap
    plan=protection_core.cap_plan(p,local,g.turn,own_cap)
    cap=plan[1]
    saved=[]
    def rescue():
        if protection_core.block_lethal(p):return True
        if plugin is None:return False
        return plugin.on_segment_rescue(g,side,defender,m,saved)
    shield=p.shield
    common=g.common_field() if hasattr(g,'common_field') else ''
    active_cast=getattr(g,'_active_cast',None)
    acting_side=getattr(g,'_acting_side',None)
    own_turn=(active_cast.i==source) if active_cast is not None else (acting_side==source if acting_side is not None else True)
    gale=bool(enemy and common=='疾风' and getattr(g,'first',None)==source
              and own_turn and attacker is not None and '翼' in attacker.types)
    cap_keep,cap_keep_min=plugin.on_segment_cap_keep(g,side,defender,m,plan) if plugin is not None else (0,None)
    def step6(limited):
        # 1) 赫斯提亚尬舞伤害转移（严格遵守《初等洛学》p.63 注释 106：固定查背包最靠左赫斯提亚，已阵亡时不顺延右侧）
        if enemy and limited>0 and hasattr(g,'memory') and hasattr(g,'spec'):
            _left_hestia=next((_idx for _idx,_pt in enumerate(g.spec[side]) if _pt.name=='赫斯提亚'),None)
            if _left_hestia is not None and _left_hestia!=team.active and g.memory[side][_left_hestia].get('gawu_cover'):
                _gmate=team.members[_left_hestia]
                if _gmate.hp>0:
                    rem=limited
                    taken=0
                    if _gmate.shield>0:
                        _sh_take=min(_gmate.shield,rem)
                        _gmate.shield-=_sh_take
                        rem-=_sh_take
                        taken+=_sh_take
                    if rem>0 and _gmate.hp>0:
                        _hp_take=_gmate.lose(min(_gmate.hp,rem))
                        rem-=_hp_take
                        taken+=_hp_take
                    return 0,True,{'gawu_covered':_left_hestia,'transferred':taken}
        # 2) 昏镜重明锁链传递（严格遵从 all.json:8339 原文 20% 比例；仅传递敌方技能伤害，不传环境/自伤/反伤/已转移/已传导）
        lp=getattr(g,'link_pair',None)
        if lp and getattr(g,'_segment_enemy_skill',False) and not getattr(g,'_in_link_transfer',False) and limited>0:
            cur=[side,team.active]
            if cur==lp[0] or cur==lp[1]:
                os,oslot=lp[1] if cur==lp[0] else lp[0]
                ot=g.battle.teams[os]
                if ot.members[oslot].hp>0:
                    trans=limited*20//100
                    if trans>0:
                        if ot.active==oslot:
                            g._in_link_transfer=True
                            try:
                                segment(g,os,trans,source=source,enemy_skill=False)
                                g.recover(False,os)
                            finally:
                                g._in_link_transfer=False
                        else:
                            mate=ot.members[oslot]
                            mate.lose(min(max(0,mate.hp-1),trans))
                        return limited-trans,False,{'link_transferred':trans}
        return limited,False,{}
    result=take(team,n,power=power,cap=cap,bypass=bypass,rescue=rescue,enemy=enemy,mercy=mercy,gale=gale,
                cap_keep=cap_keep,cap_keep_min=cap_keep_min,
                force_convert=bool(local.get('convert_later')==g.turn and getattr(g,'first',None)==side),
                step6=step6)
    if shares:result['shares']=shares
    if fixed_steps:result['fixed_steps']=fixed_steps
    protection_core.settle_cap(result,plan,local,g.turn)
    if result.get('converted'):
        from extensions214 import follow_heal
        follow_heal(g,side,result['converted'])
    if pre_events:result['pre_events']=pre_events
    if result['capped']:
        from lifecycle import Mark
        excess=result['excess']
        for op,key,rate,_ in p.modifiers.values():
            if op!='限伤转怒':continue
            gain=excess*rate//100
            if gain:
                g.battle.marks.append(Mark(key,gain,(side,team.active)))
                result.setdefault('rage',{})[key]=result.get('rage',{}).get(key,0)+gain
    result.update(split_loss(main,fixed,result['hp_loss']))
    result.update(enemy=enemy,shield_broken=bool(shield and not p.shield),
                  display=delta_display(1 if result.get('restored_to_one') else -result['hp_loss'],parts))
    if saved:result['substitute']=saved[0]
    if plugin is not None:plugin.on_segment_post(g,side,defender,m,result)
    if result.get('knocked_out') and local.get('yuyun_armed')==g.turn and enemy and getattr(g,'first',None)==side:
        if attacker is not None and attacker.hp>0:
            attacker.true_loss(9999)
            result['yuyun_revenge']=9999
    if result['hp_loss']>0 and hasattr(g,'last_hurt'):g.last_hurt[side]=result['hp_loss']
    if power and source is not None and main:result['released']=thaw(p,attacker)
    if enemy:linked_damage(g,side,result)
    g.hurt[side]+=result['hp_loss']
    if hasattr(g,'hurt_power') and result.get('power_output',0)>0:
        g.hurt_power[side]+=result['power_output']
    if hasattr(g,'hurt_fixed') and result.get('fixed_output',0)>0:
        g.hurt_fixed[side]+=result['fixed_output']
    return result

