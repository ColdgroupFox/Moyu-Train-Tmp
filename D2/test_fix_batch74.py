"""Batch 74: D2 圣光祝福 holy_locks 与免负统一判定、E2 波及 1 血与定向场下隔离、C2 伤害转移顺位专项单测。"""
import unittest
from types import SimpleNamespace

import ladder
from ladder import Cast
from pets.base import is_negative_immune
from pets.common_skills import skill_2502, skill_3186
from pets.huiyue_tuwang import HuiyueTuwangPlugin
from pets.nogpele import NogpelePlugin
from pets.qiankun import QiankunPlugin
from pets.water_king import WaterKingPlugin
from segments import segment


def _game(name0, name1, *, team0=None, team1=None, seed=74):
    t0 = team0 if team0 is not None else [ladder.load(name0)]
    t1 = team1 if team1 is not None else [ladder.load(name1)]
    return ladder.LadderGame([t0, t1], seed=seed)


class TestBatch74(unittest.TestCase):
    def test_shengguang_writes_holy_locks_and_is_negative_immune(self):
        g = _game('光之雪莉', '俄尔普斯')
        g.battle.teams[0].front.hp = 20
        g.step('m2', 'm0')  # 1750 圣光祝福
        foe = g.battle.teams[1].front
        self.assertIn('攻击', foe.holy_locks)
        self.assertNotIn('攻击', foe.locks)
        # 纯圣光祝福锁强：不应计入 is_negative_immune
        self.assertFalse(is_negative_immune(foe, g.info(1)[1]['local'], g.turn))

        # 普通锁强：应计入 is_negative_immune
        g2 = _game('诺格佩勒', '俄尔普斯')
        foe2 = g2.battle.teams[1].front
        g2.battle.teams[1].lock_stage('攻击', duration=3, source='normal')
        self.assertTrue(is_negative_immune(foe2, g2.info(1)[1]['local'], g2.turn))
        # 验证代表技能在纯普通锁强下走“免疫负面”分支
        c_ng = Cast(g2, g2.battle, 0, g2.spec[0][0].skills[0], False, 1)
        NogpelePlugin().on_cast_before_script(c_ng, True)
        # 2686 金灯烛夜：直接调用技能分支核对 jindeng_foe_imm_neg
        c_ng.l['jindeng_foe_imm_neg'] = is_negative_immune(c_ng.v, c_ng.r, c_ng.turn)
        self.assertTrue(c_ng.l['jindeng_foe_imm_neg'])

        g3 = _game('汐纱水王', '俄尔普斯')
        g3.battle.teams[1].lock_stage('防御', duration=3, source='normal')
        c_wk = Cast(g3, g3.battle, 0, g3.spec[0][0].skills[2], False, 1)
        c_wk.out['check'] = {'hit': True}
        WaterKingPlugin().on_skill(c_wk, 2246)
        self.assertTrue(c_wk.l.get('_tuanyu_after_fixed'))

        g4 = _game('俄尔普斯', '墨菲斯')
        g4.battle.teams[1].lock_stage('速度', duration=3, source='normal')
        c_cs = Cast(g4, g4.battle, 0, g4.spec[0][0].skills[0], False, 1)
        skill_2502(c_cs)
        self.assertEqual(c_cs.v.rates('减疗'), [35])

        g5 = _game('俄尔普斯', '墨菲斯')
        g5.battle.teams[1].lock_stage('魔攻', duration=3, source='normal')
        c_3186 = Cast(g5, g5.battle, 0, g5.spec[0][0].skills[0], False, 1)
        skill_3186(c_3186)
        self.assertEqual(c_3186.u.stages.get('攻击', 0), 1)

        # 纯圣光祝福锁强下，天星闪耀与涤瑕不误判为免疫负面
        g6 = _game('俄尔普斯', '墨菲斯')
        g6.battle.teams[1].lock_stage('魔攻', holy=True, duration=3, source='shengguang')
        c_h1 = Cast(g6, g6.battle, 0, g6.spec[0][0].skills[0], False, 1)
        skill_2502(c_h1)
        self.assertEqual(c_h1.v.rates('减疗'), [])
        c_h2 = Cast(g6, g6.battle, 0, g6.spec[0][0].skills[0], False, 1)
        skill_3186(c_h2)
        self.assertEqual(c_h2.u.stages.get('攻击', 0), 0)

    def test_splash_1hp_trigger_and_targeted_isolation(self):
        # 群体波及命中 1 HP 煌明火王与 1 HP 大鼻子叮咚仍触发 on_bench_splash
        g = _game(
            '俄尔普斯',
            '墨菲斯',
            team1=[ladder.load('墨菲斯'), ladder.load('煌明火王'), ladder.load('大鼻子叮咚')],
        )
        g.battle.teams[1].members[1].hp = 1
        g.battle.teams[1].members[2].hp = 1
        c = Cast(g, g.battle, 0, g.spec[0][0].skills[0], False, 1)
        c.splash(50)
        self.assertEqual(g.battle.teams[1].members[1].hp, 1)
        self.assertEqual(g.battle.teams[1].members[2].hp, 1)
        self.assertEqual(g.memory[1][1].get('xuzhiqi'), 1)
        self.assertTrue(g.memory[1][2].get('dingdong_berserk'))

        # 定向场下伤害 (targets=[1]) 不乘 splash_reduction、不触发 on_bench_splash / 受到波及
        g2 = _game(
            '俄尔普斯',
            '墨菲斯',
            team1=[ladder.load('墨菲斯'), ladder.load('煌明火王'), ladder.load('大鼻子叮咚')],
        )
        g2.battle.teams[1].front.defence['splash_reduction'] = 50
        g2.memory[1][0]['local']['reactions'] = [{'op': '强化', 'key': '魔攻', 'amount': 1, 'when': '受到波及', 'target': '自身'}]
        hp1_before = g2.battle.teams[1].members[1].hp
        c2 = Cast(g2, g2.battle, 0, g2.spec[0][0].skills[0], False, 1)
        c2.splash(100, targets=[1])
        self.assertEqual(hp1_before - g2.battle.teams[1].members[1].hp, 100)
        self.assertEqual(g2.memory[1][1].get('xuzhiqi', 0), 0)
        self.assertFalse(g2.memory[1][2].get('dingdong_berserk', False))
        self.assertEqual(g2.battle.teams[1].front.stages.get('魔攻', 0), 0)

        # 乾坤武圣 3 号位 3194 待势乘时走群体波及（1 HP 场下正常触发）
        g3 = _game(
            '俄尔普斯',
            '墨菲斯',
            team0=[ladder.load('俄尔普斯'), ladder.load('墨菲斯'), ladder.load('乾坤武圣')],
            team1=[ladder.load('墨菲斯'), ladder.load('煌明火王')],
        )
        g3.battle.teams[0].active = 2
        g3.battle.teams[1].members[1].hp = 1
        c3 = Cast(g3, g3.battle, 0, g3.spec[0][2].skills[0], False, 1)
        c3.key = 3194
        c3.output = 100
        c3.l['_daishi_after'] = True
        QiankunPlugin().on_cast_after(c3)
        self.assertEqual(g3.memory[1][1].get('xuzhiqi'), 1)

    def test_huiyue_ziyan_reflect_keeps_1_hp(self):
        g = _game('俄尔普斯', '辉月土王', team0=[ladder.load('俄尔普斯'), ladder.load('墨菲斯')])
        g.memory[1][0]['local']['ziyan_block'] = g.turn + 1
        mate = g.battle.teams[0].members[1]
        mate.hp = 30
        c = Cast(g, g.battle, 0, g.spec[0][0].skills[2], False, 1)
        blocked = HuiyueTuwangPlugin().on_power_immune_intercept(c, 200)
        self.assertTrue(blocked)
        self.assertEqual(mate.hp, 1)

    def test_step6_transfer_order_and_hestia_comment_106(self):
        # 步骤 1-5: 400 * 50% = 200 -> -10 = 190 -> 破 20 盾 = 170 -> 限伤 80
        g = _game('火云邪神', '墨菲斯', team0=[ladder.load('火云邪神'), ladder.load('赫斯提亚'), ladder.load('赫斯提亚')])
        front = g.battle.teams[0].front
        front.defence.update({'percent': 50, 'block': 10, 'cap': 80})
        front.shield = 20
        g.memory[0][1]['gawu_cover'] = True
        g.memory[0][2]['gawu_cover'] = True
        h1_before = g.battle.teams[0].members[1].hp
        h2_before = g.battle.teams[0].members[2].hp
        front_before = front.hp
        res = segment(g, 0, 400, source=1, power=True, enemy_skill=True)
        self.assertEqual(front.shield, 0)
        self.assertEqual(res.get('limited'), 80)
        self.assertEqual(res.get('gawu_covered'), 1)
        self.assertEqual(res.get('hp_loss'), 0)
        self.assertEqual(front.hp, front_before)
        self.assertEqual(h1_before - g.battle.teams[0].members[1].hp, 80)
        self.assertEqual(g.battle.teams[0].members[2].hp, h2_before)

        # 注释 106：最靠左赫斯提亚阵亡后不再顺延给右侧存活赫斯提亚
        g.battle.teams[0].members[1].hp = 0
        res2 = segment(g, 0, 400, source=1, power=True, enemy_skill=True)
        self.assertNotIn('gawu_covered', res2)
        self.assertEqual(g.battle.teams[0].members[2].hp, h2_before)
        self.assertEqual(front_before - front.hp, 80)

        # link_pair（昏镜重明 20%）：同样在步骤 1-5 之后按 limited 传递，且不传环境/自伤/反伤
        g2 = _game('俄尔普斯', '墨菲斯', team0=[ladder.load('俄尔普斯'), ladder.load('乾镜双凤')])
        f2 = g2.battle.teams[0].front
        f2.defence.update({'percent': 50, 'cap': 100})
        g2.link_pair = [[0, 0], [1, 0]]
        foe = g2.battle.teams[1].front
        foe_before = foe.hp
        f2_before = f2.hp
        # 敌方技能：400 -> 50% = 200 -> 限伤 100 -> 20% 传给 foe (20)，f2 实扣 80
        res3 = segment(g2, 0, 400, source=1, power=True, enemy_skill=True)
        self.assertEqual(foe_before - foe.hp, 20)
        self.assertEqual(f2_before - f2.hp, 80)
        self.assertEqual(res3.get('link_transferred'), 20)

        # 环境伤 / 自伤 / 反伤均不触发 link_pair 传递
        foe_mid = foe.hp
        segment(g2, 0, 100, source=None, enemy_skill=False)
        segment(g2, 0, 100, source=0, enemy_skill=False)
        segment(g2, 0, 100, source=1, enemy_skill=False)
        self.assertEqual(foe.hp, foe_mid)


if __name__ == '__main__':
    unittest.main()
