"""教材 40–45、63–64、95、101–103。每个效果执行时读取，不缓存后续条件。"""
from audit import KNOWN
from rules215 import EVENTS,FIELDS as OPTIONS,BUFF,validate,ability
from mechanics import integer,damage
from rules28 import WEATHER,ENV,CHART,GODS
from damage_core import adjusted_stats

TYPES=set(CHART)|GODS
FIELDS={'无','天气','环境','锁定',*WEATHER,*ENV}
EXTRA={'lethal','if','basis','range','members','statuses','allow_protected','uses','roll','only_if_present','exclude_ids'}
EXTRA.update(OPTIONS)
HOOKS=(*EVENTS,'亡语','行动后','主动换入','闪避成功','受击前','行动受伤后','威力受击前')
def validate_extra(x):
    validate(x)
    cond=x.get('if',{})
    if not isinstance(cond,dict):raise ValueError('条件须为对象')
    for key,v in cond.items():
        if key.removeprefix('foe_') in ('hp_lt','hp_gt'):integer(v,0,100)
        elif key.removeprefix('foe_') in ('empty_min','empty_slot'):integer(v,0,4 if key.endswith('min') else 3)
        elif key.removeprefix('foe_')=='statuses':
            if not isinstance(v,list) or not v or not set(v)<=KNOWN:raise ValueError('异常条件错误')
        elif key=='burst':
            if type(v)!=bool:raise ValueError('自爆条件错误')
        elif key in ('field','not_field','order_field','local_field'):
            if v not in FIELDS:raise ValueError('场地条件错误')
        elif key in ('form','foe_form'):
            if v not in ('常态','觉醒','狂暴'):raise ValueError('形态条件错误')
        elif key in ('primary','foe_primary','foe_type'):
            if v not in TYPES:raise ValueError('属性条件错误')
        elif key in ('hp_le','hp_ge','foe_hp_le','foe_hp_ge'):integer(v,0,100)
        elif key in ('pp_even','pp_odd','foe_pp_even','foe_pp_odd'):integer(v,0,3)
        elif key in ('first','hit','negative_immune','foe_negative_immune'):
            if type(v)!=bool:raise ValueError('条件开关错误')
        else:raise ValueError('未知条件 '+key)
    op=x['op']
    if 'lethal' in x and (op!='波及' or type(x['lethal'])!=bool):raise ValueError('致死开关仅用于波及')
    for key in ('allow_protected','only_if_present'):
        if key in x and type(x[key])!=bool:raise ValueError('效果开关错误')
    if 'exclude_ids' in x:
        if op not in ('PP','比例删') or not isinstance(x['exclude_ids'],list):raise ValueError('PP排除名单错误')
        for sid in x['exclude_ids']:integer(sid,1,999999)
    if 'members' in x and (op not in ('PP','比例删','强化','重置','倒置','净化负面','奶PP',*BUFF) or x['members'] not in ('场上','场下存活','场下阵亡','场下全体','全队')):
        raise ValueError('PP对象错误')
    if 'statuses' in x and (op not in ('免疫','双免') or not isinstance(x['statuses'],list) or not x['statuses'] or not set(x['statuses'])<=KNOWN):
        raise ValueError('免疫列表错误')
    if 'uses' in x:
        if op not in ('限伤','段减','锁血','提升先手','降低先手','消除克制','消除抵抗'):raise ValueError('效果不支持次数')
        integer(x['uses'],1,999)
    if 'basis' in x and op!='比例删' and not (op=='吸血' and x['basis'] in ('威力输出','固伤实扣','己方场下')) and not (op=='反甲' and x['basis'] in ('输出','实扣','威力输出','固伤输出')) and not (op=='抬血' and x['basis']=='自身上限') and not (op=='复活' and x['basis']=='自爆前') and not (op=='奶PP' and x['basis']=='最大PP') and (op!='固伤' or x['basis'] not in ('理论威力','威力输出','最大精力','当前精力','场下最高物攻')):
        raise ValueError('固伤基数错误')
    if 'range' in x:
        pair=x['range']
        if op!='固伤' or not isinstance(pair,list) or len(pair)!=2:raise ValueError('固伤区间错误')
        integer(pair[1],integer(pair[0],0,65535),65535)
    if 'roll' in x:
        if x.get('basis')!='场下最高物攻':raise ValueError('波动仅用于场下物攻公式')
        integer(x['roll'],80,100)

def matches_field(board,value,side=None):
    a,b=board.sides
    if side is not None:a=b=board.sides[side]
    if value=='无':return a.kind!=b.kind or a.kind in ('无','锁定')
    if value in ('天气','环境','锁定'):return a.kind==b.kind==value
    return a.name==b.name==value

def matches(cast,actor,target,cond):
    g=cast.g
    for raw,want in cond.items():
        foe=raw.startswith('foe_')
        key=raw.removeprefix('foe_')
        side=target if foe else actor
        team=cast.b.teams[side]
        p=team.front
        if key in ('field','not_field','order_field','local_field'):
            board=g.sort_board if key=='order_field' else g.board
            if matches_field(board,want,side if key=='local_field' else None)==(key=='not_field'):return False
        elif key=='first' and (actor==g.first)!=want:return False
        elif key=='hit' and getattr(cast,'out',{}).get('check',{}).get('hit')!=want:return False
        elif key=='form' and g.info(side)[1]['local'].get('form','常态')!=want:return False
        elif key=='primary' and (not p.types or p.types[0]!=want):return False
        elif key=='type' and want not in p.types:return False
        elif key=='negative_immune' and bool(p.immune_down or p.has_buff('免疫负面','双免') or p.locked or p.locks)!=want:return False
        elif key=='hp_lt' and p.hp*100>=p.maximum*want:return False
        elif key=='hp_gt' and p.hp*100<=p.maximum*want:return False
        elif key=='empty_min' and g.pp[side][team.active].count(0)<want:return False
        elif key=='empty_slot' and g.pp[side][team.active][want]:return False
        elif key=='statuses' and not set(want)<=p.ticks.keys():return False
        elif key=='burst' and bool(getattr(cast,'burst',0))!=want:return False
        elif key=='hp_le' and p.hp*100>p.maximum*want:return False
        elif key=='hp_ge' and p.hp*100<p.maximum*want:return False
        elif key.startswith('pp_') and g.pp[side][team.active][want]%2!=int(key=='pp_odd'):return False
    return True

def fixed_amount(cast,x,actor,side):
    n=cast.g.rng.randint(*x['range']) if 'range' in x else x.get('amount',1)
    basis=x.get('basis')
    if not basis:return n
    p=cast.b.teams[side].front
    if basis=='场下最高物攻':
        team=cast.b.teams[actor]
        attack=max((ability(team.members[k],cast.g.spec[actor][k],'攻击')
                    for k in team.bench()),default=0)
        if not attack or not n:return 0
        defense=ability(p,cast.g.info(side)[0],'防御')
        return damage(cast.g.info(actor)[0].level,n,attack,defense,roll=x.get('roll',100))['normal']
    value={'理论威力':getattr(cast,'out',{}).get('theory',0),'威力输出':cast.output,
           '最大精力':p.maximum,'当前精力':p.hp}[basis]
    return value*n//100

def pp_targets(t,mode):
    if mode=='场上':return [t.active]
    return [k for k,p in enumerate(t.members) if mode=='全队' or k!=t.active and
            (mode=='场下全体' or bool(p.hp)==(mode=='场下存活'))]

