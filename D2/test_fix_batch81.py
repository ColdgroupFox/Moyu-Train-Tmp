"""Batch 81 专项单测：第三批单视角实机录像 10 项实锤根因修复与 2412 戕钺御体。"""
from types import SimpleNamespace as NS
import unittest

import ladder
import stage_core
from extensions214 import cast_ground
from pets.anmailun import AnmailunPlugin
from pets.audeno import AudenoPlugin
from pets.elisabeth import ElisabethPlugin
from pets.medea import MedeaPlugin
from pets.tenglan import TenglanPlugin
from pets.zhanyue_panlong import ZhanyuePanlongPlugin
from pets.zhiyan_shuaishuai import ZhiyanShuaishuaiPlugin
from phases import sustain


class TestFixBatch81(unittest.TestCase):
    def test_zhiyan_3666_uses_power_landed_not_raw_output(self):
        p0 = ladder.load('织魇帅帅', skills=(3666, 3667, 3665, 3668))
        p1 = ladder.load('钧霆奥德诺', skills=(3385, 3384, 3387, 3383))
        g = ladder.LadderGame([[p0], [p1]], seed=1)
        # 模拟无敌：理论 output>0，但实际落地 power_landed=0 -> 200-0>=100 触发命中+1
        g.info(1)[1]['local']['invincible'] = g.turn + 1
        g.step('m0', 'm0')
        self.assertEqual(g.battle.teams[1].front.stages.get('命中', 0), 1)

        # 直接验证护盾全吸收场景
        g2 = ladder.LadderGame([[p0], [p1]], seed=1)
        g2.battle.teams[1].front.shield = 500
        g2.step('m0', 'm0')
        self.assertEqual(g2.battle.teams[1].front.stages.get('命中', 0), 1)

    def test_stage_core_reset_respects_pos_reduction_and_holy_bless_exempt(self):
        from audit import Subject
        s = Subject(500, 500, ['草'])
        s.stages = {'闪避': -1, '魔防': -2, '攻击': 3}
        s.modify('time_rewound_half', '强化减效正向', '全部', 50, 9999)
        # 负面重置受 50% 强化减效正向影响：-1 -> -1, -2 -> -1
        s.cleanse_down(force=True)
        self.assertEqual(s.stages.get('闪避', 0), -1)
        self.assertEqual(s.stages.get('魔防', 0), -1)
        # 正面强化重置不受强化减效正向影响，正常归 0
        s.change('攻击', mode='reset', force=True)
        self.assertEqual(s.stages.get('攻击', 0), 0)
        # 圣光祝福豁免强化减效正向；曙光（不在 CRIT_CLEAR 内）仍受强化减效正向影响（对齐 M4 R21 实机）
        s.change('闪避', mode='reset', force=True, rule='圣光祝福')
        self.assertEqual(s.stages.get('闪避', 0), 0)
        s.stages['魔防'] = -1
        s.change('魔防', mode='reset', force=True, rule='曙光')
        self.assertEqual(s.stages.get('魔防', 0), -1)

    def test_audeno_3385_deletes_3_pp(self):
        p0 = ladder.load('钧霆奥德诺', skills=(3385, 3384, 3387, 3383))
        p1 = ladder.load('塞勒姆', skills=(3810, 3812, 3813, 3814))
        g = ladder.LadderGame([[p0], [p1]], seed=1)
        g.pp[0][0][3] = 1  # 非力天使确保走常规分支
        g.pp[1][0][0] = 6
        g.step('m0', 'm0')
        # 塞勒姆主动出招耗 1 PP + 3385 删 3 PP = 剩 2 PP（若因先手关系至少被删 3 PP）
        self.assertLessEqual(g.pp[1][0][0], 3)

    def test_elisabeth_rewind_restores_all_skills_including_self(self):
        p0 = ladder.load('汐纱水王')
        p1 = ladder.load('艾莉丝贝斯', skills=(3673, 3674, 3675, 3677))
        f0 = ladder.load('圣湮伊莱娜')
        g = ladder.LadderGame([[p0, p1], [f0]], seed=1)
        # 非首发登场艾莉丝贝斯
        g.step('s1', 'm0')
        el_loc = g.info(0)[1]['local']
        el_loc['non_lead_enter'] = g.turn - 4
        el_loc['rewind_recorded'] = True
        el_loc['rewind_snap'] = {
            'board': [[s.kind, s.name, s.left] for s in g.board.sides],
            'foe_slot': g.battle.teams[1].active,
            'foe_hp': g.battle.teams[1].front.hp,
        }
        g.pp[0][1] = [5, 5, 5, 5]
        # 使用 3675（槽位 2）触发回溯：先扣 1 剩 4，回溯全技 +1 变 5
        g.step('m2', 'm0')
        self.assertEqual(g.info(0)[1]['rewind_left'], 2)
        self.assertEqual(g.pp[0][1][2], 5)
        self.assertEqual(g.pp[0][1][0], 6)

    def test_anmailun_3404_halves_before_hanhai_full(self):
        pl = AnmailunPlugin()
        stages = {'攻击': 6, '速度': 6}
        u = NS(stages=stages, change=lambda k, d, force=False: stages.__setitem__(k, stages[k] + d))
        p = NS(awake=False, skills=[NS(sid=i) for i in (3402, 3405, 3404, 3410)])
        c = NS(
            key=3404, k=2, i=0, j=1, follow=False, output=200,
            s=NS(category='物理', element='土'),
            p=p, u=u, v=NS(hp=100),
            m={'shajin': 5},
            l={'hanhai': 5, '_sifeng_after_halve': True, '_sifeng_theo_total': 6, '_sifeng_next_prio_pending': True},
            turn=1, hanhai_full=True,
            strike=lambda *a, **kw: None,
            restore=lambda *a, **kw: None,
            delete=lambda *a, **kw: None,
        )
        pl.on_cast_after(c)
        # 6 -> 减半 3 -> hanhai_full +1 -> 4；砂金 = ceil(1 + 4*0.5) = 3
        self.assertEqual(stages['攻击'], 4)
        self.assertEqual(stages['速度'], 3)
        self.assertEqual(c.m['shajin'], 3)

    def test_anmailun_3410_clears_field_before_halving_shajin(self):
        p0 = ladder.load('安麦伦', skills=(3402, 3405, 3404, 3410))
        p1 = ladder.load('圣裁战龙王')
        p2 = ladder.load('汐纱水王')
        g = ladder.LadderGame([[p0], [p1, p2]], seed=1)
        cast_ground(g, 0, '沃土', 6, True)
        g.info(0)[1]['shajin'] = 5
        # 制造一个阵亡且满 PP 的敌方队友供 3410 吸收 +2
        g.battle.teams[1].members[1].hp = 0
        g.step('m3', 'm0')
        # 5 层先清场（溢出仍 5）-> 耗半剩 2 -> 吸阵亡宠 +2 得 4
        self.assertEqual(g.info(0)[1]['shajin'], 4)

    def test_anmailun_3405_pre_fixed_kill_still_resets_shajin(self):
        pl = AnmailunPlugin()
        stages = {'攻击': 3}
        u = NS(stages=stages, change=lambda k, d, force=False: stages.__setitem__(k, stages[k] + d))
        c = NS(
            key=3405, k=1, i=0, j=1, follow=False, output=0,
            s=NS(category='物理', element='土'),
            p=NS(awake=False, skills=[NS(sid=i) for i in (3402, 3405, 3404, 3410)]),
            u=u, v=NS(hp=0),
            m={'shajin': 5}, l={'hanhai': 5}, turn=1, hanhai_full=True,
            strike=lambda *a, **kw: None,
            restore=lambda *a, **kw: None,
        )
        pl.on_cast_after(c)
        self.assertEqual(stages['攻击'], 4)
        self.assertEqual(c.m['shajin'], 3)

    def test_medea_2646_no_negative_immunity(self):
        p0 = ladder.load('美狄亚', skills=(2646, 2647, 2648, 2649))
        p1 = ladder.load('艾莉丝贝斯', skills=(3675, 3673, 3674, 3677))
        g = ladder.LadderGame([[p0], [p1]], seed=1)
        g.step('m0', 'm0')
        self.assertFalse(g.battle.teams[0].front.immune_down)
        self.assertLessEqual(g.battle.teams[0].front.stages.get('魔防', 0), -1)

    def test_tenglan_3601_halves_positive_through_immune_down(self):
        p0 = ladder.load('螣岚', skills=(3601, 3600, 3602, 3598))
        p1 = ladder.load('安麦伦', skills=(3402, 3405, 3404, 3410))
        g = ladder.LadderGame([[p0], [p1]], seed=1)
        f1 = g.battle.teams[1].front
        f1.stages['防御'] = 2
        f1.stages['速度'] = 2
        f1.immune_down = True
        g.battle.teams[0].front.maximum = 1200
        g.battle.teams[0].front.hp = 1200
        g.step('m0', 'm1')  # 保留免疫负面与强化，确保螣岚存活结算 3601 降半
        post_f1 = g.battle.teams[1].front
        self.assertEqual(post_f1.stages.get('防御', 0), 1)
        self.assertEqual(post_f1.stages.get('速度', 0), 1)

    def test_zhanyue_2412_qiangyue_yuti(self):
        p0 = ladder.load('战钺蟠龙', skills=(2414, 2413, 2415, 2412))
        p1 = ladder.load('塞勒姆', skills=(3812, 3810, 3813, 3814))
        p1_b = ladder.load('汐纱水王')
        g = ladder.LadderGame([[p0], [p1, p1_b]], seed=1)
        # 首回合用 2412：召唤化境、免控、赋全局封印并反弹威力伤害 1 回合
        g.battle.teams[0].front.hp = 300
        g.step('m3', 'm0')
        self.assertEqual(g.common_field(), '化境')
        self.assertTrue(g.info(0)[1].get('qiangyue_seal'))
        self.assertGreater(g.battle.teams[0].front.hp, 300)
        # 塞勒姆本回合打出威力伤应波及敌场下并触发反弹
        self.assertLess(g.battle.teams[1].members[1].hp, g.battle.teams[1].members[1].maximum)
        self.assertLess(g.battle.teams[1].front.hp, g.battle.teams[1].front.maximum)

        # 次回合（已有封印标记）：对手用变化技避免打碎新刷护盾，应刷新护盾
        g.step('m0', 'm1')
        self.assertGreater(g.battle.teams[0].front.shield, 0)


if __name__ == '__main__':
    unittest.main()
