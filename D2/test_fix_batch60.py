"""Batch 60 专项单测：豪炎战神、吉禄豪炎、灵息帕尔、溯夜帕尔、辉月土王、耀阳土王。"""
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ladder
import pets as pet_reg
from audit import Slot
from effects import Ground


def _cast(pet_name, sid, *, foe='塞勒姆', skills=None, awake=True, bench_own=(), bench_foe=()):
    pet = ladder.load(pet_name, skills=skills)
    if not awake:
        pet = replace(pet, awake=False)
    own_team = [pet] + [ladder.load(x) for x in bench_own]
    foe_team = [ladder.load(foe)] + [ladder.load(x) for x in bench_foe]
    g = ladder.LadderGame([own_team, foe_team], seed=1)
    k = next(i for i, s in enumerate(pet.skills) if s.sid == sid)
    return ladder.Cast(g, g.battle, 0, pet.skills[k], False, 1)


class TestFixBatch60(unittest.TestCase):
    def test_haoyan_and_jilu_bloodline_clear_restores_2_pp_not_full(self):
        for name, will_sid in (('豪炎战神', 2254), ('吉禄豪炎', 2897)):
            with self.subTest(name=name):
                c = _cast(name, will_sid, foe='塞勒姆', bench_foe=('墨菲斯', '安麦伦', '戴安娜'))
                c.pp = c.g.pp[0][0]
                c.g.pp[0][0][0] = 0
                for idx in (0, 1, 2):
                    c.g.memory[1][idx]['haoyan_mark'] = 1
                # 敌方存活4名且未标记<=1名 -> 直接清空并只回 2 PP（上限2，若cur=0则变2；先用更大上限验证不回满）
                c.plugin._apply_haoyan_mark(c.g, 0)
                self.assertTrue(all(not m.get('haoyan_mark') for m in c.g.memory[1]))
                self.assertEqual(c.g.pp[0][0][0], 2)

    def test_haoyan_variants_and_skills_formulas(self):
        # 1) 水土石 30% 减伤（非 50%）
        c = _cast('豪炎战神', 2254)
        c.l['haoyan_odd_red'] = c.turn + 2
        foe_cast = ladder.Cast(c.g, c.g.battle, 1, c.g.spec[1][0].skills[0], False, 0)
        foe_cast.out['relation_element'] = '水'
        foe_cast.scale = 100
        c.plugin.on_defend_scale(foe_cast)
        self.assertEqual(foe_cast.scale, 70)
        foe_cast.out['relation_element'] = '火'
        foe_cast.scale = 100
        c.plugin.on_defend_scale(foe_cast)
        self.assertEqual(foe_cast.scale, 100)

        # 2) 奇数次额外回血 豪炎30 / 吉禄40
        for name, will_sid, expected_extra in (('豪炎战神', 2254, 30), ('吉禄豪炎', 2897, 40)):
            with self.subTest(will_odd=name):
                c = _cast(name, will_sid)
                c.u.hp = 100
                c.heal = Mock()
                c.plugin.on_skill(c, will_sid)
                heals = [call.args[0] for call in c.heal.call_args_list]
                self.assertIn(expected_extra, heals)

        # 3) 星火/东风 净化异常 + 降疗 20/25+5n + 偶数反伤 70+15n + alive<=3
        for name, spark_sid, base_red in (('豪炎战神', 2255, 20), ('吉禄豪炎', 2898, 25)):
            with self.subTest(spark=name):
                c = _cast(name, spark_sid, foe='塞勒姆', bench_foe=('墨菲斯',))
                c.u.ticks['烧伤'] = 1
                c.u.stages['攻击'] = -1
                c.m['haoyan_will_count'] = 2
                c.g.memory[1][0]['haoyan_mark'] = 1
                c.g.memory[1][1]['haoyan_mark'] = 1
                c.g.last_hurt[0] = 100
                c.strike = Mock()
                c.plugin.on_skill(c, spark_sid)
                self.assertNotIn('烧伤', c.u.ticks)
                self.assertEqual(c.u.stages.get('攻击', 0), 0)
                red_mod = c.v.modifiers[f'0/0/{spark_sid}']
                self.assertEqual(red_mod[2], base_red + 10)
                # 70 + 15 * 2 = 100%
                c.strike.assert_called_once_with(100)
                self.assertEqual(c.v.stages.get('魔防', 0), -1)

        # 4) 飞星/锦里 min(shield, lost) + 100%/80% 敌回血 + 无上限增威 + 60基础追伤
        for name, star_sid, foe_heal_pct in (('豪炎战神', 2257, 100), ('吉禄豪炎', 2900, 80)):
            with self.subTest(star=name):
                c = _cast(name, star_sid, foe='塞勒姆')
                c.v.shield = 200
                c.v.hp = c.v.maximum - 50
                c.strike = Mock()
                c.g.heal = Mock()
                c.plugin.on_skill(c, star_sid)
                c.strike.assert_called_once_with(50)
                c.g.heal.assert_called_once_with(1, 50 * foe_heal_pct // 100)
                # 威力后追伤包含基础 +60
                c.output = 100
                c.v.hp = c.v.maximum
                c.g.memory[1][0]['haoyan_mark'] = 1
                c.g.memory[1][1] if len(c.g.memory[1]) > 1 else None
                c._haoyan_blood_done = True
                c.strike = Mock()
                c.heal = Mock()
                c.plugin.on_cast_after(c)
                # 1 个被标记宠物：60 + 100 * min(60, 25+8) // 100 = 93
                c.strike.assert_called_once_with(93)

    def test_lingxi_and_suye_paer_fixes(self):
        # 1992 猎血诅咒补诅咒
        c = _cast('灵息帕尔', 1992, foe='墨菲斯')
        c.plugin.on_skill(c, 1992)
        self.assertIn('诅咒', c.v.ticks)

        # 1993 古堡回响：锁空场回 80%
        c2 = _cast('灵息帕尔', 1993)
        c2.g.fields = replace(c2.g.fields, weather=Slot('锁定', 3))
        c2.u.hp = 1
        c2.heal = Mock()
        c2.plugin.on_skill(c2, 1993)
        c2.heal.assert_called_once_with(c2.u.maximum * 80 // 100)

        # 2447 才华：6 回合免控免负与护盾，且破盾回退读取 last
        c3 = _cast('溯夜帕尔', 2447)
        c3.plugin.on_skill(c3, 2447)
        self.assertEqual(c3.l['immune'], c3.turn + 6)
        self.assertEqual(c3.l['negative'], c3.turn + 6)
        self.assertEqual(c3.l['caihua_active'], c3.turn + 6)
        c3.g.selected[1] = None
        c3.g.info(1)[1]['local']['last'] = 1
        before = c3.g.pp[1][0][1]
        c3.plugin.on_segment_post(c3.g, 0, c3.p, c3.m, {'shield_broken': True})
        self.assertEqual(c3.g.pp[1][0][1], max(0, before - 2))

    def test_huiyue_and_yaoyang_tuwang_fixes(self):
        # 2034 星月吟：实际净化场下耀阳土王且回 PP 排除 2039
        c = _cast('辉月土王', 2034, bench_own=('耀阳土王',), bench_foe=('墨菲斯',))
        yy = c.a.members[1]
        yy.ticks['烧伤'] = 1
        yy.stages['速度'] = -1
        c.g.pp[0][1][0] = 0  # 2039 耀阳颂
        c.g.pp[0][1][1] = 1
        c.plugin.on_skill(c, 2034)
        self.assertNotIn('烧伤', yy.ticks)
        self.assertEqual(yy.stages.get('速度', 0), 0)
        self.assertEqual(c.g.pp[0][1][0], 0)
        self.assertEqual(c.g.pp[0][1][1], 3)

        # 2034 仇恨仅标记敌方当前前排（上限 1）
        c.l['xingyue_cast_turn'] = c.turn - 1
        c.l['xingyue_hate_watch'] = c.turn + 2
        c.u.stages['防御'] = -1
        c.plugin.on_cast_before_script(c, True)
        self.assertEqual(c.g.memory[1][0].get('hate_mark'), 1)
        self.assertNotIn('hate_mark', c.g.memory[1][1])

        # 2035 紫岩壁垒 物攻上限 4 级
        c2 = _cast('辉月土王', 2035)
        c2.out['check'] = {'hit': True}
        c2.u.stages['攻击'] = 4
        c2.plugin.on_skill(c2, 2035)
        self.assertEqual(c2.u.stages['攻击'], 4)

        # 2036 荒川大葬 上限 80% 且 3 回合过期
        c3 = _cast('辉月土王', 2036)
        c3.v.locked = True
        c3.v.stages['魔攻'] = 6
        c3.v.stages['速度'] = 6
        c3.plugin.on_skill(c3, 2036)
        self.assertEqual(c3.l['huangchuan_red_pct'], 80)
        self.assertEqual(c3.l['huangchuan_red'], c3.turn + 3)
        foe_cast = ladder.Cast(c3.g, c3.g.battle, 1, c3.g.spec[1][0].skills[0], False, 0)
        foe_cast.scale = 100
        c3.plugin.on_defend_scale(foe_cast)
        self.assertEqual(foe_cast.scale, 20)
        foe_cast.turn = c3.turn + 4
        foe_cast.scale = 100
        c3.plugin.on_defend_scale(foe_cast)
        self.assertEqual(foe_cast.scale, 100)

        # 2037 混天沌地：辉月上限3，耀阳无异常仍5回合免负且排除2039
        ch = _cast('辉月土王', 2037)
        ch.u.stages['攻击'] = 6
        ch.g.pp[0][0][0] = 0
        ch.plugin.on_skill(ch, 2037)
        self.assertEqual(ch.g.pp[0][0][0], 3)

        cy = _cast('耀阳土王', 2037)
        cy.plugin.on_skill(cy, 2037)
        self.assertTrue(cy.u.immune_down)
        self.assertEqual(cy.l['negative'], cy.turn + 5)

        # 2040 圣辉地焰：跳过 2039 首格，且回 PP 向上取整
        cs = _cast('耀阳土王', 2040)
        cs.g.pp[0][0][0] = 0
        cs.g.pp[0][0][1] = 1
        cs.plugin.on_skill(cs, 2040)
        self.assertEqual(cs.g.pp[0][0][0], 0)
        self.assertEqual(cs.g.pp[0][0][1], 2)

        cs2 = _cast('耀阳土王', 2040)
        cs2.g.pp[0][0][0] = 1
        cs2.g.pp[0][0][1] = 0
        cs2.v.stages['魔攻'] = 1  # 召沃土成功回首格(slot 1)+1，再清正面 tot=1 -> (1+1)//2 = 1，合计 +2
        cs2.plugin.on_skill(cs2, 2040)
        self.assertEqual(cs2.g.pp[0][0][0], 1)
        self.assertEqual(cs2.g.pp[0][0][1], 2)

        # 2041 地爆天星：神火/神水必闪 + 空PP*10 + 换下清标记 + 非神克制75%威伤
        cd = _cast('耀阳土王', 2041, foe='海芙约忒')  # 神水
        cd.g.pp[0][0][0] = 0
        cd.strike = Mock()
        cd.plugin.on_skill(cd, 2041)
        self.assertIn('dodge', cd.l)
        # 50 + 5*1 + 10*1 = 65
        cd.strike.assert_called_once_with(65)
        cd.plugin.on_foe_exit(cd.g, 0, 1, 0, cd.p, cd.m)
        self.assertNotIn('dibao', cd.g.memory[1][0])


if __name__ == '__main__':
    unittest.main()
