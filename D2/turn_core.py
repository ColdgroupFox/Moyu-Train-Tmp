"""P5 只读排序、行动槽和中断判定。不会抽取同速结果。"""
from dataclasses import replace
from fractions import Fraction
from mechanics import Action,integer

def speed_for_order(subject,pet,environment):
    from rules215 import speed
    value=Fraction(speed(subject,pet))
    if environment=='铁壁' and '机械' in pet.types:return value/2
    if environment=='沃土' and set(pet.types)&{'水','草','冰'}:return value*7/10
    return value

def passive_kind(command):
    if command.startswith('s'):return '换宠'
    if command.startswith('p'):return '药剂'
    return {'escape':'逃跑','wait':'等待'}.get(command)

def prepare(game,commands,fields):
    from rules215 import force_order
    actions=[]
    bases=[]
    base_prios=[None,None]
    chosen_skills=[None,None]
    kinds=[passive_kind(c) for c in commands]
    fronts=[t.front for t in game.battle.teams]
    for i,command in enumerate(commands):
        p=fronts[i]
        pet=game.info(i)[0] if hasattr(game,'info') else game.spec[i][game.battle.teams[i].active]
        speed=speed_for_order(p,pet,fields.environment.active)
        priority=8
        if not kinds[i]:
            skill=pet.skills[int(command[1])]
            bases.append(skill.priority)
            base_prios[i]=skill.priority
            chosen_skills[i]=skill
            priority=getattr(game,'final_priority',game._priority)(i,skill)
        elif kinds[i]=='换宠' and hasattr(game,'info'):
            sp=game.info(i)[1].get('switch_priority')
            if sp:priority=sp
        if '束缚' in p.ticks and (kinds[i] in ('换宠','药剂') or not kinds[i] and not hasattr(game,'final_priority')):
            priority=(priority+1)//2
        actions.append(Action(priority,speed,'翼' in pet.types,force=p.defence.get('force_order',0),adjusted=True))
    if hasattr(game,'info') and not kinds[0] and not kinds[1]:
        if any(game.info(i)[1].get('local',{}).get('swap_priority_turn')==game.turn for i in (0,1)):
            actions[0],actions[1]=replace(actions[0],priority=actions[1].priority),replace(actions[1],priority=actions[0].priority)
    gap=abs(bases[0]-bases[1]) if len(bases)==2 else None
    out=[force_order(fronts[i],a,actions[1-i],base_gap=gap) for i,a in enumerate(actions)]
    if hasattr(game,'info'):
        import pets
        for i in (0,1):
            pl=pets.get_plugin(game.info(i)[0].name)
            if pl is not None:
                fval=pl.order_force(game,i,base_prios[i],base_prios[1-i],chosen_skills[i],chosen_skills[1-i])
                if fval and abs(fval)>abs(out[i].force):
                    out[i]=replace(out[i],force=fval)
    return out,kinds

def order_pair(actions,subjects,fields,kinds,entries=None,engine=None):
    from audit import compare
    from audit import Slot
    if kinds.count('逃跑')==1:
        esc=kinds.index('逃跑')
        if entries is None or not entries[esc].mask_first:
            return esc,'逃跑'
    if engine is not None and fields.environment.active=='梦境':
        import pets
        for s in (0,1):
            pet,mem=engine.info(s)
            pl=pets.get_plugin(pet.name)
            if pl is not None and pl.ignores_dream_order(engine,s,pet,mem):
                fields=replace(fields,environment=Slot())
                break
    return compare(actions,subjects,fields)

def action_slots(follows,*,switched=False,kind=None,timers=()):
    if switched:return []
    slots=sorted({integer(k,1,4) for k in (*follows,*timers)})
    return slots if kind in ('换宠','药剂') else [0,*slots]

def action_plan(follows,*,switched=False,kind=None,timers=()):
    """可见带出和无动画计时共用来源格，按槽位顺序各推进一次。"""
    visible=set(follows)
    slots=action_slots(visible,switched=switched,kind=kind,timers=timers)
    return [(k,'主动' if not k else '带出' if k in visible else '计时') for k in slots]

def interruption(actor_hp,target_hp):
    if not target_hp:return '对方阵亡' if actor_hp else '双方阵亡'
    if not actor_hp:return '行动方阵亡'

def switch_block(team,restricted,target):
    """仅复核已提交的主动换宠。补位与驱逐使用各自的规则。"""
    if restricted and not team.free_switch:return '限换'
    if target not in team.bench():return '指定替补不可用'
    return None

def masked(entry,actor,first,slot):
    return bool(entry.mask_first and actor==first and not slot)

def elimination(teams):
    alive=[any(p.hp for p in team.members) for team in teams]
    if all(alive):return None
    return alive.index(True) if any(alive) else 'draw'

def replacement_options(team,side,pending,restricted):
    if side not in pending:return ['wait']
    if team.expelled_ko:
        return ['s'+str(team.forced_slot)] if team.forced_slot in team.bench() else ['wait']
    if restricted and side==pending[0]:return ['wait']
    return ['s'+str(k) for k in team.bench()]

def preview(arena,commands):
    from phases import pending_slots
    from rules28 import project
    if not isinstance(commands,(list,tuple)) or len(commands)!=2 or any(
            c not in arena.legal(i) for i,c in enumerate(commands)):
        raise ValueError('请选择双方当前合法行动')
    pending=arena.pending()
    if pending:return dict(phase='补位',order=pending,random=[i for i in pending if commands[i]=='wait'])
    g=arena.game
    teams=g.battle.teams
    fields=project(g.order_board())
    actions,kinds=prepare(g,commands,fields)
    first,reason=order_pair(actions,[t.front for t in teams],fields,kinds,entries=[t.entry for t in teams],engine=g)
    rows=[]
    for i,(a,c) in enumerate(zip(actions,commands)):
        pet,m=g.info(i)
        k=None if kinds[i] else int(c[1])
        follows=[] if kinds[i] in ('换宠','逃跑') else [x+1 for x in pending_slots(m['local'],k)]
        rows.append(dict(name=kinds[i] or pet.skills[k].name,priority=a.priority,speed=str(a.speed),
                         force=a.force,follow=follows,mask=bool(teams[i].entry.mask_first and first in (i,None)
                         and kinds[i]!='等待')))
    return dict(phase='行动',first=first,reason=reason,rows=rows)
