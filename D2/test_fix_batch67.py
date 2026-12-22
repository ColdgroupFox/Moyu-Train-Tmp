"""Batch 67 专项单测：10 只 1 费宠 + 2 个纯 1 费共用技（1480 / 90041）。"""
import unittest
from unittest import mock

import ladder
from phases import remaining_sustain
from pets.common_skills import skill_1480, _after_1480, _miss_1480, skill_90041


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


class Batch67Tests(unittest.TestCase):
    def test_nitian_xuanwu_2279_only_pos_restores(self):
        c = _make_cast('逆天玄武', (2277, 2279, 2278, 2280), sid_idx=1)
        c.own[0] = 1
        c.u.change('防御', -2, force=True)
        c.v.change('攻击', -2, force=True)
        c.g.hurt[0] = 50
        c.plugin.skill_2279(c)
        self.assertEqual(c.own[0], 1)

        c.u.change('魔攻', 1, force=True)
        c.plugin.skill_2279(c)
        self.assertEqual(c.own[0], 2)

    def test_zhensha_xuanwu_2864_2865_2873_2882(self):
        # 2864 >= 50%：先按 (half - lost) * 40% 算护盾再回血 50%
        c = _make_cast('镇煞玄武', (2864, 2865, 2873, 2882), sid_idx=0)
        c.u.hp = c.u.maximum
        half = c.u.maximum // 2
        c.plugin.skill_2864(c)
        self.assertEqual(c.u.shield, min(100, half * 40 // 100))

        # 2864 < 50%：先按 (lost - half) * 30% 算护盾再回血 50%
        c2 = _make_cast('镇煞玄武', (2864, 2865, 2873, 2882), sid_idx=0)
        c2.u.hp = 100
        lost = c2.u.maximum - 100
        half2 = c2.u.maximum // 2
        c2.plugin.skill_2864(c2)
        self.assertEqual(c2.u.shield, min(100, max(0, (lost - half2) * 30 // 100)))
        self.assertEqual(c2.u.hp, 100 + c2.u.maximum * 50 // 100)

        # 2865 未免疫恐惧且有强化 => 回其他技 2 PP
        c3 = _make_cast('镇煞玄武', (2864, 2865, 2873, 2882), sid_idx=1)
        c3.own[0] = 1
        c3.u.change('攻击', 1, force=True)
        c3.plugin.skill_2865(c3)
        self.assertEqual(c3.own[0], 3)

        # 2873 异常+负面项数上限 2
        c4 = _make_cast('镇煞玄武', (2864, 2865, 2873, 2882), sid_idx=2)
        c4.u.ticks['中毒'] = 1
        c4.u.ticks['烧伤'] = 1
        c4.u.change('防御', -1, force=True)
        c4.u.change('魔防', -1, force=True)
        with mock.patch('pets.zhensha_xuanwu.damage_core.formula', return_value={'result': 0}) as f_mock:
            c4.plugin.skill_2873(c4)
            self.assertEqual(f_mock.call_args[0][2], 100)  # 40 + 30 * 2

        # 2882 对手负面强化统一令自身对应项仅降 1 级
        c5 = _make_cast('镇煞玄武', (2864, 2865, 2873, 2882), sid_idx=3)
        c5.v.change('攻击', -4, force=True)
        c5.plugin.skill_2882(c5)
        self.assertEqual(c5.u.stages.get('攻击', 0), -1)

    def test_mowei_zhanmao_2005_and_90041_xiyu(self):
        c = _make_cast('极丶魔尾战猫', (2004, 2006, 2005, 90041), sid_idx=2)
        self.assertNotIn(2005, c.plugin.independent_skills)

        # 90041 惜玉对雌性 miss 仍 +2 物攻
        c2 = _make_cast('极丶魔尾战猫', (2004, 2006, 2005, 90041), sid_idx=3)
        c2.g.memory[1][0]['gender'] = '雌'
        c2.out['check'] = {'hit': False}
        skill_90041(c2)
        self.assertEqual(c2.u.stages.get('攻击', 0), 2)

    def test_chenxi_kailuer_2331_2332_2333(self):
        c = _make_cast('晨曦凯露儿', (2331, 2330, 2332, 2333), sid_idx=0)
        self.assertIn(2331, c.plugin.own_restore_exception_skills)
        c.own[1], c.own[2], c.own[3] = 0, 0, 0
        c.plugin.skill_2331(c)
        self.assertEqual(c.own[2], 1)
        self.assertEqual(c.own[3], 1)

        # 2332 按 mate.hp * 20%（非 maximum）
        c2 = _make_cast('晨曦凯露儿', (2331, 2330, 2332, 2333), foe_bench=[ladder.load('砾尊狂狮')], sid_idx=2)
        c2.g.memory[1][1]['zhuoshang'] = True
        c2.d.members[1].hp = 450
        c2.d.members[1].maximum = 1000
        c2.plugin.skill_2332(c2)
        self.assertEqual(c2.d.members[1].hp, 450 - 90)  # max(80, 450*20//100) = 90

        # 2333 晨曦形态威力前直接波及，且物攻超 4 强制降回 4
        c3 = _make_cast('晨曦凯露儿', (2331, 2330, 2332, 2333), foe_bench=[ladder.load('砾尊狂狮')], sid_idx=3)
        c3.own[0] = 1
        with mock.patch.object(c3, 'splash') as sp:
            c3.plugin.skill_2333(c3)
            sp.assert_called_once()
        self.assertNotIn('qingxiao_chenxi_splash', c3.l)

        c4 = _make_cast('晨曦凯露儿', (2331, 2330, 2332, 2333), sid_idx=3)
        c4.own[0] = 0
        c4.u.change('攻击', 6, force=True)
        c4.u.immune_down = True
        c4.plugin.skill_2333(c4)
        self.assertEqual(c4.u.stages.get('攻击', 0), 4)

    def test_douzhan_shengfo_2134_2135_2136(self):
        # 2134 按正面等级总数且上限 50%
        c = _make_cast('斗战胜佛', (2134, 2135, 2136, 2137), sid_idx=0)
        c.u.change('攻击', 6, force=True)
        c.u.change('魔攻', 6, force=True)
        c.u.hp = 100
        c.plugin.skill_2134(c)
        self.assertEqual(c.u.hp, 100 + c.u.maximum * 50 // 100)

        # 2135 非大品：按项数增威（非等级），对手有强化不净化锁强
        c2 = _make_cast('斗战胜佛', (2134, 2135, 2136, 2137), sid_idx=1)
        c2.v.change('攻击', 4, force=True)
        c2.u.ticks['中毒'] = 1
        base_pw = c2.power
        c2.plugin.skill_2135(c2)
        self.assertEqual(c2.power, base_pw + 40)  # 30 + 10 * 1 项
        self.assertIn('中毒', c2.u.ticks)
        self.assertEqual(remaining_sustain(c2.l, 'qishi_crit', c2.turn), 3)

        # 任意技能对毒系必暴
        c_crit = _make_cast('斗战胜佛', (2134, 2135, 2136, 2137), foe_name='幻鸩毒王', sid_idx=2)
        c_crit.sustain('qishi_crit', 3)
        c_crit.plugin.on_before_power_hit(c_crit)
        self.assertTrue(c_crit.out.get('force_crit'))

        # 2135 大品固伤上限自身 40% 最大精力
        c3 = _make_cast('斗战胜佛', (2134, 2135, 2136, 2137), sid_idx=1)
        c3.sustain('dapin', 3)
        c3.u.change('攻击', 6, force=True)
        c3.u.change('防御', 6, force=True)
        c3.u.maximum = 300
        c3.v.maximum = 1000
        with mock.patch.object(c3, 'strike') as st:
            c3.plugin.skill_2135(c3)
            st.assert_called_once_with(120)

        # 2136 免疫恐惧减疗 2 回合
        c4 = _make_cast('斗战胜佛', (2134, 2135, 2136, 2137), sid_idx=2)
        c4.r['immune'] = c4.turn + 3
        c4.plugin.skill_2136(c4)
        mod = next(v for k, v in c4.v.modifiers.items() if '2136' in k)
        self.assertEqual(mod[3], 2)

    def test_lanyue_shengnv_2151_dead_and_1480_after(self):
        dead_ally = ladder.load('砾尊狂狮')
        c = _make_cast('揽月圣女', (2152, 2151, 2150, 1480), ally_bench=[dead_ally], sid_idx=1)
        c.a.members[1].hp = 0
        with mock.patch('pets.lanyue_shengnv.damage_core.inputs', wraps=ladder.damage_core.inputs) as in_mock, \
             mock.patch('pets.lanyue_shengnv.damage_core.formula', return_value={'result': 0}):
            c.plugin.skill_2151(c)
            self.assertEqual(in_mock.call_args[0][1].name, dead_ally.name)

        c2 = _make_cast('揽月圣女', (2152, 2151, 2150, 1480), sid_idx=3)
        c2.u.ticks['中毒'] = 1
        skill_1480(c2)
        self.assertIn('中毒', c2.u.ticks)
        _after_1480(c2)
        self.assertEqual(c2.u.ticks, {})
        c2.u.ticks['烧伤'] = 1
        _miss_1480(c2)
        self.assertEqual(c2.u.ticks, {})

    def test_shenyu_xiuluowang_all_fixes(self):
        # 血脉原焰条件 1：严格 pet.attack > foe_pet.defense
        sy = ladder.load('神煜修罗王')
        foe = ladder.load('琴澜鸣鹤')
        object.__setattr__(foe, 'defense', sy.attack)
        g = ladder.LadderGame([[sy], [foe]], seed=1)
        g.info(0)[1]['local'].pop('yuanyan', None)
        g.info(1)[1]['local'].clear()
        foe_front = g.battle.teams[1].front
        foe_front.immune_down = True
        pl = ladder.pets.get_plugin('神煜修罗王')
        pl.on_enter(g, 0, None, 2)
        self.assertEqual(g.info(0)[1]['local']['yuanyan'], 0)

        # 2393 魔法攻击减算我方魔攻绝对值
        c_def = _make_cast('琴澜鸣鹤', (3497, 3495, 3496, 3494), foe_name='神煜修罗王', sid_idx=3)
        from dataclasses import replace as _replace
        c_def.s = _replace(c_def.s, magic=True)
        c_def.r['zhenyu'] = c_def.turn + 2
        c_def.u.change('魔攻', 1, force=True)
        c_def.v.change('魔攻', -3, force=True)
        self.assertEqual(c_def.foe_plugin.on_defend_params(c_def)['atk_stage_override'], -2)

        # _shield_to_hp 使用 min
        c_sh = _make_cast('神煜修罗王', (2393, 2394, 2395, 2396), sid_idx=0)
        c_sh.v.shield = 150
        c_sh.v.hp = c_sh.v.maximum - 100
        with mock.patch.object(c_sh, 'strike') as st:
            c_sh.plugin._shield_to_hp(c_sh)
            st.assert_called_once_with(100)

        # 2393 判定其他技能有 PP 排除自身
        c_pp = _make_cast('神煜修罗王', (2393, 2394, 2395, 2396), sid_idx=0)
        c_pp.own[:] = [3, 0, 0, 0]
        c_pp.plugin.skill_2393(c_pp)
        self.assertEqual(c_pp.own[1], 0)

    def test_mengyan_ziluo_lost_mark_engine_consumed(self):
        c = _make_cast('琴澜鸣鹤', (3497, 3495, 3496, 3494), foe_name='梦魇紫罗', sid_idx=0)
        c.l['lost_mark'] = True
        c.run()
        self.assertIn('混乱', c.v.ticks)

    def test_leijia_2551_2552_2553(self):
        # 2551 有正面回本技 2 PP
        c = _make_cast('雷嘉', (2551, 2552, 2553, 1342), sid_idx=0)
        c.own[0] = 1
        c.u.change('魔攻', 1, force=True)
        c.plugin.skill_2551(c)
        self.assertEqual(c.own[0], 3)

        # 2552 对手免疫负面时转移每项正面各 1 级
        c2 = _make_cast('琴澜鸣鹤', (3497, 3495, 3496, 3494), foe_name='雷嘉', sid_idx=0)
        c2.r['xingmang_evade_turn'] = c2.turn
        c2.out['check'] = {'evaded': True}
        c2.u.immune_down = True
        c2.u.change('攻击', 2, force=True)
        c2.u.change('魔攻', 2, force=True)
        c2.foe_plugin.on_cast_reaction(c2, False)
        self.assertEqual(c2.u.stages.get('攻击', 0), 1)
        self.assertEqual(c2.u.stages.get('魔攻', 0), 1)
        self.assertEqual(c2.r['xingmang_stolen'], 2)

        # 2553 对神草降 2 级魔防；对不免疫恐麻对手回其他技 1 PP
        c3 = _make_cast('雷嘉', (2551, 2552, 2553, 1342), foe_name='翡翠皇后', sid_idx=2)
        c3.plugin.skill_2553(c3)
        self.assertEqual(c3.v.stages.get('魔防', 0), -2)

        c4 = _make_cast('雷嘉', (2551, 2552, 2553, 1342), foe_name='琴澜鸣鹤', sid_idx=2)
        c4.own[0] = 1
        c4.plugin.skill_2553(c4)
        self.assertEqual(c4.own[0], 2)


if __name__ == '__main__':
    unittest.main()
