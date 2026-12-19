"""Batch 28 单元测试：验证 replay_diff_audit.py 静默场地同步、隐藏状态与场下厄影/存活保留、场地 ID 映射。"""
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ladder
import replay_diff_audit as rda


class TestFixBatch28(unittest.TestCase):
    def test_silent_board_sync_does_not_trigger_salem_song_or_melody(self):
        salem = ladder.load('塞勒姆', skills=(3810, 3811, 3812, 3813), talent_id=118)
        foe = ladder.load('安麦伦')
        g = ladder.LadderGame([[salem], [foe]], seed=1)
        pid_to_slot = {0: {3362: 0}, 1: {1001: 0}}
        mem = g.memory[0][0]
        mem['melody'] = 1
        mem['songs'] = 0

        # 第 1 次同步：星云天气
        view1 = {
            'clientOwn': {'id': 3362, 'hp': 600, 'maxHp': 646, 'stages': [0] * 8, 'guards': []},
            'clientRival': {'id': 1001, 'hp': 500, 'maxHp': 600, 'stages': [0] * 8, 'guards': []},
            'clientField': {'visible': True, 'weatherId': 20, 'weatherLeft': 5, 'name': '星云天气'},
        }
        rda._sync_round_state(g, view1, pid_to_slot, round_no=2)
        self.assertEqual(g.common_field(), '星云')
        self.assertEqual(mem.get('melody', 0), 1)
        self.assertEqual(mem.get('songs', 0), 0)

        # 第 2 次同步：切到冰雹天气（若误调 clear_board / cast_ground 会伪造 songs+1 / melody+1）
        view2 = {
            'clientOwn': {'id': 3362, 'hp': 580, 'maxHp': 646, 'stages': [0] * 8, 'guards': []},
            'clientRival': {'id': 1001, 'hp': 480, 'maxHp': 600, 'stages': [0] * 8, 'guards': []},
            'clientField': {'visible': True, 'weatherId': 3, 'weatherLeft': 5, 'name': '冰雹天气'},
        }
        rda._sync_round_state(g, view2, pid_to_slot, round_no=3)
        self.assertEqual(g.common_field(), '冰雹')
        self.assertEqual(mem.get('melody', 0), 1)
        self.assertEqual(mem.get('songs', 0), 0)

        # 第 3 次同步：清空场地，依然不得触发 on_board_change
        view3 = {
            'clientOwn': {'id': 3362, 'hp': 560, 'maxHp': 646, 'stages': [0] * 8, 'guards': []},
            'clientRival': {'id': 1001, 'hp': 460, 'maxHp': 600, 'stages': [0] * 8, 'guards': []},
            'clientField': {'visible': False, 'weatherId': 100, 'weatherLeft': 0, 'name': ''},
        }
        rda._sync_round_state(g, view3, pid_to_slot, round_no=4)
        self.assertEqual(g.common_field(), '')
        self.assertEqual(mem.get('melody', 0), 1)
        self.assertEqual(mem.get('songs', 0), 0)

    def test_bench_shadow_and_dead_state_preserved_across_rounds(self):
        pandora = ladder.load('厄影潘多拉')
        ally = ladder.load('安麦伦')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[pandora, ally], [foe]], seed=1)
        pid_to_slot = {0: {2001: 0, 2002: 1}, 1: {3362: 0}}
        bench_state = {(0, 1): {'hp': 0, 'shadow': True, 'dead': True}}

        view = {
            'clientOwn': {'id': 2001, 'hp': 500, 'maxHp': 600, 'stages': [0] * 8, 'guards': []},
            'clientRival': {'id': 3362, 'hp': 550, 'maxHp': 646, 'stages': [0] * 8, 'guards': []},
            'clientField': {'visible': False, 'weatherId': 100, 'weatherLeft': 0, 'name': ''},
        }
        # 即便外部状态误将场下队友置活，同步后仍应恢复真实 dead/shadow 状态
        g.battle.teams[0].members[1].hp = 123
        g.memory[0][1]['shadow'] = False
        rda._sync_round_state(g, view, pid_to_slot, round_no=5, bench_state=bench_state)
        self.assertEqual(g.battle.teams[0].members[1].hp, 0)
        self.assertTrue(g.memory[0][1].get('shadow'))

    def test_weather_id_mapping_includes_batch28_fields(self):
        self.assertEqual(rda._WEATHER_ID_TO_FIELD.get(13), '血月')
        self.assertEqual(rda._WEATHER_ID_TO_FIELD.get(14), '迷宫')
        self.assertEqual(rda._WEATHER_ID_TO_FIELD.get(17), '迷雾')
        self.assertEqual(rda._WEATHER_ID_TO_FIELD.get(23), '风林火山')

    def test_apply_guards_writes_to_active_slot_not_slot_zero(self):
        p0 = ladder.load('安麦伦')
        p1 = ladder.load('厄影潘多拉')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[p0, p1], [foe]], seed=1)
        g.battle.teams[0].active = 1
        rda._apply_guards_to_active(g, 0, {'guards': [{'skillId': 3910, 'turns': 5}]})
        # 只要未抛错且写入了 active 槽位的 local（而非 slot 0），即验证通过
        self.assertIn('local', g.memory[0][1])
        self.assertNotIn('park', g.memory[0][0].get('local', {}))
        self.assertIn('park', g.memory[0][1].get('local', {}))


if __name__ == '__main__':
    unittest.main()
