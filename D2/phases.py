"""工作台行动阶段。所有状态附着在局面副本上，回退不依赖外部全局对象。"""
from dataclasses import replace
from audit import Fields
import field_core
from effects import Board
import status_core
from pp_core import charge
from extensions214 import finish_board
from rules28 import project,recover_pet,default_rules,delta_display
from segments import segment
from replay import active_control
from timing import release_gaze,selection_plan,ordering_board,natural_clear,pressures

def pending_slots(local,selected):
    return sorted(set(local.get('follow',()))-{selected})

def restart_follow(local,k,count):
    tasks=local.setdefault('follow',[])
    tasks[:]=[x for x in tasks if x!=k]+[k]*count

def consume_blind(memory,slot):
    blind=memory.get('blind',{})
    key=str(slot)
    count=blind.get(key,0)
    if count:blind[key]=count-1
    return count

def sustain(local,key,count,slot,turn):
    local.setdefault('durations',{})[key]=[slot,count,turn]
    local[key]=turn+count

def remaining_sustain(local,key,turn):
    entry=local.get('durations',{}).get(key)
    if entry is not None:
        _,left,last=entry
        return max(0,left-(1 if last<turn else 0))
    until=local.get(key,-1)
    return max(0,until-turn)

def tick_durations(local,slot,turn):
    timers=local.get('durations',{})
    expired=[]
    for key,(source,left,last) in list(timers.items()):
        if source!=slot or last>=turn:continue
        if left<=1:
            expired.append(key)
            del timers[key]
            local.pop(key,None)
        else:
            timers[key]=[source,left-1,turn]
            local[key]=turn+left-1
    return expired

def shorten_sustain(local,key,turn,amount=1):
    entry=local.get('durations',{}).get(key)
    if entry is None:return False
    slot,left,last=entry
    if left<=1:return False
    new_left=max(1,left-amount)
    local['durations'][key]=[slot,new_left,last]
    local[key]=turn+new_left
    return True

class Phases:
    def init_rules(self):
        self.first=0
        self.pending_exits={}
        self.fresh_restrictions=set()
        self.hurt=[0,0]
        self.hurt_power=[0,0]
        self.hurt_fixed=[0,0]
        self.last_hurt=[0,0]
        self.enhanced_fields=['','']
        self.team_auras=[{'atk':None,'def':None},{'atk':None,'def':None}]
        self.aura_sources=[{'atk':[], 'def':[]} for _ in range(2)]
        self.team_no_crit=[None,None]
        self.rules=default_rules()
        self.board=Board()
        self.sort_board=self.board
        self.expired=Board()
        self.inventory=[[],[]]
        self.induced=[False,False]
        self.before=[0,0]
        self.selected=[None,None]
        self.dragon_hit_turn=[-1,-1]
        self.recoveries=[]

    def order_board(self):
        return ordering_board(self.board,self.expired)

    def expire_before_effects(self,first,redirect,emit):
        old_board=self.board
        had_expired=any(x.left for x in self.expired.sides)
        if had_expired:
            self.board=natural_clear(self.board,self.expired,first,redirect)
            emit('场地自然解除',first,partial=redirect)
        self.fields=project(self.board)
        if had_expired:
            self.sync_enhanced_fields()
        if old_board!=self.board:
            from extensions214 import notify_board_change
            notify_board_change(self,old_board,'expire')

    @property
    def enhanced_field(self):
        ef=getattr(self,'enhanced_fields',['',''])
        return ef[0] if ef[0] and ef[0]==ef[1] else ''

    @enhanced_field.setter
    def enhanced_field(self,value):
        self.enhanced_fields=[value,value] if value else ['','']

    def sync_enhanced_fields(self,*,keep_expired=False):
        ef=getattr(self,'enhanced_fields',None)
        if not ef:return
        board=self.order_board() if keep_expired else self.board
        for side in (0,1):
            if ef[side] and board.sides[side].name!=ef[side]:
                ef[side]=''

    def end_fields(self):
        self.board,self.expired=finish_board(self)
        self.fields=project(self.board)
        self.sync_enhanced_fields(keep_expired=True)
        for team in self.battle.teams:
            team.tick_locks()
            from rules215 import tick
            for member in team.members:tick(member)
            team.front.expire_modifiers()
        return project(self.board)

    def common_field(self):
        return self.fields.weather.active or self.fields.environment.active

    def induce(self,i,k,turns,*,defer_pp=False):
        pet,m=self.info(i)
        l=m['local']
        if k is not None and (turns<=0 or not pet.skills[k].inducible or
                              (not defer_pp and not self.pp[i][self.battle.teams[i].active][k])):return False
        release_gaze(m,l)
        l.pop('induce',None)
        l.pop('induce_detached',None)
        l.pop('induce_source',None)
        if k is not None and turns>0 and pet.skills[k].inducible:
            l['induce']=[k,turns]
        return True

    def legal(self,i):
        row=super().legal(i)
        if not row:return row
        verdict=selection_plan(self.battle.teams,self.rng)[i]
        if verdict and verdict['result']:return ['wait']
        p,m=self.info(i)
        local=m['local']
        if any(p.skills[k].automatic for k in local.get('follow',())):return ['wait']
        if local.get('cannot_act_turn')==self.turn:return ['wait']
        sealed=[k for k in local.get('sealed',[]) if local.get('seal_until',{}).get(str(k),self.turn+1)>self.turn]
        row=[c for c in row if not c.startswith('m') or int(c[1]) not in sealed]
        lock=local.get('induce')
        if lock and p.skills[lock[0]].inducible and 'm'+str(lock[0]) in row:return ['m'+str(lock[0])]
        if not any(c.startswith('m') for c in row) and 'wait' not in row:row.insert(0,'wait')
        t=self.battle.teams[i]
        if not (self.battle.confined[i] or active_control(t.front) or t.entry.sleeping):
            row.extend('p'+str(k) for k,x in enumerate(self.inventory[i]) if x['count'])
        if self.rules['escape']:row.append('escape')
        return row

    def prepare_history(self,commands):
        self.recoveries=[]
        for i,c in enumerate(commands):
            p,m=self.info(i)
            l=m['local']
            for key,(_,left,_) in l.get('durations',{}).items():l[key]=self.turn+left
            for key in ('selected','cast','follows'):
                l['previous_'+key]=l.get(key)
                l[key]=[] if key=='follows' else None
            l['previous_cast_priority']=l.get('cast_priority')
            l['cast_priority']=None
            l['selected_priority']=None
            lock=l.get('induce')
            self.induced[i]=bool(lock and p.skills[lock[0]].inducible and c=='m'+str(lock[0]))
            if lock:
                if not l.get('induce_detached'):lock[1]-=1
                if not self.induced[i] or not lock[1]:l.pop('induce')
            l['selected']=self.selected[i]

    def cancel_selection(self,i):
        l=self.info(i)[1]['local']
        self.selected[i]=l['selected']=None
        l.pop('induce',None)

    def activate_rain_pressure(self,i):
        from timing import replace_third
        peers=[self.info(j)[1]['local'] for j in (0,1)]
        caster=peers[i]
        if caster.get('energy')==3 and caster.get('rain',-1)>=self.turn:
            replace_third(peers,[1-i,self.battle.teams[1-i].active])
            caster.pop('rain_replaced',None)

    def pay(self,i):
        k=self.selected[i]
        slot=self.before[i]
        p,m=self.info(i)
        n=self.pp[i][slot]
        pressure=[]
        pl=pets.get_plugin(p.name) if 'pets' in globals() else None
        if pl is None:
            import pets as _pets_pay
            pl=_pets_pay.get_plugin(p.name)
        if pl is not None and pl.is_pressure_immune(self,i,p,m,p.skills[k]):
            pressure=[]
            detail=charge(self.pp_book,i,slot,n,k,p.skills[k].pp,pressure,induced=self.induced[i])
            m['local']['last_pay_before']=detail['before']
            m['local']['last_pay_spent']=detail['spent']
            m['local']['last_pay_extra']=bool(detail.get('extra'))
            from rules215 import check_shape
            check_shape(self,i)
            return dict(pet=slot,skill=k,**detail)
        for side in (0,1):
            team=self.battle.teams[side]
            rule=team.front.defence.get('pressure_fields',{})
            field=self.order_board().sides[i].name if side==i else self.order_board().local(i)
            if field in rule:pressure.append((1,p.skills[k].element!=rule[field]))
        other=self.info(1-i)[1]['local']
        if other.get('rain',0)>=self.turn and other.get('energy')==3 and not other.get('rain_replaced'):pressure.append((3,True))
        dz=m['local'].get('foe_dianzi')
        if dz and dz.get('pressure_active',True) and (dz.get('perm') or dz.get('until',-1)>=self.turn):pressure.append((3,True))
        for _ps in (0,1):
            _pp,_pm=self.info(_ps)
            _ppl=pets.get_plugin(_pp.name) if 'pets' in globals() else None
            if _ppl is None:
                import pets as _pets_ep
                _ppl=_pets_ep.get_plugin(_pp.name)
            if _ppl is not None and [i,slot] not in _pm['local'].get('extra_pp_suppressed',()) and _ppl.extra_pp_cost(self,i,_ps,_pp,_pm,p.skills[k]):
                pressure.append((3,True))
        cp=other.get('caixie_pressure')
        if cp and cp.get('active') and cp.get('target')==[i,slot]:pressure.append((3,True))
        for rank,exclude in m['local'].get('pressure',[]):
            pressure.append((rank,p.skills[k].element!=exclude))
        for side in (0,1):
            pressure.extend(pressures(self.info(side)[1]['local'],[i,slot],p.skills[k].element))
            if self.info(side)[1]['local'].get('yongwei_nonfire_until',-1)>=self.turn:
                pressure.append((2,p.skills[k].element!='火'))
        _ef=getattr(self,'enhanced_fields',['',''])[i]
        _side_field=self.order_board().sides[i].name
        _nog_on_field=any(
            self.info(s)[0].name=='诺格佩勒' and self.info(s)[0].awake and self.battle.teams[s].front.hp>0
            for s in (0,1)
        )
        if _nog_on_field:
            if _ef=='暴晒' and _side_field=='暴晒':
                pressure.append((1,p.skills[k].element not in ('火','神火')))
            elif _ef=='风林火山' and _side_field=='风林火山':
                pressure.append((1,p.skills[k].element!='神火'))
        detail=charge(self.pp_book,i,slot,n,k,p.skills[k].pp,pressure,induced=self.induced[i])
        m['local']['last_pay_before']=detail['before']
        m['local']['last_pay_spent']=detail['spent']
        m['local']['last_pay_extra']=bool(detail.get('extra'))
        from rules215 import check_shape
        check_shape(self,i)
        return dict(pet=slot,skill=k,**detail)

    def sleep_cost(self,i):
        values=self.pp[i][self.before[i]]
        available=[k for k,n in enumerate(values) if n]
        if not available:return dict(skill=None,spent=0)
        k=self.rng.choice(available)
        detail=charge(self.pp_book,i,self.before[i],values,k,self.info(i)[0].skills[k].pp,automatic=True)
        from rules215 import check_shape
        check_shape(self,i)
        return dict(skill=k,**detail)

    def team_modifier(self,kind,owner,slot,target,value):
        """离线复核可记录来自某个队格的修正。普通对战沿用插件返回值。"""
        return value

    def _heal_context(self,i,*,record_team=True):
        import pets
        p,m=self.info(i)
        l=m['local']
        h=self.battle.healing[i]
        if l.get('blocked',-1)>=self.turn or l.get('both_no_heal') or self.info(1-i)[1].get('local',{}).get('both_no_heal'):h=replace(h,blocked=True)
        if l.get('reverse',-1)>=self.turn:
            h=replace(h,reversed=True)
        if l.get('reduction',[0,-1])[1]>=self.turn:
            h=replace(h,reduction=l['reduction'][0])
        field=self.board.local(i)
        extra_up=extra_down=extra_flat=flat_floor=0
        miasma_up=0
        extra_ceiling=100
        immune_down=False
        for owner_side in (i,1-i):
            op,om=self.info(owner_side)
            pl=pets.get_plugin(op.name)
            if pl is not None:
                u,d,imm=pl.on_heal_rate(self,owner_side,i,op,om)
                if owner_side==i and pl.miasma_self_boost:
                    miasma_up=u
                extra_up+=u
                if d>extra_down:
                    extra_down=d
                immune_down=immune_down or imm
                fl,cl=pl.on_heal_mods(self,owner_side,i,op,om)
                extra_flat+=fl
                extra_ceiling=min(extra_ceiling,cl)
                ff=pl.on_heal_flat_floor(self,owner_side,i,op,om)
                if ff>flat_floor:flat_floor=ff
        if hasattr(self,'spec') and hasattr(self,'memory'):
            for owner_side in (i,1-i):
                for slot,(op,om) in enumerate(zip(self.spec[owner_side],self.memory[owner_side])):
                    pl=pets.get_plugin(op.name)
                    if pl is not None:
                        u,d,imm=pl.on_team_heal_rate(self,owner_side,slot,i,op,om)
                        if record_team and (u or d or imm):
                            u,d,imm=self.team_modifier('治疗',owner_side,slot,i,(u,d,imm))
                        extra_up+=u
                        if d>extra_down:
                            extra_down=d
                        immune_down=immune_down or imm
        lp=getattr(self,'link_pair',None)
        if lp and [i,self.battle.teams[i].active] in lp:
            other=lp[1] if lp[0]==[i,self.battle.teams[i].active] else lp[0]
            if self.battle.teams[other[0]].members[other[1]].hp>0:
                h=replace(h,chain=100-(100-h.chain)*80//100)
        return h,extra_up,extra_down,immune_down,extra_flat,flat_floor,extra_ceiling,miasma_up,field

    def effective_heal_percent(self,i,*,include_field=True):
        from field_core import healing_rate
        t=self.battle.teams[i].front
        h,extra_up,extra_down,immune_down,_,_,_,_,field=self._heal_context(i,record_team=False)
        if include_field:
            env=healing_rate(t.types,field=='瘴气',field=='乐园')
            if env is not None:
                return env
        up=sum(t.rates('增疗'))+extra_up
        down=h.effective_down(t,extra_down=extra_down,immune_down=immune_down)
        return (100+up)*max(0,100-down)*(100-h.chain)//10000

    def heal(self,i,amount,source='技能'):
        import pets
        p,m=self.info(i)
        l=m['local']
        t=self.battle.teams[i].front
        h,extra_up,extra_down,immune_down,extra_flat,flat_floor,extra_ceiling,miasma_up,field=self._heal_context(i,record_team=True)
        if h.reversed and l.get('reverse_neg_bonus',-1)>=self.turn:
            amount+=min(250,50*sum(-v for v in t.stages.values() if v<0))
        key=t.defence.get('overflow_mark')
        overflow=[]
        ceil_ov=[]
        if not h.blocked and not h.reversed:
            _pl_self=pets.get_plugin(p.name)
            if _pl_self is not None and _pl_self.on_heal_intercept(self,i,p,m,amount,source):
                self.last_heal_overflow=0
                self.last_heal_ceiling_overflow=0
                self.last_heal_effective=0
                return 0
        if miasma_up and field=='瘴气' and '毒' not in t.types and not h.reversed:
            from hp_core import EXEMPT
            if source not in EXEMPT and source!='真实回血':
                # 瘴气会覆盖常规百分比。仅保留自身标记带来的增疗，再由场地减半。
                amount=amount*(100+miasma_up)//100
        gain=h.apply(t,amount,source=source,miasma=field=='瘴气',paradise=field=='乐园',overflow=overflow,
                     ceiling_overflow=ceil_ov,
                     extra_up=extra_up,extra_down=extra_down,immune_down=immune_down,
                     extra_flat=extra_flat,flat_floor=flat_floor,extra_ceiling=extra_ceiling)
        if h.reversed and gain<0 and l.get('reverse_del3_turn',-1)>=self.turn:
            l.pop('reverse_del3_turn',None)
            _sel=self.selected[i]
            if _sel is not None:self.change_pp(i,-3,slots=[_sel])
        self.last_heal_overflow=overflow[0] if overflow else 0
        self.last_heal_ceiling_overflow=ceil_ov[0] if ceil_ov else 0
        self.last_heal_effective=max(0,gain)+self.last_heal_overflow
        # 跟随回血和被动可以嵌套调用 heal。调用方读取的应是本次治疗。
        receipt=(self.last_heal_overflow,self.last_heal_ceiling_overflow,self.last_heal_effective)
        if self.last_heal_overflow:
            pl=pets.get_plugin(p.name)
            if pl is not None:pl.on_heal_overflow(self,i,p,m,self.last_heal_overflow,source)
        if self.last_heal_ceiling_overflow:
            pl=pets.get_plugin(p.name)
            if pl is not None:pl.on_heal_ceiling_overflow(self,i,p,m,self.last_heal_ceiling_overflow,source)
        if key and overflow and overflow[0]:
            from lifecycle import Mark
            self.battle.marks.append(Mark(key,overflow[0],(i,None),pid=t.pid))
        if gain>0 and source!='跟随回血':
            from extensions214 import follow_heal
            follow_heal(self,i,gain)
            for owner_side in (0,1):
                op,om=self.info(owner_side)
                pl=pets.get_plugin(op.name)
                if pl is not None:pl.on_heal_after(self,owner_side,i,op,om,gain,source)
        self.last_heal_overflow,self.last_heal_ceiling_overflow,self.last_heal_effective=receipt
        return gain

    def recover(self,enemy,side=None):
        for i,t in enumerate(self.battle.teams):
            if side is not None and side!=i:continue
            def revive_amount(n):
                key=t.front.defence.get('revive_mark')
                if key:n=self.battle.consume(i,key,self.battle.stacks(i,key))
                return self.heal(i,n,'复活')
            def recovered(detail):
                if getattr(self,'pp_book',None) is not None:
                    self.pp_book.sync(i,t.active,self.pp[i][t.active],'复活代价')
                record=dict(side=i,**detail)
                self.recoveries.append(record)
                if getattr(self,'in_revive',False):return
                self.in_revive=True
                try:
                    def emit(event,owner,**kw):
                        record.setdefault('events',[]).append(dict(event=event,side=owner,**kw))
                    self.action_hook(i,'复活后',emit)
                finally:self.in_revive=False
            recover_pet(t.front,self.pp[i][t.active],enemy,revive_amount,recovered)
            if self.info(i)[1]['local'].get('watch'):
                from rules215 import check_shape
                check_shape(self,i)

    def immune(self,i,status):
        q,m=self.info(i)
        t=self.battle.teams[i]
        r=m['local']
        import pets
        plugin=pets.get_plugin(q.name)
        return (status_core.innate(t.front.types,status) or any(status in x.get('statuses',status_core.CONTROL) for x in t.front.buffs.values() if x['op']=='双免') or
                self.board.local(i)=='圣光' or status in t.front.immunity or
                r.get('partial',{}).get(status,-1)>=self.turn or
                t.shared_immunity.get(str(t.front.pid),{}).get(status,-1)>=self.turn or
                r.get('immune',-1)>=self.turn or
                r.get('entry_immune_1t',False) or
                plugin is not None and (status in plugin.innate_immunities or plugin.is_skill_immune(self,i,q,m,status)) or
                q.awake and plugin is not None and plugin.is_immune(self,i,q,m,status))

    def apply_status(self,i,k,deep=False,*,source=None):
        p,m=self.info(i)
        t=self.battle.teams[i].front
        if source is not None and source!=i and t.rates('异常反弹',k):
            # 返还时不再带施加来源，避免双反循环。仍由原施放者判定免疫。
            return '反弹：'+self.apply_status(source,k,deep)
        prev_src=getattr(self,'_status_source',None)
        self._status_source=source
        try:
            if self.immune(i,k):
                import pets
                plugin=pets.get_plugin(p.name)
                if plugin is not None:
                    plugin.on_immune_block(self,i,p,m,k)
                return '免疫'
        finally:
            self._status_source=prev_src
        import pets as _pets_st
        _pl_st=_pets_st.get_plugin(p.name)
        if _pl_st is not None and _pl_st.on_status_intercept(self,i,p,m,k):
            _pl_st.on_immune_block(self,i,p,m,k)
            return '免疫'
        result=Fields().add_status(t,k)
        if deep and k=='睡眠' and k in t.ticks:t.deep_sleep=True
        # 鹤鸣九皋在异常写入后净化并转移。真正免疫的异常已在上面返回。
        if (source==1-i and m['local'].get('transfer_incoming_turn')==self.turn
                and result in ('已记录','已刷新') and k in t.ticks):
            t.ticks.pop(k)
            if k=='睡眠':t.deep_sleep=False
            self.apply_status(source,k,deep=deep)
            return '转移'
        if source==1-i and m['local'].get('corrupt_heal_turn')==self.turn and getattr(self,'first',None)==i and k in t.ticks:
            t.ticks.pop(k,None)
            self.apply_status(1-i,k,deep=deep)
            return '转移'
        import pets
        plugin=pets.get_plugin(p.name)
        if plugin is not None:
            plugin.on_status_applied(self,i,p,m,k,result)
        return result

    def notify_cannot_act(self,i):
        p,m=self.info(i)
        import pets
        plugin=pets.get_plugin(p.name)
        if plugin is not None:
            plugin.on_cannot_act(self,i,p,m)

    def tick_slot(self,i,k,emit):
        l=self.info(i)[1]['local']
        self.battle.tick_marks((i,self.before[i]),k)
        stepped=[(key,left-1) for key,(src,left,last) in l.get('durations',{}).items() if src==k and last<self.turn and left>1]
        for key in tick_durations(l,k,self.turn):
            emit('技能时限结束',i,slot=k+1,key=key)
            if key=='negative':self.battle.teams[i].front.immune_down=False
            if key=='restriction':self.battle.restricted[1-i]=0
            if key=='demon_shield_drop':
                front=self.battle.teams[i].front
                front.change('防御',-3)
                front.change('魔防',-3)
            if key=='shuiguang_shield':
                self.battle.teams[i].front.shield=0
            if key=='canyan_shield_clear':
                self.battle.teams[i].front.shield=0
            if key=='foe_dianzi_timer':
                floc=self.info(1-i)[1].get('local',{})
                dz=floc.get('foe_dianzi')
                if dz and not dz.get('perm'):
                    floc.pop('foe_dianzi',None)
            if key=='nanke_dream' and self.fields.environment.active=='梦境':
                front=self.battle.teams[i].front
                if front.hp>0:
                    self.heal(i,front.maximum*50//100)
                    excl=next((idx for idx,s in enumerate(self.info(i)[0].skills) if s.sid==1636),k)
                    self.change_pp(i,2,exclude=excl)
                    front.change('魔防',2)
            if key=='perish_song':
                for s in (0,1):
                    f_front=self.battle.teams[s].front
                    if f_front.hp>0:
                        segment(self,s,f_front.hp,source=i)
            if key=='power_weak_timer':
                tgt=l.pop('power_weak_target',None)
                if tgt is not None:
                    fs,fslot=tgt
                    ft=self.battle.teams[fs]
                    if ft.active==fslot:
                        floc=self.memory[fs][fslot].get('local',{})
                        pw=floc.get('power_weak')
                        if pw and not pw.get('perm'):
                            floc.pop('power_weak',None)
            import pets
            pet,mem=self.info(i)
            pl=pets.get_plugin(pet.name)
            if pl is not None:
                pl.on_duration_expire(self,i,pet,mem,key,k,emit)
        if stepped:
            import pets
            pet,mem=self.info(i)
            pl=pets.get_plugin(pet.name)
            if pl is not None:
                for key,left_after in stepped:
                    pl.on_duration_tick(self,i,pet,mem,key,left_after,k,emit)
        if 'restriction' in l.get('durations',{}):
            self.battle.restricted[1-i]=l['durations']['restriction'][1]

    def silent_follow(self,i,k,emit):
        # 仅由已实际到达的来源格调用，同槽多个无动画任务合计发动一次。
        memory=self.info(i)[1]
        before=consume_blind(memory,k)
        memory['local'].setdefault('follows',[]).append(k)
        emit('无动画带出',i,slot=k+1,blind_before=before,blind_after=max(0,before-1))

    def delay_follow(self,i,slot):
        return self.info(i)[0].skills[slot-1].automatic and bool(active_control(self.battle.teams[i].front))

    def started(self,i,slot,mask,emit):
        p,m=self.info(i)
        l=m['local']
        self.battle.tick_marks((i,self.before[i]))
        if slot:
            l['follows'].append(slot-1)
            return
        k=self.selected[i]
        l['previous']=l.get('last')
        l['cast']=l['last']=k
        if self.selected[i] is not None:
            l['cast_priority']=self.final_priority(i,p.skills[self.selected[i]])
        if mask:
            consume_blind(m,k)
            return
        self.tick_slot(i,k,emit)
        if self.common_field()=='雷暴' and '电' not in p.types and not self.immune(i,'麻醉'):
            tb=0
            for _ts in (0,1):
                if self.battle.teams[_ts].shared.get('thunderstorm_boost_perm') or remaining_sustain(self.info(_ts)[1].get('local',{}),'yaoguang_thunder',self.turn)>0:
                    tb=1
                    break
            self.change_pp(i,-(1+tb))
            emit('雷暴删PP',i,remaining=self.pp[i][self.before[i]][:])

    def action_hook(self,i,phase,emit):
        from operations import indirect_context,notify
        ctx=indirect_context(self,i,lambda event,**kw:emit(event,i,detail=kw))
        notify(ctx,phase)

    def finished(self,i,slot,emit):
        f=self.common_field()
        team=self.battle.teams[i]
        p=team.front
        t=p.types
        if not slot and (p.hp or p.reversal_ko):
            heal=loss=0
            if f=='血月' and '恶魔' in t:heal=80
            if f=='芬芳':
                heal=p.maximum*(10 if '神草' in t else 15 if '草' in t else 0)//100
            if f=='迷宫' and '虫' not in t:loss=80
            if f=='海市蜃楼':
                if p.hp:emit('场地异常',i,kind='睡眠',result=self.apply_status(i,'睡眠'))
                if '神水' in t:heal=50
                else:loss=50
            if p.hp:field_core.fog(self,1-i,emit)
            if p.hp and heal:
                amount=self.heal(i,heal,'场地')
                emit('场地回复',i,amount=amount,display=delta_display(amount))
            if loss:
                import pets
                for owner_side in (0,1):
                    op,_=self.info(owner_side)
                    pl=pets.get_plugin(op.name)
                    if pl is not None:loss=pl.field_damage_override(self,owner_side,f,i,loss)
                result=segment(self,i,loss)
                emit('场地固伤',i,detail=result)
                from operations import indirect_reactions
                indirect_reactions(self,i,result,emit)
        if p.hp and field_core.dawn(self,p):
            emit('曙光重置',i)
        if p.hp:self.action_hook(i,'行动后',emit)
        self.recover(False)
        for record in self.recoveries:emit('复活',**record)
        self.recoveries.clear()

    def use_item(self,i,k):
        item=self.inventory[i][k]
        item['count']-=1
        gain=self.heal(i,item['hp'],'药剂')
        self.change_pp(i,item['pp'],potion=True)
        pet,mem=self.info(i)
        import pets
        pl=pets.get_plugin(pet.name)
        if pl is not None:
            pl.on_use_item(self,i,pet,mem)
        return dict(amount=gain,remaining=item['count'])

