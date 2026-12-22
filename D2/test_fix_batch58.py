"""Batch 58 专项单测：厄影潘多拉、阿尔贝西、赫苏、谟玛乌图、乾镜双凤、乾坤武圣及共用技能。"""
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import ladder
import rules215 as fx
from extensions214 import cast_ground
from pets import get_plugin
from pets.common_skills import skill_1452, skill_2058, skill_2209, skill_2542, _after_1768


def _game(team0, team1, seed=1):
    return ladder.LadderGame([team0, team1], seed=seed)


class TestBatch58PandoraAlbesiCommon(unittest.TestCase):
    def test_1452_counts_positive_items_cap_400_both_versions(self):
        pan = ladder.load('厄影潘多拉')
        ab = ladder.load('阿尔贝西', skills=(3240, 3241, 1452, 500))
        f1 = ladder.load('俄尔普斯')
        f2 = ladder.load('俄尔普斯')
        g = _game([pan], [f1, f2])
        # 2 只存活宠：f1 3项（总等级10）、f2 2项（总等级6），共 5 项 -> +250（非等级 16*50 截断）
        g.battle.teams[1].members[0].stages = {'攻击': 4, '防御': 3, '速度': 3}
        g.battle.teams[1].members[1].stages = {'魔攻': 4, '魔防': 2}
        c = SimpleNamespace(d=g.battle.teams[1], power=80)
        skill_1452(c)
        self.assertEqual(c.power, 330)
        c2 = SimpleNamespace(d=g.battle.teams[1], power=80)
        get_plugin('厄影潘多拉').skill_1452(c2)
        self.assertEqual(c2.power, 330)

        # 9 项 -> 上限 +400（80+400=480）
        g.battle.teams[1].members[0].stages = {'攻击': 1, '防御': 1, '魔攻': 1, '魔防': 1, '速度': 1}
        g.battle.teams[1].members[1].stages = {'攻击': 1, '防御': 1, '魔攻': 1, '魔防': 1}
        c3 = SimpleNamespace(d=g.battle.teams[1], power=80)
        skill_1452(c3)
        self.assertEqual(c3.power, 480)
        c4 = SimpleNamespace(d=g.battle.teams[1], power=80)
        get_plugin('厄影潘多拉').skill_1452(c4)
        self.assertEqual(c4.power, 480)
        self.assertIsNotNone(ab)

    def test_albesi_priority_bench_3244_jiaoxia_and_3242(self):
        ab = ladder.load('阿尔贝西', skills=(3240, 3241, 3243, 3244))
        f_front = ladder.load('俄尔普斯')
        f_bench = ladder.load('俄尔普斯')
        g = _game([ab], [f_front, f_bench])
        pl = get_plugin('阿尔贝西')

        # 1. priority_bonus 不影响变化技（如 500 恶魔之盾）
        g.info(0)[1]['local']['xushi'] = g.turn + 2
        status_skill = SimpleNamespace(category='变化', element='恶魔')
        pwr_skill = SimpleNamespace(category='魔法', element='恶魔')
        self.assertEqual(pl.priority_bonus(g, 0, ab, g.info(0)[1], status_skill), 0)
        self.assertEqual(pl.priority_bonus(g, 0, ab, g.info(0)[1], pwr_skill), 1)

        # 2. 虚实强化 1452 仅计敌方场下存活宠，排除前排
        g.battle.teams[1].members[0].stages = {'攻击': 6, '魔攻': 6}
        g.battle.teams[1].members[1].stages = {'速度': 2}
        cast_1452 = SimpleNamespace(
            key=1452, i=0, j=1, l=g.info(0)[1]['local'], turn=g.turn,
            b=g.battle, u=g.battle.teams[0].front, v=g.battle.teams[1].front,
        )
        params = pl.on_attack_params(cast_1452)
        self.assertEqual(params['atk_stage_override'], 2)
        strikes = []
        cast_after = SimpleNamespace(
            p=ab, key=1452, i=0, j=1, l=g.info(0)[1]['local'], turn=g.turn,
            b=g.battle, v=g.battle.teams[1].front, out={}, output=100,
            strike=lambda amt: strikes.append(amt),
        )
        pl.on_cast_after(cast_after)
        self.assertEqual(strikes, [30])

        # 3. 3244 奇正取物防/魔防较高正面强化（最低 -3）
        g.info(0)[1]['local'].pop('xushi', None)
        g.info(0)[1]['local']['qizheng'] = g.turn + 2
        g.battle.teams[1].members[0].stages = {'防御': 4, '魔防': 1}
        cast_3244 = SimpleNamespace(
            key=3244, i=0, j=1, l=g.info(0)[1]['local'], turn=g.turn,
            b=g.battle, u=g.battle.teams[0].front, v=g.battle.teams[1].front,
        )
        self.assertEqual(pl.on_attack_params(cast_3244)['def_stage_override'], -3)

        # 4. 狡黠 ⑤ 仅 n>100 耗层限伤 100
        g._segment_effective = True
        g.info(0)[1]['jiaoxia'] = 3
        n1, cap1 = pl.on_segment_after_merge(g, 0, ab, g.info(0)[1], 100, None)
        self.assertEqual((n1, cap1, g.info(0)[1]['jiaoxia']), (100, None, 3))
        n2, cap2 = pl.on_segment_after_merge(g, 0, ab, g.info(0)[1], 101, None)
        self.assertEqual((n2, cap2, g.info(0)[1]['jiaoxia']), (101, 100, 2))

        # 5. 3242 后手 miss 不触发额外回合，先手 miss 触发
        g2 = _game([ladder.load('阿尔贝西', skills=(3240, 3241, 3242, 3244))], [ladder.load('俄尔普斯')])
        g2.selected[1] = 0
        c_late_miss = SimpleNamespace(
            key=3242, follow=False, first=False, i=0, g=g2, l=g2.info(0)[1]['local'], k=2,
        )
        pl.on_cast_before_script(c_late_miss, False)
        self.assertFalse(c_late_miss.l.get('bubian_enhanced'))
        c_first_miss = SimpleNamespace(
            key=3242, follow=False, first=True, i=0, g=g2, l=g2.info(0)[1]['local'], k=2,
        )
        pl.on_cast_before_script(c_first_miss, False)
        self.assertTrue(c_first_miss.l.get('bubian_enhanced'))
        self.assertIn(2, c_first_miss.l.get('follow', ()))

    def test_2542_excludes_self_and_heals_50_pct_lost(self):
        ab = ladder.load('阿尔贝西', skills=(3240, 3241, 2542, 3244))
        foe = ladder.load('俄尔普斯')
        g = _game([ab], [foe])
        u = g.battle.teams[0].front
        u.hp = u.maximum - 200
        restored = []
        healed = []
        c = SimpleNamespace(
            first=True, i=0, j=1, k=2, own=[4, 5, 1, 5],
            u=u, v=g.battle.teams[1].front, q=foe, power=100,
            delete=lambda *a, **kw: None,
            restore=lambda n, slots=None: restored.append((n, slots)),
            heal=lambda amt: healed.append(amt),
        )
        skill_2542(c)
        self.assertEqual(restored, [(2, [0])])
        self.assertEqual(healed, [150])  # 50 + 200 * 50 // 100


class TestBatch58Hesu(unittest.TestCase):
    def test_2058_drain_capped_at_800(self):
        hs = ladder.load('赫苏', skills=(3176, 3177, 3178, 2058))
        foe = ladder.load('俄尔普斯')
        g = _game([hs], [foe])
        g.battle.teams[1].front.maximum = 10000
        strikes, healed = [], []
        c = SimpleNamespace(
            g=g, i=0, j=1, v=g.battle.teams[1].front,
            strike=lambda amt: strikes.append(amt),
            heal=lambda amt: healed.append(amt),
        )
        skill_2058(c)
        self.assertEqual(strikes, [800])
        self.assertEqual(healed, [800])

    def test_3177_uses_own_hp_3178_ceil_3179_clears_prio(self):
        hs = ladder.load('赫苏')
        foe = ladder.load('俄尔普斯')
        g = _game([hs], [foe])
        pl = get_plugin('赫苏')

        # 3177 固伤按自身当前精力 20%（上限 120）
        u = g.battle.teams[0].front
        v = g.battle.teams[1].front
        u.hp = 200
        v.hp = 500
        strikes = []
        c_3177 = SimpleNamespace(
            follow=False, l=g.info(0)[1]['local'], k=1, turn=g.turn, i=0, j=1,
            u=u, v=v, a=g.battle.teams[0],
            status=lambda *a: None, field=lambda *a: None,
            extend_sustain=lambda *a: None,
            strike=lambda amt: strikes.append(amt),
            delete=lambda *a: None, restore=lambda *a: None,
        )
        pl.skill_3177(c_3177)
        self.assertEqual(strikes, [40])  # 200 * 20 // 100

        # 3178 奇数正面强化总和向上取整：pos_sum=3 -> 2 + (3+1)//2 = 4
        v.stages = {'攻击': 2, '速度': 1}
        g.selected[1] = 0
        deleted = []
        c_3178 = SimpleNamespace(
            g=g, i=0, j=1, u=u, v=v, l=g.info(0)[1]['local'],
            field=lambda *a: True,
            delete=lambda n, slots=None: deleted.append((n, slots)),
        )
        pl.skill_3178(c_3178)
        self.assertEqual(deleted, [(4, [0])])

        # 3179 主动使用后清除 zhenze_danhe_prio
        g.info(0)[1]['local']['zhenze_danhe_prio'] = 2
        c_3179 = SimpleNamespace(
            l=g.info(0)[1]['local'], i=0, j=1, k=3, u=u, b=g.battle, first=True,
            out={}, delete=lambda *a: None, restore=lambda *a, **kw: None,
            heal=lambda *a: None,
        )
        pl.skill_3179(c_3179)
        self.assertNotIn('zhenze_danhe_prio', g.info(0)[1]['local'])


class TestBatch58Momautu(unittest.TestCase):
    def test_taishan_wotu_20_pct_and_2209_caps(self):
        mm = ladder.load('谟玛乌图', skills=(3117, 3118, 1768, 2209))
        foe = ladder.load('俄尔普斯')
        g = _game([mm], [foe])
        pl = get_plugin('谟玛乌图')
        self.assertEqual(pl.taishan_heal_pct, 20)
        cast_ground(g, 0, '沃土', 4, True)
        healed = []
        c_ts = SimpleNamespace(
            g=g, i=0, j=1, u=g.battle.teams[0].front, v=g.battle.teams[1].front,
            plugin=pl, output=100,
            strike=lambda amt: None, heal=lambda amt: healed.append(amt), splash=lambda amt: None,
        )
        _after_1768(c_ts)
        self.assertEqual(healed, [g.battle.teams[0].front.maximum * 20 // 100])

        # 2209 疾风无盾上限 240，非疾风上限 270
        g.battle.teams[0].front.stages = {'速度': 6}
        g.battle.teams[1].front.stages = {'速度': -6}
        g.battle.teams[0].front.shield = 0
        cast_ground(g, 0, '疾风', 4, True, force=True)
        c_jg1 = SimpleNamespace(
            g=g, k=3, u=g.battle.teams[0].front, v=g.battle.teams[1].front, p=mm, q=foe,
            out={'check': {'hit': True}}, power=120,
            restore=lambda *a, **kw: None, delete=lambda *a: None,
        )
        skill_2209(c_jg1)
        self.assertEqual(c_jg1.power, 240)
        cast_ground(g, 0, '血月', 4, True, force=True)
        c_jg2 = SimpleNamespace(
            g=g, k=3, u=g.battle.teams[0].front, v=g.battle.teams[1].front, p=mm, q=foe,
            out={'check': {'hit': True}}, power=120,
            restore=lambda *a, **kw: None, delete=lambda *a: None,
        )
        skill_2209(c_jg2)
        self.assertEqual(c_jg2.power, 270)

    def test_balance_missing_counts_as_3_3118_heal_3119_del_and_env(self):
        mm = ladder.load('谟玛乌图', skills=(3119, 3120, 1768, 2209))
        foe = ladder.load('俄尔普斯')
        g = _game([mm], [foe])
        pl = get_plugin('谟玛乌图')
        self.assertEqual(pl._pp_pair(g, 0, 0, mm), (3, 3))

        # 3118 首回合回 25% 最大精力；非连续额外回 50% 威伤，连续不再回 50%
        mm2 = ladder.load('谟玛乌图', skills=(3117, 3118, 3119, 3120))
        g2 = _game([mm2], [ladder.load('俄尔普斯')])
        healed = []
        c_3118 = SimpleNamespace(
            g=g2, i=0, u=g2.battle.teams[0].front, b=g2.battle, p=mm2, k=1,
            l=g2.info(0)[1]['local'], first=True,
            extend_sustain=lambda *a: None, sustain=lambda *a: None,
            field=lambda *a: None, delete=lambda *a: None,
            heal=lambda amt: healed.append(amt),
        )
        pl.skill_3118(c_3118)
        self.assertEqual(healed, [g2.battle.teams[0].front.maximum * 25 // 100])
        healed.clear()
        c_after = SimpleNamespace(
            g=g2, i=0, a=g2.battle.teams[0], p=mm2, key=3118, k=1,
            u=g2.battle.teams[0].front, output=200,
            l={'_shenxing_after': True, 'previous_cast': 0},
            heal=lambda amt: healed.append(amt),
        )
        pl.on_cast_after(c_after)
        self.assertEqual(healed, [100])
        healed.clear()
        c_after_cont = SimpleNamespace(
            g=g2, i=0, a=g2.battle.teams[0], p=mm2, key=3118, k=1,
            u=g2.battle.teams[0].front, output=200,
            l={'_shenxing_after': True, 'previous_cast': 1},
            heal=lambda amt: healed.append(amt),
        )
        pl.on_cast_after(c_after_cont)
        self.assertEqual(healed, [])

        # 3119 受伤+有负面 -> 删 3 PP；无环境不写先手 -1；有环境写先手 -1 且仅限 3119
        g2.hurt[0] = 50
        g2.battle.teams[0].front.stages = {'防御': -1}
        deleted = []
        c_3119 = SimpleNamespace(
            g=g2, i=0, u=g2.battle.teams[0].front, b=g2.battle, p=mm2, k=2,
            l=g2.info(0)[1]['local'], own=g2.pp[0][0], out={}, turn=g2.turn, power=135,
            status=lambda *a: None, delete=lambda n: deleted.append(n),
            restore=lambda *a, **kw: None, heal=lambda *a: None,
        )
        pl.skill_3119(c_3119)
        self.assertEqual(deleted, [3])
        self.assertNotIn('huanchou_prio_down_turn', c_3119.l)
        cast_ground(g2, 0, '沃土', 4, True)
        pl.skill_3119(c_3119)
        self.assertEqual(c_3119.l.get('huanchou_prio_down_turn'), g2.turn + 1)
        g2.turn += 1
        self.assertEqual(pl.priority_bonus(g2, 0, mm2, g2.info(0)[1], mm2.skills[2]), -1)
        self.assertEqual(pl.priority_bonus(g2, 0, mm2, g2.info(0)[1], mm2.skills[0]), 0)


class TestBatch58Phoenix(unittest.TestCase):
    def test_2564_cap_1000_and_same_alive_scale(self):
        ph = ladder.load('乾镜双凤')
        foe = ladder.load('俄尔普斯')
        g = _game([ph, ladder.load('俄尔普斯')], [ladder.load('乾镜双凤'), foe])
        pl = get_plugin('乾镜双凤')
        u = g.battle.teams[0].front
        u.stages = {'攻击': 6, '魔攻': 6, '速度': 6}
        healed = []
        c = SimpleNamespace(
            g=g, i=0, j=1, u=u, v=g.battle.teams[1].front, b=g.battle, p=ph,
            l=g.info(0)[1]['local'], turn=g.turn,
            heal=lambda amt: (healed.append(amt) or amt),
            extend_sustain=lambda *a: None, sustain=lambda *a: None,
            field=lambda *a: None, strike=lambda *a: None,
        )
        pl.skill_2564(c)
        self.assertEqual(healed, [1000])

        # 同顺位只有 0 号位均存活 -> pairs=1, same_alive=1 -> 105%
        g.info(0)[1]['local']['luanfeng'] = g.turn + 2
        g.battle.teams[1].members[1].hp = 0
        cast_sc = SimpleNamespace(
            g=g, i=0, b=g.battle, l=g.info(0)[1]['local'], turn=g.turn, scale=100,
        )
        pl.on_attack_scale(cast_sc)
        self.assertEqual(cast_sc.scale, 105)

    def test_2566_same_skill_only_and_50_pct_heal(self):
        ph = ladder.load('乾镜双凤')
        foe = ladder.load('俄尔普斯')
        g = _game([ph], [foe])
        pl = get_plugin('乾镜双凤')
        g.selected[1] = 0
        g.info(1)[1]['local']['previous_cast'] = 1  # 不同技能（即使同类别）
        deleted = []
        c = SimpleNamespace(
            g=g, i=0, j=1, u=g.battle.teams[0].front, p=ph, q=foe,
            r=g.info(1)[1]['local'], l=g.info(0)[1]['local'], out={'check': {'hit': True}},
            delete=lambda n, slots=None: deleted.append((n, slots)),
        )
        pl.skill_2566(c)
        # 走异技分支（分别删 slot 0 和 slot 1 的 ceil(20%*max_pp)），而非同技群删全技 2 PP
        self.assertEqual(deleted, [(2, [0]), (2, [1])])

        # 天气下低血 (<30%) 回血提至 50% 威伤
        cast_ground(g, 0, '暴晒', 4, True)
        g.battle.teams[0].front.hp = 50
        healed = []
        c_after = SimpleNamespace(
            g=g, i=0, j=1, key=2566, l={'_linchu_after': True},
            u=g.battle.teams[0].front, v=g.battle.teams[1].front, output=200,
            strike=lambda *a: None, heal=lambda amt: healed.append(amt),
        )
        pl.on_cast_after(c_after)
        self.assertEqual(healed, [100])


class TestBatch58Qiankun(unittest.TestCase):
    def test_3694_dr_60_and_bloodline_scale_and_restore_all(self):
        qk = ladder.load('乾坤武圣')
        foe = ladder.load('俄尔普斯')
        g = _game([qk], [foe])
        pl = get_plugin('乾坤武圣')
        g.info(0)[1]['local']['dichen'] = g.turn + 2
        g._segment_enemy = True
        g.info(1)[1]['mozhang'] = True
        _, fixed, _ = pl.on_segment_pre(g, 0, qk, g.info(0)[1], 0, 100, None, (), [])
        self.assertEqual(fixed, 30)  # 100 - (60 + 10*1)

        # 魔障增伤 120% + 5% * 斩业（4 层 -> 140%）
        g.info(0)[1]['local']['zhanye'] = 4
        cast_sc = SimpleNamespace(
            g=g, i=0, j=1, p=qk, follow=False, s=qk.skills[2],
            l=g.info(0)[1]['local'], scale=100,
        )
        pl.on_attack_scale(cast_sc)
        self.assertEqual(cast_sc.scale, 140)

        # 魔障被动回全技能 1 PP（含本技能）
        restored = []
        c_pas = SimpleNamespace(
            p=qk, follow=False, i=0, j=1, s=qk.skills[2], k=2, n=g.info(1)[1],
            delete=lambda *a: None,
            restore=lambda n, **kw: restored.append((n, kw)),
        )
        pl.on_cast_passive(c_pas)
        self.assertEqual(restored, [(1, {})])

    def test_3696_equal_hp_and_first_use_3698_own_empty_3697_25_pct(self):
        qk = ladder.load('乾坤武圣')
        foe = ladder.load('俄尔普斯')
        g = _game([qk], [foe])
        pl = get_plugin('乾坤武圣')
        u = g.battle.teams[0].front
        v = g.battle.teams[1].front
        u.hp = v.hp = 300
        cast_cert = SimpleNamespace(key=3696, i=0, j=1, p=qk, follow=False, s=qk.skills[2], g=g, u=u, v=v)
        self.assertTrue(pl.on_check_certain(cast_cert, False))

        # 3696 首次使用先累计次数 -> +15 威
        c_3696 = SimpleNamespace(
            l=g.info(0)[1]['local'], r=g.info(1)[1]['local'], p=qk, k=2,
            u=u, v=v, power=90, own=[5, 5, 5, 5], enemy=[5, 5, 5, 5],
            field=lambda *a: None, delete=lambda *a: None, restore=lambda *a, **kw: None,
        )
        pl.skill_3696(c_3696)
        self.assertEqual(c_3696.power, 105)

        # 3698 仅自身空 PP 时删 2 PP；敌有空 PP 但自身无空 PP 仍删 1 PP
        deleted = []
        c_3698 = SimpleNamespace(
            g=g, i=0, j=1, k=3, b=g.battle, m=g.info(0)[1], l=g.info(0)[1]['local'],
            u=u, v=v, p=qk, q=foe, s=qk.skills[3], power=120,
            own=[5, 5, 5, 5], enemy=[0, 5, 5, 5],
            delete=lambda n: deleted.append(n), status=lambda *a: None,
            restore=lambda *a, **kw: None, strike=lambda *a, **kw: None,
        )
        pl.skill_3698(c_3698)
        self.assertEqual(deleted, [1])

        # 3697 后续回血 40 + 25% * output
        healed = []
        c_after = SimpleNamespace(
            follow=False, l={'bore_heal_window': g.turn}, turn=g.turn,
            key=3696, output=200, p=qk, i=0, j=1, out={},
            heal=lambda amt: healed.append(amt),
        )
        pl.on_cast_after(c_after)
        self.assertEqual(healed, [90])


if __name__ == '__main__':
    unittest.main()
