import sqlite3
from pathlib import Path
from unittest import TestCase

import arena
import ladder
import pets
from pets.base import PetPlugin
from workbench import Workbench


class PetPluginDecouplingTests(TestCase):
    def test_all_21_types_mapped(self):
        self.assertEqual(set(ladder.TYPES), set(range(1, 22)))
        with sqlite3.connect(ladder.DB) as con:
            codes = {
                int(x.strip())
                for (ts,) in con.execute('SELECT DISTINCT types FROM pets WHERE types IS NOT NULL')
                for x in str(ts).split(',')
                if x.strip().isdigit()
            }
        self.assertTrue(codes <= set(ladder.TYPES))

    def test_non_three_cost_and_21_type_plugin_lifecycle(self):
        registered = set(pets.REGISTRY)
        with sqlite3.connect(ladder.DB) as con:
            rows = con.execute(
                'SELECT pet, pet_id, magic FROM pets WHERE magic != 3 AND pet IN (SELECT pet FROM talents GROUP BY pet HAVING COUNT(*)=1)'
            ).fetchall()
            row = next((r for r in rows if r[0] not in registered), rows[0] if rows else None)
            self.assertIsNotNone(row)
            pet_name, pet_id, magic = row
            sids = [
                r[0]
                for r in con.execute(
                    'SELECT skill_id FROM skills WHERE pet_id=? ORDER BY line_seen LIMIT 4',
                    (pet_id,),
                )
            ]
        self.assertEqual(len(sids), 4)

        class DemoPlugin(PetPlugin):
            name = pet_name
            default_skills = tuple(sids)
            skill_tips = {'__demo_tip__': '测试动态提示'}

            def entry_shield(self, pet):
                return 123 if pet.awake else 0

        prev = pets.get_plugin(pet_name)
        pets.register(DemoPlugin())
        arena.refresh_catalog()
        try:
            loaded = ladder.load(pet_name)
            self.assertEqual(loaded.cost, magic)
            self.assertEqual(loaded.pid, pet_id)
            g = ladder.LadderGame([[loaded], [ladder.load(ladder.INK)]], seed=7)
            self.assertEqual(g.battle.teams[0].front.shield, 123)

            init_data = Workbench(Path('__no_plugin_session__')).call('init', None)
            self.assertIn(pet_name, init_data['pets'])
            self.assertEqual(init_data['pets'][pet_name]['cost'], magic)
            self.assertEqual(init_data['pets'][pet_name]['pid'], pet_id)
            self.assertIn('__demo_tip__', init_data['tips'])
        finally:
            if prev is None:
                pets.unregister(pet_name)
            else:
                pets.register(prev)
            arena.refresh_catalog()

    def test_shared_skill_registry_and_o1_indexes(self):
        self.assertIn(1452, pets.SKILL_REGISTRY)
        self.assertIn(1357, pets.SKILL_REGISTRY)
        self.assertIn(1540, pets.SKILL_REGISTRY)
        self.assertTrue(pets.is_self_target_skill(3910))
        self.assertTrue(pets.is_protected_skill(3748))
        self.assertTrue(pets.is_own_restore_exception(3748))

        @pets.register_skill(999001, name='测试共用技', self_target=True, protected=True, tip='共用提示')
        def _tmp(c):
            c.out['shared_ran'] = True

        try:
            self.assertTrue(pets.is_self_target_skill(999001))
            self.assertTrue(pets.is_protected_skill(999001))
            self.assertEqual(pets.all_skill_tips().get('测试共用技'), '共用提示')
        finally:
            pets.unregister_skill(999001)
        self.assertFalse(pets.is_self_target_skill(999001))

    def test_status_badges_observe_and_policy_visibility(self):
        a = arena.Arena(arena.defaults())
        a.step('m0', 'm0')
        obs = a.observe()
        self.assertIn('badges', obs)
        self.assertIsInstance(obs['badges'], list)
        self.assertEqual(len(obs['badges']), 2)
        p0 = a.policy(0)
        p1 = a.policy(1)
        self.assertIn('badges', p0['own'])
        self.assertNotIn('badges', p1['opponent'])

    def test_multi_skill_pool_selection_and_init_payload(self):
        registered = set(pets.REGISTRY)
        with sqlite3.connect(ladder.DB) as con:
            rows = con.execute(
                'SELECT p.pet, p.pet_id FROM pets p JOIN skills s USING(pet_id) '
                'WHERE p.pet IN (SELECT pet FROM talents GROUP BY pet HAVING COUNT(*)=1) '
                'GROUP BY p.pet_id HAVING COUNT(*) >= 5'
            ).fetchall()
            row = next((r for r in rows if r[0] not in registered), rows[0] if rows else None)
            self.assertIsNotNone(row)
            pet_name, pet_id = row
            sids = [
                r[0]
                for r in con.execute(
                    'SELECT skill_id FROM skills WHERE pet_id=? ORDER BY line_seen',
                    (pet_id,),
                )
            ]
        self.assertGreaterEqual(len(sids), 5)

        class PoolPlugin(PetPlugin):
            name = pet_name
            default_skills = tuple(sids[:4])
            skill_pool = tuple(sids)

        prev = pets.get_plugin(pet_name)
        pets.register(PoolPlugin())
        arena.refresh_catalog()
        try:
            init_data = Workbench(Path('__no_pool_session__')).call('init', None)
            pool = init_data['presets'][pet_name]['pool']
            self.assertEqual(len(pool), len(sids))
            cfg = arena.defaults()
            cfg['teams'][0][0] = dict(arena.build(pet_name), skill_ids=[sids[4], sids[1], sids[2], sids[3]])
            a = arena.Arena(cfg)
            self.assertEqual(a.game.spec[0][0].skills[0].sid, sids[4])
        finally:
            if prev is None:
                pets.unregister(pet_name)
            else:
                pets.register(prev)
            arena.refresh_catalog()
