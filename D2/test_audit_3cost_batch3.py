"""3 费第 3 批（6 只宠 / 6 个插件 + 共用技）审计回归测试。"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import ladder


def _pet(name, skills, **kw):
    return ladder.load(name, skills=skills, **kw)


def _game(p0_list, p1_list, seed=13):
    return ladder.LadderGame([p0_list, p1_list], seed=seed)


class Audit3CostBatch3Tests(unittest.TestCase):
    def test_01_common_1768_uses_own_positive_stages_for_power(self):
        from pets.common_skills import skill_1768
        p0 = _pet('谟玛乌图', [3117, 3118, 3119, 1768])
        p1 = _pet('赫苏', [3176, 3177, 3178, 3179])
        g = _game([p0], [p1])
        u = g.battle.teams[0].front
        v = g.battle.teams[1].front
        u.stages['攻击'] = 3
        v.stages['魔攻'] = 6
        c = SimpleNamespace(u=u, v=v, i=0, j=1, power=120, delete=lambda n: None)
        skill_1768(c)
        self.assertEqual(c.power, 270)

    def test_02_common_1855_shield_boost_with_environment(self):
        from extensions214 import cast_ground
        p0 = _pet('赫苏', [3176, 3177, 3178, 1855])
        p1 = _pet('谟玛乌图', [3117, 3118, 3119, 3120])
        g = _game([p0], [p1])
        cast_ground(g, 0, '沃土', 4, True)
        g.step('m3', 'm0')
        self.assertEqual(g.battle.teams[0].front.shield, g.battle.teams[0].front.maximum * 120 // 100)

    def test_03_albesi_zero_damage_effective_does_not_spend_jiaoxia(self):
        p0 = _pet('阿尔贝西', [3240, 3241, 3243, 3244])
        p1 = _pet('赫苏', [3176, 3177, 3178, 3179])
        g = _game([p0], [p1])
        g.memory[0][0]['jiaoxia'] = 3
        from pets import get_plugin
        pl = get_plugin('阿尔贝西')
        g._segment_effective = True
        pl.on_segment_after_merge(g, 0, p0, g.memory[0][0], 0, None)
        self.assertEqual(g.memory[0][0].get('jiaoxia'), 3)

    def test_04_empress_3148_shield_clear_uses_actual_reset_and_dodge_sustain(self):
        p0 = _pet('御械女帝', [3146, 3147, 3148, 3150])
        p1 = _pet('赫苏', [3176, 3177, 3178, 3179])
        g = _game([p0], [p1])
        g.battle.teams[0].front.stages['攻击'] = 2
        g.step('m0', 'm0')
        g.step('m2', 'm0')
        self.assertGreaterEqual(g.memory[0][0]['local'].get('dodge', -1), g.turn)

    def test_05_hesu_3179_compares_real_foe_hp_under_confusion(self):
        p0 = _pet('赫苏', [3176, 3177, 3178, 3179])
        p1 = _pet('阿尔贝西', [3240, 3241, 3243, 3244])
        g = _game([p0], [p1])
        g.battle.teams[0].front.hp = 100
        g.step('m3', 'm0')
        # 自身低血时 3179 应删敌非免删技能 2 PP（3241: 8 -> 6）
        self.assertEqual(g.pp[1][0][1], 6)

    def test_06_momautu_3117_writes_no_restore_to_real_foe(self):
        p0 = _pet('谟玛乌图', [3117, 3118, 3119, 3120])
        p1 = _pet('赫苏', [3176, 3177, 3178, 3179])
        g = _game([p0], [p1])
        g.step('m0', 'm0')
        self.assertIn(0, g.memory[1][0]['local'].get('no_restore_slots', []))

    def test_07_qingzhong_right_side_detects_thunderstorm_change(self):
        p0 = _pet('赫苏', [3176, 3177, 3178, 3179])
        p1 = _pet('青钟翾狐', [2996, 2997, 2998, 2999])
        g = _game([p0], [p1])
        g.step('m3', 'm0')  # p1 青钟先开雷暴，p0 不用天气技
        g.step('m0', 'm1')  # p0 赫苏再用 3176 改阴雨
        # 右方 1 号位青钟翾狐的雷鸣千古(1)应扣掉赫苏所用 3176 的 1 PP（6->4，含常规1+额外1）
        self.assertEqual(g.pp[0][0][0], 4)

    def test_08_qingzhong_2997_follow_uses_no_element_fixed(self):
        p0 = _pet('青钟翾狐', [2996, 2997, 2998, 2999])
        p1 = _pet('赫苏', [3176, 3177, 3178, 3179])
        g = _game([p0], [p1])
        g.step('m1', 'm0')
        self.assertIn(1, g.memory[0][0]['local'].get('follow', ()))

    def test_09_dragon_king_on_cast_passive_skips_when_dead(self):
        p0 = _pet('圣裁战龙王', [2939, 2940, 2941, 2942])
        p1 = _pet('赫苏', [3176, 3177, 3178, 3179])
        g = _game([p0], [p1])
        g.battle.teams[0].front.hp = 0
        from pets import get_plugin
        pl = get_plugin('圣裁战龙王')
        c = SimpleNamespace(
            s=p0.skills[2], l=g.memory[0][0]['local'], u=g.battle.teams[0].front,
            v=g.battle.teams[1].front, i=0, j=1, g=g, dragon=4, output=100, first=True,
        )
        pl.on_cast_passive(c)
        self.assertEqual(g.battle.teams[0].front.shield, 0)

    def test_10_dragon_king_2941_resist_1_4_applies_heal_down(self):
        p0 = _pet('圣裁战龙王', [2939, 2940, 2941, 2942])
        p1 = _pet('御械女帝', [3146, 3147, 3148, 3150])
        g = _game([p0], [p1])
        g.step('m2', 'm0')
        # 龙系打机械系 1/2 抵抗，触发 50% 减疗
        self.assertTrue(any(v[0] == '减疗' and v[2] == 50 for v in g.battle.teams[1].front.modifiers.values()))


if __name__ == '__main__':
    unittest.main()
