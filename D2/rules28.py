"""第 42–98 页。计算使用整数和有理数，界面显示与扣血分离。"""
from fractions import Fraction as F
from math import ceil
from mechanics import integer,GODS,CHART,relation,pp_cost
from effects import Ground,Board
from audit import Fields,received

WEATHER='暴晒 阴雨 冰雹 雷暴 疾风 圣光 血月 迷雾 陨石 星云 曙光'.split()
ENV='暗黑城 梦境 瘴气 沃土 龙阵 化境 迷宫 铁壁 芬芳 海市蜃楼 风林火山 乐园'.split()

def ground(name='',turns=0):
    if not isinstance(name,str):raise ValueError('场地名须为字符串')
    integer(turns,0,999)
    if not name and not turns:return Ground()
    kind='天气' if name in WEATHER else '环境' if name in ENV else '锁定' if name=='锁定' else None
    if kind is None:raise ValueError('场地名称错误')
    return Ground(kind,name,integer(turns,1,999))

def project(board):
    a,b=board.sides
    if (a.kind,a.name)!=(b.kind,b.name):return Fields()
    return Board((a,a) if a.left<=b.left else (b,b)).common()

def summon(board,expired,new,first,only=None,*,force=False):
    if only is not None:integer(only,0,1)
    if new.kind=='无':raise ValueError('不能召唤空场')
    indices=(0,1) if only is None else (only,)
    # 已到期的场地仅参与排序。自然解除之后只检查当前仍生效的各侧场地。
    if force:
        if any(board.sides[i].kind=='锁定' for i in indices):
            return board,False
        return board.clear('无条件',only).cast(new,only),True
    result=board.cast(new,only)
    return result,result is not board

def end_board(board):
    from field_core import finish
    return finish(board,lambda f:0)

def field_damage(n,field,element,source,target,*,physical=False,effective=False,first=False,power=True):
    if not power:return n
    rates={'暴晒':{'火':140,'神火':120,'水':60,'神水':80},
           '阴雨':{'水':140,'神水':120,'火':60,'神火':80},
           '冰雹':{'冰':150},'雷暴':{'电':135},'圣光':{'光':200},
           '血月':{'恶魔':130},'陨石':{'石':150}}
    rate=rates.get(field,{}).get(element,100)
    n=(n*rate+99)//100 if rate<100 else n*rate//100
    if field=='瘴气' and '毒' in source.types and {'中毒','剧毒'}&target.ticks.keys():n=n*130//100
    t=target.types
    if field=='圣光' and '光' in t and element not in GODS:return n//2
    if field=='陨石' and '石' in t and physical:return n//2
    if field=='铁壁' and '机械' in t and effective:return n//2
    if field=='迷宫' and '虫' in t and not physical:return (n+1)//2
    if field=='芬芳':
        if '神草' in t:return (n*70+99)//100
        if '草' in t:return (n+1)//2
    if field=='暗黑城' and '恶魔' in t:return (n*75+99)//100
    if field=='沃土' and '土' in t:return n*80//100
    if field=='化境' and '武' in t:return n*75//100
    return n

def thaw(target,attacker):
    from status_core import release_on_hit,remove
    mod=attacker.rates('修改属性宠物') if hasattr(attacker,'rates') else ()
    types=(mod[-1],) if mod else attacker.types
    k=release_on_hit(target,types)
    return [k] if k and remove(target,k) else []

def default_rules():
    return dict(crit=6.094,crit_step=0.0842,crit_grades=[150,200],crit_bonus=0,wake=[33,50],field='',rounds=0,
                order=[0,1],potions=[],escape=False)

def critical_percent(rate,grade,*,attack=0,resistance=0,step=0.0842,grades=(150,200),force=False,immune=False):
    # 百分点。初始 20 点已包含在 6.094 中，抗暴只抵消装备部分。
    if force:return F(100)
    if immune:return F(0)
    net=max(0,attack-resistance)
    mult=(100,*grades)[integer(grade,0,2)]
    return min(F(100),(F(str(rate))+net*F(str(step)))*mult/100)


def critical(rate,grade,rng,**options):
    chance=critical_percent(rate,grade,**options)
    probability=chance/100
    hit=chance==100 or bool(chance and rng.randrange(probability.denominator)<probability.numerator)
    return float(chance),hit

def display(amount,parts=1):
    piece=ceil(F(integer(amount),integer(parts,1,255)))
    return [(piece+32768)%65536-32768]*parts

def delta_display(change,parts=1):
    sign=-1 if change<0 else 1
    value=sign*ceil(F(integer(abs(change)),integer(parts,1,255)))
    return [(value+32768)%65536-32768]*parts

def take(team,amount,*,power=False,hidden=False,bypass=False,cap=None,extra=0,rescue=None,enemy=False,attacker=None,mercy=False,gale=False,cap_keep=0,cap_keep_min=None,force_convert=False,step6=None):
    """同一伤害段只走一次格挡、护盾和限伤。分段由施放方逐段调用。"""
    p=team.front
    d=p.defence
    base=0 if hidden else amount
    total=base+(first_output(extra,attacker,p,False) if extra else 0)
    target=d.get('transfer')
    transfer=team.members[target] if target in team.bench() else None
    if 'cap' in d:cap=min(cap,d['cap']) if cap is not None else d['cap']
    from rules215 import active,spend,received_rates
    blocks=active(p,'段减')
    static=d.get('block',0)
    multipliers=received_rates(p)+([115] if gale else [])
    result=received(p,total,percent=d.get('percent',100),multipliers=multipliers,
                    block=static+sum(x.get('amount',1) for x in blocks),
                    override=d.get('override') if total else None,
                    bypass=bypass,cap=cap,transfer=transfer,rescue=rescue,
                    keep=int(bool(mercy and bypass and p.shield and p.hp and not transfer)),
                    cap_keep=cap_keep,cap_keep_min=cap_keep_min,
                    convert=(100 if force_convert else d.get('convert_percent',100 if d.get('convert') else None)) if enemy else None,
                    step6=step6)
    remaining=result['scaled']-static
    for x in sorted(blocks,key=lambda x:'uses' in x):
        if remaining<=0:break
        remaining-=x.get('amount',1)
        spend(p,[x])
    if not power and not transfer and result['limited'] and not p.hp and p.protect_after_reversal():
        result.update(hp=1,hp_delta=1,restored_to_one=True)
    result['capped']=cap is not None and result['after_shield']>cap
    linked=d.get('chain_target')
    if enemy and transfer is None and linked in team.bench() and result['hp_loss']:
        result['chain']=linked_splash(team,linked,result['hp_loss']*d.get('chain_percent',25)//100)
    return result

def linked_splash(team,k,n):
    reduction=team.front.defence.get('splash_reduction',0)
    result=team.bench_damage(n*(100-reduction)//100,targets=[k])
    result['splash']=True
    return result

def first_output(n,attacker,defender,power,*,trace=None):
    from rules215 import scale_damage
    from damage_core import percent
    n=scale_damage(n,attacker,defender,power,trace=trace)
    kind='power' if power else 'fixed'
    if attacker is not None:n=percent(n,attacker.defence.get('out_percent',100),'输出百分比',trace)
    n=percent(n,defender.defence.get(kind+'_percent',100),'分类百分比',trace)
    result=max(0,n-defender.defence.get(kind+'_block',0))
    if trace is not None:trace.append(dict(step='分类段减',before=n,after=result))
    return result

def cost_pp(values,percent):
    integer(percent,0,100)
    changes=[pp_cost(v,v*percent//100) for v in values]
    values[:]=[change.after for change in changes]

def recover_pet(p,values,enemy,heal,on_recovery=None):
    done=[]
    while p.pending and p.hp and (enemy or p.pending[0]['immediate']):
        item=p.pending.pop(0)
        net=heal(item['hp'])
        cost_pp(values,item['pp'])
        done.append(dict(recovery=net,pp_percent=item['pp']))
        if on_recovery:on_recovery(done[-1])
    return done

