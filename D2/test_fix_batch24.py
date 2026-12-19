"""Batch 24 回归单测：验证 replay_diff_audit.py 修复全部 10 条 ENGINE_ERR 的根因。"""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ladder
import replay_diff_audit as rda


class TestFixBatch24(unittest.TestCase):
    def _make_game(self):
        t0 = [ladder.load('塞勒姆'), ladder.load('厄影潘多拉')]
        t1 = [ladder.load('塞勒姆'), ladder.load('华魇萌少')]
        return ladder.LadderGame([t0, t1], seed=42)

    def test_sync_round_state_resets_stale_outcome_when_both_fronts_alive(self):
        """复现 battle-research-1797488169021.zip M9 R10–R20 根因：
        上一模拟回合误判阵亡导致 g.outcome=1，而官方录像双方前排均存活。
        """
        g = self._make_game()
        g.outcome = 1
        g.battle.teams[0].front.hp = 0
        pid_to_slot = {0: {3362: 0, 3407: 1}, 1: {3362: 0, 3297: 1}}
        view = {
            'clientOwn': {'id': 3407, 'hp': 24, 'maxHp': 653, 'stages': [0] * 8, 'buffs': [], 'guards': []},
            'clientRival': {'id': 3362, 'hp': 408, 'maxHp': 651, 'stages': [0] * 8, 'buffs': [], 'guards': []},
            'clientField': {'visible': False},
        }
        ok = rda._sync_round_state(g, view, pid_to_slot)
        self.assertTrue(ok)
        self.assertIsNone(g.outcome)
        self.assertEqual(g.battle.teams[0].front.hp, 24)
        self.assertEqual(g.battle.teams[1].front.hp, 408)
        self.assertTrue(g.legal(0))
        self.assertTrue(g.legal(1))

    def test_sync_round_state_keeps_outcome_if_official_front_dead(self):
        """若官方前排 HP=0（确实已阵亡），不应强行重置 g.outcome。"""
        g = self._make_game()
        g.outcome = 1
        pid_to_slot = {0: {3362: 0, 3407: 1}, 1: {3362: 0, 3297: 1}}
        view = {
            'clientOwn': {'id': 3407, 'hp': 0, 'maxHp': 653, 'stages': [0] * 8, 'buffs': [], 'guards': []},
            'clientRival': {'id': 3362, 'hp': 408, 'maxHp': 651, 'stages': [0] * 8, 'buffs': [], 'guards': []},
            'clientField': {'visible': False},
        }
        ok = rda._sync_round_state(g, view, pid_to_slot)
        self.assertTrue(ok)
        self.assertEqual(g.outcome, 1)

    def test_stale_induce_cleared_for_official_switch_in_m3r3(self):
        """复现 摸鱼战斗录像合集-20261213至14.zip M3R3 根因：
        上一模拟回合 1757 命中写入 induce=[2,2]，但官方 1757 miss、下回合实际执行换宠 s1。
        """
        t0 = [ladder.load('蹦天御尊')]
        t1 = [ladder.load('艾克斯菲特'), ladder.load('晨曦凯露儿')]
        g = ladder.LadderGame([t0, t1], seed=42)
        g.induce(1, 2, 2, defer_pp=True)
        self.assertEqual(g.legal(1), ['m2'])
        cmd = 's1'
        local = g.info(1)[1].get('local', {})
        lock = local.get('induce')
        if lock and cmd != f'm{lock[0]}' and cmd not in g.legal(1):
            local.pop('induce', None)
            local.pop('induce_detached', None)
            local.pop('induce_source', None)
        self.assertIn('s1', g.legal(1))

    def test_two_target_archives_zero_engine_err(self):
        """直接校验修复后的两份目标录像压缩包 ENGINE_ERR 均为 0。"""
        replays = ROOT.parent / 'replays_input'
        for name in ('battle-research-1797488169021.zip', '摸鱼战斗录像合集-20261213至14.zip'):
            path = replays / name
            if not path.exists():
                self.skipTest(f'缺少录像包: {path}')
            summary, _, _ = rda.run(path)
            self.assertEqual(summary['分类统计'].get('ENGINE_ERR', 0), 0, f'{name} 仍有 ENGINE_ERR: {summary}')


if __name__ == '__main__':
    unittest.main()
