"""2 费宠物第 4 批（霆霓、渚雷、钢铁加鲁鲁兽、战斗暴龙兽、吉禄豪炎）机制与回放测试。"""
from unittest import TestCase
import arena
from arena import Arena


def _setup(p0, p1, *, s0=None, s1=None, t0=None, t1=None, seed=101, extra0=None):
    cfg0 = dict(arena.build(p0), skill_ids=s0) if s0 else arena.build(p0)
    cfg1 = dict(arena.build(p1), skill_ids=s1) if s1 else arena.build(p1)
    if t0 is not None:
        cfg0['talent_id'] = t0
    if t1 is not None:
        cfg1['talent_id'] = t1
    team0 = [cfg0, arena.build('厄影潘多拉'), arena.build('泷景')]
    if extra0:
        team0.extend(extra0)
    a = Arena({'teams': [team0, [cfg1, arena.build('墨菲斯'), arena.build('御械女帝'), arena.build('圣裁战龙王')]],
               'seed': seed, 'limit': 20, 'rules': {}})
    return a, a.game


class Batch4PetTests(TestCase):
    def test_tingni_dual_bloodline_and_death_song(self):
        a1, g1 = _setup('霆霓', '凝魂恶豹', s0=[3195, 3196, 3197, 3199], t0=64)
        a2, g2 = _setup('霆霓', '凝魂恶豹', s0=[3195, 3196, 3197, 86], t0=53)
        self.assertEqual(g1.spec[0][0].talent_id, 64)
        self.assertEqual(g2.spec[0][0].talent_id, 53)
        # 合成药剂：连续 2 次非神秘药剂回复神秘药剂 PP（先耗尽或测试记录 last_excl_sid）
        a1.step('m2', 'm0')
        self.assertEqual(a1.game.memory[0][0].get('last_excl_sid'), 3197)
        # 幸运药剂 + 死亡之音
        a2.step('m0', 'm0')
        a2.step('m3', 'm0')
        self.assertIn('perish_song', a2.game.info(0)[1]['local'].get('durations', {}))

    def test_zhulei_dual_bloodline_and_dengyin(self):
        a1, g1 = _setup('渚雷', '凝魂恶豹', t0=63)
        a2, g2 = _setup('渚雷', '凝魂恶豹', t0=2)
        self.assertEqual(g1.spec[0][0].talent_id, 63)
        self.assertEqual(g2.spec[0][0].talent_id, 2)
        a1.step('m3', 'm0')  # 3182 涟煞水刃 -> 聚水成涛叠水涛并召血月
        self.assertEqual(a1.game.info(0)[1]['local'].get('shuitao'), 1)
        a1.step('m1', 'm0')  # 3183 灯引日换 -> 置 1 PP
        self.assertEqual(a1.game.pp[0][0][1], 1)

    def test_metal_garurumon_missiles_and_segments(self):
        a, g = _setup('钢铁加鲁鲁兽', '凝魂恶豹')
        self.assertEqual(g.memory[0][0].get('missiles'), 30)
        self.assertEqual(g.memory[0][0].get('axe_missiles'), 1)
        # 导弹拦截异常（消耗 5 枚）
        res = g.apply_status(0, '烧伤', source=1)
        self.assertEqual(res, '免疫')
        self.assertEqual(g.memory[0][0].get('missiles'), 25)
        # 3115 慈悲交错冷库多段等分；on_round_end_team 不给非加鲁鲁队友加导弹
        a.step('m2', 'm0')
        self.assertLess(a.game.memory[0][0].get('missiles'), 25)
        self.assertEqual(a.game.memory[0][1].get('missiles', 0), 0)

    def test_wargreymon_courage_shield_and_gaia(self):
        a, _ = _setup('战斗暴龙兽', '凝魂恶豹')
        a.step('m0', 'm0')  # 3037 勇气之盾先手免疫后手伤
        self.assertEqual(a.game.battle.teams[0].front.hp, a.game.battle.teams[0].front.maximum)
        a.step('m2', 'm0')  # 3039 盖亚能量炮叠余威
        self.assertGreaterEqual(a.game.memory[0][0].get('gaia_stacks', 0), 1)
        # 3038 龙兽克星非龙阵下回合威力 +50 生效
        a_ds, _ = _setup('战斗暴龙兽', '凝魂恶豹')
        a_ds.step('m1', 'm0')
        self.assertGreaterEqual(a_ds.game.info(0)[1]['local'].get('dragon_slayer_pwr_until', -1), a_ds.game.turn)
        rep = Arena.replay(a.record())
        self.assertEqual([t.front.hp for t in rep.game.battle.teams], [t.front.hp for t in a.game.battle.teams])

    def test_jilu_haoyan_marks_and_will_cycle(self):
        a, _ = _setup('吉禄豪炎', '凝魂恶豹')
        a.step('m0', 'm0')  # 2897 除岁余辉第 1 次（奇数次）+ 豪炎之印
        self.assertEqual(a.game.memory[0][0].get('haoyan_will_count'), 1)
        self.assertEqual(a.game.memory[1][0].get('haoyan_mark'), 1)
        # 2897 第 2 次（偶数次）-> 彻底清除 haoyan_odd_red
        a.step('m0', 'm0')
        self.assertEqual(a.game.memory[0][0].get('haoyan_will_count'), 2)
        self.assertNotIn('haoyan_odd_red', a.game.info(0)[1]['local'].get('durations', {}))
        self.assertTrue(a.game.immune(0, '冰冻'))
        self.assertTrue(a.game.immune(0, '寄生'))
        rep = Arena.replay(a.record())
        self.assertEqual([t.front.hp for t in rep.game.battle.teams], [t.front.hp for t in a.game.battle.teams])
