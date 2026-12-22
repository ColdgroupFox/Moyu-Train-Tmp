"""伊西希斯、卡利俄珀、砾尊狂狮及共用技回归测试。"""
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


def _make_game(name0, name1, *, skills0=None, skills1=None, talent0=None, talent1=None, team0=None, team1=None, seed=1):
    t0 = team0 if team0 is not None else [ladder.load(name0, skills=skills0, talent_id=talent0)]
    t1 = team1 if team1 is not None else [ladder.load(name1, skills=skills1, talent_id=talent1)]
    return ladder.LadderGame((t0, t1), seed=seed)


class IsisCalliopeLizunTests(unittest.TestCase):
    def test_isis_bloodline_wangyue_and_bingtian(self):
        # 1. 天生免疫寄生；3378 置 5 望月召冰雹；持有望月免控；受非控制异常回血
        g = _game(['伊西希斯'], [replace(ladder.load(ladder.TEA), awake=False)])
        self.assertEqual(g.apply_status(0, '寄生', source=1), '免疫')
        g.step('m0', 'm3')  # 3378 雪域誓约
        self.assertEqual(g.memory[0][0]['wangyue'], 5)
        self.assertEqual(g.fields.weather.active, '冰雹')
        self.assertEqual(g.apply_status(0, '睡眠', source=1), '免疫')

        # 2. 全局首次阵亡锁血回复 200+50*望月 并诅咒自身，固伤 +30
        res = segment(g, 0, 9999, source=1, power=True)
        self.assertTrue(res.get('rescued'))
        self.assertTrue(g.memory[0][0].get('isis_revived'))
        self.assertIn('诅咒', g.battle.teams[0].front.ticks)

        # 3. 614 冰天雪地：对冰系必 miss
        isis_bt = ladder.load('伊西希斯', skills=(3378, 3379, 3382, 614))
        g2 = _game([isis_bt], [replace(ladder.load('伊西希斯'), awake=False)])
        g2.step('m3', 'm0')
        ev = [e for e in g2.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertFalse(ev['check']['hit'])

    def test_calliope_dream_order_and_skills(self):
        # 1. 天生免疫睡眠/冰冻；清醒梦忽略梦境顺序反转 + 变化技召梦境 5 回合
        g = _game(['卡利俄珀'], [replace(ladder.load(ladder.TEA), awake=False, speed=1)])
        self.assertEqual(g.apply_status(0, '睡眠', source=1), '免疫')
        self.assertEqual(g.apply_status(0, '冰冻', source=1), '免疫')
        g.step('m0', 'm3')  # 3349 怀珠韫玉 -> 血脉(2) 变化技后召梦境 5 回合
        self.assertEqual(g.fields.environment.active, '梦境')
        # 梦境下速度快的卡利俄珀仍先手（忽略梦境反转）
        g.step('m1', 'm3')  # 3353 流景逐君（先手 10 vs 8，且速度快）
        self.assertEqual(g.first, 0)

        # 2. 3352 南雁思归：换下后虚弱敌 20% 威力伤害对队友生效
        ca_ny = ladder.load('卡利俄珀', skills=(3349, 3353, 3350, 3352))
        g2 = _game([ca_ny, ladder.PAN], [replace(ladder.load(ladder.TEA), awake=False)])
        g2.step('m3', 'm3')  # 3352 南雁思归
        self.assertEqual(g2.memory[1][0]['local'].get('nanyan_weak_owner'), [0, 0])

    def test_lizun_lion_aodou_skills_and_replay(self):
        # 1. 天生免疫束缚/诅咒；血脉(1) 上场 2 次免疫异常与减伤
        g = _game(['砾尊狂狮', ladder.PAN], [replace(ladder.load(ladder.TEA), awake=False)])
        self.assertEqual(g.apply_status(0, '束缚', source=1), '免疫')
        self.assertEqual(g.apply_status(0, '诅咒', source=1), '免疫')
        self.assertEqual(g.apply_status(0, '睡眠', source=1), '免疫')
        g.step('m0', 'm3')  # 3225 絷药援反
        self.assertEqual(g.memory[0][0]['local'].get('aodou_entry_uses'), 1)

        # 2. 3229 披甲错戈：打相邻队友 50 伤
        pan_before = g.battle.teams[0].members[1].hp
        g.step('m2', 'm3')
        self.assertLess(g.battle.teams[0].members[1].hp, pan_before)

        # 3. Arena.replay() 确定性一致
        cfg = arena.defaults()
        cfg['teams'][0] = [arena.build('伊西希斯'), arena.build('卡利俄珀'), arena.build('砾尊狂狮')]
        cfg['teams'][1] = [dict(arena.build(ladder.TEA), awake=False), dict(arena.build(ladder.INK), awake=False)]
        a = arena.Arena(cfg)
        a.step('m0', 'm3')
        a.step('s1', 'm3')
        a.step('s2', 'm3')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_audit_regressions(self):
        # 伊西希斯 3382 消场时回复自身上回合技能 2 PP；3381 系数<=70% 先手限敌后手威力伤 <=120
        g = _make_game('伊西希斯', '俄尔普斯', skills0=(3378, 3379, 3380, 3382))
        g.info(0)[1]['wangyue'] = 3
        g.step('m1', 'm2')
        g.battle.teams[1].front.ticks.clear()
        from extensions214 import cast_ground
        cast_ground(g, 0, '乐园', 3, True)
        # 3382 仅清除非冰雹天气或环境；乐园是环境，但 3379 刚召唤了冰雹天气，因此同时清掉冰雹才符合旧测试前提
        from rules28 import Board, project
        g.board = Board()
        g.fields = project(g.board)
        cast_ground(g, 0, '乐园', 3, True)
        g.pp[0][0][1] = 2
        g.step('m3', 'm2')
        self.assertEqual(g.pp[0][0][1], 4)

        g2 = _make_game('伊西希斯', '俄尔普斯', skills0=(3378, 3379, 3380, 3381))
        g2.info(0)[1]['local']['isis_heal_down'] = 30
        g2.battle.teams[0].front.hp = 150
        g2.step('m3', 'm1')
        self.assertEqual(g2.info(0)[1]['local'].get('suhui_foe_cap_turn'), g2.turn)

        # 卡利俄珀 3352 敌主动用技使我方混乱且换下后延续；3350 乐园删空敌 PP 后立即禁回 PP
        g3 = _make_game('卡利俄珀', '俄尔普斯', skills0=(3349, 3353, 3350, 3352),
                        team0=[ladder.load('卡利俄珀', skills=(3349, 3353, 3350, 3352)), ladder.load('俄尔普斯')])
        g3.step('m3', 'm0')
        self.assertGreaterEqual(g3.info(1)[1]['local'].get('nanyan_confuse_until', -1), g3.turn)
        g3.step('s1', 'm1')
        self.assertEqual(g3.info(1)[1]['local'].get('nanyan_confuse_until'), 9999)

        g4 = _make_game('卡利俄珀', '俄尔普斯', skills0=(3349, 3353, 3350, 3352))
        from extensions214 import cast_ground as cg
        cg(g4, 0, '乐园', 4, True)
        g4.pp[1][0][1] = 2
        g4.step('m2', 'm1')
        self.assertIn(1, g4.info(1)[1]['local'].get('no_restore_slots', []))

        # 砾尊狂狮 3228 PP 耗尽在威力后自损 9999 并复活游魂队友；先手触发诱导失败分支
        g5 = _make_game('砾尊狂狮', '俄尔普斯',
                        team0=[ladder.load('砾尊狂狮', skills=(3225, 3226, 3229, 3228)), ladder.load('俄尔普斯')])
        g5.battle.teams[0].members[1].hp = 0
        g5.info(0)[1]['youhun'] = False
        g5.memory[0][1]['youhun'] = True
        g5.info(0)[1]['baiduo'] = 2
        g5.pp[0][0][3] = 1
        g5.step('m3', 'm0')
        self.assertGreater(g5.battle.teams[0].members[1].hp, 0)

    def test_textbook_refinements(self):
        # 1. 伊西希斯 3379：0 望月不触发双倍威力，2 望月消耗至 1 时触发双倍威力
        g0 = _make_game('伊西希斯', '俄尔普斯', skills0=(3378, 3379, 3380, 3382))
        g0.info(0)[1]['wangyue'] = 0
        out0 = g0.step('m1', 'm0')
        self.assertNotIn('_qingqiong_after', g0.info(0)[1]['local'])

        g1 = _make_game('伊西希斯', '俄尔普斯', skills0=(3378, 3379, 3380, 3382))
        g1.info(0)[1]['wangyue'] = 2
        g1.step('m1', 'm0')
        self.assertEqual(g1.info(0)[1]['wangyue'], 1)
        self.assertEqual(g1.info(1)[1]['local'].get('qingqiong_next_100_turn'), g1.turn + 1)

        # 2. 伊西希斯首次假死复活时，巴哈姆特回收罡气
        g_bh = _make_game('巴哈姆特', '伊西希斯')
        g_bh.info(0)[1]['gangqi'] = 2
        g_bh.info(0)[1]['gangqi_targets'] = {'0': 3}
        g_bh.battle.teams[0].front.change('速度', 6, force=True)
        g_bh.battle.teams[1].front.hp = 1
        g_bh.step('m2', 'm1')
        self.assertTrue(g_bh.info(1)[1].get('isis_revived'))
        self.assertEqual(g_bh.info(0)[1]['gangqi'], 5)

        # 3. 614 冰天雪地被致盲时仍可命中非冰系目标
        g_bt = _make_game('伊西希斯', '俄尔普斯', skills0=(3378, 3379, 3382, 614))
        g_bt.info(0)[1]['blind'] = {'3': 2}
        foe_hp_before = g_bt.battle.teams[1].front.hp
        g_bt.step('m3', 'm0')
        self.assertLess(g_bt.battle.teams[1].front.hp, foe_hp_before)

        # 4. 卡利俄珀 2667 谐音诗歌：正面强制重置，负面非强制（锁强下不重置）
        g_hy = _make_game('卡利俄珀', '俄尔普斯', skills0=(3349, 3353, 3350, 2667))
        g_hy.battle.teams[1].front.change('攻击', 2, force=True)
        g_hy.battle.teams[1].front.change('防御', -2, force=True)
        g_hy.info(1)[1]['local']['negative'] = g_hy.turn + 5
        from extensions214 import cast_ground as cg2
        cg2(g_hy, 0, '梦境', 3, True)
        g_hy.step('m3', 'm1')
        self.assertEqual(g_hy.battle.teams[1].front.stages.get('攻击', 0), 0)
        self.assertEqual(g_hy.battle.teams[1].front.stages.get('防御', 0), 0)

        # 5. 诱导技能不可被诱导，且被禁锢方换宠解除禁锢
        kl = ladder.load('卡利俄珀', skills=(3349, 3353, 3350, 3352))
        lz = ladder.load('砾尊狂狮', skills=(3225, 3226, 3229, 3228))
        self.assertFalse(kl.skills[2].inducible)
        self.assertFalse(lz.skills[3].inducible)

        g_cf = _make_game('砾尊狂狮', '俄尔普斯',
                         team1=[ladder.load('俄尔普斯'), ladder.load('伊西希斯')])
        g_cf.battle.confined[1] = 2
        g_cf.battle.teams[1].active = 1
        g_cf.enter(1, 0, 2)
        self.assertEqual(g_cf.battle.confined[1], 0)
