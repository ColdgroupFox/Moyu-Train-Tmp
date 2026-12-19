"""Batch 32 单元测试：验证 teamHp/厄影场下状态同步、跳过回合替死魔能补记与残留硬控清理。"""
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ladder
import replay_diff_audit as rda


class TestFixBatch32(unittest.TestCase):
    def test_record_bench_team_hp_and_shadow_speed_neg(self):
        """teamHp 同步场下真实血量；潘多拉动作触发队友 speed -1 时标记 shadow 与速度负面。"""
        p0 = ladder.load('晨曦凯露儿')
        p1 = ladder.load('厄影潘多拉', skills=(3914, 3913, 3912, 3910))
        p2 = ladder.load('圣湮伊莱娜')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[p0, p1, p2], [foe]], seed=1)
        g.battle.teams[0].active = 1
        bench_state = {}
        blocks = [{
            'kind': 'action',
            'actor': {'side': 'self', 'slot': 2},
            'skillId': 3913,
            'impacts': [
                {'side': 'self', 'slot': 1, 'props': {'speed': -1}, 'teamHp': (277, 20, 289, 0, 0, 0)},
                {'side': 'self', 'slot': 3, 'props': {'speed': -1}},
            ],
        }]
        rda._record_bench_from_blocks(g, blocks, bench_state, skipped_turn=False)
        self.assertEqual(bench_state[(0, 0)]['hp'], 277)
        self.assertTrue(bench_state[(0, 0)]['shadow'])
        self.assertTrue(bench_state[(0, 0)]['speed_neg'])
        self.assertFalse(bench_state[(0, 0)]['dead'])
        self.assertTrue(g.memory[0][0]['shadow'])
        self.assertEqual(g.battle.teams[0].members[0].stages.get('速度'), -1)
        self.assertTrue(g.memory[0][2]['shadow'])
        self.assertEqual(g.battle.teams[0].members[2].stages.get('速度'), -1)

    def test_skipped_turn_shadow_ko_charges_pandora_mana(self):
        """道具跳过回合发生场下厄影队友阵亡时，同步 dead=True 但严守 B34 不补记潘多拉魔能。"""
        p0 = ladder.load('晨曦凯露儿')
        p1 = ladder.load('厄影潘多拉', skills=(3914, 3913, 3912, 3910))
        foe = ladder.load('混沌石王')
        g = ladder.LadderGame([[p0, p1], [foe]], seed=1)
        g.battle.teams[0].active = 1
        g.memory[0][0]['shadow'] = True
        bench_state = {(0, 0): {'hp': 277, 'shadow': True, 'dead': False, 'speed_neg': True}}
        blocks = [{
            'kind': 'action',
            'actor': {'side': 'rival', 'slot': 1},
            'skillId': 1842,
            'impacts': [{'side': 'self', 'slot': 2, 'teamHp': (0, 470, 0, 0, 0, 0)}],
        }]
        rda._record_bench_from_blocks(g, blocks, bench_state, skipped_turn=True)
        self.assertTrue(bench_state[(0, 0)]['dead'])
        self.assertEqual(bench_state[(0, 0)]['hp'], 0)
        # Batch 33 严守 B34：场下厄影队友替死不补记魔能
        self.assertEqual(g.memory[0][1].get('mana', 0), 0)

    def test_active_slot_not_marked_dead_by_team_hp(self):
        """teamHp 中若某槽位等于当前在场 active，不得将其误标记为 dead。"""
        p0 = ladder.load('厄影潘多拉')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[p0], [foe]], seed=1)
        g.battle.teams[0].active = 0
        bench_state = {}
        blocks = [{
            'kind': 'action',
            'actor': {'side': 'rival', 'slot': 1},
            'skillId': 3813,
            'impacts': [{'side': 'self', 'slot': 1, 'teamHp': (0, 0, 0, 0, 0, 0)}],
        }]
        rda._record_bench_from_blocks(g, blocks, bench_state, skipped_turn=False)
        self.assertFalse(bench_state[(0, 0)]['dead'])


if __name__ == '__main__':
    unittest.main()
