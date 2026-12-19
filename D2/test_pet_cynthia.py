"""弥迹辛西娅（4 魔力值·神草系·生息 / 采撷）专项单元测试。"""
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


def _game(left, right, *, seed=17):
    return ladder.LadderGame([[_spec(x) for x in left], [_spec(x) for x in right]], seed=seed)


class CynthiaTests(unittest.TestCase):
    def test_innate_immunities_buds_nourish_pluck_and_unawake(self):
        cyn_unawake = replace(ladder.load('弥迹辛西娅', talent_id=99), awake=False)
        g0 = _game([cyn_unawake], [ladder.PAN])
        self.assertEqual(g0.apply_status(0, '睡眠', source=1), '免疫')
        self.assertEqual(g0.apply_status(0, '恐惧', source=1), '免疫')
        self.assertFalse(g0.memory[0][0].get('buds_inited'))

        # 觉醒首登赋予敌方全体花蕾；星临苏物(也属攻击性技能)滋养场下存活队友花蕾并回 20 血
        g = _game(['弥迹辛西娅'], [replace(ladder.load(ladder.PAN), awake=False), ladder.INK])
        self.assertEqual(g.memory[0][0]['foe_buds'], {'0': {'nourished': 0, 'plucked': False}, '1': {'nourished': 0, 'plucked': False}})
        g.battle.teams[1].members[1].hp = 200
        g.step('m1', 'm3')  # 星临苏物
        self.assertEqual(g.memory[0][0]['foe_buds']['1']['nourished'], 1)
        self.assertEqual(g.battle.teams[1].members[1].hp, 220)

        # 场上对手滋养满 3 次 -> 主动威力技采撷，全技 +1 PP
        g.memory[0][0]['foe_buds']['0']['nourished'] = 3
        g.pp[0][0] = [4, 4, 10, 10]
        g.step('m3', 'm3')  # 皓彩泽芳
        self.assertTrue(g.memory[0][0]['foe_buds']['0']['plucked'])
        self.assertEqual(g.memory[0][0]['plucked_count'], 1)
        self.assertEqual(g.pp[0][0][0], 6)  # 皓彩泽芳回其他技1PP + 采撷全技1PP

    def test_shengxi_vs_caixie_and_non_aroma_cap(self):
        # 1. 生息(99)：对已被采撷对手主动攻击后锁敌方全体强化直至其换下；非芬芳环境威力限伤 35%+5%*采撷数
        g = _game([ladder.load('弥迹辛西娅', talent_id=99)], [replace(ladder.load(ladder.PAN), awake=False), ladder.INK])
        g.memory[0][0]['foe_buds']['0']['plucked'] = True
        g.memory[0][0]['plucked_count'] = 1
        g.step('m3', 'm3')
        self.assertTrue(g.battle.teams[1].front.locked)
        r_cap = segment(g, 0, 500, source=1, power=True)
        self.assertTrue(r_cap['capped'])
        self.assertEqual(r_cap['hp_loss'], g.battle.teams[0].front.maximum * 40 // 100)

        # 对手换下后解除 locked
        g.battle.switch(1, 1, rng=g.rng, engine=g)
        g._switched(1, 0)
        self.assertFalse(g.battle.teams[1].members[0].locked)

        # 2. 采撷(100)：持有采撷花蕾时场上双方威力伤害转固伤（不暴击翻倍、不受威力限伤）
        g2 = _game([ladder.load('弥迹辛西娅', talent_id=100)], [replace(ladder.load(ladder.PAN), awake=False)])
        g2.memory[0][0]['plucked_count'] = 1
        g2.step('m3', 'm3')
        ev = [e for e in g2.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertTrue(ev.get('power_to_fixed'))
        self.assertFalse(ev.get('critical'))

    def test_guizi_xinglin_cuiya_hanying_haocai_and_replay(self):
        # 1. 瑰姿沐兰：非神草固伤减 60+10*受伤次数，神草不减
        g = _game(['弥迹辛西娅'], [replace(ladder.load(ladder.PAN), awake=False)])
        g.step('m0', 'm3')
        r_non = segment(g, 0, 100, source=1, skill_element='火')
        self.assertEqual(r_non['hp_loss'], 30)  # m3 内讧已受伤1次 -> 减免 60+10=70
        r_god = segment(g, 0, 100, source=1, skill_element='神草')
        self.assertEqual(r_god['hp_loss'], 100)

        # 2. 翠芽扶疏：后续回合基础先手恰低 1 点必先，压过梦境环境
        cyn_cuiya = ladder.load('弥迹辛西娅', talent_id=99, skills=(3489, 3490, 3491, 3493))
        g2 = _game([cyn_cuiya], [replace(ladder.load(ladder.PAN), awake=False)])
        g2.step('m2', 'm3')  # 首回合翠芽扶疏(11)，进入后续2回合
        # 潘多拉 m1 缚影漩涡(先手11)、m0 魔能初现(15)。选先手12的对手或用皓彩泽芳(10)打潘多拉 m1(11) 在梦境下仍先手
        from extensions214 import cast_ground
        cast_ground(g2, 0, '梦境', 4, False)
        g2.step('m3', 'm1')  # 辛西娅 m3 皓彩泽芳(10) vs 潘多拉 m1(11)，基础先手低1点，梦境下仍我方先手
        order_ev = [e for e in g2.history[-1]['events'] if e.get('event') == '排序'][0]
        self.assertEqual(order_ev['side'], 0)
        self.assertEqual(order_ev['reason'], '高优强制先手')

        # 3. 含英游仙 miss 分支仍触发对手剩余精力 >=70% 回皓彩 PP 与 >=50% 下招无视魔防
        g3 = _game(['弥迹辛西娅'], [replace(ladder.load(ladder.DRAGON), awake=False)])
        g3.pp[0][0][3] = 5
        g3.memory[0][0]['blind'] = {'2': 1}
        g3.step('m2', 'm0')
        self.assertEqual(g3.pp[0][0][3], 6)
        self.assertTrue(g3.memory[0][0]['local'].get('hanying_ignore_def'))

        # 4. Arena.replay 确定性重放
        cfg = arena.defaults()
        cfg['seed'] = 29
        cfg['teams'] = [
            [arena.build('弥迹辛西娅')],
            [dict(arena.build(ladder.PAN), awake=False)],
        ]
        a = arena.Arena(cfg)
        a.step('m0', 'm3')
        a.step('m2', 'm3')
        a2 = arena.Arena.replay(a.record())
        self.assertEqual(a2.observe()['battle'], a.observe()['battle'])

    def test_cynthia_audit_fixes(self):
        # 1. 采撷血脉对已采撷对手主动攻击后连续 2 回合不崩溃，第 2 回合对手技能额外扣 1 PP
        g = _game([ladder.load('弥迹辛西娅', talent_id=100)], [replace(ladder.load(ladder.PAN), awake=False), ladder.INK])
        g.memory[1][0]['local']['immune'] = 99
        g.memory[1][0]['local']['durations'] = {'immune': [0, 99, 1]}
        g.memory[0][0]['foe_buds']['0']['plucked'] = True
        g.memory[0][0]['plucked_count'] = 1
        g.step('m3', 'm3')  # Turn 1: 施加采撷双损
        before_pp = g.pp[1][0][3]
        g.step('m0', 'm3')  # Turn 2: 不抛 ValueError，对手消耗 2 PP
        self.assertEqual(before_pp - g.pp[1][0][3], 2)

        # 2. 采撷血脉威力转固伤叠加 yinxin_weak 仅扣减 1 次虚弱
        g2 = _game([ladder.load('弥迹辛西娅', talent_id=100)], [replace(ladder.load(ladder.PAN), awake=False)])
        g2.memory[0][0]['plucked_count'] = 1
        g2.memory[0][0]['local']['yinxin_weak'] = {'pct': 40, 'until': 99, 'perm': False, 'owner_slot': 0}
        g2.step('m3', 'm3')
        ev = [e for e in g2.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        fixed_ev = next(x for x in ev['events'] if x.get('event') == '固伤')
        self.assertEqual(fixed_ev['raw'], ev['output'])
        self.assertEqual(fixed_ev['hp_loss'], ev['output'])

        # 3. 瑰姿沐兰不减免环境固伤(source=None, skill_element='')
        g3 = _game(['弥迹辛西娅'], [replace(ladder.load(ladder.PAN), awake=False)])
        g3.step('m0', 'm3')
        r_env = segment(g3, 0, 100, source=None)
        self.assertEqual(r_env['hp_loss'], 100)

        # 4. 敌方已采撷的场下队友不再吃 20 血滋养回复
        g4 = _game(['弥迹辛西娅'], [replace(ladder.load(ladder.PAN), awake=False), ladder.INK])
        g4.memory[0][0]['foe_buds']['1']['plucked'] = True
        g4.battle.teams[1].members[1].hp = 200
        g4.step('m3', 'm3')
        self.assertEqual(g4.battle.teams[1].members[1].hp, 200)

        # 5. 星临苏物非芬芳下威力前置魔攻不干扰 皓彩泽芳 增威计算
        g5 = _game(['弥迹辛西娅'], [replace(ladder.load(ladder.PAN), awake=False)])
        g5.memory[0][0]['foe_buds']['0']['nourished'] = 1
        g5.step('m1', 'm3')  # 开星临苏物
        g5.step('m3', 'm3')  # 皓彩泽芳：此时自身魔攻为 0，应获满额 +50 增威而非提前置 1 级扣成 +40
        ev5 = [e for e in g5.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertEqual(ev5['base_power'], 160)


if __name__ == '__main__':
    unittest.main()
