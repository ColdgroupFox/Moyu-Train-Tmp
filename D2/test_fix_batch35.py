"""Batch 35 单元测试：锁定非首发入场 rewind_snap 同步、艾莉丝贝斯时光回溯、乾镜双凤被回溯减半、安麦伦 3405 与寂夜魔王 2713 规则。"""
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from extensions214 import cast_ground
import ladder
import replay_diff_audit as rda


class TestFixBatch35(unittest.TestCase):
    def test_sync_round_state_records_elisabeth_rewind_snap_on_switch_in(self):
        """适配层 _sync_round_state 在非首发入场同步完当回合末场地/血量后，必须补触发 on_round_end_team 记录 rewind_snap。"""
        lead = ladder.load('乾坤武圣', skills=(3698, 3697, 3696, 3694))
        eli = ladder.load('艾莉丝贝斯', skills=(3673, 3674, 3675, 3677))
        foe = ladder.load('乾镜双凤', skills=(2564, 2565, 2566, 2567))
        g = ladder.LadderGame([[lead, eli], [foe]], seed=1)
        g.turn = 5
        eli_max = g.battle.teams[0].members[1].maximum
        foe_max = g.battle.teams[1].members[0].maximum
        pid_to_slot = {
            0: {lead.pid: 0, eli.pid: 1},
            1: {foe.pid: 0},
        }
        view = {
            'clientOwn': {'id': eli.pid, 'hp': eli_max, 'maxHp': eli_max, 'stages': [0] * 8},
            'clientRival': {'id': foe.pid, 'hp': foe_max, 'maxHp': foe_max, 'stages': [0] * 8},
            'clientField': {'weatherId': 100, 'weatherRounds': 0},
        }
        ok = rda._sync_round_state(g, view, pid_to_slot, round_no=6)
        self.assertTrue(ok)
        loc = g.memory[0][1]['local']
        self.assertEqual(loc.get('non_lead_enter'), 5)
        self.assertTrue(loc.get('rewind_recorded'))
        self.assertIsNotNone(loc.get('rewind_snap'))
        self.assertEqual(loc['rewind_snap']['foe_slot'], 0)

    def test_phoenix_2566_halves_positive_stage_when_time_rewound(self):
        """乾镜双凤 2566 麟出凤鸣：正常 +1 魔攻；若已被艾莉丝贝斯回溯(time_rewound)，强化减效正向 50% 向下取整为 0。"""
        ph1 = ladder.load('乾镜双凤', skills=(2564, 2565, 2566, 2567))
        foe1 = ladder.load('乾坤武圣', skills=(3698, 3697, 3696, 3694))
        g1 = ladder.LadderGame([[ph1], [foe1]], seed=1)
        g1.step('m2', 'm0')
        self.assertEqual(g1.battle.teams[0].front.stages.get('魔攻', 0), 1)

        ph2 = ladder.load('乾镜双凤', skills=(2564, 2565, 2566, 2567))
        foe2 = ladder.load('乾坤武圣', skills=(3698, 3697, 3696, 3694))
        g2 = ladder.LadderGame([[ph2], [foe2]], seed=1)
        g2.memory[0][0]['time_rewound'] = True
        g2.battle.teams[0].front.modify('time_rewound_half', '强化减效正向', '全部', 50, 9999)
        g2.step('m2', 'm0')
        self.assertEqual(g2.battle.teams[0].front.stages.get('魔攻', 0), 0)

    def test_anmailun_3405_clear_field_and_jiye_2713_atk_cap(self):
        """确认安麦伦 3405 平川开垒（清场 +1 物攻）与寂夜魔王 2713 呼星唤魅（物攻上限 2）符合官方原文。"""
        am = ladder.load('安麦伦', skills=(3402, 3405, 3404, 3410))
        foe = ladder.load('乾坤武圣', skills=(3698, 3697, 3696, 3694))
        g = ladder.LadderGame([[am], [foe]], seed=1)
        g.battle.teams[0].front.stages.clear()
        cast_ground(g, 1, '曙光', 4, False)
        g.step('m1', 'm0')
        self.assertEqual(g.battle.teams[0].front.stages.get('攻击', 0), 1)

        jm = ladder.load('寂夜魔王', skills=(2710, 2711, 2712, 2713))
        foe2 = ladder.load('乾坤武圣', skills=(3698, 3697, 3696, 3694))
        g2 = ladder.LadderGame([[jm], [foe2]], seed=1)
        g2.battle.teams[0].front.stages['攻击'] = 2
        g2.step('m3', 'm0')
        self.assertEqual(g2.battle.teams[0].front.stages.get('攻击', 0), 2)


if __name__ == '__main__':
    unittest.main()
