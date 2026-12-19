"""Batch 22 回归单测：提亚(2393)、魔神武王(2531)、敖潜(2535)及血脉 6 激流。"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

D2 = Path(__file__).resolve().parent
if str(D2) not in sys.path:
    sys.path.insert(0, str(D2))

import pets
from pets.tiya import TiyaPlugin
from pets.moshen_wuwang import MoshenWuwangPlugin
from pets.aoqian import AoqianPlugin


def make_unit(hp=400, max_hp=500, shield=0, stages=None, types=('水',)):
    u = SimpleNamespace(
        hp=hp, maximum=max_hp, shield=shield,
        stages=dict(stages or {}), ticks={}, defence={}, buffs={}, rates=lambda *a: [],
        immune_down=False, types=types,
    )
    def give_shield(n):
        u.shield = max(u.shield, n)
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
    u.give_shield = give_shield
    u.change = change
    u.cleanse_down = lambda **kw: None
    u.combat_stage = lambda k: u.stages.get(k, 0)
    return u


class TestBatch22Plugins(unittest.TestCase):
    def test_plugins_registered_and_common_skills_reused(self):
        self.assertIsNotNone(pets.get_plugin('提亚'))
        self.assertIsNotNone(pets.get_plugin('魔神武王'))
        self.assertIsNotNone(pets.get_plugin('敖潜'))
        self.assertIn(1147, TiyaPlugin.skill_pool)
        self.assertIn(1357, TiyaPlugin.skill_pool)

    def test_tiya_1743_and_1744(self):
        pl = TiyaPlugin()
        guards = []
        u = make_unit(hp=400, max_hp=500)
        v = make_unit(hp=400, max_hp=500, stages={'攻击': 2, '魔攻': 2})
        a = SimpleNamespace(active=0, expel_guard=lambda ok, duration=None, source=None: guards.append((ok, duration, source)))
        c = SimpleNamespace(
            i=0, j=1, k=0, turn=1, u=u, v=v, a=a, l={}, r={},
            extend_sustain=lambda k, v: None, sustain=lambda k, v: None,
            status=lambda s: None, heal=lambda n: None, restore=lambda n, exclude=None: None,
        )
        pl.on_skill(c, 1743)
        self.assertEqual(u.shield, 500)
        self.assertEqual(v.stages.get('攻击', 0), 0)
        self.assertEqual(guards, [(True, 4, 0)])

        # 1744 with shield -> fears foe & applies 30%+5*4=50% weak
        statuses = []
        v.stages = {'攻击': 2, '魔攻': 2}
        c.status = lambda s: statuses.append(s)
        pl.on_skill(c, 1744)
        self.assertEqual(c.r['power_weak']['pct'], 50)
        self.assertEqual(statuses, ['恐惧'])

        # 1744 without shield -> heals 80% missing HP and restores 1 PP
        u.shield = 0
        u.hp = 300
        heals, restores = [], []
        c.heal = lambda n: heals.append(n)
        c.restore = lambda n, exclude=None: restores.append((n, exclude))
        pl.on_skill(c, 1744)
        self.assertEqual(heals, [160])
        self.assertEqual(restores, [(1, 0)])

    def test_moshen_1908_1909_1427_1486(self):
        pl = MoshenWuwangPlugin()
        fields, heals, strikes = [], [], []
        u = make_unit(hp=300, max_hp=500, types=('武', '恶魔'))
        v = make_unit(hp=500, max_hp=500, stages={'攻击': 2, '防御': 1}, types=('普通',))
        g = SimpleNamespace(
            fields=SimpleNamespace(weather=SimpleNamespace(active='血月'), environment=SimpleNamespace(active='')),
            common_field=lambda: '',
            rng=SimpleNamespace(randint=lambda a, b: 25),
        )
        c = SimpleNamespace(
            i=0, j=1, k=0, turn=1, follow=False, power=100, u=u, v=v, g=g,
            p=SimpleNamespace(attack=300), l={}, r={},
            extend_sustain=lambda k, v: None, sustain=lambda k, v: None,
            field=lambda n, t, force=False: fields.append((n, t, force)),
            heal=lambda n: heals.append(n),
            strike=lambda n: strikes.append(n),
            status=lambda s: '免疫',
        )
        pl.on_skill(c, 1908)
        self.assertIn(('血月', 5, True), fields)
        self.assertEqual(heals, [150])

        # 1909 in blood moon: 20% max HP strike/heal + 30% reduction + dodge on fear immune
        heals.clear()
        pl.on_skill(c, 1909)
        self.assertEqual(c.l['moren_pct'], 20)
        self.assertEqual(c.l['moren_red'], 30)
        self.assertEqual(c.l['dodge'], 1)
        self.assertEqual(strikes, [100])
        self.assertEqual(heals, [100])

        # 1427 against Normal type -> doubles fixed damage & resets foe atk/def
        strikes.clear()
        pl.on_skill(c, 1427)
        self.assertEqual(v.stages['攻击'], 0)
        self.assertEqual(v.stages['防御'], 0)
        self.assertTrue(strikes[0] > 0 and strikes[0] % 2 == 0)

        # 1486 miss still buffs attack (+speed on roll<=50)
        u.stages = {}
        c.key = 1486
        pl.on_cast_miss(c)
        self.assertEqual(u.stages.get('攻击'), 1)
        self.assertEqual(u.stages.get('速度'), 1)

    def test_aoqian_jiliu_and_skills(self):
        pl = AoqianPlugin()
        self.assertIn('恐惧', pl.innate_immunities)
        # Bloodline 6 激流: +25% water power damage
        cast = SimpleNamespace(p=SimpleNamespace(awake=True, talent_id=6), s=SimpleNamespace(element='水'), scale=100)
        pl.on_attack_scale(cast)
        self.assertEqual(cast.scale, 125)

        # 1944 in 阴雨 -> dodge turn set + 25% shield + expel_guard 4t
        u = make_unit(hp=400, max_hp=400)
        v = make_unit(hp=400, max_hp=400, stages={'攻击': 2})
        guards = []
        a = SimpleNamespace(active=0, expel_guard=lambda ok, duration=None, source=None: guards.append((ok, duration, source)))
        g = SimpleNamespace(fields=SimpleNamespace(weather=SimpleNamespace(active='阴雨'), environment=SimpleNamespace(active='')))
        c = SimpleNamespace(
            i=0, j=1, k=0, turn=1, last=1, power=120, out={}, u=u, v=v, a=a, g=g, l={},
            p=SimpleNamespace(skills=[SimpleNamespace(sid=1944), SimpleNamespace(sid=1945), SimpleNamespace(sid=1946), SimpleNamespace(sid=1947)]),
            extend_sustain=lambda k, v: None, sustain=lambda k, v: None,
            field=lambda n, t, force=False: True, heal=lambda n: None,
            delete=lambda n, slots=None: None, restore=lambda n, slots=None: None,
            status=lambda s: '免疫',
        )
        pl.on_skill(c, 1944)
        self.assertEqual(u.shield, 100)
        self.assertEqual(c.l['bihai_dodge_turn'], 1)
        self.assertEqual(guards, [(True, 4, 0)])

        # 1945 without shield -> force_crit; resets own positive stages & deletes foe last slot PP
        u.shield = 0
        u.stages = {'攻击': 2, '速度': 1}
        deleted = []
        c.delete = lambda n, slots=None: deleted.append((n, slots))
        pl.on_skill(c, 1945)
        self.assertEqual(u.stages, {'攻击': 0, '速度': 0})
        self.assertEqual(deleted, [(2, [1])])
        self.assertTrue(c.out.get('force_crit'))

        # 1946 -> +1 def/md, heal 50%
        u.stages = {}
        heals = []
        c.heal = lambda n: heals.append(n)
        pl.on_skill(c, 1946)
        self.assertEqual(u.stages['防御'], 1)
        self.assertEqual(u.stages['魔防'], 1)
        self.assertEqual(heals, [200])

        # 1947 -> summon 阴雨 6, delete 2, fear immune restores 1945 & 1946 only
        restored = []
        c.restore = lambda n, slots=None: restored.append((n, slots))
        pl.on_skill(c, 1947)
        self.assertEqual(restored, [(1, [1, 2])])


if __name__ == '__main__':
    unittest.main()
