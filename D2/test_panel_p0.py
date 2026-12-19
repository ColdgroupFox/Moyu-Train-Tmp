"""六维面板独立验收。无数据库，不初始化对战。"""
from copy import deepcopy
from fractions import Fraction
from unittest import TestCase
from itertools import product
from mechanics import stat_steps
from base_panel import calculate_panel, NATURE, BONDS

def inputs(**changes):
    b=dict(level=100,base=[100]*6,iv=[31]*6,ev=[0]*6,guardian=[0]*6,
           intimacy=0,bond='友好',bonus=[0]*5,nature='认真',
           gear=[dict(name='',sub='命中') for _ in range(3)])
    b.update(changes)
    return b

class Panel(TestCase):
    def test_489_to_629(self):
        b=inputs(nature='勇敢',intimacy=100,bond='形影',bonus=[20,20,10,0,0])
        b['base'][1]=158
        b['ev'][1]=252
        b['guardian'][1]=50
        b['gear'][2]['name']='日冕逢辉'
        before=deepcopy(b)
        row=calculate_panel(b)['steps'][1]
        self.assertEqual((row['effort'],row['relationship'],row['assigned']),(63,10,20))
        self.assertEqual((row['numerator'],row['denominator']),(4895000,10000))
        self.assertEqual((row['bag'],row['battle']),(489,629))
        self.assertEqual(before,b)

    def test_legacy_book_limits_by_stat(self):
        # 按图 3.4.1 各项独立极限复算，前五项取自选 20 与关系 10，速度取零守护兽。
        cases=[
            (200,'认真','形影',0,'永恒时光',804),
            (165,'勇敢','形影',2,'日冕逢辉',644),
            (170,'大胆','亲密',1,'炽焰盔甲',655),
            (164,'保守','灵犀',2,'月影流光',642),
            (164,'沉着','不弃',1,'疾风斗篷',642),
            (160,'胆小','友好',None,'',460)]
        for i,(base,nature,bond,slot,gear,want) in enumerate(cases):
            with self.subTest(stat=i):
                b=inputs(nature=nature,bond=bond,intimacy=100)
                b['base'][i]=base
                b['ev'][i]=255
                if slot is not None:
                    b['bonus'][i]=20
                    b['guardian'][i]=50
                    b['gear'][slot]['name']=gear
                self.assertEqual(calculate_panel(b)['values'][i],want)

    def test_fractional_levels(self):
        for level in range(1,101):
            for nature,ev in product((90,100,110),(0,3,4,251,252,255)):
                core=Fraction((2*143+29+ev//4)*level,100)
                r=stat_steps(143,29,ev,level,bond=30,nature=nature)
                self.assertEqual(r['bag'],int((core+35)*nature/100))
                self.assertEqual(stat_steps(143,29,ev,level,hp=True,bond=30)['bag'],int(core+level+40))

    def test_ev_steps(self):
        for ev in range(256):
            self.assertEqual(stat_steps(100,31,ev,100)['bag'],236+ev//4)
        calculate_panel(inputs(ev=[255,255,0,0,0,0]))
        with self.assertRaises(ValueError):calculate_panel(inputs(ev=[255,255,1,0,0,0]))

    def test_natures(self):
        seen=set()
        for name in NATURE:
            r=calculate_panel(inputs(nature=name))
            self.assertEqual(r['bag'][0],341)
            seen.add(tuple(r['factors']))
        self.assertEqual(len(NATURE),25)
        self.assertEqual(len(seen),21)
        self.assertEqual(calculate_panel(inputs(nature='勇敢'))['factors'],[100,110,100,100,100,90])

    def test_bond_choices(self):
        for combo in product((0,10,20),repeat=5):
            b=inputs(bonus=list(combo),intimacy=100)
            if sum(combo)>50:
                with self.assertRaises(ValueError):calculate_panel(b)
            else:self.assertEqual(calculate_panel(b)['bonus'],list(combo)+[0])
        for name in BONDS:
            b=inputs(bond=name,bonus=[10]*5,intimacy=99)
            self.assertEqual(calculate_panel(b)['bonus'],[0]*6)
            b['intimacy']=100
            self.assertEqual(sum(calculate_panel(b)['bonus']),50 if name=='友好' else 70)

    def test_slots(self):
        subs={'命中':'hit','闪避':'dodge','暴击':'gear_crit','抗暴':'gear_anti_crit'}
        for defense,weapon,choices in product(('炽焰盔甲','疾风斗篷'),('日冕逢辉','月影流光'),product(subs,repeat=3)):
            b=inputs(gear=[dict(name=name,sub=sub) for name,sub in zip(('永恒时光',defense,weapon),choices)])
            r=calculate_panel(b)
            self.assertEqual(sum(r['gear']),300)
            for sub,field in subs.items():
                pair={'命中':(65,60),'闪避':(65,60),'暴击':(25,21),'抗暴':(30,25)}[sub]
                self.assertEqual(r[field],pair[0]*(sub==choices[0])+pair[1]*choices[1:].count(sub))

    def test_post_nature(self):
        b=inputs(nature='勇敢',guardian=[50]*5+[0],blood=[30]*6)
        self.assertEqual(calculate_panel(b)['values'],[421,339,316,316,316,242])
        b['awake']=False
        self.assertEqual(calculate_panel(b)['values'],[391,309,286,286,286,212])

    def test_max_level_and_guardian_speed(self):
        for level in (1,50,99,100.0):
            with self.assertRaises(ValueError):calculate_panel(inputs(level=level))
        for points in (1,50):
            with self.assertRaises(ValueError):calculate_panel(inputs(guardian=[0]*5+[points]))
        r=calculate_panel(inputs(guardian=[50]*5+[0],blood=[0]*5+[30]))
        self.assertEqual((r['steps'][5]['guardian'],r['values'][5]),(0,266))

    def test_invalid(self):
        for kw in (dict(gear=[None]*3),dict(gear=[{'name':''}]*3),dict(nature=[]),
                   dict(ev=[True]*6),dict(base=[0]*6),dict(iv=[32]*6),dict(blood=None),
                   dict(bonus=[30,0,0,0,0]),dict(guardian=[51]*6),dict(level=101)):
            with self.assertRaises(ValueError):calculate_panel(inputs(**kw))
