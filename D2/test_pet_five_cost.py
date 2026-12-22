"""五费双宠（巴哈姆特 / 海芙约忒）完整机制与重放测试。"""
from pathlib import Path
from unittest import TestCase

import arena
import ladder
from workbench import Workbench


def _game(left, right, *, seed=7):
    return ladder.LadderGame(
        [[ladder.load(n) if isinstance(n, str) else n for n in row] for row in (left, right)],
        seed=seed,
    )


class FiveCostPetTests(TestCase):
    def test_load_dual_talents_and_five_skills(self):
        b_chejia = ladder.load('巴哈姆特', talent_id=78)
        b_cunjin = ladder.load('巴哈姆特', talent_id=79, skills=(3267, 3268, 3270, 3271))
        self.assertEqual((b_chejia.cost, b_chejia.pid, b_chejia.talent, b_chejia.talent_id), (5, 3172, '彻甲', 78))
        self.assertEqual((b_cunjin.talent, b_cunjin.talent_id), ('寸劲', 79))
        self.assertEqual([s.sid for s in b_cunjin.skills], [3267, 3268, 3270, 3271])

        h_bishui = ladder.load('海芙约忒', talent_id=46)
        h_lingxu = ladder.load('海芙约忒', talent_id=48, skills=(3044, 3045, 3016, 3047))
        self.assertEqual((h_bishui.cost, h_bishui.pid, h_bishui.talent, h_bishui.talent_id), (5, 3092, '碧水惊秋', 46))
        self.assertEqual((h_lingxu.talent, h_lingxu.talent_id), ('凌虚含烟', 48))
        self.assertEqual([s.sid for s in h_lingxu.skills], [3044, 3045, 3016, 3047])

        with self.assertRaises(ValueError):
            ladder.load('巴哈姆特', talent_id=46)
        with self.assertRaises(ValueError):
            ladder.load('海芙约忒', skills=(3267, 3044, 3045, 3016))

        init_data = Workbench(Path('__no_five_session__')).call('init', None)
        self.assertEqual(len(init_data['presets']['巴哈姆特']['talents']), 2)
        self.assertEqual(len(init_data['presets']['巴哈姆特']['pool']), 5)
        self.assertEqual(len(init_data['presets']['海芙约忒']['talents']), 2)
        self.assertEqual(len(init_data['presets']['海芙约忒']['pool']), 5)

    def test_bahamut_immunities_gangqi_and_talents(self):
        # 免疫恐惧、束缚
        g = _game(['巴哈姆特'], [ladder.INK])
        self.assertEqual(g.apply_status(0, '恐惧', source=1), '免疫')
        self.assertEqual(g.apply_status(0, '束缚', source=1), '免疫')
        self.assertEqual(g.memory[0][0]['gangqi'], 6)

        # 水系打神水直接打入罡气；彻甲上限 2 层
        g2 = _game([ladder.load('巴哈姆特', talent_id=78)], ['海芙约忒'])
        g2.step('m1', 'm0')  # 气蕴沧溟（水）打神水
        self.assertEqual(g2.memory[0][0]['gangqi'], 5)
        self.assertEqual(g2.memory[0][0]['gangqi_targets'].get('0'), 1)

        # 寸劲上限 1 层，永久暴伤减半且固伤 ±20 / 对巴哈 ±40
        g3 = _game([ladder.load('巴哈姆特', talent_id=79), ladder.PAN], [ladder.INK])
        g3.step('m2', 'm1')  # 飞霰流虹（武）打非武，累计第 1 次未打入
        self.assertEqual(g3.memory[0][0]['gangqi_targets'].get('0', 0), 0)
        g3.step('m2', 'm1')  # 累计第 2 次打入 1 层寸劲
        self.assertEqual(g3.memory[0][0]['gangqi_targets'].get('0'), 1)
        self.assertEqual(g3.memory[1][0]['crit_damage_mult'], 50)
        self.assertIn('cunjin', g3.memory[1][0])

    def test_bahamut_skills_and_replay(self):
        cfg = arena.defaults()
        cfg['teams'][0] = [dict(arena.build('巴哈姆特'), talent_id=78, skill_ids=[3267, 3268, 3270, 3271])]
        cfg['teams'][1] = [arena.build(ladder.INK)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')  # 山止川行召唤化境
        self.assertEqual(a.game.common_field(), '化境')
        self.assertIn('罡气 6', a.observe()['badges'][0])

        # 沐日逐光：化境下先手提升且先手触发额外 2 回合
        a.step('m3', 'm1')
        self.assertEqual(a.game.battle.teams[0].front.hp > 0, True)

        rec = a.record()
        replayed = arena.Arena.replay(rec)
        self.assertEqual(replayed.observe()['badges'], a.observe()['badges'])

    def test_hafyote_cap_rage_zhanyi_and_skills(self):
        # 非神水限伤 200 转怒气，神水不限伤
        g = _game([ladder.load('海芙约忒', talent_id=48, skills=(3044, 3045, 3016, 3047))], [ladder.DRAGON])
        self.assertEqual(g.apply_status(0, '睡眠', source=1), '免疫')
        self.assertEqual(g.apply_status(0, '麻醉', source=1), '免疫')
        self.assertEqual(g.apply_status(0, '诅咒', source=1), '免疫')

        # 霞姿月韵 + 海市蜃楼环境增强至 75
        g.step('m0', 'm1')
        self.assertEqual(g.common_field(), '海市蜃楼')
        self.assertEqual(g.memory[0][0]['local'].get('xiazi'), 7)

        # 叠嶂扶影使对手下一次威力归零并记录
        g.step('m2', 'm1')
        self.assertTrue(g.memory[0][0].get('fuying_stored') is not None or g.battle.teams[1].front.ticks.get('冰冻') is not None)

    def test_hafyote_arena_replay_and_badges(self):
        cfg = arena.defaults()
        cfg['teams'][0] = [dict(arena.build('海芙约忒'), talent_id=46, skill_ids=[3044, 3045, 3016, 3046])]
        cfg['teams'][1] = [dict(arena.build('巴哈姆特'), talent_id=79)]
        a = arena.Arena(cfg)
        a.step('m3', 'm2')
        obs = a.observe()
        self.assertIsInstance(obs['badges'][0], list)
        rec = a.record()
        a2 = arena.Arena.replay(rec)
        self.assertEqual(a2.observe()['battle']['teams'][0]['members'][0], a.observe()['battle']['teams'][0]['members'][0])

    def test_hafyote_excess_damage_over_200_to_rage(self):
        from segments import segment

        # 碧水惊秋（46）：非神水系单段 340 -> 限伤 200，超额 140 转怒气；上限 200
        g = _game([ladder.load('海芙约忒', talent_id=46)], [ladder.INK])
        r1 = segment(g, 0, 340, source=1, power=True, skill_element='武')
        self.assertEqual((r1['hp_loss'], r1['after_shield'], r1['excess'], r1['nuqi_gain']), (200, 340, 140, 140))
        self.assertEqual(g.memory[0][0]['nuqi'], 140)

        r2 = segment(g, 0, 350, source=1, power=True, skill_element='火')
        self.assertEqual(r2['hp_loss'], 200)
        self.assertEqual(r2['nuqi_gain'], 60)
        self.assertEqual(g.memory[0][0]['nuqi'], 200)

        # 凌虚含烟（48）：怒气上限 300 且每次限伤获得 1 层战意；带护盾先扣盾再算超额 200
        g2 = _game([ladder.load('海芙约忒', talent_id=48)], [ladder.INK])
        g2.battle.teams[0].front.shield = 60
        r3 = segment(g2, 0, 340, source=1, power=True, skill_element='武')
        self.assertEqual((r3['absorbed'], r3['after_shield'], r3['hp_loss'], r3['nuqi_gain']), (60, 280, 200, 80))
        self.assertEqual((g2.memory[0][0]['nuqi'], g2.memory[0][0]['zhanyi']), (80, 1))

        # 神水系技能不触发 200 限伤，也不转怒气
        g3 = _game([ladder.load('海芙约忒', talent_id=48)], ['海芙约忒'])
        r4 = segment(g3, 0, 340, source=1, power=True, skill_element='神水')
        self.assertEqual(r4['hp_loss'], 340)
        self.assertFalse(r4['capped'])
        self.assertEqual(g3.memory[0][0].get('nuqi', 0), 0)

    def test_hafyote_fuying_records_later_status_and_lingxu_overflow_splash(self):
        # 叠嶂扶影先手：面对免疫冰冻且无雨/海市时拦截对手后手异常并记录到 next_status
        g = _game(
            [ladder.load('海芙约忒', talent_id=48, skills=(3044, 3045, 3016, 3046)), ladder.INK],
            [ladder.MECH, ladder.PAN],
        )
        g.first = 0
        g.step('m2', 'm1')  # 叠嶂扶影 vs 铦钢刃（后手尝试施加恐惧）
        self.assertEqual(g.battle.teams[1].next_status, '恐惧')

        # 凌虚含烟乘胜用变化技（渊云点墨）扣 1 战意，奶满血队友溢出并波及敌方场下
        g.memory[0][0]['zhanyi'] = 3
        foe_bench_before = g.battle.teams[1].members[1].hp
        g.step('m1', 'm0')
        self.assertEqual(g.memory[0][0]['zhanyi'], 2)
        self.assertLess(g.battle.teams[1].members[1].hp, foe_bench_before)

    def test_bahamut_muri_blocks_later_status_and_qiyun_immune_sustain(self):
        # 沐日逐光先手：免疫后手异常并全技能 +1PP、删敌主动技能 1PP
        g = _game(
            [ladder.load('巴哈姆特', talent_id=78, skills=(3267, 3268, 3270, 3271))],
            [ladder.load(ladder.INK)],
        )
        g.step('m3', 'm2')  # 巴哈(先手9? 墨菲斯m2先手10 -> 提升巴哈速度确保先手)
        g2 = _game(
            [ladder.load('巴哈姆特', talent_id=78, skills=(3267, 3268, 3270, 3271))],
            [ladder.DRAGON],
        )
        g2.step('m1', 'm1')  # 气蕴沧溟注册 immune 4 回合至 durations
        self.assertIn('immune', g2.memory[0][0]['local'].get('durations', {}))

        # 沐日逐光先手拦截后手异常（巴哈姆特速度139 > 潘多拉，选同先手或高先手）
        g3 = _game(
            [ladder.load('巴哈姆特', talent_id=78, skills=(3267, 3268, 3270, 3271))],
            [ladder.PAN],
        )
        g3.first = 0
        g3.memory[0][0]['local']['muri_immune_turn'] = g3.turn
        self.assertEqual(g3.apply_status(0, '迷惑', source=1), '免疫')
        # 场地异常（source=None）不被沐日逐光误免疫
        self.assertEqual(g3.apply_status(0, '睡眠', source=None), '已记录')

    def test_five_cost_edge_cases_awake_and_cunjin_bench(self):
        from dataclasses import replace
        from segments import segment

        # 1. 海芙约忒未觉醒（awake=False）：仍可使用霞姿月韵海市固伤-50与渊云受击前回复，但无200限伤
        h_unawake = replace(ladder.load('海芙约忒', talent_id=46, skills=(3044, 3045, 3016, 3046)), awake=False)
        g = _game([h_unawake], [ladder.INK])
        g.memory[0][0]['nuqi'] = 80
        g.step('m0', 'm0')  # 霞姿月韵
        r_fixed = segment(g, 0, 75, source=None)
        self.assertEqual(r_fixed['hp_loss'], 25)  # 75 - 50
        r_big = segment(g, 0, 340, source=1, power=True, skill_element='武')
        self.assertEqual(r_big['hp_loss'], 340)  # 未觉醒不触发200限伤

        # 2. 寸劲对巴哈姆特±40、换下后对队友±20
        g2 = _game([ladder.load('巴哈姆特', talent_id=79), ladder.PAN], [ladder.INK])
        g2.step('m2', 'm1')
        g2.step('m2', 'm1')  # 打满1层寸劲
        self.assertIn('cunjin', g2.memory[1][0])
        r_vs_baha = segment(g2, 0, 50, source=1)
        self.assertEqual(r_vs_baha['hp_loss'], 10)  # 50 - 40
        g2.step('s1', 'm1')  # 巴哈换下，潘多拉上场
        r_vs_ally = segment(g2, 0, 50, source=1)
        self.assertEqual(r_vs_ally['hp_loss'], 30)  # 50 - 20

    def test_bahamut_gangqi_immune_one_skill_turn_semantics(self):
        # 免疫依赖施法前已有标记。新层在技能结算后才打入。
        g = _game([ladder.load('巴哈姆特', talent_id=78)], [ladder.DRAGON])
        g.memory[0][0].update(gangqi=5, gangqi_targets={'0': 1})
        g.step('m3', 'm0')
        self.assertIn('gangqi_immune', g.memory[0][0]['local'])

        # 第 2 回合：对手先手施加异常时，巴哈尚未出招，依然免疫
        g.first = 1
        self.assertEqual(g.apply_status(0, '冰冻', source=1), '免疫')

        # 第 2 回合：巴哈先手出变化技（不刷新 gangqi_immune）后，gangqi_immune 到期清除
        g.step('m0', 'm0')  # 山止川行(先手15) 不触发威力技 gangqi_immune，结束后到期
        self.assertNotIn('gangqi_immune', g.memory[0][0]['local'])

    def test_dual_protect_extend_sustain_no_off_by_one(self):
        from dataclasses import replace

        pan_unawake = replace(ladder.load(ladder.PAN), awake=False)
        # 1. 海芙约忒：第 1 回合霞姿月韵(6回合) -> 第 3 回合渊云点墨(5回合) 应续到第 8 回合到期
        g = _game([ladder.load('海芙约忒', talent_id=46)], [pan_unawake])
        g.step('m0', 'm0')
        self.assertEqual(g.memory[0][0]['local']['durations']['immune'], [0, 6, 1])

        g.battle.teams[0].front.hp = g.battle.teams[0].front.maximum
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
        g.pp[1][0][0] = 6
        g.step('m3', 'm0')
        self.assertEqual(g.memory[0][0]['local']['durations']['immune'], [0, 5, 2])

        g.battle.teams[0].front.hp = g.battle.teams[0].front.maximum
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
        g.pp[1][0][0] = 6
        g.step('m1', 'm0')  # 若存在 off-by-one 会误判无需续期而留在 [0, 4, 3]
        self.assertEqual(g.memory[0][0]['local']['durations']['immune'], [1, 5, 3])

        for _ in range(4):
            g.battle.teams[0].front.hp = g.battle.teams[0].front.maximum
            g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
            g.pp[1][0][0] = 6
            g.step('m3', 'm0')
        self.assertEqual(g.memory[0][0]['local']['durations']['immune'], [1, 1, 7])

        g.battle.teams[0].front.hp = g.battle.teams[0].front.maximum
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
        g.step('m3', 'm1')  # 第 8 回合：海芙 m3(先手10) 后手 vs 潘多拉 m1(先手11) 先手
        self.assertNotIn('迷惑', g.battle.teams[0].front.ticks)
        self.assertNotIn('immune', g.memory[0][0]['local'])

        # 2. 短防控不缩短长防控：墨菲斯 6 回合丹青描风骨后，第 2 回合 3 回合砚海渡云笺不缩短之
        g2 = _game(
            [ladder.load(ladder.INK)],
            [pan_unawake, replace(ladder.load(ladder.DRAGON), awake=False)],
        )
        g2.step('m1', 'm0')
        self.assertEqual(g2.memory[0][0]['local']['durations']['immune'], [1, 6, 1])
        g2.step('m2', 'm0')
        self.assertEqual(g2.memory[0][0]['local']['durations']['immune'], [1, 5, 2])

    def test_five_cost_audit_fixes(self):
        from segments import segment

        # 1. 巴哈姆特飞霰流虹 miss 仍累计并打入罡气；PP 差>=2 且 miss 仍额外删全技 1 PP 并回 10 血
        g = _game([ladder.load('巴哈姆特', talent_id=78)], [ladder.INK])
        g.memory[0][0]['feixian_last_pp'] = 12
        g.pp[0][0][2] = 10
        g.memory[0][0]['blind'] = {'2': 1}
        foe_pp_before = g.pp[1][0][:]
        g.step('m2', 'm1')  # miss，但第 1 次攻击已累计
        self.assertEqual(g.memory[0][0]['attack_counts'].get('0'), 1)
        self.assertEqual(g.pp[1][0][1], foe_pp_before[1] - 2)  # 额外删全技 1 PP 必中生效(含自耗1)
        self.assertFalse(g.memory[0][0]['local'].get('feixian_delta_ge2'))

        # 2. 巴哈姆特腾蛟游龙溢出固伤穿盾不消耗对手护盾
        g2 = _game([ladder.load('巴哈姆特', talent_id=78)], [ladder.DRAGON])
        g2.battle.teams[1].front.shield = 500
        g2.memory[0][0].update(gangqi=5, gangqi_targets={'0': 1})
        g2.step('m3', 'm0')  # 用已有的一层测试溢出固伤穿盾
        cast_ev = [e for e in g2.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']['events']
        fixed_ev = [x for x in cast_ev if x.get('event') == '固伤']
        self.assertTrue(fixed_ev and all(x.get('absorbed', 0) == 0 for x in fixed_ev))

        # 3. 海芙约忒无 skill_element 的敌方固伤同样触发 200 限伤与转怒
        g3 = _game([ladder.load('海芙约忒', talent_id=46)], [ladder.INK])
        r = segment(g3, 0, 320, source=1)
        self.assertEqual(r['hp_loss'], 200)
        self.assertEqual(g3.memory[0][0]['nuqi'], 120)
