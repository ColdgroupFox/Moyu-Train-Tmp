"""Batch 72 专项回归测试（已随 Batch 78 对齐 2024 roco_status/all.json 口径）。"""
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from random import Random
from types import SimpleNamespace as NS

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import arena
import ladder
import status_core as sc
from audit import Fields, Subject, status_event
from configuration import validate_rules
from mechanics import Action, status_loss
from replay import decision, review_round
from rules28 import default_rules
from timing import selection_plan


class TestBatch72StatusRules(unittest.TestCase):
    def test_sleep_1_to_4_lifecycle_and_default_wake_rates(self):
        self.assertEqual(sc.LIMIT['睡眠'], 4)
        wake = default_rules()['wake']
        self.assertEqual(wake, [33, 50])

        # 第 1 拍 0%，第 2-3 拍按默认 wake 边界判定，第 4 拍 100% 必醒
        self.assertFalse(decision('睡眠', '解除', 0, roll=0)['result'])
        for tick, r in enumerate(wake, start=1):
            with self.subTest(tick=tick, wake_rate=r):
                self.assertTrue(decision('睡眠', '解除', tick, roll=r - 1, sleep_rate=r)['result'])
                self.assertFalse(decision('睡眠', '解除', tick, roll=r, sleep_rate=r)['result'])
        self.assertTrue(decision('睡眠', '解除', 3, roll=99)['result'])

        # 外部配置覆盖（2 元素保留，旧 4 元素截断兼容）
        self.assertEqual(validate_rules({'wake': [10, 20, 40, 80]})[0]['wake'], [10, 20])
        self.assertEqual(validate_rules({'wake': [10, 20]})[0]['wake'], [10, 20])
        cfg = arena.defaults()
        cfg['rules']['wake'] = [12, 24, 50, 80]
        migrated = arena.migrate_panel_config(cfg)
        self.assertEqual(migrated['rules']['wake'], [12, 24])

        # review_round + LadderGame 引擎第 2/3 拍读取 wake 不抛 NeedEvidence
        g = ladder.LadderGame([[ladder.load('塞勒姆')], [replace(ladder.load('寂夜魔王'), awake=False)]], seed=7)
        g.selection = [None, None]
        for tick, expected_rate in ((1, 33), (2, 50)):
            with self.subTest(engine_tick=tick):
                p = Subject(500, 500, ticks={'睡眠': tick})
                rng = Random(0)
                _, _, trace = review_round(
                    [Subject(500, 500), p],
                    (Action(12, 100), Action(8, 90)),
                    Fields(),
                    party=g.battle,
                    engine=g,
                    simulation_rng=rng,
                )
                judge = next(e for e in trace if e['event'] == '判定' and e['kind'] == '睡眠')
                self.assertEqual(judge['rate'], expected_rate)

    def test_confusion_4_turn_cap(self):
        self.assertEqual(sc.LIMIT['混乱'], 4)
        self.assertEqual(sc.rate('混乱', '解除', 0), 70)
        for tick in (1, 2):
            with self.subTest(tick=tick):
                self.assertEqual(sc.rate('混乱', '解除', tick), 50)
                self.assertTrue(decision('混乱', '解除', tick, roll=49)['result'])
                self.assertFalse(decision('混乱', '解除', tick, roll=50)['result'])
        self.assertEqual(sc.rate('混乱', '解除', 3), 100)
        self.assertTrue(decision('混乱', '解除', 3, roll=99)['result'])

    def test_soft_control_selection_at_tick_zero(self):
        # 麻醉 / 迷惑 tick == 0 时立即参与选招禁行（均 50%）
        for k, rate in (('麻醉', 50), ('迷惑', 50)):
            with self.subTest(status=k):
                self.assertEqual(sc.selection_status({k: 0}), k)
                teams = [NS(front=Subject(200, 200, ticks={k: 0})), NS(front=Subject(200, 200))]
                rng = Random(123)
                before = rng.getstate()
                preview = selection_plan(teams, rng, commit=False)
                self.assertEqual(rng.getstate(), before)
                self.assertEqual(preview[0]['kind'], k)
                self.assertEqual(preview[0]['rate'], rate)
                self.assertIsNone(preview[1])

                committed = selection_plan(teams, rng, commit=True)
                self.assertNotEqual(rng.getstate(), before)
                self.assertEqual(committed[0]['rate'], rate)

        # 硬控睡眠 / 冰冻 / 恐惧 tick == 0 仍不触发选招禁行
        for k in ('睡眠', '冰冻', '恐惧'):
            with self.subTest(hard_status=k):
                self.assertIsNone(sc.selection_status({k: 0}))
                teams = [NS(front=Subject(200, 200, ticks={k: 0})), NS(front=Subject(200, 200))]
                rng = Random(123)
                before = rng.getstate()
                self.assertEqual(selection_plan(teams, rng, commit=True), [None, None])
                self.assertEqual(rng.getstate(), before)

        hit_blocked = False
        for seed in range(20):
            g = ladder.LadderGame([[ladder.load('塞勒姆')], [replace(ladder.load('寂夜魔王'), awake=False)]], seed=seed)
            g.battle.teams[1].front.ticks['迷惑'] = 0
            if g.legal(1) == ['wait']:
                hit_blocked = True
                break
        self.assertTrue(hit_blocked)

    def test_high_hp_status_damage_caps(self):
        self.assertEqual(status_loss('诅咒', 1600, 1), 400)
        self.assertEqual(status_loss('诅咒', 2400, 1), 500)
        self.assertEqual(status_loss('烧伤', 2400, 1), 200)
        self.assertEqual(status_loss('中毒', 2400, 1), 200)
        self.assertEqual(status_loss('寄生', 2400, 1), 300)
        self.assertEqual(status_loss('剧毒', 2400, 1), 150)
        self.assertEqual(status_loss('剧毒', 2400, 4), 500)

        p = Subject(2400, 2400, ticks={'烧伤': 0, '诅咒': 0})
        other = Subject(1000, 1000)
        self.assertEqual(status_event(p, other, '烧伤')['loss'], 200)
        self.assertEqual(status_event(p, other, '诅咒')['loss'], 500)
        self.assertEqual(p.hp, 1700)


if __name__ == '__main__':
    unittest.main()
