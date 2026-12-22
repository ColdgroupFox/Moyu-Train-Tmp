"""Batch 43：琴澜鸣鹤飞龙激濑群删向上取整与鹤鸣九皋 3→4 层时序修正。"""
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ladder


def _qinlan_game(foe_name='塞勒姆', foe_skills=(3814, 3812, 3813, 3810)):
    ql = ladder.load('琴澜鸣鹤', talent_id=98, skills=(3497, 3495, 3496, 3494))
    foe = replace(ladder.load(foe_name, skills=foe_skills), awake=False, speed=1)
    return ladder.LadderGame([[ql], [foe]], seed=43)


class Batch43QinlanTests(unittest.TestCase):
    def test_feilong_3495_delete_ceil_and_caps(self):
        # 0/1/2/3/4 个 0-PP 槽位 -> 群删 1/2/2/3/3
        for empty_cnt, expected_del in ((0, 1), (1, 2), (2, 2), (3, 3), (4, 3)):
            with self.subTest(empty_cnt=empty_cnt):
                g = _qinlan_game()
                s = g.spec[0][0].skills[1]  # 3495 飞龙激濑
                g.selected = [1, 3]
                g.first = 0
                c = ladder.Cast(g, g.battle, 0, s, False, 1)
                c.m['resonance'] = 2
                c.own[:] = [0] * empty_cnt + [5] * (4 - empty_cnt)
                c.delete = Mock()
                c.plugin.skill_3495(c)
                c.delete.assert_called_once_with(expected_del)

        # ① 清除>=1层基础物攻 +(20+15*cnt)；③ 清除=4层回其他 0-PP 槽 2 PP；狩猎上限 8
        # 先置 first_cast_done=True 避免鹤鸣九皋首招被动 +1 PP 干扰验证
        for cnt in (1, 2, 3, 4):
            with self.subTest(clear_cnt=cnt):
                g = _qinlan_game()
                g.memory[0][0]['local']['first_cast_done'] = True
                g.memory[0][0]['resonance'] = cnt
                g.memory[1][0]['local']['hunt_mark'] = 6
                g.pp[0][0] = [0, 5, 0, 5]
                g.step('m1', 'm3')
                self.assertEqual(g.memory[0][0]['resonance'], 0)
                self.assertEqual(g.memory[1][0]['local']['hunt_mark'], min(8, 6 + cnt))
                mod = g.battle.teams[0].front.modifiers['feilong_atk']
                self.assertEqual(mod[2], 20 + 15 * cnt)
                if cnt == 4:
                    self.assertEqual(g.pp[0][0][0], 2)
                    self.assertEqual(g.pp[0][0][2], 2)
                else:
                    self.assertEqual(g.pp[0][0][0], 0)

    def test_heming_3_to_4_defers_to_next_active_power(self):
        # 已有 3 层共鸣时主动使用平波鹤唳(3496)：升至 4 层，本招不触发/不消耗满层
        g = _qinlan_game(foe_name='塞勒姆')
        g.memory[0][0]['resonance'] = 3
        g.step('m2', 'm0')  # 对手用 3814 宣叙凝华(先手 10) vs 3496 平波鹤唳(先手 10, 速度更快先手)
        self.assertEqual(g.memory[0][0]['resonance'], 4)

        # 下一回合先手主动使用威力技(3494 扬灵翩仙, 先手 11 > 对手 10)：触发满层并消耗共鸣
        g.step('m3', 'm0')
        # 3494 扬灵翩仙先手重置自身强化(含平波鹤唳加的攻击)前若未重置则按实际攻击级扣减，本局为 3
        self.assertLess(g.memory[0][0]['resonance'], 4)
        self.assertGreaterEqual(g.memory[0][0]['resonance'], 1)

    def test_heming_already_4_triggers_immediately(self):
        g = _qinlan_game(foe_name='塞勒姆')
        g.memory[0][0]['resonance'] = 4
        # 3494 扬灵翩仙(先手 11) 先手主动威力技 vs 3814 宣叙凝华(先手 10)：当招触发满层消耗
        g.step('m3', 'm0')
        atk_st = max(0, g.battle.teams[0].front.stages.get('攻击', 0))
        self.assertEqual(g.memory[0][0]['resonance'], max(1, 3 - atk_st))


if __name__ == '__main__':
    unittest.main()
