import unittest
import ladder
import pets
from extensions214 import cast_ground


def _make_game(name0, name1, *, skills0=None, skills1=None, team0=None, team1=None, seed=1):
    t0 = team0 if team0 is not None else [ladder.load(name0, skills=skills0)]
    t1 = team1 if team1 is not None else [ladder.load(name1, skills=skills1)]
    return ladder.LadderGame((t0, t1), seed=seed)


class Audit3CostBatch5Tests(unittest.TestCase):
    def test_light_peacock_cleanse_lock_and_confusion(self):
        # 苏生绽放尊重 no_cleanse_dot
        g = _make_game('光明孔雀女王', '俄尔普斯')
        g.battle.teams[0].front.defence['no_cleanse_dot'] = True
        g.battle.teams[0].front.ticks['烧伤'] = 1
        g.step('m0', 'm0')
        self.assertIn('烧伤', g.battle.teams[0].front.ticks)

        # 玄晖沐羽面对锁定时不误判有天气环境，也不误获 3 回合免控
        g2 = _make_game('光明孔雀女王', '俄尔普斯')
        cast_ground(g2, True, '锁定', 3, True)
        g2.step('m2', 'm0')
        self.assertLess(g2.info(0)[1]['local'].get('immune', -1), g2.turn)

        # 金鳞明光混乱不自伤、不自删 PP
        g3 = _make_game('光明孔雀女王', '俄尔普斯')
        g3.battle.teams[0].front.ticks['混乱'] = 2
        g3.battle.teams[0].front.shield = 0
        g3.rng.random = lambda: 0.0
        pp_before = g3.pp[0][0][0]
        g3.step('m1', 'm0')
        self.assertEqual(g3.pp[0][0][0], pp_before)

    def test_water_king_follow_cleanse_tuanyu_and_yanbo_confusion(self):
        # 碧天清晓尊重 no_cleanse_dot
        g = _make_game('汐纱水王', '俄尔普斯')
        g.battle.teams[0].front.defence['no_cleanse_dot'] = True
        g.battle.teams[0].front.ticks['烧伤'] = 1
        g.step('m0', 'm0')
        self.assertIn('烧伤', g.battle.teams[0].front.ticks)

        # 湍玉漱石对带 local['negative'] 对手也能识别免负并触发威力后固伤
        g2 = _make_game('汐纱水王', '混沌石王')
        g2.info(1)[1]['local']['negative'] = g2.turn + 3
        g2.battle.teams[1].front.hp = g2.battle.teams[1].front.maximum - 100
        g2.step('m2', 'm2')
        self.assertLess(g2.battle.teams[1].front.hp, g2.battle.teams[1].front.maximum - 100)

        # 烟波长静混乱不自伤，且缺失抗性仍按真实对手判定
        g3 = _make_game('汐纱水王', '俄尔普斯')
        g3.battle.teams[0].front.ticks['混乱'] = 2
        g3.battle.teams[0].front.hp = 200
        g3.rng.random = lambda: 0.0
        hp_before = g3.battle.teams[0].front.hp
        g3.step('m3', 'm0')
        self.assertGreaterEqual(g3.battle.teams[0].front.hp, hp_before - 120)

    def test_normal_king_last_turn_lock_and_confusion(self):
        # 怀霜临云末回合仍生效（先手 +1、威伤 +35%）
        g = _make_game('革凡普王', '俄尔普斯', skills0=(2227, 2228, 2231, 2229))
        g.info(0)[1]['local']['huaishuang'] = g.turn + 1
        self.assertEqual(pets.get_plugin('革凡普王').priority_bonus(g, 0, g.info(0)[0], g.info(0)[1], g.info(0)[0].skills[3]), 1)

        # 含光擘影燕侠强置 1 物攻穿透锁强
        g2 = _make_game('革凡普王', '俄尔普斯', skills0=(2227, 2228, 2231, 2229))
        g2.info(0)[1]['local']['yanxia'] = g2.turn + 2
        g2.battle.teams[0].lock_stage('攻击', duration=3)
        g2.battle.teams[0].front.stages['攻击'] = 4
        g2.step('m3', 'm0')
        self.assertEqual(g2.battle.teams[0].front.stages.get('攻击', 0), 1)

        # 革凡成圣混乱不删自己 PP
        g3 = _make_game('革凡普王', '俄尔普斯', skills0=(2227, 2228, 2231, 2229))
        g3.battle.teams[0].front.ticks['混乱'] = 2
        g3.rng.random = lambda: 0.0
        pp_before = g3.pp[0][0][0]
        g3.step('m3', 'm0')
        self.assertEqual(g3.pp[0][0][0], pp_before)

    def test_chaos_stone_last_turn_pressure_cleanse_and_confusion(self):
        # 裂石摧坚攻击姿态末回合仍生效
        g = _make_game('混沌石王', '俄尔普斯')
        g.info(0)[1]['local']['lieshi'] = g.turn
        self.assertTrue(pets.get_plugin('混沌石王')._is_attack_stance(g.info(0)[1]['local'], g.turn))

        # 连续使用孤壑分疆不会重复追加多个 (3, '石') 压力项
        g2 = _make_game('混沌石王', '俄尔普斯')
        g2.step('m3', 'm0')
        g2.step('m3', 'm0')
        plist = g2.info(1)[1]['local'].get('pressure', [])
        self.assertEqual(plist.count((3, '石')), 1)

        # 裂石摧坚尊重 no_cleanse_dot
        g3 = _make_game('混沌石王', '俄尔普斯')
        g3.battle.teams[0].front.defence['no_cleanse_dot'] = True
        g3.battle.teams[0].front.ticks['烧伤'] = 1
        g3.step('m1', 'm0')
        self.assertIn('烧伤', g3.battle.teams[0].front.ticks)

    def test_tayun_dual_field_and_confusion(self):
        # 碧海灵韵在天气+芬芳双场下仍正确识别芬芳并回 2 PP
        g = _make_game('踏云蹦影', '俄尔普斯')
        g.step('m3', 'm0')
        cast_ground(g, True, '暴晒', 5, True)
        self.assertEqual(g.fields.environment.active, '芬芳')
        g.pp[0][0][0] = 2
        g.step('m0', 'm0')
        self.assertEqual(g.pp[0][0][0], 3)

        # 踏云逐月混乱不打击自身
        g2 = _make_game('踏云蹦影', '俄尔普斯', skills0=(1869, 1870, 1871, 1759))
        g2.battle.teams[0].front.ticks['混乱'] = 2
        g2.battle.teams[0].front.change('攻击', 2, force=True)
        g2.rng.random = lambda: 0.0
        g2.step('m3', 'm0')
        self.assertEqual(g2.battle.teams[0].front.stages.get('攻击', 0), 2)

    def test_holy_cute_cleanse_confusion_and_nanke_dual_field(self):
        # 王者之威尊重 no_cleanse_dot
        g = _make_game('圣萌王者', '俄尔普斯')
        g.battle.teams[0].front.defence['no_cleanse_dot'] = True
        g.battle.teams[0].front.ticks['烧伤'] = 1
        g.step('m0', 'm0')
        self.assertIn('烧伤', g.battle.teams[0].front.ticks)

        # 南柯一梦在天气+梦境双场下 2 回合后仍正确触发且排除 1636 自身槽位
        g2 = _make_game('圣萌王者', '俄尔普斯', skills0=(1769, 1771, 1772, 1636))
        g2.pp[0][0] = [1, 1, 1, 5]
        g2.step('m3', 'm0')
        cast_ground(g2, True, '暴晒', 5, True)
        g2.step('m0', 'm0')
        g2.step('m0', 'm0')
        self.assertEqual(g2.pp[0][0][3], 4)
        self.assertGreaterEqual(g2.pp[0][0][1], 3)


if __name__ == '__main__':
    unittest.main()
