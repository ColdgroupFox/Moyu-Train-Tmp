"""Batch 34 单元测试：覆盖龙阵 weatherId=10 映射、阿努拉尼 2798 tot==0 不误清化境、螣岚 3602 回血后血量判定锁定。"""
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from extensions214 import cast_ground
import ladder
import replay_diff_audit as rda


class TestFixBatch34(unittest.TestCase):
    def test_weather_id_10_maps_to_dragon_array(self):
        """官方 weatherId=10 必须映射为 '龙阵'，避免连续 FIELD_DIFF 伪差异。"""
        self.assertEqual(rda._WEATHER_ID_TO_FIELD.get(10), '龙阵')

    def test_anulani_2798_does_not_clear_active_field_when_tot_zero(self):
        """阿努拉尼 2798 恶魔典籍：双方均无可重置正面强化(tot==0)时，不得误清在场化境。"""
        an = ladder.load('阿努拉尼', skills=(2796, 2797, 2798, 2799))
        foe = ladder.load('乾坤武圣', skills=(3698, 3697, 3696, 3694))
        g = ladder.LadderGame([[an], [foe]], seed=1)
        cast_ground(g, 1, '化境', 3, False)
        g.step('m2', 'm1')
        self.assertEqual(g.common_field(), '化境')

    def test_tenglan_3602_atk_boost_only_when_hp_le_foe_after_heal(self):
        """螣岚 3602 灵蛇噬：灵引>=3 回 100 血后，仅当 u.hp <= v.hp 时强化 +1 物攻。"""
        # 情况 A：u.hp > v.hp（对手无回血，结算后仍低于螣岚），不加物攻
        tl = ladder.load('螣岚', skills=(3600, 3602, 3598, 3601))
        foe = ladder.load('塞勒姆', skills=(3810, 3811, 3813, 3814))
        g = ladder.LadderGame([[tl], [foe]], seed=1)
        g.memory[1][0]['lingyin'] = 3
        g.battle.teams[0].front.hp = g.battle.teams[0].front.maximum
        g.battle.teams[1].front.hp = 50
        g.step('m1', 'm2')
        self.assertGreater(g.battle.teams[0].front.hp, g.battle.teams[1].front.hp)
        self.assertEqual(g.battle.teams[0].front.stages.get('攻击', 0), 0)

        # 情况 B：u.hp <= v.hp（回血后仍不高于对手），强化 +1 物攻
        tl2 = ladder.load('螣岚', skills=(3600, 3602, 3598, 3601))
        foe2 = ladder.load('塞勒姆', skills=(3810, 3811, 3813, 3814))
        g2 = ladder.LadderGame([[tl2], [foe2]], seed=1)
        g2.memory[1][0]['lingyin'] = 3
        g2.battle.teams[0].front.hp = 200
        g2.battle.teams[1].front.hp = g2.battle.teams[1].front.maximum
        g2.step('m1', 'm0')
        self.assertGreaterEqual(g2.battle.teams[0].front.stages.get('攻击', 0), 1)


if __name__ == '__main__':
    unittest.main()
