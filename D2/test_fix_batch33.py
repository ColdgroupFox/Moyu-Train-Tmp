"""Batch 33 单元测试：严守 B34（场下厄影替死不补记魔能）并在跳过回合观测到主动 3913 magic+1 时补记魔能。"""
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ladder
import replay_diff_audit as rda


class TestFixBatch33(unittest.TestCase):
    def test_skipped_turn_shadow_ko_does_not_charge_mana_b34(self):
        """B34：跳过回合发生场下厄影队友替死阵亡时，只标记 dead=True，不补记潘多拉魔能。"""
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
        self.assertEqual(g.memory[0][1].get('mana', 0), 0)

    def test_skipped_turn_3913_magic_up_charges_mana(self):
        """跳过回合（如对手吃药）中潘多拉主动 3913 观测到自身 magic+1（条款 3）时，补记 1 层魔能。"""
        p0 = ladder.load('晨曦凯露儿')
        p1 = ladder.load('厄影潘多拉', skills=(3914, 3913, 3912, 3910))
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[p0, p1], [foe]], seed=1)
        g.battle.teams[0].active = 1
        bench_state = {}
        blocks = [{
            'kind': 'action',
            'actor': {'side': 'self', 'slot': 2},
            'skillType': 1,
            'skillId': 3913,
            'impacts': [{'side': 'self', 'slot': 2, 'props': {'magic': 1}}],
        }]
        rda._record_bench_from_blocks(g, blocks, bench_state, skipped_turn=True)
        self.assertEqual(g.memory[0][1].get('mana', 0), 1)


if __name__ == '__main__':
    unittest.main()
