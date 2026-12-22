"""Batch 73: E1 减疗体系（后盖前 / 昏镜独立乘算 / 死键名修复）与 G2 锁血复活及镜影延迟结算专项单测。"""
import unittest
from types import SimpleNamespace

import arena
import ladder
from audit import Subject
from lifecycle import Healing
from rules28 import ground
from segments import segment
from pets.isis import IsisPlugin
from pets.xuanguang_jinyao import XuanguangJinyaoPlugin


def _game(name0, name1, *, team0=None, team1=None, seed=73):
    t0 = team0 if team0 is not None else [ladder.load(name0)]
    t1 = team1 if team1 is not None else [ladder.load(name1)]
    return ladder.LadderGame([t0, t1], seed=seed)


class TestBatch73(unittest.TestCase):
    def test_heal_reduction_overwrite_not_sum(self):
        p = Subject(1000, 100)
        p.modify('src_a', '减疗', '全部', 35, 4)
        p.modify('src_b', '减疗', '全部', 20, 1)
        self.assertEqual(p.rates('减疗'), [20])
        self.assertEqual(Healing().apply(p, 100), 80)
        p.expire_modifiers()
        self.assertEqual(p.rates('减疗'), [])
        self.assertEqual(Healing().apply(p, 100), 100)

        p.modify('src_c', '减疗', '全部', 20, 2)
        p.modify('src_d', '减疗', '全部', 50, 2)
        self.assertEqual(p.rates('减疗'), [50])
        self.assertEqual(Healing().apply(p, 100), 50)

    def test_miasma_non_poison_vs_poison_with_overwrite(self):
        g = _game('俄尔普斯', '墨菲斯')
        g.board = g.board.cast(ground('瘴气', 3))
        front = g.battle.teams[0].front
        front.hp = 100
        front.modify('a', '减疗', '全部', 30, 3)
        front.modify('b', '减疗', '全部', 20, 3)
        # 非毒系：瘴气固定 50%
        front.types = ('冰',)
        self.assertEqual(g.heal(0, 100), 50)
        # 毒系：走常规减疗（后盖前为 20%，而非 50%）
        front.types = ('毒',)
        self.assertEqual(g.heal(0, 100), 80)

    def test_isis_and_xuanguang_use_unified_heal_coeff(self):
        g = _game('伊西希斯', '俄尔普斯')
        front = g.battle.teams[0].front
        front.modify('a', '减疗', '全部', 35, 3)
        front.modify('b', '减疗', '全部', 20, 3)
        # 后盖前应为 80%，非 100-(35+20)=45%
        self.assertEqual(IsisPlugin._heal_coeff(g, 0), 80)
        self.assertEqual(g.effective_heal_percent(0), 80)

        g2 = _game('玄光锦瑶', '俄尔普斯')
        f2 = g2.battle.teams[0].front
        f2.modify('a', '增疗', '全部', 30, 3)
        f2.modify('b', '减疗', '全部', 20, 3)
        # 130 * 80 // 100 = 104 >= 100，不应触发 <100 增攻
        l2 = g2.info(0)[1]['local']
        l2['xuanlin_active'] = g2.turn
        fake_cast = SimpleNamespace(
            g=g2, i=0, l=l2, u=f2, turn=g2.turn, s=SimpleNamespace(magic=True)
        )
        self.assertEqual(XuanguangJinyaoPlugin().on_attack_params(fake_cast), {})
        # 覆盖为 30% 减疗后：130 * 70 // 100 = 91 < 100，应触发 +1 魔攻覆写
        f2.modify('c', '减疗', '全部', 30, 3)
        self.assertEqual(
            XuanguangJinyaoPlugin().on_attack_params(fake_cast),
            {'atk_stage_override': 1},
        )

    def test_hunjing_link_pair_is_multiplicative_and_ignores_normal_immune(self):
        g = _game('俄尔普斯', '墨菲斯', team0=[ladder.load('俄尔普斯'), ladder.load('乾镜双凤')])
        front = g.battle.teams[0].front
        front.hp = 100
        g.link_pair = [[0, 0], [1, 0]]
        front.modify('normal', '减疗', '全部', 50, 3)
        # 50% 常规减疗 * 20% 昏镜锁链 = 40%（非 100-50-20=30%）
        self.assertEqual(g.heal(0, 100), 40)
        self.assertEqual(g.effective_heal_percent(0), 40)
        # 免疫常规减疗时，昏镜锁链 20% 仍生效 -> 80%
        front.buffs['imm'] = {'op': '免疫减疗', 'amount': 1, 'duration': 2}
        self.assertEqual(g.heal(0, 100), 80)
        self.assertEqual(g.effective_heal_percent(0), 80)

    def test_fengxue_and_qiwang_dead_key_fixed(self):
        # 枫雪傲霜 2992 极寒风暴（有枫霜之印 -> 1 回合 80% 减疗，在回合末过期前验证生效）
        g1 = _game('枫雪傲霜', '俄尔普斯')
        g1.rng.randrange = lambda n: 0
        g1.info(1)[1]['local']['fengshuang'] = 1
        seen_heal_in_turn = []
        orig_modify = g1.battle.teams[1].front.modify
        def track_modify(src, op, key, amount, duration):
            res = orig_modify(src, op, key, amount, duration)
            if op == '减疗':
                foe = g1.battle.teams[1].front
                prev_hp = foe.hp
                foe.hp = 100
                gain = g1.heal(1, 100)
                foe.hp = prev_hp
                seen_heal_in_turn.append((amount, duration, gain))
            return res
        g1.battle.teams[1].front.modify = track_modify
        g1.step('m2', 'm0')
        self.assertEqual(seen_heal_in_turn, [(80, 1, 20)])

        # 耆望磁鹿 3305 袒臂挥拳（对手上回合用变化技能 -> 20% 减疗 2 回合）
        g2 = _game('耆望磁鹿', '俄尔普斯')
        g2.rng.randrange = lambda n: 0
        g2.step('m0', 'm0')  # 上回合俄尔普斯使用变化技 3452
        seen_3305 = []
        orig_mod2 = g2.battle.teams[1].front.modify
        def track_mod2(src, op, key, amount, duration):
            res = orig_mod2(src, op, key, amount, duration)
            if op == '减疗':
                foe = g2.battle.teams[1].front
                prev_hp = foe.hp
                foe.hp = 100
                gain = g2.heal(1, 100)
                foe.hp = prev_hp
                seen_3305.append((amount, duration, gain))
            return res
        g2.battle.teams[1].front.modify = track_mod2
        g2.step('m2', 'm0')
        self.assertEqual(seen_3305, [(20, 2, 80)])

        # 耆望磁鹿 2610 武器专精（2 个变化技 -> 30% 减疗 3 回合）
        g3 = _game('耆望磁鹿', '俄尔普斯')
        g3.rng.randrange = lambda n: 0
        seen_2610 = []
        orig_mod3 = g3.battle.teams[1].front.modify
        def track_mod3(src, op, key, amount, duration):
            res = orig_mod3(src, op, key, amount, duration)
            if op == '减疗':
                foe = g3.battle.teams[1].front
                prev_hp = foe.hp
                foe.hp = 100
                gain = g3.heal(1, 100)
                foe.hp = prev_hp
                seen_2610.append((amount, duration, gain))
            return res
        g3.battle.teams[1].front.modify = track_mod3
        g3.step('m3', 'm0')
        self.assertEqual(seen_2610, [(30, 3, 70)])

    def test_poqi_and_huayan_rescue_lock_to_1_hp_before_heal(self):
        # 破启幽王轮回阵：非敌方致命伤锁至 1 HP 延迟；敌方技能致命伤先锁 1 再回 75%
        cfg = arena.defaults()
        cfg['seed'] = 903
        cfg['teams'][0] = [
            dict(arena.build('破启幽王'), skill_ids=(2429, 2432, 2430, 2431)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')  # 轮回阵
        front = a.game.battle.teams[0].front
        pp_before = list(a.game.pp[0][0])
        front.hp = 300
        segment(a.game, 0, 500, source=1, bypass=True, enemy_skill=False)
        self.assertEqual(front.hp, 1)
        self.assertTrue(a.game.info(0)[1]['local'].get('lunhui_pending_revive'))
        self.assertEqual(a.game.pp[0][0], pp_before)

        a2 = arena.Arena(cfg)
        a2.step('m0', 'm0')
        front2 = a2.game.battle.teams[0].front
        front2.hp = 300
        segment(a2.game, 0, 500, source=1, bypass=True, enemy_skill=True)
        self.assertEqual(front2.hp, 1 + front2.maximum * 75 // 100)
        self.assertFalse(a2.game.info(0)[1]['local'].get('lunhui_pending_revive'))

        # 华魇萌少游灵锁血：300 HP 吃 500 致命伤先锁至 1 HP 再回 50%
        g_hy = _game('华魇萌少', '俄尔普斯')
        hy_front = g_hy.battle.teams[0].front
        hy_front.hp = 300
        segment(g_hy, 0, 500, source=1, bypass=True, enemy_skill=True)
        self.assertEqual(hy_front.hp, 1 + hy_front.maximum * 50 // 100)
        self.assertTrue(g_hy.info(0)[1].get('youling_lethal_used'))

    def test_phoenix_mirror_immediate_vs_delayed_on_non_enemy_lethal(self):
        # 敌方技能致死：立刻结算镜影复活
        g1 = _game('乾镜双凤', '俄尔普斯')
        g1.info(0)[1]['mirror'] = 120
        g1.pp[0][0][0] = 1
        f1 = g1.battle.teams[0].front
        f1.hp = 10
        f1.ticks['烧伤'] = 0
        segment(g1, 0, 200, source=1, power=True, skill_element='石', enemy_skill=True)
        self.assertEqual(g1.info(0)[1]['mirror'], 0)
        self.assertEqual(g1.info(0)[1]['mirror_revives'], 1)
        self.assertEqual(f1.hp, 121)
        self.assertEqual(g1.pp[0][0][0], 3)
        self.assertNotIn('烧伤', f1.ticks)

        # 环境固伤/反伤致死：先锁 1 血延迟结算，期间再吃非敌方致命伤仍保 1 血，直到敌方技能命中才完成结算
        g2 = _game('乾镜双凤', '俄尔普斯')
        g2.info(0)[1]['mirror'] = 120
        g2.pp[0][0][0] = 1
        f2 = g2.battle.teams[0].front
        f2.hp = 300
        f2.ticks['烧伤'] = 0
        segment(g2, 0, 500, source=None, bypass=True, enemy_skill=False)
        self.assertEqual(f2.hp, 1)
        self.assertTrue(g2.info(0)[1]['local'].get('mirror_pending_revive'))
        self.assertEqual(g2.info(0)[1]['mirror'], 120)
        self.assertEqual(g2.info(0)[1].get('mirror_revives', 0), 0)
        self.assertEqual(g2.pp[0][0][0], 1)
        self.assertIn('烧伤', f2.ticks)

        # 再次吃非敌方反伤致命伤仍保持锁 1 血不消耗镜影
        segment(g2, 0, 200, source=1, bypass=True, enemy_skill=False)
        self.assertEqual(f2.hp, 1)
        self.assertEqual(g2.info(0)[1]['mirror'], 120)
        self.assertEqual(g2.info(0)[1].get('mirror_revives', 0), 0)

        # 直到敌方技能造成伤害，才完成复活回血、清镜影、回 PP、净化、记次
        segment(g2, 0, 50, source=1, power=True, skill_element='石', enemy_skill=True)
        self.assertFalse(g2.info(0)[1]['local'].get('mirror_pending_revive'))
        self.assertEqual(g2.info(0)[1]['mirror'], 0)
        self.assertEqual(g2.info(0)[1]['mirror_revives'], 1)
        self.assertEqual(f2.hp, 121)
        self.assertEqual(g2.pp[0][0][0], 3)
        self.assertNotIn('烧伤', f2.ticks)


if __name__ == '__main__':
    unittest.main()
