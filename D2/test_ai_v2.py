"""D2/ai_v2/ 冒烟测试、严格零泄露断言与多进程异常隔离测试。"""
import copy
import math
import random
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ai_v2 import (
    ACTION_DIM,
    ACTION_MEM_DIM,
    ACTIVE_SKILL_FEAT_DIM,
    ENV_VOCAB_SIZE,
    GLOBAL_FEAT_DIM,
    LadderBattleEnv,
    PET_VOCAB_SIZE,
    PRIVILEGED_OBS_DIM,
    SKILL_VOCAB_SIZE,
    SLOT_FEAT_DIM,
    SubprocLadderVecEnv,
    TYPE_VOCAB_SIZE,
    TeamPool,
    WEATHER_VOCAB_SIZE,
    extract_privileged_obs_v2,
    extract_public_obs_v2,
    get_catalog,
    validate_team_spec,
)
from phases import sustain


def _check_pub_finite_and_shape(tc: unittest.TestCase, obs: dict):
    tc.assertEqual(len(obs['global_ids']), 2)
    tc.assertTrue(0 <= obs['global_ids'][0] < WEATHER_VOCAB_SIZE)
    tc.assertTrue(0 <= obs['global_ids'][1] < ENV_VOCAB_SIZE)
    tc.assertEqual(len(obs['global_feats']), GLOBAL_FEAT_DIM)
    tc.assertTrue(all(math.isfinite(x) for x in obs['global_feats']))
    for prefix in ('own', 'opp'):
        tc.assertEqual(len(obs[f'{prefix}_pet_ids']), 6)
        tc.assertTrue(all(0 <= i < PET_VOCAB_SIZE for i in obs[f'{prefix}_pet_ids']))
        tc.assertEqual(len(obs[f'{prefix}_type_ids']), 6)
        for tids in obs[f'{prefix}_type_ids']:
            tc.assertEqual(len(tids), 2)
            tc.assertTrue(all(0 <= i < TYPE_VOCAB_SIZE for i in tids))
        tc.assertEqual(len(obs[f'{prefix}_skill_ids']), 6)
        for sids in obs[f'{prefix}_skill_ids']:
            tc.assertEqual(len(sids), 4)
            tc.assertTrue(all(0 <= i < SKILL_VOCAB_SIZE for i in sids))
        tc.assertEqual(len(obs[f'{prefix}_slot_feats']), 6)
        for sf in obs[f'{prefix}_slot_feats']:
            tc.assertEqual(len(sf), SLOT_FEAT_DIM)
            tc.assertTrue(all(math.isfinite(x) for x in sf))
    tc.assertEqual(len(obs['active_skill_ids']), 4)
    tc.assertTrue(all(0 <= i < SKILL_VOCAB_SIZE for i in obs['active_skill_ids']))
    tc.assertEqual(len(obs['active_skill_feats']), 4)
    for asf in obs['active_skill_feats']:
        tc.assertEqual(len(asf), ACTIVE_SKILL_FEAT_DIM)
        tc.assertTrue(all(math.isfinite(x) for x in asf))
    tc.assertEqual(len(obs['action_mem']), ACTION_MEM_DIM)
    tc.assertTrue(all(math.isfinite(x) for x in obs['action_mem']))


class AiV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = get_catalog()
        cls.pool = TeamPool(catalog=cls.catalog)

    def test_meta_teams_json_valid(self):
        self.assertGreaterEqual(len(self.pool.templates), 8)
        self.assertGreaterEqual(len(self.pool.meta_pool_pets), 25)
        for tmpl in self.pool.templates:
            cost = validate_team_spec(tmpl['members'], catalog=self.catalog, exact_cost=False)
            self.assertLessEqual(cost, 16)
            fighters = self.pool.compile_team(tmpl['members'])
            self.assertEqual(len(fighters), 6)

    def test_all_teams_and_pools_ladder_panel_consistency(self):
        by_pet: dict[str, list[int]] = {}
        for tmpl in self.pool.templates:
            for m in tmpl['members']:
                self.assertIsInstance(m.get('stats'), dict, f"{tmpl['id']} 缺少 stats: {m['name']}")
            fighters = self.pool.compile_team(tmpl['members'])
            for f in fighters:
                self.assertGreaterEqual(f.hp, 550, f"{tmpl['id']} {f.name} HP 过低: {f.hp}")
                self.assertLessEqual(f.hp, 950, f"{tmpl['id']} {f.name} HP 异常过高: {f.hp}")
                self.assertEqual(f.guardian, (50, 50, 50, 50, 50, 0), f"{tmpl['id']} {f.name} 守护兽未满配")
                self.assertEqual(f.intimacy, 100, f"{tmpl['id']} {f.name} 亲密度未满配")
                by_pet.setdefault(f.name, []).append(f.hp)

        for nm, hps in by_pet.items():
            if len(hps) > 1:
                gap = max(hps) - min(hps)
                self.assertLessEqual(gap, 150, f'{nm} 跨队 HP 断层过大: {min(hps)}~{max(hps)} (gap={gap})')

        rng = random.Random(2026)
        for mode in ('meta_pool', 'full_pool'):
            for _ in range(15):
                fighters, _ = self.pool.sample_team(mode, rng=rng)
                for f in fighters:
                    self.assertGreaterEqual(f.hp, 550, f'{mode} {f.name} HP 过低: {f.hp}')
                    self.assertEqual(f.guardian, (50, 50, 50, 50, 50, 0), f'{mode} {f.name} 守护兽未满配')

    def test_three_sampling_modes_and_full_coverage(self):
        rng = random.Random(2026)
        seen_costs = set()
        for mode in ('meta_teams', 'meta_pool', 'full_pool'):
            for _ in range(25):
                t0, t1, meta = self.pool.sample_matchup(mode, rng=rng)
                self.assertEqual(len(t0), 6)
                self.assertEqual(len(t1), 6)
                self.assertLessEqual(meta['team0']['cost'], 16)
                self.assertLessEqual(meta['team1']['cost'], 16)
                if mode == 'full_pool':
                    for f in t0 + t1:
                        seen_costs.add(self.catalog.effective_cost(f.name))
        self.assertEqual(seen_costs, {1, 2, 3, 4, 5})
        self.assertEqual(len(self.catalog.all_names()), 178)

    def test_60_random_games_zero_crash_and_mask_valid(self):
        rng = random.Random(12345)
        total_steps = 0
        t_start = time.perf_counter()
        for mode in ('meta_teams', 'meta_pool', 'full_pool'):
            env = LadderBattleEnv(mode=mode, team_pool=self.pool, max_turns=80, seed=100)
            for gid in range(20):
                (pub0, pub1), (priv0, priv1), (m0, m1) = env.reset(seed=1000 + gid)
                _check_pub_finite_and_shape(self, pub0)
                _check_pub_finite_and_shape(self, pub1)
                self.assertEqual(len(priv0), PRIVILEGED_OBS_DIM)
                self.assertEqual(len(priv1), PRIVILEGED_OBS_DIM)
                self.assertEqual(len(m0), ACTION_DIM)
                self.assertEqual(len(m1), ACTION_DIM)
                done = False
                while not done:
                    l0 = [i for i, v in enumerate(m0) if v]
                    l1 = [i for i, v in enumerate(m1) if v]
                    self.assertTrue(l0 and l1)
                    (pub0, pub1), (priv0, priv1), (m0, m1), _, done, info = env.step(
                        rng.choice(l0), rng.choice(l1),
                    )
                    total_steps += 1
                    _check_pub_finite_and_shape(self, pub0)
                    _check_pub_finite_and_shape(self, pub1)
                    self.assertTrue(all(math.isfinite(x) for x in priv0))
                    self.assertTrue(all(math.isfinite(x) for x in priv1))
                    if not done:
                        for s, mask in ((0, m0), (1, m1)):
                            leg = set(env.legal_commands(s))
                            from ai_v2.obs_v2 import ACTIONS
                            self.assertEqual(mask, [c in leg for c in ACTIONS])
        elapsed = time.perf_counter() - t_start
        print(f'\n[ai_v2 smoke] 60 games, {total_steps} steps in {elapsed:.2f}s => {total_steps / elapsed:.1f} steps/s')

    def test_public_obs_zero_leakage(self):
        env = LadderBattleEnv(mode='meta_teams', team_pool=self.pool, seed=7)
        # 固定基准 16 费阵容（含塞勒姆、美狄亚、艾莉丝贝斯等）
        base_team = self.pool.templates[0]['members']
        (pub0, _), (priv0, _), _ = env.reset(seed=7, team0=base_team, team1=base_team)
        g = env.game

        # 1) 未亮出敌方替补（slot 1..5）：改其血量与 PP，public 必须零变化，privileged 必须变化
        for s in range(1, 6):
            self.assertEqual(pub0['opp_pet_ids'][s], 0)
            self.assertEqual(pub0['opp_type_ids'][s], [0, 0])
            self.assertEqual(pub0['opp_skill_ids'][s], [0, 0, 0, 0])
            self.assertEqual(pub0['opp_slot_feats'][s], [0.0] * SLOT_FEAT_DIM)

        pub_before = copy.deepcopy(pub0)
        priv_before = list(priv0)
        g.battle.teams[1].members[1].hp = 1
        g.pp[1][1][0] = 0
        pub_after = extract_public_obs_v2(g, 0, env.last_delta[0], env.tracker)
        priv_after = extract_privileged_obs_v2(g, 0)
        self.assertEqual(pub_before, pub_after)
        self.assertNotEqual(priv_before, priv_after)

        # 2) 已亮出敌方前排（slot 0）但未暴露技能：改其 PP，public 必须零变化，privileged 必须变化
        self.assertEqual(pub_after['opp_skill_ids'][0], [0, 0, 0, 0])
        priv_before2 = list(priv_after)
        g.pp[1][0][2] = 0
        pub_after2 = extract_public_obs_v2(g, 0, env.last_delta[0], env.tracker)
        priv_after2 = extract_privileged_obs_v2(g, 0)
        self.assertEqual(pub_after, pub_after2)
        self.assertNotEqual(priv_before2, priv_after2)

        # 3) 修改敌方内部隐状态标志：public 必须零变化，privileged 必须变化
        priv_before3 = list(priv_after2)
        g.memory[1][0]['local']['yingkong_next_prio'] = 1
        g.memory[1][0]['local']['non_lead_enter'] = 0
        g.memory[1][0]['local']['rewound_this_stay'] = False
        g.memory[1][0]['rewind_left'] = 2
        g.memory[1][0]['saved'] = True
        g.memory[1][0]['started'] = True
        g.memory[1][0]['local']['anyue_mode'] = 'mag_to_phys'
        g.memory[1][0]['local']['foe_stay_turns'] = 3
        pub_after3 = extract_public_obs_v2(g, 0, env.last_delta[0], env.tracker)
        priv_after3 = extract_privileged_obs_v2(g, 0)
        self.assertEqual(pub_after2, pub_after3)
        self.assertNotEqual(priv_before3, priv_after3)

        # 4) 验证修复后的死键在己方槽位生效：zhengui / blind_turns / kefa_blind_slot
        own_base = extract_public_obs_v2(g, 0, env.last_delta[0], env.tracker)
        sustain(g.memory[0][0]['local'], 'zhengui', 3, 0, g.turn)
        own_guard = extract_public_obs_v2(g, 0, env.last_delta[0], env.tracker)
        self.assertNotEqual(own_base['own_slot_feats'][0], own_guard['own_slot_feats'][0])

        g.memory[0][0]['local']['kefa_blind_slot'] = 1
        own_blind = extract_public_obs_v2(g, 0, env.last_delta[0], env.tracker)
        self.assertNotEqual(own_guard['own_slot_feats'][0], own_blind['own_slot_feats'][0])

        # 5) 显式暴露敌方 slot 0 第 1 格技能后，仅该格可见
        env.tracker.reveal_skill(0, 0, 1)
        pub_rev = extract_public_obs_v2(g, 0, env.last_delta[0], env.tracker)
        self.assertGreater(pub_rev['opp_skill_ids'][0][1], 0)
        self.assertEqual(pub_rev['opp_skill_ids'][0][0], 0)
        self.assertEqual(pub_rev['opp_skill_ids'][0][2], 0)

    def test_battle_report_export_and_subproc_vec_env(self):
        env = LadderBattleEnv(mode='meta_teams', team_pool=self.pool, record_log=True, max_turns=15, seed=99)
        env.reset(seed=99)
        for _ in range(5):
            l0 = env.legal_commands(0)
            l1 = env.legal_commands(1)
            if not l0 or not l1:
                break
            _, _, _, _, done, _ = env.step(l0[0], l1[0])
            if done:
                break
        rep = env.export_battle_report()
        self.assertGreater(len(rep['steps']), 0)
        md = env.format_battle_report_md()
        self.assertIn('# 战报', md)
        self.assertIn('Side 0', md)

        vec = SubprocLadderVecEnv(2, base_seed=50, mode='meta_pool', max_turns=30)
        try:
            init = vec.reset_all()
            self.assertEqual(len(init), 2)
            for _ in range(5):
                acts0 = [next(i for i, v in enumerate(item[2][0]) if v) for item in init]
                acts1 = [next(i for i, v in enumerate(item[2][1]) if v) for item in init]
                res = vec.step_all(acts0, acts1)
                self.assertEqual(len(res), 2)
                init = [(r[0], r[1], r[2]) for r in res]
            errs = vec.get_error_reports()
            self.assertEqual(errs, [])
        finally:
            vec.close()


if __name__ == '__main__':
    unittest.main()
