"""Batch 106a 单测：解耦 Anchor KL、gate 正例加权、门控温启、PBRS 缩放、RotationBotV3、Drive FUSE 重试与 2-update PPO 冒烟。"""
import copy
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import torch

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

from ai_v2.obs_v2 import ACTIONS
from ai_v2.team_pool import TeamPool
from ai_v3 import train_ppo_v3 as tr
from ai_v3.bots_v3 import RotationBotV3
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import build_model_v3, collate_public_obs_v3, compute_anchor_kl_v3, load_actor_bundle_v3
from ai_v3.obs_v3 import extract_public_obs_v3


def _make_b99_obs_batch(n: int = 4, seed: int = 106001):
    pool = TeamPool()
    raw = json.loads((D2_DIR / 'ai_v2' / 'meta_teams.json').read_text(encoding='utf-8-sig'))['teams']
    t0 = list(pool.compile_team(raw[0]['members']))
    t5 = list(pool.compile_team(raw[5]['members']))
    env = LadderBattleEnvV3(mode='meta_teams', team_pool=pool, use_pbrs=False, obs_version='b99', seed=seed)
    pubs = []
    masks = []
    env.reset(seed=seed, team0=t0, team1=t5)
    for step_i in range(n):
        pubs.append(extract_public_obs_v3(env.game, 0, env.tracker, version='b99'))
        leg = env.legal_commands(0)
        mk = np.array([a in leg for a in ACTIONS], dtype=bool)
        masks.append(mk)
        if step_i + 1 < n:
            env.step(0, 0)
    return pubs, np.stack(masks, axis=0)


class TestBatch106Phase2(unittest.TestCase):
    def test_decoupled_anchor_kl_zero_grad_on_gate_head(self):
        torch.manual_seed(10601)
        pubs, masks_np = _make_b99_obs_batch(n=4)
        obs_b = collate_public_obs_v3(pubs, device='cpu')
        mask_t = torch.from_numpy(masks_np)

        student = build_model_v3('v4', hidden_dim=128)
        ref = copy.deepcopy(student)
        # 扰动 student 的所有参数，确保与 ref 不同
        with torch.no_grad():
            for p in student.parameters():
                p.add_(0.05 * torch.randn_like(p))
            _, _, _, _, ref_probs = ref.act(obs_b, None, mask_t, ref.init_hidden(4), deterministic=True)

        # 1) decoupled 模式：gate_head 与 mech_adapter.gate_delta 梯度严格为 None，skill/switch 非零且有限
        student.zero_grad(set_to_none=True)
        emb, own_tok = student.encode_public_with_tokens(obs_b)
        mech_ctx = getattr(student, '_last_mech_ctx', None)
        gru_out, _ = student.gru(emb.unsqueeze(0), student.init_hidden(4))
        feat = gru_out.squeeze(0)
        _, sk_l, sw_l, lp_all = student._policy_parts(
            feat, own_tok, obs_b['active_skill_ids'], obs_b['active_skill_feats'], mask_t, mech_ctx=mech_ctx,
        )
        kl_dec = compute_anchor_kl_v3('decoupled', lp_all, ref_probs, mask_t, sk_logits=sk_l, sw_logits=sw_l)
        self.assertTrue(torch.isfinite(kl_dec))
        kl_dec.backward()
        for p in student.gate_head.parameters():
            self.assertIsNone(p.grad)
        self.assertIsNone(student.mech_adapter.gate_delta.weight.grad)
        self.assertIsNone(student.mech_adapter.gate_delta.bias.grad)
        self.assertTrue(any(p.grad is not None and float(p.grad.abs().sum().item()) > 0.0 for p in student.skill_scorer.parameters()))
        self.assertTrue(any(p.grad is not None and float(p.grad.abs().sum().item()) > 0.0 for p in student.switch_scorer.parameters()))

        # 2) 对照 coupled 模式：gate_head 确实收到非零梯度
        student.zero_grad(set_to_none=True)
        emb, own_tok = student.encode_public_with_tokens(obs_b)
        mech_ctx = getattr(student, '_last_mech_ctx', None)
        gru_out, _ = student.gru(emb.unsqueeze(0), student.init_hidden(4))
        feat = gru_out.squeeze(0)
        _, sk_l, sw_l, lp_all = student._policy_parts(
            feat, own_tok, obs_b['active_skill_ids'], obs_b['active_skill_feats'], mask_t, mech_ctx=mech_ctx,
        )
        kl_cpl = compute_anchor_kl_v3('coupled', lp_all, ref_probs, mask_t, sk_logits=sk_l, sw_logits=sw_l)
        kl_cpl.backward()
        self.assertTrue(any(p.grad is not None and float(p.grad.abs().sum().item()) > 0.0 for p in student.gate_head.parameters()))

        # 3) student == ref 时 decoupled KL ≈ 0
        with torch.no_grad():
            emb_r, own_tok_r = ref.encode_public_with_tokens(obs_b)
            mc_r = getattr(ref, '_last_mech_ctx', None)
            go_r, _ = ref.gru(emb_r.unsqueeze(0), ref.init_hidden(4))
            _, sk_r, sw_r, lp_r = ref._policy_parts(
                go_r.squeeze(0), own_tok_r, obs_b['active_skill_ids'], obs_b['active_skill_feats'], mask_t, mech_ctx=mc_r,
            )
            kl_zero = compute_anchor_kl_v3('decoupled', lp_r, ref_probs, mask_t, sk_logits=sk_r, sw_logits=sw_r)
            self.assertLess(float(kl_zero.item()), 1e-5)

    def test_bc_gate_pos_weight_only_weights_free_switches(self):
        torch.manual_seed(10602)
        pubs, masks_np = _make_b99_obs_batch(n=3)
        obs_b = collate_public_obs_v3(pubs, device='cpu')
        # 样本 0: 自由局面且动作是换宠 (4) -> 应加权
        # 样本 1: 自由局面且动作是留场 (0) -> 不加权
        # 样本 2: 阵亡补位 (sk_mask 全 False) 且动作是换宠 (4) -> 不加权
        masks_np[0, :4] = True
        masks_np[0, 4:10] = True
        masks_np[1, :4] = True
        masks_np[1, 4:10] = True
        masks_np[2, :4] = False
        masks_np[2, 4:10] = True
        mask_t = torch.from_numpy(masks_np)
        acts = torch.tensor([4, 0, 4], dtype=torch.long)

        model = build_model_v3('v4', hidden_dim=128)
        model.eval()
        with torch.no_grad():
            l_def, _ = model.compute_bc_loss(obs_b, mask_t, acts, label_smoothing=0.0)
            l_1, _ = model.compute_bc_loss(obs_b, mask_t, acts, label_smoothing=0.0, gate_pos_weight=1.0)
            self.assertEqual(float(l_def.item()), float(l_1.item()))

            l_w4, _ = model.compute_bc_loss(obs_b, mask_t, acts, label_smoothing=0.0, gate_pos_weight=4.0)
            # 手动加权样本 0 为 4.0，结果应与 gate_pos_weight=4.0 精确一致
            l_manual, _ = model.compute_bc_loss(
                obs_b, mask_t, acts, weights=torch.tensor([4.0, 1.0, 1.0]), label_smoothing=0.0,
            )
            self.assertAlmostEqual(float(l_w4.item()), float(l_manual.item()), places=6)

    def test_gate_warmup_only_updates_gate_head(self):
        torch.manual_seed(10603)
        pubs, masks_np = _make_b99_obs_batch(n=4)
        obs_b = collate_public_obs_v3(pubs, device='cpu')
        sw1 = int(np.where(masks_np[1, 4:10])[0][0]) + 4
        sw3 = int(np.where(masks_np[3, 4:10])[0][0]) + 4
        split = {
            'obs': obs_b,
            'mask': torch.from_numpy(masks_np),
            'action': torch.tensor([0, sw1, 0, sw3], dtype=torch.long),
            'opp_action': torch.tensor([0, 0, 0, 0], dtype=torch.long),
            'weight': torch.ones(4, dtype=torch.float32),
            'episode_id': torch.zeros(4, dtype=torch.long),
            'supervise_mask': torch.ones(4, dtype=torch.bool),
        }
        model = build_model_v3('v4', hidden_dim=128)
        before = {k: v.detach().clone() for k, v in model.state_dict().items()}
        tr.run_gate_warmup_v3(model, split, split, epochs=2, batch_size=4, lr=1e-3, gate_pos_weight=3.0)
        changed = [k for k, v in model.state_dict().items() if not torch.equal(v, before[k])]
        self.assertTrue(changed)
        for k in changed:
            self.assertTrue(k.startswith('gate_head.'), f'非 gate_head 参数被意外修改: {k}')
        self.assertTrue(all(p.requires_grad for p in model.parameters()))

    def test_pbrs_scale_and_rotation_bot_zero_leak(self):
        pool = TeamPool()
        raw = json.loads((D2_DIR / 'ai_v2' / 'meta_teams.json').read_text(encoding='utf-8-sig'))['teams']
        t0 = list(pool.compile_team(raw[0]['members']))
        t5 = list(pool.compile_team(raw[5]['members']))

        e_off = LadderBattleEnvV3(mode='meta_teams', team_pool=pool, use_pbrs=False, seed=10610)
        e_s0 = LadderBattleEnvV3(mode='meta_teams', team_pool=pool, use_pbrs=True, pbrs_scale=0.0, seed=10610)
        e_s02 = LadderBattleEnvV3(mode='meta_teams', team_pool=pool, use_pbrs=True, pbrs_scale=0.02, seed=10610)
        e_s10 = LadderBattleEnvV3(mode='meta_teams', team_pool=pool, use_pbrs=True, pbrs_scale=0.10, seed=10610)
        for e in (e_off, e_s0, e_s02, e_s10):
            e.reset(seed=10610, team0=t0, team1=t5)
        r_off = e_off.step(0, 0)[3][0]
        r_s0 = e_s0.step(0, 0)[3][0]
        r_s02 = e_s02.step(0, 0)[3][0]
        r_s10 = e_s10.step(0, 0)[3][0]
        self.assertEqual(r_off, r_s0)
        if abs(r_s10 - r_off) > 1e-6:
            self.assertAlmostEqual(r_s02 - r_off, 0.2 * (r_s10 - r_off), places=5)

        # RotationBotV3：前排 0 PP 时必须轮转，且敌方隐藏五维扰动 0 泄漏
        e_bot = LadderBattleEnvV3(mode='meta_teams', team_pool=pool, use_pbrs=False, seed=10611)
        e_bot.reset(seed=10611, team0=t5, team1=t0)
        e_bot.game.pp[0][0] = [0, 0, 0, 0]
        leg = e_bot.legal_commands(0)
        bot = RotationBotV3(seed=10612)
        act = bot.select_action(e_bot.game, 0, leg)
        self.assertTrue(ACTIONS[act].startswith('s'), f'0 PP 前排应主动轮转，实际选 {ACTIONS[act]}')

        e_pert = LadderBattleEnvV3(mode='meta_teams', team_pool=pool, use_pbrs=False, seed=10611)
        e_pert.reset(seed=10611, team0=t5, team1=t0)
        e_pert.game.pp[0][0] = [0, 0, 0, 0]
        e_pert.game.spec = (
            e_pert.game.spec[0],
            tuple(replace(p, attack=500, defense=500, magic=500, resist=500, speed=500, ev=(252, 252, 6, 0, 0, 0)) for p in e_pert.game.spec[1]),
        )
        act_pert = RotationBotV3(seed=10612).select_action(e_pert.game, 0, leg)
        self.assertEqual(act, act_pert)

    def test_drive_fuse_retry_helpers(self):
        with tempfile.TemporaryDirectory() as td:
            jpath = Path(td) / 'nested' / 'metrics.jsonl'
            real_open = open
            calls = {'open': 0}
            def _flaky_open(path, *args, **kwargs):
                if Path(path) == jpath and calls['open'] < 2:
                    calls['open'] += 1
                    raise FileNotFoundError('simulated FUSE drop')
                return real_open(path, *args, **kwargs)
            with patch('builtins.open', side_effect=_flaky_open):
                tr._safe_append_jsonl(jpath, {'update': 1, 'ok': True}, retries=3, delay_s=0.0)
            self.assertEqual(calls['open'], 2)
            self.assertEqual(json.loads(jpath.read_text(encoding='utf-8').strip())['update'], 1)

            tpath = Path(td) / 'ckpt' / 'test.pt'
            real_save = torch.save
            tcalls = {'save': 0}
            def _flaky_save(obj, path, *args, **kwargs):
                if tcalls['save'] < 2:
                    tcalls['save'] += 1
                    raise FileNotFoundError('simulated FUSE save drop')
                return real_save(obj, path, *args, **kwargs)
            with patch('torch.save', side_effect=_flaky_save):
                tr._safe_torch_save({'k': 123}, tpath, retries=3, delay_s=0.0)
            self.assertEqual(tcalls['save'], 2)
            self.assertEqual(torch.load(str(tpath), weights_only=False)['k'], 123)

    def test_cli_defaults_backward_compat(self):
        args = tr.parse_args([])
        self.assertEqual(args.anchor_kl_mode, 'coupled')
        self.assertEqual(args.bc_gate_pos_weight, 1.0)
        self.assertEqual(args.bc_aux_horizon, 0)
        self.assertEqual(args.gate_warmup_epochs, 0)
        self.assertEqual(args.pbrs_scale, 0.10)
        self.assertEqual(args.rotation_prob, 0.0)
        self.assertIsNone(args.gate_lr)

    def test_ppo_2_update_cpu_smoke_all_b106_features(self):
        pubs, masks_np = _make_b99_obs_batch(n=4)
        sw1 = int(np.where(masks_np[1, 4:10])[0][0]) + 4
        sw3 = int(np.where(masks_np[3, 4:10])[0][0]) + 4
        acts_np = np.array([0, sw1, 0, sw3], dtype=np.int64)
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            npz_path = td_p / 'smoke_b99.npz'
            save_dict = {
                'meta_json': np.array(json.dumps({'obs_version': 'b99'})),
                'train_mask': masks_np,
                'train_action': acts_np,
                'train_opp_action': np.array([0, 0, 0, 0], dtype=np.int64),
                'train_weight': np.ones(4, dtype=np.float32),
                'train_episode_id': np.zeros(4, dtype=np.int64),
                'train_step_idx': np.arange(4, dtype=np.int64),
                'val_mask': masks_np,
                'val_action': acts_np,
                'val_opp_action': np.array([0, 0, 0, 0], dtype=np.int64),
                'val_weight': np.ones(4, dtype=np.float32),
                'val_episode_id': np.zeros(4, dtype=np.int64),
                'val_step_idx': np.arange(4, dtype=np.int64),
            }
            for k in pubs[0]:
                arr = np.stack([p[k] for p in pubs], axis=0)
                save_dict[f'train_{k}'] = arr
                save_dict[f'val_{k}'] = arr
            np.savez(str(npz_path), **save_dict)

            out_dir = td_p / 'run_b106'
            args = tr.parse_args([
                '--arch', 'v4',
                '--obs-version', 'b99',
                '--hidden-dim', '128',
                '--bc-demos', str(npz_path),
                '--bc-pretrain-epochs', '0',
                '--bc-aux-coef', '0.10',
                '--bc-aux-horizon', '150',
                '--bc-gate-pos-weight', '3.5',
                '--gate-warmup-epochs', '1',
                '--gate-warmup-lr', '1e-4',
                '--anchor-kl-coef', '0.05',
                '--anchor-kl-mode', 'decoupled',
                '--pbrs-scale', '0.02',
                '--rotation-prob', '0.35',
                '--coach-prob', '0.20',
                '--tactical-prob', '0.15',
                '--pfsp-prob', '0.10',
                '--meta-pool-ratio', '0.35',
                '--num-envs', '2',
                '--rollout-steps', '8',
                '--total-updates', '2',
                '--ppo-epochs', '1',
                '--num-minibatches', '2',
                '--eval-interval', '2',
                '--eval-games', '2',
                '--max-turns', '12',
                '--save-dir', str(out_dir),
                '--device', 'cpu',
            ])
            tr.train(args)
            metrics_p = out_dir / 'metrics.jsonl'
            self.assertTrue(metrics_p.is_file())
            rows = [json.loads(ln) for ln in metrics_p.read_text(encoding='utf-8').splitlines() if ln.strip()]
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[-1].get('anchor_kl_mode'), 'decoupled')
            self.assertGreater(rows[-1].get('bc_aux_coef', 0.0), 0.0)
            self.assertTrue((out_dir / 'latest.pt').is_file())
            self.assertTrue((out_dir / 'actor_latest.pt').is_file())
            reloaded = load_actor_bundle_v3(out_dir / 'actor_latest.pt', device='cpu')
            self.assertEqual(reloaded.arch, 'v4')
            self.assertEqual(reloaded.obs_version, 'b99')


if __name__ == '__main__':
    unittest.main()
