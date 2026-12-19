"""全图鉴 178 只宠物确定性 6v6 互打回归测试。"""
from random import Random
import unittest

import ladder
import pets


class FullRosterFuzzTests(unittest.TestCase):
    def test_all_178_pets_6v6_coverage_and_invariants(self):
        rng = Random(20261215)
        all_names = sorted(pets.REGISTRY.keys())
        self.assertEqual(len(all_names), 178)

        covered = set()
        # 15 局 6v6（每局 12 只不重复/轮转），确保 178 只全部出场至少 1 次
        for m in range(15):
            t0_names = [all_names[(m * 12 + i) % len(all_names)] for i in range(6)]
            t1_names = [all_names[(m * 12 + 6 + i) % len(all_names)] for i in range(6)]
            covered.update(t0_names)
            covered.update(t1_names)

            def _build(n):
                pl = pets.get_plugin(n)
                pool = list(pl.allowed_skills())
                chosen = tuple(rng.sample(pool, 4)) if len(pool) > 4 else tuple(pl.default_skills)
                return ladder.load(n, skills=chosen)

            g = ladder.LadderGame([[_build(n) for n in t0_names], [_build(n) for n in t1_names]], seed=500 + m)
            for _ in range(15):
                if g.outcome is not None:
                    break
                l0, l1 = g.legal(0), g.legal(1)
                if not l0 or not l1:
                    break
                g.step(rng.choice(l0), rng.choice(l1))
                for s in (0, 1):
                    for mem_sub in g.battle.teams[s].members:
                        self.assertTrue(0 <= mem_sub.hp <= mem_sub.maximum)
                        self.assertGreaterEqual(mem_sub.shield, 0)
                    for row in g.pp[s]:
                        self.assertTrue(all(x >= 0 for x in row))

        self.assertEqual(covered, set(all_names))


if __name__ == '__main__':
    unittest.main()
