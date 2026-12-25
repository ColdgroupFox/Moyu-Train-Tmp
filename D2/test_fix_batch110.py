"""Batch 110 单测：u200 对手池重归一化、盲测种子守卫、无加权对手头辅助监督、联合门控选模与 2-update 冒烟。"""
import copy
import json
from pathlib import Path
import random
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
from ai_v3.train_distill_search_v3 import load_selfplay_trajectories
from ai_v3.train_ppo_v3 import (
    _save_best_ckpt,
    compute_effective_opp_probs,
    parse_args,
    run_selfplay_opp_aux_step,
    should_save_best_u200,
    train,
    validate_eval_u200_seed,
)

U200_PATH = D2_DIR / 'checkpoints' / 'v4_b99_u200.pt'
SMOKE_DATA_DIR = D2_DIR / 'results' / 'fix_batch107b_smoke'


class TestBatch110PPOExtensions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not U200_PATH.is_file():
            raise unittest.SkipTest(f'缺少本地权重: {U200_PATH}')
        if not SMOKE_DATA_DIR.is_dir():
            raise unittest.SkipTest(f'缺少本地冒烟分片: {SMOKE_DATA_DIR}')

    def test_defaults_seed_guard_renorm_and_disjoint(self):
        # 1) 默认全关向后兼容
        args = parse_args([])
        self.assertEqual(args.anchor_opp_ckpt, '')
        self.assertEqual(args.anchor_opp_prob, 0.0)
        self.assertEqual(args.eval_u200_games, 0)
        self.assertEqual(args.eval_u200_seed, 650000)
        self.assertEqual(args.selfplay_aux_dir, '')
        self.assertEqual(args.opp_aux_sw_coef, 0.0)
        self.assertEqual(args.opp_aux_act_coef, 0.0)
        self.assertEqual(args.opp_aux_batches, 2)
        self.assertEqual(args.opp_aux_seq_len, 64)
        self.assertEqual(args.opp_aux_batch_eps, 16)
        self.assertEqual(args.best_u200_min_opp_auc, 0.65)
        self.assertEqual(args.best_u200_max_opp_sw_pred, 0.035)

        # --updates 简写兼容 --total-updates
        args_u = parse_args(['--updates', '7'])
        self.assertEqual(args_u.total_updates, 7)

        # 2) 重归一化校验
        eff0 = compute_effective_opp_probs(args, {'fixed_a': 0.1}, anchor_prob=0.0)
        self.assertEqual(eff0['anchor_u200'], 0.0)
        self.assertAlmostEqual(eff0['coach'], args.coach_prob)
        self.assertAlmostEqual(eff0['pfsp'], args.pfsp_prob)
        self.assertAlmostEqual(eff0['fixed']['fixed_a'], 0.1)

        eff3 = compute_effective_opp_probs(args, {'fixed_a': 0.1}, anchor_prob=0.3)
        self.assertAlmostEqual(eff3['anchor_u200'], 0.3)
        self.assertAlmostEqual(eff3['coach'], args.coach_prob * 0.7)
        self.assertAlmostEqual(eff3['tactical'], args.tactical_prob * 0.7)
        self.assertAlmostEqual(eff3['fixed']['fixed_a'], 0.07)
        total = (
            eff3['anchor_u200'] + eff3['coach'] + eff3['tactical']
            + eff3['rotation'] + eff3['pfsp'] + sum(eff3['fixed'].values()) + eff3['self']
        )
        self.assertAlmostEqual(total, 1.0, places=7)

        # 3) 盲测种子禁区守卫
        validate_eval_u200_seed(650000, 64)
        with self.assertRaises(ValueError):
            validate_eval_u200_seed(700000, 0)
        with self.assertRaises(ValueError):
            validate_eval_u200_seed(750000, 64)
        with self.assertRaises(ValueError):
            validate_eval_u200_seed(699900, 64)  # 末种子 699900 + 31*37 = 701047 >= 700000
        with self.assertRaises(ValueError):
            validate_eval_u200_seed(650000, 5)  # 奇数局数

        # 4) train/val game_id 重叠必抛 ValueError
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            shutil.copy2(SMOKE_DATA_DIR / 'manifest.json', td_p / 'manifest.json')
            with np.load(SMOKE_DATA_DIR / 'shard_000.npz', allow_pickle=False) as z0:
                d0 = {k: z0[k].copy() for k in z0.files}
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

    def test_opp_aux_mask_zero_grad_and_no_nan_or_mask_corruption(self):
        ds = load_selfplay_trajectories(SMOKE_DATA_DIR)
        model = load_actor_bundle_v3(U200_PATH, device='cpu')
        opt = torch.optim.Adam(model.parameters(), lr=1e-4)
        dev = torch.device('cpu')

        # 1) 全死后强制替换步：opp_switch_head 零更新
        rep_eps = []
        for ep in ds['train_episodes'][:2]:
            ep_c = copy.deepcopy(ep)
            ep_c['opp_is_replacement'][:] = True
            ep_c['opp_can_switch'][:] = True
            rep_eps.append(ep_c)
        orig_sw_sd = {k: v.detach().clone() for k, v in model.opp_switch_head.state_dict().items()}
        res_rep = run_selfplay_opp_aux_step(
            model, opt, rep_eps, ds['obs_keys'], dev, random.Random(1),
            sw_coef=0.3, act_coef=0.15, num_batches=1, seq_len=32, batch_eps=2,
        )
        self.assertEqual(res_rep['opp_aux_chunks'], 0)
        for k, v in model.opp_switch_head.state_dict().items():
            self.assertTrue(torch.equal(v.detach(), orig_sw_sd[k]), f'死后替换步修改了 {k}')

        # 2) 真实数据更新：无 NaN/Inf，非法动作概率仍严格为 0.0
        res_real = run_selfplay_opp_aux_step(
            model, opt, ds['train_episodes'], ds['obs_keys'], dev, random.Random(2),
            sw_coef=0.3, act_coef=0.15, num_batches=1, seq_len=32, batch_eps=4,
        )
        self.assertGreater(res_real['opp_aux_chunks'], 0)
        self.assertTrue(np.isfinite(res_real['opp_aux_loss']))
        for n, p in model.named_parameters():
            self.assertTrue(bool(torch.isfinite(p).all().item()), f'参数出现 NaN/Inf: {n}')

        env = LadderBattleEnvV3(mode='meta_teams', max_turns=20, use_pbrs=False, obs_version='b99', seed=651001)
        (pub0, _), _, (m0, _) = env.reset(seed=651001)
        with torch.no_grad():
            o0 = collate_public_obs_v3([pub0], device='cpu')
            mk0 = torch.tensor([m0], dtype=torch.bool, device='cpu')
            _, _, _, _, probs0 = model.act(o0, None, mk0, model.init_hidden(1, dev), deterministic=True)
        illegal = ~mk0
        if illegal.any():
            self.assertEqual(float(probs0[illegal].abs().max().item()), 0.0)
        self.assertAlmostEqual(float(probs0.sum().item()), 1.0, places=5)

    def test_best_u200_gating_logic_and_save_guard(self):
        # 高胜率但 AUC 不达标 -> 拒绝
        ok, rsn = should_save_best_u200(
            eval_vs_u200_wr=0.65, best_vs_u200_wr=0.50, require_opp_gate=True,
            sp_val_opp_sw_auc=0.58, sp_val_opp_sw_mean_pred=0.020,
            min_opp_auc=0.65, max_opp_sw_pred=0.035,
        )
        self.assertFalse(ok)
        self.assertEqual(rsn, 'opp_auc_below_threshold')

        # 高胜率 + AUC 达标，但 mean_pred 虚高 -> 拒绝
        ok, rsn = should_save_best_u200(
            eval_vs_u200_wr=0.65, best_vs_u200_wr=0.50, require_opp_gate=True,
            sp_val_opp_sw_auc=0.72, sp_val_opp_sw_mean_pred=0.042,
            min_opp_auc=0.65, max_opp_sw_pred=0.035,
        )
        self.assertFalse(ok)
        self.assertEqual(rsn, 'opp_sw_pred_above_threshold')

        # AUC 为 None -> 拒绝
        ok, _ = should_save_best_u200(
            eval_vs_u200_wr=0.65, best_vs_u200_wr=0.50, require_opp_gate=True,
            sp_val_opp_sw_auc=None, sp_val_opp_sw_mean_pred=0.020,
        )
        self.assertFalse(ok)

        # warmup 阶段 -> 拒绝
        ok, _ = should_save_best_u200(
            eval_vs_u200_wr=0.65, best_vs_u200_wr=0.50, require_opp_gate=True,
            sp_val_opp_sw_auc=0.80, sp_val_opp_sw_mean_pred=0.020, is_warmup=True,
        )
        self.assertFalse(ok)

        # 全部达标 -> 落盘并且可重载；后续未达标不覆盖原文件
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            model = load_actor_bundle_v3(U200_PATH, device='cpu')
            ok, rsn = should_save_best_u200(
                eval_vs_u200_wr=0.625, best_vs_u200_wr=0.50, require_opp_gate=True,
                sp_val_opp_sw_auc=0.75, sp_val_opp_sw_mean_pred=0.021,
            )
            self.assertTrue(ok)
            self.assertEqual(rsn, 'ok')
            _save_best_ckpt(model, sd, 'best_u200', 'eval_vs_u200_wr', 0.625, 10, obs_version='b99')
            actor_p = sd / 'actor_best_u200.pt'
            self.assertTrue(actor_p.is_file())
            mtime0 = actor_p.stat().st_mtime_ns
            reloaded = load_actor_bundle_v3(actor_p, device='cpu')
            self.assertEqual(getattr(reloaded, 'obs_version', None), 'b99')

            ok2, _ = should_save_best_u200(
                eval_vs_u200_wr=0.70, best_vs_u200_wr=0.625, require_opp_gate=True,
                sp_val_opp_sw_auc=0.55, sp_val_opp_sw_mean_pred=0.020,
            )
            self.assertFalse(ok2)
            self.assertEqual(actor_p.stat().st_mtime_ns, mtime0)

    def test_end_to_end_2update_cpu_smoke_and_search_compat(self):
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / 'b110_smoke'
            args = parse_args([
                '--arch', 'v4',
                '--obs-version', 'b99',
                '--init-actor', str(U200_PATH),
                '--anchor-opp-ckpt', str(U200_PATH),
                '--anchor-opp-prob', '0.3',
                '--eval-u200-games', '4',
                '--eval-u200-seed', '650000',
                '--selfplay-aux-dir', str(SMOKE_DATA_DIR),
                '--opp-aux-sw-coef', '0.3',
                '--opp-aux-act-coef', '0.15',
                '--opp-aux-batches', '1',
                '--opp-aux-seq-len', '32',
                '--opp-aux-batch-eps', '4',
                '--num-envs', '2',
                '--rollout-steps', '16',
                '--ppo-epochs', '1',
                '--num-minibatches', '1',
                '--eval-games', '2',
                '--eval-interval', '2',
                '--updates', '2',
                '--max-turns', '20',
                '--save-dir', str(out_dir),
                '--device', 'cpu',
            ])
            train(args)
            metrics_path = out_dir / 'metrics.jsonl'
            self.assertTrue(metrics_path.is_file())
            rows = [json.loads(line) for line in metrics_path.read_text(encoding='utf-8').splitlines() if line.strip()]
            self.assertEqual(len(rows), 2)
            last = rows[-1]
            for key in (
                'opp_aux_loss', 'eval_vs_u200_wr', 'eval_vs_u200_pairs',
                'eval_vs_u200_active_sw_rate', 'sp_val_opp_sw_nll', 'ep_errs',
            ):
                self.assertIn(key, last)
            self.assertEqual(int(last['ep_errs']), 0)

            actor_p = out_dir / 'actor_latest.pt'
            self.assertTrue(actor_p.is_file())
            raw_model = load_actor_bundle_v3(actor_p, device='cpu')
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
            env = LadderBattleEnvV3(mode='meta_teams', max_turns=20, use_pbrs=False, obs_version='b99', seed=652001)
            (pub0, _), _, (m0, _) = env.reset(seed=652001)
            agent.reset()
            a0 = int(agent.select_action(env.game, 0, env.tracker, env.legal_commands(0)))
            self.assertTrue(bool(m0[a0]))
            self.assertEqual(int((agent.last_search_info or {}).get('sim_errs', 0)), 0)


if __name__ == '__main__':
    unittest.main()
