import unittest
from dataclasses import replace
import ladder
from extensions214 import cast_ground
from rules28 import Board, ground, project
from segments import segment


def _load(name, *, skills=None, awake=True):
    pet = ladder.load(name, skills=skills)
    return pet if awake else replace(pet, awake=False)


def _make_game(name0, name1, *, skills0=None, skills1=None, team0=None, team1=None, awake0=True, awake1=True, seed=1):
    t0 = team0 if team0 is not None else [_load(name0, skills=skills0, awake=awake0)]
    t1 = team1 if team1 is not None else [_load(name1, skills=skills1, awake=awake1)]
    return ladder.LadderGame((t0, t1), seed=seed)


class Audit3CostBatch4Tests(unittest.TestCase):
    def test_yunjuyaolu_unawake_riyue_last_turn_lock_and_confusion(self):
        # 未觉醒通灵不免控
        g = _make_game('云举瑶鹿', '俄尔普斯', awake0=False)
        g.info(0)[1]['tongling'] = True
        self.assertFalse(g.immune(0, '恐惧'))

        # 日月齐光末回合先手仍触发 30% 减疗
        g2 = _make_game('云举瑶鹿', '俄尔普斯')
        g2.info(0)[1]['local']['riyue'] = g2.turn + 1
        g2.battle.teams[1].front.hp = 100
        from unittest.mock import patch
        target = type(g2.battle.teams[1].front)
        seen = []
        original = target.modify
        def track(p, source, op, key, amount, duration):
            if op == '减疗':
                seen.append((source, amount, duration))
            return original(p, source, op, key, amount, duration)
        with patch.object(target, 'modify',track):
            g2.step('m0', 'm3')
        self.assertIn(('0/0/2855', 30, 1), seen)
        self.assertFalse(g2.battle.teams[1].front.rates('减疗'))

        # 华采若英强置魔攻穿透锁强
        g3 = _make_game('云举瑶鹿', '俄尔普斯')
        g3.battle.teams[0].lock_stage('魔攻', duration=3)
        g3.battle.teams[0].front.stages['魔攻'] = 4
        g3.step('m2', 'm0')
        self.assertEqual(g3.battle.teams[0].front.stages.get('魔攻', 0), 1)

        # 混乱不会对自身打敌方固伤（不会双重自伤致死）
        g4 = _make_game('云举瑶鹿', '俄尔普斯')
        g4.battle.teams[0].front.ticks['混乱'] = 2
        g4.battle.teams[0].front.hp = 120
        hp_before = g4.battle.teams[0].front.hp
        g4.rng.randint = lambda a, b: 100
        g4.rng.random = lambda: 0.0
        g4.step('m2', 'm0')
        self.assertGreater(g4.battle.teams[0].front.hp, 0)
        self.assertLessEqual(hp_before - g4.battle.teams[0].front.hp, 120)

    def test_huangming_unawake_sustain_weak_and_confusion(self):
        # 未觉醒墟之气不免控
        g = _make_game('煌明火王', '俄尔普斯', awake0=False)
        g.info(0)[1]['xuzhiqi'] = 6
        self.assertFalse(g.immune(0, '恐惧'))

        # 覆云摇岳末回合仍净负并降敌回血
        g2 = _make_game('煌明火王', '俄尔普斯')
        g2.info(0)[1]['local']['fuyun'] = g2.turn
        g2.info(0)[1]['local']['fuyun_foe_down'] = 30
        g2.battle.teams[0].front.change('攻击', -1, force=True)
        g2.step('m0', 'm3')
        self.assertEqual(g2.battle.teams[0].front.stages.get('攻击', 0), 0)

        # 折锐虚弱过期后延迟换下不会复活
        g3 = _make_game('煌明火王', '俄尔普斯',
                        team0=[ladder.load('煌明火王'), ladder.load('俄尔普斯')])
        g3.info(0)[1]['local']['zherui_weak_timer'] = g3.turn - 1
        g3.info(0)[1]['local']['zherui_weak_target'] = [1, 0]
        g3.info(1)[1]['local']['zherui_weak'] = [30, g3.turn - 1]
        g3.step('s1', 'm0')
        self.assertEqual(g3.info(1)[1]['local']['zherui_weak'][1], g3.turn - 2)

        # 折锐混乱不会对自己打 999
        g4 = _make_game('煌明火王', '俄尔普斯')
        g4.battle.teams[0].front.ticks['混乱'] = 2
        g4.rng.random = lambda: 0.0
        g4.step('m2', 'm0')
        self.assertGreater(g4.battle.teams[0].front.hp, 0)

    def test_mech_dragon_unawake_cleanse_clear_and_confusion(self):
        # 未觉醒无变化技不免控
        g = _make_game('噬元械龙', '俄尔普斯', skills0=(2638, 2639, 2640, 2195), awake0=False)
        self.assertFalse(g.immune(0, '恐惧'))

        # 电浆雨尊重 no_cleanse_dot，且清场不清锁定
        g2 = _make_game('噬元械龙', '俄尔普斯')
        g2.battle.teams[0].front.defence['no_cleanse_dot'] = True
        g2.battle.teams[0].front.ticks['烧伤'] = 1
        g2.battle.teams[0].front.ticks['束缚'] = 1
        g2.step('m0', 'm3')
        self.assertIn('烧伤', g2.battle.teams[0].front.ticks)
        self.assertNotIn('束缚', g2.battle.teams[0].front.ticks)

        # 融毁光混乱不打自己 999
        g3 = _make_game('噬元械龙', '俄尔普斯')
        g3.battle.teams[0].front.ticks['混乱'] = 2
        g3.rng.random = lambda: 0.0
        g3.step('m2', 'm0')
        self.assertGreater(g3.battle.teams[0].front.hp, 0)

        # 电磁涡轮首回合 c.last=None 召唤失败不报错
        g4 = _make_game('噬元械龙', '俄尔普斯')
        cast_ground(g4, True, '铁壁', 6, True)
        g4.step('m3', 'm0')

    def test_shelly_unawake_jinyu_chuxing_and_weak(self):
        # 未觉醒上场不获护盾
        g = _make_game('雪莉再生机', '俄尔普斯', awake0=False)
        self.assertEqual(g.battle.teams[0].front.shield, 0)

        # 金玉之锻后手首回合锁魔攻不会卡死次回合魔攻重获
        g2 = _make_game('雪莉再生机', '俄尔普斯')
        g2.battle.teams[0].front.change('魔攻', 2, force=True)
        g2.step('m2', 'm0')
        g2.step(g2.legal(0)[0], 'm0')
        self.assertGreater(g2.battle.teams[0].front.stages.get('魔攻', 0), 0)

        # 吹星落雨暴走强置 1 魔攻穿透锁强
        g3 = _make_game('雪莉再生机', '俄尔普斯')
        g3.info(0)[1]['local']['shelly_overdrive'] = g3.turn + 2
        g3.battle.teams[0].lock_stage('魔攻', duration=3)
        g3.battle.teams[0].front.stages['魔攻'] = 4
        g3.step('m1', 'm0')
        self.assertEqual(g3.battle.teams[0].front.stages.get('魔攻', 0), 1)

        # 翳月虚弱过期后延迟换下不复活
        g4 = _make_game('雪莉再生机', '俄尔普斯',
                        team0=[ladder.load('雪莉再生机'), ladder.load('俄尔普斯')])
        g4.info(0)[1]['local']['yiyue_weak_timer'] = g4.turn - 1
        g4.info(0)[1]['local']['yiyue_weak_target'] = [1, 0]
        g4.info(1)[1]['local']['yiyue_weak'] = [40, g4.turn - 1, 0, 0]
        g4.step('s1', 'm0')
        self.assertEqual(g4.info(1)[1]['local']['yiyue_weak'][1], g4.turn - 2)

    def test_wing_king_field_cleanse_and_cenglan_confusion(self):
        # 虹起烟霄清除非疾风天气
        g = _make_game('凌羽圣翼王', '俄尔普斯')
        cast_ground(g, True, '暴晒', 5, True)
        self.assertEqual(g.fields.weather.active, '暴晒')
        g.step('m2', 'm0')
        self.assertEqual(g.fields.weather.active, '')

        # 行空驭气尊重 no_cleanse_dot
        g2 = _make_game('凌羽圣翼王', '俄尔普斯')
        g2.battle.teams[0].front.defence['no_cleanse_dot'] = True
        g2.battle.teams[0].front.ticks['烧伤'] = 1
        g2.step('m0', 'm3')
        self.assertIn('烧伤', g2.battle.teams[0].front.ticks)

        # 层岚风切混乱不给自己叠层岚或删自己 PP
        g3 = _make_game('凌羽圣翼王', '俄尔普斯', skills0=(2570, 2573, 2571, 2483))
        g3.battle.teams[0].front.ticks['混乱'] = 2
        g3.rng.random = lambda: 0.0
        g3.step('m3', 'm0')
        self.assertEqual(g3.info(0)[1].get('cenglan', 0), 0)
        self.assertEqual(g3.info(1)[1].get('cenglan', 0), 1)

    def test_phoenix_unawake_sustain_auto_revive_and_expire(self):
        # 未觉醒主动换上不加 30 镜影
        g = _make_game('乾镜双凤', '俄尔普斯',
                       team0=[_load('俄尔普斯'), _load('乾镜双凤', awake=False)])
        g.step('s1', 'm0')
        self.assertEqual(g.info(0)[1].get('mirror', 0), 0)

        # PP 全空且 selected 非 None 时受敌伤仍触发主动复生
        g2 = _make_game('乾镜双凤', '俄尔普斯')
        g2.info(0)[1]['mirror'] = 120
        for idx in range(len(g2.pp[0][0])):
            g2.pp[0][0][idx] = 0
        g2.selected[0] = 0
        segment(g2, 0, 50, source=1, power=True, skill_element='石', enemy_skill=True)
        self.assertEqual(g2.info(0)[1]['mirror_revives'], 1)
        self.assertGreater(g2.battle.teams[0].front.hp, 1)

        # 昏镜免疫回 PP 到期时排除 2565 自身槽位
        g3 = _make_game('乾镜双凤', '俄尔普斯')
        g3.pp[0][0] = [1, 1, 1, 1]
        g3.info(0)[1]['local']['durations'] = {'hunjing_next_restore': [0, 1, g3.turn - 1]}
        g3.step('m1', 'm0')
        self.assertEqual(g3.pp[0][0][3], 1)
        self.assertEqual(g3.pp[0][0][0], 2)


if __name__ == '__main__':
    unittest.main()
