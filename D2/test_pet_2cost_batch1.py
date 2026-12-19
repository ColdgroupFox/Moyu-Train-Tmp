"""2 费宠物第 1 批（审判者霜刺、姝绒、帽兜小玉、圣萌王者·金冕、玄光锦瑶·昭愿）专项回归测试。"""
from pathlib import Path
import sys
from unittest import TestCase

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import arena  # noqa: E402
import ladder  # noqa: E402


class TwoCostBatch1Tests(TestCase):
    def _game(self, left_specs, right_specs, *, seed=1):
        return ladder.LadderGame([left_specs, right_specs], seed=seed)

    def test_frost_thorn_skills_and_bloodline(self):
        # 1. 首招变化获剑意、开伪防控免控并召曙光；4003 负面减半与定额减疗
        ft = ladder.load('审判者霜刺')
        foe = ladder.load('帽兜小玉')
        g = self._game([ft], [foe], seed=1)
        g.step('m0', 'm0')
        self.assertGreaterEqual(g.info(0)[1]['local'].get('jianyi', 0), 1)
        self.assertGreaterEqual(g.info(0)[1]['local'].get('immune', -1), g.turn)
        self.assertEqual(g.fields.weather.active, '曙光')

        # 2. 4003 剑意裁芒：4 回合内自身持剑意负面减半（-1 变 0）
        g.step('m1', 'm1')
        self.assertGreaterEqual(g.info(0)[1]['local'].get('jianyicm_4', -1), g.turn)
        res = g.battle.teams[0].front.change('攻击', -1)
        self.assertEqual(res['new'], res['old'])

        # 3. 4004 镇煞折锐：抓 >=12 速触发第 3 回合连发并补较少标记
        g2 = self._game([ladder.load('审判者霜刺')], [ladder.load('帽兜小玉', skills=(3983, 3984, 3985, 3986))], seed=2)
        g2.step('m2', 'm0')
        self.assertGreaterEqual(g2.info(1)[1].get('jianqi', 0), 1)
        self.assertTrue(g2.info(0)[1]['local'].get('zhensha_extra'))

    def test_shurong_photos_and_goutu(self):
        sr = ladder.load('姝绒')
        foe = ladder.load('帽兜小玉')
        g = self._game([sr], [foe], seed=3)
        g.step('m0', 'm0')
        self.assertEqual(len(g.memory[0][0].get('perfect_photos', ())), 1)
        self.assertEqual(g.info(0)[1]['local'].get('paper'), 9)
        g.step('m1', 'm1')
        self.assertEqual(len(g.memory[0][0].get('perfect_photos', ())), 2)
        # 构图限伤 200
        from pets import get_plugin
        _, cap = get_plugin('姝绒').on_segment_after_merge(g, 0, g.info(0)[0], g.info(0)[1], 500, None)
        self.assertEqual(cap, 200)

    def test_maodou_xiaoyu_clothes_and_skills(self):
        md = ladder.load('帽兜小玉', ev=(0, 0, 0, 0, 0, 252))
        foe = ladder.load('圣萌王者·金冕')
        g = self._game([md], [foe], seed=4)
        g.step('m0', 'm0')
        self.assertEqual(g.fields.weather.active, '冰雹')
        g.step('m1', 'm1')
        self.assertIn('帽子', g.info(1)[1].get('maodou_clothes', ()))
        self.assertEqual(g.info(0)[1]['local'].get('peiding_total'), 3)

    def test_holy_cute_gold_branches(self):
        # 物防 >= 魔防分支与克制萌系降威降攻
        hc = ladder.load('圣萌王者·金冕', ev=(0, 0, 252, 0, 0, 0))
        foe = ladder.load('姝绒')
        g = self._game([hc], [foe], seed=5)
        g.battle.teams[0].front.change('攻击', -2)
        g.step('m0', 'm0')
        self.assertEqual(g.fields.environment.active, '乐园')
        self.assertGreater(g.battle.teams[0].front.stages.get('攻击', 0), 0)

        # 3898 橙皮陷阱 2 回合后引爆
        g2 = self._game([ladder.load('圣萌王者·金冕')], [ladder.load('姝绒')], seed=6)
        g2.step('m2', 'm0')
        self.assertIsNotNone(g2.info(0)[1]['local'].get('chengpi_target'))

    def test_jinyao_zhaoyuan_skills(self):
        jy = ladder.load('玄光锦瑶·昭愿')
        foe = ladder.load('姝绒')
        g = self._game([jy], [foe], seed=7)
        # 3870 在第 0 位（奇数位）优先召唤曙光
        g.step('m0', 'm0')
        self.assertEqual(g.fields.weather.active, '曙光')
        g.step('m1', 'm0')
        self.assertTrue(g.info(0)[1]['local'].get('follow'))

    def test_arena_deterministic_replay(self):
        for name in ('审判者霜刺', '姝绒', '帽兜小玉', '圣萌王者·金冕', '玄光锦瑶·昭愿'):
            with self.subTest(pet=name):
                cfg = arena.defaults()
                cfg['seed'] = 2026
                cfg['teams'][0] = [arena.build(name), arena.build('墨菲斯')]
                cfg['teams'][1] = [arena.build('厄影潘多拉'), arena.build('圣裁战龙王')]
                a = arena.Arena(cfg)
                for _ in range(6):
                    if a.observe()['outcome'] is not None:
                        break
                    a.step(a.legal(0)[0], a.legal(1)[0])
                rec = a.record()
                rep = arena.Arena.replay(rec)
                self.assertEqual(rep.observe()['battle'], a.observe()['battle'])
                self.assertEqual(rep.observe()['pp'], a.observe()['pp'])

    def test_batch1_audit_regressions(self):
        # 1. 姝绒：3968 构图拍到对手技能而非自己，且未满幅时不消耗残影
        sr = ladder.load('姝绒')
        foe = ladder.load('帽兜小玉')
        g = self._game([sr], [foe], seed=101)
        g.step('m0', 'm0')
        self.assertEqual(g.memory[0][0].get('perfect_photos'), [3983])
        g.memory[0][0]['blur_photos'] = 2
        g.step('m2', 'm0')
        self.assertEqual(g.memory[0][0]['blur_photos'], 2)

        # 2. 帽兜小玉：后手 3984 配顶帽子不为对手配帽子
        md = ladder.load('帽兜小玉')
        fast_foe = ladder.load('玄光锦瑶·昭愿', ev=(0, 0, 0, 0, 0, 252))
        g2 = self._game([md], [fast_foe], seed=102)
        g2.step('m1', 'm0')
        self.assertNotIn('帽子', g2.info(1)[1].get('maodou_clothes', ()))

        # 3. 圣萌王者·金冕：魔防 > 物防时 3896 复制敌方正面强化
        hc = ladder.load('圣萌王者·金冕', ev=(0, 0, 0, 0, 252, 0))
        foe3 = ladder.load('姝绒')
        g3 = self._game([hc], [foe3], seed=103)
        g3.battle.teams[1].front.change('魔攻', 2)
        g3.step('m0', 'm0')
        self.assertEqual(g3.battle.teams[0].front.stages.get('魔攻'), 1)
