"""按防守方转置的独立资料基准，来源见 P1 审阅稿。无回合。"""
from fractions import Fraction as F
from itertools import combinations,product
from unittest import TestCase
from unittest.mock import Mock
from dataclasses import replace
from affinity import calculate,relation,resistance_table,ELEMENTS,GODS
from mechanics import damage

# 论坛 tid=158387 一楼。列按论坛 1–21 号排列，神系顺序为神火、神草、神水。
FORUM={
    '普通':'............-...-....',
    '火':'..-.++.....+-.-.+...-',
    '水':'.+..-...+...+.-....-.',
    '电':'..+--....+....-....-.',
    '草':'.-+.-..-+-.-+.-.-.--.',
    '冰':'.--.+-..++....+.-.-.-',
    '武':'+....+.-.---+..++....',
    '毒':'....+..--...--.......',
    '土':'.+.+-..+...-+...+..-.',
    '翼':'...-+.+....+-...-....',
    '萌':'......++..-.....-....',
    '虫':'.-..+.--.-+..-.+-.-..',
    '石':'.+...+-.-+.+....-....',
    '幽灵':'..........+..+.--....',
    '龙':'..............+.-....',
    '恶魔':'......-...+..+.--....',
    '机械':'.---.+......+...-.-.-',
    '光':'.....................',
    '神火':'++++++++++++++++++.+-',
    '神草':'++++++++++++++++++-.+',
    '神水':'+++++++++++++++++++-.',
}
# 来自二楼的五项不同读数，保留冲突，勿默认为已实测。
SECOND={('水','神火'):'-',('水','神草'):'.',('电','神火'):'-',('电','神草'):'.',('毒','毒'):'.'}

# 转载资料转置，只用于常规系交叉检查。
# 防守行，进攻列依次为普通 火 水 电 草 冰 武 毒 土 翼 萌 虫 石 幽灵 龙 恶魔 机械 光。
REF={
    '普通':'......+...........',
    '火':'..+.--..+..-+...-.',
    '水':'.-.++-..........-.',
    '电':'...-....+-......-.',
    '草':'.+---+.+-+.+......',
    '冰':'.+...-+.....+...+.',
    '武':'.........++--..-..',
    '毒':'....-.--+.+-......',
    '土':'..+.++.-....-.....',
    '翼':'...+-+-....-+.....',
    '萌':'......-...-+.+.+..',
    '虫':'.+..-.-.-+..+.....',
    '石':'--+.+.+-+-......+.',
    '幽灵':'.......-...-.+.+..',
    '龙':'.----+........+...',
    '恶魔':'......+....+.-.-..',
    '机械':'-+..--+.+--------.',
    '光':'..................',
}
def regular(a,d):
    return {'+':1,'-':-1,'.':0}[REF[d][list(REF).index(a)]]

class Matchups(TestCase):
    def test_441_forum(self):
        self.assertEqual(set(FORUM),set(ELEMENTS))
        for a,row in FORUM.items():
            self.assertEqual(len(row),21)
            for d,cell in zip(FORUM,row):
                self.assertEqual(relation(a,[d]),{'+':2,'.':1,'-':F(1,2)}[cell],(a,d))
                self.assertEqual(cell!=SECOND.get((a,d),cell),(a,d) in SECOND)

    def test_forum_examples(self):
        for pair,want in [(('水','土'),3),(('火','翼'),F(1,3)),(('水','火'),1),
                          (('光','普通'),1),(('水','普通'),2),(('火','普通'),F(1,2))]:
            self.assertEqual(relation('草',pair),want)
        self.assertEqual(relation('神草',['水','火']),2)

    def test_324_cells(self):
        self.assertEqual(tuple(REF),ELEMENTS[:18])
        for a,d in product(REF,repeat=2):
            self.assertEqual(relation(a,[d]),(F(1,2),1,2)[regular(a,d)+1],(a,d))

    def test_2754_dual(self):
        for a in REF:
            for pair in combinations(REF,2):
                n=sum(regular(a,d) for d in pair)
                self.assertEqual(relation(a,pair),(F(1,3),F(1,2),1,2,3)[n+2],(a,pair))

    def test_4851_normal_and_nebula(self):
        pairs=[(t,) for t in ELEMENTS]+list(combinations(ELEMENTS,2))
        self.assertEqual(len(pairs)*len(ELEMENTS),4851)
        for a,pair in product(ELEMENTS,pairs):
            m=relation(a,pair)
            self.assertEqual(relation(a,pair[::-1]),m)
            self.assertEqual(relation(a,pair,reverse=True),m if a in GODS or GODS.intersection(pair) else 1/m)

    def test_god_normal(self):
        for a,d in product(GODS,REF):
            self.assertEqual(relation(a,[d]),2)
            self.assertEqual(relation(a,[d],reverse=True),2)
            self.assertEqual(relation(d,[a]),F(1,2) if regular(d,a[1:])<0 else 1)
        for a in GODS:
            for pair in combinations(REF,2):
                self.assertEqual(relation(a,pair),2)
                self.assertEqual(relation(a,pair,reverse=True),2)

    def test_god_cycle(self):
        for a,d in [('神水','神火'),('神火','神草'),('神草','神水')]:
            self.assertEqual(relation(a,[a]),1)
            self.assertEqual(relation(a,[d]),2)
            self.assertEqual(relation(d,[a]),F(1,2))

    def test_order(self):
        self.assertEqual(relation('机械',['普通'],early_force=True,reverse=True),F(1,2))
        self.assertEqual(relation('机械',['普通'],force=True,reverse=True,lost=True),2)
        self.assertEqual(relation('机械',['普通'],force=True,deny_effective=True),1)
        self.assertEqual(relation('火',['草','冰'],convert_effective=True),F(1,2))
        self.assertEqual(relation('火',['水','石'],convert_effective=True),F(1,3))
        self.assertEqual(relation('火',['水','石'],resist=True),F(1,2))
        self.assertEqual(relation('神火',['草'],lost=True),1)
        self.assertEqual(relation('神火',['草'],immune=True),1)
        self.assertEqual(relation('火',['草'],lost=True),1)
        self.assertEqual(relation('火',['神草'],early_force=True),1)

    def test_fixed_and_critical(self):
        self.assertEqual(relation('火',['草'],force=True,fixed=True),1)
        self.assertEqual(damage(100,100,100,100,relation=relation('神草',['火','水']),roll=100)['result'],172)

    def test_bad(self):
        for ds in [[],['水','水'],['光','水','火'],'火',['未知'],[1]]:
            with self.assertRaises(ValueError):relation('火',ds)
        with self.assertRaises(ValueError):relation('未知',['水'])
        with self.assertRaises(ValueError):damage(100,100,100,100,relation=F(3,2),roll=100)

    def test_table(self):
        rows=resistance_table(['草','虫'])
        self.assertEqual(len(rows),21)
        self.assertEqual((rows[1]['multiplier'],rows[1]['nebula']),('3','1/3'))

class Integration(TestCase):
    def test_preview_does_not_consume(self):
        from audit import Subject
        from rules215 import attach,skill_affinity
        from arena import PETS
        u,v=Subject(100,100),Subject(100,100,types=('草',))
        attach(v,dict(op='消除克制',uses=1),'a')
        skill=replace(PETS['泷景'].skills[1],element='火')
        self.assertEqual(skill_affinity(u,v,skill,'').multiplier,1)
        self.assertTrue(v.buffs)
        skill_affinity(u,v,replace(skill,fixed_formula=True),'',commit=True)
        self.assertTrue(v.buffs)
        self.assertEqual(skill_affinity(u,v,skill,'',commit=True).multiplier,1)
        self.assertFalse(v.buffs)
        self.assertEqual(skill_affinity(u,v,skill,'').multiplier,2)

    def test_hp_strict(self):
        from audit import Subject
        from rules215 import skill_affinity
        from arena import PETS
        u=Subject(100,100)
        v=Subject(200,100,types=('火',),defence={'cancel_weakness_low':True})
        s=PETS['泷景'].skills[1]
        self.assertEqual(skill_affinity(u,v,s,'').multiplier,2)
        v.hp=99
        self.assertEqual(skill_affinity(u,v,s,'').multiplier,1)

    def test_attack_report(self):
        from arena import Arena,defaults
        from ladder import Cast
        from configuration import validate_rules
        with self.assertRaises(ValueError):validate_rules(dict(god_percent=151))
        cfg=defaults()
        g=Arena(cfg).game
        g.turn=1
        s=replace(g.spec[0][0].skills[1],element='神火')
        c=Cast(g,g.battle,0,s,False,1)
        c.strike=Mock()
        c.attack()
        self.assertEqual(c.out['relation'],'2')
        self.assertEqual(c.out['affinity']['label'],'克制')
        self.assertTrue(c.out['effective'])

