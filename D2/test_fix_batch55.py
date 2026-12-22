"""Batch 55（3 费全量静态审计修复第 1 批）专项单测：
覆盖 龙之飞儿、沌之飞儿、伊里斯、伊莉斯、噬元械龙、泷景。
"""
import unittest
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import Mock

import ladder
import pets
from extensions214 import cast_ground
from pets.common_skills import skill_90011, skill_90014, skill_90016
from pets.longjing import LongjingPlugin
from pets.mech_dragon import MechDragonPlugin
from rules28 import ground, project
from segments import segment


def _load(name, *, skills=None, awake=True, **kw):
    p = ladder.load(name, skills=skills, **kw)
    return p if awake else replace(p, awake=False)


def _game(left, right, *, seed=1):
    return ladder.LadderGame([left, right], seed=seed)


class Batch55Tests(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. 伊里斯 / 伊莉斯：2541 雷怒（自身正面强化 + 180 上限）
    # ------------------------------------------------------------------
    def test_2541_leinu_reads_self_stages_and_caps_180(self):
        for name in ('伊里斯', '伊莉斯'):
            with self.subTest(pet=name):
                # 敌方有高正面强化、自身 0 强化 -> 固伤仅 60（不是按敌方算）
                p0 = _load(name, skills=(2541, 3938, 3939, 3941), awake=False)
                p1 = _load('墨菲斯', awake=False)
                g = _game([p0], [p1])
                g.battle.teams[1].front.stages['魔攻'] = 6
                strikes = []
                orig_strike = ladder.Cast.strike
                ladder.Cast.strike = lambda c, amt, *a, **kw: strikes.append(amt) or orig_strike(c, amt, *a, **kw)
                try:
                    g.step('m0', 'm0')
                finally:
                    ladder.Cast.strike = orig_strike
                self.assertIn(60, strikes)

                # 自身 +2 强化 -> 100 固伤；自身 +10 强化 -> 封顶 180 固伤
                for boost, expected in ((2, 100), (10, 180)):
                    g2 = _game([p0], [p1])
                    g2.battle.teams[0].front.stages['魔攻'] = min(6, boost)
                    if boost > 6:
                        g2.battle.teams[0].front.stages['速度'] = boost - 6
                    strikes2 = []
                    ladder.Cast.strike = lambda c, amt, *a, **kw: strikes2.append(amt) or orig_strike(c, amt, *a, **kw)
                    try:
                        g2.step('m0', 'm0')
                    finally:
                        ladder.Cast.strike = orig_strike
                    self.assertIn(expected, strikes2)

                # 雷暴天气不走非雷暴固伤
                g3 = _game([p0], [p1])
                cast_ground(g3, True, '雷暴', 5, True)
                strikes3 = []
                ladder.Cast.strike = lambda c, amt, *a, **kw: strikes3.append(amt) or orig_strike(c, amt, *a, **kw)
                try:
                    g3.step('m0', 'm0')
                finally:
                    ladder.Cast.strike = orig_strike
                self.assertNotIn(60, strikes3)

    def test_3941_yixiao_change_move_still_deletes_2pp(self):
        p0 = _load('伊莉斯', skills=(3938, 3939, 3940, 3941), awake=False)
        p1 = _load('墨菲斯', awake=False)
        g = _game([p0], [p1])
        before = g.pp[1][0][:]
        g.step('m3', 'm0')  # 一啸长空命中墨菲斯变化技 m0 -> 群删 2 PP；但墨菲斯 m0 丹青描风骨后可能回 PP，用未触发回 PP 的立春测试
        p1_lc = _load('立春', awake=False)
        g2 = _game([p0], [p1_lc])
        g2.battle.teams[1].front.stages['闪避'] = -6
        before2 = g2.pp[1][0][:]
        g2.step('m3', 'm0')
        self.assertEqual(g2.pp[1][0][1], before2[1] - 2)

    # ------------------------------------------------------------------
    # 2. 龙之飞儿 / 沌之飞儿：90010 龙威、90013 真龙血脉、90014 圣龙恐吓、90016 口吐冰莲
    # ------------------------------------------------------------------
    def test_90010_longwei_miss_and_fear_fail_grant_atk2(self):
        for name in ('龙之飞儿', '沌之飞儿'):
            with self.subTest(pet=name):
                # 落空 (miss)：自身物攻 +2，不降敌防
                p0 = _load(name, skills=(90010, 1585, 90013, 90014))
                p1 = _load('墨菲斯', awake=False, dodge=9999)
                g = _game([p0], [p1])
                g.step('m0', 'm0')
                self.assertEqual(g.battle.teams[0].front.stages.get('攻击', 0), 2)
                self.assertEqual(g.battle.teams[1].front.stages.get('防御', 0), 0)

                # 命中被免疫恐惧：自身物攻 +2，降敌防
                p1_imm = _load('墨菲斯', awake=False)
                g2 = _game([p0], [p1_imm])
                g2.info(1)[1]['local']['immune'] = g2.turn + 5
                g2.step('m0', 'm0')
                self.assertEqual(g2.battle.teams[0].front.stages.get('攻击', 0), 2)
                self.assertEqual(g2.battle.teams[1].front.stages.get('防御', 0), -1)

                # 命中成功恐惧：不触发物攻 +2
                g3 = _game([p0], [_load('立春', awake=False)])
                g3.step('m0', 'm2')
                self.assertEqual(g3.battle.teams[0].front.stages.get('攻击', 0), 0)

    def test_90013_zhenlong_xuemai_heals_35_percent(self):
        p0 = _load('龙之飞儿', skills=(1584, 1585, 90013, 90014))
        g = _game([p0], [_load('立春', awake=False)])
        front = g.battle.teams[0].front
        front.hp = 100
        front.ticks['中毒'] = 1
        expected = 100 + front.maximum * 35 // 100
        c = ladder.Cast(g, g.battle, 0, p0.skills[2], False, 1)
        from pets.common_skills import skill_90013
        skill_90013(c)
        self.assertNotIn('中毒', front.ticks)
        self.assertEqual(front.hp, expected)

    def test_90014_shenglong_kongxia_full_branches(self):
        # 1. 首回合 miss：不挂 follow、不写 cannot_act_turn、次回合正常可出招
        p0 = _load('龙之飞儿', skills=(1584, 1585, 90013, 90014))
        g_miss = _game([p0], [_load('立春', awake=False, dodge=9999)])
        g_miss.step('m3', 'm2')
        self.assertFalse(g_miss.info(0)[1]['local'].get('follow'))
        self.assertIsNone(g_miss.info(0)[1]['local'].get('cannot_act_turn'))
        self.assertIn('m0', g_miss.legal(0))

        # 2. 首回合命中：次回合锁定 ['wait']，且自动必中清空敌本回合所用技能 PP 并打其当前精力 30%
        g_hit = _game([p0], [_load('墨菲斯', awake=False)])
        g_hit.step('m3', 'm2')
        self.assertEqual(g_hit.legal(0), ['wait'])
        # 第二回合让对手出招 m2（即使对手有极高闪避也必中）
        g_hit.battle.teams[1].front.stages['闪避'] = 6
        foe_hp = g_hit.battle.teams[1].front.hp
        g_hit.step('wait', 'm2')
        self.assertEqual(g_hit.pp[1][0][2], 0)
        self.assertLessEqual(g_hit.battle.teams[1].front.hp, foe_hp - foe_hp * 30 // 100)

        # 3. 次回合对手换宠：回复自身当前精力等额生命
        g_sw = _game([p0], [_load('墨菲斯', awake=False), _load('立春', awake=False)])
        g_sw.step('m3', 'm2')
        self.assertEqual(g_sw.legal(0), ['wait'])
        g_sw.battle.teams[0].front.hp = 150
        g_sw.step('wait', 's1')
        self.assertEqual(g_sw.battle.teams[0].front.hp, 300)

        # 4. 次回合对手 wait（未使用技能）：回复自身当前精力等额生命（直接测 handler 分支）
        healed = []
        c = NS(
            follow=True, i=0, j=1, first=True,
            g=NS(info=lambda s: (None, {'local': {'cast': None}}), selected=[None, None], before=[0, 0]),
            b=NS(teams=[NS(active=0), NS(active=0)]),
            u=NS(hp=180), v=NS(hp=400),
            heal=lambda amt: healed.append(amt),
            delete=Mock(), strike=Mock(),
        )
        skill_90014(c)
        self.assertEqual(healed, [180])
        c.delete.assert_not_called()
        c.strike.assert_not_called()

    def test_90016_koutu_binglian_30pct_and_fixed_dmg(self):
        # 掷骰 30 -> 冰冻 + 120 固伤；掷骰 31 -> 不冰冻 + 120 固伤
        for roll, should_freeze in ((30, True), (31, False)):
            with self.subTest(roll=roll):
                status_calls = []
                strikes = []
                c = NS(
                    i=0, j=1, p=NS(level=100), v=NS(hp=400),
                    g=NS(rng=NS(randint=lambda a, b, r=roll: r)),
                    status=lambda s: status_calls.append(s),
                    strike=lambda amt: strikes.append(amt),
                )
                skill_90016(c)
                self.assertEqual(status_calls, ['冰冻'] if should_freeze else [])
                self.assertEqual(strikes, [120])

    def test_90011_hunluan_longxi_bounce_preserved(self):
        c = NS(i=0, j=1, v=Mock(), first=True, turn=3, l={})
        skill_90011(c)
        c.v.change.assert_called_once_with('攻击', 1)
        self.assertEqual(c.l.get('bounce'), 3)

    # ------------------------------------------------------------------
    # 3. 噬元械龙：2638 电浆雨、2639 铦钢刃、2195 电磁涡轮、充能机甲
    # ------------------------------------------------------------------
    def test_mech_2638_drain_current_hp_and_def_drop_total_pos(self):
        p0 = _load('噬元械龙', skills=(2638, 2639, 2640, 2195))
        p1 = _load('墨菲斯', awake=False)
        # 净化后按敌方当前精力 50% 吸取（敌方最大精力远高于当前精力）
        g = _game([p0], [p1])
        g.battle.teams[0].front.ticks['烧伤'] = 1
        g.battle.teams[1].front.hp = 100
        strikes = []
        orig_strike = ladder.Cast.strike
        ladder.Cast.strike = lambda c, amt, *a, **kw: strikes.append(amt) or orig_strike(c, amt, *a, **kw)
        try:
            g.step('m0', 'm3')
        finally:
            ladder.Cast.strike = orig_strike
        self.assertEqual(strikes[0], 50)

        # 首回合：仅速度 +2（总正面=2）时不降敌防、不波及
        g2 = _game([p0], [_load('墨菲斯', awake=False), _load('立春', awake=False)])
        g2.battle.teams[0].front.stages['速度'] = 2
        g2.battle.teams[1].front.immune_down = True
        bench_before = g2.battle.teams[1].members[1].hp
        g2.step('m0', 'm0')
        self.assertEqual(g2.battle.teams[1].members[1].hp, bench_before)

        # 首回合：仅速度 +1（总正面=1）时降敌防，免疫降防则波及 100
        g3 = _game([p0], [_load('墨菲斯', awake=False), _load('立春', awake=False)])
        g3.battle.teams[0].front.stages['速度'] = 1
        g3.battle.teams[1].front.immune_down = True
        bench_before3 = g3.battle.teams[1].members[1].hp
        c3 = ladder.Cast(g3, g3.battle, 0, p0.skills[0], False, 1)
        g3.selected = [0, 2]
        c3.plugin.skill_2638(c3)
        self.assertEqual(g3.battle.teams[1].members[1].hp, bench_before3 - 100)

    def test_mech_2638_follow_clears_weather_only_when_triggered(self):
        p0 = _load('噬元械龙', skills=(2638, 2639, 2640, 2195))
        g = _game([p0], [_load('墨菲斯', awake=False)])
        cast_ground(g, True, '暴晒', 5, True)
        g.battle.teams[0].front.stages['攻击'] = 1  # 有强化
        g.info(0)[1]['local']['prior_enemy'] = 2  # 与本回合敌招 0 不同
        c = ladder.Cast(g, g.battle, 0, p0.skills[0], True, 1)
        g.selected = [0, 0]
        c.plugin.skill_2638(c)
        self.assertEqual(g.fields.weather.active, '暴晒')

        # 无强化时触发 +1 攻并清除非雷暴天气
        g.battle.teams[0].front.stages.clear()
        c.plugin.skill_2638(c)
        self.assertEqual(g.battle.teams[0].front.stages.get('攻击'), 1)
        self.assertEqual(g.fields.weather.active, '')

    def test_mech_2639_miss_keeps_speed_buff(self):
        p0 = _load('噬元械龙', skills=(2638, 2639, 2640, 2195))
        g = _game([p0], [_load('墨菲斯', awake=False, dodge=9999)])
        g.board = ground('暴晒', 4) and g.board.cast(ground('暴晒', 4))
        g.fields = project(g.board)
        g.battle.teams[0].front.stages['防御'] = -2
        g.pp[0][0][0] = 5
        g.step('m1', 'm0')  # 铦钢刃在有天气时非必中 -> miss
        self.assertEqual(g.battle.teams[0].front.stages.get('防御'), 2)
        self.assertEqual(g.battle.teams[0].front.stages.get('攻击'), 1)
        self.assertEqual(g.battle.teams[0].front.stages.get('速度'), 1)
        self.assertEqual(g.pp[0][0][0], 6)

    def test_mech_charge_cap_without_1571_and_2195_pp_threshold(self):
        pl = MechDragonPlugin()
        p_no = _load('噬元械龙', skills=(2638, 2639, 2640, 2195))
        p_yes = _load('噬元械龙', skills=(2638, 2639, 2640, 1571))
        self.assertEqual(pl.on_segment_after_merge(None, 0, p_no, {'local': {'odd': False, 'caps': 0}}, 500, None)[1], 90)
        self.assertEqual(pl.on_segment_after_merge(None, 0, p_yes, {'local': {'odd': False, 'caps': 0}}, 500, None)[1], 120)

        # 2195 召唤铁壁失败：余 PP=3 删 1，余 PP=2 删 2
        for own_pp, expected_del in ((3, 1), (2, 2)):
            deleted = []
            c = NS(
                k=3, own=[5, 5, 5, own_pp], i=0, j=1, last=0,
                field=lambda *a: False,
                delete=lambda n, slots=None: deleted.append(n),
            )
            pl.skill_2195(c)
            self.assertEqual(deleted, [expected_del])

    # ------------------------------------------------------------------
    # 4. 泷景：3849 甘茗涤虑、3847 黛山拾翠、3848 碧云引风
    # ------------------------------------------------------------------
    def test_longjing_3849_shield_and_pp_delete(self):
        pl = LongjingPlugin()
        for actual, prev_shield, exp_shield, exp_del in (
            (80, 0, 60, 2),
            (81, 0, 0, 1),
            (80, 120, 150, 2),
            (80, 200, 200, 2),
        ):
            with self.subTest(actual=actual, prev_shield=prev_shield):
                deleted = []
                c = NS(
                    key=3849, output=200,
                    u=NS(shield=prev_shield),
                    heal=lambda amt, a=actual: a,
                    delete=lambda n: deleted.append(n),
                )
                pl.on_cast_after(c)
                self.assertEqual(c.u.shield, exp_shield)
                self.assertEqual(deleted, [exp_del])

    def test_longjing_3847_unhurt_shield_and_expel_restore(self):
        p0 = _load('泷景', skills=(3846, 3847, 3848, 3849))
        p1 = _load('墨菲斯', awake=False)
        g = _game([p0], [p1, _load('立春', awake=False)])
        g.info(0)[1]['local']['energy'] = 2
        g.hurt[0] = 0
        g.step('m1', 'm0')  # 未受伤 + 有灵能 -> +80 盾上限 150
        self.assertEqual(g.battle.teams[0].front.shield, 80)

        # 出手前已受伤时不叠盾
        g2 = _game([p0], [p1])
        g2.info(0)[1]['local']['energy'] = 2
        g2.hurt[0] = 50
        g2.step('m1', 'm2')
        self.assertEqual(g2.battle.teams[0].front.shield, 0)

        # 无灵能清灵露驱逐成功：回复自身其他技能 1 PP
        g3 = _game([p0], [_load('墨菲斯', awake=False), _load('立春', awake=False)])
        g3.memory[1][0]['local']['dew'] = 2
        g3.pp[0][0][0] = 3
        g3.step('m1', 'm0')
        self.assertEqual(g3.pp[0][0][0], 4)
        self.assertFalse(g3.info(0)[1]['local'].get('biyun_dmg_up'))

    def test_longjing_3848_first_certain_clear_shield_del2_and_dmg_up(self):
        pl = LongjingPlugin()
        c_cert = NS(key=3848, first=True)
        self.assertTrue(pl.on_check_certain(c_cert, False))

        # 清盾删敌本回合技能 2 PP；空 PP 驱逐失败挂 biyun_dmg_up
        p0 = _load('泷景', skills=(3846, 3847, 3848, 3849))
        p1 = _load('墨菲斯', awake=False)
        g = _game([p0], [p1])
        g.battle.teams[0].front.shield = 100
        g.pp[1][0][0] = 0
        g.battle.teams[1].expel_guard(True, 3)
        pp_before = g.pp[1][0][1]
        g.step('m2', 'm1')  # 敌方主动 m1 耗 1 PP + 清盾删 2 PP = 3
        self.assertEqual(g.battle.teams[0].front.shield, 0)
        self.assertEqual(g.pp[1][0][1], pp_before - 3)
        self.assertTrue(g.info(0)[1]['local'].get('biyun_dmg_up'))


if __name__ == '__main__':
    unittest.main()
