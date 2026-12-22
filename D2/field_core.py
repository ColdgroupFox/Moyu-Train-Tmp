"""P6.3 场地的时长、触发与只读预览。"""
from dataclasses import replace
from mechanics import integer

CAST_OPS={'召唤天气':'天气','召唤环境':'环境','屏蔽天气':'锁定','屏蔽环境':'锁定','场地':None}

def cast_name(x):
    from rules28 import ground
    expect=CAST_OPS[x['op']]
    name=x.get('key','锁定' if expect=='锁定' else '')
    f=ground(name,x.get('amount',1))
    if not f.left or expect and expect!=f.kind:raise ValueError('召唤类别与场地名称不符')
    return name

def duration(left,delta,*,ending=False):
    return max(0,min(999,left+delta-int(ending)))

def shift(board,delta,only=None,match=lambda f:f.kind in ('天气','环境')):
    from effects import Board,Ground
    if only is not None:integer(only,0,1)
    changed=[]
    sides=list(board.sides)
    for i,f in enumerate(sides):
        if only in (None,i) and match(f):
            left=duration(f.left,delta)
            sides[i]=replace(f,left=left) if left else Ground()
            changed.append(i)
    return Board(tuple(sides)),changed

def finish(board,delta):
    from effects import Board,Ground
    current=[]
    expired=[]
    for f in board.sides:
        adjustment=delta(f) if f.kind in ('天气','环境') else 0
        left=duration(f.left,adjustment,ending=True)
        current.append(replace(f,left=left) if left else Ground())
        expired.append(replace(f,left=1) if f.left and not left else Ground())
    return Board(tuple(current)),Board(tuple(expired))

def healing_rate(types,miasma,paradise):
    if miasma:return None if '毒' in types else 50
    if paradise:return 125 if '萌' in types else None

def power_event(c,result):
    """每次主动技能记录一次风林火山；龙阵按受击方龙系本回合首次受威力伤触发（含续段）。"""
    if c.i==c.j or not result.get('power_output'):return
    if not c.follow and not getattr(c,'field_hit',False):
        c.field_hit=True
        f=c.g.common_field()
        if f=='风林火山':c.volcano=True
    if c.g.board.local(c.j)=='龙阵' and '龙' in c.v.types:
        tracker=getattr(c.g,'dragon_hit_turn',None)
        if tracker is None:
            tracker=[None,None]
            c.g.dragon_hit_turn=tracker
        turn=getattr(c,'turn',getattr(c.g,'turn',0))
        if tracker[c.j]==turn:return
        tracker[c.j]=turn
        # 龙系对手仅删对应威力技能 1 PP；非龙系对手删所有威力技能（不含变化与公式固伤）1 PP。
        if '龙' in c.u.types:
            slots=[c.k]
        else:
            slots=[k for k,s in enumerate(c.p.skills) if s.power and not s.fixed_formula]
        changes=c.g.change_pp(c.i,-1,slots=slots)
        c.log('龙阵删PP',changes=changes)

def volcano_mark(c,hit):
    """风林火山：主动对敌技能命中后（威力/变化/纯固伤均触发），按对方已损精力追加固伤。"""
    if c.follow or c.i==c.j or not hit or getattr(c,'volcano',False):return
    if c.out.get('declared_target')!='对方' or c.out.get('check',{}).get('reason')=='无效':return
    if c.g.common_field()=='风林火山':c.volcano=True

def volcano_loss(c):
    if not getattr(c,'volcano',False) or not c.v.hp:return 0
    return min(200,(c.v.maximum-c.v.hp)*(15 if '神火' in c.v.types else 20)//100)

def fog(g,i,emit,*,switch_in=False):
    if not all(x.name=='迷雾' for x in g.board.sides) or not g.battle.teams[i].front.hp:return False
    success=g.rng.randrange(100)<80
    hook=getattr(g,'decision_hook',None)
    if switch_in and hook is not None:
        success=hook.switch_fog(g,i,success)
    if not success:return False
    result=g.apply_status(i,'混乱')
    emit('场地异常',i,kind='混乱',result=result)
    return result in ('已记录','已保留')

def dawn(g,p):
    if g.common_field()=='曙光' and '光' not in p.types:
        p.dawn_reset()
        return True
    return False

def worksheet(board,sheet):
    from conditions import matches_field
    from effects import Board
    from rules28 import ground,project,summon
    new=ground(sheet.get('name','阴雨'),integer(sheet.get('rounds',5),1,999))
    only={'双方':None,'甲方':0,'乙方':1}.get(sheet.get('scope','双方'),-1)
    if only==-1:raise ValueError('请选择作用侧')
    delta,now,end=[integer(sheet.get(k,0),-999,999) for k in ('cast','now','end')]
    def describe(label,b):
        a,z=b.sides
        f=project(b)
        common=f.weather.active or f.environment.active
        kind=next((k for k in ('锁定','天气','环境') if matches_field(b,k)),'无')
        names=[f'{x.name} · {x.left}' if x.left else '无' for x in b.sides]
        local='、'.join('甲乙'[i]+'方 '+b.local(i) for i in (0,1) if b.local(i) and not common)
        return [label,*names,kind,common or '无',local or '—']
    rows=[describe('开局',board)]
    b,ok=summon(board,Board(),new,False,only)
    if ok:b,_=shift(b,delta,only)
    rows.append(describe('召唤成功' if ok else '召唤失败',b))
    b,_=shift(b,now,only)
    rows.append(describe('即时调整',b))
    after,old=finish(b,lambda f:end)
    rows.append(describe('回合末',after))
    from timing import ordering_board
    rows.append(describe('下轮排序',ordering_board(after,old)))
    rows.append(describe('自然解除后',after))
    return rows
