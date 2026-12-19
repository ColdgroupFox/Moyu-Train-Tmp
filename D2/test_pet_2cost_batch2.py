"""2 费宠物第 2 批（拂影游侠、瑟雷纳斯、独角金颀、破东风孔明、戟叶蓼）专项回归测试。"""
from pathlib import Path
import sys
from unittest import TestCase

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import arena  # noqa: E402
import ladder  # noqa: E402


class TwoCostBatch2Tests(TestCase):
    def _game(self, left_specs, right_specs, *, seed=1):
        return ladder.LadderGame([left_specs, right_specs], seed=seed)

    def test_fuying_ranger_yin_yang_and_swaps(self):
        fy = ladder.load('拂影游侠')
        foe = ladder.load('破东风孔明')
        g = self._game([fy], [foe], seed=1)
        g.step('m0', 'm0')
        self.assertEqual(g.memory[0][0].get('yang'), 1)
        self.assertEqual(g.memory[0][0].get('yin', 0), 0)
        g.step('m1', 'm1')
        # 第 2 回合到达平衡态 1/1（尚未消耗）
        self.assertEqual(g.memory[0][0].get('yang'), 1)
        self.assertEqual(g.memory[0][0].get('yin'), 1)
        g.step('m0', 'm0')
        # 第 3 回合出招前触发 1 层平衡清零后再加 1 层阳
        self.assertEqual(g.memory[0][0].get('yang'), 1)
        self.assertEqual(g.memory[0][0].get('yin'), 0)
        # 2 层平衡验证：清零后再加 1 层阴，且设置下回合交换先手值
        g2 = self._game([ladder.load('拂影游侠')], [ladder.load('破东风孔明')], seed=2)
        g2.memory[0][0]['yang'] = 2
        g2.memory[0][0]['yin'] = 2
        g2.step('m1', 'm0')
        self.assertEqual(g2.memory[0][0].get('yang'), 0)
        self.assertEqual(g2.memory[0][0].get('yin'), 1)
        self.assertEqual(g2.info(0)[1]['local'].get('swap_priority_turn'), g2.turn + 1)

    def test_selenas_ghost_revive_and_states(self):
        sel = ladder.load('瑟雷纳斯')
        f1 = ladder.load('拂影游侠')
        f2 = ladder.load('戟叶蓼')
        g = self._game([sel], [f1, f2], seed=2)
        g.battle.teams[1].members[1].hp = 0
        g.step('m0', 'm0')
        self.assertEqual(g.battle.teams[0].shared.get('soul_ghost'), [1, 1])
        self.assertEqual(g.battle.teams[1].members[1].hp, g.battle.teams[1].members[1].maximum)

    def test_dujiao_jinqi_lingli_and_fields(self):
        dj = ladder.load('独角金颀')
        foe = ladder.load('拂影游侠')
        g = self._game([dj], [foe], seed=3)
        g.step('m0', 'm1')
        self.assertEqual(g.fields.environment.active, '芬芳')
        self.assertTrue(g.info(0)[1]['local'].get('lingyao_neg_until_pwr'))
        g.step('m2', 'm0')
        self.assertGreater(g.memory[0][0].get('lingli', 0), 0)

    def test_kongming_jiefeng_and_mousuan(self):
        km = ladder.load('破东风孔明')
        ally = ladder.load('戟叶蓼')
        foe = ladder.load('拂影游侠')
        g = self._game([km, ally], [foe], seed=4)
        from extensions214 import cast_ground
        cast_ground(g, 0, '阴雨', 5, True)
        g.step('m0', 'm0')
        self.assertEqual(g.fields.weather.active, '暴晒')
        g.step('s1', 'm0')
        self.assertEqual(g.info(0)[1]['local'].get('entry_first_prio'), 1)

    def test_jiyeliao_switch12_and_qudu(self):
        jy = ladder.load('戟叶蓼')
        ally = ladder.load('破东风孔明')
        foe = ladder.load('破东风孔明')
        g = self._game([jy, ally], [foe], seed=5)
        g.step('m0', 'm0')
        self.assertEqual(g.memory[0][0].get('switch_priority'), 12)
        g.step('m1', 'm1')
        self.assertIn('1', g.info(1)[1]['local'].get('qudu_phys_slots', {}))

    def test_arena_deterministic_replay(self):
        for name in ('拂影游侠', '瑟雷纳斯', '独角金颀', '破东风孔明', '戟叶蓼'):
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

    def test_batch2_audit_regressions(self):
        # 1. 拂影游侠：3837 乾坤倒转阳盛下次威力+30 不被当回合吞掉
        fy = ladder.load('拂影游侠')
        foe = ladder.load('破东风孔明')
        g = self._game([fy], [foe], seed=201)
        g.memory[0][0]['yang'] = 1
        g.step('m1', 'm0')
        self.assertTrue(g.info(0)[1]['local'].get('qiankun_next_up30'))

        # 2. 瑟雷纳斯：3791 囚魂敛雾面对在场幽魂可正常驱逐不报错
        sel = ladder.load('瑟雷纳斯')
        f1 = ladder.load('拂影游侠')
        f2 = ladder.load('戟叶蓼')
        g2 = self._game([sel], [f1, f2], seed=202)
        g2.battle.teams[1].members[1].hp = 0
        g2.step('m0', 'm0')
        g2.step('m0', 's1')
        g2.step('m1', g2.legal(1)[0])
        self.assertEqual(g2.battle.teams[1].active, 0)

        # 3. 破东风孔明：3728 观星在场地锁定时不清场
        km = ladder.load('破东风孔明')
        g3 = self._game([km], [ladder.load('拂影游侠')], seed=203)
        from extensions214 import cast_ground
        cast_ground(g3, 0, '锁定', 3, True)
        g3.battle.teams[0].front.hp = 100
        g3.step('m2', 'm0')
        self.assertEqual(g3.board.sides[0].name, '锁定')

        # 4. 戟叶蓼：场下 3 只萃灵队友时 3646 理气必中且增威 50
        jy = ladder.load('戟叶蓼')
        c1, c2, c3 = ladder.load('戟叶蓼'), ladder.load('戟叶蓼'), ladder.load('戟叶蓼')
        g4 = self._game([jy, c1, c2, c3], [ladder.load('拂影游侠')], seed=204)
        g4.step('m3', 'm0')
        self.assertLess(g4.battle.teams[1].front.hp, g4.battle.teams[1].front.maximum)
