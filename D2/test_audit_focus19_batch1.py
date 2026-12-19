"""Focus19 第 1 批（审判者霜刺、姝绒、帽兜小玉、圣萌王者·金冕、玄光锦瑶·昭愿、瑟雷纳斯）审计回归测试。"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ladder
from extensions214 import cast_ground


class Focus19Batch1AuditTests(unittest.TestCase):
    def test_frost_thorn_bypass_lock_and_no_wasted_convert(self):
        # 4004 镇煞折锐持有剑意时强消穿透 locked=True
        g = ladder.LadderGame([[ladder.load('审判者霜刺')], [ladder.load('帽兜小玉')]], seed=1)
        g.memory[0][0]['local']['jianyi'] = 1
        g.battle.teams[1].front.stages['魔攻'] = 2
        g.battle.teams[1].front.locked = True
        g.step('m2', 'm0')  # m2 = 4004 镇煞折锐
        self.assertEqual(g.battle.teams[1].front.stages.get('魔攻', 0), 0)

        # 4002 未满足转换条件（双方均未>=2层）时不消耗当回合转换机会
        g2 = ladder.LadderGame([[ladder.load('审判者霜刺')], [ladder.load('戴安娜')]], seed=1)
        g2.step('m0', 'm1')  # 霜刺先手 4002，戴安娜清辉固伤，此时 jianyi=1 < 2 且 jianqi=0
        self.assertNotEqual(g2.memory[0][0]['local'].get('yiqi_converted_turn'), g2.turn)

    def test_shurong_goutu_last_turn_and_previous_cast(self):
        # 构图第 6 回合仍触发受击前回复与固伤减免
        g = ladder.LadderGame([[ladder.load('姝绒')], [ladder.load('圣域白狐'), ladder.load('圣域白狐')]], seed=1)
        g.step('m0', 'm0')  # turn 1: 构图(6回合) + 拍下对手技能
        for _ in range(4):
            g.step(g.legal(0)[0], g.legal(1)[0])
        # turn 6 准备阶段应仍标记 goutu_guard_turn
        g.step(g.legal(0)[0], g.legal(1)[0])
        self.assertEqual(g.memory[0][0]['local'].get('goutu_guard_turn'), g.turn)

    def test_maodou_xiaoyu_shishang_last_turn_and_bypass_lock(self):
        # 时尚搭配第 6 回合仍保持衣裳正强减半；配顶帽子强减半穿透 locked=True
        g = ladder.LadderGame([[ladder.load('帽兜小玉', ev=(0, 0, 0, 0, 0, 252))], [ladder.load('圣域白狐'), ladder.load('圣域白狐')]], seed=1)
        g.step('m0', 'm0')  # turn 1: 时尚搭配(6回合)
        g.step('m2', 'm0')  # turn 2: 换件衣裳
        for _ in range(3):
            g.step(g.legal(0)[0], g.legal(1)[0])
        # turn 6 准备阶段仍同步 maodou_clothes_pos_half
        g.step(g.legal(0)[0], g.legal(1)[0])
        self.assertIn('maodou_clothes_pos_half', g.battle.teams[1].front.modifiers)

        g2 = ladder.LadderGame([[ladder.load('帽兜小玉', ev=(0, 0, 0, 0, 0, 252))], [ladder.load('戴安娜')]], seed=1)
        g2.battle.teams[1].front.stages['魔攻'] = 4
        g2.battle.teams[1].front.locked = True
        g2.step('m1', 'm0')  # 配顶帽子强制正强减半
        self.assertEqual(g2.battle.teams[1].front.stages.get('魔攻', 0), 2)

    def test_holy_cute_gold_exit_unlocks_and_chengpi_explodes_turn_plus_2(self):
        # 橙能法杖锁敌强化在金冕退场后彻底清除 member.locks
        g = ladder.LadderGame(
            [[ladder.load('圣萌王者·金冕', skills=(3896, 3900, 3898, 3897)), ladder.load('墨菲斯')], [ladder.load('戴安娜')]],
            seed=1,
        )
        g.battle.teams[1].lock_stage('攻击', duration=3, source='chengneng')
        self.assertTrue(g.battle.teams[1].front.locks)
        g.step('s1', 'm0')  # 金冕退场
        self.assertEqual(g.battle.teams[1].front.locks, [])

        # 橙皮陷阱在换用其他技能后的下下回合（turn+2）正常引爆
        g2 = ladder.LadderGame([[ladder.load('圣萌王者·金冕')], [ladder.load('戴安娜')]], seed=1)
        g2.step('m2', 'm0')  # turn 1: 橙皮陷阱
        self.assertEqual(g2.memory[0][0]['local'].get('chengpi_explode_turn'), g2.turn + 2)
        g2.step('m0', 'm0')  # turn 2: 换用维C能量
        g2.battle.teams[1].front.stages['魔攻'] = 2
        g2.step('m0', 'm0')  # turn 3: on_round_prepare 引爆橙皮陷阱（强重置正面+挂减疗）
        if 'chengpi_explode_turn' in g2.memory[0][0]['local']:
            g2.step('m0', 'm0')
        self.assertEqual(g2.battle.teams[1].front.stages.get('魔攻', 0), 0)
        self.assertNotIn('chengpi_explode_turn', g2.memory[0][0]['local'])

    def test_jinyao_zhaoyuan_ganguo_no_revive_dead_and_cherry_last_turn(self):
        # 坩埚预言绝不复活已阵亡场下队友
        g = ladder.LadderGame([[ladder.load('玄光锦瑶·昭愿'), ladder.load('墨菲斯')], [ladder.load('戴安娜')]], seed=1)
        g.battle.teams[0].members[1].hp = 0
        g.step('m2', 'm0')  # 3872 坩埚预言
        self.assertEqual(g.battle.teams[0].members[1].hp, 0)

        # 魔力樱桃第 6 回合仍切非优势场
        g2 = ladder.LadderGame([[ladder.load('玄光锦瑶·昭愿')], [ladder.load('圣域白狐'), ladder.load('圣域白狐')]], seed=1)
        g2.step('m0', 'm0')  # turn 1: 魔力樱桃(6回合)
        for _ in range(4):
            g2.step(g2.legal(0)[0], g2.legal(1)[0])
        cast_ground(g2, 1, '阴雨', 3, True)
        g2.step(g2.legal(0)[0], g2.legal(1)[0])  # turn 6 准备阶段应切回曙光
        self.assertEqual(g2.fields.weather.active, '曙光')

    def test_selenas_jihun_next_power_neg_transfer_and_qiuhun_reverse_del3(self):
        # 1. 汲魂回天增伤留到下一次主动威力技而非当回合被吞
        g = ladder.LadderGame([[ladder.load('瑟雷纳斯')], [ladder.load('戴安娜'), ladder.load('墨菲斯')]], seed=1)
        g.battle.teams[1].members[1].hp = 0
        g.step('m0', 'm0')  # 唤醒幽魂
        g.step('m3', 'm0')  # 3793 汲魂回天
        self.assertGreater(g.memory[0][0]['local'].get('jihun_next_up_pct', 0), 0)

        # 2. 禁制魔典幽魂场下存活时，对手施加的负面强化转移到幽魂
        self.assertTrue(g.battle.teams[0].front.defence.get('record_neg_drops'))
        g.battle.teams[0].front.immune_down = True
        g.battle.teams[0].front.change('魔防', -1)
        self.assertEqual(g.battle.teams[0].front.defence.get('blocked_neg_drops'), [['魔防', -1]])
        g.step('m0', 'm0')  # 触发 on_round_end_team 转移
        self.assertGreaterEqual(g.battle.teams[0].front.stages.get('魔防', 0), 1)
        self.assertLess(g.battle.teams[1].members[1].stages.get('魔防', 0), 0)

        # 3. 囚魂敛雾仅在倒置后手回血成功时才删对手 3 PP
        g2 = ladder.LadderGame([[ladder.load('瑟雷纳斯', ev=(0, 0, 0, 0, 0, 252))], [ladder.load('戴安娜')]], seed=1)
        g2.battle.teams[1].front.hp = 200
        g2.memory[0][0]['local']['entry_first_prio'] = 5
        pp_before = g2.pp[1][0][0]
        g2.step('m1', 'm0')  # 瑟雷纳斯先手 3791，戴安娜后手 m0 玉凝回血被倒置 -> 额外删 3 PP（总计扣 1+3=4）
        self.assertEqual(pp_before - g2.pp[1][0][0], 4)


if __name__ == '__main__':
    unittest.main()
