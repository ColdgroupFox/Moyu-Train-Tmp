"""P12 精力链路诊断。连续推演不接收校正钩子。"""
import argparse
from collections import Counter
from pathlib import Path

import replay_p11 as p11
from replay_state import KEYS, SIDES, alias, compact, statuses
from replay_p78 import vitals
from replay import replacement
from mechanics import hp_change


class HealthAudit:
    def prepare(self,tr,plan,view,prev,base,tables):
        g=tr.g
        for i,old,new in plan.replacements:
            outgoing=prev and prev[KEYS[i]]
            incoming=view[KEYS[i]]
            t=g.battle.teams[i]
            if not outgoing or outgoing['index']!=old or outgoing['hp']!=0 or incoming['index']!=new:
                raise ValueError('补位证据冲突')
            if old not in tr.slots[i]:
                # 未接入的离场者没有对应的模拟槽，仍可从新前排恢复校正。
                continue
            k=tr.index(i,old)
            dest=tr.index(i,new)
            if outgoing['id']!=g.spec[i][k].pid or incoming['id']!=g.spec[i][dest].pid:
                raise ValueError('补位身份冲突')
            p=t.members[k]
            row=dict(base,方=SIDES[i],原格=old,新格=new,模拟原格余血=p.hp,原格在场=t.active==k,
                     补位前模拟余血=t.members[dest].hp,新格可见余血=incoming['hp'])
            # 前一轮末血与补位指令共同确认死亡。只在原格仍在场时触发退场钩子。
            p.hp=0
            if t.active==k:
                g.battle.on_ko(i)
                q=t.members[dest]
                q.hp=incoming['hp']
                if '睡眠' in statuses(incoming):
                    q.ticks.setdefault('睡眠',0)
                else:
                    q.ticks.pop('睡眠',None)
                t.entry=replacement(p,q,expelled=t.expelled_ko)
                t.free_switch=True
                t.expelled_ko=False
                t.forced_slot=None
                for name in ('恐惧','冰冻'):
                    if name in q.ticks:
                        q.ticks[name]=0
            tables['补位'].append(dict(row,先手屏蔽=t.entry.mask_first))

    def start(self,tr):
        self.before={(i,tr.slots[i][k]):(p.hp,p.maximum,p.shield)
                     for i,t in enumerate(tr.g.battle.teams) for k,p in enumerate(t.members)}
        self.active=[tr.slots[i][t.active] for i,t in enumerate(tr.g.battle.teams)]

    def finish(self,tr,trace,event,post,base,tables):
        current={key:v[0] for key,v in self.before.items()}
        for b,n,kind,target,x in vitals(event['blocks']):
            if target['side'] not in SIDES:
                continue
            key=SIDES.index(target['side']),target['slot']
            if key not in current:
                continue
            hp=current[key]
            limit=self.before[key][1]
            end=hp_change(hp,limit,x['hpDelta']).after
            current[key]=end
            tables['录像精力'].append(dict(base,块=b['block'],序=n,来源=kind,方=target['side'],格=target['slot'],
                技能=b.get('skillId'),异常=x.get('buffId'),前值=hp,变化=x['hpDelta'],截断后=end,录像余量=x['hpLeft'],
                一致=end==x['hpLeft']))
        for i,t in enumerate(tr.g.battle.teams):
            slot=tr.slots[i][t.active]
            real=post[KEYS[i]]
            if not real or (real['index'],real['id'])!=(slot,tr.g.info(i)[0].pid):
                continue
            hp,_,shield=self.before[i,slot]
            tables['精力对照'].append(dict(base,方=SIDES[i],格=slot,宠物=tr.g.info(i)[0].name,换位=self.active[i]!=slot,
                初血=hp,初盾=shield,末盾=t.front.shield,模拟末血=t.front.hp,录像末血=real['hp'],
                差额=t.front.hp-real['hp'],录像变化复算=current[i,slot],阵亡一致=(t.front.hp==0)==(real['hp']==0)))
        tables['治疗与转盾'].extend(dict(base,**r) for r in tr.g.heals)
        for e in trace:
            if e['event'] not in ('效果','改向效果'):
                continue
            de=e['detail']
            for x in de.get('events',[]):
                if 'hp_loss' in x:
                    tables['伤害与吸收'].append(dict(base,出手方=SIDES[e['side']],技能=de['id'],类型=x['event'],
                        原始=x.get('raw'),减免后=x.get('output'),盾前=x.get('shield_before'),吸收=x.get('absorbed'),
                        盾后=x.get('shield'),实扣=x['hp_loss'],锁血=x.get('prevented'),溢伤=x.get('overkill')))
        # 仅在双方前排均未换位时对照队伍末次快照，快照之后仍可能有变化。
        if any(b.get('skillType')==2 for b in event['blocks']):
            return
        for i,values in p11.team_hp(event).items():
            t=tr.g.battle.teams[i]
            for k,slot in enumerate(tr.slots[i]):
                if k==t.active or slot==self.active[i] or not 1<=slot<=len(values):
                    continue
                start=self.before[i,slot][0]
                sim=t.members[k].hp
                obs=values[slot-1]
                if start!=obs or start!=sim:
                    tables['场下变化'].append(dict(base,方=SIDES[i],格=slot,初血=start,模拟末血=sim,
                        录像末次快照=obs,模拟变化=sim-start,快照变化=obs-start,一致=sim==obs))


def run(paths):
    tables,s=p11.run(paths,diagnostics=HealthAudit())
    rows=tables['精力对照']
    tables['阵亡差异']=[r for r in rows if not r['阵亡一致']]
    s['精力链路']=dict(补位=len(tables['补位']),补位原格模拟仍存活=sum(r['模拟原格余血']>0 for r in tables['补位']),
        阵亡不同=len(tables['阵亡差异']),前排对齐=len(rows),
        录像变化复算末血相符=sum(r['录像变化复算']==r['录像末血'] for r in rows),
        盾吸收段=sum(bool(r['吸收']) for r in tables['伤害与吸收']),
        治疗增盾=sum(r['盾后']>r['盾前'] for r in tables['治疗与转盾']),
        场下变化=len(tables.get('场下变化',[])),场下变化相符=sum(r['一致'] for r in tables.get('场下变化',[])))
    return tables,s


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives',nargs='+',type=Path)
    parser.add_argument('-o',type=Path,required=True)
    args=parser.parse_args()
    p11.q.p.write(*run(args.archives),args.o)
