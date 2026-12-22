"""场地表单与独立规则检查。禁止提交行动。"""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock
from audit import Subject,Fields
from effects import Board,Ground
from conditions import matches_field
from configuration import validate_rules,validate_effects
from extensions214 import cast_ground,finish_board
from rules28 import WEATHER,ENV,ground,summon,project,end_board
from timing import ordering_board,natural_clear
from test_rules211 import context,apply
from test_rules215 import setup
from lifecycle import Healing
from affinity import calculate,TABLE
import field_core as fc

class Terrain(TestCase):
    def test_full_matrix(self):
        all_fields=[Ground()]+[ground(x,3) for x in WEATHER+ENV+['锁定']]
        self.assertEqual(len(all_fields),25)
        for a in all_fields:
            for b in all_fields:
                base=Board((a,b))
                for x in all_fields[1:]:
                    ok=all(f.kind!='锁定' and (not f.left or x.kind in ('锁定',f.kind)) for f in (a,b))
                    self.assertEqual(base.cast(x),Board((x,x)) if ok else base)

    def test_force_expired_lock(self):
        old=Board().cast(ground('锁定',1))
        b=Board().cast(ground('乐园',3))
        self.assertTrue(summon(b,old,ground('阴雨',2),True,force=True)[1])
        self.assertEqual(summon(old,b,ground('阴雨',2),True,force=True),(old,False))

    def test_asymmetry(self):
        b=Board((ground('阴雨',2),ground('暴晒',5)))
        self.assertTrue(matches_field(b,'天气'))
        self.assertFalse(matches_field(b,'阴雨'))
        self.assertEqual(project(b),Fields())
        self.assertEqual(b.local(0),'')
        b=b.cast(ground('阴雨',4),1)
        self.assertEqual(project(b).weather.rounds,2)
        self.assertEqual(b.local(1),'阴雨')

    def test_cast_ops(self):
        c=context()
        apply(c,dict(op='召唤环境',key='迷宫',amount=5))
        apply(c,dict(op='召唤天气',key='阴雨',amount=5))
        self.assertEqual(c.g.fields.environment.active,'迷宫')
        apply(c,dict(op='召唤天气',key='冰雹',amount=4,force=True))
        self.assertEqual(c.g.fields.weather.active,'冰雹')
        for op in ('屏蔽天气','屏蔽环境'):
            apply(c,dict(op='清场'),dict(op=op,amount=2))
            self.assertTrue(matches_field(c.g.board,'无'))
            self.assertTrue(matches_field(c.g.board,'锁定'))
            apply(c,dict(op='场地',key='阴雨',amount=4,force=True))
            self.assertTrue(matches_field(c.g.board,'锁定'))
        for op,key in [('召唤环境','暴晒'),('召唤天气','乐园'),('屏蔽天气','阴雨')]:
            with self.assertRaises(ValueError):validate_effects([dict(op=op,key=key)])

    def test_redirect(self):
        c=context()
        c.j=c.i
        apply(c,dict(op='召唤环境',key='瘴气',amount=3))
        self.assertEqual(c.g.board.sides,(Ground(),ground('瘴气',3)))
        apply(c,dict(op='屏蔽环境',amount=2))
        self.assertEqual(c.g.board.sides,(Ground(),ground('锁定',2)))

    def test_end_window(self):
        a=Board((ground('梦境',1),ground('梦境',1)))
        b,old=end_board(a)
        self.assertEqual(ordering_board(b,old),a)
        self.assertEqual(natural_clear(b,old,0,True).sides,(Ground(),a.sides[1]))
        self.assertTrue(summon(b,old,ground('血月',2),True)[1])
        self.assertTrue(summon(b,old,ground('血月',2),False)[1])

    def test_clock(self):
        c=context()
        apply(c,dict(op='召唤缩短',key='天气',amount=3),dict(op='结算延长',key='天气',amount=2),
              dict(op='结算缩短',key='环境',amount=2))
        cast_ground(c.g,0,'阴雨',3,False)
        self.assertEqual(c.g.board,Board())
        cast_ground(c.g,0,'暴晒',8,False,0)
        cast_ground(c.g,1,'乐园',5,False,1)
        self.assertEqual(finish_board(c.g)[0].sides,(ground('暴晒',6),ground('乐园',2)))

    def test_config(self):
        for sides in [None,[],['',''],[{},dict(foo=1)],[{},dict(name='暴晒',turns=1000)]]:
            with self.assertRaises(ValueError):validate_rules(dict(sides=sides))
        _,b=validate_rules(dict(sides=[dict(name='圣光',turns=2),dict(name='龙阵',turns=5)]))
        rows=fc.worksheet(b,dict(scope='甲方',cast=-3,end=-1))
        self.assertEqual(rows[1][1:3],['阴雨 · 2','龙阵 · 5'])
        self.assertEqual(rows[3][1:3],['无','龙阵 · 3'])
        self.assertEqual(rows[4][1],'阴雨 · 1')
        self.assertEqual(rows[5][1],'无')
        self.assertEqual(b.local(0),'圣光')

    def test_lock_count(self):
        b=Board().cast(ground('锁定',2))
        rows=fc.worksheet(b,dict(now=3,end=-4))
        self.assertEqual(rows[1][0],'召唤失败')
        self.assertEqual(rows[3][1],'锁定 · 1')

    def test_heal(self):
        for env,t,expected in [('miasma','毒',30),('miasma','火',50),('paradise','萌',125),('paradise','火',30)]:
            p=Subject(500,100,types=(t,))
            self.assertEqual(Healing(70).apply(p,100,**{env:True}),expected)

    def test_park(self):
        t=next(k for k,v in TABLE['萌'].items() if v<0)
        self.assertLess(calculate('萌',(t,)).multiplier,1)
        self.assertEqual(calculate('萌',(t,),paradise=True).multiplier,1)

    def test_dawn(self):
        g=NS(common_field=lambda:'曙光')
        p=Subject(200,100,stages={'攻击':2,'魔防':-3},locked=True)
        self.assertTrue(fc.dawn(g,p))
        self.assertFalse(p.stages)
        p.types=('光',)
        self.assertFalse(fc.dawn(g,p))

    def test_mist(self):
        from arena import Arena,defaults,build
        cfg=defaults()
        cfg['teams'][0][0]=dict(build('泷景'),awake=False,entry_shield=0)
        g=Arena(cfg).game
        g.turn=1
        g.board=Board().cast(ground('迷雾',1))
        g.rng=Mock()
        g.rng.randrange.side_effect=[80,79]
        self.assertFalse(fc.fog(g,0,Mock()))
        self.assertTrue(fc.fog(g,0,Mock()))
        self.assertIn('混乱',g.battle.teams[0].front.ticks)

    def test_dragon(self):
        for dragon in (False,True):
            c=context()
            c.k=3
            c.turn=1
            c.u=Subject(100,100,types=('龙',) if dragon else ('火',))
            c.v.types=('龙',)
            c.follow=False
            c.g.board=Board().cast(ground('龙阵',3),c.j if dragon else None)
            c.g.common_field=lambda:'' if dragon else '龙阵'
            c.p=NS(skills=[NS(power=n,fixed_formula=f) for n,f in [(80,False),(0,False),(100,True),(90,False)]])
            fc.power_event(c,dict(power_output=0))
            c.g.change_pp.assert_not_called()
            for _ in range(2):fc.power_event(c,dict(power_output=50))
            c.g.change_pp.assert_called_once_with(1,-1,slots=[3] if dragon else [0,3])

    def test_non_dragon_target(self):
        c=context()
        c.follow=False
        c.g.board=Board().cast(ground('龙阵',3))
        c.g.common_field=lambda:'龙阵'
        fc.power_event(c,dict(power_output=70))
        c.g.change_pp.assert_not_called()

    def test_dragon_payment(self):
        g=setup().g
        g.board=Board().cast(ground('龙阵',2))
        g.selected[0]=0
        old=g.pp[0][0][0]
        g.pay(0)
        self.assertEqual(g.pp[0][0][0],old-1)

    def test_volcano(self):
        c=context()
        c.g.common_field=lambda:'风林火山'
        c.follow=True
        c.v.maximum=3000
        c.v.hp=1000
        fc.power_event(c,dict(power_output=100))
        self.assertEqual(fc.volcano_loss(c),0)
        c.follow=False
        fc.power_event(c,dict(fixed_output=110))
        self.assertEqual(fc.volcano_loss(c),0)
        fc.power_event(c,dict(power_output=1))
        self.assertEqual(fc.volcano_loss(c),200)
        c.v.hp=2499
        self.assertEqual(fc.volcano_loss(c),100)
        c.v.types=('神火',)
        self.assertEqual(fc.volcano_loss(c),75)
