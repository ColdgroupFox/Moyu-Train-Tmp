import unittest
import arena
import ladder


def _make_game(name0, name1, *, skills0=None, skills1=None, team0=None, team1=None, seed=1):
    t0 = team0 if team0 is not None else [ladder.load(name0, skills=skills0)]
    t1 = team1 if team1 is not None else [ladder.load(name1, skills=skills1)]
    return ladder.LadderGame((t0, t1), seed=seed)


class ShellyWingKingPhoenixTests(unittest.TestCase):
    def test_shelly_core_and_skills(self):
        # 2622 A101再生：清空结晶进暴走、清护盾、召铁壁
        g = _make_game('雪莉再生机', '俄尔普斯')
        g.battle.teams[0].front.give_shield(100)
        g.step('m0', 'm2')
        self.assertEqual(g.pp[0][0][0], 0)
        self.assertEqual(g.battle.teams[0].front.shield, 0)
        self.assertGreaterEqual(g.info(0)[1]['local'].get('shelly_overdrive', -1), g.turn)
        self.assertEqual(g.fields.environment.active, '铁壁')

        # 2625 翳月沉雾：敌睡眠/冰冻/恐惧取消威力打 999 固伤回全技 2 PP
        g2 = _make_game('雪莉再生机', '俄尔普斯')
        g2.battle.teams[1].front.ticks['冰冻'] = 1
        g2.pp[0][0][0] = 0
        g2.step('m3', 'wait')
        self.assertEqual(g2.battle.teams[1].front.hp, 0)
        self.assertEqual(g2.pp[0][0][0], 2)

        # 1284 借尸还魂 & 962 聚能光照
        g3 = _make_game('雪莉再生机', '俄尔普斯',
                        skills0=(2622, 1284, 962, 500),
                        team0=[ladder.load('雪莉再生机', skills=(2622, 1284, 962, 500)), ladder.load('俄尔普斯')])
        g3.battle.teams[0].front.change('魔攻', 2, force=True)
        g3.battle.teams[0].members[1].hp = 200
        g3.step('m1', 'm0')
        self.assertGreater(g3.battle.teams[0].members[1].hp, 200)
        self.assertEqual(g3.battle.teams[0].members[1].stages.get('魔攻', 0), 2)

    def test_wing_king_core_and_skills(self):
        # 无血脉加载与 2570 行空驭气限伤 200
        wk = ladder.load('凌羽圣翼王')
        self.assertEqual(wk.talent, '无血脉')
        g = _make_game('凌羽圣翼王', '俄尔普斯')
        g.step('m0', 'm2')
        self.assertGreaterEqual(g.info(0)[1]['local'].get('xingkong', -1), g.turn)
        self.assertEqual(g.fields.weather.active, '疾风')

        # 2483 层岚风切：叠标记至 3 层删敌全技 1 PP
        g2 = _make_game('凌羽圣翼王', '俄尔普斯', skills0=(2570, 2573, 2571, 2483))
        g2.info(1)[1]['cenglan'] = 2
        pp_before = g2.pp[1][0][0]
        g2.step('m3', 'm0')
        self.assertEqual(g2.info(1)[1]['cenglan'], 3)
        self.assertGreaterEqual(pp_before - g2.pp[1][0][0], 1)

    def test_phoenix_core_and_link(self):
        # 镜影复生：首次触发保 1 血、按镜影回血、全技 +2 PP
        g = _make_game('乾镜双凤', '俄尔普斯')
        g.info(0)[1]['mirror'] = 120
        g.pp[0][0][0] = 1
        g.battle.teams[0].front.hp = 10
        from segments import segment
        segment(g, 0, 200, source=1, power=True, skill_element='石', enemy_skill=True)
        self.assertEqual(g.info(0)[1]['mirror'], 0)
        self.assertEqual(g.info(0)[1]['mirror_revives'], 1)
        self.assertGreater(g.battle.teams[0].front.hp, 1)
        self.assertEqual(g.pp[0][0][0], 3)

        # 2565 昏镜重明：同编号宠物连续使用建立链接，减疗 20% 且转移 20% 伤害
        g2 = _make_game('乾镜双凤', '俄尔普斯',
                        team0=[ladder.load('乾镜双凤'), ladder.load('俄尔普斯')],
                        team1=[ladder.load('俄尔普斯')])
        g2.step('m3', 'm0')
        g2.step('m3', 'm0')
        self.assertIsNotNone(getattr(g2, 'link_pair', None))
        mate_hp_before = g2.battle.teams[0].members[1].hp
        segment(g2, 1, 100, source=0, power=True, skill_element='火', enemy_skill=True)
        self.assertEqual(mate_hp_before - g2.battle.teams[0].members[1].hp, 20)

    def test_arena_three_pets_replay(self):
        cfg = arena.defaults()
        cfg['teams'][0] = [arena.build('雪莉再生机'), arena.build('凌羽圣翼王'), arena.build('乾镜双凤')]
        cfg['teams'][1] = [dict(arena.build(ladder.TEA), awake=False), dict(arena.build(ladder.INK), awake=False)]
        a = arena.Arena(cfg)
        a.step('m0', 'm3')
        a.step('s1', 'm3')
        a.step('s2', 'm3')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])


if __name__ == '__main__':
    unittest.main()
