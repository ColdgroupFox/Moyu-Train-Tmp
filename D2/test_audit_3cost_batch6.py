import unittest
import ladder
import pets


def _make_game(name0, name1, *, skills0=None, skills1=None, team0=None, team1=None, seed=1):
    t0 = team0 if team0 is not None else [ladder.load(name0, skills=skills0)]
    t1 = team1 if team1 is not None else [ladder.load(name1, skills=skills1)]
    return ladder.LadderGame((t0, t1), seed=seed)


class Audit3CostBatch6Tests(unittest.TestCase):
    def test_venom_king_confusion_and_no_cleanse_dot(self):
        # 幻鸩毒王寂灭封印混乱不自打 999 或自倒置正面
        g = _make_game('幻鸩毒王', '俄尔普斯')
        g.battle.teams[0].front.ticks['混乱'] = 2
        g.battle.teams[0].front.ticks['束缚'] = 1
        g.battle.teams[0].front.change('魔攻', 2, force=True)
        g.rng.random = lambda: 0.0
        g.step('m1', 'm0')
        self.assertGreater(g.battle.teams[0].front.hp, 0)
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻', 0), 2)

        # 幻魅之瞳尊重 no_cleanse_dot，不转移未净化的 DOT
        g2 = _make_game('幻鸩毒王', '俄尔普斯')
        g2.battle.teams[0].front.defence['no_cleanse_dot'] = True
        g2.battle.teams[0].front.ticks['烧伤'] = 1
        g2.step('m3', 'm0')
        self.assertIn('烧伤', g2.battle.teams[0].front.ticks)
        self.assertNotIn('烧伤', g2.battle.teams[1].front.ticks)

    def test_light_shelly_last_turn_and_confusion(self):
        # 圣光祝福末回合仍提供全队增伤
        g = _make_game('光之雪莉', '俄尔普斯')
        g.info(0)[1]['shengguang_atk'] = {'pct': 20, 'perm': False}
        g.info(0)[1]['local']['shengguang_atk_timer'] = g.turn
        pl = pets.get_plugin('光之雪莉')
        self.assertEqual(pl.on_team_attack_scale(g, 0, 0, g.info(0)[1], g.battle.teams[0].front, g.battle.teams[1].front, g.info(0)[0].skills[3]), 120)

        # 永恒思念混乱不自追 50% 固伤
        g2 = _make_game('光之雪莉', '俄尔普斯')
        g2.info(0)[1]['intimacy'] = 50
        g2.battle.teams[0].front.ticks['混乱'] = 2
        g2.battle.teams[0].front.hp = 300
        g2.rng.random = lambda: 0.0
        hp_before = g2.battle.teams[0].front.hp
        g2.step('m3', 'm0')
        self.assertGreater(hp_before - g2.battle.teams[0].front.hp, 0)
        self.assertGreater(g2.battle.teams[0].front.hp, 0)

    def test_zhaoxi_last_turn_and_confusion(self):
        # 太初觉醒末回合时光倒流仍触发 40% 自回血
        g = _make_game('朝曦冰夕', '俄尔普斯')
        g.info(0)[1]['local']['taichu_awake'] = g.turn + 1
        g.battle.teams[0].front.hp = 100
        g.step('m1', 'm1')
        self.assertGreater(g.battle.teams[0].front.hp, 100)

        # 绝对时间混乱低血不打自己 9999
        g2 = _make_game('朝曦冰夕', '俄尔普斯')
        g2.battle.teams[0].front.hp = 20
        g2.battle.teams[0].front.ticks['混乱'] = 2
        g2.rng.random = lambda: 0.0
        g2.step('m2', 'm0')
        self.assertGreater(g2.battle.teams[0].front.hp, 0)

    def test_feier_crystal_aura_fear_cleanse_and_confusion(self):
        # 真龙水晶走 segment（受护盾吸收）并写入 team_auras['def']
        g = _make_game('龙之飞儿', '俄尔普斯')
        g.battle.teams[0].front.shield = 100
        hp_before = g.battle.teams[0].front.hp
        g.step('m0', 'm0')
        self.assertEqual(g.team_auras[0].get('def'), '龙之飞儿:真龙水晶')
        self.assertGreater(g.battle.teams[0].front.hp, hp_before - g.battle.teams[0].front.maximum * 20 // 100)

        # 圣龙恐吓正确设置 cannot_act_turn
        g2 = _make_game('龙之飞儿', '俄尔普斯', skills0=(1584, 1585, 90013, 90014))
        g2.step('m3', 'm0')
        self.assertEqual(g2.info(0)[1]['local'].get('cannot_act_turn'), g2.turn + 1)

        # 真龙血脉尊重 no_cleanse_dot
        g3 = _make_game('龙之飞儿', '俄尔普斯', skills0=(1584, 1585, 90013, 90014))
        g3.battle.teams[0].front.defence['no_cleanse_dot'] = True
        g3.battle.teams[0].front.ticks['烧伤'] = 1
        g3.step('m2', 'm0')
        self.assertIn('烧伤', g3.battle.teams[0].front.ticks)

        # 御龙斩击混乱不打自己 100 固伤
        g4 = _make_game('龙之飞儿', '俄尔普斯', skills0=(1584, 1585, 90013, 90014))
        g4.battle.teams[0].front.ticks['混乱'] = 2
        g4.battle.teams[0].front.hp = 150
        g4.rng.random = lambda: 0.0
        g4.step('m1', 'm0')
        self.assertGreater(g4.battle.teams[0].front.hp, 0)


if __name__ == '__main__':
    unittest.main()
