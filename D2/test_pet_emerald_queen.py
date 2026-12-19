"""翡翠皇后（4 魔力值·土/草系·引离战术 / 坚硬皮肤）专项单元测试。"""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import arena
import ladder
from segments import segment


def _spec(item, **kw):
    return ladder.load(item, **kw) if isinstance(item, str) else item


def _game(left, right, *, seed=31):
    return ladder.LadderGame([[_spec(x) for x in left], [_spec(x) for x in right]], seed=seed)


class EmeraldQueenTests(unittest.TestCase):
    def test_innate_immunities_and_hard_skin(self):
        q = replace(ladder.load('翡翠皇后', talent_id=52), awake=False)
        g = _game([q], [ladder.PAN])
        for st in ('睡眠', '冰冻', '恐惧', '麻醉', '迷惑', '混乱', '束缚'):
            self.assertEqual(g.apply_status(0, st, source=1), '免疫')
        # 未觉醒不触发坚硬皮肤 50% 固伤减免
        self.assertEqual(segment(g, 0, 100, source=1)['hp_loss'], 100)

        q_awake = ladder.load('翡翠皇后', talent_id=52)
        g2 = _game([q_awake], [ladder.PAN])
        self.assertEqual(segment(g2, 0, 100, source=1)['hp_loss'], 50)

    def test_yinli_tactics_active_switch_and_ko_expel_shield(self):
        # 引离战术(81)：主动换下驱逐对手并给下只上场队友 100 护盾
        g = _game([ladder.load('翡翠皇后', talent_id=81), ladder.INK], [replace(ladder.load(ladder.PAN), awake=False), ladder.DRAGON])
        g.step('s1', 'm3')
        self.assertEqual(g.memory[0][0]['yinli_expel_count'], 1)
        self.assertEqual(g.battle.teams[0].front.shield, 100)
        self.assertEqual(g.battle.teams[1].active, 1)

    def test_juqi_qibu_yuzhu_taishan_xiangqi_and_replay(self):
        # 1. 举棋若定：6 回合免负面、沃土、蓄伤末回合 35% 固伤反击
        g = _game(['翡翠皇后'], [replace(ladder.load(ladder.PAN), awake=False)])
        g.step('m0', 'm3')  # 举棋若定
        self.assertEqual(g.fields.environment.active, '沃土')
        self.assertIn('negative', g.memory[0][0]['local'].get('durations', {}))
        before_taken = g.memory[0][0]['local'].get('juqi_taken', 0)
        r = segment(g, 0, 100, source=1)
        self.assertEqual(g.memory[0][0]['local']['juqi_taken'] - before_taken, r['hp_loss'])

        # 2. 玉烛调和：未净化打 100 固伤并回队友 100 血；触发净化则全队回 80*项数
        g2 = _game(['翡翠皇后', ladder.INK], [replace(ladder.load(ladder.PAN), awake=False)])
        g2.battle.teams[0].members[1].hp = 100
        g2.step('m2', 'm3')
        self.assertEqual(g2.battle.teams[0].members[1].hp, 200)

        # 3. 泰山压顶(1768)：沃土下追加 30% 固伤并回等额血；非沃土则波及
        g3 = _game(['翡翠皇后'], [replace(ladder.load(ladder.PAN), awake=False), ladder.INK])
        g3.step('m3', 'm3')
        foe_bench_max = g3.battle.teams[1].members[1].maximum
        self.assertLess(g3.battle.teams[1].members[1].hp, foe_bench_max)

        # 4. Arena.replay 一致性
        cfg = arena.defaults()
        cfg['seed'] = 41
        cfg['teams'] = [
            [arena.build('翡翠皇后')],
            [dict(arena.build(ladder.PAN), awake=False), arena.build(ladder.INK)],
        ]
        a = arena.Arena(cfg)
        a.step('m0', 'm3')
        a.step('m1', 'm3')
        a2 = arena.Arena.replay(a.record())
        self.assertEqual(a2.observe()['battle'], a.observe()['battle'])


if __name__ == '__main__':
    unittest.main()
