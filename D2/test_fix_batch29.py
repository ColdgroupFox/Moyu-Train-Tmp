"""Batch 29 单元测试：验证 4 个 P0 确定性反例修复与结论边界。"""
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ladder
import replay_diff_audit as rda


class TestFixBatch29(unittest.TestCase):
    def test_wuying_tengwu_summons_rain_6_turns(self):
        """实测 1797667525228 M1R4/M2R4：腾雾游空 (3634) 召出阴雨天气 6 回合。"""
        wy = ladder.load('雾影灵仙', skills=(3634, 3631, 3632, 3633))
        foe = ladder.load('混沌石王', skills=(1840, 1842, 1839, 1838))
        g = ladder.LadderGame([[wy], [foe]], seed=1)
        g.battle.teams[0].front.hp = wy.hp // 2
        g.step('m0', 'm1')
        self.assertEqual(g.common_field(), '阴雨')
        self.assertGreaterEqual(g.fields.weather.rounds, 5)

    def test_chenxi_hongjing_first_turn_heals_80_without_bench_burn(self):
        """实测 1797349178774 M1R27：红镜灼炎首回合无场下灼伤时仍触发 +80 保底回复。"""
        cx = ladder.load('晨曦凯露儿', skills=(2331, 2330, 2332, 2333))
        foe = ladder.load('安麦伦')
        g = ladder.LadderGame([[cx], [foe]], seed=1)
        g.battle.teams[0].front.hp = max(1, cx.hp - 200)
        pre_hp = g.battle.teams[0].front.hp
        g.step('m2', 'm0')
        self.assertGreaterEqual(g.battle.teams[0].front.hp - pre_hp, 80)

    def test_qinlan_fuying_uses_observed_slot_order_bug_slot0_for_maze(self):
        """实测 1797670225815 M1R6/M2R6：官方首格为 3494(虫)，浮影撷秀应召出迷宫。"""
        ql = ladder.load('琴澜鸣鹤', skills=(3494, 3496, 3495, 3497))
        foe = ladder.load('混沌石王', skills=(1840, 1842, 1839, 1838))
        g = ladder.LadderGame([[ql], [foe]], seed=1)
        g.step('m3', 'm2')
        self.assertEqual(g.common_field(), '迷宫')

    def test_build_match_rosters_preserves_observed_skill_slot_order(self):
        """验证 _build_match_rosters 优先保留官方快照技能槽位顺序。"""
        pets_cat, _ = rda._augment_cats_with_p13(rda.q.p.source.catalog()[0], rda.q.catalog())
        ctxs = [(
            1,
            {
                'clientOwn': {
                    'id': 3266, 'hp': 500, 'maxHp': 523, 'stages': [0] * 8,
                    'skills': [{'id': 3494, 'pp': 11}, {'id': 3496, 'pp': 12}, {'id': 3495, 'pp': 8}, {'id': 3497, 'pp': 5}],
                },
                'clientRival': {'id': 2456, 'hp': 600, 'maxHp': 622, 'stages': [0] * 8},
                'clientField': {'visible': False, 'weatherId': 100, 'weatherLeft': 0, 'name': ''},
            },
            None,
            None,
        )]
        teams, _ = rda._build_match_rosters(ctxs, {}, pets_cat)
        self.assertEqual([s.sid for s in teams[0][0].skills], [3494, 3496, 3495, 3497])


if __name__ == '__main__':
    unittest.main()
