"""P8.3 选招时冻结威力伤害区间，随后用原始帧评分。"""
import argparse
import csv
from collections import Counter
from pathlib import Path
from types import SimpleNamespace as NS

import replay_p81 as p
from affinity import calculate
from damage_core import formula,actual_power,power_output,share_plan
from mechanics import boosted,stat,integer
from rules28 import ENV,WEATHER
from audit import Subject
from rules215 import attach,active,validate,skill_affinity


def catalog():
    with (p.source.ROOT.parent/'output/skills.csv').open(encoding='utf-8-sig') as f:
        return {(int(r['pet_id']),int(r['skill_id'])):r for r in csv.DictReader(f)
                if r['pet_id'] and r['skill_id']}


# 按 skills.csv 的 property_id 排列，界面元素列表的神系顺序不同。
ELEMENTS='普通 火 水 电 草 冰 武 毒 土 翼 萌 虫 石 幽灵 龙 恶魔 机械 光 神火 神草 神水'.split()


def types(pet):
    codes=[int(i) for i in pet['types'].split(',')]
    if not all(1<=i<=len(ELEMENTS) for i in codes):raise ValueError('属性编号越界')
    return tuple(ELEMENTS[i-1] for i in codes)


def predict(view,panel,requests,pets,skills,*,power_pct=100,legacy=False):
    ids={(e['slot'],e['skillId']) for e in requests}
    if len(ids)!=1:return '无唯一选招'
    slot,sid=ids.pop()
    a,b=view['clientOwn'],view['clientRival']
    if not a or not b or slot!=a['index']:return '前排不明'
    s=skills.get((a['id'],sid))
    if not s:return '缺少技能'
    if not s['power'] or int(s['power'])<=0:return '无基础威力'
    if not s['kind'].endswith(('物理','魔法')):return '类别未知'
    if a['id'] not in pets or b['id'] not in pets:return '缺种族'
    magic=s['kind'].endswith('魔法')
    pet=panel.get((slot,a['id']))
    key='panelMagic' if magic else 'panelAttack'
    if not pet or not pet.get(key) or any(pet.get(k) is None for k in p.source.FIELDS):return '缺面板'
    gear={v[0][3 if magic else 1] for v in p.source.panel_options(pet,pets[a['id']])}
    if not gear:return '面板无法解释'
    field=view['clientField']
    name=(field['name'] or '').removesuffix('天气').removesuffix('环境') if field['visible'] else ''
    if field['visible'] and name not in WEATHER+ENV:return '场地未知'
    if name in ('疾风','瘴气') and (name=='疾风' or '毒' in types(pets[a['id']])):
        return '场地条件不明'
    src=Subject(1,1,types=types(pets[a['id']]))
    dst=Subject(1,1,types=types(pets[b['id']]))
    # 明示假设，禁止从本轮结果反推输入。兼容旧整数百分比。
    case=power_pct if isinstance(power_pct,dict) else {'攻方':[dict(op='威力倍率',amount=power_pct)]}
    if set(case)-{'攻方','守方','层数','攻阶变化','防阶变化','有分摊目标'}:raise ValueError('未知试算参数')
    for side,actor,allowed in [('攻方',src,{'威力倍率','威力提升','威力降低','增伤','虚弱'}),
                               ('守方',dst,{'减伤','易伤','伤害分摊'})]:
        for index,x in enumerate(case.get(side,[])):
            if x['op'] not in allowed:raise ValueError('不支持的试算修正')
            validate(x)
            attach(actor,x,str(index))
    if type(case.get('有分摊目标',False))!=bool:raise ValueError('分摊目标须为布尔值')
    element=s['kind'].split('系')[0]
    skill=NS(magic=magic,fixed_formula=False,element=element,early_force=False)
    relation=(calculate(element,dst.types) if legacy else skill_affinity(src,dst,skill,name)).multiplier
    atk_stage=a['stages'][2 if magic else 0]
    def_stage=b['stages'][3 if magic else 1]
    atk_stage=max(-6,min(6,atk_stage+integer(case.get('攻阶变化',0),-12,12)))
    def_stage=max(-6,min(6,def_stage+integer(case.get('防阶变化',0),-12,12)))
    # 假设双方守护兽 +50。已计入的武器不可重复加成。
    off=[boosted(pet[key]+50+x,atk_stage) for x in (0,90-min(gear))]
    base=int(pets[b['id']]['md' if magic else 'def'])
    defense=[boosted(stat(base,iv,ev,100,nature=n,bond=bond,gear=g,guardian=50),def_stage)
             for iv,ev,n,bond,g in [(0,0,90,0,0),(31,252,110,30,90)]]
    power=actual_power(int(s['power']),src,lambda k:integer(case.get('层数',{}).get(k,0)))['result']
    if not power:return '实际威力为零'
    from rules215 import received_rates
    def span(crit):
        values=[]
        for i,roll in enumerate((80,100)):
            v=formula(skill,100,power,(off[i],defense[1-i]),relation,roll,crit)['result']
            v=power_output(v,100,name,element,src,dst,physical=not magic,effective=relation>1,first=False)['output']
            for rate in received_rates(dst):v=v*rate//100
            if case.get('有分摊目标'):
                for x in active(dst,'伤害分摊','威力'):
                    v=share_plan(v,x['amount'],x.get('portion',100),[0],x.get('distribution','均分'))['after']
            values.append(v)
        return values
    lo,hi=span(False)
    cl,ch=span(True)
    return dict(技能=sid,名称=s['skill'],己格=slot,敌格=b['index'],对手=b['id'],前血=b['hp'],
                威力=power,属性=element,类别='魔法' if magic else '物理',倍率=str(relation),
                场地=name,攻击下限=str(off[0]),攻击上限=str(off[1]),防御下限=str(defense[0]),
                防御上限=str(defense[1]),普通下限=lo,普通上限=hi,暴击下限=cl,暴击上限=ch)


def _before_rival_replacement(ready, view, ack):
    """补位快照可能晚于本轮付费。只还原同一前排、同一技能在 ready 的 PP。"""
    if not ready or not view or not ack or view.get('phase') != 'switch':
        return view
    a, b = ready.get('clientOwn') or {}, view.get('clientOwn') or {}
    if not a.get('id') or a.get('id') != b.get('id') or a.get('index') != b.get('index') or b.get('index') != ack.get('slot'):
        return view
    pos = (ack.get('skillSlot') or 0) - 1
    old, new = a.get('skills') or [], b.get('skills') or []
    if not 0 <= pos < min(len(old), len(new)):
        return view
    x, y = old[pos], new[pos]
    if (x.get('id') != y.get('id') or not isinstance(x.get('pp'), int)
            or not isinstance(y.get('pp'), int) or y['pp'] != ack.get('ppLeft') or x['pp'] <= y['pp']):
        return view
    skills = list(new)
    skills[pos] = dict(y, pp=x['pp'])
    return dict(view, clientOwn=dict(b, skills=skills))


def contexts(data,m):
    opening=data['events'][0]
    panel=opening.get('panel') or {}
    own={p.source.identity(v):v for v in panel.get('pets',[]) if panel.get('fresh') and v['matched']}
    # 不读取 result 中的数值，缺少本轮前态时拒绝复用更早的快照。
    views={}
    before_switch={}
    ready=pre=opening
    for e in data['events'][1:]:
        if e['phase']=='result':
            views[e['resultRound']]=pre
            before_switch[e['resultRound']]=ready
            pre=ready=None
        elif e['phase'] in ('team','switch','ready') and e.get('clientOwn') and e.get('clientRival'):
            pre=e
            if e['phase']=='ready':
                ready=e
    requests=[]
    paid=replacement=None
    for event in m['events']:
        if event['kind']=='request' and event['skillType']==1:requests.append(event)
        if event['kind']=='request':
            paid=replacement=None
        elif event['kind']=='ack' and event.get('code')==0 and event.get('requestType')==1:
            paid=event
        elif event['kind']=='switch' and event.get('side')=='rival' and paid:
            replacement=paid
        if event['kind']!='settlement':continue
        n=event['round']
        view=_before_rival_replacement(before_switch.get(n), views.get(n), replacement)
        paid=replacement=None
        yield n,view,own,requests
        requests=[]


def freeze(j,data,m,pets,skills,*,scenario=None,legacy=False):
    for n,view,own,requests in contexts(data,m):
        pct=(scenario or {}).get((j,n),100)
        value=predict(view,own,requests,pets,skills,power_pct=pct,legacy=legacy) if view else '缺前态'
        yield dict(局=j,回合=n),value


def score(x,event,*,refresh_id=None):
    actions=[b for b in event['blocks'] if b['kind']=='action']
    same=[b for b in actions if b['actor']['side']=='self' and b['actor']['slot']==x['己格']
          and b['skillId']==x['技能'] and b['skillType']==1]
    if len(same)!=1:return '同技动作不唯一'
    b=same[0]
    if b['miss']:return '未命中'
    if any(a['skillType']==2 for a in actions):return '换位'
    if any(a['weather'] and (refresh_id in (None,0,100) or a['weather']!=refresh_id)
           for a in actions if a['block']<=b['block']):return '场地写入'
    impacts=[i for i in b['impacts'] if i['side']=='rival' and i['slot']==x['敌格'] and i['hpObserved']]
    losses=[i for i in impacts if i['hpDelta']<0]
    if not losses:return '无可见扣血'
    if len(losses)!=1 or losses[0]['hits']!=1:return '多段或复合'
    i=losses[0]
    if not i['hpLeft']:return '归零截断'
    if i['hpLeft']-i['hpDelta']!=x['前血']:return '受击前血量变化'
    if b['critical'] not in (0,1):return '暴击标识未知'
    k='暴击' if b['critical'] else '普通'
    lo,hi=x[k+'下限'],x[k+'上限']
    loss=-i['hpDelta']
    return dict(分支=k,下限=lo,上限=hi,宽度=hi-lo,实际扣血=loss,
                结果='偏低' if loss<lo else '偏高' if loss>hi else '区间内',
                首个主动块=b==next(a for a in actions if a['skillType']==1))


def run(path,indices,*,legacy=True):
    embedded={}
    docs=p.raw.exported_attachments(path,embedded)
    if not indices or not set(indices)<=set(range(1,len(docs)+1)):raise ValueError('局号超出清单')
    pets,_=p.source.catalog()
    skills=catalog()
    forecasts,skips,scored=[],[],[]
    observed={}
    for j,(key,data) in enumerate(docs.items(),1):
        if j not in indices:continue
        match=p.inspect(data,embedded[key])
        observed[j]={e['round']:e for e in p.raw.settlements(match)}
        for base,value in freeze(j,data,match,pets,skills,legacy=legacy):
            if isinstance(value,str):skips.append(dict(base,阶段='预测',原因=value))
            else:forecasts.append(dict(base,**value))
    for x in forecasts:
        v=score(x,observed[x['局']][x['回合']])
        if isinstance(v,str):skips.append(dict(局=x['局'],回合=x['回合'],阶段='评分',原因=v))
        else:scored.append(dict(x,**v))
    return {'冻结预测':forecasts,'逐击评分':scored,'未评分':skips},dict(
        回合=len(skips)+len(scored),预测=len(forecasts),可比=len(scored),
        结果=dict(Counter(x['结果'] for x in scored)),未评分=dict(Counter(x['原因'] for x in skips)))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--indices',nargs='+',type=int,required=True)
    parser.add_argument('-o',type=Path,required=True)
    args=parser.parse_args()
    p.write(*run(args.archive,args.indices),args.o)
