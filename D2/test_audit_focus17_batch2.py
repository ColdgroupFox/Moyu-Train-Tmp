import unittest
from dataclasses import replace
import ladder
from extensions214 import cast_ground


def _load(name, *, skills=None, awake=True, talent_id=None):
    pet = ladder.load(name, skills=skills)
    if not awake:
        pet = replace(pet, awake=False)
    if talent_id is not None:
        pet = replace(pet, talent_id=talent_id)
    return pet


def _make_game(name0, name1, *, skills0=None, skills1=None, team0=None, team1=None, awake0=True, awake1=True, seed=1):
    t0 = team0 if team0 is not None else [_load(name0, skills=skills0, awake=awake0)]
    t1 = team1 if team1 is not None else [_load(name1, skills=skills1, awake=awake1)]
    return ladder.LadderGame((t0, t1), seed=seed)


class AuditFocus17Batch2Tests(unittest.TestCase):
    def test_wuying_lingxian_unawake_order_and_dual_field(self):
        # 未觉醒保护色不免控
        g = _make_game('雾影灵仙', '俄尔普斯', team0=[_load('雾影灵仙', awake=False, talent_id=71)])
        self.assertFalse(g.immune(0, '恐惧'))

        # 腾雾游空先手受后手伤害正确减伤
        g2 = _make_game('雾影灵仙', '俄尔普斯')
        g2.battle.teams[0].front.change('速度', 2, force=True)
        g2.step('m0', 'm0')
        self.assertEqual(g2.info(0)[1]['local'].get('tengwu_turn'), g2.turn)

        # 水月倒影 4 回合免驱不是永久
        g3 = _make_game('雾影灵仙', '俄尔普斯', skills0=(3634, 3631, 3632, 1743))
        g3.step('m3', 'm0')
        self.assertTrue(g3.battle.teams[0].immune)
        self.assertEqual(g3.battle.teams[0].immune_left, 3)

        # 浪涌虹流阴雨+铁壁双场时保留阴雨并清铁壁
        g4 = _make_game('雾影灵仙', '踏云蹦影')
        g4.battle.teams[0].front.shield = 100
        cast_ground(g4, True, '阴雨', 5, True)
        cast_ground(g4, True, '铁壁', 5, True)
        g4.step('m3', 'm0')
        self.assertEqual(g4.fields.weather.active, '阴雨')
        self.assertEqual(g4.fields.environment.active, '')

    def test_chiyi_maoniu_last_turn_cleanse_and_confusion(self):
        # 纳火斩勘末回合仍生效
        g = _make_game('赤翼牦牛', '俄尔普斯')
        g.info(0)[1]['local']['nahuo'] = g.turn
        import pets
        self.assertEqual(pets.get_plugin('赤翼牦牛').on_heal_rate(g, 0, 0, g.info(0)[0], g.info(0)[1]), (0, 0, True))

        # 烜角穿魂尊重 no_cleanse_dot，不误给怒火/回 PP
        g2 = _make_game('赤翼牦牛', '俄尔普斯')
        g2.battle.teams[0].front.defence['no_cleanse_dot'] = True
        g2.battle.teams[0].front.ticks['烧伤'] = 1
        g2.step('m3', 'm0')
        self.assertIn('烧伤', g2.battle.teams[0].front.ticks)
        self.assertEqual(g2.info(0)[1].get('nuhuo', 0), 0)

        # 焚云炽翼混乱不重置自身正面
        g3 = _make_game('赤翼牦牛', '俄尔普斯')
        g3.battle.teams[0].front.ticks['混乱'] = 2
        g3.battle.teams[0].front.change('攻击', 2, force=True)
        g3.rng.random = lambda: 0.0
        g3.step('m2', 'm0')
        self.assertEqual(g3.battle.teams[0].front.stages.get('攻击', 0), 2)

    def test_shuoguo_gelan_ko_lock_and_confusion(self):
        # 春水淙淙阵亡强置敌双攻 -2 穿透锁强
        g = _make_game('硕果格兰', '俄尔普斯')
        g.info(0)[1]['local']['chunshui'] = g.turn + 2
        g.battle.teams[1].lock_stage('攻击', duration=3)
        g.battle.teams[1].lock_stage('魔攻', duration=3)
        import pets
        pets.get_plugin('硕果格兰').on_ko(g, 0, 0, g.info(0)[0], g.info(0)[1], lambda *a, **kw: None)
        self.assertEqual(g.battle.teams[1].front.stages.get('攻击'), -2)
        self.assertEqual(g.battle.teams[1].front.stages.get('魔攻'), -2)

        # 乱花迷眼混乱不转换自身异常
        g2 = _make_game('硕果格兰', '俄尔普斯', skills0=(3263, 3264, 3265, 2906))
        g2.battle.teams[0].front.ticks['混乱'] = 2
        g2.battle.teams[0].front.change('攻击', -1, force=True)
        g2.rng.random = lambda: 0.0
        g2.step('m3', 'm0')
        self.assertEqual(g2.battle.teams[0].front.stages.get('攻击', 0), -1)

    def test_anulani_last_turn_and_confusion(self):
        # 幽冥终章末回合仍生效
        g = _make_game('阿努拉尼', '俄尔普斯')
        g.info(0)[1]['local']['youming'] = g.turn
        import pets
        main, fixed, _ = pets.get_plugin('阿努拉尼').on_segment_pre(g, 0, g.info(0)[0], g.info(0)[1], 100, 60, None, [], [])
        self.assertEqual(fixed, 20)
        self.assertEqual(main, 40)

        # 恶魔典籍混乱不恐惧或删自己 PP
        g2 = _make_game('阿努拉尼', '俄尔普斯')
        g2.battle.teams[0].front.ticks['混乱'] = 2
        g2.rng.random = lambda: 0.0
        pp_before = g2.pp[0][0][0]
        g2.step('m2', 'm0')
        self.assertEqual(g2.pp[0][0][0], pp_before)

    def test_meihua_deerle_last_turn_and_wangpai(self):
        # 绅士剑舞末回合仍触发减伤分支（后手出招后下一回合减半，对手出变化技不消耗）
        g = _make_game('梅花德尔勒', '俄尔普斯', skills0=(2714, 2715, 1735, 90040))
        g.info(0)[1]['local']['shenshi'] = g.turn + 1
        g.step('m1', 'm1')
        self.assertTrue(g.info(0)[1]['local'].get('shenshi_half_active'))

        # 王牌突刺混乱不麻醉自己
        g2 = _make_game('梅花德尔勒', '俄尔普斯')
        g2.battle.teams[0].front.ticks['混乱'] = 2
        g2.rng.random = lambda: 0.0
        g2.step('m1', 'm0')
        self.assertNotIn('麻醉', g2.battle.teams[0].front.ticks)

    def test_fuxi_and_lanyi_shuiling_dual_field_and_confusion(self):
        # 福熙水灵步青云在阴雨+铁壁双场下清除铁壁并保留阴雨
        g = _make_game('福熙水灵', '踏云蹦影')
        g.pp[0][0][0] = 0
        cast_ground(g, True, '阴雨', 5, True)
        cast_ground(g, True, '铁壁', 5, True)
        g.step('m3', 'm0')
        self.assertEqual(g.fields.weather.active, '阴雨')
        self.assertEqual(g.fields.environment.active, '')

        # 春满枝混乱不驱逐自己
        g2 = _make_game('福熙水灵', '俄尔普斯', team0=[_load('福熙水灵'), _load('墨菲斯')])
        g2.battle.teams[0].front.ticks['混乱'] = 2
        g2.rng.random = lambda: 0.0
        g2.step('m2', 'm0')
        self.assertEqual(g2.battle.teams[0].active, 0)


if __name__ == '__main__':
    unittest.main()
