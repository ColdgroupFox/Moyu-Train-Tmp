"""伊瑟拉（4 魔力值·龙/草系·精灵竖琴）专项单元测试。"""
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


class YseraTests(unittest.TestCase):
    def test_jinse_immune_except_burn_and_cap(self):
        g = _game(['伊瑟拉'], [replace(ladder.load(ladder.PAN), awake=False)])
        for st in ('睡眠', '恐惧', '麻醉', '诅咒'):
            self.assertEqual(g.apply_status(0, st, source=1), '免疫')

        # 锦瑟：免疫除烧伤外异常 5 回合，烧伤不被免疫
        g.step('m0', 'm3')
        self.assertEqual(g.apply_status(0, '冰冻', source=1), '免疫')
        self.assertNotEqual(g.apply_status(0, '烧伤', source=1), '免疫')
        # 150 限伤
        res = segment(g, 0, 300, source=1)
        self.assertLessEqual(res['hp_loss'], 150)

    def test_yaoguang_yinxin_natural_force_and_replay(self):
        # 摇光 & 银心
        g = _game(['伊瑟拉', ladder.INK], [replace(ladder.load(ladder.PAN), awake=False)])
        g.step('m1', 'm3')  # 摇光
        g.step('m2', 'm3')  # 银心

        # 自然之力 (1735)
        g2 = _game(['伊瑟拉', ladder.INK], [replace(ladder.load(ladder.PAN), awake=False)])
        g2.battle.teams[0].members[1].hp = 100
        g2.step('m3', 'm3')
        self.assertGreater(g2.battle.teams[0].members[1].hp, 100)

        # Arena.replay 一致性
        cfg = arena.defaults()
        cfg['seed'] = 43
        cfg['teams'] = [
            [arena.build('伊瑟拉')],
            [dict(arena.build(ladder.PAN), awake=False)],
        ]
        a = arena.Arena(cfg)
        a.step('m0', 'm3')
        a.step('m2', 'm3')
        a2 = arena.Arena.replay(a.record())
        self.assertEqual(a2.observe()['battle'], a.observe()['battle'])

    def test_yaoguang_offensive_and_jinse_type8_clear_and_expire_timing(self):
        from effects import Board, Ground

        # 1. 摇光(2599)视为攻击性技能：降敌一半正面强化 + 闪避后手，不触发全队免暴
        g = _game(['伊瑟拉'], [replace(ladder.load(ladder.PAN), awake=False)])
        g.battle.teams[1].front.stages['魔攻'] = 4
        g.step('m1', 'm0')  # 摇光(10) 先手于 潘多拉 m0(15? 潘多拉 m0 魔能初现先手15，改用 m3 威力技)
        g = _game(['伊瑟拉'], [replace(ladder.load(ladder.PAN), awake=False)])
        g.battle.teams[1].front.stages['魔攻'] = 4
        g.step('m1', 'm3')  # 摇光(10) 先手于 潘多拉 m3
        self.assertEqual(g.battle.teams[1].front.stages.get('魔攻'), 2)
        self.assertIsNone(g.team_no_crit[0])

        # 2. 锦瑟 150 限伤类型 8 清场：可清锁定场地及单侧假天气(非暴晒/阴雨/芬芳)，不清除暴晒
        g2 = _game(['伊瑟拉'], [replace(ladder.load(ladder.PAN), awake=False)])
        g2.step('m0', 'm3')
        g2.board = Board((Ground('锁定', '锁定', 3), Ground('锁定', '锁定', 3)))
        segment(g2, 0, 300, source=1)
        self.assertEqual(g2.board.sides[0].kind, '无')

        g3 = _game(['伊瑟拉'], [replace(ladder.load(ladder.PAN), awake=False)])
        g3.step('m0', 'm3')
        g3.board = Board((Ground('天气', '暴晒', 3), Ground('天气', '暴晒', 3)))
        segment(g3, 0, 300, source=1)
        self.assertEqual(g3.board.sides[0].name, '暴晒')

        # 3. 锦瑟次回合净化与回 PP 在次日伊瑟拉行动节点执行：若次日对手先手触发限伤并挂烧伤，则不回 PP 且净化烧伤
        g4 = _game(['伊瑟拉'], [replace(ladder.load(ladder.PAN), awake=False)])
        g4.step('m0', 'm3')  # 第 1 回合开锦瑟
        g4.pp[0][0][2] = 5   # 银心(槽2)扣掉部分 PP 便于观察
        g4.battle.teams[0].front.ticks['烧伤'] = 0
        g4.battle.teams[1].front.hp = g4.battle.teams[1].front.maximum
        segment(g4, 0, 300, source=1)  # 仍在 jinse_cap 有效期内触发限伤
        g4.step('m2', 'm0')
        self.assertNotIn('烧伤', g4.battle.teams[0].front.ticks)
        self.assertEqual(g4.pp[0][0][2], 5)  # 5 - 1(消耗) + 1(银心自回) + 0(因触发限伤锦瑟不回威力 PP)


if __name__ == '__main__':
    unittest.main()
