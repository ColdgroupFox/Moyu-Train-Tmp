"""Batch 27 回归单测：验证 replay_diff_audit.py 三项回放适配升级（不改动战斗引擎与宠物插件）。"""
from collections import Counter
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ladder
import replay_diff_audit as rda


class TestFixBatch27(unittest.TestCase):
    def test_infer_salem_118_vs_119_from_change_skill(self):
        # 情况 A：塞勒姆主动放 3810 后下回合天气为星云(20) -> 推断 118 咏叹调
        ctxs_118 = [
            (1, {'clientOwn': {'id': 3362}, 'clientRival': {'id': 2949}, 'clientField': {'visible': False}}, None, None),
            (2, {'clientOwn': {'id': 3362}, 'clientRival': {'id': 2949}, 'clientField': {'visible': True, 'weatherId': 20}}, None, None),
        ]
        obs_118 = {
            1: {'blocks': [{'kind': 'action', 'actor': {'side': 'self'}, 'skillType': 1, 'skillId': 3810, 'miss': 0}]}
        }
        st118 = Counter()
        inf118 = rda._infer_match_talents(ctxs_118, obs_118, talent_stats=st118)
        self.assertEqual(inf118.get((0, 3362)), 118)
        self.assertEqual(st118['推断:3362->118'], 1)

        # 情况 B：塞勒姆主动放 3810 后下回合仍无天气 -> 推断 119 宣叙调
        ctxs_119 = [
            (1, {'clientOwn': {'id': 3362}, 'clientRival': {'id': 2949}, 'clientField': {'visible': False}}, None, None),
            (2, {'clientOwn': {'id': 3362}, 'clientRival': {'id': 2949}, 'clientField': {'visible': False, 'weatherId': 0}}, None, None),
        ]
        obs_119 = {
            1: {'blocks': [{'kind': 'action', 'actor': {'side': 'self'}, 'skillType': 1, 'skillId': 3810, 'miss': 0}]}
        }
        st119 = Counter()
        inf119 = rda._infer_match_talents(ctxs_119, obs_119, talent_stats=st119)
        self.assertEqual(inf119.get((0, 3362)), 119)
        self.assertEqual(st119['推断:3362->119'], 1)

    def test_sync_round_state_preserves_r1_opening_entry_stages(self):
        t0 = [ladder.load('安麦伦', talent_id=88)]
        t1 = [ladder.load('破晓凯瑞尔')]
        g = ladder.LadderGame([t0, t1], seed=42)
        self.assertEqual(g.battle.teams[0].front.stages.get('攻击'), 1)
        self.assertEqual(g.battle.teams[0].front.stages.get('速度'), 1)
        view = {
            'clientOwn': {'id': 3226, 'hp': 618, 'maxHp': 618, 'stages': [0] * 8, 'buffs': [], 'guards': []},
            'clientRival': {'id': 2585, 'hp': 684, 'maxHp': 684, 'stages': [0] * 8, 'buffs': [], 'guards': []},
            'clientField': {'visible': False},
        }
        ok = rda._sync_round_state(g, view, {0: {3226: 0}, 1: {2585: 0}}, round_no=1)
        self.assertTrue(ok)
        self.assertEqual(g.battle.teams[0].front.stages.get('攻击'), 1)
        self.assertEqual(g.battle.teams[0].front.stages.get('速度'), 1)

    def test_build_match_rosters_loads_real_panel_speed(self):
        panel = {(1, 3226): {'bagMaxHp': 618, 'panelSpeed': 298, 'panelAttack': 480, 'panelDefense': 361, 'panelMagic': 173, 'panelMagicDefense': 324, 'efforts': [252, 252, 0, 0, 0, 0]}}
        ctxs = [(1, {'clientOwn': {'id': 3226, 'maxHp': 618}, 'clientRival': {'id': 2585, 'maxHp': 684}}, panel, None)]
        pets_cat = {3226: {'pet': '安麦伦'}, 2585: {'pet': '破晓凯瑞尔'}}
        pstats = Counter()
        teams, _ = rda._build_match_rosters(ctxs, {}, pets_cat, panel_stats=pstats)
        self.assertEqual(teams[0][0].speed, 298)
        self.assertEqual(teams[0][0].attack, 480)
        self.assertEqual(teams[0][0].ev, (252, 252, 0, 0, 0, 0))
        self.assertEqual(pstats['panel_loaded'], 1)
        self.assertEqual(pstats['default_fallback'], 1)


if __name__ == '__main__':
    unittest.main()
