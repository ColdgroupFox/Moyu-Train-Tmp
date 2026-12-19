"""第二批 3 费基准宠（御械女帝 / 圣裁战龙王 / 噬元械龙 + 1586 龙鳞战甲）回归测试。"""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ladder
from rules28 import ground
from segments import segment


def _spec(item, **kw):
    return ladder.load(item, **kw) if isinstance(item, str) else item


def _game(left, right, *, seed=19):
    return ladder.LadderGame([[_spec(x) for x in left], [_spec(x) for x in right]], seed=seed)


class Batch2ThreeCostTests(unittest.TestCase):
    def test_empress_innate_god_filter_step_up_invade_and_sid_restore(self):
        # 1. 未觉醒免疫恐惧/束缚/诅咒
        emp_unawake = replace(ladder.load('御械女帝'), awake=False)
        g = _game([emp_unawake], [ladder.DRAGON])
        for st in ('恐惧', '束缚', '诅咒'):
            self.assertEqual(g.apply_status(0, st, source=1), '免疫')

        # 2. 血脉记录过滤神系；非必克时能源倾泻按已记录属性克制进阶 +1，克制后回程序入侵 1 PP
        g2 = _game([ladder.QUEEN, '海芙约忒', '巴哈姆特'], [ladder.INK])
        g2.battle.teams[0].members[1].hp = 9999
        g2.step('s1', 'm0')
        if 's0' in g2.legal(0):
            g2.step('s0', g2.legal(1)[0])
            self.assertEqual(g2.memory[0][0]['recorded'], [])

        emp_invade = ladder.load('御械女帝', skills=(3146, 3148, 3149, 3150))
        g3 = _game([emp_invade, '翡翠皇后'], [replace(ladder.load(ladder.INK), awake=False)])
        g3.memory[0][0]['recorded'] = ['虫']
        g3.pp[0][0][2] = 10
        g3.step('m1', 'm3')
        ev = [e for e in g3.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertEqual(ev['relation'], '2')
        self.assertEqual(g3.pp[0][0][2], 11)

        # 3. 3149 程序入侵：首回合删最近 3 PP、3 回合降主动固伤 30%、下招威力视作机械系、末回合必中回 PP 加火力
        g4 = _game([emp_invade], [replace(ladder.load(ladder.TEA), awake=False)])
        g4.battle.teams[1].front.stages['攻击'] = 2
        g4.step('m2', 'm0')
        self.assertLessEqual(g4.pp[1][0][0], 3)
        self.assertEqual(g4.battle.teams[1].front.stages.get('攻击', 0), 0)
        self.assertGreater(g4.battle.teams[0].front.shield, 0)
        self.assertEqual(segment(g4, 0, 150, source=1, enemy_skill=True)['output'], 105)
        self.assertEqual(segment(g4, 0, 150, source=1, enemy_skill=False)['output'], 150)
        g4.step('m0', 'm2')  # 对手下一次主动威力技(碧云引风)视作机械系，同时末回合程序入侵(必中)触发
        ev_tea = [e for e in g4.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 1][0]['detail']
        self.assertEqual(ev_tea['relation_element'], '机械')
        self.assertGreaterEqual(g4.memory[0][0]['fire'], 1)

        # 4. 3147 仅免后手敌方固伤，不免环境固伤；按 sid 回 3148/3150（不回 3149）与 3150 按 sid 回非 0 槽位 3146
        emp_reordered = ladder.load('御械女帝', skills=(3147, 3149, 3150, 3146))
        g5 = _game([emp_reordered], [replace(ladder.load(ladder.TEA), awake=False, speed=1)])
        g5.memory[0][0]['fire'] = 3
        g5.pp[0][0][1] = 5
        g5.pp[0][0][2] = 5
        g5.pp[0][0][3] = 3
        g5.step('m0', 'm3')  # 3147 火力 3->4，仅回 3150 不回 3149
        self.assertEqual(g5.pp[0][0][1], 5)
        self.assertEqual(g5.pp[0][0][2], 7)
        g5.first = 0
        self.assertEqual(segment(g5, 0, 120, source=1, enemy_skill=True)['output'], 0)
        self.assertGreater(segment(g5, 0, 120, source=None)['output'], 0)
        g5.step('m2', 'm0')  # 3150 火力>=4 按 sid 回非 0 槽位的 3146
        self.assertEqual(g5.pp[0][0][3], 4)

    def test_dragon_king_shengnu_xianzhu_tajang_and_dragon_armor(self):
        # 1. 未觉醒无血脉 -40 减伤
        dk_unawake = replace(ladder.load('圣裁战龙王'), awake=False)
        g = _game([dk_unawake], [ladder.INK])
        self.assertEqual(segment(g, 0, 100, source=1)['output'], 100)

        # 2. 2939 唤魂龙谕：3 龙必先（但低于梦境）
        dk_full = ladder.load('圣裁战龙王', skills=(2939, 2940, 2941, 1586))
        g2 = _game([dk_full, '巴哈姆特', '戮影龙皇'], [replace(ladder.load(ladder.TEA), speed=999)])
        g2.step('m0', 'm0')
        self.assertEqual(g2.first, 0)
        g2.board = g2.board.cast(ground('梦境', 3))
        g2.step('m0', 'm0')
        self.assertEqual(g2.first, 1)

        # 3. 2940 圣怒逆鳞：首回合只净异常、龙阵下后手异常仅删变化技 PP 不扣龙魂、后续 >=2 异常 999 否则固伤+60% 波及
        g3 = _game([dk_full], [replace(ladder.load(ladder.TEA), awake=False, speed=1), ladder.INK])
        g3.battle.teams[0].front.ticks['中毒'] = 1
        g3.battle.teams[0].front.stages['防御'] = -2
        g3.memory[0][0]['local']['souls'] = 2
        g3.board = g3.board.cast(ground('龙阵', 3), 1)
        g3.step('m1', 'm3')
        self.assertNotIn('中毒', g3.battle.teams[0].front.ticks)
        self.assertEqual(g3.battle.teams[0].front.stages.get('防御'), -2)
        souls_before = g3.memory[0][0]['local']['souls']
        pp_status_before, pp_power_before = g3.pp[1][0][0], g3.pp[1][0][2]
        self.assertEqual(g3.apply_status(0, '睡眠', source=1), '免疫')
        self.assertEqual(g3.memory[0][0]['local']['souls'], souls_before)
        self.assertEqual(g3.pp[1][0][0], pp_status_before - 1)
        self.assertEqual(g3.pp[1][0][2], pp_power_before)
        # 后续回合（follow=True）：不足 2 异常 -> 固伤 + 60% 波及
        g3.battle.teams[1].front.hp = g3.battle.teams[1].front.maximum
        bench_hp_before = g3.battle.teams[1].members[1].hp
        g3.step('m0', g3.legal(1)[0])
        self.assertLess(g3.battle.teams[1].members[1].hp, bench_hp_before)
        # 后续回合 >=2 异常 -> 999
        g3.battle.teams[1].front.ticks.update({'中毒': 1, '烧伤': 1})
        g3.step('m0', g3.legal(1)[0])
        self.assertLess(g3.battle.teams[1].front.hp, g3.battle.teams[1].front.maximum)

        # 4. 2941 衔烛移星：非克制强制重置锁强化、抵抗挂 50% 减疗 3 回合
        g4 = _game([dk_full], [replace(ladder.load(ladder.QUEEN), awake=False)])
        g4.battle.teams[1].front.locked = True
        g4.battle.teams[1].front.stages['攻击'] = 2
        g4.step('m2', 'm0')
        self.assertEqual(g4.battle.teams[1].front.stages.get('攻击', 0), 0)
        self.assertTrue(any(v[0] == '减疗' and v[2] == 50 for v in g4.battle.teams[1].front.modifiers.values()))

        # 5. 2942 踏绛龙行：按 sid 回 2939/2941、强制重置自身锁强化、精力>50% 自扣血走 segment 受血脉 -40
        dk_t = ladder.load('圣裁战龙王', skills=(2942, 2939, 2941, 1540))
        g5 = _game([dk_t], [replace(ladder.load(ladder.INK), awake=False)])
        g5.pp[0][0][1] = 2
        g5.pp[0][0][2] = 2
        g5.battle.teams[0].front.locked = True
        g5.battle.teams[0].front.stages['防御'] = -2
        g5.step('m0', 'm0')
        self.assertEqual(g5.pp[0][0][1], 3)
        self.assertEqual(g5.pp[0][0][2], 3)
        self.assertEqual(g5.battle.teams[0].front.stages.get('防御', 0), 0)

        # 6. 1586 龙鳞战甲：4 回合免控不扣龙魂 + 100% 威力反伤延迟圣湮伊莱娜 60 回血
        g6 = _game([dk_full], [ladder.load('圣湮伊莱娜')])
        g6.memory[0][0]['local']['souls'] = 2
        g6.step('m3', 'm2')
        souls_after = g6.memory[0][0]['local']['souls']
        self.assertEqual(g6.apply_status(0, '睡眠', source=1), '免疫')
        self.assertEqual(g6.memory[0][0]['local']['souls'], souls_after)
        self.assertTrue(any(e.get('event') == '龙鳞反伤' for e in g6.history[-1]['events'] if isinstance(e, dict)) or any(
            ev.get('event') == '龙鳞反伤' for e in g6.history[-1]['events'] if e.get('event') == '效果' for ev in e['detail'].get('events', [])
        ))

    def test_mech_dragon_black_flame_and_bloodline(self):
        # 1. 携带变化技（1571）取消被动免控、奇数上场加速、1571 净异常倒负面 2 回合免控、第 2 回合未破盾删 5 PP、依次按威力技回血
        mech_bf = ladder.load('噬元械龙', skills=(2638, 2639, 2640, 1571))
        g = _game([mech_bf], [ladder.PAN])
        self.assertEqual(g.battle.teams[0].front.stages.get('速度'), 1)
        self.assertNotEqual(g.apply_status(0, '烧伤', source=1), '免疫')
        g.battle.teams[0].front.stages['攻击'] = -2
        g.battle.teams[0].front.hp = 100
        g.step('m3', 'm0')  # 第 1 回合黑炎铁壁（依次回第 1 个威力技 2638 的 80 点）
        self.assertNotIn('烧伤', g.battle.teams[0].front.ticks)
        self.assertGreaterEqual(g.battle.teams[0].front.stages.get('攻击'), 2)
        self.assertEqual(g.apply_status(0, '睡眠', source=1), '免疫')
        g.step('m3', 'm0')  # 第 2 回合潘多拉自指 m0 未破盾 -> 删 5 PP，且第 2 次 1571 回 90 点
        self.assertEqual(g.pp[1][0][0], 0)

        # 2. 携 1571 偶数回合上场加命中、先手不获 immune_down；2638 首回合扣 100*变化数；2639 致盲变化技与末回合强置锁强化
        g2 = _game([ladder.INK, mech_bf], [replace(ladder.load(ladder.TEA), awake=False)])
        g2.step('m0', 'm0')
        g2.step('s1', 'm0')  # 第 2 回合（偶数）上场
        self.assertEqual(g2.battle.teams[0].front.stages.get('命中'), 1)
        g2.battle.teams[0].front.hp = 100
        g2.step('m0', 'm0')  # 2638 首回合回血 200 - 100 = 100
        g2.battle.teams[0].front.locked = True
        g2.battle.teams[0].front.stages['防御'] = -2
        g2.step('m1', 'm0')  # 2639 首回合挂 blind_self_slots
        self.assertIn('0', g2.memory[1][0].get('blind_self_slots', {}))
        g2.step('m0', 'm0')  # 2639 末回合强制重置自身锁定强化
        self.assertEqual(g2.battle.teams[0].front.stages.get('防御', 0), 0)
