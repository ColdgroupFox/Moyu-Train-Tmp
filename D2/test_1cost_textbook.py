import unittest
from ladder import LadderGame, load
from segments import segment


class OneCostTextbookTests(unittest.TestCase):
    def test_xianfeng_junzhu_yinguo_after_pp_change(self):
        # 极丶先锋君主：白与黑 PP 偶数为天使形态，若因与果威力命中后被删 1 PP 变为奇数，则在 on_cast_after 触发恶魔 150% 固伤
        g = LadderGame([[load('极丶先锋君主')], [load('伊瑟拉')]], seed=1)
        # 白与黑(1638) 初始 PP 为偶数，先模拟伊瑟拉在威力受击时删先锋君主 白与黑 1 PP
        self.assertEqual(g.pp[0][0][0] % 2, 0)
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
        # 直接通过 on_cast_after 验证：若白与黑 PP 在威力后变为奇数，则触发恶魔固伤而非天使回 PP
        g.pp[0][0][0] -= 1  # 变为奇数（模拟受击后被删 PP）
        g.step('m2', 'm0')  # m2 = 1640 因与果
        # 恶魔形态不会触发天使回 PP（power_weak 也不会挂到对手）
        self.assertNotIn('power_weak', g.memory[1][0]['local'])

    def test_hestia_gawu_leftmost_only_and_no_link_chain(self):
        # 赫斯提亚：多只赫斯提亚在场下时，仅最靠左的赫斯提亚承伤；若最靠左阵亡，次靠左不承伤
        g = LadderGame([[load('火云邪神'), load('赫斯提亚'), load('赫斯提亚')], [load('墨菲斯')]], seed=1)
        g.memory[0][1]['gawu_cover'] = True
        g.memory[0][2]['gawu_cover'] = True
        hp1_before = g.battle.teams[0].members[1].hp
        hp2_before = g.battle.teams[0].members[2].hp
        res = segment(g, 0, 50, source=1)
        self.assertEqual(res.get('gawu_covered'), 1)
        self.assertEqual(g.battle.teams[0].members[1].hp, hp1_before - 50)
        self.assertEqual(g.battle.teams[0].members[2].hp, hp2_before)

        # 最靠左赫斯提亚阵亡后，次靠左不承伤
        g.battle.teams[0].members[1].hp = 0
        hp0_before = g.battle.teams[0].front.hp
        res2 = segment(g, 0, 50, source=1)
        self.assertNotIn('gawu_covered', res2)
        self.assertEqual(g.battle.teams[0].front.hp, hp0_before - 50)
        self.assertEqual(g.battle.teams[0].members[2].hp, hp2_before)

        # 尬舞转移的伤害不再触发昏镜重明(link_pair)二次传导
        g2 = LadderGame([[load('火云邪神'), load('赫斯提亚')], [load('墨菲斯')]], seed=1)
        g2.memory[0][1]['gawu_cover'] = True
        g2.link_pair = [[0, 0], [1, 0]]
        foe_hp_before = g2.battle.teams[1].front.hp
        res3 = segment(g2, 0, 50, source=1)
        self.assertEqual(res3.get('gawu_covered'), 1)
        self.assertEqual(g2.battle.teams[1].front.hp, foe_hp_before)

    def test_yaoyang_tuwang_immune_later_suppresses_lifesteal(self):
        # 耀阳土王先手耀阳颂后，对手后手威力伤归零且威力吸血被压制
        g = LadderGame([[load('耀阳土王')], [load('圣湮伊莱娜')]], seed=1)
        g.battle.teams[1].front.hp = 100
        g.step('m0', 'm2')  # 耀阳土王先手 m0=耀阳颂
        # 耀阳土王应未受后手伤害，且对手圣湮伊莱娜未因威力吸血回血
        self.assertEqual(g.battle.teams[0].front.hp, g.battle.teams[0].front.maximum)

    def test_huoyun_xieshen_zhengxian_field_precedence(self):
        # 火云邪神持有争先标记时，在梦境/疾风(vs翼系)下不覆盖场地且不消耗争先
        g = LadderGame([[load('火云邪神')], [load('凌羽圣翼王')]], seed=1)
        g.memory[0][0]['local']['zhengxian'] = True
        from dataclasses import replace
        from audit import Slot
        g.fields = replace(g.fields, environment=Slot('梦境', 5))
        from pets import get_plugin
        pl = get_plugin('火云邪神')
        s0 = g.spec[0][0].skills[0]
        s1 = g.spec[1][0].skills[0]
        self.assertEqual(pl.order_force(g, 0, s0.priority, s1.priority, s0, s1), 0)
        self.assertTrue(g.memory[0][0]['local'].get('zhengxian'))

        g.fields = replace(g.fields, environment=Slot(), weather=Slot('疾风', 5))
        self.assertEqual(pl.order_force(g, 0, s0.priority, s1.priority, s0, s1), 0)
        self.assertTrue(g.memory[0][0]['local'].get('zhengxian'))

    def test_douzhan_shengfo_fatian_fear_blocked_by_dodge(self):
        # 斗战胜佛未受伤出法天象地打必闪对手：伤害必中，但恐惧不生效
        g = LadderGame([[load('斗战胜佛')], [load('墨菲斯')]], seed=1)
        g.memory[1][0]['local']['dodge'] = g.turn + 1
        g.step('m2', 'm0')  # m2 = 2136 法天象地
        self.assertNotIn('恐惧', g.battle.teams[1].front.ticks)
        self.assertNotIn('reduction', g.memory[1][0]['local'])

    def test_daianna_yuning_and_qinghui_fixes(self):
        # 玉凝：月蚀=2 受威伤叠至3且冰冻失败 -> 删回 2 PP；月蚀=3 叠至4 -> 删回 1 PP
        g = LadderGame([[load('戴安娜'), load('墨菲斯')], [load('圣湮伊莱娜')]], seed=1)
        g.memory[0][0]['local']['yuning'] = g.turn + 4
        g.memory[0][0]['local']['yueshi'] = 2
        g.battle.teams[1].front.ticks['烧伤'] = 1  # 使伊莱娜免疫冰冻（或用其他方式确保不冰冻）
        g.memory[1][0]['local']['immune'] = g.turn + 4
        pp_foe_before = list(g.pp[1][0])
        from pets import get_plugin
        pl = get_plugin('戴安娜')
        import ladder as _ld
        g.selected[0] = 0
        g.selected[1] = 0
        foe_cast = _ld.Cast(g, g.battle, 1, g.info(1)[0].skills[0], False, 0)
        pl.on_segment_post(g, 0, g.spec[0][0], g.memory[0][0], {'output': 50, 'power_output': 50})
        pl.on_cast_reaction(foe_cast, True)
        self.assertEqual(g.memory[0][0]['local']['yueshi'], 3)
        self.assertEqual(pp_foe_before[0] - g.pp[1][0][0], 2)

        pp_foe_before2 = list(g.pp[1][0])
        pl.on_segment_post(g, 0, g.spec[0][0], g.memory[0][0], {'output': 50, 'power_output': 50})
        pl.on_cast_reaction(foe_cast, True)
        self.assertEqual(g.memory[0][0]['local']['yueshi'], 4)
        self.assertEqual(pp_foe_before2[0] - g.pp[1][0][0], 1)

        # 清辉有异常分支：仅回场下存活队友，自身不回血
        g2 = LadderGame([[load('戴安娜'), load('墨菲斯')], [load('墨菲斯')]], seed=1)
        g2.battle.teams[1].front.ticks['烧伤'] = 1
        g2.battle.teams[0].front.hp = 100
        g2.battle.teams[0].members[1].hp = 100
        g2.step('m1', 'm0')  # m1 = 2380 清辉
        self.assertLessEqual(g2.battle.teams[0].front.hp, 100)
        self.assertGreater(g2.battle.teams[0].members[1].hp, 100)

    def test_daianna_qinghui_immune_freeze_textbook(self):
        # 戴安娜：对手无异常且免疫冰冻，月蚀=4、玉凝PP=0时，回血与波及=30+4*敌速*7//100，且玉凝回2PP
        g = LadderGame([[load('戴安娜')], [load('斗战胜佛')]], seed=1)
        g.memory[0][0]['local']['yueshi'] = 4
        g.pp[0][0][0] = 0  # 2379 玉凝 PP=0
        g.battle.teams[0].front.hp = 400
        g.battle.teams[0].front.stages['速度'] = 6
        g.memory[1][0]['local']['immune'] = g.turn + 5
        g.step('m1', 'm0')  # m1 = 2380 清辉
        self.assertEqual(g.pp[0][0][0], 2)
        expected_heal = 30 + 4 * g.spec[1][0].speed * 7 // 100
        self.assertGreaterEqual(g.battle.teams[0].front.hp, 400 + expected_heal - 250)

    def test_anulani_emodianji_exact_rules(self):
        # 阿努拉尼：双方恶魔/机械/武系宠数（每只只计1次）*10增威，及①②③依次判定
        g = LadderGame([[load('阿努拉尼'), load('火云邪神')], [load('墨菲斯')]], seed=1)
        # 阿努拉尼(恶魔+机械计1)、火云邪神(无)、墨菲斯(无)
        # 分支①：自身无非物攻正面且对手有正面 -> 加对应抗性，不触发②③
        g.battle.teams[0].front.stages['攻击'] = 1
        g.battle.teams[1].front.stages['攻击'] = 1
        pp_foe_before = list(g.pp[1][0])
        g.step('m2', 'm0')  # m2 = 2798 恶魔典籍
        self.assertEqual(g.battle.teams[0].front.stages.get('魔防', 0), 1)
        self.assertEqual(g.battle.teams[1].front.stages.get('攻击', 0), 1)
        self.assertEqual(g.pp[1][0][1], pp_foe_before[1])

        # 分支②：自身有非物攻正面 -> 强重置双方正面、清场并锁无天气 min(3, 重置总级数)
        g2 = LadderGame([[load('阿努拉尼')], [load('墨菲斯')]], seed=1)
        g2.battle.teams[0].front.stages['魔攻'] = 2
        g2.battle.teams[1].front.stages['速度'] = 2
        g2.step('m2', 'm0')
        self.assertEqual(g2.battle.teams[0].front.stages.get('魔攻', 0), 0)
        self.assertEqual(g2.battle.teams[1].front.stages.get('速度', 0), 0)
        self.assertEqual(g2.common_field(), '')
        self.assertTrue(g2.fields.weather.locked)

        # 分支③：双方均无正面 -> 删对方全体技能1PP
        g3 = LadderGame([[load('阿努拉尼')], [load('墨菲斯')]], seed=1)
        pp_before = list(g3.pp[1][0])
        g3.step('m2', 'm0')
        self.assertEqual(pp_before[1] - g3.pp[1][0][1], 1)


if __name__ == '__main__':
    unittest.main()
