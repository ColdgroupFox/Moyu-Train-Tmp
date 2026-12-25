"""Batch 109 单测：截断 BPTT 连续 GRU、切分/掩码零泄露、差分学习率与 2-epoch 端到端冒烟。"""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import numpy as np
import torch

from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import collate_public_obs_v3, load_actor_bundle_v3
from ai_v3.search_v3 import SearchAgentV3
from ai_v3.train_distill_search_v3 import (
    EXCLUDED_VALUE_PREFIXES,
    HEAD_PREFIXES,
    build_diff_lr_param_groups,
    collate_episode_chunk,
    compute_opp_calibration_losses,
    compute_policy_kl_loss,
    forward_trajectory_chunk,
    load_selfplay_trajectories,
    train_distill_search,
)

U200_PATH = D2_DIR / 'checkpoints' / 'v4_b99_u200.pt'
SMOKE_DATA_DIR = D2_DIR / 'results' / 'fix_batch107b_smoke'
HUMAN_VAL_NPZ = D2_DIR / 'results' / 'fix_batch104' / 'human_demos_b99_ladder.npz'


class TestBatch109DistillSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not U200_PATH.is_file():
            raise unittest.SkipTest(f'缺少本地权重: {U200_PATH}')
        if not SMOKE_DATA_DIR.is_dir():
            raise unittest.SkipTest(f'缺少本地冒烟分片: {SMOKE_DATA_DIR}')
        cls.model = load_actor_bundle_v3(U200_PATH, device='cpu')
        cls.ds = load_selfplay_trajectories(SMOKE_DATA_DIR)

    def test_gru_truncated_bptt_continuity_and_reset(self):
        model = self.model
        model.eval()
        dev = torch.device('cpu')
        obs_keys = self.ds['obs_keys']
        eps = sorted(self.ds['train_episodes'] + self.ds['val_episodes'], key=lambda e: -e['length'])[:2]
        self.assertGreater(eps[0]['length'], 10)
        self.assertGreater(eps[1]['length'], 10)

        # (a) 整局顺序前向参考（forward_distill_seq）
        ref_lp_list, ref_sw_list, ref_act_list = [], [], []
        cat_obs = {
            k: torch.from_numpy(np.concatenate([ep['obs'][k] for ep in eps], axis=0)).to(dev)
            for k in obs_keys
        }
        cat_mask = torch.from_numpy(np.concatenate([ep['mask'] for ep in eps], axis=0)).to(dev)
        cat_ep_ids = torch.from_numpy(
            np.concatenate([np.full((ep['length'],), ep['episode_id'], dtype=np.int64) for ep in eps], axis=0)
        ).to(dev)
        with torch.no_grad():
            ref_out = model.forward_distill_seq(cat_obs, cat_mask, cat_ep_ids)
        offset = 0
        for ep in eps:
            ln = ep['length']
            ref_lp_list.append(ref_out['log_probs_legal'][offset : offset + ln])
            ref_sw_list.append(ref_out['opp_sw_logits'][offset : offset + ln])
            ref_act_list.append(ref_out['opp_act_logits'][offset : offset + ln])
            offset += ln

        # (b) 截断 BPTT（seq_len=7）跨块连续传递 hidden state
        seq_len = 7
        cur_eps = list(eps)
        cur_orig_ids = [0, 1]
        h = model.init_hidden(len(cur_eps), device=dev)
        pos = 0
        chunk_lp = {0: [], 1: []}
        chunk_sw = {0: [], 1: []}
        chunk_act = {0: [], 1: []}
        while cur_eps:
            active_idx, obs_t, batch_t, L, B = collate_episode_chunk(cur_eps, obs_keys, pos, seq_len, dev)
            if not active_idx:
                break
            if len(active_idx) != len(cur_eps):
                cur_eps = [cur_eps[i] for i in active_idx]
                cur_orig_ids = [cur_orig_ids[i] for i in active_idx]
                h = h[:, active_idx, :]
            with torch.no_grad():
                out = forward_trajectory_chunk(model, obs_t, batch_t['mask'], h, L, B)
            h = out['next_h']
            lp_3d = out['log_probs_legal'].reshape(L, B, -1)
            sw_3d = out['opp_sw_logits'].reshape(L, B, -1)
            act_3d = out['opp_act_logits'].reshape(L, B, -1)
            pv_2d = batch_t['pad_valid'].reshape(L, B)
            for j, oid in enumerate(cur_orig_ids):
                valid_j = pv_2d[:, j]
                chunk_lp[oid].append(lp_3d[valid_j, j])
                chunk_sw[oid].append(sw_3d[valid_j, j])
                chunk_act[oid].append(act_3d[valid_j, j])
            pos += L

        for oid in (0, 1):
            lp_bptt = torch.cat(chunk_lp[oid], dim=0)
            sw_bptt = torch.cat(chunk_sw[oid], dim=0)
            act_bptt = torch.cat(chunk_act[oid], dim=0)
            self.assertLess(float((lp_bptt - ref_lp_list[oid]).abs().max().item()), 1e-5)
            self.assertLess(float((sw_bptt - ref_sw_list[oid]).abs().max().item()), 1e-5)
            self.assertLess(float((act_bptt - ref_act_list[oid]).abs().max().item()), 1e-5)

        # (c) 负对照：若第 2 块清零 h，输出必须显著偏离（验证测试非空洞）
        _, obs_c1, bt_c1, L1, B1 = collate_episode_chunk([eps[0]], obs_keys, 0, seq_len, dev)
        _, obs_c2, bt_c2, L2, B2 = collate_episode_chunk([eps[0]], obs_keys, seq_len, seq_len, dev)
        with torch.no_grad():
            o1 = forward_trajectory_chunk(model, obs_c1, bt_c1['mask'], model.init_hidden(1, dev), L1, B1)
            o2_carry = forward_trajectory_chunk(model, obs_c2, bt_c2['mask'], o1['next_h'], L2, B2)
            o2_reset = forward_trajectory_chunk(model, obs_c2, bt_c2['mask'], model.init_hidden(1, dev), L2, B2)
        diff_reset = float((o2_carry['opp_act_logits'] - o2_reset['opp_act_logits']).abs().max().item())
        self.assertGreater(diff_reset, 1e-4, '每块清零 h 应显著改变第 2 块输出')

        # (d) 跨批次清零：新批次对同一轨迹起点清零 h 后输出应完全一致
        with torch.no_grad():
            o1_repeat = forward_trajectory_chunk(model, obs_c1, bt_c1['mask'], model.init_hidden(1, dev), L1, B1)
        self.assertLess(float((o1['log_probs_legal'] - o1_repeat['log_probs_legal']).abs().max().item()), 1e-6)

    def test_split_guard_and_zero_leak_masks(self):
        # 1) train/val game_id 重叠必须抛出 ValueError
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            shutil.copy2(SMOKE_DATA_DIR / 'manifest.json', td_p / 'manifest.json')
            with np.load(SMOKE_DATA_DIR / 'shard_000.npz', allow_pickle=False) as z0:
                d0 = {k: z0[k].copy() for k in z0.files}
            # 强行把最后一条轨迹标记为 is_val=True 且 game_id 复用第一条轨迹的 game_id
            last_eid = int(d0['episode_id'][-1])
            first_gid = int(d0['game_id'][0])
            sel_last = d0['episode_id'] == last_eid
            d0['game_id'][sel_last] = first_gid
            d0['is_val'][sel_last] = True
            d0['is_val'][~sel_last] = False
            with open(td_p / 'shard_000.npz', 'wb') as f:
                np.savez_compressed(f, **d0)
            with self.assertRaises(ValueError):
                load_selfplay_trajectories(td_p)

        # 2) 死后强制替换步不污染 opp_switch_head 梯度
        model = load_actor_bundle_v3(U200_PATH, device='cpu')
        model.eval()
        dev = torch.device('cpu')
        obs_keys = self.ds['obs_keys']
        ep0 = self.ds['train_episodes'][0]
        _, obs_t, batch_t, L, B = collate_episode_chunk([ep0], obs_keys, 0, 8, dev)
        batch_rep_only = dict(batch_t)
        batch_rep_only['opp_is_replacement'] = torch.ones_like(batch_t['opp_is_replacement'], dtype=torch.bool)
        batch_rep_only['opp_can_switch'] = torch.ones_like(batch_t['opp_can_switch'], dtype=torch.bool)
        model.zero_grad()
        out = forward_trajectory_chunk(model, obs_t, batch_rep_only['mask'], model.init_hidden(1, dev), L, B)
        loss_sw, loss_act, sw_m, act_m = compute_opp_calibration_losses(
            out['opp_sw_logits'], out['opp_act_logits'], batch_rep_only
        )
        self.assertFalse(bool(sw_m.any().item()))
        self.assertFalse(bool(act_m.any().item()))
        (loss_sw + loss_act).backward()
        for name, p in model.opp_switch_head.named_parameters():
            if p.grad is not None:
                self.assertEqual(float(p.grad.abs().max().item()), 0.0, f'opp_switch_head.{name} 梯度非零')

        # 3) 非法动作概率严格不进入策略 KL（前向和全部参数梯度差均为 0.0）
        model.zero_grad()
        out_a = forward_trajectory_chunk(model, obs_t, batch_t['mask'], model.init_hidden(1, dev), L, B)
        clean_probs = batch_t['search_policy_probs'].clone()
        dirty_probs = clean_probs.clone()
        illegal = ~batch_t['mask']
        self.assertTrue(bool(illegal.any().item()))
        dirty_probs[illegal] = 999.0

        sup_v = batch_t['pad_valid'] & batch_t['supervise_mask']
        loss_clean = compute_policy_kl_loss(out_a['log_probs_legal'], clean_probs, batch_t['mask'], sup_v)
        loss_clean.backward()
        grads_clean = {
            n: p.grad.detach().clone() for n, p in model.named_parameters() if p.grad is not None
        }

        model.zero_grad()
        out_b = forward_trajectory_chunk(model, obs_t, batch_t['mask'], model.init_hidden(1, dev), L, B)
        loss_dirty = compute_policy_kl_loss(out_b['log_probs_legal'], dirty_probs, batch_t['mask'], sup_v)
        loss_dirty.backward()

        self.assertEqual(float((loss_clean - loss_dirty).abs().item()), 0.0)
        for n, g_c in grads_clean.items():
            g_d = dict(model.named_parameters())[n].grad
            self.assertIsNotNone(g_d)
            self.assertEqual(float((g_c - g_d).abs().max().item()), 0.0, f'非法动作扰动影响了梯度: {n}')

    def test_diff_lr_param_groups(self):
        model = load_actor_bundle_v3(U200_PATH, device='cpu')
        groups = build_diff_lr_param_groups(model, lr_trunk=5e-5, lr_head=2e-4, weight_decay=1e-4)
        self.assertEqual(len(groups), 2)
        g_map = {g['name']: g for g in groups}
        self.assertEqual(g_map['trunk']['lr'], 5e-5)
        self.assertEqual(g_map['heads']['lr'], 2e-4)

        trunk_names = set(g_map['trunk']['param_names'])
        head_names = set(g_map['heads']['param_names'])
        self.assertTrue(trunk_names.isdisjoint(head_names))
        self.assertTrue(all(n.startswith(HEAD_PREFIXES) for n in head_names))
        self.assertTrue(all(not n.startswith(HEAD_PREFIXES) for n in trunk_names))
        self.assertTrue(all(not n.startswith(EXCLUDED_VALUE_PREFIXES) for n in trunk_names | head_names))

        for n, p in model.named_parameters():
            if n.startswith(EXCLUDED_VALUE_PREFIXES):
                self.assertFalse(p.requires_grad, f'{n} 应保持冻结')
            else:
                self.assertTrue(p.requires_grad, f'{n} 应参与训练')
                self.assertIn(n, trunk_names | head_names)

    def test_end_to_end_2epoch_smoke_and_inference_compat(self):
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / 'distill_smoke'
            metrics = train_distill_search(
                checkpoint=U200_PATH,
                data_dir=SMOKE_DATA_DIR,
                output_dir=out_dir,
                human_val_npz=HUMAN_VAL_NPZ if HUMAN_VAL_NPZ.is_file() else None,
                epochs=2,
                seq_len=32,
                batch_episodes=4,
                lr_trunk=5e-5,
                lr_head=2e-4,
                anchor_kl_coef=0.02,
                seed=42,
                device='cpu',
            )
            ckpt_out = out_dir / 'actor_v4_2_distill_best.pt'
            metrics_path = out_dir / 'metrics_distill.json'
            self.assertTrue(ckpt_out.is_file())
            self.assertTrue(metrics_path.is_file())
            loaded_metrics = json.loads(metrics_path.read_text(encoding='utf-8'))
            self.assertIn('u200_baseline', loaded_metrics)
            self.assertIn('best_val', loaded_metrics)
            self.assertEqual(len(loaded_metrics['history']), 2)
            self.assertIsNotNone(metrics['best_val']['policy_kl'])

            # 1) Raw 推理加载 + 1 步推演
            raw_model = load_actor_bundle_v3(ckpt_out, device='cpu')
            env = LadderBattleEnvV3(mode='meta_teams', max_turns=20, use_pbrs=False, obs_version='b99', seed=990001)
            (pub0, _), _, (m0, m1) = env.reset(seed=990001)
            o0 = collate_public_obs_v3([pub0], device='cpu')
            mk0 = torch.tensor([m0], dtype=torch.bool, device='cpu')
            h0 = raw_model.init_hidden(1, device='cpu')
            a0, _, _, _, probs0 = raw_model.act(o0, None, mk0, h0, deterministic=True)
            act_raw = int(a0.item())
            self.assertTrue(bool(m0[act_raw]))
            self.assertAlmostEqual(float(probs0.sum().item()), 1.0, places=5)

            # 2) SearchAgentV3 (B98 默认) 加载 + 1 步推演，sim_errs == 0
            agent = SearchAgentV3(
                raw_model,
                depth=1,
                num_worlds=2,
                top_k_me=5,
                top_k_opp_moves=3,
                top_k_opp_switches=2,
                solver='regret',
                cover_moves=True,
                obs_version='b99',
                development='routes',
                pp_tactics=False,
                selective_ply2=False,
                time_budget_ms=1000.0,
                device='cpu',
            )
            agent.reset()
            legal_cmds0 = env.legal_commands(0)
            act_search = int(agent.select_action(env.game, 0, env.tracker, legal_cmds0))
            self.assertTrue(bool(m0[act_search]))
            info = dict(getattr(agent, 'last_search_info', {}) or {})
            self.assertEqual(int(info.get('sim_errs', 0)), 0)


if __name__ == '__main__':
    unittest.main()
