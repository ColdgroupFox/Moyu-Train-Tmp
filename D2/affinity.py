"""P1 基础相克。只接受属性、倍率和已确定的修正，不读取宠物脚本或战斗状态。"""
from fractions import Fraction as F
from dataclasses import dataclass

GODS={'神火','神草','神水'}
# 行为进攻属性。论坛 tid=158387 一楼攻防数据，冲突格见 P1 审阅稿。
CHART={
 '普通':('', '石 机械'), '火':('草 冰 虫 机械','水 石 龙'),
 '水':('火 土 石','草 龙'), '电':('水 翼','电 草 龙'),
 '草':('水 土 石','草 火 翼 毒 虫 龙 机械'), '冰':('草 土 翼 龙','火 水 冰 机械'),
 '武':('普通 冰 石 恶魔 机械','毒 翼 萌 虫'), '毒':('草','毒 土 石 幽灵'),
 '土':('火 电 毒 石 机械','草 虫'), '翼':('草 武 虫','电 石 机械'),
 '萌':('武 毒','萌 机械'), '虫':('草 萌 恶魔','火 武 毒 翼 幽灵 机械'),
 '石':('火 冰 翼 虫','武 土 机械'), '幽灵':('萌 幽灵','恶魔 机械'),
 '龙':('龙','机械'), '恶魔':('萌 幽灵','武 恶魔 机械'),
 '机械':('冰 石','火 水 电 机械'), '光':('','')
}

ELEMENTS=tuple(CHART)+('神火','神水','神草')
CYCLE={'神火':'神草','神草':'神水','神水':'神火'}
RATIOS=(F(1,3),F(1,2),F(1),F(2),F(3))
LABELS={F(1,3):'强力抵抗',F(1,2):'抵抗',F(1):'普通',F(2):'克制',F(3):'双重克制'}
TABLE={a:{d:int(d in plus.split())-int(d in minus.split()) for d in CHART}
       for a,(plus,minus) in CHART.items()}

@dataclass(frozen=True)
class Result:
    element:str
    types:tuple
    base:F
    multiplier:F
    steps:tuple
    consumed:str=''

    def report(self):
        return dict(element=self.element,types=list(self.types),base=str(self.base),
                    multiplier=str(self.multiplier),label=LABELS[self.multiplier],
                    steps=[dict(rule=k,value=str(v)) for k,v in self.steps])

def check_types(element,types):
    if not isinstance(element,str) or element not in ELEMENTS:raise ValueError('未知技能属性')
    if not isinstance(types,(list,tuple)) or not 1<=len(types)<=2 or any(
        not isinstance(t,str) or t not in ELEMENTS for t in types) or len(set(types))!=len(types):
        raise ValueError('防守方需要一至两个不重复的有效属性')

def calculate(element,types,*,reverse=False,force=False,resist=False,neutral=False,
              deny_effective=False,early_force=False,convert_effective=False,
              paradise=False,lost=False,immune=False,cancel_effective=False,cancel_resist=False,
              hp_cancel_effective=False,hp_cancel_resist=False,fixed=False,allow_god_effective=False,
              step_up=0):
    check_types(element,types)
    types=tuple(types)
    if fixed:return Result(element,types,F(1),F(1),(('公式固伤跳过相克',F(1)),))
    gods=GODS.intersection(types)
    ordinary=element not in GODS and not gods
    if element in GODS:
        if gods:
            score=sum((CYCLE[element]==t)-(CYCLE[t]==element) for t in gods)
            base=RATIOS[score+2]
            reason='神系循环'
        else:
            base=F(2)
            reason='神系对非神系'
    else:
        scores=[TABLE[element][t.removeprefix('神')] for t in types]
        score=sum(min(0,n) if t in GODS else n for t,n in zip(types,scores))
        if gods:score=min(score,0)
        base=RATIOS[score+2]
        reason='神系防守' if gods else '、'.join(t+format(n,'+d') for t,n in zip(types,scores))
    steps=[(reason,base)]
    m=base
    used=''
    def apply(rule,value):
        nonlocal m
        m=F(value)
        steps.append((rule,m))
    if early_force and ordinary:apply('普通强制克制',2)
    if reverse and (ordinary or (allow_god_effective and element not in GODS)):apply('相克反转',1/m)
    if neutral or lost:apply('中和' if neutral else '失去属性',1)
    if convert_effective and m>1 and element not in GODS:apply('非神系克制转抵抗',F(1,2))
    if resist:apply('必定抵抗',F(1,2))
    if step_up and not (neutral or lost):
        idx=min(len(RATIOS)-1,RATIOS.index(m)+step_up)
        if RATIOS[idx]!=m:
            apply(f'克制进阶+{step_up}',RATIOS[idx])
    if force:apply('特殊强制克制',2)
    if deny_effective and m>1:apply('禁止克制',1)
    if immune:apply('免疫属性相克',1)
    if paradise and element=='萌' and m<1:apply('乐园',1)
    if m>1 and cancel_effective:used='消除克制'
    if m<1 and cancel_resist:used='消除抵抗'
    if used:apply(used,1)
    if (m>1 and hp_cancel_effective) or (m<1 and hp_cancel_resist):apply('精力条件消除',1)
    return Result(element,types,base,m,tuple(steps),used)

def relation(element,types,**options):
    """保留 D2.16 调用。force 专指可穿星云的特例。"""
    return calculate(element,types,**options).multiplier

def resistance_table(types):
    rows=[]
    for element in ELEMENTS:
        normal=calculate(element,types)
        nebula=calculate(element,types,reverse=True)
        rows.append(dict(**normal.report(),nebula=str(nebula.multiplier)))
    return rows

