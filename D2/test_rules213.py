from unittest import TestCase
from unittest.mock import Mock
from fractions import Fraction
from arena import Arena,defaults,build
from ladder import Cast
from rules28 import critical,critical_percent
from configuration import validate_rules


class Crit(TestCase):
    def test_values(self):
        for a,r,p in [(0,0,6.094),(67,0,11.7354),(42,30,7.1044),
                      (21,25,6.094),(25,25,6.094),(67,80,6.094),(0,80,6.094)]:
            self.assertEqual(critical_percent(6.094,0,attack=a,resistance=r),Fraction(str(p)))

    def test_grades(self):
        for grade,p in enumerate([7.1044,10.6566,14.2088]):
            self.assertEqual(float(critical_percent(6.094,grade,attack=42,resistance=30)),p)
        self.assertEqual(critical_percent(90,2),100)
        self.assertEqual(float(critical_percent(6.094,2,attack=21,resistance=80)),12.188)

    def test_fractional_draw(self):
        rng=Mock()
        rng.randrange.side_effect=[3046,3047]
        self.assertEqual(critical(6.094,0,rng),(6.094,True))
        self.assertEqual(critical(6.094,0,rng),(6.094,False))
        rng.randrange.assert_called_with(50000)

    def test_validation(self):
        for x in [dict(crit=-1),dict(crit_step=True),dict(crit_grades=[150]),dict(crit=float('nan'))]:
            self.assertRaises(ValueError,validate_rules,x)

    def test_equipment_and_skill(self):
        cfg=defaults()
        cfg['teams'][0][0]=build('泷景')
        cfg['teams'][1][0]=build('圣裁战龙王')
        a,b=[row[0] for row in cfg['teams']]
        a['gear'][1].update(name='疾风斗篷',sub='暴击')
        a['gear'][2].update(name='月影流光',sub='暴击')
        b['gear'][0].update(name='永恒时光',sub='抗暴')
        a['initial']['critical']=1
        g=Arena(cfg).game
        g.turn=1
        g.first=0
        for skill in g.spec[0][0].skills[1:]:
            c=Cast(g,g.battle,0,skill,False,1)
            c.strike=Mock()
            c.attack()
            self.assertEqual((c.out['net_crit'],c.out['crit_rate'],c.out['crit_factor']),(12,10.6566,200))
