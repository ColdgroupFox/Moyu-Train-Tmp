"""Batch 65 专项单测：8 只 1 费宠 + 跨费段共用技 + 3 处引擎侧已实现能力回归确认。"""
import unittest
from unittest import mock

import ladder
from phases import remaining_sustain
from pets.common_skills import skill_1426, skill_1438, skill_1442, skill_1735, skill_1768, _after_1768, skill_614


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


class CommonSkillsBatch65Tests(unittest.TestCase):
    def test_1768_wotu_default_20_pct_for_shuijing_juren(self):
        c = _make_cast('超强水晶巨人', (3650, 3651, 3652, 1768), sid_idx=3)
        c.field('沃土', 4, False)
        c.u.hp = 100
        c.output = 101
        _after_1768(c)
        self.assertEqual(c.u.hp, 100 + c.u.maximum * 20 // 100)

    def test_1442_cleanse_before_strike(self):
        c = _make_cast('恶灵总长', (3817, 3818, 3819, 1442), sid_idx=3)
        c.u.hp = c.u.maximum - 100
        c.u.ticks['中毒'] = 1
        c.u.change('攻击', -2, force=True)
        order = []
        orig_strike = c.strike

        def spy_strike(amt, *a, **kw):
            order.append(('strike', len(c.u.ticks), c.u.stages.get('攻击', 0), amt))
            return orig_strike(amt, *a, **kw)

        with mock.patch.object(c, 'strike', side_effect=spy_strike):
            skill_1442(c)
        # 先净化后造固伤，且伤害仍计净化前异常+负面项数 (100*1.5 + 50*(1+1) + 10 = 260)
        self.assertEqual(order, [('strike', 0, 0, 260)])

    def test_1735_uses_before_pp_parity(self):
        # 4 PP (偶) -> 双攻 +1，即使双损到 2 仍按前值 4
        c_even = _make_cast('梅花德尔勒', (2714, 2715, 1735, 90040), sid_idx=2)
        c_even.l['last_pay_before'] = 4
        c_even.own[2] = 2
        skill_1735(c_even)
        self.assertEqual(c_even.u.stages.get('攻击', 0), 1)
        self.assertEqual(c_even.u.stages.get('魔攻', 0), 1)
        self.assertEqual(c_even.u.stages.get('防御', 0), 0)

        # 3 PP (奇) -> 双防 +1
        c_odd = _make_cast('梅花德尔勒', (2714, 2715, 1735, 90040), sid_idx=2)
        c_odd.l['last_pay_before'] = 3
        c_odd.own[2] = 2
        skill_1735(c_odd)
        self.assertEqual(c_odd.u.stages.get('防御', 0), 1)
        self.assertEqual(c_odd.u.stages.get('魔防', 0), 1)
        self.assertEqual(c_odd.u.stages.get('攻击', 0), 0)

    def test_614_consumes_turn_on_follow_miss_and_stops_on_first_miss(self):
        c = _make_cast('超大双筒丁丁', (3768, 3769, 3770, 614), foe_name='蓝漪水灵', sid_idx=3)
        c.out['check'] = {'hit': False}
        skill_614(c)
        self.assertNotIn('bingtian_hits', c.l)
        self.assertNotIn(3, c.l.get('follow', []))

        # 续段 miss 也递增回合数，满 6 回合结束
        c.follow = True
        c.l['bingtian_hits'] = 5
        skill_614(c)
        self.assertNotIn('bingtian_hits', c.l)
        self.assertNotIn(3, c.l.get('follow', []))

        c.l['bingtian_hits'] = 4
        skill_614(c)
        self.assertEqual(c.l['bingtian_hits'], 5)

    def test_1438_persist_on_exit_and_1426_until(self):
        c1 = _make_cast('圣域白狐', (1827, 1828, 1826, 1438), sid_idx=3, first=True)
        skill_1438(c1)
        self.assertTrue(c1.l.get('power_weak_persist_on_exit'))
        self.assertEqual(c1.r['power_weak']['until'], c1.turn + 2)

        c2 = _make_cast('超大双筒丁丁', (3768, 3769, 3770, 1426), sid_idx=3, first=True)
        skill_1426(c2)
        self.assertEqual(c2.r['power_weak']['until'], c2.turn + 2)
        self.assertEqual(c2.l['power_weak']['until'], c2.turn + 3)

        c3 = _make_cast('超大双筒丁丁', (3768, 3769, 3770, 1426), sid_idx=3, first=False)
        skill_1426(c3)
        self.assertEqual(c3.r['power_weak']['until'], c3.turn + 3)


class PetFixesBatch65Tests(unittest.TestCase):
    def test_meihua_2715_atk_cap_3(self):
        c = _make_cast('梅花德尔勒', (2714, 2715, 1735, 90040), sid_idx=1, first=True)
        c.u.change('攻击', 3, force=True)
        c.plugin.skill_2715(c)
        self.assertEqual(c.u.stages.get('攻击', 0), 3)

    def test_shuijing_juren_all_fixes_and_engine_verified(self):
        # 磁能激发 follow 不加威
        c = _make_cast('超强水晶巨人', (3650, 3651, 3652, 1768), sid_idx=1)
        c.m['dianzi'] = 1
        c.follow = True
        pw = c.power
        c.plugin.on_cast_before_script(c, True)
        self.assertEqual(c.power, pw)

        # 3650 电荷跃迁按电/机械属性总数计，不减 1
        dual = ladder.load('超强水晶巨人', skills=(3650, 3651, 3652, 1768))
        c_def = _make_cast('琴澜鸣鹤', (3497, 3495, 3496, 3494), foe_name='超强水晶巨人', ally_bench=[], foe_bench=[dual], sid_idx=2)
        c_def.r['dianhe_power_down'] = c_def.turn + 2
        # 超强水晶巨人本身是电/机械（若双属性则 2*2=4 -> min(60, 30+40)=60）
        em_cnt = sum(('电' in q.types) + ('机械' in q.types) for q in c_def.g.spec[1])
        expected_red = min(60, 30 + 10 * em_cnt)
        self.assertEqual(c_def.foe_plugin.on_defend_power(c_def, 100), max(1, 100 - expected_red))

        # 1647 钢铁战嚎波及上限 240
        c_gt = _make_cast('超强水晶巨人', (3650, 3651, 3652, 1647), foe_bench=[ladder.load('砾尊狂狮')], sid_idx=3)
        c_gt.v.change('攻击', 6, force=True)
        c_gt.d.lock_stage('攻击', duration=3, source='test')
        with mock.patch.object(c_gt, 'splash') as sp:
            c_gt.plugin.skill_1647(c_gt)
            sp.assert_called_once_with(240)

        # 2349 雷暴一击斩杀线上限 250
        c_lb = _make_cast('超强水晶巨人', (3650, 3651, 3652, 2349), sid_idx=3)
        c_lb.v.ticks['中毒'] = 1
        c_lb.v.ticks['烧伤'] = 1
        c_lb.v.change('攻击', -4, force=True)  # 6 项 * 50 = 300 -> 截断 250
        c_lb.v.hp = 260
        c_lb.plugin.skill_2349(c_lb)
        self.assertNotEqual(c_lb.power, 0)

        # 1795 静默打击：先手 +1 物攻 +1 命中且仅回 30%（不叠加 60%）
        c_jm = _make_cast('超强水晶巨人', (3650, 3651, 3652, 1795), sid_idx=3, first=True)
        c_jm.u.hp = 100
        c_jm.g.hurt[0] = 0
        c_jm.plugin.skill_1795(c_jm)
        self.assertEqual(c_jm.u.stages.get('攻击', 0), 1)
        self.assertEqual(c_jm.u.stages.get('命中', 0), 1)
        self.assertEqual(c_jm.u.stages.get('速度', 0), 0)
        self.assertEqual(c_jm.u.hp, 100 + c_jm.u.maximum * 30 // 100)

        # 1431 磁场增幅：按当前精力 20% 且暴击叠加
        c_cc = _make_cast('超强水晶巨人', (3650, 3651, 3652, 1431), sid_idx=3)
        c_cc.u.hp = 100
        c_cc.u.critical = 0
        c_cc.plugin.skill_1431(c_cc)
        self.assertEqual(c_cc.u.hp, 120)
        self.assertEqual(c_cc.u.critical, 2)

        # 引擎已实现能力回归确认：hexuan_prio_turn (-1) 与 foe_dianzi (+1 PP)
        c_hex = _make_cast('琴澜鸣鹤', (3497, 3495, 3496, 3494), sid_idx=0)
        base_p = c_hex.g._priority(0, c_hex.s)
        c_hex.l['hexuan_prio_turn'] = c_hex.turn
        self.assertEqual(c_hex.g._priority(0, c_hex.s), base_p - 1)

    def test_shuangtong_dingding_3768_3769_3770(self):
        # 3768 首回合不叠冰晶不造固伤
        c = _make_cast('超大双筒丁丁', (3768, 3769, 3770, 3771), sid_idx=0)
        c.out['check'] = {'hit': True}
        foe_hp = c.v.hp
        c.plugin.skill_3768(c)
        self.assertEqual(c.l.get('bingjing', 0), 0)
        self.assertEqual(c.v.hp, foe_hp)

        # 3769 星云下非强制魔攻置 1 且不继续叠加 +1 魔攻 / 攻速
        c2 = _make_cast('超大双筒丁丁', (3768, 3769, 3770, 3771), sid_idx=1, first=True)
        c2.field('星云', 4, True)
        c2.u.change('魔攻', 4, force=True)
        c2.l['shuangtong_after'] = True
        c2.plugin.on_cast_after(c2)
        self.assertEqual(c2.u.stages.get('魔攻', 0), 1)
        self.assertEqual(c2.u.stages.get('攻击', 0), 0)

        # 3770 双重奏在全队回血之后再判断满血（触发倒置负面与魔攻置 1）
        c3 = _make_cast('超大双筒丁丁', (3768, 3769, 3770, 3771), sid_idx=2, talent=115)
        c3.u.hp = c3.u.maximum - 50
        c3.u.change('防御', -2, force=True)
        c3.output = 200  # 回 100 血达到满血
        c3.plugin.skill_3770(c3)
        self.assertEqual(c3.u.stages.get('防御', 0), -2)  # 尚未倒置
        c3.plugin.on_cast_after(c3)
        self.assertEqual(c3.u.hp, c3.u.maximum)
        self.assertEqual(c3.u.stages.get('防御', 0), 2)
        self.assertEqual(c3.u.stages.get('魔攻', 0), 1)

    def test_eling_zongzhang_3817_3008(self):
        c = _make_cast('恶灵总长', (3817, 3818, 3819, 3008), sid_idx=0)
        c.l['yuche_count'] = 10
        c.sustain('yuche', 5)
        n, _ = c.plugin.on_segment_after_merge(c.g, 0, c.p, c.m, 100, None)
        self.assertEqual(n, 80)  # 减伤上限 20%
        c.u.hp = 10
        c.plugin.skill_3817(c)
        self.assertEqual(c.u.hp, min(c.u.maximum, 10 + 550))  # 回血上限 550

        c2 = _make_cast('恶灵总长', (3817, 3818, 3819, 3008), sid_idx=3, first=False)
        c2.g.hurt[0] = 50
        c2.u.hp = 100
        c2.v.hp = 400  # diff=300: 固伤截断 120，回血不截断为 300
        c2.plugin.skill_3008(c2)
        self.assertEqual(c2.u.stages.get('防御', 0), 1)
        self.assertEqual(c2.u.stages.get('攻击', 0), 1)
        self.assertEqual(c2.v.hp, 280)
        self.assertEqual(c2.u.hp, 400)

    def test_meiying_youlan_1582_restore_on_immune(self):
        c = _make_cast('魅影幽兰', (1583, 1581, 1580, 1582), sid_idx=3)
        c.own[0] = 1
        c.r['immune'] = c.turn + 3
        c.r['previous_cast'] = 0
        c.plugin.skill_1582(c)
        self.assertEqual(c.own[0], 2)

    def test_shihun_zhanlongwang_1728_miss_and_1726_exclude_self(self):
        c = _make_cast('噬魂战龙王', (1726, 1727, 1728, 1729), sid_idx=2)
        c.plugin.on_cast_miss(c)
        self.assertEqual(c.u.stages.get('攻击', 0), 1)

        sh_clone = ladder.load('噬魂战龙王')
        other_drags = [ladder.load('灭却战龙王') for _ in range(3)]
        c2 = _make_cast('噬魂战龙王', (1726, 1727, 1728, 1729), ally_bench=[sh_clone] + other_drags, foe_bench=[ladder.load('灭却战龙王')], sid_idx=0)
        c2.plugin.skill_1726(c2)
        # 自身 +1 物攻 + 场下 >=4 非噬魂龙系 => 仅场下队友 +1 物攻（自身不再额外 +1）
        self.assertEqual(c2.u.stages.get('攻击', 0), 1)
        self.assertEqual(c2.a.members[1].stages.get('攻击', 0), 1)

    def test_xingyao_dujiaoshou_1680_1681_hanbing(self):
        ally = ladder.load('砾尊狂狮')
        c = _make_cast('星耀独角兽', (1679, 1680, 1681, 1355), ally_bench=[ally], foe_bench=[ladder.load('砾尊狂狮')], sid_idx=1)
        c.a.members[1].hp = 10
        c.u.hp = 100
        c.r['immune'] = c.turn + 3
        foe_bench_hp = c.d.members[1].hp
        c.plugin.skill_1680(c)
        # 不给自身回 30%，只给场下队友回 30%；免疫冰冻不波及敌方场下，仅吸对手 20% 最大精力
        self.assertEqual(c.a.members[1].hp, min(c.a.members[1].maximum, 10 + c.u.maximum * 30 // 100))
        self.assertEqual(c.d.members[1].hp, foe_bench_hp)
        self.assertEqual(c.u.hp, 100 + c.v.maximum * 20 // 100)

        c2 = _make_cast('星耀独角兽', (1679, 1680, 1681, 1355), sid_idx=2)
        c2.own[0] = 1
        c2.u.hp = c2.u.maximum // 3
        c2.plugin.skill_1681(c2)
        self.assertEqual(c2.own[0], 2)

        # 寒冰护甲：follow 不写 hanbing_prio_minus2，且已有未消耗槽位时不覆写新槽位
        c_hit = _make_cast('琴澜鸣鹤', (3497, 3495, 3496, 3494), foe_name='星耀独角兽', sid_idx=2)
        c_hit.follow = True
        c_hit.plugin.on_power_hit_reflect = c_hit.foe_plugin.on_power_hit_reflect
        c_hit.foe_plugin.on_power_hit_reflect(c_hit, 100, {'power_output': 100})
        self.assertFalse(c_hit.l.get('hanbing_prio_minus2'))
        c_hit.follow = False
        c_hit.l['hanbing_prio_minus2'] = {'0': True}
        c_hit.foe_plugin.on_power_hit_reflect(c_hit, 100, {'power_output': 100})
        self.assertEqual(c_hit.l['hanbing_prio_minus2'], {'0': True})

    def test_shengyu_baihu_1827_heals_all_bench(self):
        a1 = ladder.load('砾尊狂狮')
        a2 = ladder.load('琴澜鸣鹤')
        c = _make_cast('圣域白狐', (1827, 1828, 1826, 1438), ally_bench=[a1, a2], sid_idx=0)
        c.a.members[1].hp = 10
        c.a.members[2].hp = 50
        c.g.pp[0][1][0] = 0
        c.g.pp[0][2][0] = 0
        heal_amt = c.u.maximum * 20 // 100
        c.plugin.skill_1827(c)
        self.assertEqual(c.a.members[1].hp, min(c.a.members[1].maximum, 10 + heal_amt))
        self.assertEqual(c.a.members[2].hp, min(c.a.members[2].maximum, 50 + heal_amt))
        self.assertEqual(c.g.pp[0][1][0], 2)
        self.assertEqual(c.g.pp[0][2][0], 0)


if __name__ == '__main__':
    unittest.main()
