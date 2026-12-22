"""Batch 82 回归单测：on_round_prepare 阶段治疗反转致死结算收口。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import arena
import ladder
from phases import sustain


class Batch82PrepareKoTests(unittest.TestCase):
    def _setup_guimei_vs_reversed_foe(self, foe_count=2):
        guimei = ladder.load('鬼魅雪影')
        foes = [ladder.load('斗战胜佛')]
        if foe_count >= 2:
            foes.append(ladder.load('赤翼牦牛'))
        return [guimei], foes

    def test_guimei_prepare_heal_kills_reversed_foe_auto_replace(self):
        t0, t1 = self._setup_guimei_vs_reversed_foe(foe_count=2)
        g = ladder.LadderGame([t0, t1], seed=42)
        # 鬼魅雪影开启雪与冰心持续态，敌方残血 <=50% 且带治疗反转
        sustain(g.memory[0][0]['local'], 'xueyu', 5, 0, 0)
        g.memory[0][0]['local']['xueyu_start_turn'] = 0
        sustain(g.memory[1][0]['local'], 'reverse', 3, 0, 0)
        g.battle.teams[1].front.hp = 50

        g.step('m0', 'm0')
        # 敌方首宠应在准备阶段被反疗扣至 0 并自动补位 1 号位
        self.assertEqual(g.battle.teams[1].members[0].hp, 0)
        self.assertEqual(g.battle.teams[1].active, 1)
        self.assertGreater(g.battle.teams[1].front.hp, 0)
        self.assertIsNone(g.outcome)
        self.assertEqual(g.turn, 1)
        evs = g.history[-1]['events']
        self.assertTrue(any(e.get('event') == '准备阶段阵亡' for e in evs))
        self.assertTrue(any(e.get('event') == '自动补位' for e in evs))

        # 下一回合应能继续正常推进，无任何异常
        g.step('m0', 'm0')
        self.assertEqual(g.turn, 2)

    def test_guimei_prepare_heal_kills_reversed_foe_manual_replace(self):
        cfg = dict(
            teams=[
                [arena.build('鬼魅雪影')],
                [arena.build('斗战胜佛'), arena.build('赤翼牦牛')],
            ],
            seed=42,
            limit=50,
        )
        a = arena.Arena(cfg)
        sustain(a.game.memory[0][0]['local'], 'xueyu', 5, 0, 0)
        a.game.memory[0][0]['local']['xueyu_start_turn'] = 0
        sustain(a.game.memory[1][0]['local'], 'reverse', 3, 0, 0)
        a.game.battle.teams[1].front.hp = 50

        a.step('m0', 'm0')
        self.assertEqual(a.game.battle.teams[1].front.hp, 0)
        self.assertEqual(a.pending(), [1])
        self.assertIsNone(a.game.outcome)

        # 手选补位 1 号位后继续正常对战
        a.step('wait', 's1')
        self.assertEqual(a.game.battle.teams[1].active, 1)
        self.assertEqual(a.pending(), [])
        a.step('m0', 'm0')
        self.assertEqual(a.game.turn, 2)

    def test_self_prepare_heal_kills_reversed_self(self):
        # 1) 单宠判负
        g_solo = ladder.LadderGame([[ladder.load('魅影幽兰')], [ladder.load('赤翼牦牛')]], seed=7)
        sustain(g_solo.memory[0][0]['local'], 'ningshuang', 5, 0, 0)
        sustain(g_solo.memory[0][0]['local'], 'reverse', 3, 0, 0)
        g_solo.battle.teams[0].front.hp = 50
        g_solo.step('m0', 'm0')
        self.assertEqual(g_solo.battle.teams[0].front.hp, 0)
        self.assertEqual(g_solo.outcome, 1)

        # 2) 多宠辉月土王自动补位
        g_multi = ladder.LadderGame(
            [[ladder.load('辉月土王'), ladder.load('雾影灵仙')], [ladder.load('赤翼牦牛')]],
            seed=9,
        )
        g_multi.memory[0][0]['local']['didong_regen_left'] = 2
        sustain(g_multi.memory[0][0]['local'], 'reverse', 3, 0, 0)
        g_multi.battle.teams[0].front.hp = 10
        g_multi.step('m0', 'm0')
        self.assertEqual(g_multi.battle.teams[0].members[0].hp, 0)
        self.assertEqual(g_multi.battle.teams[0].active, 1)
        self.assertIsNone(g_multi.outcome)

        # 3) ManualGame 手选补位
        a = arena.Arena(dict(
            teams=[
                [arena.build('魅影幽兰'), arena.build('雾影灵仙')],
                [arena.build('赤翼牦牛')],
            ],
            seed=11,
            limit=50,
        ))
        sustain(a.game.memory[0][0]['local'], 'ningshuang', 5, 0, 0)
        sustain(a.game.memory[0][0]['local'], 'reverse', 3, 0, 0)
        a.game.battle.teams[0].front.hp = 50
        a.step('m0', 'm0')
        self.assertEqual(a.pending(), [0])
        a.step('s1', 'wait')
        self.assertEqual(a.game.battle.teams[0].active, 1)
        self.assertIsNone(a.game.outcome)

    def test_step_fast_prepare_ko_matches_step(self):
        t0a, t1a = self._setup_guimei_vs_reversed_foe(foe_count=2)
        t0b, t1b = self._setup_guimei_vs_reversed_foe(foe_count=2)
        g1 = ladder.LadderGame([t0a, t1a], seed=123)
        g2 = ladder.LadderGame([t0b, t1b], seed=123)
        for g in (g1, g2):
            sustain(g.memory[0][0]['local'], 'xueyu', 5, 0, 0)
            g.memory[0][0]['local']['xueyu_start_turn'] = 0
            sustain(g.memory[1][0]['local'], 'reverse', 3, 0, 0)
            g.battle.teams[1].front.hp = 50

        g1.step('m0', 'm0')
        g2.step_fast('m0', 'm0')
        self.assertEqual(g1.turn, g2.turn)
        self.assertEqual(g1.outcome, g2.outcome)
        self.assertEqual(g1.battle.teams[1].active, g2.battle.teams[1].active)
        self.assertEqual(
            [m.hp for m in g1.battle.teams[1].members],
            [m.hp for m in g2.battle.teams[1].members],
        )


if __name__ == '__main__':
    unittest.main()
