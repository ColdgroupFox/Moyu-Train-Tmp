"""圣湮伊莱娜（4 魔力值·机械系·噬元械龙）专项单元测试。"""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import arena
import ladder
from segments import segment


def _spec(item):
    return ladder.load(item) if isinstance(item, str) else item


def _game(left, right, *, seed=7):
    return ladder.LadderGame([[_spec(x) for x in left], [_spec(x) for x in right]], seed=seed)


class SaintElenaTests(unittest.TestCase):
    def test_innate_immunities_and_unawake_separation(self):
        elena = replace(ladder.load('圣湮伊莱娜'), awake=False)
        g = _game([elena], [ladder.PAN])
        self.assertEqual(g.apply_status(0, '寄生', source=1), '免疫')
        self.assertEqual(g.apply_status(0, '诅咒', source=1), '免疫')

        # 未觉醒不触发血脉 350 限伤，但壁立长云 6 回合受击前先回 40 仍生效
        g.step('m0', 'm0')  # 壁立长云
        g.battle.teams[0].front.hp = 400
        res = segment(g, 0, 500, source=1, power=True)
        self.assertEqual(res['pre_events'][0]['amount'], 40)
        self.assertEqual(res['hp_loss'], 440)  # 400 + 40 = 440，未触发 350 限伤直接阵亡
        self.assertEqual(g.battle.teams[0].front.hp, 0)

    def test_bloodline_power_heal_fixed_and_miss(self):
        # 对手单属性 2 只：海芙约忒(神水)、破晓凯瑞尔(光) -> n = 20 + 4 * 2 = 28
        # 对手为神水/光系：回 2n=56，命中追加固伤 3n=84
        g = _game(['圣湮伊莱娜'], [replace(ladder.load('海芙约忒', talent_id=46), awake=False), '破晓凯瑞尔'])
        g.battle.teams[0].front.hp = 300
        foe_hp_before = g.battle.teams[1].front.hp
        g.step('m2', 'm3')  # 沉彩飞光(必中)
        self.assertLess(g.battle.teams[1].front.hp, foe_hp_before)
        passive_ev = [e for e in g.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']['events']
        heals = [x['amount'] for x in passive_ev if x.get('event') == '回复']
        fixeds = [x['raw'] for x in passive_ev if x.get('event') == '固伤']
        self.assertIn(56, heals)
        self.assertIn(84, fixeds)

        # 普通非特殊系对手（巴哈姆特 武系）：n = 20 + 4*1 = 24，回 24、固伤 48；miss 时回 24 但不追加固伤
        g2 = _game(['圣湮伊莱娜'], [replace(ladder.load('巴哈姆特', talent_id=78), awake=False)])
        g2.battle.teams[0].front.hp = 300
        g2.memory[0][0]['blind'] = {'3': 1}
        g2.step('m3', 'm0')  # 烬灭响绝(非必中) miss
        passive_ev2 = [e for e in g2.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']['events']
        self.assertIn(24, [x['amount'] for x in passive_ev2 if x.get('event') == '回复'])
        self.assertNotIn(48, [x['raw'] for x in passive_ev2 if x.get('event') == '固伤'])

    def test_bloodline_marks_next_turn_and_exclusions(self):
        # 1. 对巴哈姆特(武系)累计 3 次威力技：武系克制 普通/冰/石/恶魔/机械(5个)，自身属性 武(1个)
        #    下一回合起增威 20*1 + 5*5 = 45
        g = _game(['圣湮伊莱娜'], [replace(ladder.load('巴哈姆特', talent_id=78), awake=False)])
        for _ in range(3):
            g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
            g.step('m2', g.legal(1)[0])  # 沉彩飞光
        self.assertEqual(set(g.memory[0][0]['attr_marks'].keys()), {'武'})
        self.assertEqual(len(g.memory[0][0]['counter_marks']), 5)
        plugin = ladder.pets.get_plugin('圣湮伊莱娜')
        # 第 3 回合当回合不生效，第 4 回合起生效
        self.assertEqual(plugin._mark_power_bonus(g.memory[0][0], 3), 0)
        self.assertEqual(plugin._mark_power_bonus(g.memory[0][0], 4), 45)

        # 2. 对机械系/光系/神系仅获取属性标记，不获取克制属性标记
        g2 = _game(['圣湮伊莱娜'], [replace(ladder.load('破晓凯瑞尔'), awake=False)])
        for _ in range(3):
            g2.battle.teams[1].front.hp = g2.battle.teams[1].front.maximum
            g2.step('m2', g2.legal(1)[0])
        self.assertEqual(set(g2.memory[0][0]['attr_marks'].keys()), {'光'})
        self.assertEqual(g2.memory[0][0]['counter_marks'], {})

    def test_bloodline_cap_350_lethal_keep1_heal60_and_pvp_limit(self):
        g = _game(['圣湮伊莱娜'], [ladder.PAN])
        p = g.battle.teams[0].front
        p.hp = 200
        # 1. 200 血吃 500 伤 -> 触发 350 限伤先留 1 血再回 60 -> 61
        r1 = segment(g, 0, 500, source=1, power=True)
        self.assertTrue(r1['capped'])
        self.assertEqual(r1['elena_cap_triggers'], 1)
        self.assertEqual(r1['elena_cap_heal'], 60)
        self.assertEqual(p.hp, 61)

        # 2. 200 血吃 300 伤（未超 350）-> 不触发限伤，直接阵亡
        p.hp = 200
        r2 = segment(g, 0, 300, source=1, power=True)
        self.assertFalse(r2['capped'])
        self.assertEqual(p.hp, 0)

        # 3. 触发 4 次后，PP 未全空仍限伤，威力加成上限 140；PP 全空后限伤失效
        p.hp = p.maximum
        g.memory[0][0]['cap_triggers'] = 4
        plugin = ladder.pets.get_plugin('圣湮伊莱娜')
        self.assertEqual(plugin._cap_power_bonus(g.memory[0][0]), 140)
        r3 = segment(g, 0, 500, source=1, power=True)
        self.assertTrue(r3['capped'])
        self.assertEqual(r3['hp_loss'], 350)

        g.pp[0][0] = [0, 0, 0, 0]
        p.hp = 400
        r4 = segment(g, 0, 500, source=1, power=True)
        self.assertFalse(r4['capped'])
        self.assertEqual(p.hp, 0)

    def test_bili_and_xijie_full_mechanics(self):
        # 1. 壁立长云：净化、回60%、铁壁成功全技+1PP(跳过析界成微)、6回合免控免负面、受击前先回40
        g = _game(['圣湮伊莱娜'], [replace(ladder.load(ladder.PAN), awake=False)])
        g.pp[0][0] = [5, 2, 10, 10]
        g.battle.teams[0].front.hp = 100
        g.battle.teams[0].front.ticks['烧伤'] = 1
        g.step('m0', 'm0')
        self.assertEqual(g.fields.environment.active, '铁壁')
        self.assertEqual(g.pp[0][0], [5, 2, 11, 11])  # 析界成微(槽1)未增加
        self.assertTrue(g.immune(0, '迷惑'))

        # 2. 析界成微：非铁壁/受伤回其他技1PP，铁壁且未受伤回自身1PP并开启波及
        g2 = _game(['圣湮伊莱娜'], [replace(ladder.load(ladder.PAN), awake=False), ladder.INK])
        g2.pp[0][0] = [4, 4, 10, 10]
        g2.step('m0', 'm3')  # 先开铁壁
        g2.battle.teams[0].front.hp = 400
        g2.battle.teams[1].front.ticks['束缚'] = 0  # 确保对手先手减半，伊莱娜先手未受伤
        g2.step('m1', 'm3')  # 铁壁且未受伤 -> 析界成微自身+1PP(4-1+1=4)并开启波及
        self.assertEqual(g2.pp[0][0][1], 4)
        self.assertTrue(g2.memory[0][0]['local'].get('xijie_splash'))
        self.assertTrue(g2.immune(0, '恐惧'))
        # 后续回合带出波及
        foe_bench_before = g2.battle.teams[1].members[1].hp
        g2.step('m0', 'm0')
        self.assertLess(g2.battle.teams[1].members[1].hp, foe_bench_before)

        # 3. 析界成微免删 PP、普通回复无效
        g2.g = g2
        g2.change_pp(0, -3, slots=[1])
        self.assertEqual(g2.pp[0][0][1], 4)

    def test_chencai_mechanics_and_pressure_puzzle(self):
        # 1. 先手物攻视为1级，锁定+先手物攻视为2级
        g = _game(['圣湮伊莱娜'], [replace(ladder.load(ladder.PAN), awake=False)])
        g.battle.teams[0].front.stages['攻击'] = -3
        g.step('m2', 'm2')  # 沉彩飞光(10) 先手于 潘多拉 m2(9)
        calc = [e for e in g.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']['calculation']
        self.assertEqual(calc['stages']['attack'], 1)

        g.memory[0][0]['locked_targets'] = [0]
        g.step('m2', g.legal(1)[0])
        calc2 = [e for e in g.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']['calculation']
        self.assertEqual(calc2['stages']['attack'], 2)

        # 2. 新目标 4 回合双损：Turn 1 沉彩 -> Turn 2/3/4 对手选招额外耗1PP -> Turn 4 带出解除后 Turn 5 恢复正常
        g3 = _game(['圣湮伊莱娜'], [replace(ladder.load(ladder.PAN), awake=False)])
        g3.memory[1][0]['local']['immune'] = 99
        g3.memory[1][0]['local']['durations'] = {'immune': [0, 99, 1]}
        g3.step('m2', 'm3')  # Turn 1: 沉彩施加双损
        for _ in range(3):  # Turn 2, 3, 4: 对手 m3 均额外消耗 1 PP (总耗 2 PP)
            g3.battle.teams[0].front.hp = g3.battle.teams[0].front.maximum
            g3.battle.teams[1].front.hp = g3.battle.teams[1].front.maximum
            before = g3.pp[1][0][3]
            g3.step('m0', 'm3')
            self.assertEqual(before - g3.pp[1][0][3], 2)
        # Turn 4 结束后双损已在伊莱娜行动时解除，Turn 5 恢复正常消耗 1 PP
        g3.pp[1][0][3] = 15
        g3.step('m0', 'm3')
        self.assertEqual(15 - g3.pp[1][0][3], 1)

    def test_tiandong_mechanics_miss_and_passive_immune(self):
        # 1. 天动地坼配招：壁立长云(2433)、析界成微(2434)、天动地坼(2436)、烬灭响绝(2435)
        elena = ladder.load('圣湮伊莱娜', skills=(2433, 2434, 2436, 2435))
        g = _game([elena, ladder.INK], [replace(ladder.load(ladder.PAN), awake=False)])
        g.pp[0][0] = [5, 3, 8, 10]
        g.battle.teams[0].front.ticks['烧伤'] = 1
        g.battle.teams[0].front.stages['攻击'] = 2
        g.battle.teams[1].front.stages['魔攻'] = 2
        g.step('m2', 'm0')
        # 净化了烧伤并重置双方正面双攻，且铁壁成功回最左可回技(壁立长云)1PP
        self.assertNotIn('烧伤', g.battle.teams[0].front.ticks)
        self.assertEqual(g.battle.teams[0].front.stages.get('攻击', 0), 0)
        self.assertEqual(g.battle.teams[1].front.stages.get('魔攻', 0), 0)
        self.assertEqual(g.pp[0][0][0], 6)

        # 2. miss 分支：只防控、重置双攻，保留既有异常，不召铁壁
        g2 = _game([elena], [replace(ladder.load(ladder.DRAGON), awake=False)])
        g2.battle.teams[0].front.ticks['烧伤'] = 1
        g2.battle.teams[0].front.stages['攻击'] = 2
        g2.memory[0][0]['blind'] = {'2': 1}
        g2.step('m2', 'm0')
        self.assertIn('烧伤', g2.battle.teams[0].front.ticks)
        self.assertTrue(g2.immune(0, '恐惧'))
        self.assertEqual(g2.battle.teams[0].front.stages.get('攻击', 0), 0)
        self.assertNotEqual(g2.fields.environment.active, '铁壁')

        # 3. 被动免控：非首发上场 + 壁立长云 PP<=2 触发，使用析界/沉彩/烬灭后解除
        g3 = _game([ladder.INK, elena], [replace(ladder.load(ladder.PAN), awake=False)])
        g3.pp[0][1][0] = 2
        g3.step('s1', 'm0')
        self.assertTrue(g3.memory[0][1]['local'].get('tiandong_passive_immune'))
        self.assertTrue(g3.immune(0, '迷惑'))
        g3.step('m3', 'm0')  # 使用烬灭响绝后解除被动免控
        self.assertFalse(g3.memory[0][1]['local'].get('tiandong_passive_immune'))

    def test_jinmie_bind_9999_lock_miss_expel_and_replay(self):
        # 1. 束缚成功且无其他异常、负面 -> 后段 30% 固伤，不写锁定
        cfg = arena.defaults()
        cfg['seed'] = 11
        cfg['teams'] = [
            [arena.build('圣湮伊莱娜')],
            [dict(arena.build(ladder.TEA), awake=False), arena.build(ladder.INK)],
        ]
        a = arena.Arena(cfg)
        a.step('m3', 'm3')
        self.assertNotIn(0, a.game.memory[0][0].get('locked_targets', []))
        self.assertFalse(any('锁定' in badge for badge in a.observe()['badges'][1]))

        # 2. 对手有负面或束缚外异常 -> 前段 9999 固伤
        g = _game(['圣湮伊莱娜'], [replace(ladder.load(ladder.PAN), awake=False)])
        g.battle.teams[1].front.stages['防御'] = -1
        g.step('m3', 'm3')
        self.assertEqual(g.battle.teams[1].front.hp, 0)

        # 3. 集齐对手属性标记后驱逐；免疫驱逐时禁疗 2 回合、回 30% 血与含析界成微全技 1PP（全局最多 2 次）
        g2 = _game(['圣湮伊莱娜'], [replace(ladder.load(ladder.PAN), awake=False), ladder.INK])
        g2.memory[0][0]['attr_marks'] = {'恶魔': 1, '萌': 1}
        g2.battle.teams[1].expel_guard(True, 5)
        g2.pp[0][0] = [4, 2, 10, 10]
        g2.battle.teams[0].front.hp = 200
        g2.step('m3', 'm0')
        self.assertEqual(g2.memory[0][0]['jinmie_expel_tries'], 1)
        self.assertEqual(g2.pp[0][0][1], 3)  # 析界成微(槽1)也回复了 1 PP
        self.assertGreaterEqual(g2.memory[1][0]['local'].get('blocked', -1), g2.turn + 1)

        # 4. Arena.replay 确定性重放一致性
        rec = a.record()
        a2 = arena.Arena.replay(rec)
        self.assertEqual(a2.observe()['battle'], a.observe()['battle'])

    def test_bloodline_non_enemy_skill_defers_60_heal(self):
        # 非敌方技能伤(如反伤 enemy_skill=False)触发 350 限伤时仅锁 1 血，60 血延后至下次受敌方技能伤害结算
        g = _game(['圣湮伊莱娜'], [ladder.PAN])
        p = g.battle.teams[0].front
        p.hp = 200
        r1 = segment(g, 0, 500, source=1, enemy_skill=False)
        self.assertTrue(r1['elena_cap_heal_deferred'])
        self.assertEqual(p.hp, 1)

        # 若随后受敌方技能伤害且有盾挡住，补回延后的 60 血
        p.shield = 50
        r2 = segment(g, 0, 10, source=1, enemy_skill=True)
        self.assertEqual(r2['elena_cap_heal'], 60)
        self.assertEqual(p.hp, 61)


if __name__ == '__main__':
    unittest.main()
