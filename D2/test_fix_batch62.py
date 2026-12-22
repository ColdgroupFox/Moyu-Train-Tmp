"""Batch 62 专项回归测试：战斗暴龙兽、钢铁加鲁鲁兽、渚雷、霆霓、瑟雷纳斯、圣萌王者·金冕、帽兜小玉。"""
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import ladder  # noqa: E402
from extensions214 import cast_ground  # noqa: E402
from pets import get_plugin  # noqa: E402


class _AlwaysZeroRng:
    def randrange(self, n):
        return 0

    def randint(self, a, b):
        return a

    def choice(self, seq):
        return seq[0]


class _HighRollRng:
    """命中判定必中、概率roll按脚本队列控制。"""
    def __init__(self, seq=()):
        self._seq = list(seq)

    def randrange(self, n):
        return self._seq.pop(0) if self._seq else 0

    def randint(self, a, b):
        return b

    def choice(self, seq):
        return seq[0]


class Batch62Tests(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. 战斗暴龙兽 (3103)
    # ------------------------------------------------------------------
    def test_wargreymon_3040_force_above_half_hp(self):
        # 锁定场地令召唤龙阵失败 -> 半血以上强制降物防（穿透 immune_down）
        g1 = ladder.LadderGame([[ladder.load('战斗暴龙兽')], [ladder.load('戴安娜')]], seed=1)
        cast_ground(g1, 0, '锁定', 5, True)
        g1.memory[1][0]['local']['negative'] = g1.turn + 5
        g1.battle.teams[1].front.immune_down = True
        g1.step('m3', 'm2')  # 戴安娜不用防控
        self.assertEqual(g1.battle.teams[1].front.stages.get('防御', 0), -1)

        # 半血以下 + 召唤龙阵失败 -> 非强制降物防（被 immune_down 挡住）
        g2 = ladder.LadderGame([[ladder.load('战斗暴龙兽')], [ladder.load('戴安娜')]], seed=1)
        cast_ground(g2, 0, '锁定', 5, True)
        foe = g2.battle.teams[1].front
        foe.hp = max(1, foe.maximum * 40 // 100)
        g2.memory[1][0]['local']['negative'] = g2.turn + 5
        foe.immune_down = True
        g2.step('m3', 'm2')
        self.assertEqual(g2.battle.teams[1].front.stages.get('防御', 0), 0)

    def test_wargreymon_3035_lowers_both_defs_when_no_positive(self):
        wg = ladder.load('战斗暴龙兽', skills=(3037, 3038, 3039, 3035))
        foe = ladder.load('帽兜小玉')
        g = ladder.LadderGame([[wg], [foe]], seed=1)
        g.memory[1][0]['local']['immune'] = g.turn + 5
        g.memory[0][0]['local']['entry_first_prio'] = 5
        g.step('m3', 'm2')  # 3035 究极破坏炮
        self.assertEqual(g.battle.teams[1].front.stages.get('防御', 0), -1)
        self.assertEqual(g.battle.teams[1].front.stages.get('魔防', 0), -1)

    def test_wargreymon_3038_reverse_heal_when_first_and_fear_immune(self):
        wg = ladder.load('战斗暴龙兽', ev=(0, 0, 0, 0, 0, 252))
        foe = ladder.load('戴安娜')
        g = ladder.LadderGame([[wg], [foe]], seed=1)
        g.memory[0][0]['local']['entry_first_prio'] = 5
        g.memory[1][0]['local']['immune'] = g.turn + 5
        foe_front = g.battle.teams[1].front
        foe_front.hp = foe_front.maximum // 2
        g.step('m1', 'm2')  # 先手 3038 龙兽克星
        self.assertGreaterEqual(g.memory[1][0]['local'].get('reverse', -1), g.turn - 1)
        # 在同回合内验证 heal 被倒置为等量伤害
        g.memory[1][0]['local']['reverse'] = g.turn
        hp_before = g.battle.teams[1].front.hp
        self.assertEqual(g.heal(1, 60), -60)
        self.assertEqual(g.battle.teams[1].front.hp, hp_before - 60)

    def test_wargreymon_3037_immune_negative_5_turns(self):
        g = ladder.LadderGame([[ladder.load('战斗暴龙兽')], [ladder.load('戴安娜')]], seed=1)
        g.step('m0', 'm0')  # 3037 勇气之盾
        self.assertEqual(g.memory[0][0]['local'].get('negative'), g.turn + 5)

    # ------------------------------------------------------------------
    # 2. 钢铁加鲁鲁兽 (3116)
    # ------------------------------------------------------------------
    def test_garuru_3110_base_30_fixed_damage(self):
        mg = ladder.load('钢铁加鲁鲁兽', skills=(3112, 3113, 3115, 3110))
        foe = ladder.load('戴安娜', ev=(252, 0, 0, 0, 0, 0))
        g = ladder.LadderGame([[mg], [foe]], seed=1)
        g.battle.teams[0].front.locked = True
        g.step('m3', 'm2')  # 3110 凯撒锐爪，0 正强时追固伤应为 30
        eff = [e for e in g.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]
        fixed_logs = [e for e in eff['detail']['events'] if e.get('event') == '固伤']
        self.assertTrue(fixed_logs)
        self.assertEqual(fixed_logs[0]['raw'], 30)

    def test_garuru_3113_triggers_with_1_missile(self):
        mg = ladder.load('钢铁加鲁鲁兽', skills=(3112, 3113, 3115, 3116))
        g = ladder.LadderGame([[mg], [ladder.load('戴安娜')]], seed=1)
        g.memory[0][0]['missiles'] = 1
        g.memory[0][0]['axe_missiles'] = 0
        g.battle.teams[0].front.hp = g.battle.teams[0].front.maximum - 200
        hp_before = g.battle.teams[0].front.hp
        g.step('m1', 'm2')  # 3113 加鲁鲁战斧
        self.assertEqual(g.memory[0][0]['missiles'], 0)
        self.assertIsNotNone(g.memory[1][0]['local'].get('garuru_power_cap'))
        self.assertGreater(g.battle.teams[0].front.hp, hp_before)

    def test_garuru_3114_25pct_and_mixed_any_down_90(self):
        mg = ladder.load('钢铁加鲁鲁兽', skills=(3112, 3113, 3115, 3114))
        g = ladder.LadderGame([[mg], [ladder.load('戴安娜')]], seed=1)
        g.memory[1][0]['local']['immune'] = g.turn + 5
        g.pp[0][0][1] = g.spec[0][0].skills[1].pp  # 满 PP 无法回复 -> 触发 6 回合任意伤-90
        foe = g.battle.teams[1].front
        expected_dmg = min(200, foe.maximum * 25 // 100)
        g.step('m3', 'm2')
        eff = [e for e in g.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]
        fixed_logs = [e for e in eff['detail']['events'] if e.get('event') == '固伤']
        self.assertTrue(fixed_logs)
        self.assertEqual(fixed_logs[0]['raw'], expected_dmg)
        ad = g.memory[1][0]['local'].get('garuru_any_down')
        self.assertEqual(ad, [90, g.turn + 5])
        # 验证混合段（主伤 60 + 固伤 50 = 110）合并后扣减 90 -> 20
        pl = get_plugin('钢铁加鲁鲁兽')
        m, f, cap = pl.on_segment_pre(g, 0, g.info(0)[0], g.info(0)[1], 60, 50, None, (), None)
        self.assertEqual((m, f), (60, 50))
        n, cap = pl.on_segment_after_merge(g, 0, g.info(0)[0], g.info(0)[1], m + f, cap)
        self.assertEqual(n, 20)

    def test_garuru_3115_consumes_2_4_6_cycle(self):
        mg = ladder.load('钢铁加鲁鲁兽')
        g = ladder.LadderGame([[mg], [ladder.load('戴安娜'), ladder.load('墨菲斯'), ladder.load('圣裁战龙王')]], seed=1)
        g.memory[0][0]['missiles'] = 30
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum = 5000
        g.step('m2', 'm0')  # 第 1 次：基础 2 + 额外 2 = 4
        self.assertEqual(g.memory[0][0]['missiles'], 26)
        g.battle.teams[1].front.hp = 5000
        g.step('m2', 'm0')  # 第 2 次：基础 4 + 额外 2 = 6
        self.assertEqual(g.memory[0][0]['missiles'], 20)
        g.battle.teams[1].front.hp = 5000
        g.battle.teams[0].front.hp = g.battle.teams[0].front.maximum
        g.pp[0][0][2] = 10
        g.step('m2', 'm0')  # 第 3 次：基础 6 + 额外 2 = 8
        self.assertEqual(g.memory[0][0]['missiles'], 12)

    def test_garuru_3116_burn_5_turns_and_bloodline_guards(self):
        g = ladder.LadderGame([[ladder.load('钢铁加鲁鲁兽')], [ladder.load('戴安娜')]], seed=1)
        g.step('m3', 'm2')  # 3116 鲍尔迪吹息
        self.assertEqual(g.memory[1][0]['local'].get('baoldi_burn_until'), g.turn + 4)

        # 1~4 层导弹仍可全耗免疫异常
        g.memory[0][0]['missiles'] = 3
        self.assertEqual(g.apply_status(0, '烧伤', source=1), '免疫')
        self.assertEqual(g.memory[0][0]['missiles'], 0)

        # 未觉醒时 on_enter 不初始化导弹
        unawake = replace(ladder.load('钢铁加鲁鲁兽'), awake=False)
        g2 = ladder.LadderGame([[unawake], [ladder.load('戴安娜')]], seed=1)
        self.assertEqual(g2.memory[0][0].get('missiles', 0), 0)

    def test_garuru_passive_skips_follow(self):
        g = ladder.LadderGame([[ladder.load('钢铁加鲁鲁兽')], [ladder.load('戴安娜')]], seed=1)
        pl = get_plugin('钢铁加鲁鲁兽')
        g.battle.teams[0].front.hp = 100
        g.memory[0][0]['missiles'] = 10
        g.memory[0][0]['axe_missiles'] = 1
        dummy = SimpleNamespace(
            follow=True, i=0, p=g.info(0)[0], u=g.battle.teams[0].front, m=g.memory[0][0], g=g,
        )
        pl.on_cast_passive(dummy)
        self.assertEqual(g.battle.teams[0].front.hp, 100)

    # ------------------------------------------------------------------
    # 3. 渚雷 (3139)
    # ------------------------------------------------------------------
    def test_zhulei_yongmeng_30_and_3180_rain_no_neg_immune(self):
        z_ym = ladder.load('渚雷', talent_id=2)
        g = ladder.LadderGame([[z_ym], [ladder.load('戴安娜')]], seed=1)
        pl = get_plugin('渚雷')
        phys_cast = SimpleNamespace(p=g.info(0)[0], s=replace(g.info(0)[0].skills[2], magic=False))
        self.assertEqual(pl.on_attack_params(phys_cast), {'atk_flat': 30})
        g.step('m0', 'm0')  # 3180 净水有生
        self.assertEqual(g.fields.weather.active, '阴雨')
        self.assertNotIn('negative', g.memory[0][0]['local'].get('durations', {}))

    def test_zhulei_3181_follow_shuitao_and_restore_threshold(self):
        g = ladder.LadderGame([[ladder.load('渚雷', talent_id=63)], [ladder.load('戴安娜'), ladder.load('墨菲斯')]], seed=1)
        g.pp[0][0][1] = 2  # 3183 灯引日换
        g.pp[0][0][2] = 3  # 3181 逆流：本回合用后剩 3（手动设为 3 验证 >2 仅回 1）
        g.step('m2', 'm2')
        self.assertEqual(g.memory[0][0]['local'].get('shuitao'), 1)
        self.assertEqual(g.fields.weather.active, '血月')
        # 模拟次回合 follow=True：pp=3 仅回灯引日换 1 PP（2 -> 3），且聚水成涛再叠到 2
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
        g.pp[0][0][2] = 3
        g.turn += 1
        g.first = 0
        g.resolve(g.battle, 0, g.info(0)[0].skills[2], True, False)
        self.assertEqual(g.pp[0][0][1], 3)
        self.assertEqual(g.memory[0][0]['local'].get('shuitao'), 2)

        # pp=2 时应回 2 PP
        g2 = ladder.LadderGame([[ladder.load('渚雷', talent_id=63)], [ladder.load('戴安娜'), ladder.load('墨菲斯')]], seed=1)
        g2.pp[0][0][1] = 2
        g2.pp[0][0][2] = 2
        g2.memory[0][0]['local']['follow'] = [2]
        g2.first = 0
        g2.resolve(g2.battle, 0, g2.info(0)[0].skills[2], True, False)
        self.assertEqual(g2.pp[0][0][1], 4)

    def test_zhulei_3182_power_cap_60_and_second_use_heal_70(self):
        g = ladder.LadderGame([[ladder.load('渚雷', talent_id=63)], [ladder.load('戴安娜'), ladder.load('墨菲斯')]], seed=1)
        g.battle.teams[0].front.hp = g.battle.teams[0].front.maximum - 200
        g.step('m3', 'm0')  # 第 1 次使用不回 70
        g.battle.teams[0].front.hp = max(10, g.battle.teams[0].front.hp - 100)
        hp_before_second = g.battle.teams[0].front.hp
        g.step('m3', 'm0')  # 第 2 次使用回 70
        self.assertGreater(g.battle.teams[0].front.hp, hp_before_second)

    def test_zhulei_3183_post_pp_intervals_and_final_pp(self):
        # 使用后 post_pp = 5 -> 回其他 3 个技能各 2 PP，最后置 1
        g = ladder.LadderGame([[ladder.load('渚雷')], [ladder.load('戴安娜')]], seed=1)
        g.pp[0][0] = [1, 6, 1, 1]
        g.step('m1', 'm0')  # 6 -> 5 (post_pp=5)
        self.assertEqual(g.pp[0][0][0], 3)
        self.assertEqual(g.pp[0][0][2], 3)
        self.assertEqual(g.pp[0][0][3], 3)
        self.assertEqual(g.pp[0][0][1], 1)

        # 使用后 post_pp = 0，其余全空 -> 不回其他技能 PP 且本技置 0
        g2 = ladder.LadderGame([[ladder.load('渚雷')], [ladder.load('戴安娜')]], seed=1)
        g2.pp[0][0] = [0, 1, 0, 0]
        g2.step('m1', 'm0')  # 1 -> 0 (post_pp=0)
        self.assertEqual(g2.pp[0][0], [0, 0, 0, 0])

    # ------------------------------------------------------------------
    # 4. 霆霓 (3144)
    # ------------------------------------------------------------------
    def test_tingni_coexist_marks_and_3199_consume_all(self):
        tn = ladder.load('霆霓', skills=(3196, 3197, 3198, 3199), talent_id=64)
        ally = ladder.load('墨菲斯')
        g = ladder.LadderGame([[tn, ally], [ladder.load('戴安娜'), ladder.load('墨菲斯')]], seed=1)
        # 3196 三个 roll: 35% 回PP(0), 20% 回满(0), 10% 自损999(99 跳过自杀!)
        g.rng = _HighRollRng([0, 0, 99, 99, 99, 99, 99, 99, 99, 99])
        g.step('m0', 'm2')  # 3196 -> A
        g.step('m1', 'm2')  # 3197 -> B
        g.rng = _AlwaysZeroRng()
        g.step('m2', 'm2')  # 3198 -> C（减疗 2 回合，非 1000）
        self.assertEqual(g.memory[0][0].get('potion_marks'), ['A', 'B', 'C'])
        foe_mod = g.battle.teams[1].front.modifiers.get('0/0/3198')
        self.assertIsNotNone(foe_mod)
        self.assertLessEqual(foe_mod[3], 2)

        # 换宠后标记不失效（补满双方避免意外退场）
        for m in g.battle.teams[0].members:
            m.hp = m.maximum
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
        g.step('s1', 'm0')
        for m in g.battle.teams[0].members:
            m.hp = m.maximum
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
        g.step('s0', 'm2')
        self.assertEqual(g.memory[0][0].get('potion_marks'), ['A', 'B', 'C'])

        # 附加 D、E 标记并施放 3199：一次性触发并清空，C 减疗=4，E 仅加场下双攻
        g.rng = _HighRollRng([99, 99, 99, 99, 99, 99, 99, 99])
        g.memory[0][0]['potion_marks'].extend(['D', 'E'])
        g.battle.teams[0].front.stages.clear()
        g.battle.teams[0].members[1].stages.clear()
        g.step('m3', 'm2')
        self.assertEqual(g.memory[0][0].get('potion_marks'), [])
        self.assertEqual(g.battle.teams[0].front.stages.get('攻击', 0), 0)  # E 不加场上
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻', 0), 1)  # 仅 B 加场上魔攻
        self.assertEqual(g.battle.teams[0].members[1].stages.get('攻击', 0), 1)
        self.assertEqual(g.battle.teams[0].members[1].stages.get('魔攻', 0), 1)
        c_mod = g.battle.teams[1].front.modifiers.get('0/0/3199')
        self.assertIsNotNone(c_mod)
        self.assertLessEqual(c_mod[3], 4)

    def test_tingni_3204_bench_only_and_1342_elem_record(self):
        tn = ladder.load('霆霓', skills=(3204, 1342, 3197, 3199), talent_id=64)
        ally = ladder.load('墨菲斯')
        g = ladder.LadderGame([[tn, ally], [ladder.load('戴安娜'), ladder.load('墨菲斯')]], seed=1)
        g.rng = _AlwaysZeroRng()
        g.step('m0', 'm2')  # 3204 强化药剂 -> 仅场下双攻+1（戴安娜 m2 不改自身攻击）
        self.assertEqual(g.battle.teams[0].front.stages.get('攻击', 0), 0)
        self.assertEqual(g.battle.teams[0].members[1].stages.get('攻击', 0), 1)
        self.assertEqual(g.battle.teams[1].front.stages.get('攻击', 0), 0)
        self.assertEqual(g.battle.teams[1].members[1].stages.get('攻击', 0), 1)

        g.step('m1', 'm2')  # 1342 超人射线（普通系）也更新 last_excl_elem
        self.assertEqual(g.memory[0][0].get('last_excl_elem'), '普通')

    # ------------------------------------------------------------------
    # 5. 瑟雷纳斯 (3355)
    # ------------------------------------------------------------------
    def test_selenas_3793_uses_ghost_max_hp_and_force_reset_when_dead(self):
        g = ladder.LadderGame([[ladder.load('瑟雷纳斯')], [ladder.load('戴安娜'), ladder.load('墨菲斯')]], seed=1)
        g.battle.teams[1].members[1].hp = 0
        g.step('m0', 'm0')  # 唤醒幽魂
        gm = g.battle.teams[1].members[1]
        gm.hp = 10  # 幽魂残血
        g.step('m3', 'm0')  # 3793 汲魂回天
        eff = [e for e in g.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]
        pw_logs = [e for e in eff['detail']['events'] if e.get('event') == '威力']
        self.assertTrue(pw_logs)
        self.assertGreater(pw_logs[0]['raw'], 80)

        # 幽魂阵亡时强制重置穿透 locked=True
        g.battle.teams[1].members[1].hp = 0
        foe = g.battle.teams[1].front
        foe.hp = foe.maximum
        foe.stages['魔攻'] = 2
        foe.locked = True
        g.step('m3', 'm0')
        self.assertEqual(g.battle.teams[1].front.stages.get('魔攻', 0), 0)

    def test_selenas_bloodline_awake_and_strict_lt_50pct(self):
        sel_unawake = replace(ladder.load('瑟雷纳斯'), awake=False)
        g1 = ladder.LadderGame([[sel_unawake], [ladder.load('戴安娜'), ladder.load('墨菲斯')]], seed=1)
        g1.battle.teams[0].shared['soul_ghost'] = [1, 1]
        g1.battle.teams[1].members[1].hp = 100
        g1.step('m1', 'm0')
        self.assertEqual(g1.battle.teams[1].members[1].hp, 100)

        # 恰好 50% 血时不吸场下幽魂
        g2 = ladder.LadderGame([[ladder.load('瑟雷纳斯')], [ladder.load('戴安娜'), ladder.load('墨菲斯')]], seed=1)
        g2.battle.teams[0].shared['soul_ghost'] = [1, 1]
        front = g2.battle.teams[0].front
        if front.maximum % 2 == 1:
            front.maximum += 1
        front.hp = front.maximum // 2
        gm_before = g2.battle.teams[1].members[1].hp
        g2.step('m2', 'm0')  # 威力技
        self.assertEqual(g2.battle.teams[1].members[1].hp, gm_before)

    # ------------------------------------------------------------------
    # 6. 圣萌王者·金冕 (3402)
    # ------------------------------------------------------------------
    def test_holy_cute_gold_base_def_and_3899_spd_drop_1(self):
        hc = ladder.load('圣萌王者·金冕', ev=(0, 0, 252, 0, 0, 0))
        g = ladder.LadderGame([[hc], [ladder.load('戴安娜')]], seed=1)
        self.assertGreaterEqual(g.info(0)[0].defense, g.info(0)[0].resist)
        g.battle.teams[0].front.change('魔防', 6)
        g.battle.teams[0].front.change('攻击', -2)
        g.step('m0', 'm0')  # 3896 维C能量 -> 应倒置负面攻击到 +2
        self.assertGreater(g.battle.teams[0].front.stages.get('攻击', 0), 0)

        g2 = ladder.LadderGame([[ladder.load('圣萌王者·金冕', ev=(0, 0, 252, 0, 0, 0))], [ladder.load('戴安娜')]], seed=1)
        g2.battle.teams[0].front.change('魔防', 6)
        g2.battle.teams[0].front.change('攻击', -2)
        g2.battle.teams[1].front.stages['魔攻'] = 2
        g2.battle.teams[1].front.locked = True
        g2.step('m2', 'm0')  # 3898 橙皮陷阱
        self.assertGreater(g2.battle.teams[0].front.stages.get('攻击', 0), 0)

        g3 = ladder.LadderGame([[ladder.load('圣萌王者·金冕')], [ladder.load('戴安娜')]], seed=1)
        g3.step('m3', 'm0')
        self.assertEqual(g3.battle.teams[0].front.stages.get('速度', 0), -1)

    def test_holy_cute_gold_3898_heal_reduction_4_turns(self):
        g = ladder.LadderGame([[ladder.load('圣萌王者·金冕')], [ladder.load('戴安娜')]], seed=1)
        g.step('m2', 'm2')  # turn 1: 橙皮陷阱，定于 turn 3 引爆
        g.step('m0', 'm2')  # turn 2
        # 如果还没引爆，再走一回合触发 on_round_prepare
        for _ in range(2):
            if '0/0/chengpi' in g.battle.teams[1].front.modifiers:
                break
            g.step('m0', 'm2')
        mod = g.battle.teams[1].front.modifiers.get('0/0/chengpi')
        self.assertIsNotNone(mod)
        self.assertEqual(mod[3], 3)

    # ------------------------------------------------------------------
    # 7. 帽兜小玉 (3431)
    # ------------------------------------------------------------------
    def test_maodou_3986_delete_2_when_foe_has_negative(self):
        # 对手无正面也无负面 -> 删 1 PP
        g1 = ladder.LadderGame([[ladder.load('帽兜小玉')], [ladder.load('戴安娜')]], seed=1)
        g1.memory[0][0]['local']['entry_first_prio'] = 5
        pp_before = g1.pp[1][0][1]
        g1.step('m3', 'm2')  # 3986 穿双鞋子（戴安娜用 m2，m1 只受删除影响）
        self.assertEqual(pp_before - g1.pp[1][0][1], 1)

        # 对手有负面 -> 删 2 PP
        g2 = ladder.LadderGame([[ladder.load('帽兜小玉')], [ladder.load('戴安娜')]], seed=1)
        g2.memory[0][0]['local']['entry_first_prio'] = 5
        g2.battle.teams[1].front.stages['魔攻'] = -1
        pp_before2 = g2.pp[1][0][1]
        g2.step('m3', 'm2')
        self.assertEqual(pp_before2 - g2.pp[1][0][1], 2)

    def test_maodou_3984_heals_actual_hp_loss(self):
        g = ladder.LadderGame([[ladder.load('帽兜小玉', ev=(0, 0, 0, 0, 0, 252))], [ladder.load('戴安娜')]], seed=1)
        g.battle.teams[0].front.hp = 300
        g.battle.teams[1].front.shield = 500  # 护盾全吸收 -> hp_loss == 0 -> 不回血
        g.step('m1', 'm0')  # 3984 配顶帽子，戴安娜用 m0 玉凝不打死小玉
        self.assertLessEqual(g.battle.teams[0].front.hp, 300)


if __name__ == '__main__':
    unittest.main()
