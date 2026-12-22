"""Batch 57 专项单测：青钟翾狐、雪莉再生机（含1284）、凌羽圣翼王、光明孔雀女王、革凡普王、光之雪莉。"""
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from dataclasses import replace

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import damage_core
import ladder
import rules215 as fx
from pets import get_plugin
from segments import segment


def _game(team0, team1, seed=1):
    return ladder.LadderGame([team0, team1], seed=seed)


class TestBatch57Qingzhong(unittest.TestCase):
    def test_fulei_cap_65_pct_at_9_stacks(self):
        qz = ladder.load('青钟翾狐', skills=(2996, 2997, 2998, 2999))
        foe = ladder.load('圣裁战龙王')
        g = _game([qz], [foe])
        mem = g.info(0)[1]
        mem['local']['fulei'] = 9
        pl = get_plugin('青钟翾狐')
        max_hp = g.battle.teams[0].front.maximum
        n, cap = pl.on_segment_after_merge(g, 0, qz, mem, 1000, None)
        self.assertEqual(cap, max_hp * 65 // 100)
        self.assertEqual(n, 1000 - (75 - 45))

    def test_fulei_heal_on_hurt_and_cast_and_dead_guard(self):
        qz = ladder.load('青钟翾狐', skills=(2996, 2997, 2998, 2999))
        foe = ladder.load('俄尔普斯')
        g = _game([qz], [foe])
        pl = get_plugin('青钟翾狐')
        front = g.battle.teams[0].front
        front.hp = front.maximum - 100
        g.info(0)[1]['local']['fulei'] = 4
        hp_before = front.hp
        pl.on_segment_post(g, 0, qz, g.info(0)[1], {'output': 10})
        self.assertEqual(g.info(0)[1]['local']['fulei'], 5)
        self.assertEqual(front.hp, hp_before + 5)

        # 阵亡不回血
        front.hp = 0
        g.turn += 1
        pl.on_segment_post(g, 0, qz, g.info(0)[1], {'output': 10})
        self.assertEqual(g.info(0)[1]['local']['fulei'], 6)
        self.assertEqual(front.hp, 0)

        # 主动出招加层回血（存活回 fl，阵亡不回）
        g2 = _game([ladder.load('青钟翾狐', skills=(2996, 2997, 2998, 2999))], [ladder.load('俄尔普斯')])
        f2 = g2.battle.teams[0].front
        f2.hp = f2.maximum - 50
        g2.info(0)[1]['local']['fulei'] = 2
        c = SimpleNamespace(
            p=g2.spec[0][0], l=g2.info(0)[1]['local'], u=f2, follow=False,
            heal=lambda amt: g2.heal(0, amt),
        )
        pl.on_cast_passive(c)
        self.assertEqual(g2.info(0)[1]['local']['fulei'], 3)
        self.assertEqual(f2.hp, f2.maximum - 47)

    def test_2997_follow_ignores_stages(self):
        qz = ladder.load('青钟翾狐', skills=(2996, 2997, 2998, 2999))
        foe = ladder.load('俄尔普斯')
        g = _game([qz], [foe])
        u = g.battle.teams[0].front
        v = g.battle.teams[1].front
        u.stages['魔攻'] = 6
        v.stages['魔防'] = -6
        fl = 4
        g.info(0)[1]['local']['fulei'] = fl
        off = fx.stat(u, qz, '魔攻')
        dfn = fx.stat(v, foe, '魔防')
        tmp_s = replace(qz.skills[1], element='', magic=True, fixed_formula=False)
        expected = damage_core.formula(tmp_s, qz.level, 70 + 5 * fl, (off, dfn), 1, 100, False, 100)['result']
        strikes = []
        c = SimpleNamespace(
            follow=True, l=g.info(0)[1]['local'], v=v, u=u, p=qz, q=foe,
            s=qz.skills[1], k=1, g=g, i=0, first=True,
            strike=lambda amt, skill_element='': strikes.append((amt, skill_element)),
        )
        get_plugin('青钟翾狐').skill_2997(c)
        self.assertEqual(strikes, [(expected, '无')])

    def test_2998_first_triggers_effects_without_extra_fulei(self):
        qz = ladder.load('青钟翾狐', skills=(2996, 2997, 2998, 2999))
        foe = ladder.load('俄尔普斯')
        g = _game([qz], [foe])
        u = g.battle.teams[0].front
        v = g.battle.teams[1].front
        u.hp = u.maximum - 100
        g.info(0)[1]['local']['fulei'] = 3
        g.pp[0][0][3] = 5
        healed = []
        restored = []
        c = SimpleNamespace(
            u=u, v=v, p=qz, q=foe, l=g.info(0)[1]['local'], r=g.info(1)[1]['local'],
            g=g, i=0, j=1, k=2, first=True,
            delete=lambda *a, **kw: None,
            heal=lambda amt: healed.append(amt),
            restore=lambda n, slots=None: restored.append((n, slots)),
        )
        pl = get_plugin('青钟翾狐')
        pl.skill_2998(c)
        # 先手不额外加覆雷层数，但 ①回 10*fl 血、②<9 回驰援北斗 1 PP
        self.assertEqual(g.info(0)[1]['local']['fulei'], 3)
        self.assertEqual(healed, [30])
        self.assertEqual(restored, [(1, [3])])
        # 9 层先手触发 ③ 追固伤标志
        g.info(0)[1]['local']['fulei'] = 9
        pl.skill_2998(c)
        self.assertTrue(g.info(0)[1]['local'].get('_xuanling_after'))


class TestBatch57ShellyAnd1284(unittest.TestCase):
    def test_2622_reenter_keeps_overdrive_and_immune_only(self):
        sh = ladder.load('雪莉再生机', skills=(2622, 2623, 2624, 2625))
        mate = ladder.load('踏云蹦影', skills=(1869, 1870, 1871, 1872))
        foe = ladder.load('光明孔雀女王', skills=(2477, 2478, 2479, 2483))
        g = _game([sh, mate], [foe])
        g.step('m0', 'm0')
        g.step('s1', 'm0')
        self.assertIn('shelly_paused_od', g.memory[0][0])
        g.step('s0', 'm0')
        loc = g.memory[0][0]['local']
        self.assertGreaterEqual(loc.get('shelly_overdrive', -1), g.turn)
        self.assertGreaterEqual(loc.get('immune', -1), g.turn)
        self.assertGreaterEqual(loc.get('negative', -1), g.turn)
        self.assertLess(loc.get('shelly_atk_up', -1), g.turn)
        self.assertLess(loc.get('shelly_fixed_until', -1), g.turn)

    def test_2623_overdrive_fixed_uses_base_magic(self):
        sh = ladder.load('雪莉再生机', skills=(2622, 2623, 2624, 2625))
        foe = ladder.load('俄尔普斯')
        g = _game([sh], [foe], seed=3)
        u = g.battle.teams[0].front
        v = g.battle.teams[1].front
        u.stages['魔攻'] = 3
        g.info(0)[1]['local']['shelly_overdrive'] = g.turn + 2
        g.pp[0][0][0] = 1
        strikes = []
        g.rng = SimpleNamespace(randint=lambda a, b: 100)
        c = SimpleNamespace(
            out={'check': {'hit': True}}, g=g, i=0, j=1, a=g.battle.teams[0], d=g.battle.teams[1],
            p=sh, q=foe, u=u, v=v, l=g.info(0)[1]['local'], s=sh.skills[1], k=1, turn=g.turn,
            delete=lambda *a, **kw: None,
            strike=lambda amt: strikes.append(amt),
            splash=lambda amt: None,
            heal=lambda amt: None,
        )
        get_plugin('雪莉再生机').skill_2623(c)
        expected = damage_core.formula(
            replace(sh.skills[1], element='普通', magic=True, fixed_formula=False),
            sh.level, 55 * 3, (fx.stat(u, sh, '魔攻'), fx.ability(v, foe, '魔防')), 1, 100, False, 100
        )['result']
        self.assertEqual(strikes, [expected])

    def test_2625_already_bound_triggers_weak(self):
        sh = ladder.load('雪莉再生机', skills=(2622, 2623, 2624, 2625))
        foe = ladder.load('俄尔普斯')
        g = _game([sh], [foe])
        g.battle.teams[1].front.ticks['束缚'] = 2
        g.step('m3', 'm0')
        yw = g.info(1)[1]['local'].get('yiyue_weak')
        self.assertIsNotNone(yw)
        self.assertEqual(yw[0], 40)

    def test_1284_picks_most_damaged_then_leftmost(self):
        sh = ladder.load('雪莉再生机', skills=(2622, 1284, 962, 500))
        m1 = ladder.load('俄尔普斯')
        m2 = ladder.load('俄尔普斯')
        m3 = ladder.load('俄尔普斯')
        foe = ladder.load('俄尔普斯')
        g = _game([sh, m1, m2, m3], [foe])
        g.battle.teams[0].members[1].hp = g.battle.teams[0].members[1].maximum - 100
        g.battle.teams[0].members[2].hp = g.battle.teams[0].members[2].maximum - 200
        g.battle.teams[0].members[3].hp = g.battle.teams[0].members[3].maximum - 200
        g.battle.teams[0].front.change('魔攻', 2, force=True)
        g.step('m1', 'm0')
        self.assertEqual(g.battle.teams[0].members[1].stages.get('魔攻', 0), 0)
        self.assertEqual(g.battle.teams[0].members[2].stages.get('魔攻', 0), 2)
        self.assertEqual(g.battle.teams[0].members[3].stages.get('魔攻', 0), 0)


class TestBatch57WingKing(unittest.TestCase):
    def test_2570_overflow_formula_and_50_60_100_hp(self):
        for hp_pct in (50, 60, 100):
            with self.subTest(hp_pct=hp_pct):
                wk = ladder.load('凌羽圣翼王')
                foe = ladder.load('俄尔普斯')
                g = _game([wk], [foe])
                u = g.battle.teams[0].front
                u.hp = u.maximum * hp_pct // 100
                half = u.maximum * 50 // 100
                ov = max(0, u.hp + half - u.maximum)
                expected_up = max(20, 70 * ov // u.maximum) if ov > 0 else 0
                expected_cap = 220 if ov > 0 else 200
                g.step('m0', 'm0')
                loc = g.info(0)[1]['local']
                self.assertEqual(loc['xingkong_dmg_up'], expected_up)
                self.assertEqual(loc['xingkong_cap'], expected_cap)

    def test_2573_shield_base_50_and_cap_300(self):
        wk = ladder.load('凌羽圣翼王', skills=(2573, 2571, 2572, 1565))
        foe = ladder.load('俄尔普斯')
        g = _game([wk], [foe])
        g.battle.teams[1].front.shield = 0
        g.step('m0', 'm0')
        self.assertEqual(g.battle.teams[0].front.shield, 50)

        g2 = _game([ladder.load('凌羽圣翼王', skills=(2573, 2571, 2572, 1565))], [ladder.load('俄尔普斯')])
        g2.battle.teams[0].front.shield = 200
        g2.battle.teams[1].front.shield = 120
        g2.step('m0', 'm0')
        self.assertEqual(g2.battle.teams[0].front.shield, 300)

    def test_2571_neg_magic_floor_minus_3_and_1565_minus_1_spd(self):
        wk = ladder.load('凌羽圣翼王', skills=(2570, 2573, 2571, 1565))
        foe = ladder.load('俄尔普斯')
        g = _game([wk], [foe])
        g.battle.teams[0].front.stages['魔攻'] = -3
        g.step('m2', 'm0')
        self.assertEqual(g.battle.teams[0].front.stages['魔攻'], -3)

        g2 = _game([ladder.load('凌羽圣翼王', skills=(2570, 2573, 2571, 1565))], [ladder.load('俄尔普斯')])
        g2.battle.teams[0].front.ticks['中毒'] = 2
        g2.step('m3', 'm0')
        self.assertEqual(g2.battle.teams[0].front.stages.get('速度', 0), -1)


class TestBatch57LightPeacock(unittest.TestCase):
    def test_bloodline_crit_only_neg_spd_ma_and_floor_60(self):
        pk = ladder.load('光明孔雀女王')
        foe = ladder.load('俄尔普斯')
        g = _game([pk], [foe])
        u = g.battle.teams[0].front
        u.stages = {'速度': 4, '魔攻': 4, '防御': -2}
        pl = get_plugin('光明孔雀女王')
        base_spd = fx.stat(u, pk, '速度')
        c = SimpleNamespace(g=g)
        self.assertEqual(pl.crit_factor_delta(c, 0), -min(140, base_spd * 3 // 10))
        u.stages = {'速度': -6, '魔攻': -6}
        self.assertEqual(pl.crit_factor_delta(c, 0), -140)

    def test_bloodline_shield_release_before_script_and_coeff_20_reverted(self):
        pk = ladder.load('光明孔雀女王')
        foe = ladder.load('俄尔普斯')
        g = _game([pk], [foe])
        u = g.battle.teams[0].front
        u.shield = 100
        pl = get_plugin('光明孔雀女王')
        c = SimpleNamespace(p=pk, u=u, follow=False)
        pl.on_cast_before_script(c, True)
        self.assertEqual(u.shield, 0)
        u.stages = {'速度': 1}
        pl.on_post_follow_clear(c)
        self.assertEqual(u.shield, 85)  # M5/M6 R10 实机冲突，保留 65 + 20*1

    def test_2477_heals_before_cleansing_negatives(self):
        pk = ladder.load('光明孔雀女王')
        foe = ladder.load('俄尔普斯')
        g = _game([pk], [foe])
        u = g.battle.teams[0].front
        u.stages = {'攻击': -4}
        u.hp = 100
        healed = []
        c = SimpleNamespace(
            follow=False, l=g.info(0)[1]['local'], k=0, u=u, a=g.battle.teams[0],
            heal=lambda amt: healed.append(amt),
            extend_sustain=lambda *a, **kw: None,
        )
        get_plugin('光明孔雀女王').skill_2477(c)
        # 净化前 abs_sum=4 -> 40+20=60%，之后 +1 速再全队回 50*(1+1)=100
        self.assertEqual(healed[0], u.maximum * 60 // 100)
        self.assertNotIn('攻击', u.stages)


class TestBatch57NormalKing(unittest.TestCase):
    def test_2228_lasts_6_turns_and_dr_formula(self):
        nk = ladder.load('革凡普王', skills=(2227, 2228, 2231, 2229))
        mate = ladder.load('踏云蹦影')
        foe = ladder.load('俄尔普斯')
        g = _game([nk, mate], [foe])
        g.step('m1', 'm0')  # turn=1 释放
        loc = g.info(0)[1]['local']
        self.assertEqual(loc['yanxia'], 7)  # sustain 记到期前边界 = turn(1)+6
        pl = get_plugin('革凡普王')
        # 队伍 0 仅革凡自身是普通系，norm_allies = 0 -> 减免 60
        main, _, _ = pl.on_segment_pre(g, 0, nk, g.info(0)[1], 200, 0, None, False, None)
        self.assertEqual(main, 140)
        # 有 1 普通系队友 -> 减免 80
        norm_mate = replace(ladder.load('光之雪莉'), types=('普通',))
        g2 = _game([ladder.load('革凡普王'), norm_mate], [ladder.load('俄尔普斯')])
        g2.step('m0', 'm0')  # 默认技能槽 0 为 2228 燕侠高志
        main2, _, _ = pl.on_segment_pre(g2, 0, g2.spec[0][0], g2.info(0)[1], 200, 0, None, False, None)
        self.assertEqual(main2, 120)

    def test_2229_huaishuang_03_and_yanxia_excludes_self(self):
        nk = ladder.load('革凡普王', skills=(2227, 2228, 2231, 2229))
        foe = ladder.load('俄尔普斯')
        g = _game([nk], [foe])
        u = g.battle.teams[0].front
        u.hp = u.maximum - 100
        g.info(0)[1]['local']['huaishuang'] = g.turn + 2
        g.pp[0][0] = [5, 5, 5, 5]
        c = SimpleNamespace(
            g=g, i=0, j=1, k=3, u=u, v=g.battle.teams[1].front, p=nk, q=foe,
            a=g.battle.teams[0], b=g.battle, d=g.battle.teams[1], l=g.info(0)[1]['local'],
            own=g.pp[0][0], power=120, turn=g.turn,
            sustain=lambda *a, **kw: None,
            restore=lambda *a, **kw: None,
            delete=lambda *a, **kw: None,
        )
        pl = get_plugin('革凡普王')
        pl.skill_2229(c)
        self.assertEqual(c.power, 120 + 100 + 30)  # 无空PP+100，临云 100*0.3=30

        # 侠志 >=15 PP 回其他技能最少 PP（排除自身 slot 3）
        g.pp[0][0] = [5, 5, 5, 1]
        restored = []
        c2 = SimpleNamespace(
            key=2229, l={'_hanguang_yx': True}, i=0, j=1, u=u, v=g.battle.teams[1].front,
            output=0, own=[5, 5, 5, 1], k=3,
            heal=lambda amt: None,
            restore=lambda n, slots=None: restored.append((n, slots)),
        )
        pl.on_cast_after(c2)
        self.assertEqual(restored, [(2, [0])])

    def test_2231_reverse_only_on_fear_fail_and_splash_005(self):
        nk = ladder.load('革凡普王', skills=(2227, 2228, 2231, 2229))
        foe = ladder.load('俄尔普斯')
        g = _game([nk], [foe])
        g.battle.teams[0].front.change('速度', 6, force=True)
        g.step('m2', 'm0')
        # 俄尔普斯不免恐惧，成功则不写 reverse
        self.assertLess(g.info(1)[1]['local'].get('reverse', -1), g.turn)

        g2 = _game([ladder.load('革凡普王', skills=(2227, 2228, 2231, 2229))], [ladder.load('雪莉再生机')])
        g2.battle.teams[0].front.change('速度', 6, force=True)
        g2.step('m2', 'm3')  # 2231 先手+11 vs 2625 先手+8，确保革凡先手
        # 雪莉再生机免疫恐惧，失败且先手则写 reverse
        self.assertEqual(g2.info(1)[1]['local'].get('reverse'), g2.turn)


class TestBatch57LightShelly(unittest.TestCase):
    def test_1751_intimacy_100_triggers_fixed(self):
        ls = ladder.load('光之雪莉')
        foe = ladder.load('俄尔普斯')
        g = _game([ls], [foe])
        strikes = []
        c = SimpleNamespace(
            key=1751, m={'intimacy': 100}, i=0, j=1, output=200,
            v=g.battle.teams[1].front, strike=lambda amt: strikes.append(amt),
        )
        get_plugin('光之雪莉').on_cast_after(c)
        self.assertEqual(strikes, [100])
        strikes.clear()
        c.m['intimacy'] = 99
        get_plugin('光之雪莉').on_cast_after(c)
        self.assertEqual(strikes, [])

    def test_1749_empty_field_restores_1(self):
        ls = ladder.load('光之雪莉')
        foe = ladder.load('俄尔普斯')
        g = _game([ls], [foe])
        g.pp[0][0] = [1, 4, 1, 1]
        g.step('m1', 'm0')
        self.assertEqual(g.pp[0][0], [2, 3, 2, 2])

    def test_1750_exact_25_pct_no_pierce_and_perm_lock(self):
        ls = ladder.load('光之雪莉')
        foe = ladder.load('俄尔普斯')
        g = _game([ls], [foe])
        u = g.battle.teams[0].front
        v = g.battle.teams[1].front
        u.hp = u.maximum * 25 // 100
        g.battle.teams[1].lock_stage('攻击', duration=None, source='existing_lock')
        v.stages['攻击'] = 3
        v.stages['魔攻'] = 2
        v.critical = 2
        g.step('m2', 'm3')  # 1750 先手+10 确保先手释放且不被先手打死
        v_after = g.battle.teams[1].front
        # 已有锁强的 '攻击' 不被穿透重置；未锁强的 '魔攻' 与暴击被重置；并永久锁定
        self.assertEqual(v_after.stages.get('攻击'), 3)
        self.assertNotIn('魔攻', v_after.stages)
        self.assertEqual(v_after.critical, 0)
        self.assertIsNone(g.battle.teams[1].stage_locks['魔攻']['left'])
        self.assertIsNone(g.battle.teams[0].stage_locks['魔攻']['left'])


if __name__ == '__main__':
    unittest.main()
