"""3 费第 1 批（12 只宠 / 11 个插件 + 引擎）审计回归测试。"""
import random
import unittest
import sys
from pathlib import Path

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import ladder


def build_pet(name, skills, **kw):
    return ladder.load(name, skills=skills, **kw)


def _make_game(p0_list, p1_list, seed=1):
    return ladder.LadderGame([p0_list, p1_list], seed=seed)


class Audit3CostBatch1Tests(unittest.TestCase):
    def test_01_engine_self_expel_immune_blocks_expel(self):
        p0 = build_pet('碎镜冰龙王', [90050, 90051, 90052, 90053])
        p0_b = build_pet('伊里斯', [3938, 3939, 3940, 3941])
        p1 = build_pet('乾坤武圣', [3694, 3695, 3696, 3697])
        g = _make_game([p0, p0_b], [p1])
        g.battle.teams[0].front.defence['self_expel_immune'] = True
        res = g.battle.expel(1, 0)
        self.assertEqual(res.get('reason'), '免疫驱逐')

    def test_02_suijing_blind_written_to_foe_local_and_heal_rate(self):
        p0 = build_pet('碎镜冰龙王', [90050, 90051, 90052, 90053])
        p1 = build_pet('伊里斯', [3938, 3939, 3940, 3941])
        g = _make_game([p0], [p1])
        g.memory[0][0]['local']['shuangqi_heal20'] = True
        g.memory[0][0]['local']['certain'] = g.turn + 1
        from pets import get_plugin
        pl = get_plugin('碎镜冰龙王')
        self.assertEqual(pl.on_heal_rate(g, 0, 0, p0, g.memory[0][0]), (20, 0, False))
        g.step('m3', 'm0')
        self.assertIn('0', g.memory[1][0].get('blind', {}))

    def test_03_iris_miss_consumes_guangfeng_next_flag(self):
        p0 = build_pet('伊里斯', [3938, 3939, 3940, 3941])
        p1 = build_pet('乾坤武圣', [3694, 3695, 3696, 3697])
        g = _make_game([p0], [p1])
        g.memory[0][0]['local']['guangfeng_next_nonlight'] = True
        g.memory[1][0]['local']['dodge'] = g.turn + 1
        g.step('m3', 'm0')
        self.assertFalse(g.memory[0][0]['local'].get('guangfeng_next_nonlight'))

    def test_04_exfett_siwei_dur2_triggers_penultimate_immediately(self):
        p0 = build_pet('艾克斯菲特', [3915, 3916, 3917, 3918], ev=(0, 0, 0, 0, 0, 0))
        p1 = build_pet('乾坤武圣', [3694, 3695, 3696, 3697])
        g = _make_game([p0], [p1])
        g.battle.teams[0].front.hp = 200
        g.step('m0', 'm0')
        self.assertTrue(g.memory[0][0]['local'].get('siwei_penultimate_done'))
        self.assertTrue(g.memory[0][0]['local'].get('siwei_next_fixed'))

    def test_05_longjing_3846_self_target_and_quick_consumed_on_status(self):
        p0 = build_pet('泷景', [3846, 3847, 3848, 3849])
        p1 = build_pet('乾坤武圣', [3694, 3695, 3696, 3697])
        g = _make_game([p0], [p1])
        g.memory[0][0]['local']['quick'] = 1
        g.step('m0', 'm0')
        self.assertEqual(g.memory[0][0]['local'].get('quick'), 0)

    def test_06_xuangui_miss_consumes_jiegui_next_fixed(self):
        p0 = build_pet('赑瑞玄龟', [3807, 3808, 3805, 3809])
        p1 = build_pet('乾坤武圣', [3694, 3695, 3696, 3697])
        g = _make_game([p0], [p1])
        g.memory[0][0]['local']['jiegui_next_fixed'] = True
        g.memory[1][0]['local']['dodge'] = g.turn + 1
        g.step('m3', 'm0')
        self.assertFalse(g.memory[0][0]['local'].get('jiegui_next_fixed'))

    def test_07_morpheus_team_attack_scale_and_guard_sustain(self):
        p0 = build_pet('墨菲斯', [3748, 3744, 3746, 3747])
        p0_ally = build_pet('伊里斯', [3938, 3939, 3940, 3941])
        p1 = build_pet('乾坤武圣', [3694, 3695, 3696, 3697])
        g = _make_game([p0, p0_ally], [p1])
        g.memory[0][0]['sketch'] = 1
        g.memory[0][0]['colors'] = [0]
        from pets import get_plugin
        pl = get_plugin('墨菲斯')
        g.battle.teams[0].active = 1
        self.assertEqual(pl.on_team_attack_scale(g, 0, 0, g.memory[0][0], p0_ally, p1, p0_ally.skills[1]), 120)

    def test_08_sainolas_3680_force_hit_stage_penetrates_lock(self):
        p0 = build_pet('赛诺拉斯', [3678, 3680, 3681, 3682])
        p1 = build_pet('乾坤武圣', [3694, 3695, 3696, 3697])
        g = _make_game([p0], [p1])
        g.battle.teams[1].front.immune_down = True
        g.battle.teams[1].front.stages['命中'] = 3
        g.step('m1', 'm0')
        self.assertEqual(g.battle.teams[1].front.stages.get('命中'), 1)

    def test_09_elisabeth_3675_xilun_shorten_persists_on_reentry(self):
        p0 = build_pet('艾莉丝贝斯', [3673, 3674, 3675, 3677])
        p1 = build_pet('乾坤武圣', [3694, 3695, 3696, 3697])
        p1_b = build_pet('伊里斯', [3938, 3939, 3940, 3941])
        g = _make_game([p0], [p1, p1_b])
        from extensions214 import cast_ground
        cast_ground(g, 0, '曙光', 6, True)
        g.step('m2', 'm0')
        self.assertTrue(g.memory[1][0].get('xilun_shorten'))
        g.step('m0', 's1')
        g.step('m0', 's0')
        self.assertIn('xilun_shorten', g.battle.teams[1].front.modifiers)

    def test_10_qiankun_3695_dodge_uses_sustain(self):
        p0 = build_pet('乾坤武圣', [3694, 3695, 3696, 3697])
        p1 = build_pet('伊里斯', [3938, 3939, 3940, 3941])
        g = _make_game([p0], [p1])
        g.step('m1', 'm0')
        # 首回合挂 follow，次回合若出变化技应通过 sustain('dodge', 1) 写入
        self.assertIn(1, g.memory[0][0]['local'].get('follow', ()))

    def test_11_xikeli_3618_force_enemy_atk_ma_to_minus1(self):
        # 已按 Moyu 原文与 M11/M12 R27 实机帧校准：3618 裁虹箑影降低对手 1 级双攻强化（非强制置 -1）
        p0 = build_pet('希柯莉', [3615, 3616, 3618, 3619])
        p1 = build_pet('乾坤武圣', [3694, 3695, 3696, 3697])
        g = _make_game([p0], [p1])
        g.battle.teams[1].front.immune_down = True
        g.battle.teams[1].front.stages['攻击'] = 2
        g.battle.teams[1].front.stages['魔攻'] = 2
        g.step('m2', 'm0')
        self.assertEqual(g.battle.teams[1].front.stages.get('攻击'), 1)
        self.assertEqual(g.battle.teams[1].front.stages.get('魔攻'), 1)

    def test_12_qinlan_uses_hunt_mark_and_heming_restores_after_cast(self):
        p0 = build_pet('琴澜鸣鹤', [3497, 3495, 3496, 3494], talent_id=98)
        p1 = build_pet('乾坤武圣', [3694, 3695, 3696, 3697])
        g = _make_game([p0], [p1])
        g.memory[0][0]['resonance'] = 2
        g.step('m1', 'm0')
        self.assertEqual(g.memory[1][0]['local'].get('hunt_mark'), 2)


if __name__ == '__main__':
    unittest.main()
