"""Batch 75 专项单测：PP 双损 3 级优先级、插件 3 级顶替链、强化场地消失当回合、诱导规则修复。"""
import json
import sys
import unittest
from dataclasses import replace
from pathlib import Path

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import arena
import ladder
from effects import Board, Ground
from pets.bengtian_yuzun import BengtianYuzunPlugin
from pets.calliope import CalliopePlugin
from pets.chaos_stone import ChaosStonePlugin
from pets.chenxi_kailuer import ChenxiKailuerPlugin
from pets.lizun_lion import LizunLionPlugin
from pets.shadow_dragon import ShadowDragonPlugin
from pets.shuijing_juren import ShuijingJurenPlugin
from pets.wangpai_lingmao import WangpaiLingmaoPlugin
from rules28 import project
from timing import pressure_cast


def _game(left, right, *, seed=75):
    return ladder.LadderGame(
        [[ladder.load(x) if isinstance(x, str) else x for x in left],
         [ladder.load(x) if isinstance(x, str) else x for x in right]],
        seed=seed,
    )


class TestBatch75Pressure(unittest.TestCase):
    def test_tier2_coexist_no_conflict_and_shield_tier3(self):
        # 庸惟虚灭(2级非火) + 孤壑分疆(2级非石) 共存：不抛 NeedEvidence，火/石/普通系各扣 2 PP 不叠加
        foe_skills = (2674, 1842, 3914, 3910)  # 2674 火, 1842 石, 3914 恶魔(普通非火非石)
        g = _game(
            [ladder.load('煌明火王', skills=(2672, 2674, 2675, 2673))],
            [ladder.load('混沌石王', skills=(1838, 1839, 1840, 1842))],
        )
        g.info(0)[1]['local']['yongwei_nonfire_until'] = g.turn + 3
        g.info(1)[1]['local']['pressure'] = [(2, '石')]
        # 石系技能(1842, slot 3)：被庸惟虚灭(非火)命中 -> 2 PP
        g.selected[1] = 3
        g.pp[1][0][3] = 5
        d_stone = g.pay(1)
        self.assertEqual(d_stone['spent'], 2)
        self.assertEqual(d_stone['pressure_rank'], 2)
        # 普通非火非石技能(1840, slot 2)：两个 2 级同时命中 -> 仍只扣 2 PP（不叠加 3 PP）
        g.selected[1] = 2
        g.pp[1][0][2] = 5
        d_norm = g.pay(1)
        self.assertEqual(d_norm['spent'], 2)
        self.assertEqual(d_norm['pressure_rank'], 2)

        # 火系在庸惟虚灭下（无孤壑分疆）应屏蔽 3 级双损（仅扣 1 PP）
        g2 = _game(
            [ladder.load('煌明火王', skills=(2672, 2674, 2675, 2673))],
            [ladder.load('戮影龙皇')],
        )
        g2.info(1)[1]['local']['yongwei_nonfire_until'] = g2.turn + 3
        pressure_cast(g2.info(1)[1]['local'], 0, [0, 0], g2.turn, 3, 3, '', False,
                      peers=[g2.info(x)[1]['local'] for x in (0, 1)])
        g2.selected[0] = 1  # 2674 火系
        g2.pp[0][0][1] = 5
        d_fire = g2.pay(0)
        self.assertEqual(d_fire['spent'], 1)
        self.assertEqual(d_fire['pressure_rank'], 2)

        # 孤壑分疆(2级非石) 对火系技能扣 2 PP；石系技能屏蔽 3 级双损；且不被后来的 3 级顶掉
        g3 = _game(
            [ladder.load('混沌石王', skills=(1838, 1839, 1840, 1842))],
            [ladder.load('戮影龙皇')],
        )
        c_stone = ladder.Cast(g3, g3.battle, 0, g3.spec[0][0].skills[3], False, 1)
        ChaosStonePlugin().skill_1842(c_stone)
        self.assertIn((2, '石'), g3.info(1)[1]['local'].get('pressure', []))
        self.assertNotIn((3, '石'), g3.info(1)[1]['local'].get('pressure', []))
        # 后施加 3 级非龙双损不应顶掉 2 级孤壑分疆
        pressure_cast(g3.info(0)[1]['local'], 1, [1, 0], g3.turn, 4, 3, '', False,
                      peers=[g3.info(x)[1]['local'] for x in (0, 1)])
        self.assertIn((2, '石'), g3.info(1)[1]['local'].get('pressure', []))
        # 单独测石系屏蔽 3 级双损
        g4 = _game(
            [ladder.load('混沌石王', skills=(1838, 1839, 1840, 1842))],
            [ladder.load('戮影龙皇')],
        )
        g4.info(0)[1]['local']['pressure'] = [(2, '石')]
        pressure_cast(g4.info(1)[1]['local'], 0, [0, 0], g4.turn, 4, 3, '', False,
                      peers=[g4.info(x)[1]['local'] for x in (0, 1)])
        g4.selected[0] = 3  # 1842 石系
        g4.pp[0][0][3] = 5
        d_s4 = g4.pay(0)
        self.assertEqual(d_s4['spent'], 1)
        self.assertEqual(d_s4['pressure_rank'], 2)

        # 同级 2 级双损：火系在 (2, 非火) + (2, 非石) 下因非石命中扣 2 PP，不崩
        g5 = _game(
            [ladder.load('煌明火王', skills=(2672, 2674, 2675, 2673))],
            [ladder.load('混沌石王', skills=(1838, 1839, 1840, 1842))],
        )
        g5.info(1)[1]['local']['yongwei_nonfire_until'] = g5.turn + 3
        g5.info(0)[1]['local']['pressure'] = [(2, '石')]
        g5.selected[0] = 1  # 2674 火系
        g5.pp[0][0][1] = 5
        d_f5 = g5.pay(0)
        self.assertEqual(d_f5['spent'], 2)
        self.assertEqual(d_f5['pressure_rank'], 2)

    def test_tier3_plugin_overwrite_and_json_safe(self):
        # 1. 先晨曦凯露儿 2332 红镜灼炎(extra_pp_cost) -> 后戮影龙皇 2970 杀戮律动(3级非龙)
        cx = ladder.load('晨曦凯露儿', skills=(2331, 2330, 2332, 2333))
        sd = ladder.load('戮影龙皇', skills=(2969, 2970, 2971, 2965))
        g = _game([cx], [sd])
        g.pp[0][0][0] = 1  # 晨曦形态（挂 zhuoshang）
        c_cx = ladder.Cast(g, g.battle, 0, cx.skills[2], False, 1)
        g.selected[1] = 1
        ChenxiKailuerPlugin().skill_2332(c_cx)
        self.assertTrue(g.memory[1][0].get('zhuoshang'))
        self.assertIn('1', g.memory[1][0].get('blind', {}))

        # 后施加 3 级非龙双损覆盖红镜 3 级双损
        peers = [g.info(x)[1]['local'] for x in (0, 1)]
        pressure_cast(g.info(0)[1]['local'], 0, [1, 0], g.turn, 4, 3, '龙', False, peers=peers)
        # 戮影龙皇龙系技能(2970, slot 1) 应只扣 1 PP
        g.selected[1] = 1
        g.pp[1][0][1] = 5
        d_sd = g.pay(1)
        self.assertEqual(d_sd['spent'], 1)
        # 独立标记 zhuoshang 与 blind 仍完整保留
        self.assertTrue(g.memory[1][0].get('zhuoshang'))
        self.assertIn('1', g.memory[1][0].get('blind', {}))

        # 2. 反向：先杀戮律动(3级非龙) -> 后晨曦红镜灼炎(extra_pp_cost) -> 龙系技能扣 2 PP
        g2 = _game([cx], [sd])
        pressure_cast(g2.info(0)[1]['local'], 0, [1, 0], g2.turn, 4, 3, '龙', False,
                      peers=[g2.info(x)[1]['local'] for x in (0, 1)])
        g2.selected[1] = 1
        c_cx2 = ladder.Cast(g2, g2.battle, 0, cx.skills[2], False, 1)
        ChenxiKailuerPlugin().skill_2332(c_cx2)
        g2.pp[1][0][1] = 5
        d_sd2 = g2.pay(1)
        self.assertEqual(d_sd2['spent'], 2)

        # 3. foe_dianzi 被 3 级双损覆盖后仅停用压力位，不删除字典本身
        sj = ladder.load('超强水晶巨人', skills=(3650, 3651, 3652, 1795))
        g3 = _game([sj], [sd])
        g3.memory[0][0]['dianzi'] = True
        c_sj = ladder.Cast(g3, g3.battle, 0, sj.skills[1], False, 1)
        ShuijingJurenPlugin().skill_3651(c_sj)
        self.assertTrue(g3.info(1)[1]['local']['foe_dianzi']['pressure_active'])
        pressure_cast(g3.info(0)[1]['local'], 0, [1, 0], g3.turn, 4, 3, '龙', False,
                      peers=[g3.info(x)[1]['local'] for x in (0, 1)])
        self.assertIn('foe_dianzi', g3.info(1)[1]['local'])
        self.assertFalse(g3.info(1)[1]['local']['foe_dianzi']['pressure_active'])
        g3.selected[1] = 1  # 龙系
        g3.pp[1][0][1] = 5
        self.assertEqual(g3.pay(1)['spent'], 1)

        # 4. Arena.observe() 可正常 JSON 序列化（extra_pp_suppressed 为 list）
        cfg = arena.defaults()
        cfg['teams'] = [[arena.build('晨曦凯露儿')], [arena.build('戮影龙皇')]]
        a = arena.Arena(cfg)
        a.game.info(0)[1]['local']['extra_pp_suppressed'] = [[1, 0]]
        raw = json.dumps(a.observe(), ensure_ascii=False)
        self.assertIn('extra_pp_suppressed', raw)

    def test_nogpele_enhanced_field_expiring_turn_still_pressures(self):
        nog = ladder.load('诺格佩勒')
        foe = replace(ladder.load(ladder.PAN), awake=False)
        g = _game([nog], [foe])
        g.memory[1][0]['local']['immune'] = 99
        g.memory[1][0]['local']['durations'] = {'immune': [0, 99, 1]}
        g.step('m2', 'm3')  # 召加强暴晒
        # 设为剩余 1 回合 -> end_fields 后进入 expired（图标消失当回合）
        g.board = Board((Ground('天气', '暴晒', 1), Ground('天气', '暴晒', 1)))
        g.fields = project(g.board)
        g.end_fields()
        self.assertEqual(g.fields.weather.active, '')
        self.assertEqual(g.order_board().sides[1].name, '暴晒')
        self.assertEqual(g.enhanced_fields, ['暴晒', '暴晒'])
        # 消失当回合选招：对手非火/神火技仍扣 2 PP
        g.selected[1] = 3
        g.pp[1][0][3] = 5
        d_foe = g.pay(1)
        self.assertEqual(d_foe['spent'], 2)
        self.assertEqual(d_foe['pressure_rank'], 1)
        # 诺格佩勒神火技仍以 1 级屏蔽 3 级双损
        pressure_cast(g.info(1)[1]['local'], 0, [0, 0], g.turn, 3, 3, '', False,
                      peers=[g.info(x)[1]['local'] for x in (0, 1)])
        g.selected[0] = 3
        g.pp[0][0][3] = 5
        d_nog = g.pay(0)
        self.assertEqual(d_nog['spent'], 1)
        self.assertEqual(d_nog['pressure_rank'], 1)
        # expire_before_effects 正式清除后，enhanced_fields 清空
        g.expire_before_effects(0, False, lambda *a, **kw: None)
        self.assertEqual(g.enhanced_fields, ['', ''])
        # 诺格佩勒离场后不再触发强化场地双损
        g_exit = _game([nog, ladder.INK], [foe])
        g_exit.step('m2', 'm0')
        g_exit.step('s1', 'm0')
        before_pp = g_exit.pp[1][0][3]
        g_exit.step('m0', 'm3')
        self.assertEqual(before_pp - g_exit.pp[1][0][3], 1)


class TestBatch75Induce(unittest.TestCase):
    def test_wangpai_2549_non_inducible(self):
        wp = ladder.load('王牌灵猫')
        idx = next(i for i, s in enumerate(wp.skills) if s.sid == 2549)
        self.assertFalse(wp.skills[idx].inducible)
        g = _game([wp], [ladder.load('蹦天御尊')])
        self.assertFalse(g.induce(0, idx, 2))

    def test_lizun_3228_deferred_induce_when_pp_zero_then_restored(self):
        lz = ladder.load('砾尊狂狮', skills=(3225, 3226, 3229, 3228))
        foe = ladder.load('墨菲斯')
        g = _game([lz], [foe])
        g.first = 1  # 对手先手，砾尊狂狮后手
        g.selected[1] = 1
        g.info(1)[1]['local']['cast'] = 1
        g.pp[1][0][1] = 0  # 当回合归 0
        c = ladder.Cast(g, g.battle, 0, lz.skills[3], False, 1)
        LizunLionPlugin().skill_3228(c)
        self.assertEqual(g.info(1)[1]['local'].get('induce'), [1, 1])
        # 回合末回复至 >=1 PP -> 下回合被诱导锁定且 0 PP 释放
        g.change_pp(1, 1, slots=[1])
        self.assertEqual(g.legal(1), ['m1'])
        g.prepare_history(['wait', 'm1'])
        g.selected = [None, 1]
        self.assertEqual(g.pay(1)['spent'], 0)

    def test_plugin_induce_recast_failure_clears_existing_induce(self):
        # 1. 蹦天御尊 1757（2回合诱导）：重放时对手切到不可诱导技，立即清除已有诱导
        bt = ladder.load('蹦天御尊', skills=(1756, 1758, 1757, 1755))
        wp = ladder.load('王牌灵猫')
        ni_idx = next(i for i, s in enumerate(wp.skills) if s.sid == 2549)
        g = _game([bt], [wp])
        g.selected[1] = 0
        c1 = ladder.Cast(g, g.battle, 0, bt.skills[2], False, 1)
        BengtianYuzunPlugin().on_skill(c1, 1757)
        self.assertEqual(g.info(1)[1]['local'].get('induce'), [0, 2])
        g.selected[1] = ni_idx  # 不可诱导技
        c2 = ladder.Cast(g, g.battle, 0, bt.skills[2], False, 1)
        BengtianYuzunPlugin().on_skill(c2, 1757)
        self.assertNotIn('induce', g.info(1)[1]['local'])

        # 2. 卡利俄珀 3350、王牌灵猫 2549、砾尊狂狮 3228（先手不满足后手条件）同样立即清除旧诱导
        for name, skills, slot, sid, plugin, kw in [
            ('卡利俄珀', (3349, 3353, 3350, 3351), 2, 3350, CalliopePlugin(), {}),
            ('王牌灵猫', (2548, 2549, 2550, 1213), 1, 2549, WangpaiLingmaoPlugin(), {}),
            ('砾尊狂狮', (3225, 3226, 3229, 3228), 3, 3228, LizunLionPlugin(), {'first': True}),
        ]:
            p = ladder.load(name, skills=skills)
            foe = ladder.load('墨菲斯')
            g_x = _game([p], [foe])
            g_x.info(1)[1]['local']['induce'] = [0, 2]
            g_x.selected[1] = None
            g_x.first = 0 if kw.get('first') else 1
            cx = ladder.Cast(g_x, g_x.battle, 0, p.skills[slot], False, 1)
            if hasattr(plugin, f'skill_{sid}'):
                getattr(plugin, f'skill_{sid}')(cx)
            else:
                plugin.on_skill(cx, sid)
            self.assertNotIn('induce', g_x.info(1)[1]['local'], name)


if __name__ == '__main__':
    unittest.main()
