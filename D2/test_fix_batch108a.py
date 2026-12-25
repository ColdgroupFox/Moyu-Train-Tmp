"""Batch 108a 单测：Track A 冻结主干对手头校准 + Track B Public Value Head 分片训练。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import torch
import torch.nn.functional as F

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

from ai_v3 import calibrate_opp_heads_v3 as cal
from ai_v3 import train_public_value_v3 as tpv
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import load_actor_bundle_v3
from ai_v3.public_value_v3 import load_public_value_head, public_obs_version_for
from ai_v3.search_v3 import SearchAgentV3

U200_CKPT = D2_DIR / 'checkpoints' / 'v4_b99_u200.pt'
SMOKE_DIR = D2_DIR / 'results' / 'fix_batch107b_smoke'


class TestBatch108a(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not U200_CKPT.is_file() or not SMOKE_DIR.is_dir():
            raise unittest.SkipTest('缺少本地 u200 权重或 Batch 107b 冒烟分片')
        cls.u200 = load_actor_bundle_v3(str(U200_CKPT), device='cpu')

    def test_track_a_frozen_backbone_bit_exact_and_own_logits_invariant(self):
        with tempfile.TemporaryDirectory() as td:
            metrics = cal.calibrate_opp_heads(
                checkpoint=U200_CKPT,
                data_dir=SMOKE_DIR,
                output_dir=td,
                epochs=2,
                batch_size=64,
                lr=1e-3,
                seed=42,
                device='cpu',
            )
            ckpt_out = Path(td) / 'actor_opp_cal_best.pt'
            self.assertTrue(ckpt_out.is_file())
            self.assertTrue((Path(td) / 'metrics_opp_cal.json').is_file())
            self.assertIn('u200_baseline', metrics)
            self.assertIn('temp_scaling_check', metrics)
            self.assertGreater(metrics['frozen_tensors_verified'], 100)

            cal_m = load_actor_bundle_v3(ckpt_out, device='cpu')
            u_sd = self.u200.state_dict()
            c_sd = cal_m.state_dict()
            opp_changed = False
            for k, v_u in u_sd.items():
                if k.startswith(('value_head.', 'public_value_head.')):
                    continue
                if k.startswith(('opp_switch_head.', 'opp_action_head.')):
                    if not torch.equal(v_u, c_sd[k]):
                        opp_changed = True
                else:
                    self.assertTrue(torch.equal(v_u, c_sd[k]), f'非对手头参数变化: {k}')
            self.assertTrue(opp_changed, '对手头参数应发生更新')

            # 同一批 b99 观测下，我方 skill/switch/gate logits 与 log_probs_legal 完全不变
            with np.load(SMOKE_DIR / 'shard_000.npz', allow_pickle=False) as z:
                obs_keys = [k for k in z.files if k not in cal.NON_OBS_KEYS]
                obs_t = {}
                for k in obs_keys:
                    arr = z[k][:16]
                    if arr.dtype == np.bool_:
                        obs_t[k] = torch.from_numpy(arr.copy())
                    elif np.issubdtype(arr.dtype, np.integer):
                        obs_t[k] = torch.from_numpy(arr.astype(np.int64, copy=False))
                    else:
                        obs_t[k] = torch.from_numpy(arr.astype(np.float32, copy=False))
                mask_t = torch.from_numpy(z['mask'][:16].copy())
                ep_t = torch.from_numpy(z['episode_id'][:16].copy())

            with torch.no_grad():
                o_u = self.u200.forward_distill_seq(obs_t, mask_t, episode_ids=ep_t)
                o_c = cal_m.forward_distill_seq(obs_t, mask_t, episode_ids=ep_t)
            for k in ('gate_logits', 'sk_logits', 'sw_logits', 'log_probs_legal'):
                diff = float((o_u[k] - o_c[k]).abs().max().item())
                self.assertEqual(diff, 0.0, f'{k} 发生漂移: max_diff={diff}')

    def test_masks_exclude_replacements_and_train_val_zero_overlap(self):
        # 1) 死后强制替换绝不进入 opp_switch / opp_action loss，且梯度为 0
        synth = {
            'opp_is_replacement': np.array([True, True, False, False], dtype=bool),
            'opp_can_switch': np.array([False, True, True, False], dtype=bool),
            'opp_is_active_switch': np.array([True, True, True, False], dtype=bool),
            'opp_action': np.array([5, 6, 4, 10], dtype=np.int64),
        }
        sw_m, act_m = cal.compute_opp_masks(synth)
        self.assertEqual(sw_m.tolist(), [False, False, True, False])
        self.assertEqual(act_m.tolist(), [False, False, True, False])

        # 验证死后替换步对 opp_switch_head 梯度严格为 0.0
        m = load_actor_bundle_v3(U200_CKPT, device='cpu')
        for p in m.parameters():
            p.requires_grad_(False)
        for p in m.opp_switch_head.parameters():
            p.requires_grad_(True)
        feat = torch.randn(4, m.hidden_dim)
        sm_t = torch.from_numpy(sw_m)
        yt = torch.tensor([0, 0, 1, 0], dtype=torch.long)
        loss_a = F.cross_entropy(m.opp_switch_head(feat[sm_t]), yt[sm_t])
        loss_a.backward()
        g_a = [p.grad.clone() for p in m.opp_switch_head.parameters()]
        m.zero_grad()
        # 修改被掩码替换步的 feature 与 label，梯度应逐比特相等
        feat2 = feat.clone()
        feat2[:2] = 999.0
        yt2 = torch.tensor([1, 1, 1, 0], dtype=torch.long)
        loss_b = F.cross_entropy(m.opp_switch_head(feat2[sm_t]), yt2[sm_t])
        loss_b.backward()
        g_b = [p.grad.clone() for p in m.opp_switch_head.parameters()]
        for ga, gb in zip(g_a, g_b):
            self.assertTrue(torch.equal(ga, gb))

        # 2) train/val game_id 重叠必须抛 ValueError
        bad_gids = np.array([0, 0, 1, 2], dtype=np.int64)
        bad_val = np.array([False, True, False, True], dtype=bool)
        with self.assertRaises(ValueError):
            cal.validate_train_val_disjoint(bad_gids, bad_val, label='bad_overlap')

    def test_end_to_end_smoke_2epochs_and_search_loading(self):
        with tempfile.TemporaryDirectory() as td:
            out_a = Path(td) / 'track_a'
            out_b0 = Path(td) / 'track_b_pure'
            out_b1 = Path(td) / 'track_b_aux'

            cal.calibrate_opp_heads(
                checkpoint=U200_CKPT, data_dir=SMOKE_DIR, output_dir=out_a,
                epochs=2, batch_size=64, lr=1e-3, seed=42, device='cpu',
            )
            mb0 = tpv.train_public_value_from_selfplay_shards(
                run_dir=out_b0, actor_path=U200_CKPT, data_dir=SMOKE_DIR,
                obs_version='b99', root_value_aux_weight=0.0,
                max_epochs=2, batch_size=64, lr=1e-3, seed=42, device='cpu',
            )
            mb1 = tpv.train_public_value_from_selfplay_shards(
                run_dir=out_b1, actor_path=U200_CKPT, data_dir=SMOKE_DIR,
                obs_version='b99', root_value_aux_weight=0.1,
                max_epochs=2, batch_size=64, lr=1e-3, seed=42, device='cpu',
            )
            for mb in (mb0, mb1):
                for seg in ('overall', 'turn_1_15', 'turn_16_35', 'turn_36_plus'):
                    self.assertIn(seg, mb['val'])
                self.assertLess(mb['reload_max_abs_diff'], 1e-6)

            # 加载进 SearchAgentV3 完成 1 步无报错推理
            env = LadderBattleEnvV3(mode='meta_teams', max_turns=40, use_pbrs=False, obs_version='b99', seed=310900)
            env.reset(seed=310900)
            legal = env.legal_commands(0)

            cal_model = load_actor_bundle_v3(out_a / 'actor_opp_cal_best.pt', device='cpu')
            ag_a = SearchAgentV3(
                cal_model, device='cpu', depth=1, num_worlds=3, solver='regret',
                cover_moves=True, development='routes', obs_version='b99',
                time_budget_ms=1000.0, seed=310900 + 777,
            )
            ag_a.reset()
            act_a = ag_a.select_action(env.game, 0, env.tracker, legal, deterministic=True)
            self.assertEqual(ag_a.last_search_info['sim_errs'], 0)
            self.assertIn(ag_a.last_search_info['cmd'], legal)
            self.assertGreaterEqual(act_a, 0)

            pv_head, _ = load_public_value_head(
                out_b0 / 'best_pv_b108a.pt',
                expected_actor=self.u200,
                expected_actor_path=U200_CKPT,
                expected_obs_version=public_obs_version_for('b99'),
                device='cpu',
            )
            ag_b = SearchAgentV3(
                self.u200, device='cpu', depth=1, num_worlds=3, solver='regret',
                cover_moves=True, development='routes', obs_version='b99',
                public_value_weight=0.15, public_value_head=pv_head, public_value_worlds='mid',
                time_budget_ms=1000.0, seed=310900 + 777,
            )
            ag_b.reset()
            act_b = ag_b.select_action(env.game, 0, env.tracker, legal, deterministic=True)
            self.assertEqual(ag_b.last_search_info['sim_errs'], 0)
            self.assertIn(ag_b.last_search_info['cmd'], legal)
            self.assertGreaterEqual(ag_b.last_search_info['public_value_fused_calls'], 1)
            self.assertGreaterEqual(act_b, 0)


if __name__ == '__main__':
    unittest.main()
