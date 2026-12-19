"""Batch 21 回归单测：删PP 3处、碎镜冰龙王7处、战钺蟠龙2415联动、混沌石王1725、斗战胜佛2134。"""
import inspect
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

D2 = Path(__file__).resolve().parent
if str(D2) not in sys.path:
    sys.path.insert(0, str(D2))

from pets.cynthia import CynthiaPlugin
from pets.huiyue_tuwang import HuiyueTuwangPlugin
from pets.anmailun import AnmailunPlugin
from pets.suijing_binglongwang import SuijingBinglongwangPlugin
from pets.zhanyue_panlong import ZhanyuePanlongPlugin
from pets.chaos_stone import ChaosStonePlugin
from pets.douzhan_shengfo import DouzhanShengfoPlugin


class TestBatch21Fixes(unittest.TestCase):
    def test_cynthia_3492_deletes_only_active_slot_3pp(self):
        plugin = CynthiaPlugin()
        deleted = []
        u = SimpleNamespace(ticks={}, stages={}, defence={}, maximum=500, hp=400, change=lambda *a, **kw: {'old': 0, 'new': 0}, cleanse_down=lambda **kw: None)
        g = SimpleNamespace(selected=[0, 2])
        c = SimpleNamespace(
            i=0, j=1, u=u, v=SimpleNamespace(hp=300),
            m={'plucked_count': 0}, l={}, r={'cast': 2}, g=g,
            p=SimpleNamespace(skills=[]), own=[5, 5, 5, 5], power=110,
            status=lambda s: None,
            delete=lambda n, slots=None: deleted.append((n, slots)),
            strike=lambda n: None, heal=lambda n: None,
            restore=lambda n, slots=None: None,
        )
        plugin.skill_3492(c)
        self.assertEqual(deleted, [(3, [2])])

        # No active cast this turn -> do NOT delete using last/follow
        deleted.clear()
        c.r = {}
        plugin.skill_3492(c)
        self.assertEqual(deleted, [])

    def test_huiyue_2036_deletes_2pp_all(self):
        plugin = HuiyueTuwangPlugin()
        deleted = []
        u = SimpleNamespace(maximum=500, hp=500)
        v = SimpleNamespace(stages={'攻击': 1}, change=lambda *a, **kw: {'old': 1, 'new': 0})
        c = SimpleNamespace(
            i=0, j=1, k=0, u=u, v=v, l={},
            a=SimpleNamespace(bench=lambda: []),
            g=SimpleNamespace(spec=[[], []]),
            own=[5, 5, 5, 5],
            field=lambda name, turns: True,
            heal=lambda n: None,
            delete=lambda n, slots=None: deleted.append((n, slots)),
            restore=lambda n, exclude=None, slots=None: None,
        )
        plugin.on_skill(c, 2036)
        self.assertEqual(deleted, [(2, None)])

    def test_anmailun_3404_base_delete_1_cap_2(self):
        plugin = AnmailunPlugin()
        for theo_total, expected_del in [(0, 1), (1, 1), (2, 2), (5, 2)]:
            deleted = []
            u = SimpleNamespace(stages={})
            c = SimpleNamespace(
                key=3404, follow=False, output=100, u=u, v=SimpleNamespace(hp=200),
                l={'_sifeng_after_halve': True, '_sifeng_theo_total': theo_total},
                s=SimpleNamespace(category='物理', element='土'),
                m={'shajin': 0}, turn=1,
                delete=lambda n, slots=None: deleted.append((n, slots)),
            )
            plugin.on_cast_after(c)
            self.assertEqual(deleted, [(expected_del, None)], f"theo_total={theo_total}")

    def test_suijing_7_fixes(self):
        plugin = SuijingBinglongwangPlugin()
        src = inspect.getsource(SuijingBinglongwangPlugin)
        # 1. Lead-only initial 6 layers
        self.assertIn("if old is None and not mem.get('shuangqi_first_entered'):", src)
        # 2. Shield 15/layer cap 180
        self.assertIn("front.give_shield(min(180, 15 * cur))", src)
        # 3. Fixed stage cap 2
        self.assertIn("cap = 2", src)
        # 4. Liejing first-hit boost only outside hail
        self.assertIn("if c.g.fields.weather.active != '冰雹':", src)
        # 5. Liejing follow-up magic coeff 5%
        self.assertIn("ma * 5 // 100", src)
        # 6. Duanyue fixed dmg 30 + 10*sq cap 150
        self.assertIn("cast.strike(min(150, 30 + 10 * sq))", src)
        # 7. Duanyue excess fixed 1 PP delete/restore
        self.assertIn("cast.delete(1, [foe_sel])", src)
        self.assertIn("cast.restore(1, slots=[0])", src)

    def test_zhanyue_2415_hurt_link_restores_2412(self):
        plugin = ZhanyuePanlongPlugin()
        calls = []
        g = SimpleNamespace(
            pp=[[], [[7, 2]]],
            change_pp=lambda side, delta, slots=None, member=None: calls.append((side, delta, slots, member)),
        )
        cast = SimpleNamespace(
            i=0, j=1, turn=3, r={'zhentian_turn': 3},
            d=SimpleNamespace(active=0),
            q=SimpleNamespace(skills=[SimpleNamespace(sid=2415), SimpleNamespace(sid=2412)]),
            g=g,
        )
        plugin.on_power_hit_reflect(cast, 100, {'power_output': 80})
        self.assertEqual(calls, [(1, 1, [1], 0)])

        # Not triggered when 2415 PP > 7
        calls.clear()
        g.pp[1][0] = [8, 2]
        plugin.on_power_hit_reflect(cast, 100, {'power_output': 80})
        self.assertEqual(calls, [])

    def test_chaos_stone_skill_pool_includes_1725(self):
        self.assertIn(1725, ChaosStonePlugin.skill_pool)

    def test_douzhan_2134_uses_change_instead_of_direct_stage_write(self):
        plugin = DouzhanShengfoPlugin()
        changes = []
        u = SimpleNamespace(
            maximum=500, hp=400,
            stages={'攻击': -1, '防御': 0, '魔防': 0, '速度': 2},
            change=lambda st, delta: changes.append((st, delta)),
        )
        c = SimpleNamespace(
            follow=False, u=u, l={},
            sustain=lambda k, v: None,
            heal=lambda n: None,
        )
        plugin.skill_2134(c)
        self.assertEqual(changes, [('攻击', 3), ('防御', 1), ('魔防', 1)])
        # Verify stages dict wasn't directly mutated bypassing change()
        self.assertEqual(u.stages['攻击'], -1)



    def test_supplemental_meta_6_attack_types(self):
        from pets.common_skills import SUPPLEMENTAL_META
        expected = {
            90039: 1,  # 1554 倾城
            90040: 2,  # 1433 虚诱掩杀
            90041: 2,  # 1657 惜玉
            90042: 2,  # 1698 金秋路霸
            90052: 1,  # 3999 裂镜封川
            90054: 1,  # 4001 衔溟缀凇
        }
        for sid, at in expected.items():
            self.assertEqual(SUPPLEMENTAL_META[sid]['attack_type'], at, f"sid={sid}")

    def test_1525_execute_threshold_199_vs_200(self):
        from pets.common_skills import skill_1525
        # hp = 199 -> cancel power, deal 999 fixed damage
        strikes = []
        c199 = SimpleNamespace(i=0, j=1, v=SimpleNamespace(hp=199), power=120, strike=lambda n: strikes.append(n))
        skill_1525(c199)
        self.assertEqual(c199.power, 0)
        self.assertEqual(strikes, [999])

        # hp = 200 -> keep normal power, no 999 execute
        strikes.clear()
        c200 = SimpleNamespace(i=0, j=1, v=SimpleNamespace(hp=200), power=120, strike=lambda n: strikes.append(n))
        skill_1525(c200)
        self.assertEqual(c200.power, 120)
        self.assertEqual(strikes, [])

    def test_replay_roster_common_move_1725(self):
        import replay_roster as rr
        mv = rr.common_move(1725)
        self.assertIsNotNone(mv)
        self.assertEqual(mv.name, '爆裂碎击')
        self.assertEqual(mv.sid, 1725)

if __name__ == '__main__':
    unittest.main()
