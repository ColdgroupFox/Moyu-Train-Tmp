"""阿尔贝西、赫苏、谟玛乌图及共用技回归测试。"""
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


def _game(left, right, *, seed=19):
    return ladder.LadderGame([[_spec(x) for x in left], [_spec(x) for x in right]], seed=seed)


def _make_game(name0, name1, *, skills0=None, skills1=None, talent0=None, talent1=None, team0=None, team1=None, seed=1):
    t0 = team0 if team0 is not None else [ladder.load(name0, skills=skills0, talent_id=talent0)]
    t1 = team1 if team1 is not None else [ladder.load(name1, skills=skills1, talent_id=talent1)]
    return ladder.LadderGame((t0, t1), seed=seed)


class AlbesiHesuMomautuTests(unittest.TestCase):
    def test_albesi_jiaoxia_xushi_qizheng_and_shared(self):
        # 1. 首次登场获 3 层狡黠；受克制消耗 1 层限伤 100
        g = _game(['阿尔贝西'], [replace(ladder.load(ladder.TEA), awake=False)])
        self.assertEqual(g.memory[0][0]['jiaoxia'], 3)
        res = segment(g, 0, 500, source=1, power=True, effective=True)
        self.assertEqual(res['hp_loss'], 100)
        self.assertEqual(g.memory[0][0]['jiaoxia'], 2)

        # 2. 3240 虚实：固伤 -80（最低 1）+ 首次致命锁 1 血
        g.step('m0', 'm3')
        self.assertEqual(g.fields.weather.active, '血月')
        self.assertEqual(segment(g, 0, 50, source=1)['output'], 1)
        res_ko = segment(g, 0, 9999, source=1, power=True)
        self.assertTrue(res_ko.get('rescued'))
        self.assertEqual(g.battle.teams[0].front.hp, 1)

        # 3. 3241 奇正终止虚实；1420 石化之眼低血 999 固伤
        ab_eye = ladder.load('阿尔贝西', skills=(3240, 3241, 1420, 500))
        g2 = _game([ab_eye], [replace(ladder.load(ladder.TEA), awake=False)])
        g2.battle.teams[1].front.hp = 100
        g2.step('m2', 'm3')
        self.assertEqual(g2.battle.teams[1].front.hp, 0)

    def test_hesu_three_talents_and_skills(self):
        # 1. 天生免疫睡眠/麻醉/诅咒；61 水无常形：记录最后主动技能属性
        g = _game(['赫苏'], [replace(ladder.load(ladder.TEA), awake=False)])
        for st in ('睡眠', '麻醉', '诅咒'):
            self.assertEqual(g.apply_status(0, st, source=1), '免疫')
        g.step('m1', 'm3')  # 3177 震泽霜月（萌系）
        self.assertEqual(g.memory[0][0]['local'].get('shuiwu_el'), '萌')

        # 2. 62 春风化雨：主动威力伤降为 0，回血 3 倍且溢出转固伤
        hs_62 = ladder.load('赫苏', talent_id=62)
        g2 = _game([hs_62], [replace(ladder.load(ladder.TEA), awake=False)])
        g2.battle.teams[0].front.hp = g2.battle.teams[0].front.maximum - 10
        foe_before = g2.battle.teams[1].front.hp
        g2.step('m2', 'm3')  # 3178 青虹生风：回 15%*3=45% 溢出血转固伤
        self.assertLess(g2.battle.teams[1].front.hp, foe_before)

        # 3. 6 激流：水系威力伤 +25%
        hs_6 = ladder.load('赫苏', talent_id=6)
        g3 = _game([hs_6], [replace(ladder.load(ladder.TEA), awake=False)])
        g3.step('m3', 'm3')
        ev = [e for e in g3.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertTrue(ev['check']['hit'])

    def test_momautu_balance_skills_and_replay(self):
        # 1. 断狱 & 慎刑 PP 相等时主动威力 +50%；断狱禁敌回复触发己方回血
        g = _game(['谟玛乌图'], [replace(ladder.load(ladder.INK), awake=False)])
        g.step('m0', 'm3')  # 3117 断狱（PP 3->2），慎刑（3->0 清空）
        self.assertEqual(g.pp[0][0][0], 2)
        self.assertEqual(g.pp[0][0][1], 0)
        self.assertIn(3, g.memory[1][0]['local'].get('no_restore_slots', []))

        # 2. Arena.replay() 确定性一致
        cfg = arena.defaults()
        cfg['teams'][0] = [arena.build('阿尔贝西'), arena.build('赫苏'), arena.build('谟玛乌图')]
        cfg['teams'][1] = [dict(arena.build(ladder.TEA), awake=False), dict(arena.build(ladder.INK), awake=False)]
        a = arena.Arena(cfg)
        a.step('m0', 'm3')
        a.step('s1', 'm3')
        a.step('s2', 'm3')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_audit_regressions(self):
        # 阿尔贝西 3240 终止 3241 后清掉 negative 免负面
        g = _make_game('阿尔贝西', '俄尔普斯', skills0=(3240, 3241, 3243, 3244))
        g.step('m1', 'm0')
        self.assertGreaterEqual(g.info(0)[1]['local'].get('negative', -1), g.turn)
        g.step('m0', 'm0')
        self.assertNotIn('negative', g.info(0)[1]['local'])

        # 赫苏 3176 防控内受克制威力伤前先回 50 血并降敌回血；62 春风化雨变化技不触发溢出固伤
        g2 = _make_game('赫苏', '钧霆奥德诺', talent0=61)
        g2.step('m0', 'm0')
        g2.battle.teams[0].front.hp = 200
        g2.step('m0', 'm1')
        self.assertGreater(g2.info(0)[1]['local'].get('heran_foe_down', 0), 0)

        g3 = _make_game('赫苏', '俄尔普斯', talent0=62)
        foe_hp = g3.battle.teams[1].front.hp
        g3.step('m0', 'm0')
        self.assertEqual(g3.battle.teams[1].front.hp, foe_hp)

        # 谟玛乌图 3118 在非曙光天气下替换为曙光不崩溃；3119 仅扣 1 次全技 PP；3120 失稳受先手攻被驱逐不崩溃
        g4 = _make_game('谟玛乌图', '俄尔普斯')
        from extensions214 import cast_ground
        cast_ground(g4, 0, '血月', 4, True)
        g4.step('m1', 'm0')
        self.assertEqual(g4.fields.weather.active, '曙光')
        self.assertEqual(g4.fields.weather.rounds, 2)

        g5 = _make_game('谟玛乌图', '阿尔贝西')
        g5.battle.teams[0].front.hp = 100
        pp_before = g5.pp[0][0][3]
        g5.step('m2', 'm0')
        self.assertEqual(pp_before - g5.pp[0][0][3], 1)

        g6 = _make_game('谟玛乌图', '钧霆奥德诺',
                        team0=[ladder.load('谟玛乌图'), ladder.load('俄尔普斯')])
        g6.info(0)[1]['unstable'] = True
        g6.step('m2', 'm1')
        self.assertEqual(g6.battle.teams[0].active, 1)

    def test_textbook_refinements(self):
        # 赫苏 3178 青虹生风：召阴雨失败时强制倒置对手正负面（穿透免负面）
        g = _make_game('赫苏', '俄尔普斯', talent0=61)
        from extensions214 import cast_ground
        cast_ground(g, 0, '乐园', 4, True)
        g.battle.teams[1].front.change('魔攻', 2, force=True)
        g.battle.teams[1].front.immune_down = True
        g.step('m2', 'm0')
        self.assertLess(g.battle.teams[1].front.stages.get('魔攻', 0), 0)
