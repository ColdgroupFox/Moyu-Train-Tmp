"""D2.14 共享效果。校验及计算均无回合推进入口。"""
from dataclasses import replace
from effects import Board,Ground
from field_core import duration,finish
from rules28 import WEATHER,ENV,CHART,GODS,ground,summon,project
from audit import KNOWN
from mechanics import integer,pp_change

NOW={'缩短场效','延长场效'}
CLOCK={'召唤延长','召唤缩短','结算延长','结算缩短'}
TIMED=CLOCK|{'提升速度','修改属性','限伤转怒','跟随回血','异常反弹'}
EXTRA_OPS=TIMED|NOW|{'比例删','化奶'}


def validate_extension(x):
    op=x['op']
    key=x.get('key','全部')
    if op in CLOCK|NOW and key not in ('全部','天气','环境',*WEATHER,*ENV):
        raise ValueError('场效须指定场地名、天气、环境或全部')
    if op=='修改属性':
        if key not in set(CHART)|GODS:raise ValueError('修改属性须指定计算系别')
        if x.get('scope','技能') not in ('技能','宠物'):raise ValueError('修改属性范围错误')
    if op=='异常反弹' and key!='全部' and key not in KNOWN:raise ValueError('异常反弹名称错误')
    if op=='比例删' and x.get('basis','最大PP') not in ('最大PP','剩余PP'):raise ValueError('比例删基数错误')
    if op=='化奶' and x.get('target','自身')!='自身':raise ValueError('化奶仅回收己方阵亡队友的 PP')
    if op in ('化奶','比例删') and 'amount' not in x:raise ValueError('须填写数值')
    if op=='限伤转怒' and ('key' in x and (not isinstance(key,str) or not 1<=len(key)<=32)):
        raise ValueError('怒气标记名称错误')
    integer(x.get('amount',1),1,100 if op=='比例删' else 65535)


def register(p,x,src):
    op=x['op']
    key=x.get('key','怒气' if op=='限伤转怒' else '全部')
    n=x.get('amount',100 if op in ('跟随回血','限伤转怒') else 1)
    if op=='修改属性':
        op+=x.get('scope','技能')
        n=key
        key='全部'
    p.modify(src,op,key,n,x.get('duration',1))


def relation_types(user,victim,element):
    attack=user.rates('修改属性技能')
    defense=victim.rates('修改属性宠物')
    return (attack[-1] if attack else element,(defense[-1],) if defense else victim.types)


def matches_ground(key,field):
    return field.kind in ('天气','环境') and key in ('全部',field.kind,field.name)


def clock_delta(p,f,phase):
    return sum(n if op==phase+'延长' else -n
               for op,key,n,_ in p.modifiers.values()
               if op in (phase+'延长',phase+'缩短') and matches_ground(key,f))


def resize(f,n):
    return replace(f,left=min(999,n)) if n>0 else Ground()


def notify_board_change(g,old_board,reason):
    if old_board==g.board or not hasattr(g,'info'):return
    if hasattr(g,'sync_enhanced_fields'):
        g.sync_enhanced_fields()
    elif hasattr(g,'enhanced_field') and g.enhanced_field and g.common_field()!=g.enhanced_field:
        g.enhanced_field=''
    import pets
    for side in (0,1):
        pet,mem=g.info(side)
        pl=pets.get_plugin(pet.name)
        if pl is not None:pl.on_board_change(g,side,pet,mem,old_board,g.board,reason)


def clear_board(g,policy,only=None,*,actor=0,exclude=()):
    old_board=g.board
    g.board=g.board.clear(policy,only,actor=actor,exclude=exclude)
    changed=g.board!=old_board
    if changed:
        g.expired=g.expired.clear('无条件',only)
        g.fields=project(g.board)
        notify_board_change(g,old_board,'clear')
    else:
        g.fields=project(g.board)
    return changed


def adjust_board(g,key,delta,only=None):
    from field_core import shift
    old_board=g.board
    g.board,changed=shift(g.board,delta,only,lambda f:matches_ground(key,f))
    for i in changed:g.expired=g.expired.clear('无条件',i)
    g.fields=project(g.board)
    if delta<0:notify_board_change(g,old_board,'clear')
    return changed


def cast_ground(g,actor,name,count,first,only=None,*,force=False):
    old_board=g.board
    new=ground(name,count)
    # 先验证跨类别覆盖和锁定，避免缩短到零时误清异类或锁定。
    board,ok=summon(g.board,g.expired,new,first,only,force=force)
    if not ok:return False
    n=duration(count,clock_delta(g.battle.teams[actor].front,new,'召唤'))
    g.board=Board(tuple(resize(f,n) if only in (None,i) else f for i,f in enumerate(board.sides)))
    g.expired=g.expired.clear('无条件',only)
    g.fields=project(g.board)
    notify_board_change(g,old_board,'cast')
    return True


def finish_board(g):
    # 结算修正来自场上持有者，每个来源在每个匹配侧只算一次。
    return finish(g.board,lambda f:sum(clock_delta(t.front,f,'结算') for t in g.battle.teams))


def follow_heal(g,i,gain):
    other=g.battle.teams[1-i].front
    rate=sum(other.rates('跟随回血'))
    if gain>0 and rate and other.hp:
        return g.heal(1-i,gain*rate//100,'跟随回血')
    return 0


def percent_delete(g,i,x,indices):
    removed={}
    for member in indices:
        pp=g.pp[i][member]
        before=pp[:]
        slots=range(len(pp)) if x.get('all_slots') else [x.get('slot',0)]
        g.change_pp(i,-x['amount'],basis=x.get('basis','最大PP'),slots=slots,member=member,
                    allow_protected=x.get('allow_protected',False),exclude_ids=x.get('exclude_ids',()))
        for k in slots:
            removed[f'{member}/{k}']=before[k]-pp[k]
    return removed


def recycle(g,i,x):
    # 按队伍槽、技能格顺序回收。只有接收槽实际增加时才结清相等的供给。
    team=g.battle.teams[i]
    k=x.get('slot',0)
    dest=g.pp[i][team.active]
    before=dest[k]
    budget=min(x['amount'],g.spec[i][team.active].skills[k].pp-before)
    donors=[]
    for j,p in enumerate(team.members):
        if p.hp or j==team.active:continue
        pp=g.pp[i][j]
        if 2*sum(pp)<=sum(s.pp for s in g.spec[i][j].skills):continue
        for index,value in enumerate(pp):
            if not value or not budget:continue
            g.change_pp(i,-min(value,budget),slots=[index],member=j,
                        allow_protected=x.get('allow_protected',False))
            spent=value-pp[index]
            if spent:
                donors.append((j,index,spent))
                budget-=spent
    total=sum(n for _,_,n in donors)
    if total:g.change_pp(i,total,member=team.active,slots=[k],own=True,
                         allow_protected=x.get('allow_protected',False))
    gain=dest[k]-before
    refund=total-gain
    for j,index,n in reversed(donors):
        back=min(n,refund)
        row=g.pp[i][j]
        row[index]=pp_change(row[index],g.spec[i][j].skills[index].pp,back).after
        if back and getattr(g,'pp_book',None) is not None:
            g.pp_book.sync(i,j,row,'回收退还')
        refund-=back
    return dict(slot=k,gain=gain)

