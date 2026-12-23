"""Batch 93 专项单元测试：前态场景标签、M@p vs M@y 收益口径分离、冻结五头与配对统计。"""
import copy
from dataclasses import replace
import json
from pathlib import Path
import random
import shutil
import sys
import tempfile
import unittest

import numpy as np
import torch

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

from ai_v2.team_pool import TeamPool
from ai_v3 import (
    ACTION_DIM,
    LadderBattleEnvV3,
    UniversalBattleACV32,
    build_calibrated_distill_targets,
    build_distill_record,
    compute_distill_sample_weight,
    compute_masked_hierarchical_distill_loss,
    compute_paired_seed_comparison,
    detect_scene_tags,
    extract_public_obs_v3,
    load_distill_shard,
    recompute_pre_action_scene_tags_from_obs,
    reconstruct_nash_from_record,
    save_distill_shard,
    solve_simultaneous_game,
)
from ai_v3.distill_train_v3 import HEAD_PREFIXES, _load_distill_dir, parse_args, train_distill
from ai_v3.obs_v3 import SLOT_SKILLS_START_V3, SLOT_SKILL_DYNAMIC_DIM


def _make_slot_feats(
    *,
    alive_list=(1, 1, 1, 0, 0, 0),
    active_slot=0,
    hp=500,
    max_hp=500,
    cost=3,
    pps=((5, 5), (5, 5), (5, 5), (5, 5)),
) -> np.ndarray:
    arr = np.zeros((6, 80), dtype=np.float32)
    for s in range(6):
        arr[s, 0] = float(alive_list[s])
        arr[s, 1] = 1.0 if s == active_slot else 0.0
        arr[s, 2] = float(hp) / max(1, max_hp) if s == active_slot else float(alive_list[s])
        arr[s, 3] = float(max_hp) / 1000.0
        arr[s, 4] = float(cost) / 4.0
        for k, (cp, mp) in enumerate(pps):
            base = SLOT_SKILLS_START_V3 + k * SLOT_SKILL_DYNAMIC_DIM
            arr[s, base + 0] = 1.0 if mp > 0 else 0.0
            arr[s, base + 1] = float(cp) / max(1, mp) if mp > 0 else 0.0
            arr[s, base + 2] = 1.0 if cp <= 0 else 0.0
            arr[s, base + 3] = float(mp) / 20.0
    return arr


class Batch93Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pool = TeamPool()

    def test_pre_action_threshold_boundaries_hp_pp_and_bench(self):
        # 25% exact boundary for low_hp_kill (100/400 => True; 101/400 => False)
        own = _make_slot_feats(alive_list=(1, 1, 1, 1, 0, 0), active_slot=0, hp=140, max_hp=400, cost=3, pps=((1, 5), (5, 5), (5, 5), (5, 5)))
        opp = _make_slot_feats(alive_list=(1, 1, 0, 0, 0, 0), active_slot=0, hp=100, max_hp=400, cost=2)
        tags = recompute_pre_action_scene_tags_from_obs(own, opp, ['natural', 'stay_switch_divergence'])
        self.assertIn('low_hp_kill', tags)
        self.assertIn('core_protect', tags)
        self.assertNotIn('endgame_pp', tags)  # 4 alive > 3
        self.assertIn('stay_switch_divergence', tags)

        # Cross above 25% / 35% and drop alive to 3 => endgame_pp turns on
        own2 = _make_slot_feats(alive_list=(1, 1, 1, 0, 0, 0), active_slot=0, hp=141, max_hp=400, cost=3, pps=((1, 5), (5, 5), (5, 5), (5, 5)))
        opp2 = _make_slot_feats(alive_list=(1, 1, 0, 0, 0, 0), active_slot=0, hp=101, max_hp=400, cost=2)
        tags2 = recompute_pre_action_scene_tags_from_obs(own2, opp2, ['natural', 'low_hp_kill', 'core_protect'])
        self.assertNotIn('low_hp_kill', tags2)
        self.assertNotIn('core_protect', tags2)
        self.assertIn('endgame_pp', tags2)

        # PP 2 -> not endgame_pp
        own3 = _make_slot_feats(alive_list=(1, 1, 1, 0, 0, 0), active_slot=0, hp=300, max_hp=400, cost=3, pps=((2, 5), (5, 5), (5, 5), (5, 5)))
        tags3 = recompute_pre_action_scene_tags_from_obs(own3, opp2, ['natural', 'endgame_pp'])
        self.assertNotIn('endgame_pp', tags3)

        # Switch / KO: no bench => core_protect False
        own4 = _make_slot_feats(alive_list=(1, 0, 0, 0, 0, 0), active_slot=0, hp=50, max_hp=400, cost=4)
        tags4 = recompute_pre_action_scene_tags_from_obs(own4, opp2, ['natural', 'core_protect'])
        self.assertNotIn('core_protect', tags4)

    def test_online_and_offline_pre_tags_match_and_round1_ep0_step16(self):
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=77)
        env.reset(seed=77)
        g = env.game
        pub0 = extract_public_obs_v3(g, 0, env.tracker)
        s_info = {'me_action_ids': [0, 1], 'me_evs': [0.1, 0.0], 'opp_prior_probs': [0.0] * ACTION_DIM, 'active_switch_overtook_stay': False}
        on_tags = detect_scene_tags(g, 0, s_info)
        off_tags = recompute_pre_action_scene_tags_from_obs(pub0['own_slot_feats'], pub0['opp_slot_feats'], ['natural'])
        self.assertEqual(set(on_tags), set(off_tags))

        # Check round1 ep0 step_idx=16 if present on disk
        sh0 = D2_DIR / 'ai_v3' / 'distill_data' / 'round1' / 'shard_000.npz'
        if sh0.is_file():
            d = np.load(str(sh0), allow_pickle=False)
            vrs = json.loads(str(d['var_rows_json']))
            ep = d['episode_id']
            st = d['step_idx']
            hit = [i for i in range(len(vrs)) if int(ep[i]) == 0 and int(st[i]) == 16]
            self.assertEqual(len(hit), 1)
            i = hit[0]
            re_tags = recompute_pre_action_scene_tags_from_obs(
                d['obs_own_slot_feats'][i], d['obs_opp_slot_feats'][i], vrs[i]['scene_tags'],
            )
            self.assertIn('low_hp_kill', vrs[i]['scene_tags'])
            self.assertNotIn('low_hp_kill', re_tags)

    def test_legacy_shard_lossless_read_without_fabricating_missing_fields(self):
        tmp = Path(tempfile.mkdtemp(prefix='roco_b93_legacy_'))
        try:
            env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=11)
            (pub0, _), _, (m0, _) = env.reset(seed=11)
            lm = [bool(x) for x in m0]
            first_k = lm.index(True)
            sm = [False] * ACTION_DIM
            sm[first_k] = True
            sp = [0.0] * ACTION_DIM
            sp[first_k] = 1.0
            s_info = {
                'me_action_ids': [first_k],
                'opp_action_ids': [0],
                'legal_mask': lm,
                'searched_mask': sm,
                'search_policy_probs': sp,
                'raw_policy_probs': sp,
                'opp_prior_probs': [1.0] + [0.0] * (ACTION_DIM - 1),
                'payoff_matrix': [[0.1]],
                'action_id': first_k,
            }
            rec = build_distill_record(pub0, 0, 0, s_info, final_outcome=1.0, scene_tags=['natural'])
            out_npz = tmp / 'shard_000.npz'
            save_distill_shard(out_npz, [rec], meta={'legacy': True})
            loaded, _ = load_distill_shard(out_npz)
            self.assertEqual(len(loaded), 1)
            self.assertIsNone(loaded[0]['executed_action'])
            self.assertIsNone(loaded[0]['opp_nash_probs'])
            self.assertIsNone(loaded[0]['me_evs'])
            self.assertIsNone(loaded[0]['post_scene_tags'])
            self.assertIsNone(loaded[0]['worlds_done'])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_unsorted_ids_single_row_col_and_prior_vs_nash_separation(self):
        # Single-row & single-col exact match
        for pm, me_ids, opp_ids in [
            (np.array([[0.2, -0.3, 0.1]]), [3], [6, 2, 0]),
            (np.array([[0.2], [0.5], [-0.1]]), [3, 7, 0], [5]),
        ]:
            rp = np.full((ACTION_DIM,), 0.05, dtype=np.float32)
            op = np.full((ACTION_DIM,), 0.1, dtype=np.float32)
            p_me = np.array([max(1e-6, float(rp[a])) for a in me_ids], dtype=np.float64)
            p_me /= p_me.sum()
            p_opp = np.array([float(op[a]) for a in opp_ids], dtype=np.float64)
            p_opp /= p_opp.sum()
            x_ref, y_ref, ev_ref = solve_simultaneous_game(pm, p_me, p_opp)
            sp = np.zeros((ACTION_DIM,), dtype=np.float32)
            for i, a in enumerate(me_ids):
                sp[a] = float(x_ref[i])
            rebuilt = reconstruct_nash_from_record(me_ids, opp_ids, pm, rp, op, sp, tol=1e-6)
            self.assertLessEqual(rebuilt['max_x_err'], 1e-6)
            for j, a in enumerate(opp_ids):
                self.assertAlmostEqual(float(rebuilt['opp_nash_probs'][a]), float(y_ref[j]), places=6)
            np.testing.assert_allclose(rebuilt['me_evs'], ev_ref, atol=1e-6)

        # Unsorted IDs where p and y differ sharply: skill 3 best vs p, skill 0 best vs y
        me_ids = [3, 7, 0, 5]
        opp_ids = [6, 2]
        # opp 6 is high prior (0.85), opp 2 is low prior (0.15)
        # row 0 (act 3): vs opp6 +0.20, vs opp2 -0.60 => E_p=+0.08, E_y=-0.44
        # row 2 (act 0): vs opp6 +0.00, vs opp2 +0.35 => E_p=+0.0525, E_y=+0.28
        pm = np.array([
            [0.20, -0.60],
            [-0.40, -0.40],
            [0.00, 0.35],
            [-0.50, -0.50],
        ], dtype=np.float64)
        rp = np.zeros((ACTION_DIM,), dtype=np.float32)
        rp[3], rp[0], rp[7], rp[5], rp[1] = 0.40, 0.40, 0.05, 0.05, 0.10  # act 1 unsearched!
        op = np.zeros((ACTION_DIM,), dtype=np.float32)
        op[6], op[2] = 0.85, 0.15
        nash_p = np.zeros((ACTION_DIM,), dtype=np.float32)
        nash_p[6], nash_p[2] = 0.20, 0.80
        sp = np.zeros((ACTION_DIM,), dtype=np.float32)
        sp[0], sp[3], sp[7], sp[5] = 0.60, 0.30, 0.05, 0.05

        tgt_p, _ = build_calibrated_distill_targets(me_ids, opp_ids, pm, sp, rp, op, True, ev_source='prior')
        tgt_y, _ = build_calibrated_distill_targets(
            me_ids, opp_ids, pm, sp, rp, op, True, opp_nash_probs=nash_p, ev_source='nash',
        )
        # Unsearched action 1 strictly 0.0
        self.assertEqual(float(tgt_p[1]), 0.0)
        self.assertEqual(float(tgt_y[1]), 0.0)
        # Gate stays identical across prior vs nash
        self.assertAlmostEqual(float(tgt_p[4:10].sum()), float(tgt_y[4:10].sum()), places=6)
        # Skill preference flips between prior and nash
        self.assertGreater(float(tgt_p[3]), float(tgt_p[0]))
        self.assertGreater(float(tgt_y[0]), float(tgt_y[3]))

        # Missing opp_nash_probs must raise ValueError (no silent fallback)
        with self.assertRaises(ValueError):
            build_calibrated_distill_targets(me_ids, opp_ids, pm, sp, rp, op, True, opp_nash_probs=None, ev_source='nash')

    def test_timeout_mask_gru_continuity_and_frozen_heads_smoke(self):
        tmp = Path(tempfile.mkdtemp(prefix='roco_b93_train_'))
        try:
            init_m = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
            init_pt = tmp / 'init.pt'
            init_m.export_actor_bundle(init_pt)
            before_sd = copy.deepcopy(init_m.state_dict())

            env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=21)
            (pub0, _), _, (m0, _) = env.reset(seed=21)
            recs = []
            for ep_id in (0, 1):
                for st in range(4):
                    lm = [bool(x) for x in m0]
                    cands = [i for i, v in enumerate(lm) if v][:2]
                    sm = [i in cands for i in range(ACTION_DIM)]
                    sp = [0.5 if i in cands else 0.0 for i in range(ACTION_DIM)]
                    s_info = {
                        'me_action_ids': cands,
                        'opp_action_ids': [0, 1],
                        'legal_mask': lm,
                        'searched_mask': sm,
                        'search_policy_probs': sp,
                        'raw_policy_probs': sp,
                        'opp_prior_probs': [0.5, 0.5] + [0.0] * (ACTION_DIM - 2),
                        'opp_nash_probs': [0.3, 0.7] + [0.0] * (ACTION_DIM - 2),
                        'payoff_matrix': [[0.1, -0.1], [-0.05, 0.2]],
                        'action_id': cands[0],
                        'timed_out': (st == 2),
                        'sim_errs': 0,
                    }
                    r = build_distill_record(
                        pub0, ep_id, st, s_info,
                        final_outcome=1.0,
                        scene_tags=['natural', 'low_hp_kill'] if st == 1 else ['natural'],
                        orig_scene_tags=['natural', 'low_hp_kill'] if st == 1 else ['natural'],
                        pre_scene_tags=['natural'],
                        opp_actual_act=0,
                        supervise_search=True,
                        executed_action=cands[0],
                    )
                    recs.append(r)
            data_dir = tmp / 'data'
            save_distill_shard(data_dir / 'shard_000.npz', recs, meta={})

            # Timeout step stays in sequence (GRU continuity) but supervise_search becomes False
            tr, va = _load_distill_dir(data_dir, torch.device('cpu'), scene_tag_mode='pre', ev_source='nash', filter_invalid_supervision=True)
            all_sup = int(tr['supervise_search'].sum().item()) + int(va['supervise_search'].sum().item())
            all_tot = int(tr['episode_id'].numel()) + int(va['episode_id'].numel())
            self.assertEqual(all_tot, 8)
            self.assertEqual(all_sup, 6)  # 2 timed_out masked

            # E vs F vs G single-variable checks
            tr_e, _ = _load_distill_dir(data_dir, torch.device('cpu'), scene_tag_mode='orig', ev_source='prior', filter_invalid_supervision=True)
            tr_f, _ = _load_distill_dir(data_dir, torch.device('cpu'), scene_tag_mode='pre', ev_source='prior', filter_invalid_supervision=True)
            tr_g, _ = _load_distill_dir(data_dir, torch.device('cpu'), scene_tag_mode='pre', ev_source='nash', filter_invalid_supervision=True)
            self.assertTrue(torch.equal(tr_e['target_probs'], tr_f['target_probs']))
            self.assertFalse(torch.equal(tr_e['weight'], tr_f['weight']))
            self.assertEqual(tr_f['used_tags_list'], tr_g['used_tags_list'])
            self.assertFalse(torch.equal(tr_f['target_probs'], tr_g['target_probs']))

            # Train with frozen transformer + GRU and assert exact tensor equality
            out_pt = tmp / 'out.pt'
            args = parse_args([
                '--data-dir', str(data_dir),
                '--init-checkpoint', str(init_pt),
                '--human-demos', '__none__.npz',
                '--out', str(out_pt),
                '--scene-tag-mode', 'pre',
                '--ev-source', 'nash',
                '--epochs', '2',
                '--batch-size', '16',
                '--device', 'cpu',
            ])
            res = train_distill(args)
            self.assertEqual(res['frozen_tensors_changed'], [])
            self.assertGreater(res['frozen_tensors_verified'], 0)
            from ai_v3.model_v3 import load_actor_bundle_v3
            after_sd = load_actor_bundle_v3(str(out_pt), device='cpu').state_dict()
            for k, v in after_sd.items():
                if not k.startswith(HEAD_PREFIXES) and not k.startswith('value_head.'):
                    self.assertTrue(torch.equal(v, before_sd[k]), f'Frozen tensor changed: {k}')
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_zero_leakage_on_hidden_stats_and_rng(self):
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=99)
        env.reset(seed=99)
        g = env.game
        pub1 = extract_public_obs_v3(g, 0, env.tracker)
        tags1 = detect_scene_tags(g, 0, {'me_action_ids': [0], 'me_evs': [0.0], 'opp_prior_probs': [0.0] * ACTION_DIM})
        off1 = recompute_pre_action_scene_tags_from_obs(pub1['own_slot_feats'], pub1['opp_slot_feats'], ['natural'])

        # Mutate enemy hidden stats, ev, intimacy, and rng
        opp_mut = tuple(
            replace(p, attack=999, defense=1, magic=999, resist=1, speed=999, ev=(252, 252, 0, 0, 0, 0), intimacy=100)
            for p in g.spec[1]
        )
        g.spec = (g.spec[0], opp_mut)
        g.rng = random.Random(999999)
        pub2 = extract_public_obs_v3(g, 0, env.tracker)
        tags2 = detect_scene_tags(g, 0, {'me_action_ids': [0], 'me_evs': [0.0], 'opp_prior_probs': [0.0] * ACTION_DIM})
        off2 = recompute_pre_action_scene_tags_from_obs(pub2['own_slot_feats'], pub2['opp_slot_feats'], ['natural'])
        for k in pub1:
            np.testing.assert_allclose(np.asarray(pub1[k]), np.asarray(pub2[k]), atol=0.0)
        self.assertEqual(tags1, tags2)
        self.assertEqual(off1, off2)

    def test_paired_seed_comparison(self):
        rows_a = [
            {'seed': 1, 'result': 1}, {'seed': 1, 'result': -1},
            {'seed': 2, 'result': -1}, {'seed': 2, 'result': -1},
            {'seed': 3, 'result': 0}, {'seed': 3, 'result': 1},
        ]
        rows_b = [
            {'seed': 1, 'result': 1}, {'seed': 1, 'result': 1},
            {'seed': 2, 'result': 1}, {'seed': 2, 'result': -1},
            {'seed': 3, 'result': 1}, {'seed': 3, 'result': 1},
        ]
        comp = compute_paired_seed_comparison(rows_a, rows_b, n_boot=500, seed=42)
        self.assertEqual(comp['num_seeds'], 3)
        self.assertEqual(comp['seeds_b_better'], 3)
        self.assertGreater(comp['paired_diff_b_minus_a'], 0.0)


if __name__ == '__main__':
    unittest.main()
