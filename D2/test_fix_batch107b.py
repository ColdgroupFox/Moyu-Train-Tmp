"""Batch 107b 单测：u200 + B98 default 搜索自博弈轨迹采集器。"""
from dataclasses import replace
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import unittest

import numpy as np

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

from ai_v3 import collect_search_selfplay_v3 as col
from ai_v3.distill_schema_v3 import _validate_b99_masks_in_obs
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.mechanisms99 import B99_SCHEMA_HASH, MECHANISM_VOCAB_HASH
from ai_v3.model_v3 import load_actor_bundle_v3
from ai_v3.obs_v3 import extract_public_obs_v3
from ai_v3.search_v3 import SearchAgentV3

U200_CKPT = D2_DIR / 'checkpoints' / 'v4_b99_u200.pt'
DEMO_NPZ = D2_DIR / 'results' / 'fix_batch104' / 'human_demos_b99_ladder.npz'

_DEMO_NON_OBS = {
    'action', 'episode_id', 'opp_action', 'step_idx', 'supervise_mask', 'weight',
}


class TestBatch107bSelfplayCollector(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not U200_CKPT.is_file():
            raise unittest.SkipTest(f'缺少本地权重: {U200_CKPT}')
        cls.model = load_actor_bundle_v3(str(U200_CKPT), device='cpu')

    def test_schema_alignment_with_human_demos_b99(self):
        if not DEMO_NPZ.is_file():
            self.skipTest(f'缺少参考示范库: {DEMO_NPZ}')
        with np.load(DEMO_NPZ, allow_pickle=False) as demo:
            ref_keys = {
                k[len('train_'):]: (demo[k].shape[1:], demo[k].dtype)
                for k in demo.files
                if k.startswith('train_') and k[len('train_'):] not in _DEMO_NON_OBS
            }
        self.assertEqual(len(ref_keys), 30)  # 29 b99 obs keys + mask

        with tempfile.TemporaryDirectory() as td:
            manifest = col.collect_dataset(
                checkpoint=U200_CKPT,
                output_dir=td,
                num_games=2,
                shard_size=2,
                seed_start=310000,
                max_turns=25,
                workers=1,
                val_ratio=0.5,
            )
            self.assertEqual(manifest['total_games'], 2)
            self.assertEqual(manifest['sim_errs'], 0)
            shard_p = Path(td) / 'shard_000.npz'
            self.assertTrue(shard_p.is_file())
            with np.load(shard_p, allow_pickle=False) as z:
                meta = json.loads(str(z['meta_json']))
                self.assertEqual(meta['schema_hash'], B99_SCHEMA_HASH)
                self.assertEqual(meta['mechanism_vocab_hash'], MECHANISM_VOCAB_HASH)
                for k, (exp_shape, exp_dtype) in ref_keys.items():
                    self.assertIn(k, z.files, f'缺少公共观测键: {k}')
                    self.assertEqual(z[k].shape[1:], exp_shape, f'{k} shape 不一致')
                    self.assertEqual(z[k].dtype, exp_dtype, f'{k} dtype 不一致')
                # 校验 B99 三联掩码不变量
                obs_slice = {k: z[k] for k in z.files if k.startswith(('unit_mechanisms', 'action_conditions', 'target_relations'))}
                _validate_b99_masks_in_obs(obs_slice, label='shard_000')
                # 校验敌方亲密度槽位严格为 0.0
                self.assertTrue((z['opp_slot_feats'][:, :, 13] == 0.0).all())

    def test_counterfactual_zero_leak_and_opp_affinity_zero(self):
        env = LadderBattleEnvV3(mode='meta_teams', max_turns=40, use_pbrs=False, obs_version='b99', seed=310123)
        env.reset(seed=310123)
        g_orig = env.game
        obs_orig = extract_public_obs_v3(g_orig, 0, env.tracker, version='b99')

        g_pert = LadderBattleEnvV3(mode='meta_teams', max_turns=40, use_pbrs=False, obs_version='b99', seed=310123)
        g_pert.reset(seed=310123)
        opp_pert = []
        for p in g_pert.game.spec[1]:
            kw = {'attack': 500, 'defense': 500, 'magic': 500, 'resist': 500, 'speed': 500, 'ev': (252, 252, 6, 0, 0, 0)}
            if hasattr(p, 'intimacy'):
                kw['intimacy'] = 999
            if hasattr(p, 'affinity'):
                kw['affinity'] = 999
            opp_pert.append(replace(p, **kw))
        g_pert.game.spec = (g_pert.game.spec[0], tuple(opp_pert))
        obs_pert = extract_public_obs_v3(g_pert.game, 0, g_pert.tracker, version='b99')

        self.assertEqual(set(obs_orig.keys()), set(obs_pert.keys()))
        for k in sorted(obs_orig.keys()):
            dt = col.obs_field_dtype(k)
            a0 = np.asarray(obs_orig[k], dtype=dt)
            a1 = np.asarray(obs_pert[k], dtype=dt)
            self.assertTrue(np.array_equal(a0, a1), f'隐藏属性扰动导致观测泄露: {k}')
        opp_sf = np.asarray(obs_orig['opp_slot_feats'], dtype=np.float32)
        self.assertTrue((opp_sf[:, 13] == 0.0).all())

    def test_search_zero_drift_against_b98_default(self):
        g_seed = 310222
        max_turns = 20
        traj = col.collect_one_game(self.model, 0, g_seed, is_val=False, max_turns=max_turns, time_budget_ms=1000.0)
        s0_recs = [r for r in traj['records'] if r['side'] == 0]
        seq_col = [(r['search_action'], r['opp_action']) for r in s0_recs]

        # 独立裸跑 B98 default 对照
        env = LadderBattleEnvV3(mode='meta_teams', max_turns=max_turns, use_pbrs=False, record_log=False, obs_version='b99', seed=g_seed)
        env.reset(seed=g_seed)
        ag0 = SearchAgentV3(
            self.model, device='cpu', depth=1, num_worlds=3, top_k_me=5,
            top_k_opp_moves=3, top_k_opp_switches=2, solver='regret',
            time_budget_ms=1000.0, value_nn_weight=0.0, public_value_weight=0.0,
            cover_moves=True, development='routes', obs_version='b99',
            pp_tactics=False, selective_ply2=False, seed=g_seed + 777,
        )
        ag1 = SearchAgentV3(
            self.model, device='cpu', depth=1, num_worlds=3, top_k_me=5,
            top_k_opp_moves=3, top_k_opp_switches=2, solver='regret',
            time_budget_ms=1000.0, value_nn_weight=0.0, public_value_weight=0.0,
            cover_moves=True, development='routes', obs_version='b99',
            pp_tactics=False, selective_ply2=False, seed=g_seed + 1555,
        )
        ag0.reset()
        ag1.reset()
        seq_ref = []
        done = False
        info = {'winner': -1, 'turn': 0}
        while not done:
            a0 = ag0.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
            a1 = ag1.select_action(env.game, 1, env.tracker, env.legal_commands(1), deterministic=True)
            self.assertIn('search_root_value', ag0.last_search_info)
            seq_ref.append((int(a0), int(a1)))
            _, _, _, _, done, info = env.step(a0, a1)

        self.assertEqual(seq_col, seq_ref)
        self.assertEqual(traj['winner'], int(info['winner']))
        self.assertEqual(traj['total_turns'], int(info['turn']))

    def test_labels_splits_seed_guard_and_resume_integrity(self):
        # 1) 盲测种子禁区守卫
        for bad_start, bad_n in ((700000, 1), (699999, 2), (740000, 4)):
            with self.assertRaises(ValueError):
                col.validate_seed_range(bad_start, 1, bad_n)

        # 2) 分片采集 + 删除末尾分片 + --resume 断点续采
        with tempfile.TemporaryDirectory() as td:
            m1 = col.collect_dataset(
                checkpoint=U200_CKPT, output_dir=td,
                num_games=2, shard_size=1, seed_start=310300,
                max_turns=25, workers=1, val_ratio=0.5, split_seed=42, resume=False,
            )
            self.assertEqual(m1['splits']['train_val_game_id_overlap'], 0)
            self.assertEqual(m1['splits']['train']['games'], 1)
            self.assertEqual(m1['splits']['val']['games'], 1)
            s0 = Path(td) / 'shard_000.npz'
            s1 = Path(td) / 'shard_001.npz'
            self.assertTrue(s0.is_file() and s1.is_file())
            s0_sha_before = col.compute_file_sha256(s0)
            s0_mtime_before = s0.stat().st_mtime_ns

            # 模拟中断后缺失 shard_001.npz
            s1.unlink()
            m2 = col.collect_dataset(
                checkpoint=U200_CKPT, output_dir=td,
                num_games=2, shard_size=1, seed_start=310300,
                max_turns=25, workers=1, val_ratio=0.5, split_seed=42, resume=True,
            )
            self.assertTrue(s1.is_file())
            self.assertEqual(col.compute_file_sha256(s0), s0_sha_before)
            self.assertEqual(s0.stat().st_mtime_ns, s0_mtime_before)
            self.assertTrue(m2['shards'][0]['resumed'])
            self.assertFalse(m2['shards'][1]['resumed'])
            self.assertEqual(m2['total_steps'], m1['total_steps'])
            self.assertEqual(m2['splits']['train_val_game_id_overlap'], 0)

            # 3) 标签与分布完整性检查
            tr_gids, va_gids = set(), set()
            seen_gids = set()
            for sp in (s0, s1):
                with np.load(sp, allow_pickle=False) as z:
                    probs = z['search_policy_probs']
                    mask = z['mask']
                    rv = z['search_root_value']
                    is_rep = z['is_replacement']
                    is_act = z['is_active_switch']
                    opp_rep = z['opp_is_replacement']
                    opp_act = z['opp_is_active_switch']
                    outcome = z['outcome']
                    gids = z['game_id']
                    sides = z['side']
                    is_val = z['is_val']

                    self.assertTrue(np.isfinite(probs).all())
                    self.assertTrue((probs >= 0.0).all())
                    self.assertTrue((probs[~mask] == 0.0).all())
                    np.testing.assert_allclose(probs.sum(axis=1), 1.0, atol=1e-5)
                    self.assertTrue(np.isfinite(rv).all())

                    # 死后强制替换严禁误标为主动换宠
                    self.assertFalse((is_rep & is_act).any())
                    self.assertFalse((opp_rep & opp_act).any())
                    self.assertFalse((is_rep & z['can_switch']).any())
                    self.assertFalse((opp_rep & z['opp_can_switch']).any())

                    # 胜负标签合法且双视角互补
                    self.assertTrue(set(outcome.tolist()).issubset({0.0, 0.5, 1.0}))
                    for gid in set(gids.tolist()):
                        seen_gids.add(int(gid))
                        o0 = float(outcome[(gids == gid) & (sides == 0)][0])
                        o1 = float(outcome[(gids == gid) & (sides == 1)][0])
                        self.assertAlmostEqual(o0 + o1, 1.0, places=6)
                    tr_gids.update(int(x) for x in gids[~is_val].tolist())
                    va_gids.update(int(x) for x in gids[is_val].tolist())
            self.assertEqual(seen_gids, {0, 1})
            self.assertEqual(len(tr_gids & va_gids), 0)


if __name__ == '__main__':
    unittest.main()
