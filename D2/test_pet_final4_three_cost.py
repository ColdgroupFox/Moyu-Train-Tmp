"""幻鸩毒王、如意毒王、光之雪莉、朝曦冰夕专项回归测试。"""
from pathlib import Path
import sys
from unittest import TestCase

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import arena  # noqa: E402
import ladder  # noqa: E402


class Final4ThreeCostTests(TestCase):
    def _game(self, left_specs, right_specs, *, seed=1):
        return ladder.LadderGame([left_specs, right_specs], seed=seed)

    def test_venom_kings_forms_and_xuruo(self):
        for name, sids in (
            ('幻鸩毒王', (1760, 1761, 1763, 1438)),
            ('如意毒王', (2070, 2071, 2073, 1438)),
        ):
            with self.subTest(pet=name):
                p0 = ladder.load(name, skills=sids)
                p1 = ladder.load('汐纱水王', skills=(2245, 2248, 2246, 2247))
                g = self._game([p0, ladder.load('墨菲斯')], [p1], seed=7)

                # 1438 虚弱无力：删 25% 最大 PP，虚弱 40% 换下延续
                before_pp = g.pp[1][0][1]
                g.step('m3', 'm2')
                self.assertEqual(g.pp[1][0][1], before_pp - 2)
                self.assertTrue(g.info(1)[1]['local'].get('power_weak'))
                g.step('s1', 'm2')
                self.assertTrue(g.info(1)[1]['local']['power_weak'].get('perm'))

                # 使用大招进入变身形态：幻鸩毒王(1760)召瘴气，如意毒王(2070)不召瘴气(需 2073 顺心才召)
                g2 = self._game([ladder.load(name, skills=sids)], [ladder.load('汐纱水王', skills=(2245, 2248, 2246, 2247))], seed=8)
                g2.step('m0', 'm2')
                self.assertTrue(g2.info(0)[1].get('zhenshou'))
                if name == '幻鸩毒王':
                    self.assertEqual(g2.fields.environment.active, '瘴气')
                else:
                    self.assertEqual(g2.fields.environment.active, '')
                    g2.step('m2', 'm2')  # 2073 顺心召瘴气
                    self.assertEqual(g2.fields.environment.active, '瘴气')

    def test_light_shelly_intimacy_and_shengguang(self):
        p0 = ladder.load('光之雪莉', skills=(1748, 1749, 1750, 1751))
        ally = ladder.load('墨菲斯')
        p1 = ladder.load('汐纱水王', skills=(2245, 2248, 2246, 2247))
        g = self._game([p0, ally], [p1], seed=11)

        # 1750 圣光祝福：低于 25% 血强置双方全队强化并锁强 5 回合（换下延续）
        g.battle.teams[0].front.hp = 20
        g.battle.teams[0].front.change('魔攻', 2)
        g.battle.teams[1].front.change('攻击', 2)
        g.step('m2', 'm0')
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻', 0), 0)
        self.assertEqual(g.battle.teams[1].front.stages.get('攻击', 0), 0)
        self.assertIn('攻击', g.battle.teams[1].stage_locks)
        g.step('s1', g.legal(1)[0])
        self.assertIsNone(g.battle.teams[1].stage_locks['攻击']['left'])

    def test_zhaoxi_taichu_and_juedui_shijian(self):
        p0 = ladder.load('朝曦冰夕', skills=(1604, 1605, 1606, 1608))
        ally = ladder.load('墨菲斯')
        p1 = ladder.load('汐纱水王', skills=(2245, 2248, 2246, 2247))
        g = self._game([p0, ally], [p1], seed=15)

        # 1604 太初觉醒：免异常与负面 6 回合，全队受威伤 -15% 换下延续
        g.step('m0', g.legal(1)[0])
        self.assertGreaterEqual(g.info(0)[1]['local'].get('taichu_awake', -1), g.turn)
        g.step('s1', g.legal(1)[0])
        self.assertTrue(g.memory[0][0].get('taichu_def_perm'))

        # 1606 绝对时间：低于 30% 血造成 9999 固伤
        g2 = self._game([ladder.load('朝曦冰夕', skills=(1604, 1605, 1606, 1608))], [ladder.load('圣裁战龙王')], seed=17)
        g2.battle.teams[0].front.hp = 20
        g2.step('m2', g2.legal(1)[0])
        self.assertEqual(g2.battle.teams[1].front.hp, 0)

    def test_arena_deterministic_replay(self):
        for name in ('幻鸩毒王', '如意毒王', '光之雪莉', '朝曦冰夕'):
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
        # 1. 幻鸩毒王蔷薇形态后手施放幻魅之瞳，下回合对手先手出威力技被虚弱60%，主动换下延续至对手换下
        venom = ladder.load('幻鸩毒王', skills=(1760, 1761, 1763, 1762))
        mate = ladder.load('朝曦冰夕')
        foe = ladder.load('光之雪莉', ev=(0, 0, 0, 0, 0, 252))
        g = self._game([venom, mate], [foe], seed=1)
        g.step('m3', 'm0')
        pw = g.info(1)[1]['local'].get('power_weak')
        self.assertIsNotNone(pw)
        self.assertEqual(pw['pct'], 60)
        g.step('s1', 'm3')
        pw_after = g.info(1)[1]['local'].get('power_weak')
        self.assertIsNotNone(pw_after)
        self.assertTrue(pw_after.get('perm'))

        # 2. 光之雪莉双雪莉队伍施放圣光祝福并换下后，增伤只生效一次（120%）
        s1 = ladder.load('光之雪莉')
        s2 = ladder.load('光之雪莉')
        foe2 = ladder.load('朝曦冰夕')
        g2 = self._game([s1, s2], [foe2], seed=2)
        g2.step('m2', g2.legal(1)[0])
        g2.step('s1', g2.legal(1)[0])
        from pets import get_plugin
        pl = get_plugin('光之雪莉')
        total_scale = 100
        for idx, m in enumerate(g2.memory[0]):
            sc = pl.on_team_attack_scale(g2, 0, idx, m, g2.battle.teams[0].front, g2.battle.teams[1].front, g2.spec[0][1].skills[3])
            total_scale = total_scale * sc // 100
        self.assertEqual(total_scale, 120)

        # 3. 朝曦冰夕双朝曦队伍施放太初觉醒并换下后，减伤只生效一次（85%）；第7回合时光倒流不触发40%觉醒回血
        z1 = ladder.load('朝曦冰夕')
        z2 = ladder.load('朝曦冰夕')
        foe3 = ladder.load('光之雪莉')
        g3 = self._game([z1, z2], [foe3], seed=3)
        g3.step('m0', g3.legal(1)[0])
        g3.step('s1', g3.legal(1)[0])
        pl_z = get_plugin('朝曦冰夕')
        def_scale = 100
        for idx, m in enumerate(g3.memory[0]):
            sc = pl_z.on_team_defend_scale(g3, 0, idx, m, g3.battle.teams[1].front, g3.battle.teams[0].front, g3.spec[1][0].skills[3])
            def_scale = def_scale * sc // 100
        self.assertEqual(def_scale, 85)

    def test_textbook_mechanics(self):
        # 1. 乾镜双凤同队共享镜影标记与复生次数（《初等洛学》p104-105）
        p1 = ladder.load('乾镜双凤')
        p2 = ladder.load('乾镜双凤')
        foe = ladder.load('朝曦冰夕')
        g = self._game([p1, p2], [foe], seed=11)
        g.step('m0', g.legal(1)[0])
        m1 = g.battle.teams[0].shared.get('phoenix_mirror', 0)
        self.assertGreater(m1, 0)
        g.step('s1', g.legal(1)[0])
        m2 = g.battle.teams[0].shared.get('phoenix_mirror', 0)
        self.assertEqual(m2, min(g.battle.teams[0].front.maximum, m1 + 30))

        # 2. 光之雪莉：柔如彩虹不清不对称假天气、圣光祝福清暴击并占 atk 光环
        sh = ladder.load('光之雪莉')
        medea = ladder.load('美狄亚', ev=(0, 0, 0, 0, 252, 0))
        foe2 = ladder.load('朝曦冰夕')
        g2 = self._game([sh, medea], [foe2], seed=12)
        from extensions214 import cast_ground
        cast_ground(g2, 0, '梦境', 5, True, only=0)
        g2.step('m1', g2.legal(1)[0])
        self.assertEqual(g2.board.sides[0].name, '梦境')
        g2.battle.teams[0].front.hp = 10
        g2.battle.teams[1].front.critical = 2
        g2.step('m2', g2.legal(1)[0])
        self.assertEqual(g2.battle.teams[1].front.critical, 0)
        self.assertEqual(g2.team_auras[0].get('atk'), '光之雪莉:圣光祝福')
        g2.step('s1', g2.legal(1)[0])
        g2.step('m1', g2.legal(1)[0])
        self.assertIsNone(g2.memory[0][1].get('team_aura'))

        # 3. 朝曦冰夕：太初觉醒占 def 光环，美狄亚怅语别吟不再激活群体减伤
        zx = ladder.load('朝曦冰夕')
        medea2 = ladder.load('美狄亚', ev=(0, 0, 252, 0, 0, 0))
        g3 = self._game([zx, medea2], [ladder.load('光之雪莉')], seed=13)
        g3.step('m0', g3.legal(1)[0])
        self.assertEqual(g3.team_auras[0].get('def'), '朝曦冰夕:太初觉醒')
        g3.step('s1', g3.legal(1)[0])
        g3.step('m1', g3.legal(1)[0])
        self.assertIsNone(g3.memory[0][1].get('team_aura'))

        # 4. 幻鸩毒王：A 开启万毒鸩羽后，同队未觉醒的 B 共享异常免疫
        v1 = ladder.load('幻鸩毒王', skills=(1760, 1761, 1763, 1762))
        v2 = ladder.load('幻鸩毒王', skills=(1760, 1761, 1763, 1762))
        g4 = self._game([v1, v2], [ladder.load('朝曦冰夕')], seed=14)
        g4.step('m0', g4.legal(1)[0])
        g4.step('s1', g4.legal(1)[0])
        self.assertFalse(g4.memory[0][1].get('zhenshou'))
        self.assertTrue(g4.immune(0, '烧伤'))
