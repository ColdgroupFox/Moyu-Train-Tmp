"""全量已接入宠物的数据库一致性、静态防呆与双模式模糊/重放契约测试。"""
from contextlib import closing
import json
from pathlib import Path
from random import Random
import re
import sqlite3
from unittest import TestCase

import arena
import ladder
import pets
from workbench import Workbench


class PetContractTests(TestCase):
    def test_db_metadata_and_ui_init_contracts(self):
        tips = pets.all_skill_tips()
        init_data = Workbench(Path('__no_contract_session__')).call('init', None)

        with closing(sqlite3.connect(ladder.DB.resolve().as_uri() + '?mode=ro', uri=True)) as con:
            con.row_factory = sqlite3.Row
            for name, plugin in pets.REGISTRY.items():
                with self.subTest(pet=name):
                    row = con.execute('SELECT * FROM pets WHERE pet=?', (name,)).fetchone()
                    fallback = row is None
                    if fallback:
                        self.assertIn(name, ('提亚', '敖潜', '枫雪傲霜', '泽米娅', '海拉比', '清水女皇', '瞌睡王', '耆望磁鹿', '苍流', '赫拉', '青琼灵犬', '魔神武王'))
                        row = ladder.fallback_species(name)
                        self.assertEqual(row['pet_id'], arena.PETS[name].pid)
                        self.assertEqual(arena.PETS[name].source, 'replay_p13_metadata.json')
                    self.assertIsNotNone(row)
                    db_skills = {
                        r['skill_id']: r['skill']
                        for r in con.execute('SELECT skill_id, skill FROM skills WHERE pet_id=?', (row['pet_id'],))
                    }
                    if fallback:
                        from replay_roster import META
                        db_skills.update({sid:meta['skill'] for sid,meta in plugin.extra_skill_meta.items()})
                        for sid in plugin.allowed_skills():
                            if str(sid) in META['moves']:
                                db_skills[sid]=META['moves'][str(sid)]['name']
                            move=ladder.load(name,skills=(sid,),con=con).skills[0]
                            self.assertEqual(move.name,db_skills[sid])
                            self.assertIn(move.element,arena.ELEMENTS)
                    for sid in plugin.supplemental_skills:
                        if sid not in db_skills:
                            meta = plugin.extra_skill_meta.get(sid) or con.execute(
                                'SELECT skill FROM skills WHERE skill_id=? LIMIT 1', (sid,)
                            ).fetchone()
                            if meta:
                                db_skills[sid] = meta['skill']
                    db_talents = [
                        (r['bloodline'], r['talent_id'])
                        for r in con.execute('SELECT bloodline, talent_id FROM talents WHERE pet=? ORDER BY talent_id', (name,))
                    ]

                    if fallback and plugin.talent_override[1]:
                        db_talents=[plugin.talent_override]
                    self.assertTrue(1 <= len(plugin.default_skills) <= 4)
                    self.assertEqual(len(set(plugin.default_skills)), len(plugin.default_skills))
                    allowed = plugin.allowed_skills()
                    self.assertTrue(set(plugin.default_skills) <= allowed)
                    self.assertTrue(allowed <= set(db_skills))

                    for sid in allowed:
                        sname = db_skills[sid]
                        self.assertTrue(tips.get(sname), f'{name} 缺少技能提示: {sname}')

                    self.assertIsInstance(plugin.crest, tuple)
                    self.assertEqual(len(plugin.crest), 3)
                    self.assertTrue(all(isinstance(x, str) and x for x in plugin.crest))

                    if db_talents:
                        for _, tid in db_talents:
                            loaded = ladder.load(name, talent_id=tid, con=con)
                            self.assertEqual(loaded.talent_id, tid)
                            compiled, _ = arena.compile_pet(dict(arena.build(name), talent_id=tid))
                            self.assertEqual(compiled.talent_id, tid)
                        with self.assertRaises(ValueError):
                            ladder.load(name, talent_id=999999, con=con)

                    self.assertIn(name, init_data['pets'])
                    self.assertIn(name, init_data['presets'])
                    self.assertEqual(len(init_data['presets'][name]['pool']), len(allowed))
                    self.assertEqual(len(init_data['presets'][name]['talents']), len(db_talents))

    def test_plugin_static_antipatterns(self):
        pets_dir = Path(__file__).resolve().parent / 'pets'
        ui_dir = Path(__file__).resolve().parent / 'ui'
        for py in sorted(pets_dir.glob('*.py')):
            text = py.read_text(encoding='utf-8')
            self.assertNotRegex(text, r"\['rage'\]|\.get\(\s*'rage'", f'{py.name} 禁止使用保留键 rage')
            self.assertNotRegex(text, r"\['immune'\]\s*=", f'{py.name} 禁止直接赋值 local["immune"]，请使用 c.extend_sustain("immune", N) 或 c.protect(N, pct)')
            self.assertNotRegex(text, r"\.get\(\s*'immune'[^)]*\)\s*<\s*c\.turn\s*\+", f'{py.name} 禁止手写 local.get("immune") < turn + N，请使用 c.extend_sustain("immune", N)')
            self.assertNotIn('微端开发', text)
            self.assertNotIn('MoyuClient', text)
        for js in sorted(ui_dir.glob('*.js')):
            text = js.read_text(encoding='utf-8')
            self.assertNotIn('微端开发', text)
            self.assertNotIn('MoyuClient', text)

    def test_all_pets_dual_mode_fuzz_and_deterministic_replay(self):
        rng = Random(20261214)
        for name in pets.REGISTRY:
            talents = arena.TALENTS.get(name, []) or [(arena.PETS[name].talent, arena.PETS[name].talent_id)]
            for _, tid in talents:
                for awake in (True, False):
                    with self.subTest(pet=name, talent_id=tid, awake=awake):
                        cfg = arena.defaults()
                        cfg['seed'] = 100 + (tid or 0) + int(awake)
                        b0 = dict(arena.build(name), talent_id=tid, awake=awake)
                        cfg['teams'][0] = [b0, arena.build(ladder.INK)]
                        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
                        a = arena.Arena(cfg)

                        for _ in range(10):
                            if a.observe()['outcome'] is not None:
                                break
                            c0 = rng.choice(a.legal(0))
                            c1 = rng.choice(a.legal(1))
                            obs = a.step(c0, c1)
                            json.dumps(obs, ensure_ascii=False)

                        rec = a.record()
                        replayed = arena.Arena.replay(rec)
                        obs_a = a.observe()
                        obs_r = replayed.observe()
                        for key in ('turn', 'outcome', 'pp', 'badges', 'battle'):
                            self.assertEqual(obs_r[key], obs_a[key])

                        cur = a.cursor
                        a.seek(0)
                        self.assertEqual(a.seek(cur)['battle'], obs_a['battle'])

                        p0 = a.policy(0)
                        p1 = a.policy(1)
                        self.assertIn('badges', p0['own'])
                        self.assertIn('badges', p1['own'])
                        self.assertNotIn('badges', p0['opponent'])
                        self.assertNotIn('badges', p1['opponent'])
