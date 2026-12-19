"""P3 精力数值层。纯函数只读输入，不消费锁血次数或触发被动。"""
from mechanics import hp_change,integer

EXEMPT=('药剂','伤害转治疗','寄生','场下')
SOURCES=EXEMPT+('技能','吸血','复活','真实回血','跟随回血','场地')

def damage_budget(current,limited,keep=0):
    """转移和倒置在外层分流。普通伤害先分清溢出与保留精力。"""
    integer(current)
    integer(limited)
    integer(keep,0,current)
    within=min(current,limited)
    payable=min(current-keep,within)
    return dict(overkill=limited-within,kept=within-payable,payable=payable)

def damage_share(record,basis,percent):
    """按已裁定的基数取整，显示数字和带符号净变化永不参与。"""
    key={'输出':'output','实扣':'hp_loss','威力输出':'power_output',
         '固伤输出':'fixed_output','固伤实扣':'fixed_loss'}[basis]
    return integer(record.get(key,0))*integer(percent)//100

def split_loss(power,fixed,loss):
    """混合段暂按固伤优先分摊。保留原始分量，供反甲和复算使用。"""
    integer(power)
    integer(fixed)
    integer(loss)
    fixed_loss=min(fixed,loss) if power else loss
    return dict(power_output=power,fixed_output=fixed,fixed_loss=fixed_loss,
                power_loss=loss-fixed_loss,
                mixed_estimate=bool(power and fixed and loss and loss!=power+fixed))

def mitigation(output,shield,*,override=None,percent=100,multipliers=(),block=0,bypass=False,cap=None):
    integer(output)
    integer(shield)
    direct=output if override is None else integer(override)
    scaled=direct*integer(percent)//100
    for rate in multipliers:
        scaled=scaled*integer(rate)//100
    blocked=max(0,scaled-integer(block))
    absorbed=0 if bypass else min(shield,blocked)
    left=blocked-absorbed
    limited=left if cap is None else min(integer(cap),left)
    return dict(output=output,direct=direct,scaled=scaled,after_block=blocked,
                absorbed=absorbed,after_shield=left,limited=limited)

def recovery(current,maximum,amount,*,source='技能',blocked=False,reversed=False,
             up=0,down=0,chain=0,flat=0,flat_floor=0,ceiling=100,environment=None):
    """返回有符号变化与分步明细。ceiling 是允许回复到的百分比。"""
    integer(amount)
    if source not in SOURCES:raise ValueError(source)
    limit=maximum
    rate=1000000
    if source in EXEMPT:
        value,reason=amount,'直接回复'
    elif blocked:
        value,reason=0,'禁疗'
    elif source=='真实回血':
        value,reason=amount,source
    elif reversed:
        value,reason=-amount,'毒奶'
    else:
        rate=(100+integer(up))*max(0,100-integer(down))*(100-integer(chain,0,100))
        if environment is not None:rate=integer(environment)*10000
        raw_val=amount*rate//1000000+flat
        value=max(flat_floor,raw_val) if (amount>0 and flat<0 and flat_floor>0) else max(0,raw_val)
        limit=maximum*integer(ceiling,0,100)//100
        reason='常规回复'
    allowed=min(value,max(0,limit-current))
    change=hp_change(current,maximum,allowed)
    return dict(before=current,requested=amount,adjusted=value,ceiling=limit,
                actual=change.actual,after=change.after,reason=reason,rate=rate,
                overflow=max(0,current+value-maximum) if current and reason=='常规回复' else 0,
                ceiling_overflow=max(0,current+value-limit) if current and reason=='常规回复' else 0)

def worksheet(maximum,settings):
    """相同起点的独立算例，永不修改对局。"""
    def read(key,default,high=65535):
        return integer(settings.get(key,default),0,high)
    hp=read('current',maximum,maximum)
    amount=read('amount',100)
    shield=read('shield',0)
    floor=read('floor',0)
    row=mitigation(amount,shield,cap=read('cap',65535))
    loss=hp_change(hp,maximum,-row['limited'],floor=floor)
    rows=[dict(source='普通受伤',before=hp,actual=loss.actual,after=loss.after,
               note=f"护盾吸收 {row['absorbed']}，限伤后 {row['limited']}，锁血保留 {min(hp,row['limited'])+loss.actual}")]
    direct=hp_change(hp,maximum,-amount)
    rows.append(dict(source='真实伤害',before=hp,actual=direct.actual,after=direct.after,note='跳过盾、限伤和锁血'))
    for label,options in [('技能回复',{}),('毒奶',dict(reversed=True)),('禁疗',dict(blocked=True)),
                          ('真实回血',dict(source='真实回血')),('场下抬血',dict(source='场下'))]:
        h=recovery(hp,maximum,amount,up=read('up',0),down=read('down',0),
                   ceiling=read('ceiling',100,100),**options)
        note=f"修正量 {h['adjusted']}，回复上限 {h['ceiling']}" if not options else h['reason']
        rows.append(dict(source=label,before=hp,actual=h['actual'],after=h['after'],note=note))
    if hp==0:
        change=hp_change(hp,maximum,amount,revive=True)
        rows.append(dict(source='场下复活',before=hp,actual=change.actual,after=change.after,note='仅阵亡替补'))
    return rows
