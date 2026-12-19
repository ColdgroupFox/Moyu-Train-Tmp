"""按原录像的动作与异常块复核异常次数、方向及诅咒代价。"""
import argparse
from collections import Counter
from pathlib import Path

from mechanics import hp_change, status_loss
from replay_p72 import settlements
from replay_p75 import paired, source, write
from replay_p78 import vitals
import status_core as sc

# 对应微端 GameForm.MarkDescriptions.GetBuffLabel 和 CombatEventCollector
NAMES = dict(enumerate('睡眠 麻醉 烧伤 冰冻 中毒 剧毒 混乱 恐惧 寄生 诅咒 迷惑'.split(),1))
SIDES = ('self','rival')


def identify(target):
    side,slot=target['side'],target['slot']
    return (side,slot) if side in SIDES and 1<=slot<=6 else None


def update(ticks,name,kind):
    if kind==2:
        ticks.pop(name,None)
    elif kind==1 and name in sc.KNOWN:
        for old in next(group for group in sc.GROUPS if name in group):
            if old!=name:
                ticks.pop(old,None)
        ticks.setdefault(name,0)


def probe_cost(base,who,start,cap):
    cost=sc.curse_cost(start,1)
    return dict(**base,承担方=who[0],承担位=who[1],起点=start,上限=cap,首次代价=cost,
                下一回合=None,下一块=None,下一变化=None,无代价预测=None,有代价预测=None,记录余量=None)


def score(probe,turn,block,item):
    for field,cost in [('无代价预测',0),('有代价预测',probe['首次代价'])]:
        probe[field]=hp_change(probe['起点']-cost,probe['上限'],item['hpDelta']).after
    probe.update(下一回合=turn,下一块=block,下一变化=item['hpDelta'],记录余量=item['hpLeft'])


def inspect(j,sample,match,tables):
    ticks,pending={},{}
    for row,event in zip(sample['rounds'],settlements(match),strict=True):
        turn=event['round']
        if turn!=row['round']:
            raise ValueError('回合错位')
        front={side:row['sides'][key]['before'] for side,key in zip(SIDES,source.SIDES)}
        hp={(side,p['slot'][0]):p['hp'] for side,p in front.items()}
        pending={key:p for key,p in pending.items() if key in hp and turn==p['回合']+1
                 and p['上限']==front[key[0]]['maximum'] and hp[key]==p['起点']}
        for b in event['blocks']:
            base=dict(局=j,回合=turn,块=b['block'])
            if b['kind']=='result':
                continue
            if b['kind']=='action':
                for item in b['impacts']:
                    key=identify(item)
                    for z in item['buffs']:
                        name=NAMES.get(z['id'],str(z['id']))
                        tables['施加移除'].append(dict(**base,方=item['side'] or '未知',位=item['slot'],
                            异常=name,类型=z['type'],原因码=z['cause'],可归属=key is not None))
                        if key:
                            update(ticks.setdefault(key,{}),name,z['type'])
            if b['kind']=='buff':
                key=identify(b['target'])
                name=NAMES.get(b['buffId'],str(b['buffId']))
                state=ticks.setdefault(key,{}) if key else {}
                tick=state[name]+1 if name in state else None
                other=b['other']
                linked=identify(other['target']) if other else None
                delta=b['hpDelta']
                aux=other['hpDelta'] if other else None
                mode='无伤害公式'
                theory=None
                if name in sc.DAMAGING:
                    mode='缺前态或起始次数'
                    if tick and key in hp:
                        theory=status_loss(name,front[key[0]]['maximum'],tick)
                        if delta==-theory:
                            mode='普通扣血'
                        elif not delta and linked==key and aux==theory:
                            mode='同位转回复'
                        else:
                            mode='待核'
                        if name=='诅咒' and tick==1:
                            side=SIDES[1-SIDES.index(key[0])]
                            payer=(side,front[side]['slot'][0])
                            if hp[payer]>0:
                                probe=probe_cost(base,payer,hp[payer],front[side]['maximum'])
                                pending[payer]=probe
                                tables['诅咒代价'].append(probe)
                tables['异常结算'].append(dict(**base,方=b['target']['side'] or '未知',位=b['target']['slot'],
                    异常=name,次数=tick,解除标志=b['remove'],理论量=theory,主体变化=delta,
                    关联方=linked[0] if linked else None,关联位=linked[1] if linked else None,
                    关联变化=aux,速度变化=b['props']['speed'],分类=mode))
                if b['remove'] or tick is not None and tick>=sc.LIMIT.get(name,float('inf')):
                    state.pop(name,None)
                elif tick is not None:
                    state[name]=tick
            for _,_,_,target,item in vitals([b]):
                key=identify(target)
                if key in pending:
                    score(pending.pop(key),turn,b['block'],item)
                if key in hp:
                    hp[key]=item['hpLeft']
        for side,k in zip(SIDES,source.SIDES):
            post=row['sides'][k]['after']
            key=(side,front[side]['slot'][0])
            if post['slot']!=front[side]['slot'] or not post['hp']:
                ticks.get(key,{}).pop('诅咒',None)
                pending.pop(key,None)


def audit(folder,archive=source.SAMPLE):
    tables={k:[] for k in ('施加移除','异常结算','诅咒代价')}
    for j,sample,match in paired(folder,archive):
        inspect(j,sample,match,tables)
    tags,blocks,probes=tables.values()
    return tables,dict(动作异常数=len(tags),未归属=sum(not r['可归属'] for r in tags),
        结算数=len(blocks),分类=dict(Counter(r['分类'] for r in blocks)),
        代价观测=sum(r['记录余量'] is not None for r in probes),
        有代价吻合=sum(r['记录余量'] is not None and r['有代价预测']==r['记录余量'] for r in probes),
        无代价吻合=sum(r['记录余量'] is not None and r['无代价预测']==r['记录余量'] for r in probes))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('--zip',type=Path,default=source.SAMPLE)
    parser.add_argument('-o',type=Path,required=True)
    args=parser.parse_args()
    write(*audit(args.folder,args.zip),args.o)
