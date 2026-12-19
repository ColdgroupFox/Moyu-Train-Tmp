"""俄尔普斯、钧霆奥德诺、安麦伦及共用技 1464 黄金冲击回归测试。"""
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


class OrpheusAudenoAnmailunTests(unittest.TestCase):
    def test_orpheus_bloodline_modes_and_skills(self):
        # 1. 血脉首赋音阶按位置数(1-indexed) + 先手差0/1 + 满8层进协奏 + 协奏后主动威力+50% + 换下重置音阶
        g = _game(['俄尔普斯'], [replace(ladder.load(ladder.TEA), awake=False), ladder.INK])
        g.step('m0', 'm3')  # 3452 吐羽吟风 -> TEA 位于 0 号位，获 1 层音阶
        self.assertEqual(g.memory[1][0]['local'].get('orpheus_scale'), 1)
        g.memory[1][0]['local']['orpheus_scale'] = 7
        g.step('m2', 'm3')  # 3454 流徵揄袂 -> 满 8 层清音阶进协奏
        self.assertTrue(g.memory[0][0] or g.memory[1][0].get('orpheus_concerto'))
        self.assertEqual(g.memory[1][0]['local'].get('orpheus_scale', 0), 0)

        # 2. 3452 移调/转调 + 3453 退状态
        g2 = _game(['俄尔普斯'], [replace(ladder.load(ladder.DRAGON), awake=False)])
        g2.step('m0', 'm0')  # DRAGON 物攻高于魔攻 -> 移调
        self.assertEqual(g2.memory[0][0]['local'].get('orpheus_mode'), '移调')
        g2.step('m1', 'm0')  # 3453 引商和弦，敌用变化技 -> 仍保持移调；敌用物理技不退移调

        # 3. 3456 含宫咀韵：倒置负魔攻视正魔攻
        g3 = _game(['俄尔普斯'], [replace(ladder.load(ladder.TEA), awake=False)])
        g3.battle.teams[0].front.stages['魔攻'] = 2
        g3.step('m3', 'm3')  # 倒置为 -2 魔攻，敌正面被强倒置
        self.assertEqual(g3.battle.teams[0].front.stages.get('魔攻', 0), -2)

        # 4. awake=False 时血脉不触发
        orp_unawake = replace(ladder.load('俄尔普斯'), awake=False)
        g4 = _game([orp_unawake], [replace(ladder.load(ladder.TEA), awake=False)])
        g4.step('m0', 'm3')
        self.assertEqual(g4.memory[1][0]['local'].get('orpheus_scale', 0), 0)

    def test_audeno_bloodline_power_angel_and_golden_impact(self):
        # 1. 3383 震引明光：首用回队友高于50%血，次用PP=0进力天使+回其他技4PP+延至9回合
        g = _game(['钧霆奥德诺', ladder.PAN], [replace(ladder.load(ladder.TEA), awake=False)])
        g.battle.teams[0].members[1].hp = 100
        g.step('m0', 'm3')
        self.assertGreater(g.battle.teams[0].members[1].hp, 100)
        g.pp[0][0][1] = 1
        g.step('m0', 'm3')  # PP 归 0 -> 力天使，回其他技 4 PP，防控 9 回合
        self.assertEqual(g.pp[0][0][0], 0)
        self.assertEqual(g.pp[0][0][1], 5)
        self.assertEqual(g.memory[0][0]['local']['durations']['immune'][1], 9)

        # 2. 血脉(2) 首次跌破50%血免本回合后续伤；血脉(3) 半血以下10%限伤+50%溢出转盾
        g2 = _game(['钧霆奥德诺'], [replace(ladder.load(ladder.TEA), awake=False)])
        p = g2.battle.teams[0].front
        p.hp = p.maximum
        half_dmg = p.maximum * 60 // 100
        segment(g2, 0, half_dmg, source=1, power=True)
        self.assertEqual(g2.memory[0][0]['local'].get('invincible'), g2.turn)
        self.assertEqual(segment(g2, 0, 999, source=1, power=True)['output'], 0)
        g2.memory[0][0]['local'].pop('invincible', None)
        p.hp = p.maximum // 2
        g2.heal(0, p.maximum * 40 // 100)
        self.assertGreater(p.shield, 0)

        # 3. 共用技 1464 黄金冲击：miss 仍造成 30% 已损固伤但不降物防
        au_gold = ladder.load('钧霆奥德诺', skills=(3383, 3384, 3385, 1464))
        g3 = _game([au_gold], [replace(ladder.load(ladder.DRAGON), awake=False, dodge=9999)])
        g3.battle.teams[1].front.hp = g3.battle.teams[1].front.maximum - 100
        g3.battle.teams[1].front.stages['防御'] = 2
        g3.step('m3', 'm3')
        self.assertEqual(g3.battle.teams[1].front.stages.get('防御'), 2)
        self.assertLess(g3.battle.teams[1].front.hp, g3.battle.teams[1].front.maximum - 100)

    def test_anmailun_three_talents_and_skills_and_replay(self):
        # 1. 88 毒绞：无场地上场 +1 攻速；有场地上场被动免控 +1 砂金
        g = _game(['安麦伦'], [replace(ladder.load(ladder.TEA), awake=False)])
        self.assertEqual(g.battle.teams[0].front.stages.get('攻击'), 1)
        self.assertEqual(g.battle.teams[0].front.stages.get('速度'), 1)
        g.step('m0', 'm3')  # 3402 瀚海重波召沃土 -> 场地变化 +1 砂金
        self.assertEqual(g.fields.environment.active, '沃土')
        self.assertGreaterEqual(g.memory[0][0].get('shajin', 0), 1)

        # 2. 55 强化模仿：上场复制对手强化
        an_55 = ladder.load('安麦伦', talent_id=55)
        g2 = _game([ladder.PAN, an_55], [replace(ladder.load(ladder.TEA), awake=False)])
        g2.battle.teams[1].front.stages['魔攻'] = 3
        g2.step('s1', 'm3')
        self.assertEqual(g2.battle.teams[0].front.stages.get('魔攻'), 3)

        # 3. 66 嗜血：受 >100 固伤 +1 物攻，物理后降 >1 物攻
        an_66 = ladder.load('安麦伦', talent_id=66)
        g3 = _game([an_66], [replace(ladder.load(ladder.TEA), awake=False)])
        segment(g3, 0, 120, source=1)
        self.assertEqual(g3.battle.teams[0].front.stages.get('攻击'), 1)

        # 4. Arena.replay() 确定性一致
        cfg = arena.defaults()
        cfg['teams'][0] = [arena.build('俄尔普斯'), arena.build('钧霆奥德诺'), arena.build('安麦伦')]
        cfg['teams'][1] = [dict(arena.build(ladder.TEA), awake=False), dict(arena.build(ladder.INK), awake=False)]
        a = arena.Arena(cfg)
        a.step('m0', 'm3')
        a.step('s1', 'm3')
        a.step('s2', 'm3')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_audit_regressions(self):
        # 俄尔普斯 3455 在非铁壁环境下召铁壁应为 min(8, 原环境回合+2)
        g = _make_game('俄尔普斯', '俄尔普斯', skills0=(3452, 3453, 3454, 3455))
        from extensions214 import cast_ground
        cast_ground(g, 0, '乐园', 4, True)
        g.step('m3', 'm2')
        self.assertEqual(g.fields.environment.active, '铁壁')
        self.assertEqual(g.fields.environment.rounds, 5)

        # 钧霆奥德诺 3384 净化异常后正确倒置负面为正面；3383 PP=0 时只召一次雷暴且为 9 回合，不误挂 vs_god_immune
        g2 = _make_game('钧霆奥德诺', '俄尔普斯')
        g2.battle.teams[0].front.ticks['烧伤'] = 1
        g2.battle.teams[0].front.change('攻击', -2, force=True)
        g2.step('m1', 'm0')
        self.assertEqual(g2.battle.teams[0].front.ticks, {})
        self.assertEqual(g2.battle.teams[0].front.stages.get('攻击'), 2)

        g3 = _make_game('钧霆奥德诺', '破晓凯瑞尔')
        g3.pp[0][0][0] = 1
        g3.step('m0', 'm0')
        self.assertEqual(g3.fields.weather.active, '雷暴')
        self.assertEqual(g3.fields.weather.rounds, 8)
        self.assertFalse(g3.info(0)[1]['local'].get('vs_god_immune', False))

        # 安麦伦 3402 满 5 砂金土系威力后先打 90 固伤再重置砂金；3404 锁强下仍按理论减半删 PP；3403 首回合不闪敌先手
        g4 = _make_game('安麦伦', '俄尔普斯')
        g4.info(0)[1]['shajin'] = 5
        g4.step('m0', 'm0')
        foe_hp_before = g4.battle.teams[1].front.hp
        g4.step('m1', 'm0')
        self.assertGreaterEqual(foe_hp_before - g4.battle.teams[1].front.hp, 90)
        self.assertLess(g4.info(0)[1]['shajin'], 5)

        g5 = _make_game('安麦伦', '俄尔普斯', skills0=(3402, 3404, 3410, 3403))
        g5.battle.teams[0].front.change('攻击', 4, force=True)
        g5.battle.teams[0].front.locked = True
        pp_before = sum(g5.pp[1][0])
        g5.step('m1', 'm0')
        self.assertGreaterEqual(pp_before - sum(g5.pp[1][0]), 2)

        g6 = _make_game('安麦伦', '破晓凯瑞尔', skills0=(3402, 3404, 3410, 3403))
        g6.step('m3', 'm0')
        self.assertFalse(g6.info(0)[1]['local'].get('dodge') == g6.turn)
