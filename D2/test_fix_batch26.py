"""Batch 26 回归单测：混沌石王 1725 爆裂碎击正式加载及全量 38+6 零跳过核验。"""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ladder
import pets as pet_reg
import replay_diff_audit as rda


class TestFixBatch26(unittest.TestCase):
    def test_chaos_stone_1725_loads_and_executes(self):
        pl = pet_reg.get_plugin('混沌石王')
        self.assertIn(1725, pl.supplemental_skills)
        skills = (pl.default_skills[0], pl.default_skills[1], pl.default_skills[2], 1725)
        f = ladder.load('混沌石王', skills=skills)
        s1725 = next(s for s in f.skills if s.sid == 1725)
        self.assertEqual(s1725.name, '爆裂碎击')
        self.assertEqual(s1725.pp, 10)
        g = ladder.LadderGame([[f], [ladder.load('赛勒姆') if '赛勒姆' in pet_reg.REGISTRY else ladder.load('塞勒姆')]], seed=42)
        st = g.step('m3', 'm0')
        self.assertEqual(st['turn'], 1)

    def test_zero_skips_across_all_archives(self):
        replays = ROOT.parent / 'replays_input'
        for zn in (
            'battle-research-1797349178774.zip',
            'battle-research-1797488169021.zip',
            'battle-research-1797576137158.zip',
            'battle-research-1797589783182.zip',
            'battle-research-1797661539538.zip',
            '摸鱼战斗录像合集-20261213至14.zip',
            'battle-research-1797667525228.zip',
            'battle-research-1797670225815.zip',
        ):
            summary, _, _ = rda.run(replays / zn)
            self.assertEqual(summary['跳过物种数'], 0, f'{zn} 仍有跳过物种: {summary["跳过原因明细"]}')
            self.assertEqual(summary['分类统计'].get('ENGINE_ERR', 0), 0, f'{zn} 仍有 ENGINE_ERR')


if __name__ == '__main__':
    unittest.main()
