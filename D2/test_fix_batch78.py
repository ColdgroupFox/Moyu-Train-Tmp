"""Batch 78 回归测试：roco_status/all.json 2024 官方版异常状态对齐（6 项）。"""
import unittest
from random import Random

import arena
import ladder
import status_core as sc
from audit import Subject, status_event
from configuration import validate_rules
from lifecycle import Battle, Team
from mechanics import status_loss
from replay import decision
from rules28 import default_rules, thaw
from segments import segment


class TestBatch78(unittest.TestCase):
    def test_toxic_resets_counter_on_exit_but_keeps_status(self):
        p0 = Subject(800, 800, ticks={'剧毒': 3})
        p1 = Subject(800, 800)
        b = Battle((Team([p0, p1]), Team([Subject(800, 800)])))
        b.switch(0, 1, rng=Random(1))
        self.assertEqual(p0.ticks.get('剧毒'), 0)
        # 重新上场后首次结算应从 1/16 起扣
        b.switch(0, 0, rng=Random(1))
        ev = status_event(p0, b.teams[1].front, '剧毒')
        self.assertEqual(ev['tick'], 1)
        self.assertEqual(ev['theory'], 800 // 16)

    def test_paralysis_block_rate_is_50_percent(self):
        self.assertEqual(sc.rate('麻醉', '禁行', 0), 50)
        self.assertEqual(sc.rate('麻醉', '禁行', 1), 50)
        self.assertTrue(decision('麻醉', '禁行', 0, roll=49)['result'])
        self.assertFalse(decision('麻醉', '禁行', 0, roll=50)['result'])

    def test_sleep_and_deep_sleep_limit_4(self):
        self.assertEqual(sc.LIMIT['睡眠'], 4)
        self.assertEqual(default_rules()['wake'], [33, 50])
        self.assertEqual(sc.rate('睡眠', '解除', 0), 0)
        self.assertEqual(sc.rate('睡眠', '解除', 1, 33), 33)
        self.assertEqual(sc.rate('睡眠', '解除', 2, 50), 50)
        self.assertEqual(sc.rate('睡眠', '解除', 3), 100)
        self.assertEqual(validate_rules({'wake': [10, 20]})[0]['wake'], [10, 20])
        self.assertEqual(validate_rules({'wake': [10, 20, 40, 80]})[0]['wake'], [10, 20])
        cfg = arena.defaults()
        cfg['rules']['wake'] = [12, 24, 60, 90]
        self.assertEqual(arena.migrate_panel_config(cfg)['rules']['wake'], [12, 24])

    def test_confusion_limit_4(self):
        self.assertEqual(sc.LIMIT['混乱'], 4)
        self.assertEqual([sc.rate('混乱', '解除', i) for i in range(4)], [70, 50, 50, 100])
        self.assertTrue(decision('混乱', '解除', 3, roll=99)['result'])

    def test_poison_and_burn_cap_200_parasite_uncapped(self):
        self.assertEqual(status_loss('中毒', 2400, 1), 200)
        self.assertEqual(status_loss('烧伤', 2400, 1), 200)
        self.assertEqual(status_loss('中毒', 1200, 1), 150)
        self.assertEqual(status_loss('寄生', 2400, 1), 300)
        self.assertEqual(status_loss('剧毒', 2400, 4), 500)
        self.assertEqual(status_loss('诅咒', 2400, 1), 500)

    def test_thaw_reads_live_subject_types_and_modifier(self):
        # 静态为水，场上改为火 -> 可解冰冻
        g = ladder.LadderGame([[ladder.load('蓝漪水灵')], [ladder.load('戴安娜')]], seed=1)
        g.battle.teams[0].front.types = ('火',)
        g.battle.teams[1].front.ticks = {'冰冻': 1}
        r = segment(g, 1, 50, source=0, power=True)
        self.assertEqual(r.get('released'), ['冰冻'])
        self.assertNotIn('冰冻', g.battle.teams[1].front.ticks)

        # 修改属性宠物修饰符 -> 水 解烧伤
        src = Subject(100, 100, ('火',))
        src.modify('test', '修改属性宠物', '全部', '水', 1)
        dst = Subject(100, 100, ticks={'烧伤': 1})
        self.assertEqual(thaw(dst, src), ['烧伤'])

        # 静态为双属性但场上改为纯光 -> 不醒普通睡眠
        g2 = ladder.LadderGame([[ladder.load('戴安娜')], [ladder.load('蓝漪水灵')]], seed=1)
        g2.battle.teams[0].front.types = ('光',)
        g2.battle.teams[1].front.ticks = {'睡眠': 1}
        r2 = segment(g2, 1, 50, source=0, power=True)
        self.assertEqual(r2.get('released'), [])
        self.assertIn('睡眠', g2.battle.teams[1].front.ticks)


if __name__ == '__main__':
    unittest.main()
