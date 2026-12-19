"""诺格佩勒（4 魔力值·神火系·王权不落）专项单元测试。"""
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


def _game(left, right, *, seed=31):
    return ladder.LadderGame([[_spec(x) for x in left], [_spec(x) for x in right]], seed=seed)


class NogpeleTests(unittest.TestCase):
    def test_innate_curse_immune_and_revive_and_berserk(self):
        g = _game(['诺格佩勒'], [replace(ladder.load(ladder.PAN), awake=False)])
        self.assertEqual(g.apply_status(0, '诅咒', source=1), '免疫')

        # 2682 免删
        g.change_pp(0, -1, slots=[0])
        self.assertEqual(g.pp[0][0][0], 4)

        # 全局首次致死复生回满并重置 2682 PP 为 min(4, max_hp % 10)
        p = g.battle.teams[0].front
        res = segment(g, 0, p.maximum + 50, source=1)
        self.assertEqual(p.hp, p.maximum)
        self.assertTrue(g.memory[0][0].get('revived'))
        self.assertEqual(g.pp[0][0][0], min(4, p.maximum % 10))
        # 本回合后续伤害免疫
        self.assertEqual(segment(g, 0, 100, source=1)['hp_loss'], 0)

        # 清空理智进入狂暴被动免控
        g.change_pp(0, -4, slots=[0], allow_protected=True)
        self.assertEqual(g.apply_status(0, '睡眠', source=1), '免疫')

    def test_qianming_xiting_ruomu_jiangming_jindeng_and_replay(self):
        # 1. 乾明四至连用 3 次清空理智
        g = _game(['诺格佩勒'], [replace(ladder.load(ladder.PAN), awake=False)])
        g.step('m0', 'm3')
        self.assertEqual(g.fields.environment.active, '风林火山')
        self.assertEqual(g.enhanced_field, '风林火山')
        g.step('m0', 'm3')
        g.step('m0', 'm3')
        self.assertEqual(g.pp[0][0][0], 0)

        # 2. 羲庭伏波首回合无环境连续 3 回合
        g2 = _game(['诺格佩勒'], [replace(ladder.load(ladder.PAN), awake=False)])
        g2.step('m1', 'm3')
        self.assertEqual(g2.memory[0][0]['local'].get('xiting_step'), 1)
        g2.step('m1', 'm3')
        self.assertEqual(g2.memory[0][0]['local'].get('xiting_later_immune'), g2.turn)

        # 3. 若木凰仪：暴晒 + 恐惧 + 变化技致盲
        g3 = _game(['诺格佩勒'], [replace(ladder.load(ladder.PAN), awake=False)])
        g3.step('m2', 'm3')
        self.assertEqual(g3.fields.weather.active, '暴晒')

        # 4. 绛明天墟：圣光锁强不算降低物防失败
        g4 = _game(['诺格佩勒'], [replace(ladder.load(ladder.PAN), awake=False)])
        g4.battle.teams[1].lock_stage('防御', holy=True, duration=3)
        g4.step('m3', 'm3')
        self.assertNotEqual(g4.fields.environment.active, '风林火山')

        # 5. Arena.replay 一致性
        cfg = arena.defaults()
        cfg['seed'] = 41
        cfg['teams'] = [
            [arena.build('诺格佩勒')],
            [dict(arena.build(ladder.PAN), awake=False)],
        ]
        a = arena.Arena(cfg)
        a.step('m0', 'm3')
        a.step('m2', 'm3')
        a2 = arena.Arena.replay(a.record())
        self.assertEqual(a2.observe()['battle'], a.observe()['battle'])

    def test_enhanced_field_priority1_shielding_fake_field_and_qianming_sanity(self):
        from effects import Board, Ground
        from timing import pressure_cast

        # 1. 加强暴晒下，火/神火技以第 1 级屏蔽低优先级(3级)双损
        g = _game(['诺格佩勒'], [replace(ladder.load(ladder.PAN), awake=False)])
        g.memory[1][0]['local']['immune'] = 99
        g.memory[1][0]['local']['durations'] = {'immune': [0, 99, 1]}
        g.step('m2', 'm3')  # 若木凰仪 -> 加强暴晒
        # 给诺格佩勒挂上第 3 级双损（不排除神火）
        pressure_cast(g.info(1)[1]['local'], 0, [0, 0], g.turn, 3, 3, '', False)
        before_pp = g.pp[0][0][3]
        g.step('m3', 'm3')  # 绛明天墟(神火) 应只扣 1 PP
        self.assertEqual(before_pp - g.pp[0][0][3], 1)

        # 2. 单侧假暴晒仅对存在暴晒的一侧生效且不随 common_field 为空而被清除
        g2 = _game(['诺格佩勒'], [replace(ladder.load(ladder.PAN), awake=False)])
        g2.memory[1][0]['local']['immune'] = 99
        g2.memory[1][0]['local']['durations'] = {'immune': [0, 99, 1]}
        g2.step('m2', 'm3')
        g2.board = Board((Ground(), Ground('天气', '暴晒', 4)))
        g2.sync_enhanced_fields()
        self.assertEqual(g2.enhanced_fields, ['', '暴晒'])
        foe_pp = g2.pp[1][0][3]
        g2.step('m3', 'm3')  # 对手非火/神火技应双损扣 2 PP
        self.assertEqual(foe_pp - g2.pp[1][0][3], 2)

        # 3. 乾明四至满理智 4 开出时，按理智 4 计算（不触发理智<=2 的其他技 +1 PP）
        g3 = _game(['诺格佩勒'], [replace(ladder.load(ladder.PAN), awake=False)])
        g3.pp[0][0][1] = 5
        g3.step('m0', 'm3')
        self.assertEqual(g3.pp[0][0][1], 5)


if __name__ == '__main__':
    unittest.main()
