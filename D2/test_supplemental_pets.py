import unittest
from ladder import LadderGame, load


class SupplementalPetsTests(unittest.TestCase):
    def test_venom_pre_evolutions_no_ult(self):
        for name in ('蔓羽毒后', '堇楹仙子', '紫薇莨儿'):
            p = load(name)
            self.assertEqual(p.cost, 3)
            sids = [s.sid for s in p.skills]
            self.assertEqual(sids, [1761, 1763, 1762, 1764])
            g = LadderGame([[p], [load('墨菲斯')]], seed=1)
            g.step('m0', 'm0')  # 寂灭封印

    def test_longzhi_and_chunzhi_feier(self):
        g = LadderGame([[load('龙之飞儿'), load('墨菲斯')], [load('墨菲斯')]], seed=1)
        g.step('m0', 'm0')  # 真龙水晶
        self.assertEqual(g.memory[0][0]['zhenlong_team_red']['until'], g.turn + 5)

        g2 = LadderGame([[load('沌之飞儿')], [load('立春')]], seed=1)
        g2.battle.teams[1].front.hp = 100
        g2.step('m1', 'm3')  # 御龙斩击(先手11)先手低于150血直接斩杀
        self.assertEqual(g2.battle.teams[1].front.hp, 0)

    def test_six_updated_pets_supplemental_skills(self):
        # 圣灵草王：草之守护 & 蔓藤舞动
        g = LadderGame([[load('圣灵草王')], [load('墨菲斯')]], seed=1)
        g.step('m1', 'm0')  # 草之守护
        self.assertGreaterEqual(g.memory[0][0]['local'].get('no_power', 0), g.turn)

        # 柴可司机：变戏法
        g2 = LadderGame([[load('柴可司机')], [load('墨菲斯')]], seed=1)
        g2.battle.teams[0].front.hp = 120
        g2.battle.teams[1].front.hp = 350
        g2.step('m3', 'm0')  # 变戏法

        # 立春：甘露普降
        g3 = LadderGame([[load('立春')], [load('墨菲斯')]], seed=1)
        g3.battle.teams[0].front.hp = 100
        g3.step('m2', 'm0')
        self.assertGreater(g3.battle.teams[0].front.hp, 100)

        # 赫斯提亚：干扰
        g4 = LadderGame([[load('赫斯提亚')], [load('墨菲斯')]], seed=1)
        g4.step('m2', 'm0')
        self.assertIn('power_weak', g4.memory[1][0]['local'])

        # 极丶魔尾战猫：远见明察
        g5 = LadderGame([[load('极丶魔尾战猫')], [load('墨菲斯')]], seed=1)
        g5.battle.teams[1].front.stages['攻击'] = 2
        g5.step('m3', 'm0')
        self.assertEqual(g5.battle.teams[1].front.stages.get('攻击', 0), 0)

        # 梅花德尔勒：虚诱掩杀
        g6 = LadderGame([[load('梅花德尔勒')], [load('墨菲斯')]], seed=1)
        g6.step('m3', 'm0')
        self.assertEqual(g6.battle.teams[0].front.stages.get('闪避', 0), 2)

    def test_suijing_binglongwang_bloodline_and_skills(self):
        # 碎镜冰龙王：首发登场获6层霜契（获得护盾、防驱逐、双防/魔攻加成并清至0）
        g = LadderGame([[load('碎镜冰龙王'), load('戴安娜')], [load('斗战胜佛')]], seed=1)
        self.assertEqual(g.memory[0][0]['local'].get('shuangqi_enter'), 6)
        self.assertEqual(g.battle.teams[0].front.shield, 90)
        self.assertTrue(g.battle.teams[0].front.defence.get('self_expel_immune'))
        self.assertEqual(g.memory[0][0]['shuangqi'], 0)

        # 冰霜映魄：召冰雹、防控、限制对手强化上限(与登场层数无关)
        g.step('m0', 'm0')
        self.assertEqual(g.common_field(), '冰雹')
        self.assertEqual(g.battle.teams[1].front.defence.get('stage_abs_cap'), 2)

        # 断岳凝天：强降对手>1级正面至1级并叠霜契
        g.battle.teams[1].front.stages['魔攻'] = 2
        g.step('m2', 'm0')
        self.assertLessEqual(g.battle.teams[1].front.stages.get('魔攻', 0), 1)

        # 碎琼乱玉：获[冰霜]标记、记录对手威力技
        p_all = load('碎镜冰龙王', skills=(90050, 90051, 90052, 90053))
        g2 = LadderGame([[p_all, load('戴安娜')], [load('斗战胜佛')]], seed=1)
        g2.step('m1', 'm0')  # 碎琼乱玉
        self.assertEqual(g2.memory[0][0].get('bingshuang'), 1)

        # 裂镜封川：触发连发
        g2.step('m2', 'm0')


if __name__ == '__main__':
    unittest.main()
