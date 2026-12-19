"""Batch 30 单元测试：验证动作块 weather 字段精准推断塞勒姆 118/119、琴澜鸣鹤 57/98 推断、以及模拟迷惑残留拦截解除。"""
import unittest
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import replay_diff_audit as rda


class TestFixBatch30(unittest.TestCase):
    def test_infer_salem_uses_own_action_weather_not_opponent_field(self):
        """即使对手同期召出星云，只要己方 3810 动作块 weather==0 且非锁定，应推断为 119 宣叙调。"""
        ctxs = [
            (
                16,
                {
                    'clientOwn': {'id': 3362, 'hp': 500, 'maxHp': 646, 'stages': [0] * 8},
                    'clientRival': {'id': 3362, 'hp': 500, 'maxHp': 646, 'stages': [0] * 8},
                    'clientField': {'visible': True, 'weatherId': 8, 'weatherLeft': 1, 'name': '瘴气环境'},
                },
                None,
                None,
            ),
            (
                17,
                {
                    'clientOwn': {'id': 3362, 'hp': 500, 'maxHp': 646, 'stages': [0] * 8},
                    'clientRival': {'id': 3362, 'hp': 500, 'maxHp': 646, 'stages': [0] * 8},
                    'clientField': {'visible': True, 'weatherId': 20, 'weatherLeft': 6, 'name': '星云天气'},
                },
                None,
                None,
            ),
        ]
        obs = {
            16: {
                'round': 16,
                'blocks': [
                    {'kind': 'action', 'actor': {'side': 'rival'}, 'skillType': 1, 'skillId': 3810, 'weather': 20, 'miss': 0},
                    {'kind': 'action', 'actor': {'side': 'self'}, 'skillType': 1, 'skillId': 3810, 'weather': 0, 'miss': 0},
                ],
            }
        }
        stats = Counter()
        inf = rda._infer_match_talents(ctxs, obs, talent_stats=stats)
        self.assertEqual(inf[(1, 3362)], 118)
        self.assertEqual(inf[(0, 3362)], 119)

    def test_infer_qinlan_57_vs_98_from_entry_stages(self):
        """琴澜鸣鹤入场若带 [+1攻, ..., +1速] 推断 57 猎手；非 R1 全 0 入场推断 98 鹤鸣九皋。"""
        ctxs = [
            (
                1,
                {
                    'clientOwn': {'id': 3266, 'hp': 523, 'maxHp': 523, 'stages': [1, 0, 0, 0, 1, 0, 0, 0]},
                    'clientRival': {'id': 2000, 'hp': 500, 'maxHp': 500, 'stages': [0] * 8},
                    'clientField': {'visible': False, 'weatherId': 100, 'weatherLeft': 0, 'name': ''},
                },
                None,
                None,
            ),
            (
                5,
                {
                    'clientOwn': {'id': 2001, 'hp': 500, 'maxHp': 500, 'stages': [0] * 8},
                    'clientRival': {'id': 3266, 'hp': 523, 'maxHp': 523, 'stages': [0] * 8},
                    'clientField': {'visible': False, 'weatherId': 100, 'weatherLeft': 0, 'name': ''},
                },
                None,
                None,
            ),
        ]
        inf = rda._infer_match_talents(ctxs, {}, talent_stats=Counter())
        self.assertEqual(inf[(0, 3266)], 57)
        self.assertEqual(inf[(1, 3266)], 98)


if __name__ == '__main__':
    unittest.main()
