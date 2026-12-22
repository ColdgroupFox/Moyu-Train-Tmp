"""第一批 3 费基准宠（厄影潘多拉 / 泷景 / 墨菲斯）全技能与机制修复回归测试。"""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ladder
from segments import segment


def _spec(item, **kw):
    return ladder.load(item, **kw) if isinstance(item, str) else item


def _game(left, right, *, seed=19):
    return ladder.LadderGame([[_spec(x) for x in left], [_spec(x) for x in right]], seed=seed)


class Batch1ThreeCostTests(unittest.TestCase):
    def test_pandora_moneng_passives_yanlun_huanyu_and_yuyun(self):
        # 1. 未觉醒携带 3910 仍触发魔能免负面、相邻免控、厄影替死与受暴击减半
        pan_unawake = replace(ladder.load('厄影潘多拉'), awake=False)
        g = _game([pan_unawake, ladder.INK], [ladder.DRAGON])
        g.memory[0][0]['mana'] = 1
        g.on_round_prepare = getattr(g, 'on_round_prepare', None)
        g.step('m0', 'm0')  # 魔能初现
        self.assertEqual(g.apply_status(0, '睡眠', source=1), '免疫')
        g.memory[0][1]['shadow'] = True
        p = g.battle.teams[0].front
        p.hp = 100
        segment(g, 0, 500, source=1, power=True)
        self.assertEqual(p.hp, p.maximum)  # 厄影替死生效
        self.assertEqual(g.battle.teams[0].members[1].hp, 0)

        # 2. 3911 湮沦暗涌 3 回合：耗相邻40给敌回血并挂60定额减疗，末回合回魔能
        pan_full = ladder.load('厄影潘多拉', skills=(3910, 3911, 3913, 1632))
        g2 = _game([pan_full, ladder.INK], [replace(ladder.load(ladder.DRAGON), awake=False)])
        g2.battle.teams[1].front.hp = g2.battle.teams[1].front.maximum - 50
        g2.step('m1', 'm0')  # 首回合
        self.assertIn('3911', str(list(g2.battle.teams[1].front.modifiers.keys())))
        g2.step('m0', 'm0')  # 第2回合带出
        g2.step('m0', 'm0')  # 第3回合末回合 -> 魔能+1
        self.assertGreaterEqual(g2.memory[0][0].get('mana', 0), 1)

        # 3. 1632 玉殒后手致死反杀 9999
        g3 = _game([pan_full], [ladder.DRAGON])
        g3.first = 0
        g3.step('m3', 'm0')  # 潘多拉先手用玉殒
        g3.memory[0][0]['local']['yuyun_armed'] = g3.turn
        g3.first = 0
        g3.battle.teams[0].front.hp = 10
        res = segment(g3, 0, 100, source=1, power=True)
        self.assertEqual(res.get('yuyun_revenge'), 9999)
        self.assertEqual(g3.battle.teams[1].front.hp, 0)

    def test_longjing_daishan_and_ganming_god_grass_and_reflect_cap(self):
        # 1. 甘茗涤虑(3849) 灵能=3 时视为神草系
        lj = ladder.load('泷景', skills=(3846, 3847, 3848, 3849))
        g = _game([lj], [replace(ladder.load('海芙约忒', talent_id=46), awake=False)])
        g.memory[0][0]['local']['energy'] = 3
        g.step('m3', 'm0')
        ev = [e for e in g.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertEqual(ev['relation_element'], '神草')
        self.assertEqual(ev['relation'], '2')  # 神草打神水 2 倍

        # 2. 黛山拾翠(3847) 无灵能清灵露驱逐失败 -> 删全技2PP（不挂15%增伤）；碧云引风(3848) 驱逐失败 -> 挂 biyun_dmg_up
        g2 = _game([lj], [replace(ladder.load(ladder.DRAGON), awake=False)])
        g2.memory[1][0]['local']['dew'] = 2
        g2.battle.teams[1].expel_guard(True, 3)
        foe_pp_before = g2.pp[1][0][:]
        g2.step('m1', 'm0')
        self.assertFalse(g2.memory[0][0]['local'].get('biyun_dmg_up'))
        self.assertEqual(g2.pp[1][0][1], foe_pp_before[1] - 2)
        g2.pp[1][0][0] = 0
        g2.step('m2', g2.legal(1)[0])
        self.assertTrue(g2.memory[0][0]['local'].get('biyun_dmg_up'))

        # 3. 灵能反伤打海芙约忒吃 200 限伤
        g3 = _game([lj], [ladder.load('海芙约忒', talent_id=46)])
        g3.memory[0][0]['local']['energy'] = 2
        g3.step('m0', 'm3')  # 泷景变化技挂 reflect，海芙先手/后手威力触发灵能反伤
        self.assertLessEqual(g3.memory[1][0].get('nuqi', 0), 200)

    def test_morpheus_sleep_immune_danqing_yanhai_and_feibai(self):
        # 1. 被动免疫睡眠
        g = _game(['墨菲斯', ladder.TEA], [ladder.PAN])
        self.assertEqual(g.apply_status(0, '睡眠', source=1), '免疫')

        # 2. 丹青描风骨(3744) 非致命克制伤前全队回 15%（致死不回），阵亡为写生队友回着色数 PP
        g.step('m1', 'm0')
        g.battle.teams[0].front.hp = 300
        g.battle.teams[0].members[1].hp = 100
        r = segment(g, 0, 200, source=1, power=True, effective=True)
        self.assertEqual(r['pre_events'][0]['amount'], 21)
        self.assertEqual(g.battle.teams[0].members[1].hp, 121)

        g.memory[0][0]['sketch'] = 1
        g.memory[0][0]['colors'] = [0]
        g.pp[0][1][0] = 2
        g.battle.teams[0].front.hp = 10
        g.step('m0', 'm0')  # 阵亡触发 on_ko 回写生队友 PP
        self.assertGreaterEqual(g.pp[0][1][0], 3)

        # 3. 砚海渡云笺(3746) 独立新目标判定（不复用最多 3 只的 colored 导致第 4 只无限刷）
        g2 = _game(['墨菲斯'], [ladder.PAN, ladder.INK, ladder.QUEEN, ladder.DRAGON])
        g2.memory[0][0]['colors'] = [1, 2, 3]
        g2.step('m2', 'm0')
        self.assertIn(0, g2.memory[0][0]['yanhai_targets'])
        hp_before = g2.battle.teams[0].front.hp
        g2.step('m2', 'm0')  # 再打同一目标不应再触发新目标回 25% 血
        self.assertLessEqual(g2.battle.teams[0].front.hp, hp_before + 10)

        # 4. 飞白晕墨痕(3745) 束缚增伤 50% + 属性记录回丹青 2PP 与下招追固伤
        ink_full = ladder.load('墨菲斯', skills=(3748, 3744, 3745, 3746))
        g3 = _game([ink_full, ladder.TEA], [replace(ladder.load(ladder.PAN), awake=False)])
        g3.memory[0][0]['color_types'] = ['萌', '恶魔']
        g3.pp[0][0][1] = 2
        g3.step('m2', 'm3')  # 飞白晕墨痕
        self.assertEqual(g3.pp[0][0][1], 4)  # 丹青 +2 PP
        self.assertTrue(g3.memory[0][0]['local'].get('feibai_power_up'))
        self.assertGreater(g3.memory[0][0]['local'].get('feibai_next_fixed', 0), 0)


if __name__ == '__main__':
    unittest.main()
