"""3 费第 2 批（6 只宠 / 6 个插件 + 公共引擎/共用技）审计回归测试。"""
import sys
import unittest
from pathlib import Path

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import ladder


def _pet(name, skills, **kw):
    return ladder.load(name, skills=skills, **kw)


def _game(p0_list, p1_list, seed=11):
    return ladder.LadderGame([p0_list, p1_list], seed=seed)


class Audit3CostBatch2Tests(unittest.TestCase):
    def test_01_common_614_follow_sure_and_ice_dodge(self):
        p0 = _pet('伊西希斯', [3378, 3379, 3382, 614])
        p1 = _pet('卡利俄珀', [3349, 3353, 3350, 3351])
        g = _game([p0], [p1])
        g.memory[0][0]['local']['immune'] = g.turn + 5
        g.step('m3', 'm0')
        self.assertEqual(g.memory[0][0]['local'].get('bingtian_hits'), 1)
        g.battle.teams[1].front.stages['闪避'] = 6
        g.step('m0', 'm0')
        self.assertEqual(g.memory[0][0]['local'].get('bingtian_hits'), 2)

    def test_02_common_1978_later_with_demon_ally_sure(self):
        p0 = _pet('砾尊狂狮', [3225, 3226, 3229, 1978])
        p0_ally = _pet('俄尔普斯', [3452, 3453, 3454, 3456])
        p1 = _pet('卡利俄珀', [3349, 3353, 3350, 3351])
        g = _game([p0, p0_ally], [p1])
        g.battle.teams[1].front.stages['闪避'] = 6
        g.step('m3', 'm0')
        # 后手且场下有幽灵/恶魔/毒系队友时 1978 必中
        self.assertLess(g.battle.teams[1].front.hp, g.battle.teams[1].front.maximum)

    def test_03_common_2667_after_resets_only_foe_positive_nonforce(self):
        from types import SimpleNamespace
        from pets.common_skills import _after_2667
        p0 = _pet('卡利俄珀', [3349, 3353, 3350, 2667])
        p1 = _pet('伊西希斯', [3378, 3379, 3382, 3381])
        g = _game([p0], [p1])
        v = g.battle.teams[1].front
        v.stages['魔攻'] = 2
        v.stages['防御'] = -2
        _after_2667(SimpleNamespace(output=0, v=v))
        self.assertEqual(v.stages.get('魔攻', 0), 2)
        _after_2667(SimpleNamespace(output=50, v=v))
        self.assertEqual(v.stages.get('魔攻', 0), 0)
        self.assertEqual(v.stages.get('防御', 0), 0)

    def test_04_orpheus_3452_no_clear_does_not_fire_board_change(self):
        p0 = _pet('俄尔普斯', [3452, 3453, 3454, 3456])
        p1 = _pet('安麦伦', [3402, 3405, 3404, 3410])
        g = _game([p0], [p1])
        # 场上无天气时 3452 不应触发 on_board_change 给安麦伦加砂金
        g.step('m0', 'm1')
        self.assertEqual(g.memory[1][0].get('shajin', 0), 0)

    def test_05_audeno_3387_base_heal_50_when_mg_zero(self):
        p0 = _pet('钧霆奥德诺', [3383, 3384, 3385, 3387])
        p1 = _pet('伊西希斯', [3378, 3379, 3382, 3381])
        g = _game([p0], [p1])
        g.battle.teams[0].front.hp = 100
        g.memory[1][0]['local']['immune'] = g.turn + 5
        g.step('m3', 'm0')
        # 对手免疫异常或即使 mg==0 也应至少回 50 血
        self.assertGreaterEqual(g.battle.teams[0].front.hp, 150)

    def test_06_anmailun_on_board_change_checks_both_sides(self):
        p0 = _pet('安麦伦', [3402, 3405, 3404, 3410])
        p1 = _pet('伊西希斯', [3378, 3379, 3382, 3381])
        g = _game([p0], [p1])
        # 伊西希斯 3378 召唤冰雹天气（改的是天气槽），0 号位安麦伦也应加砂金
        g.step('m1', 'm0')
        self.assertGreaterEqual(g.memory[0][0].get('shajin', 0), 1)

    def test_07_isis_3379_works_with_zero_wangyue(self):
        p0 = _pet('伊西希斯', [3378, 3379, 3382, 3381])
        p1 = _pet('卡利俄珀', [3349, 3353, 3350, 3351])
        g = _game([p0], [p1])
        g.memory[0][0]['wangyue'] = 0
        g.step('m1', 'm0')
        # 第26局前三轮无望月，只有基础删PP和血脉固伤。
        self.assertNotIn('qingqiong_next_100_turn', g.memory[1][0]['local'])

    def test_08_calliope_miss_consumes_zhilun_next_60(self):
        p0 = _pet('卡利俄珀', [3349, 3353, 3350, 3351])
        p1 = _pet('伊西希斯', [3378, 3379, 3382, 3381])
        g = _game([p0], [p1])
        g.memory[0][0]['local']['zhilun_next_60'] = 90
        g.memory[1][0]['local']['dodge'] = g.turn + 1
        g.step('m1', 'm0')
        self.assertNotIn('zhilun_next_60', g.memory[0][0]['local'])

    def test_09_lizun_blood_moon_fail_persists_heal_down_after_switch(self):
        p0 = _pet('砾尊狂狮', [3225, 3226, 3229, 445])
        p0_b = _pet('俄尔普斯', [3452, 3453, 3454, 3456])
        p1 = _pet('伊西希斯', [3378, 3379, 3382, 3381])
        g = _game([p0, p0_b], [p1])
        from extensions214 import cast_ground
        cast_ground(g, 0, '锁定', 5, True)
        g.step('m3', 'm0')
        self.assertIn('aodou_blood_fail_down', g.battle.teams[1].front.modifiers)

    def test_10_audeno_heal_ceiling_overflow_grants_shield_even_above_half(self):
        p0 = _pet('钧霆奥德诺', [3383, 3384, 3385, 3387])
        p1 = _pet('伊西希斯', [3378, 3379, 3382, 3381])
        g = _game([p0], [p1])
        from pets import get_plugin
        pl = get_plugin('钧霆奥德诺')
        front = g.battle.teams[0].front
        front.hp = front.maximum // 2
        _, cl = pl.on_heal_mods(g, 0, 0, p0, g.memory[0][0])
        self.assertEqual(cl, 50)
        front.hp = front.maximum * 3 // 4
        pl.on_heal_ceiling_overflow(g, 0, p0, g.memory[0][0], 80, '技能')
        self.assertEqual(front.shield, 80)
        g.step('s1', 'm0')
        self.assertIn('aodou_blood_fail_down', g.battle.teams[1].front.modifiers)

    def test_10_audeno_heal_ceiling_overflow_grants_shield_even_above_half(self):
        p0 = _pet('钧霆奥德诺', [3383, 3384, 3385, 3387])
        p1 = _pet('伊西希斯', [3378, 3379, 3382, 3381])
        g = _game([p0], [p1])
        from pets import get_plugin
        pl = get_plugin('钧霆奥德诺')
        front = g.battle.teams[0].front
        front.hp = front.maximum // 2
        _, cl = pl.on_heal_mods(g, 0, 0, p0, g.memory[0][0])
        self.assertEqual(cl, 50)
        front.hp = front.maximum * 3 // 4
        pl.on_heal_ceiling_overflow(g, 0, p0, g.memory[0][0], 80, '技能')
        self.assertEqual(front.shield, 80)


if __name__ == '__main__':
    unittest.main()
