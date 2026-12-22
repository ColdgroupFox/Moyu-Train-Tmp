"""Batch 77 回归测试：roco_fields/all.json 23 场地对表收尾修复（5 项）。"""
import unittest
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import Mock

import field_core as fc
import ladder
from audit import Subject
from effects import Board, Move, Accuracy
from extensions214 import cast_ground
from rules28 import field_damage, ground
from segments import segment


def _cast(g, i, k, *, first=True, follow=False, j=None):
    if j is None:
        j = 1 - i
    g.first = i if first else j
    return ladder.Cast(g, g.battle, i, g.info(i)[0].skills[k], follow, j)


class TestBatch77(unittest.TestCase):
    def test_miasma_130_percent(self):
        src_poison = Subject(100, 100, ('毒',))
        src_fire = Subject(100, 100, ('火',))
        dst_p = Subject(100, 100, ('水',), ticks={'中毒': 1})
        dst_tp = Subject(100, 100, ('水',), ticks={'剧毒': 1})
        dst_clean = Subject(100, 100, ('水',))
        self.assertEqual(field_damage(100, '瘴气', '毒', src_poison, dst_p), 130)
        self.assertEqual(field_damage(100, '瘴气', '毒', src_poison, dst_tp), 130)
        self.assertEqual(field_damage(100, '瘴气', '毒', src_poison, dst_clean), 100)
        self.assertEqual(field_damage(100, '瘴气', '火', src_fire, dst_p), 100)

    def test_fenfang_divine_grass_30_percent_reduction(self):
        src = Subject(100, 100, ('火',))
        dst_divine = Subject(100, 100, ('神草',))
        dst_grass = Subject(100, 100, ('草',))
        self.assertEqual(field_damage(100, '芬芳', '火', src, dst_divine), 70)
        self.assertEqual(field_damage(101, '芬芳', '火', src, dst_divine), 71)
        self.assertEqual(field_damage(100, '芬芳', '火', src, dst_grass), 50)
        self.assertEqual(field_damage(101, '芬芳', '火', src, dst_grass), 51)

    def _dragon_ctx(self, *, atk_types, def_types, k=0, follow=False, turn=1, board=None):
        g = NS(
            board=board if board is not None else Board().cast(ground('龙阵', 3)),
            common_field=lambda: '龙阵',
            change_pp=Mock(return_value={}),
            turn=turn,
            dragon_hit_turn=[-1, -1],
        )
        skills = [
            NS(power=80, fixed_formula=False),
            NS(power=0, fixed_formula=False),
            NS(power=100, fixed_formula=True),
            NS(power=90, fixed_formula=False),
        ]
        return NS(
            g=g,
            i=0,
            j=1,
            k=k,
            follow=follow,
            turn=turn,
            u=Subject(100, 100, atk_types),
            v=Subject(100, 100, def_types),
            p=NS(skills=skills),
            log=Mock(),
        )

    def test_dragon_field_single_slot_for_dragon_and_per_turn_first_hit(self):
        # 龙打龙仅删对应槽 [c.k] 1 PP
        c = self._dragon_ctx(atk_types=('龙',), def_types=('龙',), k=3, follow=False, turn=1)
        fc.power_event(c, dict(power_output=50))
        c.g.change_pp.assert_called_once_with(0, -1, slots=[3])

        # 同回合后续续段不再重复触发
        c_follow = replace(c) if False else self._dragon_ctx(atk_types=('龙',), def_types=('龙',), k=0, follow=True, turn=1)
        c_follow.g = c.g
        fc.power_event(c_follow, dict(power_output=50))
        c.g.change_pp.assert_called_once()

        # 下回合重置后可再次触发
        c_next = self._dragon_ctx(atk_types=('龙',), def_types=('龙',), k=0, follow=False, turn=2)
        c_next.g = c.g
        c.g.turn = 2
        fc.power_event(c_next, dict(power_output=50))
        self.assertEqual(c.g.change_pp.call_count, 2)
        c.g.change_pp.assert_called_with(0, -1, slots=[0])

        # 非龙打龙删所有非公式固伤威力技
        c_nd = self._dragon_ctx(atk_types=('火',), def_types=('龙',), k=0, follow=False, turn=1)
        fc.power_event(c_nd, dict(power_output=50))
        c_nd.g.change_pp.assert_called_once_with(0, -1, slots=[0, 3])

        # 主动变化技后续段威力作为本回合首次威力伤也触发龙阵
        c_f1 = self._dragon_ctx(atk_types=('火',), def_types=('龙',), k=3, follow=True, turn=1)
        fc.power_event(c_f1, dict(power_output=50))
        c_f1.g.change_pp.assert_called_once_with(0, -1, slots=[0, 3])

        # 非对称龙阵按受击方 c.j 判定：仅挂在攻击方 c.i 时不触发
        c_asym_atk = self._dragon_ctx(
            atk_types=('龙',), def_types=('龙',), k=0,
            board=Board().cast(ground('龙阵', 3), 0),
        )
        fc.power_event(c_asym_atk, dict(power_output=50))
        c_asym_atk.g.change_pp.assert_not_called()

        c_asym_def = self._dragon_ctx(
            atk_types=('龙',), def_types=('龙',), k=0,
            board=Board().cast(ground('龙阵', 3), 1),
        )
        fc.power_event(c_asym_def, dict(power_output=50))
        c_asym_def.g.change_pp.assert_called_once_with(0, -1, slots=[0])

    def test_gale_only_during_first_wing_own_action(self):
        p0 = ladder.load('阿尔戈斯')  # 翼系
        p1 = ladder.load('戴安娜')
        g = ladder.LadderGame([[p0], [p1]], seed=1)
        cast_ground(g, 0, '疾风', 4, True)
        g.first = 0
        g.battle.teams[0].front.types = ('翼',)

        # 先手翼系自身行动阶段：吃 +15%
        g._acting_side = 0
        g._active_cast = None
        r1 = segment(g, 1, 100, source=0, power=False)
        self.assertEqual(r1['hp_loss'], 115)

        # 对手后手行动阶段触发的翼系反伤：不吃 +15%
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
        g._acting_side = 1
        r2 = segment(g, 1, 100, source=0, power=False)
        self.assertEqual(r2['hp_loss'], 100)

        # 若存在 _active_cast，以 active_cast.i 为准
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
        g._active_cast = NS(i=1)
        r3 = segment(g, 1, 100, source=0, power=False)
        self.assertEqual(r3['hp_loss'], 100)
        g._active_cast = None
        g._acting_side = None

    def test_huajing_martial_self_non_sure_status_perfect(self):
        # effects.py: perfect 对自身非必中变化技同样生效，仍受闪避后手拦截
        _, d_ok = Move(1, 1).cast(target='自身', accuracy=Accuracy(base=10, extrapolate=True), perfect=True, status_move=True)
        self.assertTrue(d_ok['hit'])
        self.assertEqual(d_ok['reason'], '无概率闪避')

        _, d_dodged = Move(1, 1).cast(
            target='自身', accuracy=Accuracy(base=10, extrapolate=True),
            perfect=True, dodge='闪避后手', later=True, status_move=True,
        )
        self.assertFalse(d_dodged['hit'])
        self.assertEqual(d_dodged['reason'], '闪避后手')

        # ladder.py: 化境下武系宠对自身非必中变化技 100% 命中
        g = ladder.LadderGame([[ladder.load('乾坤武圣')], [ladder.load('戴安娜')]], seed=1)
        cast_ground(g, 0, '化境', 4, True)
        c = _cast(g, 0, 0, first=True, follow=False)
        c.s = replace(c.s, sure=False, category='变化', target='自身', base_accuracy=10, element='普通')
        self.assertTrue(c.check())
        self.assertEqual(c.out['check']['reason'], '无概率闪避')

        # 非武系宠不享化境 perfect
        g2 = ladder.LadderGame([[ladder.load('戴安娜')], [ladder.load('蓝漪水灵')]], seed=1)
        cast_ground(g2, 0, '化境', 4, True)
        c2 = _cast(g2, 0, 0, first=True, follow=False)
        c2.s = replace(c2.s, sure=False, category='变化', target='自身', base_accuracy=0, element='武')
        self.assertFalse(c2.check())
        self.assertEqual(c2.out['check']['reason'], '基础命中率')


if __name__ == '__main__':
    unittest.main()
