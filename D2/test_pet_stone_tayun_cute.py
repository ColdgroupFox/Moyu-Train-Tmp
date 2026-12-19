"""混沌石王、踏云蹦影、圣萌王者专项回归测试。"""
from pathlib import Path
import sys
from unittest import TestCase

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import arena  # noqa: E402
import ladder  # noqa: E402


class StoneTayunCuteTests(TestCase):
    def _game(self, left_specs, right_specs, *, seed=1):
        return ladder.LadderGame([left_specs, right_specs], seed=seed)

    def test_chaos_stone_stances_and_suiyan(self):
        p0 = ladder.load('混沌石王', skills=(1838, 1839, 1840, 1842))
        p1 = ladder.load('墨菲斯')
        g = self._game([p0, ladder.load('墨菲斯')], [p1, ladder.load('圣裁战龙王')], seed=5)

        # 初始防御姿态，1838 磐岩坚壁刷满护盾
        g.step('m0', g.legal(1)[-1])
        self.assertGreater(g.battle.teams[0].front.shield, 0)
        self.assertEqual(g.fields.weather.active, '陨石')

        # 1839 裂石摧坚切换至攻击姿态（并终止磐岩）
        g.step('m1', g.legal(1)[-1])
        self.assertLess(g.info(0)[1]['local'].get('panyan', -1), g.turn)
        self.assertGreaterEqual(g.info(0)[1]['local'].get('lieshi', -1), g.turn)
        self.assertEqual(g.battle.teams[0].front.stages.get('速度', 0), 3)

        # 1842 孤壑分疆赋予碎岩标记，自身换下后对手仍受碎岩额外耗 PP
        g.step('m3', g.legal(1)[0])
        self.assertTrue(g.info(1)[1]['local'].get('suiyan_mark'))
        g.step('s1', g.legal(1)[0])
        self.assertTrue(g.info(1)[1]['local'].get('suiyan_mark'))

    def test_tayun_skills_and_tayun_zhuyue(self):
        p0 = ladder.load('踏云蹦影', skills=(1869, 1870, 1871, 1759))
        ally = ladder.load('墨菲斯')
        p1 = ladder.load('墨菲斯')
        g = self._game([p0, ally], [p1], seed=19)

        # 1871 竹影凝弦：+1 魔攻，场下最低血队友回 30% 血与 30% 最大 PP（向上取整）
        g.battle.teams[0].members[1].hp = 100
        g.pp[0][1][1] = 0
        g.step('m2', g.legal(1)[0])
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻', 0), 1)
        self.assertGreater(g.battle.teams[0].members[1].hp, 100)
        self.assertGreater(g.pp[0][1][1], 0)

        # 1759 踏云逐月：无正面强化重置成功/无正面时威力后回血
        g.battle.teams[0].front.hp -= 100
        hp_before = g.battle.teams[0].front.hp
        g.step('m3', g.legal(1)[0])
        self.assertGreater(g.battle.teams[0].front.hp, hp_before)

    def test_holy_cute_trap_and_nanke_dream(self):
        p0 = ladder.load('圣萌王者', skills=(1769, 1771, 1772, 1636))
        p1 = ladder.load('墨菲斯')
        g = self._game([p0], [p1], seed=23)

        # 1771 决胜千里：赋予双方陷阱标记，3 回合后双方仍在场则引爆
        g.step('m1', g.legal(1)[-1])
        self.assertTrue(g.info(0)[1]['local'].get('trap_mark'))
        self.assertTrue(g.info(1)[1]['local'].get('trap_mark'))

        # 1636 南柯一梦：召唤梦境 6 回合
        g.step('m3', g.legal(1)[0])
        self.assertEqual(g.fields.environment.active, '梦境')

    def test_arena_deterministic_replay(self):
        for name in ('混沌石王', '踏云蹦影', '圣萌王者'):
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

    def test_audit_regressions(self):
        # 1. 混沌石王孤壑分疆防御姿态穿透锁强重置正面并删 PP
        stone = ladder.load('混沌石王', skills=(1838, 1839, 1840, 1842))
        foe = ladder.load('踏云蹦影')
        g = self._game([stone], [foe], seed=1)
        g.battle.teams[1].front.change('魔攻', 2)
        g.battle.teams[1].lock_stage('魔攻', duration=3, source='test')
        g.step('m3', 'm0')
        self.assertEqual(g.battle.teams[1].front.stages.get('魔攻', 0), 0)

        # 2. 圣萌王者绝境逢生（魔防 > 物防）在场地锁定时清场失败不误回 PP
        cute = ladder.load('圣萌王者', ev=(0, 0, 0, 0, 252, 0))
        foe2 = ladder.load('混沌石王')
        g2 = self._game([cute], [foe2], seed=2)
        g2.step('m0', 'm0')
        from extensions214 import cast_ground
        cast_ground(g2, 0, '阴雨', 5, True)
        cast_ground(g2, 0, '锁定', 3, True)
        pp_before_0 = g2.pp[0][0][0]
        g2.step('m2', 'm3')
        self.assertEqual(g2.pp[0][0][0], pp_before_0)

        # 3. 圣萌王者决胜千里计入场下阵亡萌系宠物
        cute2 = ladder.load('圣萌王者')
        ally_cute = ladder.load('圣萌王者')
        foe_cute = ladder.load('踏云蹦影')
        g3 = self._game([cute2, ally_cute], [foe_cute], seed=3)
        g3.battle.teams[0].members[1].hp = 0
        g3.step('m1', 'm0')
        self.assertEqual(g3.battle.teams[0].members[1].hp, 0)

        # 4. 圣萌王者绝境逢生（魔防 > 物防）面对不对称假天气不清场且不误回 PP
        cute3 = ladder.load('圣萌王者', ev=(0, 0, 0, 0, 252, 0))
        g4 = self._game([cute3], [ladder.load('踏云蹦影')], seed=4)
        from extensions214 import cast_ground
        cast_ground(g4, 0, '阴雨', 5, True, only=0)
        pp_b = g4.pp[0][0][0]
        g4.step('m2', 'm0')
        self.assertEqual(g4.board.sides[0].name, '阴雨')
        self.assertEqual(g4.pp[0][0][0], pp_b)
