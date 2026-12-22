"""Batch 61 专项单测：柴可司机、立春、立夏、圣灵草王、暗黑孔雀女王、史小韵、西塔尔、寂夜魔王。"""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ladder
from pets import common_skills as cs


def _cast(pet_name, sid, *, foe='塞勒姆', skills=None, bench_own=(), bench_foe=()):
    pet = ladder.load(pet_name, skills=skills)
    own_team = [pet] + [ladder.load(x) for x in bench_own]
    foe_team = [ladder.load(foe)] + [ladder.load(x) for x in bench_foe]
    g = ladder.LadderGame([own_team, foe_team], seed=1)
    k = next(i for i, s in enumerate(pet.skills) if s.sid == sid)
    return ladder.Cast(g, g.battle, 0, pet.skills[k], False, 1)


class TestFixBatch61(unittest.TestCase):
    def test_chaike_and_lichun_common_skills(self):
        # 90022 总结经验固定回 100
        c = _cast('柴可司机', 90022, skills=(1369, 399, 90021, 90022))
        c.heal = Mock()
        cs.skill_90022(c)
        c.heal.assert_called_once_with(100)

        # 394 冥想不再是 self_target
        c2 = _cast('柴可司机', 394, skills=(1369, 399, 90021, 394))
        self.assertNotIn(394, c2.plugin.self_target_skills)
        from pets.skills import SKILL_REGISTRY
        self.assertFalse(SKILL_REGISTRY[394].self_target)

        # 1326 泄洪 *35
        c3 = _cast('立春', 1326, skills=(1710, 1711, 90031, 1326))
        c3.v.stages['魔攻'] = 2
        c3.v.locked = True
        base_p = c3.power
        cs.skill_1326(c3)
        self.assertEqual(c3.power - base_p, 70 + 125)

    def test_lixia_1637_damage_before_wake_and_boosted_def(self):
        c = _cast('立夏', 1637, foe='墨菲斯')
        c.v.ticks['睡眠'] = 2
        c.u.stages['防御'] = 2
        import rules215 as fx
        expected = int(fx.ability(c.u, c.p, '防御')) * 60 // 100
        seen = []
        def fake_strike(amt):
            seen.append((amt, '睡眠' in c.v.ticks))
        c.strike = fake_strike
        c.plugin.skill_1637(c)
        self.assertEqual(seen, [(expected, True)])
        self.assertNotIn('睡眠', c.v.ticks)

    def test_shengling_caowang_and_supplemental_skills(self):
        # 1877 自然之友回 40%
        c = _cast('圣灵草王', 1877)
        c.heal = Mock()
        c.plugin.on_skill(c, 1877)
        c.heal.assert_called_once_with(c.u.maximum * 40 // 100)

        # 1880 阵亡队友 >=3 时不回自然之友 PP
        c2 = _cast('圣灵草王', 1880, bench_own=('戴安娜', '墨菲斯', '立夏'))
        for idx in (1, 2, 3):
            c2.a.members[idx].hp = 0
        c2.g.pp[0][0][0] = 1
        c2.g.pp[0][0][1] = 1
        c2.g.memory[1][0]['local']['immune'] = c2.turn + 5
        c2.plugin.on_skill(c2, 1880)
        self.assertEqual(c2.g.pp[0][0][0], 1)
        self.assertEqual(c2.g.pp[0][0][1], 2)

        # 90026 圣藤控制运行时 PP = 5
        c3 = _cast('圣灵草王', 90026, skills=(1877, 90028, 90029, 90026))
        self.assertEqual(c3.s.pp, 5)

        # 90027 灵蔓盾击未携带灵蔓护盾时恒为 5；携带时按 formula 计算
        c4 = _cast('圣灵草王', 90027, skills=(1877, 90028, 90029, 90027))
        c4.strike = Mock()
        cs.skill_90027(c4)
        c4.strike.assert_called_once_with(5)

        # 90028 草之守护 pierce=True 原生无视混乱
        c5 = _cast('圣灵草王', 90028)
        self.assertTrue(c5.s.pierce)

    def test_dark_peacock_bloodline_and_skills(self):
        c = _cast('暗黑孔雀女王', 2481)
        # b 上限 2，总上限 80%
        c.u.stages['攻击'] = -3  # 90
        c.u.stages['防御'] = -4  # capped to 2 -> 50
        n, _ = c.plugin.on_segment_after_merge(c.g, 0, c.p, c.m, 100, None)
        self.assertEqual(n, 20)

        # 2481 死亡凋零 7 回合免疫异常与负面
        c.plugin.on_skill(c, 2481)
        self.assertEqual(c.l['immune'], c.turn + 7)
        self.assertEqual(c.l['negative'], c.turn + 7)
        self.assertTrue(c.u.immune_down)

        # 2482 暗黑之眼 0.25 倍反伤
        c2 = _cast('暗黑孔雀女王', 2482)
        c2.follow = True
        c2.l['dark_eye_fear_imm'] = True
        c2.g.last_hurt[0] = 100
        c2.strike = Mock()
        c2.plugin.on_skill(c2, 2482)
        expected = min(200, c2.v.maximum // 7 + 25)
        c2.strike.assert_called_once_with(expected)

        # 2484 蔽日长翎 20 * actual
        c3 = _cast('暗黑孔雀女王', 2484)
        c3.field = Mock(return_value=False)
        c3.last = 1
        c3.g.pp[1][0][1] = 2
        base_p = c3.power
        c3.plugin.on_skill(c3, 2484)
        self.assertEqual(c3.power - base_p, 40)

    def test_shixiaoyun_and_common_skills(self):
        # 血脉名留青史读对方最近变化技
        c = _cast('史小韵', 2592, foe='塞勒姆')
        c.r['last'] = 0  # 塞勒姆 slot 0 为变化技
        c.l['previous_cast'] = 2
        pwr = c.plugin.on_attack_power(c, 100)
        self.assertEqual(pwr, 100 + c.q.resist * 12 // 100)
        c.plugin.on_cast_before_script(c, True)
        self.assertIn('immune', c.l)

        # 2590 保底 30 与召唤失败删 3 PP
        c.l['qiangu_active'] = c.turn + 3
        c.l['qiangu_fail_bonus'] = True
        c.l['sxy_hit_cnt'] = 5
        n, _ = c.plugin.on_segment_after_merge(c.g, 0, c.p, c.m, 100, None)
        self.assertEqual(n, 70)

        # 2591 仅场下草系
        c2 = _cast('史小韵', 2591, bench_own=('戴安娜',))
        c2.field = Mock()
        c2.plugin.on_skill(c2, 2591)
        c2.field.assert_called_once_with('芬芳', 2)

        # 2592 双防差绝对值
        c3 = _cast('史小韵', 2592, foe='墨菲斯')
        base_p = c3.power
        c3.plugin.on_skill(c3, 2592)
        self.assertEqual(c3.power - base_p, min(95, abs(c3.q.defense - c3.q.resist) * 20 // 100))

        # 344 叶之风暴 0 伤命中仍降 2 级魔攻
        c4 = _cast('史小韵', 344, skills=(2590, 2591, 2592, 344))
        c4.output = 0
        c4.out['check'] = {'hit': True}
        cs._after_344(c4)
        self.assertEqual(c4.u.stages.get('魔攻', 0), -2)

        # 1194 护体石肤先后手回合区分
        c5 = _cast('史小韵', 1194, skills=(2590, 2591, 2592, 1194))
        c5.first = True
        cs.skill_1194(c5)
        self.assertEqual(c5.l['stone_skin_turn'], c5.turn)
        c5.first = False
        cs.skill_1194(c5)
        self.assertEqual(c5.l['stone_skin_turn'], c5.turn + 1)

    def test_xitaer_and_1742(self):
        # 换印回血上限 200 + 土切回 prev_cnt PP + 水火增威上限 100
        c = _cast('西塔尔', 2669)
        c.l['elem_mark_type'] = '土'
        c.l['elem_mark_cnt'] = 3
        c.u.hp = 1
        c.g.pp[0][0][1] = 0
        c.heal = Mock()
        c.plugin.on_cast_before_script(c, True)
        c.heal.assert_called_once_with(min(200, (c.u.maximum - 1) * 45 // 100))
        self.assertEqual(c.g.pp[0][0][1], 3)

        c2 = _cast('西塔尔', 2670)
        c2.l['elem_mark_type'] = '水'
        c2.l['elem_mark_cnt'] = 8
        base_p = c2.power
        c2.plugin.on_cast_before_script(c2, True)
        self.assertEqual(c2.power - base_p, 100)

        # 2671 基础固伤 30
        c3 = _cast('西塔尔', 2671)
        c3.strike = Mock()
        c3.plugin.on_skill(c3, 2671)
        # +1 防/+1 魔防 => pos_sum=2 => 30 + 60 = 90
        c3.strike.assert_called_once_with(90)

        # 1742 大雪纷飞 0 伤命中仍回血
        c4 = _cast('西塔尔', 1742, skills=(2668, 2669, 2670, 1742))
        c4.output = 0
        c4.out['check'] = {'hit': True}
        c4.heal = Mock()
        cs._after_1742(c4)
        c4.heal.assert_called_once_with(50)

    def test_jiye_mowang_execute_and_qigu_30(self):
        c = _cast('寂夜魔王', 2712)
        c.m['blood_legacy'] = 3
        c.output = 100
        c.v.hp = 1  # < 13% -> 斩杀
        c.g.pp[0][0][0] = 0
        c.strike = Mock()
        c.plugin.on_cast_after(c)
        c.strike.assert_any_call(9999)
        self.assertEqual(c.g.pp[0][0][0], 1)
        self.assertEqual(c.m['blood_legacy'], 2)  # 3 - 3//2 = 2

        # 2712 恰好 30% 自回
        c2 = _cast('寂夜魔王', 2712)
        c2.u.maximum = 100
        c2.u.hp = 30
        c2.plugin.on_skill(c2, 2712)
        self.assertFalse(c2.l['qigu_team_heal'])


if __name__ == '__main__':
    unittest.main()
