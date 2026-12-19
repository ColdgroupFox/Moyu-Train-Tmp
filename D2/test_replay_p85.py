"""P8.5 离线复核与反例。"""
from unittest import TestCase,skipUnless
from copy import deepcopy
from moyu_frames import STAGES
from test_replay_p83 import Z
import replay_p85 as a
from replay_p85 import q


class Timing(TestCase):
    def test_same_field_only(self):
        x=dict(己格=1,敌格=2,技能=7,前血=200,普通下限=30,普通上限=50)
        b=dict(kind='action',actor=dict(side='self',slot=1),skillId=7,skillType=1,miss=0,block=1,
               critical=0,weather=16,impacts=[dict(side='rival',slot=2,hpObserved=True,hpDelta=-40,hpLeft=160,hits=1)])
        e=dict(blocks=[b])
        self.assertEqual(q.score(x,e),'场地写入')
        self.assertEqual(q.score(x,e,refresh_id=16)['结果'],'区间内')
        for code in [2,100,16]:
            e['blocks']=[dict(b,block=0,actor=dict(side='rival',slot=2),weather=code),b]
            self.assertEqual(q.score(x,e,refresh_id=16 if code!=16 else 100),'场地写入')

    def test_stop_before_loss(self):
        x=dict(己格=1,敌格=2,技能=7,类别='魔法')
        props=dict.fromkeys(STAGES,0)
        source=dict(side='self',slot=1)
        up=dict(source,props=dict(props,magic=1))
        hit=dict(side='rival',slot=2,hpObserved=True,hpDelta=-50,restrain=2,props=dict(props,magicDefense=1))
        b=dict(kind='action',actor=source,skillId=7,skillType=1,block=0,
               impacts=[dict(up,slot=3),up,hit,up])
        view=dict(clientOwn=dict(stages=[0,0,5,0,0,0,0,0]),clientRival=dict(stages=[0]*8))
        self.assertEqual(a.before_loss(x,dict(blocks=[b]),view),({'攻阶变化':1,'防阶变化':0},'0/攻+1',2))


@skipUnless(Z.exists(),'需要七局样本')
class Seven(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables,cls.c=a.run(Z)
        raw={}
        docs=q.p.raw.exported_attachments(Z,raw)
        cls.games={j:(d,q.p.inspect(d,raw[k])) for j,(k,d) in enumerate(docs.items(),1)}
        cls.pets=q.p.source.catalog()[0]
        cls.skills=q.catalog()

    def test_baseline(self):
        t,c=q.run(Z,range(1,8))
        self.assertEqual(c['结果']['区间内'],19)
        self.assertEqual(self.c['结果'],dict(偏低=8,偏高=8,区间内=20))
        self.assertEqual((self.c['回合'],self.c['预测'],self.c['倍率变化']),(340,194,8))
        self.assertEqual(self.tables['逐击评分'],q.run(Z,range(1,8),legacy=False)[0]['逐击评分'])
        self.assertEqual(self.tables['未评分'],t['未评分'])
        self.assertEqual(sum(self.c['场地写入复核'].values()),74)
        self.assertEqual(len(self.tables['同场刷新补充']),3)

    def test_no_outcome(self):
        result=[]
        for j,(d,m) in deepcopy(self.games).items():
            for e in d['events']:
                if e['phase']=='result':
                    for k in set(e)-{'resultRound','phase'}:del e[k]
            for e in q.p.raw.settlements(m):del e['blocks']
            for key,v in q.freeze(j,d,m,self.pets,self.skills):
                if isinstance(v,dict):result.append(dict(key,**v))
        self.assertEqual(result,self.tables['冻结预测'])

    def trial(self,j,n,case):
        return next(v for r,v in q.freeze(j,*self.games[j],self.pets,self.skills,scenario={(j,n):case}) if r['回合']==n)

    def test_field(self):
        v=self.trial(6,7,{})
        self.assertEqual((v['倍率'],v['普通下限'],v['普通上限']),('2',144,404))
        view,panel,req=next(z for r,*z in q.contexts(*self.games[1]) if r==14)
        view=deepcopy(view)
        view['clientField'].update(visible=True,name='乐园环境',weatherId=24)
        enemy=view['clientRival']['id']
        pets={**self.pets,enemy:dict(self.pets[enemy],types='17')}
        self.assertEqual(q.predict(view,panel,req,pets,self.skills,legacy=True)['倍率'],'1/2')
        self.assertEqual(q.predict(view,panel,req,pets,self.skills)['倍率'],'1')

    def test_counterexample(self):
        rows=self.tables['强化时点试算']
        self.assertEqual(self.c['原区间外按帧试算']['区间内'],5)
        self.assertEqual([(x['局'],x['回合']) for x in rows if x['结果']=='区间内' and x['试算结果']!='区间内'],[(6,52)])

    def test_scenarios(self):
        # 第42楼，仅用上一回合队伍末次快照与开局默认属性统计草系队友。
        d,m=self.games[1]
        prior=next(e for e in q.p.raw.settlements(m) if e['round']==23)
        hp=[i['teamHp'] for b in prior['blocks'] for i in b.get('impacts',[])
            if i['side']=='self' and i['teamHp']][-1]
        view,panel,_=next(z for r,*z in q.contexts(d,m) if r==24)
        actor=view['clientOwn']
        allies=[k for k,pid in panel if k!=actor['index'] and hp[k-1]>0 and '草' in q.types(self.pets[pid])]
        self.assertEqual(sorted(allies),[3,4,6])
        stages=actor['stages'].copy()
        stages[2]+=1
        flat=25*len(allies)+20*sum(s>0 for s in stages)+15*max(stages)
        v=self.trial(1,24,{'攻阶变化':1,'攻方':[dict(op='威力提升',amount=flat)]})
        self.assertEqual((v['威力'],v['普通下限'],v['普通上限']),(260,125,353))
        # 第247楼，携带时20%减伤，不将当回合段减延长至整个防控期。
        for n,change in [(16,0),(53,1),(56,0)]:
            v=self.trial(6,n,{'攻阶变化':change,'守方':[dict(op='减伤',amount=20)]})
            self.assertGreater(v['普通下限'],{16:11,53:80,56:1}[n])
