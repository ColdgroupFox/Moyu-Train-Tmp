"""Batch 25 回归单测：12 只老宠正式接入 ladder.load()、1908 PP=5 及 on_defend_dodge 返回值修复。"""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ladder
import pets as pet_reg
import replay_diff_audit as rda


LEGACY_12 = {
    '提亚': (2393, 0),
    '魔神武王': (2531, 0),
    '敖潜': (2535, 6),
    '泽米娅': (2644, 0),
    '海拉比': (2532, 0),
    '苍流': (2268, 11),
    '赫拉': (2445, 0),
    '青琼灵犬': (2718, 0),
    '清水女皇': (2577, 0),
    '瞌睡王': (113, 0),
    '枫雪傲霜': (3074, 0),
    '耆望磁鹿': (3187, 56),
}


class TestFixBatch25(unittest.TestCase):
    def test_all_12_legacy_pets_load_via_ladder(self):
        for pname, (pid, talent_id) in LEGACY_12.items():
            f = ladder.load(pname)
            self.assertEqual(f.pid, pid, pname)
            self.assertEqual(f.talent_id, talent_id, pname)
            self.assertGreaterEqual(len(f.skills), 1, pname)
            self.assertGreater(f.hp, 0, pname)

    def test_moshen_1908_pp_is_5(self):
        f = ladder.load('魔神武王')
        s1908 = next(s for s in f.skills if s.sid == 1908)
        self.assertEqual(s1908.pp, 5)

    def test_four_plugins_on_defend_dodge_returns_valid_str(self):
        class _DummySkill:
            sure = False

        class _DummyCast:
            def __init__(self, r, first=False):
                self.r = r
                self.turn = 3
                self.first = first
                self.s = _DummySkill()
                self.i = 0
                self.j = 1

        for pname in ('魔神武王', '敖潜', '枫雪傲霜', '耆望磁鹿'):
            pl = pet_reg.get_plugin(pname)
            res_empty = pl.on_defend_dodge(_DummyCast({}))
            self.assertIsInstance(res_empty, str, pname)
            self.assertEqual(res_empty, '', pname)

        self.assertEqual(pet_reg.get_plugin('魔神武王').on_defend_dodge(_DummyCast({'dodge': 3})), '必闪')
        self.assertEqual(pet_reg.get_plugin('耆望磁鹿').on_defend_dodge(_DummyCast({'dodge': 3})), '必闪')
        self.assertEqual(pet_reg.get_plugin('敖潜').on_defend_dodge(_DummyCast({'bihai_dodge_turn': 3})), '闪避后手')
        self.assertEqual(pet_reg.get_plugin('枫雪傲霜').on_defend_dodge(_DummyCast({'gushuang_dodge_turn': 3})), '闪避后手')

    def test_legacy_pets_battle_step_smoke(self):
        g = ladder.LadderGame([[ladder.load('魔神武王')], [ladder.load('敖潜')]], seed=42)
        st = g.step('m0', 'm0')
        self.assertEqual(st['turn'], 1)

    def test_match2_and_match33_zero_engine_err(self):
        replays = ROOT.parent / 'replays_input'
        for zn in ('battle-research-1797576137158.zip', 'battle-research-1797589783182.zip'):
            summary, _, _ = rda.run(replays / zn)
            self.assertEqual(summary['分类统计'].get('ENGINE_ERR', 0), 0, f'{zn}: {summary}')


if __name__ == '__main__':
    unittest.main()
