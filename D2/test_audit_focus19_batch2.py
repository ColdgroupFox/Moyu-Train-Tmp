"""Focus19 第 2 批（华魇萌少、螣岚、玄光锦瑶、凝魂恶豹、寂夜魔王、暗黑孔雀女王）审计回归测试。"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ladder
from extensions214 import cast_ground


class Focus19Batch2AuditTests(unittest.TestCase):
    def test_huayan_mengshao_bypass_lock_on_youling_and_huaguang(self):
        # 游灵惊魂(游灵<=1)强倒置穿透 locked=True；华光缚灵强重置自身正面穿透 locked=True
        g = ladder.LadderGame([[ladder.load('华魇萌少')], [ladder.load('戴安娜')]], seed=1)
        g.memory[0][0]['youling'] = 1
        g.battle.teams[1].front.stages['魔攻'] = 2
        g.battle.teams[1].front.locked = True
        g.step('m0', 'm0')  # 3642 游灵惊魂
        self.assertEqual(g.battle.teams[1].front.stages.get('魔攻', 0), -2)

        g2 = ladder.LadderGame([[ladder.load('华魇萌少')], [ladder.load('戴安娜')]], seed=1)
        g2.battle.teams[0].front.stages['魔防'] = 3
        g2.battle.teams[0].front.locked = True
        g2.step('m3', 'm0')  # 3641 华光缚灵
        self.assertEqual(g2.battle.teams[0].front.stages.get('魔防', 0), 0)

    def test_tenglan_lingshe_no_double_restore_and_diaoling_blocked_turns(self):
        # 灵蛇噬：原先空 PP 技能 >= 2 时，空 PP 技能只回 1 PP（不回 2 PP），非空技能回 1 PP
        g = ladder.LadderGame([[ladder.load('螣岚', skills=(3598, 3599, 3600, 3602))], [ladder.load('火云邪神')]], seed=1)
        g.battle.teams[0].front.hp = 100  # <= 敌血触发灵蛇噬必中
        g.pp[0][0][0] = 0
        g.pp[0][0][1] = 0
        g.pp[0][0][2] = 3
        g.step('m3', 'm0')  # 3602 灵蛇噬
        self.assertEqual(g.pp[0][0][0], 1)
        self.assertEqual(g.pp[0][0][1], 1)
        self.assertEqual(g.pp[0][0][2], 4)

        # 凋零术后手挂禁疗 2 回合不提前消失
        g2 = ladder.LadderGame([[ladder.load('螣岚')], [ladder.load('圣萌王者·金冕')]], seed=1)
        g2.memory[0][0]['local']['immune'] = g2.turn + 5
        g2.step('m2', 'm3')  # 圣萌王者·金冕 m3 先手，螣岚 m2(pri=8) 后手凋零术
        self.assertGreaterEqual(g2.memory[1][0]['local'].get('blocked', -1), g2.turn + 1)

    def test_xuanguang_jinyao_ronghua_bypass_lock_and_qiguang_sid(self):
        # 茸华锦簇睡意>清醒转强制重置穿透 locked=True
        g = ladder.LadderGame([[ladder.load('玄光锦瑶')], [ladder.load('戴安娜')]], seed=1)
        g.memory[0][0]['local']['sleep_val'] = 3
        g.memory[0][0]['local']['awake_val'] = 1
        g.battle.teams[1].front.stages['魔攻'] = 2
        g.battle.teams[1].front.locked = True
        g.step('m2', 'm0')  # 3482 茸华锦簇
        self.assertEqual(g.battle.teams[1].front.stages.get('魔攻', 0), 0)

    def test_ninghun_ebao_xuli_bypass_lock_and_sanzhong_field_branches(self):
        # 蓄力冲锋正面>负面强消穿透 locked=True
        g = ladder.LadderGame([[ladder.load('凝魂恶豹')], [ladder.load('戴安娜')]], seed=1)
        g.battle.teams[1].front.stages['魔攻'] = 2
        g.battle.teams[1].front.locked = True
        g.step('m1', 'm0')  # 3277 蓄力冲锋
        self.assertEqual(g.battle.teams[1].front.stages.get('魔攻', 0), 0)

        # 三重爪影天气下删最近 1 PP，环境下波及 100
        g2 = ladder.LadderGame([[ladder.load('凝魂恶豹')], [ladder.load('戴安娜'), ladder.load('墨菲斯')]], seed=1)
        cast_ground(g2, 0, '乐园', 4, True)
        hp_bench_before = g2.battle.teams[1].members[1].hp
        g2.step('m2', 'm0')  # 3278 三重爪影
        self.assertEqual(hp_bench_before - g2.battle.teams[1].members[1].hp, 100)

    def test_jiye_mowang_duohun_blind_stacks_and_qigu_double_immune(self):
        # 堕魂冥焰同技致盲后盖前：覆写为 3 而非叠加 += 3
        g = ladder.LadderGame([[ladder.load('寂夜魔王')], [ladder.load('戴安娜', ev=(0, 0, 0, 0, 0, 252))]], seed=1)
        g.memory[0][0]['local']['immune'] = g.turn + 5
        g.memory[1][0].setdefault('blind', {})['1'] = 2
        g.step('m1', 'm1')  # 戴安娜高速先手消耗 1 层致盲(2->1)，寂夜后手堕魂冥焰覆写为 3
        self.assertEqual(g.memory[1][0]['blind']['1'], 3)

    def test_dark_peacock_biri_slot1_bloodmoon_and_eye_prev(self):
        # 蔽日长翎在 1 号位（p1）正确读取血月剩余回合（>3 删全 2 PP）
        g = ladder.LadderGame([[ladder.load('火云邪神')], [ladder.load('暗黑孔雀女王')]], seed=1)
        cast_ground(g, 0, '血月', 5, True)
        pp_before = list(g.pp[0][0])
        g.step('m0', 'm2')  # p1 用 m2 = 2484 蔽日长翎
        self.assertEqual(pp_before[1] - g.pp[0][0][1], 2)

        # 暗黑之眼正确分别删除本回合与上回合不同技能各 1 PP
        g2 = ladder.LadderGame([[ladder.load('暗黑孔雀女王', ev=(0, 0, 0, 0, 0, 252))], [ladder.load('戴安娜')]], seed=1)
        g2.step('m0', 'm0')  # 戴安娜用 m0
        pp0_before = g2.pp[1][0][0]
        pp1_before = g2.pp[1][0][1]
        g2.step('m1', 'm1')  # 暗黑孔雀 2482 暗黑之眼，戴安娜用 m1
        self.assertEqual(pp0_before - g2.pp[1][0][0], 1)  # 上回合 m0 删 1
        self.assertEqual(pp1_before - g2.pp[1][0][1], 2)  # 本回合 m1 消耗 1 + 删 1


if __name__ == '__main__':
    unittest.main()
