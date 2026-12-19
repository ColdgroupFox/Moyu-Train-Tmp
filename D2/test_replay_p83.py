from copy import deepcopy
from pathlib import Path
from unittest import TestCase,skipUnless
import replay_p83 as q

Z=Path(__file__).parent/'results/p81_1797238695144/paired-7.zip'

class DamageInterval(TestCase):
    def test_order(self):
        self.assertEqual(q.types({'types':'20,6'}),('神草','冰'))
        for row in q.catalog().values():
            if row['property_id']:
                self.assertEqual(q.types({'types':row['property_id']})[0],row['kind'].split('系')[0])
        with self.assertRaises(ValueError):q.types({'types':'0'})

    def test_exclusions(self):
        x=dict(技能=1,己格=1,敌格=2,前血=200,普通下限=50,普通上限=100,暴击下限=100,暴击上限=200)
        hit=dict(side='rival',slot=2,hpObserved=True,hits=1,hpDelta=-110,hpLeft=90)
        b=dict(kind='action',actor=dict(side='self',slot=1),skillId=1,skillType=1,
               miss=0,block=0,weather=0,critical=0,impacts=[hit])
        def score():return q.score(x,dict(blocks=[b]))
        self.assertEqual(score()['结果'],'偏高')
        b['critical']=1
        self.assertEqual(score()['结果'],'区间内')
        hit['hpLeft']=0
        self.assertEqual(score(),'归零截断')
        hit['hits']=2
        self.assertEqual(score(),'多段或复合')
        b['weather']=2
        self.assertEqual(score(),'场地写入')

    @skipUnless(Z.exists(),'需要七局录像')
    def test_no_outcome_inputs(self):
        raw={}
        k,d=next(iter(q.p.raw.exported_attachments(Z,raw).items()))
        m=q.p.inspect(d,raw[k])
        pets,skills=q.p.source.catalog()[0],q.catalog()
        def freeze():return list(q.freeze(1,d,m,pets,skills))
        baseline=deepcopy(freeze())
        for e in d['events']:
            if e['phase']=='result':
                for key in list(e):
                    if key not in ('phase','resultRound'):del e[key]
        for e in q.p.raw.settlements(m):del e['blocks']
        self.assertEqual(freeze(),baseline)
        probe=dict((r['回合'],v) for r,v in q.freeze(1,d,m,pets,skills,scenario={(1,37):300}))
        self.assertEqual(probe[37]['暴击下限'],438)
        case={'层数':{'印记':3},'攻方':[dict(op='威力倍率',amount=150,key='印记',per_stack=50)],
              '守方':[dict(op='伤害分摊',amount=35,portion=50)],'有分摊目标':True}
        def trial():
            return next(v for r,v in q.freeze(1,d,m,pets,skills,scenario={(1,37):case}) if r['回合']==37)
        self.assertEqual(trial()['暴击下限'],438*65//100)
        case['攻阶变化']=1
        self.assertGreater(trial()['暴击下限'],438*65//100)

    @skipUnless(Z.exists(),'需要七局录像')
    def test_groups(self):
        for ids,total,n,hits in [([1,2,7],134,9,5),([3,4,5,6],206,27,14)]:
            t,c=q.run(Z,ids)
            self.assertEqual((c['回合'],c['可比'],c['结果']['区间内']),(total,n,hits))
            self.assertEqual(len(t['未评分'])+n,total)
