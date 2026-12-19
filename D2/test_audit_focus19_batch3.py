"""Focus19 第 3 批（破启幽王、战钺蟠龙、禁之舜舜、普之舜舜、辉月土王、圣灵草王、蹦天御尊）审计回归测试。"""
from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ladder
from extensions214 import cast_ground


class Focus19Batch3AuditTests(unittest.TestCase):
    def test_poqi_youwang_unawake_pp_loss_and_ningling_prev_cast(self):
        # 1. awake=False 时轮回阵期间主动用 2432 仍扣 1 PP
        pq = replace(ladder.load('破启幽王'), awake=False)
        g = ladder.LadderGame([[pq], [ladder.load('戴安娜')]], seed=1)
        g.step('m0', 'm0')  # 轮回阵
        pp_before = g.pp[0][0][1]
        g.step('m1', 'm0')  # 2432 永夜临
        self.assertEqual(pp_before - g.pp[0][0][1], 2)  # 1(自身消耗) + 1(轮回阵被动)

        # 2. 凝灵击分别删对手本回合与上回合不同技能 PP
        g2 = ladder.LadderGame([[ladder.load('破启幽王', ev=(0, 0, 0, 0, 0, 252))], [ladder.load('戴安娜')]], seed=1)
        g2.step('m0', 'm0')  # 戴安娜用 m0
        pp0_before = g2.pp[1][0][0]
        pp1_before = g2.pp[1][0][1]
        g2.step('m2', 'm1')  # 破启 2430 凝灵击，戴安娜用 m1
        self.assertGreater(pp0_before - g2.pp[1][0][0], 0)  # 上回合 m0 被删
        # 玉凝受击可能回补 PP，按实际流水区分主动消耗和凝灵击删除。
        deleted = {s['slot']:s['actual'] for e in g2.last_pp
                   if e['kind']=='删除' and e['side']==1 for s in e['slots']}
        self.assertEqual(deleted, {0:-2, 1:-2})
        self.assertTrue(any(e['kind']=='主动选择' and e['side']==1 and
                            s['slot']==1 and s['before']==pp1_before and s['spent']==1
                            for e in g2.last_pp for s in e['slots']))

    def test_zhanyue_panlong_zhibi_clear_weather_and_zhentian_bypass_lock(self):
        # 知彼益己正确清除非锁定天气并免控删 2 PP
        g = ladder.LadderGame([[ladder.load('战钺蟠龙')], [ladder.load('火云邪神')]], seed=1)
        cast_ground(g, 0, '阴雨', 5, True)
        pp_before = list(g.pp[1][0])
        g.step('m1', 'm0')  # 2413 知彼益己
        self.assertEqual(g.fields.weather.active, '')
        self.assertGreaterEqual(g.memory[0][0]['local'].get('immune', -1), g.turn)
        self.assertEqual(pp_before[1] - g.pp[1][0][1], 2)

        # 震天龙吟强重置自身穿透 locked=True
        g2 = ladder.LadderGame([[ladder.load('战钺蟠龙')], [ladder.load('戴安娜')]], seed=1)
        g2.battle.teams[0].front.stages['魔攻'] = 2
        g2.battle.teams[0].front.locked = True
        g2.step('m2', 'm0')  # 2415 震天龙吟
        self.assertEqual(g2.battle.teams[0].front.stages.get('魔攻', 0), 0)

    def test_shunshun_shensheng_respects_no_cleanse_dot(self):
        # 神圣庇护尊重 no_cleanse_dot，不清除烧伤等 DOT
        g = ladder.LadderGame([[ladder.load('普之舜舜')], [ladder.load('戴安娜')]], seed=1)
        g.battle.teams[0].front.ticks['烧伤'] = 1
        g.battle.teams[0].front.ticks['冰冻'] = 1
        g.battle.teams[0].front.defence['no_cleanse_dot'] = True
        g.resolve(g.battle, 0, g.spec[0][0].skills[0], False)  # 90003 神圣庇护
        self.assertIn('烧伤', g.battle.teams[0].front.ticks)
        self.assertNotIn('冰冻', g.battle.teams[0].front.ticks)

    def test_huiyue_tuwang_xingyue_and_didong_on_switch_skill(self):
        # 星月吟次回合换用其他技能仍正确触发 50% 已损精力回复
        g = ladder.LadderGame([[ladder.load('辉月土王')], [ladder.load('火云邪神')]], seed=1)
        g.battle.teams[0].front.hp = 100
        g.step('m0', 'm0')  # turn 1: 2034 星月吟
        hp_after_t1 = g.battle.teams[0].front.hp
        g.step('m3', 'm0')  # turn 2: 换用 2037 混天沌地，准备阶段仍触发 50% 已损回血
        self.assertGreater(g.battle.teams[0].front.hp, hp_after_t1)

        # 地动山摇恐惧被免疫后，换用其他技能仍连续触发 10% 回血 + 1 PP
        g2 = ladder.LadderGame([[ladder.load('辉月土王', skills=(2034, 2035, 2036, 2038))], [ladder.load('火云邪神')]], seed=1)
        g2.memory[1][0]['local']['immune'] = g2.turn + 5
        g2.battle.teams[0].front.hp = 100
        g2.pp[0][0][1] = 2
        g2.step('m3', 'm0')  # turn 1: 2038 地动山摇（恐惧免疫）
        self.assertEqual(g2.memory[0][0]['local'].get('didong_regen_left'), 2)
        g2.step('m0', 'm0')  # turn 2: 换用 m0，准备阶段触发地动再生
        self.assertEqual(g2.memory[0][0]['local'].get('didong_regen_left'), 1)

    def test_shengling_caowang_caozhishouhu_and_manteng_formula(self):
        # 草之守护重置己方正面并仅在重置自身成功时锁敌强化，己方退场立即解锁
        g = ladder.LadderGame([[ladder.load('圣灵草王'), ladder.load('墨菲斯')], [ladder.load('戴安娜')]], seed=1)
        g.battle.teams[0].front.stages['魔攻'] = 2
        g.step('m1', 'm0')  # 90028 草之守护
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻', 0), 0)
        self.assertTrue(g.battle.teams[1].front.locks)
        g.step('s1', 'm0')  # 圣灵草王退场，锁强立即解除
        self.assertEqual(g.battle.teams[1].front.locks, [])

        # 蔓藤舞动重置失败时不复制强化且公式为 100 + (50 + 20 * grass) * pos_sum
        g2 = ladder.LadderGame([[ladder.load('圣灵草王')], [ladder.load('戴安娜')]], seed=1)
        g2.battle.teams[1].front.stages['魔攻'] = 2
        g2.battle.teams[1].front.locked = True
        hp_before = g2.battle.teams[1].front.hp
        g2.step('m2', 'm0')  # 90029 蔓藤舞动
        self.assertEqual(g2.battle.teams[0].front.stages.get('魔攻', 0), 1)  # 仅束缚免疫+1，不复制敌方 2 级
        # grass=0, pos_sum=2 -> 100 + 50*2 = 200，玉凝减伤 30% -> 140
        self.assertEqual(hp_before - g2.battle.teams[1].front.hp, 140)

    def test_bengtian_yuzun_zhenci_999_on_negative(self):
        # 针刺爆斩有负面时触发 999 固伤并净化回 1756 PP
        g = ladder.LadderGame([[ladder.load('蹦天御尊')], [ladder.load('戴安娜')]], seed=1)
        g.battle.teams[0].front.stages['速度'] = -1
        g.pp[0][0][0] = 2
        g.step('m3', 'm0')  # 1755 针刺爆斩
        self.assertEqual(g.battle.teams[1].front.hp, 0)
        self.assertEqual(g.pp[0][0][0], 3)


if __name__ == '__main__':
    unittest.main()
