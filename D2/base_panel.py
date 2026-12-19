"""P0 六维面板。输入纯配置，不读取数据库、宠物名称、技能或回合状态。"""
from mechanics import integer,stat_steps

STATS=['精力','攻击','防御','魔攻','魔抗','速度']
ATTRS=['hp','attack','defense','magic','resist','speed']
NATURE={x:[0,0] for x in '认真 坦率 实干 害羞 浮躁'.split()}
for up,words in enumerate(('孤僻 固执 调皮 勇敢','大胆 淘气 无虑 悠闲',
                            '保守 稳重 马虎 冷静','沉着 温顺 慎重 狂妄','胆小 急躁 开朗 天真'),1):
    for down,name in zip([k for k in range(1,6) if k!=up],words.split()):
        NATURE[name]=[up,down]
BONDS={'友好':[],'亲密':[0,2],'不弃':[0,4],'形影':[0,1],'灵犀':[0,3]}
GEAR_SLOTS=[
    dict(slot='饰品',items={'永恒时光':[0,120]},subs={'命中':65,'闪避':65,'暴击':25,'抗暴':30}),
    dict(slot='防具',items={'炽焰盔甲':[2,90],'疾风斗篷':[4,90]},subs={'命中':60,'闪避':60,'暴击':21,'抗暴':25}),
    dict(slot='武器',items={'日冕逢辉':[1,90],'月影流光':[3,90]},subs={'命中':60,'闪避':60,'暴击':21,'抗暴':25}),
]


def require(value,message):
    if not value:raise ValueError(message)


def number(n,low,high,label):
    require(type(n) is int and low<=n<=high,f'{label}应为 {low} 至 {high} 的整数')
    return n


def intimacy_points(values):
    require(isinstance(values,list),'亲密加点需为五项数组')
    if len(values)==2:  # 旧版存储两个属性编号，-1 表示空
        selected=[number(x,-1,5,'旧版自选属性') for x in values]
        require(len(set(selected)-{-1})==sum(x!=-1 for x in selected),'旧版自选属性重复')
        return [10*selected.count(i) for i in range(5)]
    require(len(values)==5 and all(type(x) is int and x in (0,10,20) for x in values),
            '亲密加点仅限精力、攻击、防御、魔攻、魔抗，每项可选 0、10 或 20')
    require(sum(values)<=50,'亲密加点总额不能超过 50')
    return values.copy()


def flag(value):
    require(type(value) is bool,'开关需为布尔值')
    return value


def calculate_panel(b):
    require(isinstance(b,dict),'面板配置必须是对象')
    for key in ('level','nature','intimacy','bond','bonus','iv','ev','base','guardian','gear'):
        require(key in b,'面板缺少字段 '+key)
    require(isinstance(b['nature'],str) and isinstance(b['bond'],str) and b['nature'] in NATURE and b['bond'] in BONDS,'性格或亲密关系无效')
    level=b['level']
    require(type(level) is int and level==100,'战斗系统仅使用 100 级宠物')
    intimacy=number(b['intimacy'],0,100,'亲密度')
    require(isinstance(b['gear'],list) and len(b['gear'])==3,'装备槽数量不符')
    chosen=intimacy_points(b['bonus'])
    for key,low,high,label in [('iv',0,31,'天赋'),('ev',0,255,'努力值'),
                                ('guardian',0,50,'守护兽'),('base',1,999,'种族值')]:
        require(isinstance(b[key],list) and len(b[key])==6,'必须填写六项'+label)
        for n in b[key]:number(n,low,high,label)
    require(b['guardian'][5]==0,'守护兽不能增加速度，速度加成必须为 0')
    require(sum(b['ev'])<=510,'努力值合计不能超过 510')
    gear=[0]*6
    hit=dodge=0
    crit_points=anti_crit=0
    for slot,item in zip(GEAR_SLOTS,b['gear']):
        require(isinstance(item,dict) and 'name' in item,'装备格式错误')
        if 'sub' in item:
            require(set(item)<={'name','sub','id','enabled'},'固定装备不能另加属性')
            name_key=item.get('name')
            require(isinstance(name_key,str) and (not name_key or name_key in slot['items']),'装备槽与主属性不匹配')
            sub=item['sub']
            require(isinstance(sub,str) and sub in slot['subs'],'副属性必须四选一')
            integer(item.get('id',0))
            if not flag(item.get('enabled',True)) or not name_key:continue
            k,n=slot['items'][name_key]
            gear[k]+=n
            points=slot['subs'][sub]
            if sub=='命中':hit+=points
            elif sub=='闪避':dodge+=points
            elif sub=='暴击':crit_points+=points
            else:anti_crit+=points
            continue
        # D2.11.1 及以前的手填装备保留原值，换装时转为固定预设。
        require(isinstance(item['name'],str) and len(item['name'])<=32,'装备名称最长 32 字')
        require(isinstance(item.get('stats'),list) and len(item['stats'])==6 and 'hit' in item and 'dodge' in item,'装备属性不完整')
        integer(item.get('id',0))
        for n in item['stats']+[item['hit'],item['dodge']]:number(n,0,999,'装备属性')
        if not flag(item.get('enabled',True)):continue
        for k,n in enumerate(item['stats']):gear[k]+=number(n,0,999,'装备属性')
        hit+=number(item['hit'],0,999,'装备命中')
        dodge+=number(item['dodge'],0,999,'装备闪避')
    assigned=chosen+[0] if intimacy==100 else [0]*6
    relationship=[10 if intimacy==100 and i in BONDS[b['bond']] else 0 for i in range(6)]
    bonus=[x+y for x,y in zip(assigned,relationship)]
    up,down=NATURE[b['nature']]
    factors=[100+10*((k==up)-(k==down)) for k in range(6)]
    calculations=[stat_steps(b['base'][k],b['iv'][k],b['ev'][k],level,hp=k==0,bond=bonus[k],
                 nature=factors[k]) for k in range(6)]
    bag=[row['bag'] for row in calculations]
    awake=flag(b.get('awake',True))
    blood=b.get('blood',[0]*6)
    require(isinstance(blood,list) and len(blood)==6,'血脉加值需要六项')
    for x in blood:integer(x,0,999)
    applied=blood.copy() if awake else [0]*6
    values=[sum(row) for row in zip(bag,gear,b['guardian'],applied)]
    for i,row in enumerate(calculations):
        row.update(stat=STATS[i],assigned=assigned[i],relationship=relationship[i],
                   gear=gear[i],guardian=b['guardian'][i],blood=applied[i],battle=values[i])
    return dict(bag=bag,gear_crit=crit_points,gear_anti_crit=anti_crit,values=values,
                bonus=bonus,gear=gear,factors=factors,hit=hit,dodge=dodge,steps=calculations)

