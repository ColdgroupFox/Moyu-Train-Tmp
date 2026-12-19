"""2 费宠物第 6 批（暗黑孔雀女王、溯夜帕尔、破启幽王、战钺蟠龙）机制与回放测试。"""
from unittest import TestCase
import arena
from arena import Arena


def _setup(p0, p1, *, s0=None, s1=None, seed=101):
    cfg0 = dict(arena.build(p0), skill_ids=s0) if s0 else arena.build(p0)
    cfg1 = dict(arena.build(p1), skill_ids=s1) if s1 else arena.build(p1)
    a = Arena({'teams': [[cfg0, arena.build('厄影潘多拉'), arena.build('泷景')],
                         [cfg1, arena.build('墨菲斯'), arena.build('御械女帝')]],
               'seed': seed, 'limit': 20, 'rules': {}})
    return a, a.game


class Batch6PetTests(TestCase):
    def test_dark_peacock_passive_and_biri(self):
        a, _ = _setup('暗黑孔雀女王', '凝魂恶豹')
        a.step('m2', 'm0')  # 2484 蔽日长翎 -> 无负面强制-1物攻
        self.assertEqual(a.game.battle.teams[0].front.stages.get('攻击', 0), -1)

    def test_suye_paer_caihua_and_blood_hunt(self):
        a, g = _setup('溯夜帕尔', '凝魂恶豹')
        self.assertEqual(g.spec[0][0].talent_id, 0)
        a.step('m0', 'm0')  # 2447 才华 -> 150 盾
        a.step('m2', 'm0')  # 1992 猎血诅咒 -> 猎血标记
        self.assertEqual(a.game.memory[1][0]['local'].get('blood_hunt'), 1)

    def test_poqi_youwang_lunhui_and_fazhen(self):
        a, g = _setup('破启幽王', '凝魂恶豹')
        self.assertEqual(g.spec[0][0].talent_id, 0)
        a.step('m0', 'm0')  # 2429 轮回阵 -> 迷雾+全队锁强
        self.assertEqual(a.game.board.local(0), '迷雾')
        a.step('m1', 'm0')  # 2432 永夜临 -> 法阵+1
        self.assertEqual(a.game.memory[1][0]['local'].get('fazhen'), 1)

    def test_zhanyue_panlong_buffs_and_replay(self):
        a, _ = _setup('战钺蟠龙', '凝魂恶豹')
        a.step('m0', 'm0')  # 2414 睁眉怒目 -> 防御增益 1
        self.assertEqual(a.game.info(0)[1]['local'].get('def_buff'), 1)
        a.step('m1', 'm0')  # 2413 知彼益己 -> 攻击增益 1
        self.assertEqual(a.game.info(0)[1]['local'].get('atk_buff'), 1)
        rep = Arena.replay(a.record())
        self.assertEqual([t.front.hp for t in rep.game.battle.teams], [t.front.hp for t in a.game.battle.teams])
