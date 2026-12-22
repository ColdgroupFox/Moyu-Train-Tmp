"""时机、连击及选择阶段纯规则。不得在观测时推进随机流。"""
from copy import copy
from dataclasses import replace
from effects import Board
from replay import decision
from status_core import selection_status

def selection_plan(teams,rng,*,commit=False):
    stream=rng if commit else copy(rng)
    result=[]
    for team in teams:
        ticks=team.front.ticks
        kind=selection_status(ticks)
        result.append(decision(kind,'禁行',ticks[kind],roll=stream.randrange(100)) if kind else None)
    return result

def entry_status(team):
    return replace(team.entry,sleeping=team.free_switch and team.entry.sleeping and '睡眠' in team.front.ticks)

def ordering_board(board,expired):
    return Board(tuple(now if now.left else old for now,old in zip(board.sides,expired.sides)))

def natural_clear(board,expired,first,confused):
    if not confused:return board
    # 反向清场只触及先手自己，对侧残余场地在下一次自然清场点重判。
    old=ordering_board(board,expired)
    return Board(tuple(board.sides[i] if i==first else old.sides[i] for i in (0,1)))

def new_death(before,after):
    return any(alive and not p.hp for alive,p in zip(before,after))

def reflect_window(local,actor,recipient,first,turn,amount):
    if actor!=first or recipient!=actor:return False
    local['bounce']=turn+amount-1
    return True

# 教材第 107 页习题二第 8 题的排列顺序。0 沿用逐次判定。
PATTERNS=('逐次判定','首击门槛并计命中','逐次判定','首击门槛后必中','继承首击命中',
          '累计命中','全程必中','后续必中','首击门槛')
def combo_sure(mode,follow,first_hit):
    return mode==6 or (follow and (mode in (3,7) or mode==4 and first_hit))

def settle_combo(local,k,repeats,mode,follow,hit):
    """repeats 为首击之外的次数。仅发动时结算，未执行的任务保持原样。"""
    if not repeats:
        if follow and k in local.get('follow',()):
            local['follow'].remove(k)
            if k not in local['follow']:
                local.get('first_hit',{}).pop(str(k),None)
        return
    key=str(k)
    tasks=local.setdefault('follow',[])
    first=local.setdefault('first_hit',{})
    if not follow:
        tasks[:]=[slot for slot in tasks if slot!=k]
        first.pop(key,None)
        if mode in (1,3,8) and not hit:return
        first[key]=hit
        tasks.extend([k]*(repeats+int(mode==5 and not hit)))
    elif hit or mode not in (1,5):
        tasks.remove(k)
        if k not in tasks:first.pop(key,None)

def release_gaze(memory,local):
    if local.get('induce') and 'gaze' in local:
        memory.get('blind',{}).pop(local.pop('gaze'),None)


def replace_third(peers,target,*,local=None):
    # 在实际施加点顶替，保留旧技能的解除格、标记以及高优先级效果。
    tkey=list(target)
    for owner in peers or (local,):
        if owner is None:continue
        for task in owner.get('pressure_tasks',{}).values():
            if task.get('target')==target and task['rank']==3:
                task['active']=False
        cp=owner.get('caixie_pressure')
        if cp and cp.get('target')==target:
            cp['active']=False
        sup=owner.setdefault('extra_pp_suppressed',[])
        if tkey not in sup:sup.append(tkey)
    if peers:
        receiver=peers[target[0]]
        receiver['pressure']=[row for row in receiver.get('pressure',()) if row[0]!=3]
        dz=receiver.get('foe_dianzi')
        if dz:dz['pressure_active']=False
        rain=peers[1-target[0]]
        if rain.get('energy')==3 and 'rain' in rain:
            rain['rain_replaced']=True

def activate_third_plugin(peers,owner_local,target):
    """插件施加 3 级双损时调用：顶替 target 上一切旧 3 级双损，再解除自身对 target 的抑制。"""
    replace_third(peers,target,local=owner_local)
    sup=owner_local.get('extra_pp_suppressed')
    if sup:
        tkey=list(target)
        owner_local['extra_pp_suppressed']=[item for item in sup if item!=tkey]

def pressure_cast(local,k,target,turn,duration,rank,exclude,new_only,*,peers=()):
    """沉彩飞光型。同目标不刷新双损，重选同槽挤占原有解除。"""
    key=str(k)
    state=local.setdefault('pressure_tasks',{}).setdefault(key,{'ends':[]})
    previous=state.get('target')
    state['ends']=[x for x in state['ends'] if x>turn]
    if not new_only or target!=previous:
        if rank==3:replace_third(peers,target,local=local)
        state.update(target=target,rank=rank,exclude=exclude,applied=turn,active=True)
    state['ends']=(state['ends']+[turn+duration])[-2:]
    return state['active']

def pressure_slots(local,turn,selected):
    return {int(k)+1 for k,v in local.get('pressure_tasks',{}).items()
            if int(k)!=selected and any(end<=turn for end in v['ends'])}

def pressure_expire(local,k,turn):
    state=local.get('pressure_tasks',{}).get(str(k))
    if not state or not any(end<=turn for end in state['ends']):return False
    state['ends']=[end for end in state['ends'] if end>turn]
    was_active=state['active']
    state['active']=False
    return was_active

def pressures(local,target,element):
    rows=sorted(local.get('pressure_tasks',{}).values(),key=lambda x:x['applied'])
    return [(v['rank'],element!=v['exclude']) for v in rows if v['active'] and v['target']==target]


def detach_pressures(outgoing_local,target_local,target_pair):
    tasks=sorted(outgoing_local.get('pressure_tasks',{}).values(),key=lambda x:x.get('applied',0))
    for v in tasks:
        if not v.get('active') or v.get('target')!=target_pair or v.get('clear_on_caster_exit'):
            continue
        rank=v['rank']
        row=target_local.setdefault('pressure',[])
        if rank==3:
            row[:]=[item for item in row if item[0]!=3]
        row.append((rank,v.get('exclude','')))
