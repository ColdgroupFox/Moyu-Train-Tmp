"""Batch 23 回归单测：剩余 9 只缺插件老宠 + 血脉 11/56 + 清水女皇 2125 全必中。"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

D2 = Path(__file__).resolve().parent
if str(D2) not in sys.path:
    sys.path.insert(0, str(D2))

import pets
from pets.zemiya import ZemiyaPlugin
from pets.hailabi import HailabiPlugin
from pets.cangliu import CangliuPlugin
from pets.hela import HelaPlugin
from pets.qingqiong_lingquan import QingqiongLingquanPlugin
from pets.qingshui_nvhuang import QingshuiNvhuangPlugin
from pets.keshuiwang import KeshuiwangPlugin
from pets.fengxue_aoshuang import FengxueAoshuangPlugin
from pets.qiwang_cilu import QiwangCiluPlugin


def make_unit(hp=400, max_hp=500, shield=0, stages=None, types=('水',)):
    u = SimpleNamespace(
        hp=hp, maximum=max_hp, shield=shield,
        stages=dict(stages or {}), ticks={}, defence={}, buffs={},
        immune_down=False, types=types,
    )
    def change(st, delta=0, mode=None, force=False, rule=None, bypass_lock=False):
        old = u.stages.get(st, 0)
        if mode == 'reset':
            new = 0
        elif mode == 'invert':
            new = -old
        else:
            new = max(-6, min(6, old + delta))
        u.stages[st] = new
        return {'old': old, 'new': new}
    u.change = change
    u.cleanse_down = lambda **kw: None
    u.rates = lambda *a: []
    u.combat_stage = lambda k: u.stages.get(k, 0)
    u.modify = lambda *a, **kw: None
    return u


class TestBatch23Plugins(unittest.TestCase):
    def test_all_9_plugins_registered(self):
        for name in ('泽米娅', '海拉比', '苍流', '赫拉', '青琼灵犬', '清水女皇', '瞌睡王', '枫雪傲霜', '耆望磁鹿'):
            self.assertIsNotNone(pets.get_plugin(name), f"missing plugin: {name}")
        self.assertIn(399, ZemiyaPlugin.skill_pool)
        self.assertIn(1710, HelaPlugin.skill_pool)

    def test_cangliu_bloodline_11(self):
        pl = CangliuPlugin()
        heals = []
        c = SimpleNamespace(
            p=SimpleNamespace(awake=True, talent_id=11), follow=False,
            u=SimpleNamespace(hp=300), heal=lambda n: heals.append(n),
        )
        pl.on_cast_after(c)
        self.assertEqual(heals, [60])

    def test_qiwang_bloodline_56_and_skills(self):
        pl = QiwangCiluPlugin()
        cast = SimpleNamespace(p=SimpleNamespace(awake=True, talent_id=56), s=SimpleNamespace(element='武'), scale=100)
        pl.on_attack_scale(cast)
        self.assertEqual(cast.scale, 125)

        u = make_unit(types=('武', '电'))
        v = make_unit(hp=300, max_hp=500, types=('普通',))
        heals, fields, strikes = [], [], []
        g = SimpleNamespace(
            spec=[[SimpleNamespace(types=('武',), name='x')], []],
            fields=SimpleNamespace(environment=SimpleNamespace(active='化境'), weather=SimpleNamespace(active='')),
        )
        c = SimpleNamespace(
            i=0, j=1, k=0, turn=1, follow=False, u=u, v=v, g=g, l={}, r={},
            a=SimpleNamespace(active=1),
            p=SimpleNamespace(skills=[SimpleNamespace(element='武', power=100), SimpleNamespace(element='武', power=0)]),
            q=SimpleNamespace(skills=[SimpleNamespace(element='电', power=100)]),
            extend_sustain=lambda k, t: None, sustain=lambda k, t: None,
            field=lambda n, t, force=False: fields.append((n, t, force)),
            heal=lambda n: heals.append(n), strike=lambda n: strikes.append(n),
            splash=lambda n: None, status=lambda s: None, restore=lambda n, slots=None, exclude=None: None,
        )
        pl.on_skill(c, 3303)
        self.assertEqual(heals, [320])
        self.assertEqual(fields, [('化境', 5, True)])

        pl.on_skill(c, 3304)
        self.assertEqual(strikes, [80])  # min(100, 50 + 30)

    def test_qingshui_2125_sure_and_2126(self):
        pl = QingshuiNvhuangPlugin()
        self.assertTrue(pl.on_check_certain(SimpleNamespace(key=2125), False))
        u = make_unit(hp=300, max_hp=500)
        g = SimpleNamespace(hurt=[0, 0])
        c = SimpleNamespace(i=0, u=u, g=g, l={})
        pl.on_skill(c, 2125)
        self.assertEqual(u.stages.get('魔攻'), 1)

        heals = []
        g.hurt[0] = 50
        c.l['qingshui_last_dmg'] = 50
        c.heal = lambda n: heals.append(n)
        pl.on_skill(c, 2125)
        self.assertEqual(heals, [150])

    def test_zemiya_2153_hailabi_1721_hela_1819_qingqiong_2275_keshui_167_fengxue_1423(self):
        # 泽米娅 2153
        zm = ZemiyaPlugin()
        u = make_unit(stages={'攻击': -1})
        v = make_unit(stages={'攻击': 1})
        strikes, heals = [], []
        c = SimpleNamespace(
            i=0, j=1, k=0, first=True, u=u, v=v, l={},
            strike=lambda n: strikes.append(n), heal=lambda n: heals.append(n),
            delete=lambda n: None, restore=lambda n, exclude=None: None,
            field=lambda n, t: True,
        )
        zm.on_skill(c, 2153)
        self.assertEqual(strikes, [150])
        self.assertEqual(heals, [120])

        # 海拉比 1721
        hl = HailabiPlugin()
        deleted = []
        u2 = make_unit()
        v2 = make_unit(stages={})
        c2 = SimpleNamespace(i=0, j=1, u=u2, v=v2, delete=lambda n: deleted.append(n), status=lambda s: '免疫')
        hl.on_skill(c2, 1721)
        self.assertEqual(deleted, [1])
        self.assertEqual(u2.stages.get('魔攻'), 2)

        # 赫拉 1819 follow-up execute <30%
        he = HelaPlugin()
        strikes.clear()
        restored = []
        v3 = make_unit(hp=100, max_hp=500)
        c3 = SimpleNamespace(
            i=0, j=1, follow=True, power=110, v=v3, r={},
            strike=lambda n: strikes.append(n), restore=lambda n, slots=None: restored.append((n, slots)),
        )
        he.on_skill(c3, 1819)
        self.assertEqual(c3.power, 0)
        self.assertEqual(strikes, [9999])
        self.assertEqual(restored, [(2, [0])])

        # 青琼灵犬 2275 sure when foe maxHP > own maxHP
        qq = QingqiongLingquanPlugin()
        self.assertTrue(qq.on_check_certain(SimpleNamespace(key=2275, v=SimpleNamespace(maximum=600), u=SimpleNamespace(maximum=500)), False))

        # 瞌睡王 167 speed -1
        ks = KeshuiwangPlugin()
        u4 = make_unit()
        ks.on_skill(SimpleNamespace(u=u4), 167)
        self.assertEqual(u4.stages.get('速度'), -1)

        # 枫雪傲霜 1423 execute <200
        fxp = FengxueAoshuangPlugin()
        strikes.clear()
        c5 = SimpleNamespace(i=0, j=1, power=100, v=make_unit(hp=199), strike=lambda n: strikes.append(n))
        fxp.on_skill(c5, 1423)
        self.assertEqual(c5.power, 0)
        self.assertEqual(strikes, [999])


if __name__ == '__main__':
    unittest.main()
