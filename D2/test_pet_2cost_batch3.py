"""2 费宠物第 3 批（华魇萌少、螣岚、玄光锦瑶、炜煌雷诺、凝魂恶豹）机制与回放测试。"""
from unittest import TestCase
import arena
from arena import Arena


def _setup(p0, p1, *, s0=None, s1=None, t0=None, t1=None, seed=101):
    cfg0 = dict(arena.build(p0), skill_ids=s0) if s0 else arena.build(p0)
    cfg1 = dict(arena.build(p1), skill_ids=s1) if s1 else arena.build(p1)
    if t0 is not None:
        cfg0['talent_id'] = t0
    if t1 is not None:
        cfg1['talent_id'] = t1
    a = Arena({'teams': [[cfg0, arena.build('厄影潘多拉'), arena.build('泷景')],
                         [cfg1, arena.build('墨菲斯'), arena.build('御械女帝')]], 'seed': seed, 'limit': 20, 'rules': {}})
    return a, a.game


class Batch3PetTests(TestCase):
    def test_huayan_mengshao_youling_and_common_skills(self):
        # 1. 游灵惊魂：首登 3 游灵，1786 对幽灵必 miss 优先于游灵必中
        a, g = _setup('华魇萌少', '华魇萌少', s0=[3642, 1786, 399, 3641], s1=[3642, 3640, 3639, 3641])
        self.assertEqual(g.memory[0][0]['youling'], 3)
        a.step('m1', 'm0')
        self.assertEqual(a.game.board.local(0), '迷雾')
        self.assertEqual(a.game.battle.teams[0].front.stages.get('魔攻', 0), 1)
        # 2. 399 知己知彼：次回合自动带出（legal=['wait']），触发游灵(4) 无法主动强化+1魔攻
        a2, _ = _setup('华魇萌少', '炜煌雷诺', s0=[399, 3642, 3640, 3641])
        a2.step('m0', 's1')
        self.assertEqual(a2.game.info(0)[1]['local'].get('youling_stance'), 'power')
        self.assertEqual(a2.legal(0), ['wait'])
        a2.step('wait', 's2')
        self.assertGreaterEqual(a2.game.battle.teams[0].front.stages.get('魔攻', 0), 1)
        # 3. 确定性回放
        rep = Arena.replay(a2.record())
        self.assertEqual([t.front.hp for t in rep.game.battle.teams], [t.front.hp for t in a2.game.battle.teams])

    def test_tenglan_lingyin_and_magic_atk(self):
        # 链灵引：魔法技自损 20% 且叠 1 灵引；暗殒灭 3 回合连发
        a, _ = _setup('螣岚', '凝魂恶豹', s0=[3598, 3599, 3600, 3601])
        a.step('m0', 'm0')
        self.assertEqual(a.game.memory[1][0].get('lingyin'), 1)
        a.step('m1', 'm0')
        self.assertIn(1, a.game.info(0)[1]['local'].get('follow', []))
        # 凋零术挂剧毒与禁疗，换下失效（对手用非毒系玄光锦瑶）
        a2, _ = _setup('螣岚', '玄光锦瑶', s0=[3600, 3598, 3599, 3601])
        a2.step('m0', 's1')
        self.assertGreaterEqual(a2.game.memory[1][1].get('lingyin', 0), 1)

    def test_xuanguang_jinyao_qiyi_and_mengtai(self):
        a, _ = _setup('玄光锦瑶', '凝魂恶豹', s0=[3480, 3481, 3482, 3484])
        a.step('m0', 'm0')
        loc = a.game.info(0)[1]['local']
        self.assertTrue(loc.get('qiyi_inited'))
        self.assertEqual(loc.get('awake_val'), 1)
        self.assertEqual(loc.get('sleep_val'), 1)
        # 3484 萌态可掬后立即换下，虚弱延续至对手换下
        a.step('m3', 'm1')
        a.step('s1', 'm1')
        w = a.game.memory[1][0]['local'].get('power_weak') or a.game.memory[1][0]['local'].get('fixed_weak')
        self.assertTrue(w and w.get('perm'))

    def test_weihuang_leinuo_yanyin_and_adj(self):
        a, _ = _setup('炜煌雷诺', '凝魂恶豹', s0=[3398, 3399, 3400, 3401])
        self.assertLess(a.game.final_priority(0, a.game.spec[0][0].skills[1]), 11)
        a.step('m2', 'm0')  # 3400 聚点阳炎 -> 1 焱印
        self.assertEqual(a.game.memory[1][0]['local'].get('yanyin'), 1)
        a.step('m3', 'm0')  # 3401 赤焱环 -> 2 焱印爆破清零
        self.assertEqual(a.game.memory[1][0]['local'].get('yanyin'), 0)

    def test_ninghun_ebao_dual_bloodline_and_suodi(self):
        a1, g1 = _setup('凝魂恶豹', '华魇萌少', t0=74)
        a2, g2 = _setup('凝魂恶豹', '华魇萌少', t0=75)
        self.assertEqual(g1.spec[0][0].name, '凝魂恶豹')
        self.assertEqual(g1.spec[0][0].talent_id, 74)
        self.assertEqual(g2.spec[0][0].talent_id, 75)
        a1.step('m1', 'm0')
        a2.step('m2', 'm0')
        # 3279 锁敌之爪处决空 PP 队友并双禁疗
        a1.game.battle.teams[0].front.hp = a1.game.battle.teams[0].front.maximum // 2
        a1.game.pp[0][1] = [0, 0, 0, 0]
        a1.game.step('m3', 's1')
        self.assertEqual(a1.game.battle.teams[0].members[1].hp, 0)
        self.assertTrue(a1.game.memory[1][1].get('local', {}).get('both_no_heal') or a1.game.memory[1][0].get('local', {}).get('both_no_heal'))
        # 确定性回放
        rep = Arena.replay(a2.record())
        self.assertEqual([t.front.hp for t in rep.game.battle.teams], [t.front.hp for t in a2.game.battle.teams])
