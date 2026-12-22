"""Batch 66 专项单测：10 只 1 费宠 + 2 个纯 1 费共用技（1734 / 1429）。"""
import unittest
from unittest import mock

import ladder
from phases import remaining_sustain
from pets.common_skills import skill_1429, skill_1734


def _make_cast(pet_name, skills, foe_name='琴澜鸣鹤', foe_skills=None, sid_idx=0, first=True, foe_bench=None, ally_bench=None, seed=1, talent=None, awake=True):
    p = ladder.load(pet_name, skills=skills)
    if talent is not None:
        object.__setattr__(p, 'talent_id', talent)
    object.__setattr__(p, 'awake', awake)
    foe = ladder.load(foe_name, skills=foe_skills) if foe_skills else ladder.load(foe_name)
    t0 = [p] + list(ally_bench or [])
    t1 = [foe] + list(foe_bench or [])
    g = ladder.LadderGame([t0, t1], seed=seed)
    g.before = [0, 0]
    g.first = 0 if first else 1
    g.selected = [sid_idx, 0]
    return ladder.Cast(g, g.battle, 0, p.skills[sid_idx], False, 1)


class Batch66Tests(unittest.TestCase):
    def test_baie_1734_and_yuanxi_2088(self):
        # 1734 不挂 canyan_shield_clear / canyan_burn，改挂 jinkai_burn
        c = _make_cast('西圣兽白鄂', (1732, 1733, 1734, 1650), ally_bench=[ladder.load('砾尊狂狮')], sid_idx=2)
        skill_1734(c)
        self.assertEqual(remaining_sustain(c.l, 'canyan_shield_clear', c.turn), 0)
        self.assertEqual(remaining_sustain(c.l, 'canyan_burn', c.turn), 0)
        self.assertEqual(remaining_sustain(c.l, 'jinkai_burn', c.turn), 2)

        # 对手主动威力命中时烧伤对手；免疫烧伤则仅回白鄂自身其他技能 1 PP，不删对手 PP
        c_hit = _make_cast('琴澜鸣鹤', (3497, 3495, 3496, 3494), foe_name='西圣兽白鄂', foe_skills=(1732, 1733, 1734, 1650), sid_idx=2)
        c_hit.r['jinkai_burn'] = c_hit.turn + 1
        c_hit.l['immune'] = c_hit.turn + 2
        c_hit.enemy[0], c_hit.enemy[2] = 1, 1
        own_before = list(c_hit.own)
        c_hit.foe_plugin.on_power_hit_reflect(c_hit, 0, {'power_output': 0, 'absorbed': 50})
        self.assertEqual(c_hit.enemy[0], 2)
        self.assertEqual(c_hit.enemy[2], 1)  # 排除 1734 自身
        self.assertEqual(list(c_hit.own), own_before)  # 不删对手 PP

        # 元夕白鄂 2088：已有暴晒时仍删最近 4 PP；瘴气下回队友 20%
        c_yx = _make_cast('元夕白鄂', (2088, 1732, 1733, 1734), ally_bench=[ladder.load('砾尊狂狮')], sid_idx=0)
        c_yx.field('暴晒', 6, True)
        c_yx.r['previous_cast'] = 0
        foe_pp0 = c_yx.enemy[0]
        c_yx.plugin.skill_2088(c_yx)
        self.assertEqual(c_yx.enemy[0], max(0, foe_pp0 - 4))

        c_yx2 = _make_cast('元夕白鄂', (2088, 1732, 1733, 1734), ally_bench=[ladder.load('砾尊狂狮')], sid_idx=0)
        c_yx2.a.members[1].hp = 10
        with mock.patch.object(c_yx2, 'field', return_value=False), mock.patch.object(c_yx2.g, 'common_field', return_value='瘴气'):
            c_yx2.plugin.skill_2088(c_yx2)
        self.assertEqual(c_yx2.a.members[1].hp, min(c_yx2.a.members[1].maximum, 10 + c_yx2.u.maximum * 20 // 100))

        # 元夕白鄂 2088：金铠护盾完全抵消威力伤害时仍反伤 absorbed
        c_ref = _make_cast('琴澜鸣鹤', (3497, 3495, 3496, 3494), foe_name='元夕白鄂', foe_skills=(2088, 1732, 1733, 1734), sid_idx=2)
        c_ref.r['xiguo_reflect'] = c_ref.turn + 1
        hp_before = c_ref.u.hp
        c_ref.foe_plugin.on_power_hit_reflect(c_ref, 0, {'power_output': 0, 'absorbed': 100})
        self.assertEqual(c_ref.u.hp, hp_before - 100)

    def test_suoer_3069_3071_3072(self):
        c = _make_cast('娑儿', (3069, 3070, 3071, 3072), sid_idx=0)
        c.plugin.skill_3069(c)
        self.assertEqual(remaining_sustain(c.l, 'negative', c.turn), 0)
        self.assertFalse(c.u.immune_down)
        # 瘴满雾期间对敌方施加正面强化翻倍
        c.plugin.on_cast_before_script(c, True)
        c.v.change('攻击', 1)
        c.plugin.on_cast_after(c)
        self.assertEqual(c.v.stages.get('攻击', 0), 2)

        # 3071 / 3072 魔攻视同上限 3 级
        c.u.change('魔防', -5, force=True)
        c.plugin.skill_3071(c)
        self.assertEqual(c.l['qihua_atk_stage'], 3)

        c2 = _make_cast('娑儿', (3069, 3070, 3071, 3072), sid_idx=3)
        c2.v.change('攻击', 5, force=True)
        c2.u.change('防御', -2, force=True)  # 仅负面无异常，不应强重置敌正面
        c2.plugin.skill_3072(c2)
        self.assertEqual(c2.l['ducao_atk_stage'], 3)
        self.assertEqual(c2.v.stages.get('攻击', 0), 5)

        c3 = _make_cast('娑儿', (3069, 3070, 3071, 3072), sid_idx=3)
        c3.v.change('攻击', 2, force=True)
        c3.u.ticks['中毒'] = 1
        c3.plugin.skill_3072(c3)
        self.assertEqual(c3.v.stages.get('攻击', 0), 0)

    def test_xianfeng_junzhu_1638_1640(self):
        c = _make_cast('极丶先锋君主', (1638, 1639, 1640, 1442), sid_idx=0)
        c.u.ticks['中毒'] = 1
        c.u.change('防御', -2, force=True)
        c.plugin.skill_1638(c)
        self.assertEqual(c.u.ticks, {})
        self.assertEqual(c.u.stages.get('防御', 0), 0)

        c2 = _make_cast('极丶先锋君主', (1638, 1639, 1640, 1442), sid_idx=2)
        c2.own[0] = 3  # 奇数 -> 恶魔形态
        c2.v.change('攻击', 2, force=True)
        c2.plugin.skill_1640(c2)
        self.assertEqual(c2.v.stages.get('攻击', 0), 0)

    def test_yiming_2323_dual_cond_crit(self):
        c = _make_cast('伊冥', (2321, 2322, 2323, 1442), sid_idx=2)
        c.field('暗黑城', 5, True)
        c.u.hp = c.u.maximum // 3
        c.plugin.skill_2323(c)
        self.assertTrue(c.out.get('force_crit'))

    def test_chaofan_maqiu_1896_1895(self):
        c = _make_cast('超凡蔴球', (1894, 1897, 1895, 1896), sid_idx=3)
        c.u.hp = 100
        c.output = 100
        c.l['shixue_fixed'] = 100
        c.l['shixue_fail_heal'] = True
        c.plugin.on_cast_after(c)
        self.assertEqual(c.u.hp, 100 + 200 * 35 // 100)

        c2 = _make_cast('超凡蔴球', (1894, 1897, 1895, 1896), sid_idx=2)
        c2.u.ticks['烧伤'] = 1
        c2.u.change('攻击', -1, force=True)
        c2.plugin.skill_1895(c2)
        self.assertEqual(c2.u.ticks, {})
        self.assertEqual(c2.u.stages.get('攻击', 0), 0)

    def test_saishier_1429_1952_1953(self):
        # 1429 天魔解体：60% 物攻 + 70*正面 + randint(55,80)，自伤为当前精力
        c = _make_cast('赛施尔', (1952, 1953, 1954, 1429), sid_idx=3)
        c.u.hp = 123
        with mock.patch.object(c.g.rng, 'randint', return_value=60), mock.patch.object(c, 'strike') as st:
            skill_1429(c)
            expected = c.p.attack * 60 // 100 + 60
            st.assert_called_once_with(expected)
        self.assertEqual(c.u.hp, 0)

        # 1952 虫/武 70% 减伤不作用于固伤
        c2 = _make_cast('砾尊狂狮', (3225, 3226, 3229, 3228), foe_name='赛施尔', sid_idx=2)
        c2.g._active_cast = c2
        c2.g._segment_power = False
        c2.r['yuanyue'] = c2.turn + 2
        n, _ = c2.foe_plugin.on_segment_after_merge(c2.g, 1, c2.q, c2.g.info(1)[1], 100, None)
        self.assertEqual(n, 100)

        # 1953 仅按实际成功净化负面项数增威（锁负/净化失败时不增威）
        c3 = _make_cast('赛施尔', (1952, 1953, 1954, 1955), sid_idx=1)
        for st in ('攻击', '防御', '速度'):
            c3.u.change(st, -1, force=True)
        base_pw = c3.power
        with mock.patch.object(c3.u, 'cleanse_down', return_value=[]):
            c3.plugin.skill_1953(c3)
        self.assertEqual(c3.power, base_pw)  # 0 项净化成功，不增威

    def test_aergesi_talent_2024_2023(self):
        # 镇岳蔽身在行动后才给护盾
        c = _make_cast('阿尔戈斯', (2022, 2024, 2023, 1355), sid_idx=0, talent=14)
        c.u.shield = 0
        c.plugin.on_cast_passive(c)
        self.assertEqual(c.u.shield, c.u.maximum // 4)

        # 2024 仅异常不算 has_issue（删 1 PP），且先净化
        c2 = _make_cast('阿尔戈斯', (2022, 2024, 2023, 1355), sid_idx=1)
        c2.u.ticks['中毒'] = 1
        foe_pp = list(c2.enemy)
        c2.plugin.skill_2024(c2)
        self.assertEqual(c2.u.ticks, {})
        self.assertEqual(c2.enemy[0], max(0, foe_pp[0] - 1))

        # 2023 敌方无强化不加物攻；敌方负面强制清除
        c3 = _make_cast('阿尔戈斯', (2022, 2024, 2023, 1355), sid_idx=2)
        c3.plugin.skill_2023(c3)
        self.assertEqual(c3.u.stages.get('攻击', 0), 0)

        c4 = _make_cast('阿尔戈斯', (2022, 2024, 2023, 1355), sid_idx=2)
        c4.v.change('防御', -2, force=True)
        c4.r['immune'] = c4.turn + 3
        c4.plugin.skill_2023(c4)
        self.assertEqual(c4.v.stages.get('防御', 0), 0)

    def test_guimei_xueying_2387(self):
        # 攻 >= 防：删敌威力 2 PP，回己其他威力 1 PP（琴澜鸣鹤 skills[0]=变化，skills[2]=威力）
        c = _make_cast('鬼魅雪影', (2385, 2386, 2387, 1581), foe_name='琴澜鸣鹤', sid_idx=2)
        c.v.change('攻击', 6, force=True)
        c.enemy[2], c.enemy[0] = 5, 5
        c.own[1] = 2
        c.plugin.skill_2387(c)
        self.assertEqual(c.enemy[2], 3)
        self.assertEqual(c.enemy[0], 5)
        self.assertEqual(c.own[1], 3)

        # 攻 < 防：删敌变化 2 PP，回己其他变化 1 PP
        c2 = _make_cast('鬼魅雪影', (2385, 2386, 2387, 1581), foe_name='琴澜鸣鹤', sid_idx=2)
        c2.v.change('防御', 6, force=True)
        c2.v.change('魔防', 6, force=True)
        c2.enemy[0], c2.enemy[2] = 5, 5
        c2.own[0] = 2
        c2.plugin.skill_2387(c2)
        self.assertEqual(c2.enemy[0], 3)
        self.assertEqual(c2.enemy[2], 5)
        self.assertEqual(c2.own[0], 3)

    def test_huoyun_xieshen_maofa_and_2344(self):
        # 毛发尽失移到 on_cast_passive（行动后重置强化删敌 PP）
        c = _make_cast('火云邪神', (2345, 2343, 2344, 2346), sid_idx=2, talent=21)
        c.u.change('魔攻', 2, force=True)
        foe_pp0 = c.enemy[0]
        c.plugin.on_cast_passive(c)
        self.assertEqual(c.u.stages.get('魔攻', 0), 0)
        self.assertEqual(c.enemy[0], max(0, foe_pp0 - 1))

        # 2344 先手双防 +10%（魔法与物理均生效）
        c_def = _make_cast('琴澜鸣鹤', (3497, 3495, 3496, 3494), foe_name='火云邪神', sid_idx=3)
        c_def.r['danneng_phys_def_turn'] = c_def.turn
        self.assertEqual(c_def.foe_plugin.on_defend_params(c_def).get('def_pct'), 110)

        # 2344 补齐第 4 项删全技 1 PP：降魔防 + 删全技 1 PP 满 2 项后不再打第 5 项固伤
        c2 = _make_cast('火云邪神', (2345, 2343, 2344, 2346), sid_idx=2)
        c2.out['check'] = {'hit': False}
        c2.v.hp = 100
        with mock.patch.object(c2, 'strike') as st:
            c2.plugin.skill_2344(c2)
            st.assert_not_called()


if __name__ == '__main__':
    unittest.main()
