"""Batch 36 单元测试：验证己方前排 PP 同步(_sync_own_pp)与逐技能 PP_DIFF 判定逻辑及吃药/换宠排除。"""
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ladder
import replay_diff_audit as rda


class TestFixBatch36(unittest.TestCase):
    def setUp(self):
        self.salem = ladder.load('塞勒姆', skills=(3810, 3811, 3813, 3814))
        self.foe = ladder.load('乾坤武圣', skills=(3698, 3697, 3696, 3694))
        self.g = ladder.LadderGame([[self.salem], [self.foe]], seed=1)
        self.pid_to_slot = {0: {self.salem.pid: 0}, 1: {self.foe.pid: 0}}
        self.pets_cat = {self.salem.pid: {'pet': '塞勒姆'}}
        self.skills_cat = {
            (self.salem.pid, 3810): {'skill': '瑶阶惊鸿'},
            (self.salem.pid, 3811): {'skill': '宣叙凝华'},
            (self.salem.pid, 3813): {'skill': '流云天籁'},
            (self.salem.pid, 3814): {'skill': '萦空咏叹'},
        }

    def test_sync_own_pp_updates_all_matching_slots(self):
        """回合开始同步己方前排 4 格实际 PP 到引擎 g.pp。"""
        own_v = {
            'id': self.salem.pid,
            'hp': 400,
            'skills': [
                {'id': 3810, 'pp': 5},
                {'id': 3811, 'pp': 7},
                {'id': 3813, 'pp': 2},
                {'id': 3814, 'pp': 9},
            ],
        }
        pre = rda._sync_own_pp(self.g, own_v, self.pid_to_slot)
        self.assertEqual(pre, {3810: 5, 3811: 7, 3813: 2, 3814: 9})
        self.assertEqual(list(self.g.pp[0][0]), [5, 7, 2, 9])

    def test_check_own_pp_diff_detects_per_skill_mismatch(self):
        """回合结束后逐技能比对引擎 PP 与官方 PP，精准输出 PP_DIFF 记录。"""
        own_v = {'id': self.salem.pid, 'hp': 400}
        pre = {3810: 5, 3811: 7, 3813: 2, 3814: 9}
        self.g.pp[0][0] = [4, 7, 2, 8]
        nxt_view = {
            'clientOwn': {
                'id': self.salem.pid,
                'hp': 380,
                'skills': [
                    {'id': 3810, 'pp': 4},
                    {'id': 3811, 'pp': 6},  # 差 1
                    {'id': 3813, 'pp': 2},
                    {'id': 3814, 'pp': 6},  # 差 2
                ],
            }
        }
        out = rda._check_own_pp_diff(
            self.g, 1, 5, own_v, nxt_view, self.pid_to_slot, pre,
            self.pets_cat, self.skills_cat, switched=False, used_item=False,
        )
        self.assertEqual(len(out), 2)
        by_sk = {r['技能']: (r['官方结果'], r['引擎结果']) for r in out}
        self.assertEqual(by_sk, {'宣叙凝华': ('6', '7'), '萦空咏叹': ('6', '8')})
        self.assertTrue(all(r['类别'] == 'PP_DIFF' for r in out))

    def test_check_own_pp_diff_skips_switch_and_item_turns(self):
        """换宠或吃药回合必须排除，不误报 PP_DIFF。"""
        own_v = {'id': self.salem.pid, 'hp': 400}
        pre = {3810: 5, 3811: 7, 3813: 2, 3814: 9}
        self.g.pp[0][0] = [5, 7, 2, 9]
        nxt_view = {
            'clientOwn': {
                'id': self.salem.pid,
                'hp': 380,
                'skills': [{'id': 3810, 'pp': 1}, {'id': 3811, 'pp': 1}, {'id': 3813, 'pp': 1}, {'id': 3814, 'pp': 1}],
            }
        }
        self.assertEqual(
            rda._check_own_pp_diff(self.g, 1, 5, own_v, nxt_view, self.pid_to_slot, pre,
                                   self.pets_cat, self.skills_cat, switched=True, used_item=False),
            [],
        )
        self.assertEqual(
            rda._check_own_pp_diff(self.g, 1, 5, own_v, nxt_view, self.pid_to_slot, pre,
                                   self.pets_cat, self.skills_cat, switched=False, used_item=True),
            [],
        )


if __name__ == '__main__':
    unittest.main()
