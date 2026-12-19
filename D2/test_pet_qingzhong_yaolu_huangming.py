import unittest
import arena
import ladder
from extensions214 import cast_ground


def _make_game(name0, name1, *, skills0=None, skills1=None, team0=None, team1=None, seed=1):
    t0 = team0 if team0 is not None else [ladder.load(name0, skills=skills0)]
    t1 = team1 if team1 is not None else [ladder.load(name1, skills=skills1)]
    return ladder.LadderGame((t0, t1), seed=seed)


class QingzhongYaoluHuangmingTests(unittest.TestCase):
    def test_qingzhong_core_and_skills(self):
        # 2996 展诗会舞：变化技全队回 25 血，雷暴下敌清雷暴删 1 PP
        g = _make_game('青钟翾狐', '卡利俄珀',
                       team0=[ladder.load('青钟翾狐'), ladder.load('云举瑶鹿')],
                       skills1=(3349, 3353, 3350, 2667))
        g.battle.teams[0].members[1].hp = 300
        g.step('m0', 'm0')
        self.assertEqual(g.battle.teams[0].members[1].hp, 325)
        self.assertEqual(g.fields.weather.active, '雷暴')
        pp_2667_before = g.pp[1][0][3]
        g.step('m1', 'm3')
        self.assertEqual(pp_2667_before - g.pp[1][0][3], 2)  # 1 主动消耗 + 1 血脉删 PP

        # 2998 翾灵击雷：后手9尾追固伤
        g2 = _make_game('青钟翾狐', '俄尔普斯')
        g2.info(0)[1]['local']['fulei'] = 8
        g2.battle.teams[0].front.change('速度', -6, force=True)
        foe_hp = g2.battle.teams[1].front.hp
        g2.step('m2', 'm0')
        self.assertLess(g2.battle.teams[1].front.hp, foe_hp)

        # 2999 驰援北斗：miss 仍生效，上回合未用威力强制消强
        g3 = _make_game('青钟翾狐', '俄尔普斯')
        g3.battle.teams[1].front.change('攻击', 2, force=True)
        g3.info(0)[1]['blind'] = {'3': 1}
        g3.step('m3', 'm0')
        self.assertEqual(g3.battle.teams[1].front.stages.get('攻击', 0), 0)

    def test_yunjuyaolu_core_and_skills(self):
        # 灵气积攒与首次致命伤害进通灵回血至 70%
        g = _make_game('云举瑶鹿', '俄尔普斯')
        g.info(0)[1]['lingqi'] = 200
        g.battle.teams[0].front.hp = 10
        from segments import segment
        segment(g, 0, 150, source=1, power=True, skill_element='石', enemy_skill=True)
        self.assertTrue(g.info(0)[1].get('tongling'))
        self.assertGreaterEqual(g.battle.teams[0].front.hp, g.battle.teams[0].front.maximum * 70 // 100)

        # 2858 极横四海：不免疫控制异常时删同类 4 PP 并回全技 1 PP
        g2 = _make_game('云举瑶鹿', '俄尔普斯')
        g2.pp[0][0][0] = 2
        g2.step('m3', 'm1')
        self.assertEqual(g2.pp[0][0][0], 3)
        self.assertEqual(g2.pp[0][0][0], 3)

        # 2505 风铃光羽：被动抵抗威力追等额固伤
        g3 = _make_game('云举瑶鹿', '钧霆奥德诺', skills0=(2855, 2856, 2857, 2505))
        g3.step('m3', 'm0')
        self.assertGreaterEqual(g3.info(0)[1]['local'].get('fengling', -1), g3.turn)

    def test_huangming_core_and_skills(self):
        # 首发 6 墟之气、场下每回合 +1、限伤耗 2 层
        g = _make_game('煌明火王', '俄尔普斯',
                       team0=[ladder.load('煌明火王'), ladder.load('俄尔普斯')])
        self.assertEqual(g.info(0)[1]['xuzhiqi'], 6)
        g.step('s1', 'm0')
        self.assertEqual(g.memory[0][0]['xuzhiqi'], 1)  # 离场清零后回合末场下+1

        # 2674 无场非火系双损
        g2 = _make_game('煌明火王', '俄尔普斯')
        g2.step('m1', 'm0')
        self.assertGreaterEqual(g2.info(0)[1]['local'].get('yongwei_nonfire_until', -1), g2.turn)

        # 2675 折锐摧矜：恐惧状态下烧伤追 999 固伤
        g3 = _make_game('煌明火王', '俄尔普斯')
        g3.battle.teams[1].front.ticks['恐惧'] = 1
        g3.step('m2', 'wait')
        self.assertEqual(g3.battle.teams[1].front.hp, 0)

        # 2690 煌明天照 & 1102 焚天强袭
        g4 = _make_game('煌明火王', '俄尔普斯', skills0=(2672, 2674, 2690, 1102))
        g4.battle.teams[1].front.change('攻击', 2, force=True)
        g4.battle.teams[1].front.change('命中', 2, force=True)
        g4.step('m3', 'm1')
        self.assertEqual(g4.battle.teams[1].front.stages.get('攻击', 0), 0)
        self.assertEqual(g4.battle.teams[1].front.stages.get('命中', 0), 2)
        g4.step('m2', 'm1')
        self.assertGreaterEqual(g4.info(0)[1]['local'].get('tianzhao_neutral_until', -1), g4.turn)

    def test_arena_three_pets_replay(self):
        cfg = arena.defaults()
        cfg['teams'][0] = [arena.build('青钟翾狐'), arena.build('云举瑶鹿'), arena.build('煌明火王')]
        cfg['teams'][1] = [dict(arena.build(ladder.TEA), awake=False), dict(arena.build(ladder.INK), awake=False)]
        a = arena.Arena(cfg)
        a.step('m0', 'm3')
        a.step('s1', 'm3')
        a.step('s2', 'm3')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])


if __name__ == '__main__':
    unittest.main()
