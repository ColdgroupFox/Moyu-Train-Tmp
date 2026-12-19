"""塞勒姆（4 魔力值·冰系·咏叹调 / 宣叙调）专项单元测试。"""
import sys
import unittest
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import arena
import ladder
from extensions214 import adjust_board, cast_ground
from segments import segment


def _spec(item, **kw):
    return ladder.load(item, **kw) if isinstance(item, str) else item


def _game(left, right, *, seed=13):
    return ladder.LadderGame([[_spec(x) for x in left], [_spec(x) for x in right]], seed=seed)


class SalemTests(unittest.TestCase):
    def test_innate_immunities_and_unawake_separation(self):
        salem = replace(ladder.load('塞勒姆', talent_id=118), awake=False)
        g = _game([salem], [ladder.PAN])
        for st in ('睡眠', '恐惧', '麻醉', '束缚', '诅咒'):
            self.assertEqual(g.apply_status(0, st, source=1), '免疫')
        # 未觉醒：主动变化技不召星云，但瑶阶惊鸿 80 段减与 6 回合免控仍生效
        g.step('m0', 'm3')
        self.assertEqual(g.fields.weather.active, '')
        self.assertTrue(g.immune(0, '迷惑'))
        r = segment(g, 0, 100, source=1, power=False)
        self.assertEqual(r['hp_loss'], 20)

    def test_aria_melody_songs_nebula_god_effective_and_charm_ceiling(self):
        # 咏叹调(118)：主动变化技召星云6回合、天气替换+1旋律、天气清除直接唱1歌、3旋律转1歌置速度1级
        g = _game([ladder.load('塞勒姆', talent_id=118)], [replace(ladder.load('海芙约忒', talent_id=46), awake=False)])
        g.step('m0', 'm3')  # 瑶阶惊鸿 -> 召星云
        self.assertEqual(g.fields.weather.active, '星云')
        cast_ground(g, 1, '阴雨', 4, False)  # 替换天气 -> +1旋律
        self.assertEqual(g.memory[0][0]['melody'], 1)
        adjust_board(g, '天气', -999)  # 清除天气 -> 直接唱1歌
        self.assertEqual(g.memory[0][0]['songs'], 1)

        # 累计 3 旋律并在主动用招时转换唱1歌 + 速度置1级
        g.memory[0][0]['melody'] = 3
        g.battle.teams[0].front.stages['速度'] = -2
        g.step('m0', 'm3')
        self.assertEqual(g.memory[0][0]['songs'], 2)
        self.assertEqual(g.battle.teams[0].front.stages['速度'], 1)

        # 连续在场 3 自然回合永久魅惑，且魅惑压血限 85%
        g.battle.teams[0].front.hp = g.battle.teams[0].front.maximum
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
        g.step('m0', 'm3')
        self.assertIn(0, g.memory[0][0].get('charmed_targets', []))
        foe = g.battle.teams[1].front
        foe.hp = 100
        g.heal(1, 9999)
        self.assertEqual(foe.hp, foe.maximum * 85 // 100)

        # 星云天气下咏叹调塞勒姆打神水系(海芙约忒)：冰打神水原 1/2 经星云反转为 2 倍克制，且双方克制伤 -25%
        g.battle.teams[0].front.hp = g.battle.teams[0].front.maximum
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
        g.step('m3', 'm3')  # 宣叙凝华(冰) 打 海芙约忒(神水)
        calc = [e for e in g.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertEqual(calc['relation'], '2')

    def test_recitative_melody_env_clear_and_deny_effective(self):
        # 宣叙调(119)：无天气主动用变化技(+2旋律)或威力技(+1旋律)、环境清除直接唱1歌、5旋律转1歌
        g = _game([ladder.load('塞勒姆', talent_id=119)], [replace(ladder.load(ladder.DRAGON), awake=False)])
        g.step('m0', 'm3')  # 无天气无环境用变化技 -> +2旋律
        self.assertEqual(g.memory[0][0]['melody'], 2)
        cast_ground(g, 1, '铁壁', 4, False)
        adjust_board(g, '环境', -999)  # 清除环境 -> 直接唱1歌
        self.assertEqual(g.memory[0][0]['songs'], 1)

        # 被魅惑的对手无法对宣叙调塞勒姆造成克制（用火系技能打冰系塞勒姆，原本2倍压成1倍）
        g.memory[0][0]['charmed_targets'] = [0]
        g2 = _game(
            [ladder.load('塞勒姆', talent_id=119)],
            [replace(ladder.load('圣湮伊莱娜'), awake=False)],
        )
        g2.memory[0][0]['charmed_targets'] = [0]
        g2.step('m0', 'm3')  # 圣湮伊莱娜 m3 烬灭响绝(火系) 打 塞勒姆(冰系)
        foe_ev = [e for e in g2.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 1][0]['detail']
        self.assertEqual(foe_ev['relation'], '1')

    def test_skills_yaojie_xuanhua_liuyun_yingkong_xuannv_and_replay(self):
        # 1. 瑶阶惊鸿 3 歌不被抵抗 + 璇花点韶 0 歌解魅惑唱 1 歌回全技 2PP + 记录技先手减半
        cfg = arena.defaults()
        cfg['seed'] = 21
        cfg['teams'] = [
            [dict(arena.build('塞勒姆'), talent_id=118)],
            [dict(arena.build(ladder.PAN), awake=False)],
        ]
        a = arena.Arena(cfg)
        a.game.memory[0][0]['charmed_targets'] = [0]
        a.game.pp[0][0] = [4, 6, 10, 10]
        a.step('m1', 'm0')  # 璇花点韶：0歌解魅惑唱1歌，全技+2PP，记录潘多拉 m0(先手15)
        self.assertEqual(a.game.memory[0][0]['songs'], 1)
        self.assertNotIn(0, a.game.memory[0][0]['charmed_targets'])
        self.assertEqual(a.game.pp[0][0][0], 6)
        self.assertEqual(a.game.final_priority(1, a.game.info(1)[0].skills[0]), 8)  # 15 减半向上取整 = 8

        # 2. 流云天籁：重置自身强化并后段 35% 固伤回血、先手回空PP召冰雹
        salem_liuyun = ladder.load('塞勒姆', talent_id=118, skills=(3810, 3812, 3813, 3814))
        g = _game([salem_liuyun], [replace(ladder.load(ladder.DRAGON), awake=False)])
        g.battle.teams[0].front.stages['魔攻'] = 2
        g.battle.teams[0].front.stages['速度'] = 6
        g.pp[0][0][3] = 0
        g.step('m1', 'm3')
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻', 0), 0)
        self.assertEqual(g.pp[0][0][3], 1)
        self.assertEqual(g.fields.weather.active, '冰雹')

        # 3. 萦空咏叹攻魅惑回瑶阶 1PP 并额外 2 回合，Arena.replay 一致性
        rec = a.record()
        a2 = arena.Arena.replay(rec)
        self.assertEqual(a2.observe()['battle'], a.observe()['battle'])

    def test_salem_audit_fixes(self):
        # 1. 璇花点韶 0 歌解除魅惑后，当回合末对手保持未魅惑（不会立刻重新魅惑）
        g = _game([ladder.load('塞勒姆', talent_id=118)], [replace(ladder.load(ladder.PAN), awake=False)])
        g.memory[0][0]['charmed_targets'] = [0]
        g.memory[0][0]['local']['foe_stay_slot'] = 0
        g.memory[0][0]['local']['foe_stay_turns'] = 3
        g.step('m1', 'm3')
        self.assertNotIn(0, g.memory[0][0].get('charmed_targets', []))

        # 2. 摸鱼 BloodRules：直接锁定不同于提前清除，不额外唱歌。
        cast_ground(g, 0, '星云', 4, False)
        cast_ground(g, 1, '锁定', 4, False, force=True)
        self.assertEqual(g.memory[0][0]['songs'], 1)

        g2 = _game([ladder.load('塞勒姆', talent_id=119)], [replace(ladder.load(ladder.PAN), awake=False)])
        cast_ground(g2, 0, '铁壁', 4, False)
        cast_ground(g2, 1, '锁定', 4, False, force=True)
        self.assertEqual(g2.memory[0][0].get('songs', 0), 0)

        # 3. 咏叹调星云下 0 歌即可反转神系抵抗：冰打神火(诺格佩勒)=2、打神草=1，水打神草=2、打神火=1
        g3 = _game([ladder.load('塞勒姆', talent_id=118)], [replace(ladder.load('诺格佩勒'), awake=False)])
        g3.memory[1][0]['local']['immune'] = 99
        g3.memory[1][0]['local']['durations'] = {'immune': [0, 99, 1]}
        cast_ground(g3, 0, '星云', 6, False)
        g3.step('m3', 'm3')
        ev_0 = [e for e in g3.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertEqual(ev_0['relation'], '2')

        g3.memory[0][0]['songs'] = 1
        g3.battle.teams[1].front.hp = g3.battle.teams[1].front.maximum
        g3.step('m3', 'm3')  # 宣叙凝华(冰) 打 神火 -> 2
        ev_ice_fire = [e for e in g3.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertEqual(ev_ice_fire['relation'], '2')

        g3.battle.teams[1].front.hp = g3.battle.teams[1].front.maximum
        g3.step('m2', 'm3')  # 萦空咏叹(水) 打 神火 -> 1
        ev_water_fire = [e for e in g3.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertEqual(ev_water_fire['relation'], '1')

        g3_grass = _game([ladder.load('塞勒姆', talent_id=118)], [replace(ladder.load('弥迹辛西娅'), awake=False)])
        g3_grass.memory[1][0]['local']['immune'] = 99
        g3_grass.memory[1][0]['local']['durations'] = {'immune': [0, 99, 1]}
        cast_ground(g3_grass, 0, '星云', 6, False)
        g3_grass.memory[0][0]['songs'] = 1
        g3_grass.step('m3', 'm3')  # 冰 打 神草 -> 1
        ev_ice_grass = [e for e in g3_grass.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertEqual(ev_ice_grass['relation'], '1')
        g3_grass.battle.teams[1].front.hp = g3_grass.battle.teams[1].front.maximum
        g3_grass.step('m2', 'm3')  # 水 打 神草 -> 2
        ev_water_grass = [e for e in g3_grass.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertEqual(ev_water_grass['relation'], '2')

        # 3b. 非神系仍按正常星云反转（如光系保持 1 倍，不因 3 歌变 2 倍）
        g3_light = _game([ladder.load('塞勒姆', talent_id=118)], [replace(ladder.load('破晓凯瑞尔'), awake=False)])
        cast_ground(g3_light, 0, '星云', 6, False)
        g3_light.memory[0][0]['songs'] = 3
        g3_light.step('m3', 'm3')
        ev_light = [e for e in g3_light.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertEqual(ev_light['relation'], '1')

        # 4. 流云天籁被抵抗后若下次主动威力技 miss，liuyun_resist_armed 清空不泄漏
        g4 = _game([ladder.load('塞勒姆', talent_id=118, skills=(3810, 3812, 3813, 3814))], [replace(ladder.load(ladder.PAN), awake=False)])
        g4.memory[0][0]['local']['liuyun_resist_next'] = True
        g4.memory[0][0]['blind'] = {'2': 1}
        g4.step('m2', 'm3')  # 萦空咏叹 miss
        self.assertFalse(g4.memory[0][0]['local'].get('liuyun_resist_armed'))

        # 5. 旋律转歌强置速度 1 级（即使有负面免疫）
        g5 = _game([ladder.load('塞勒姆', talent_id=118)], [replace(ladder.load(ladder.PAN), awake=False)])
        g5.battle.teams[0].front.stages['速度'] = 3
        g5.battle.teams[0].front.immune_down = True
        g5.memory[0][0]['melody'] = 3
        g5.step('m0', 'm3')
        self.assertEqual(g5.battle.teams[0].front.stages.get('速度'), 1)

        # 6. 咏叹调阴雨下用瑶阶惊鸿：先召星云得 1 旋律再按该旋律回血，满 3 旋律时技能结束后转歌
        g6 = _game([ladder.load('塞勒姆', talent_id=118)], [replace(ladder.load(ladder.PAN), awake=False)])
        cast_ground(g6, 1, '阴雨', 4, False)
        g6.battle.teams[0].front.hp = 100
        g6.step('m0', 'm0')  # melody 0 -> 1, 回血 60% * 1.05
        expected_1 = 100 + (g6.battle.teams[0].front.maximum * 60 // 100) * 105 // 100
        self.assertEqual(g6.battle.teams[0].front.hp, expected_1)
        self.assertEqual(g6.memory[0][0]['melody'], 1)

        cast_ground(g6, 1, '阴雨', 4, False)
        g6.memory[0][0]['melody'] = 2
        g6.battle.teams[0].front.hp = 100
        g6.step('m0', 'm0')  # melody 2 -> 3, 先按 3 旋律回血 60% * 1.15，技能结束后转 1 歌、速度置 1、真实回血 +1
        expected_3 = 100 + (g6.battle.teams[0].front.maximum * 60 // 100) * 115 // 100 + 1
        self.assertEqual(g6.battle.teams[0].front.hp, expected_3)
        self.assertEqual(g6.memory[0][0]['songs'], 1)
        self.assertEqual(g6.battle.teams[0].front.stages.get('速度'), 1)

        # 7. yaojie_next_nebula 在威力前召星云凑齐 3 旋律时，当回合末立即转歌
        g7 = _game([ladder.load('塞勒姆', talent_id=118)], [replace(ladder.load(ladder.PAN), awake=False)])
        cast_ground(g7, 1, '阴雨', 4, False)
        g7.memory[0][0]['melody'] = 2
        g7.memory[0][0]['local']['yaojie_next_nebula'] = True
        g7.step('m2', 'm3')
        self.assertEqual(g7.fields.weather.active, '星云')
        self.assertEqual(g7.memory[0][0]['songs'], 1)


if __name__ == '__main__':
    unittest.main()
