"""戮影龙皇（4 魔力值·龙/武系·戮影猎手）专项单元测试。"""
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


def _game(left, right, *, seed=37):
    return ladder.LadderGame([[_spec(x) for x in left], [_spec(x) for x in right]], seed=seed)


class ShadowDragonTests(unittest.TestCase):
    def test_bloodline_tear_certain_and_power_scale(self):
        # 1. 杀戮律动(miss 仍全生效)赋撕裂印记、新目标回 30% 血、非龙系 4 回合双损
        g = _game(['戮影龙皇'], [replace(ladder.load(ladder.PAN), awake=False), ladder.INK])
        g.battle.teams[0].front.hp = 200
        g.memory[0][0]['blind'] = {'1': 1}
        g.step('m1', 'm3')  # 杀戮律动 miss
        self.assertIn(0, g.memory[0][0]['tear_targets'])
        self.assertTrue(g.immune(0, '迷惑'))
        self.assertGreater(g.battle.teams[0].front.hp, 200)

        # 2. 攻击撕裂目标物攻视为 1 级并回 25 血；敌血 <= 50% 必中
        g.battle.teams[0].front.stages['攻击'] = -3
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum // 2
        g.step('m2', 'm3')  # 迅影狩猎
        ev = [e for e in g.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertEqual(ev['calculation']['stages']['attack'], 1)
        self.assertTrue(ev['check']['hit'])

    def test_huaxian_xunying_wuzhen_and_replay(self):
        # 1. 化险为夷：25% 减伤后龙系回 100% / 非龙系回 70% 减免额
        g = _game(['戮影龙皇', ladder.INK], [replace(ladder.load(ladder.PAN), awake=False)])
        g.step('m0', 'm3')
        g.battle.teams[0].front.hp = 200
        g.battle.teams[0].members[1].hp = 200
        r = segment(g, 0, 200, source=1, power=True)
        self.assertEqual(r['hp_loss'], 150)  # 减免 50
        self.assertEqual(g.battle.teams[0].members[1].hp, 235)  # 非龙系回 50*70% = 35

        # 2. 迅影狩猎：上回合变化技 -> 致盲对手全部变化技(含自身防控) 2 次
        g2 = _game(['戮影龙皇'], [replace(ladder.load(ladder.PAN), awake=False)])
        g2.memory[1][0]['local']['immune'] = 99
        g2.memory[1][0]['local']['durations'] = {'immune': [0, 99, 1]}
        g2.step('m0', 'm3')  # 上回合化险为夷(变化)
        g2.battle.teams[1].front.hp = g2.battle.teams[1].front.maximum
        g2.step('m2', 'm3')  # 迅影狩猎 -> 致盲对手 m0(魔能初现, self_target) 2 次
        g2.battle.teams[1].front.hp = g2.battle.teams[1].front.maximum
        g2.step('m0', 'm0')  # 自身目标不触发致盲拦截
        foe_ev = [e for e in g2.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 1][0]['detail']
        self.assertTrue(foe_ev['check']['hit'])
        self.assertFalse(foe_ev['check']['display_miss'])

        # 3. 武震寰宇(2965)：上回合高先手(15 > 10)额外发动，且额外回合非必中
        g3 = _game(['戮影龙皇'], [replace(ladder.load(ladder.PAN), awake=False)])
        g3.step('m0', 'm3')  # 先手 15
        g3.step('m3', 'm3')  # 武震寰宇(10)，差值 5 -> ceil(2.5)=3 -> 上限 2 次额外回合
        self.assertEqual(g3.memory[0][0]['local'].get('follow'), [3, 3])

        # 4. Arena.replay 一致性
        cfg = arena.defaults()
        cfg['seed'] = 43
        cfg['teams'] = [
            [arena.build('戮影龙皇')],
            [dict(arena.build(ladder.PAN), awake=False)],
        ]
        a = arena.Arena(cfg)
        a.step('m0', 'm3')
        a.step('m3', 'm3')
        a2 = arena.Arena.replay(a.record())
        self.assertEqual(a2.observe()['battle'], a.observe()['battle'])

    def test_bloodline_follow_cast_and_wuzhen_actual_priority(self):
        # 1. 戮影猎手对带出威力技同样生效（物攻视 1 级、增伤、命中回 25 血），但半血必中仍限主动
        g = _game(['戮影龙皇'], [replace(ladder.load(ladder.PAN), awake=False)])
        g.memory[0][0]['tear_targets'] = [0]
        g.battle.teams[0].front.stages['攻击'] = -3
        g.battle.teams[0].front.hp = 200
        g.step('m0', 'm3')  # 上回合先手 15
        g.step('m3', 'm3')  # 武震寰宇带出 2 回合
        g.battle.teams[0].front.hp = 200
        g.step('m0', 'm3')  # 下回合带出武震寰宇威力段
        ev = [e for e in g.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0 and e.get('slot') == 4][0]['detail']
        self.assertEqual(ev['calculation']['stages']['attack'], 1)
        self.assertGreater(g.battle.teams[0].front.hp, 200)

        # 2. 武震寰宇按实际先手值比较：上回合被束缚（先手 15 -> 8 < 10）不触发额外回合，改为删 PP + 固伤吸血
        g2 = _game(['戮影龙皇'], [replace(ladder.load(ladder.PAN), awake=False)])
        g2.battle.teams[0].front.ticks['束缚'] = 0
        g2.step('m0', 'm3')  # 束缚下实际先手 8
        g2.battle.teams[0].front.ticks.clear()
        g2.step('m3', 'm3')  # 本回合先手 10 > 上回合实际先手 8 -> 不进 follow
        self.assertFalse(g2.memory[0][0]['local'].get('follow'))


if __name__ == '__main__':
    unittest.main()
