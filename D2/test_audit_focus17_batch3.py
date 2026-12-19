"""Focus17 第 3 批（戴安娜、晨曦凯露儿、极丶魔尾战猫、赫斯提亚）审计回归测试。"""
from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ladder
from extensions214 import cast_ground
import pets


class Focus17Batch3AuditTests(unittest.TestCase):
    def test_daianna_yuning_last_turn_no_self_pp_and_hanbing_expire(self):
        # 玉凝第 5 回合末仍减伤 30%、叠月蚀且回 PP 不回玉凝本身
        g = ladder.LadderGame([[ladder.load('戴安娜')], [ladder.load('火云邪神')]], seed=1)
        g.step('m0', 'm0')  # turn 1: 玉凝 (sustain 5 -> 6)
        for _ in range(3):
            g.step('m1', 'm1')
        # turn 5 为玉凝第 5 回合
        self.assertEqual(g.turn + 1, 5)
        g.pp[0][0][0] = 3
        g.pp[0][0][1] = 2
        g.memory[1][0]['local']['immune'] = g.turn + 5
        pl = pets.get_plugin('戴安娜')
        n, _ = pl.on_segment_after_merge(g, 0, g.spec[0][0], g.memory[0][0], 100, None)
        self.assertEqual(n, 70)
        pl.on_segment_post(g, 0, g.spec[0][0], g.memory[0][0], {'output': 70, 'power_output': 70})
        self.assertEqual(g.memory[0][0]['local'].get('yueshi'), 1)
        self.assertEqual(g.pp[0][0][0], 3)  # 玉凝不回自身 PP
        self.assertEqual(g.pp[0][0][1], 4)  # 其他技能回 2 PP

        # 寒冰裁决过期后退场不复活为永久虚弱
        g2 = ladder.LadderGame([[ladder.load('戴安娜'), ladder.load('墨菲斯')], [ladder.load('墨菲斯')]], seed=1)
        g2.memory[1][0]['local']['power_weak'] = {
            'pct': 25,
            'until': g2.turn - 1,
            'owner': (0, 0),
            'source': [0, 0],
        }
        pl.on_exit(g2, 0, 0, g2.spec[0][0], g2.memory[0][0])
        self.assertFalse(g2.memory[1][0]['local']['power_weak'].get('perm'))

    def test_daianna_bihua_weather_only_crit_and_qinghui_bypass_lock(self):
        # 碧华月蚀>=8 仅在天气下必暴，仅有环境（梦境）时不必暴
        g = ladder.LadderGame([[ladder.load('戴安娜')], [ladder.load('火云邪神')]], seed=1)
        g.memory[0][0]['local']['yueshi'] = 8
        cast_ground(g, 0, '梦境', 5, True)
        out_env = g.resolve(g.battle, 0, g.spec[0][0].skills[2], False)
        self.assertFalse(out_env.get('critical'))

        g2 = ladder.LadderGame([[ladder.load('戴安娜')], [ladder.load('火云邪神')]], seed=1)
        g2.memory[0][0]['local']['yueshi'] = 8
        cast_ground(g2, 0, '阴雨', 5, True)
        out_w = g2.resolve(g2.battle, 0, g2.spec[0][0].skills[2], False)
        self.assertTrue(out_w.get('critical'))

        # 清辉强重置穿透 locked=True
        g3 = ladder.LadderGame([[ladder.load('戴安娜')], [ladder.load('墨菲斯')]], seed=1)
        g3.battle.teams[1].front.stages['魔攻'] = 2
        g3.battle.teams[1].front.locked = True
        g3.step('m1', 'm0')
        self.assertEqual(g3.battle.teams[1].front.stages.get('魔攻', 0), 0)

    def test_chenxi_kailuer_huajing_no_self_restore_and_previous_pp(self):
        # 华景长明回上回合技能 10 PP，且进入初阳后被动一不会恢复华景长明 PP
        g = ladder.LadderGame([[ladder.load('晨曦凯露儿')], [ladder.load('戴安娜')]], seed=1)
        g.pp[0][0][1] = 1  # 扶光东起剩 1 PP
        g.step('m1', 'm0')  # turn 1: 用扶光东起 (slot 1)
        self.assertEqual(g.pp[0][0][1], 0)
        g.step('m0', 'm0')  # turn 2: 华景长明 -> 回上回合扶光东起 10 PP（满5），且自身变0
        self.assertEqual(g.pp[0][0][0], 0)
        self.assertEqual(g.pp[0][0][1], 5)
        # turn 3: 初阳下使用红镜灼炎，华景长明 PP 仍为 0
        g.step('m2', 'm0')
        self.assertEqual(g.pp[0][0][0], 0)

    def test_chenxi_kailuer_fuguang_targets_and_hongjing_last_pp(self):
        # 扶光东起初阳波及仅命中带灼伤标记的敌方场下宠
        g = ladder.LadderGame(
            [[ladder.load('晨曦凯露儿')], [ladder.load('火云邪神'), ladder.load('火云邪神'), ladder.load('火云邪神')]],
            seed=1,
        )
        g.pp[0][0][0] = 0  # 初阳形态
        g.memory[1][1]['zhuoshang'] = True
        hp1_before = g.battle.teams[1].members[1].hp
        hp2_before = g.battle.teams[1].members[2].hp
        g.step('m1', 'm0')  # 扶光东起
        self.assertLess(g.battle.teams[1].members[1].hp, hp1_before)
        self.assertEqual(g.battle.teams[1].members[2].hp, hp2_before)

        # 红镜灼炎初阳形态正确删除对手最近使用技能 2 PP
        g2 = ladder.LadderGame([[ladder.load('晨曦凯露儿')], [ladder.load('戴安娜')]], seed=1)
        g2.pp[0][0][0] = 0
        foe_pp_before = g2.pp[1][0][0]
        g2.step('m2', 'm0')  # 对手先用 m0，晨曦后手红镜灼炎删最近 2 PP
        self.assertEqual(foe_pp_before - g2.pp[1][0][0], 3)  # 1(自身消耗) + 2(红镜删)

    def test_jinqiu_luba_reflects_last_hurt_not_total(self):
        # 金秋路霸仅双倍反弹本回合最后一段先手伤害，而非两段之和
        g = ladder.LadderGame([[ladder.load('极丶魔尾战猫', skills=(2004, 2006, 2005, 90042))], [ladder.load('戴安娜')]], seed=1)
        g.memory[0][0]['local']['immune'] = g.turn + 5
        g.step('m3', 'm1')  # 戴安娜 m1(清辉, pri=11) 先手造成伤害，猫 m3(90042, pri=8) 后手双倍反弹 last_hurt
        foe_loss = g.battle.teams[1].front.maximum - g.battle.teams[1].front.hp
        self.assertGreater(g.last_hurt[0], 0)
        self.assertEqual(foe_loss, g.last_hurt[0] * 2)

    def test_hesitiya_unawake_gender_and_zuixuanfeng_force_crit(self):
        # 未觉醒赫斯提亚入场仍为雌性
        ht_unawake = replace(ladder.load('赫斯提亚'), awake=False)
        g = ladder.LadderGame([[ht_unawake], [ladder.load('戴安娜')]], seed=1)
        self.assertEqual(g.memory[0][0].get('gender'), '雌')

        # 双方同为雌性且敌方场下仅阵亡异性宠 -> 最炫风必定暴击
        foe_male = ladder.load('墨菲斯')
        g2 = ladder.LadderGame([[ladder.load('赫斯提亚')], [ladder.load('戴安娜'), foe_male]], seed=1)
        g2.memory[1][0]['gender'] = '雌'
        g2.memory[1][1]['gender'] = '雄'
        g2.battle.teams[1].members[1].hp = 0  # 场下异性已阵亡
        out_ht = g2.resolve(g2.battle, 0, g2.spec[0][0].skills[1], False)  # m1 = 1731 最炫风
        self.assertTrue(out_ht.get('critical'))

        # 雌性最炫风可给未入场的场下赫斯提亚加魔攻
        g3 = ladder.LadderGame([[ladder.load('赫斯提亚'), ladder.load('赫斯提亚')], [ladder.load('戴安娜')]], seed=1)
        g3.step('m1', 'm0')
        self.assertEqual(g3.battle.teams[0].members[1].stages.get('魔攻', 0), 1)


if __name__ == '__main__':
    unittest.main()
