"""赑瑞玄龟、赛诺拉斯、艾莉丝贝斯回归测试。"""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import arena
import ladder
from rules28 import ground
from segments import segment


def _spec(item, **kw):
    return ladder.load(item, **kw) if isinstance(item, str) else item


def _game(left, right, *, seed=19):
    return ladder.LadderGame([[_spec(x) for x in left], [_spec(x) for x in right]], seed=seed)


class XuanguiSainolasElisabethTests(unittest.TestCase):
    def test_xuangui_bloodline_qingfu_and_skills(self):
        # 1. 天生免疫冰冻；3807 首次使用赋敌全体 2 层青蚨，先手 +1 至 4 层，攻击 4 层回收至 1 层并蓄盾/全技+2PP(含3807)/置负速
        g = _game(['赑瑞玄龟'], [replace(ladder.load(ladder.TEA), awake=False, speed=1), ladder.INK])
        self.assertEqual(g.apply_status(0, '冰冻', source=1), '免疫')
        g.pp[0][0][0] = 3
        g.step('m0', 'm3')  # 3807 济寿散蚨
        self.assertEqual(g.memory[1][0]['qingfu'], 2)
        self.assertEqual(g.memory[1][1]['qingfu'], 2)
        self.assertEqual(g.fields.weather.active, '陨石')
        # 陨石双方固伤 +30
        self.assertEqual(segment(g, 1, 100, source=0)['output'], 130)

        # 敌先手升青蚨至 4 层后，玄龟用 3809 回收
        g.memory[1][0]['qingfu'] = 4
        g.step('m3', 'm3')
        self.assertEqual(g.memory[1][0]['qingfu'], 1)
        self.assertEqual(g.memory[0][0]['reclaim_count'], 1)
        self.assertEqual(g.battle.teams[0].front.stages.get('速度'), -1)
        self.assertGreaterEqual(g.pp[0][0][0], 4)  # 3807 也回复了 2 PP

        # 2. 血脉(2) 变化回合无视敌正面双攻强化
        g2 = _game(['赑瑞玄龟'], [replace(ladder.load(ladder.INK), awake=False)])
        g2.battle.teams[1].front.stages['攻击'] = 6
        g2.step('m0', 'm0')  # 玄龟用变化技
        self.assertEqual(g2.memory[0][0]['local'].get('yucai_status_turn'), g2.turn)

        # 3. 3806 阴阳众莫：敌青蚨 >=2 必中
        xg_all = ladder.load('赑瑞玄龟', skills=(3807, 3808, 3805, 3806))
        g3 = _game([xg_all], [replace(ladder.load(ladder.INK), awake=False, dodge=9999)])
        g3.memory[1][0]['qingfu'] = 2
        g3.step('m3', 'm0')
        ev = [e for e in g3.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertTrue(ev['check']['hit'])

    def test_sainolas_bloodline_rewind_and_skills(self):
        # 1. 天生免疫冰冻/束缚；非首发登场第 3 回合+1 攻防魔防，第 4 回合回溯（+1 湮影、全技+1PP、复原精力强化、波及150）
        g = _game([ladder.PAN, '赛诺拉斯'], [replace(ladder.load(ladder.TEA), awake=False), ladder.INK])
        g.step('m0', 'm3')
        g.step('s1', 'm3')  # 第 2 回合非首发登场
        self.assertEqual(g.apply_status(0, '冰冻', source=1), '免疫')
        self.assertEqual(g.apply_status(0, '束缚', source=1), '免疫')
        g.step('m0', 'm3')  # 登场后第 1 回合
        g.step('m0', 'm3')  # 登场后第 2 回合
        g.step('m0', 'm3')  # 登场后第 3 回合 -> +1 攻防魔防
        self.assertGreaterEqual(g.battle.teams[0].front.stages.get('攻击', 0), 1)
        g.pp[0][1][1] = 5
        bench_before = g.battle.teams[1].members[1].hp
        g.step('m0', 'm3')  # 登场后第 4 回合 -> 回溯
        self.assertEqual(g.memory[0][1]['yanying'], 1)
        self.assertEqual(g.memory[0][1]['rewind_left'], 2)
        self.assertLess(g.battle.teams[1].members[1].hp, bench_before)

        # 2. 3678 啸月呼星：无场地锁定 6 回合，受暴伤 -50%
        g2 = _game(['赛诺拉斯'], [replace(ladder.load(ladder.INK), awake=False)])
        g2.step('m0', 'm0')
        self.assertEqual(g2.board.sides[0].kind, '锁定')

    def test_elisabeth_time_rewind_and_skills_and_replay(self):
        # 1. 回溯次数未耗尽免控；非首发登场第 4 回合置负闪避，第 5 回合攻击技触发时光回溯
        g = _game([ladder.PAN, '艾莉丝贝斯'], [replace(ladder.load(ladder.TEA), awake=False)])
        g.step('m0', 'm3')
        g.step('s1', 'm3')  # 第 2 回合非首发登场
        self.assertEqual(g.apply_status(0, '睡眠', source=1), '免疫')
        g.step('m0', 'm3')  # +1
        g.step('m0', 'm3')  # +2
        g.step('m0', 'm3')  # +3
        g.step('m0', 'm3')  # +4 -> 闪避置为 -3
        self.assertEqual(g.battle.teams[0].front.stages.get('闪避'), -3)
        g.battle.teams[1].front.stages['攻击'] = 2
        g.step('m2', 'm3')  # +5 攻击技(羲轮悬斡) -> 触发时光回溯
        self.assertEqual(g.memory[0][1]['rewind_left'], 2)
        self.assertEqual(g.memory[0][1]['xielv'], 3)
        self.assertTrue(g.memory[1][0].get('time_rewound'))
        self.assertEqual(g.battle.teams[1].front.stages.get('攻击', 0), 0)

        # 被回溯后易伤 +25% 且正面强化减半
        self.assertEqual(segment(g, 1, 100, source=0)['output'], 125)
        g.battle.teams[1].front.change('攻击', 1)
        self.assertEqual(g.battle.teams[1].front.stages.get('攻击', 0), 0)

        # 2. Arena.replay() 确定性一致
        cfg = arena.defaults()
        cfg['teams'][0] = [arena.build(ladder.PAN), arena.build('艾莉丝贝斯')]
        cfg['teams'][1] = [dict(arena.build(ladder.TEA), awake=False)]
        a = arena.Arena(cfg)
        a.step('s1', 'm3')
        a.step('m0', 'm3')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_audit_regressions_xuangui_sainolas_elisabeth(self):
        # 1. 赑瑞玄龟：3808 后手无天气时不召陨石也不挂 jiegui_next_fixed；有非陨石天气时才召
        g = _game(['赑瑞玄龟'], [replace(ladder.load(ladder.DRAGON), awake=False, speed=500), ladder.PAN])
        g.step('m1', 's1')  # 3808 结桂伫芳后手，无天气
        self.assertEqual(g.fields.weather.active, '')
        self.assertFalse(g.memory[0][0]['local'].get('jiegui_next_fixed'))

        # 2. 赛诺拉斯：3681 首回合不自消费 mingxing_ignore_def
        g2 = _game(['赛诺拉斯'], [replace(ladder.load(ladder.TEA), awake=False)])
        g2.battle.teams[1].front.stages['防御'] = 4
        g2.step('m2', 'm3')  # 3681 暝行掠辰首回合
        self.assertTrue(g2.memory[0][0]['local'].get('mingxing_ignore_def'))

        # 3. 艾莉丝贝斯：3673 后手选威力技时先手敌固伤 -45%；3675 召唤缩短对环境同样生效
        g3 = _game(['艾莉丝贝斯'], [replace(ladder.load(ladder.TEA), awake=False, speed=500)])
        g3.step('m0', 'm3')  # 3673 振晷缓时
        g3.step('m2', 'm3')  # 后手选威力技 3675 羲轮悬斡
        self.assertEqual(segment(g3, 0, 100, source=1)['output'], 55)
        g3.board = g3.board.cast(ground('曙光', 6))
        g3.step('m2', 'm3')  # rounds>=6 -> 挂召唤缩短 '全部'
        mods = [row for row in g3.battle.teams[1].front.modifiers.values() if row[0] == '召唤缩短']
        self.assertTrue(any(row[1] == '全部' for row in mods))

    def test_elisabeth_kefa_first_pp_del_and_rewind_ge5(self):
        # 1. 对无强化塞勒姆首用刻法调熵(3677)：先置魔攻+1，再删敌全体技能 1 PP
        salem = replace(ladder.load('塞勒姆', skills=(3814, 3812, 3813, 3810), talent_id=118), awake=True)
        g = _game(['艾莉丝贝斯'], [salem])
        pp_before = list(g.pp[1][0])
        g.step('m3', 'm3')
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻'), 1)
        self.assertEqual(g.pp[1][0], [max(0, p - 1) for p in pp_before[:-1]] + [max(0, pp_before[-1] - 2)])

        # 2. 非首发登场第 5 回合用自指技(m1 千露绘影)不触发回溯，第 6 回合(elapsed>=5)用刻法调熵仍可触发
        g2 = _game([ladder.PAN, '艾莉丝贝斯'], [replace(ladder.load('塞勒姆', skills=(3814, 3812, 3813, 3810), talent_id=118), awake=True)])
        g2.step('s1', 'm3')  # 回合1 换入
        for _ in range(3):
            g2.step('m0', 'm3')  # +1, +2, +3
        g2.step('m1', 'm3')  # +4(第5回合) 自指技不触发回溯
        self.assertEqual(g2.memory[0][1]['rewind_left'], 3)
        g2.step('m3', 'm3')  # +5(第6回合 elapsed>=5) 刻法调熵触发回溯
        self.assertEqual(g2.memory[0][1]['rewind_left'], 2)
        self.assertEqual(g2.memory[0][1]['xielv'], 3)
        self.assertTrue(g2.memory[1][0].get('time_rewound'))
