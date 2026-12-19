from pathlib import Path
from unittest import TestCase,skipUnless
from replay_p82 import run,speed_range

Z=Path(__file__).parent/'results/p81_1797238695144/paired-7.zip'

class Attribution(TestCase):
    def test_bounds(self):
        row=dict(sides={k:dict(before=dict(slot=(1,99),stages=[0]*8))
                        for k in ['clientOwn','clientRival']})
        pets={99:dict(spd=144)}
        self.assertEqual(speed_range(row,{},pets),{})
        for n,who in [(262,'敌'),(263,'无法区分'),(425,'无法区分'),(426,'己')]:
            self.assertEqual(speed_range(row,{(1,99):n},pets)['仅等级快方'],who)

    @skipUnless(Z.exists(),'需要本机七局包')
    def test_groups(self):
        t,c=run(Z,[1,2,7])
        self.assertEqual((c['单扣'],c['双扣'],c['余量不足以区分']),(89,9,19))
        self.assertEqual([(r['回合'],r['仅等级快方'],r['实际先动']) for r in t['先手']
                          if r['同先手待核']],[(27,'敌','敌'),(36,'敌','敌'),(48,'己','己')])
        self.assertEqual([(r['净化负面'],r['重置普通']) for r in t['强化反例']],
                         [(False,False),(True,True),(False,True)])
        old,c=run(Z,[3,4,5,6])
        self.assertEqual([r['对手编号'] for r in old['费用对照'] if r['归类']=='双扣'],[3317]*8)
