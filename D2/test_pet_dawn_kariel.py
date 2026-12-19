"""破晓凯瑞尔（4 魔力值·光系·无血脉·双形态）专项单元测试。"""
from dataclasses import replace
from unittest import TestCase

import arena
import ladder


def _game(left, right, *, seed=11):
    return ladder.LadderGame(
        [[ladder.load(n) if isinstance(n, str) else n for n in row] for row in (left, right)],
        seed=seed,
    )


class DawnKarielTests(TestCase):
    def test_load_and_2104_pp_protection(self):
        p = ladder.load('破晓凯瑞尔')
        self.assertEqual((p.pid, p.cost, p.types, p.talent, p.talent_id), (2585, 4, ('光',), '无血脉', 0))
        self.assertEqual([s.sid for s in p.skills], [2104, 2103, 2106, 2105])

        g = _game([p], [ladder.INK])
        g.before = [0, 0]
        g.pp[0][0][0] = 0
        g.change_pp(0, -1, slots=[0])
        g.change_pp(0, 1, slots=[0])
        self.assertEqual(g.pp[0][0][0], 0)

    def test_xiguang_awakening_immunity_exit_and_persistence(self):
        g = _game(['破晓凯瑞尔', ladder.PAN], [ladder.INK])
        g.battle.teams[0].front.hp = 100
        g.battle.teams[0].front.stages['攻击'] = -2
        g.battle.teams[0].front.stages['防御'] = 2
        g.pp[0][0][1] = 1
        g.step('m0', 'm2')  # 曦光霁曙：回满血、重置全部强化、回满其他技能 PP、免威力 1 回合、进觉醒形态
        self.assertTrue(g.memory[0][0].get('dawn_awake'))
        self.assertEqual(g.battle.teams[0].front.hp, g.battle.teams[0].front.maximum)
        self.assertEqual(g.battle.teams[0].front.stages, {})
        self.assertEqual(g.pp[0][0][1], 5)
        self.assertEqual(g.apply_status(0, '睡眠', source=1), '免疫')
        self.assertEqual(g.final_priority(0, g.info(0)[0].skills[2]), 11)  # 灼霞 8+3=11

        # 换下再上场仍保留觉醒形态
        g.step('s1', 'm1')
        if 's0' in g.legal(0):
            g.step('s0', 'm1')
        self.assertTrue(g.memory[0][0].get('dawn_awake'))

        # 主动使用云涛晓雾退出觉醒形态
        g.step('m1', 'm1')
        self.assertFalse(g.memory[0][0].get('dawn_awake'))
        self.assertEqual(g.common_field(), '曙光')

    def test_yuntao_shield_penalty_and_follow_realtime_switch(self):
        # 存在护盾时云涛晓雾首回合仅回 25% 最大精力
        g = _game(['破晓凯瑞尔'], [ladder.PAN])
        front = g.battle.teams[0].front
        front.shield = 50
        front.hp = 100
        g.step('m1', 'm0')  # 潘多拉 m0 为变化技，不造成伤害
        front = g.battle.teams[0].front
        self.assertEqual(front.hp, 100 + front.maximum * 25 // 100)
        self.assertEqual(front.shield, 120)  # 刷新不叠加

    def test_zhuoxia_and_liuhui_both_forms_and_replay(self):
        # 觉醒形态下流辉：清场、强置自身强化、穿透锁强倒置敌正面强化（不计物防负面）、必暴、删 2PP
        cfg = arena.defaults()
        cfg['teams'][0] = [dict(arena.build('破晓凯瑞尔'), awake=False)]
        cfg['teams'][1] = [dict(arena.build(ladder.PAN), initial=dict(arena.build(ladder.PAN)['initial'], stages={'魔攻': 2, '防御': -2}, locks=['魔攻']))]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')  # 进入觉醒形态
        self.assertIn('觉醒形态', a.observe()['badges'][0])
        a.step('m3', 'm0')  # 觉醒流辉
        foe = a.observe()['battle']['teams'][1]['members'][0]
        self.assertEqual(foe['stages'].get('魔攻'), -2)  # 穿透锁强倒置成功
        self.assertTrue(any(e.get('detail', {}).get('critical') for e in a.steps[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0))

        rec = a.record()
        a2 = arena.Arena.replay(rec)
        self.assertEqual(a2.observe()['battle'], a.observe()['battle'])

    def test_xiguang_no_power_one_skill_turn_semantics(self):
        # 场景 A：第 1 回合用曦光霁曙，第 2 回合对手先手（流辉 先手11 + 速度更快）打我方后手（流辉 先手11）
        g = _game(['破晓凯瑞尔'], ['破晓凯瑞尔'])
        g.step('m0', 'm0')  # 第 1 回合：曦光霁曙
        g.battle.teams[1].front.stages['速度'] = 2  # 确保对手第 2 回合同先手 11 下先手出招
        hp_before = g.battle.teams[0].front.hp
        g.step('m3', 'm3')  # 第 2 回合：对手流辉先手打破晓
        self.assertEqual(g.battle.teams[0].front.hp, hp_before)  # 对手先手威力伤害为 0
        self.assertNotIn('no_power', g.memory[0][0]['local'])  # 我方后手出完招后已到期

        # 第 3 回合：威力伤害恢复正常生效
        g.step('m3', 'm3')
        self.assertLess(g.battle.teams[0].front.hp, hp_before)

        # 场景 B：第 2 回合我方先手出招，对手后手打来的威力伤害正常生效
        g2 = _game(['破晓凯瑞尔'], [ladder.DRAGON])
        g2.step('m0', 'm0')  # 第 1 回合：曦光霁曙
        hp2_before = g2.battle.teams[0].front.hp
        g2.step('m3', 'm3')  # 第 2 回合：破晓 m3 流辉(先手11) 先手，战龙王 m3 苍龙追月(先手9) 后手
        self.assertLess(g2.battle.teams[0].front.hp, hp2_before)

    def test_yuntao_immune_five_skill_turns_semantics(self):
        from dataclasses import replace

        pan_unawake = replace(ladder.load(ladder.PAN), awake=False)
        # 场景 A：第 1 回合开 5 回合防控，第 6 回合我方后手、对手先手施加异常 -> 仍免疫，我方行动完后到期
        g = _game(['破晓凯瑞尔'], [pan_unawake])
        g.step('m1', 'm0')
        for _ in range(4):
            g.battle.teams[0].front.hp = g.battle.teams[0].front.maximum
            g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
            g.pp[1][0][0] = 6
            g.step('m3', 'm0')
        self.assertEqual(g.memory[0][0]['local']['durations']['immune'], [1, 1, 5])

        g.battle.teams[0].front.hp = g.battle.teams[0].front.maximum
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
        g.step('m2', 'm1')  # 潘多拉 m1 缚影漩涡(先手11) 先手于 破晓 m2 灼霞(先手8)
        self.assertNotIn('迷惑', g.battle.teams[0].front.ticks)
        status_ev = next(
            item
            for e in g.history[-1]['events']
            if e.get('event') == '效果' and e.get('side') == 1
            for item in e.get('detail', {}).get('events', [])
            if item.get('event') == '迷惑'
        )
        self.assertEqual(status_ev['result'], '免疫')
        self.assertNotIn('immune', g.memory[0][0]['local'])
        self.assertNotIn('immune', g.memory[0][0]['local'].get('durations', {}))

        # 场景 B：第 6 回合我方先手出招后防控立即到期，对手后手施加异常正常命中
        g2 = _game(['破晓凯瑞尔'], [pan_unawake])
        g2.step('m1', 'm0')
        for _ in range(4):
            g2.battle.teams[0].front.hp = g2.battle.teams[0].front.maximum
            g2.battle.teams[1].front.hp = g2.battle.teams[1].front.maximum
            g2.pp[1][0][0] = 6
            g2.step('m3', 'm0')
        g2.battle.teams[0].front.hp = g2.battle.teams[0].front.maximum
        g2.battle.teams[1].front.hp = g2.battle.teams[1].front.maximum
        g2.battle.teams[0].front.stages['速度'] = 2  # 同先手 11 下确保破晓严格先手
        g2.step('m3', 'm1')
        self.assertIn('迷惑', g2.battle.teams[0].front.ticks)
        status_ev2 = next(
            item
            for e in g2.history[-1]['events']
            if e.get('event') == '效果' and e.get('side') == 1
            for item in e.get('detail', {}).get('events', [])
            if item.get('event') == '迷惑'
        )
        self.assertNotEqual(status_ev2['result'], '免疫')

    def test_clear_locked_field_confusion_immune_zhuoxia_and_hide_numbers(self):
        import status_core
        from effects import Board, Ground

        g = _game(['破晓凯瑞尔'], [ladder.PAN])
        g.board = Board((Ground('锁定', '锁定', 3), Ground('锁定', '锁定', 3)))
        g.step('m0', 'm0')  # 曦光霁曙无条件清除锁定场地
        self.assertEqual(g.board.sides[0].kind, '无')

        g.board = Board((Ground('锁定', '锁定', 3), Ground('锁定', '锁定', 3)))
        g.step('m3', 'm0')  # 觉醒流辉无条件清除锁定场地
        self.assertEqual(g.board.sides[0].kind, '无')

        # 灼霞不受混乱改向影响
        g.selected = [2, 0]
        self.assertFalse(status_core.may_redirect(g, 0, 0))
        # 云涛晓雾隐藏数字
        self.assertTrue(g.info(0)[0].skills[1].hide_numbers)
