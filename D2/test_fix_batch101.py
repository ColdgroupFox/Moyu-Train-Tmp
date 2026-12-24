"""Batch 101a 单元测试：V4 b99 受控在线 PPO 微调基础设施。"""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import numpy as np
import torch

from ai_v3.env_v3 import LadderBattleEnvV3, SubprocLadderVecEnvV3
from ai_v3.mechanisms99 import B99_BOOL_KEYS, B99_FLOAT_KEYS, B99_SCHEMA_HASH, MECHANISM_VOCAB_HASH
from ai_v3.model_v3 import build_model_v3, collate_public_obs_v3, load_actor_bundle_v3
from ai_v3.search_v3 import SearchAgentV3
from ai_v3 import train_ppo_v3

RUN_G_PATH = D2_DIR / 'results' / 'fix_batch93' / 'weights' / 'run_g.pt'
U480_PATH = D2_DIR / 'ai_v3' / 'checkpoints' / 'v3_2_u480.pt'


class TestBatch101a(unittest.TestCase):
    def test_01_env_heterogeneous_obs_and_vec_switch(self):
        # 单 env: b99 + legacy + extra_p0_obs_version=legacy
        env = LadderBattleEnvV3(
            mode='meta_teams', obs_version='b99', opp_obs_version='legacy',
            extra_p0_obs_version='legacy', seed=101,
        )
        (pub0, pub1), _, (m0, m1) = env.reset(seed=101)
        for k in B99_FLOAT_KEYS + B99_BOOL_KEYS:
            self.assertIn(k, pub0)
            self.assertNotIn(k, pub1)
        self.assertIsNotNone(env.last_pub0_ref)
        for k in B99_FLOAT_KEYS + B99_BOOL_KEYS:
            self.assertNotIn(k, env.last_pub0_ref)

        a0 = int(np.nonzero(m0)[0][0])
        a1 = int(np.nonzero(m1)[0][0])
        (pub0_n, pub1_n), _, _, _, _, info = env.step(a0, a1)
        self.assertIn('unit_mechanisms', pub0_n)
        self.assertNotIn('unit_mechanisms', pub1_n)
        self.assertIn('pub0_ref', info)
        self.assertNotIn('unit_mechanisms', info['pub0_ref'])

        # 单 env: b99 + skip
        env_skip = LadderBattleEnvV3(mode='meta_teams', obs_version='b99', opp_obs_version='skip', seed=102)
        (p0_s, p1_s), _, _ = env_skip.reset(seed=102)
        self.assertIn('unit_mechanisms', p0_s)
        self.assertIsNone(p1_s)

        # SubprocLadderVecEnvV3: set_opp_obs_version 全局与单 env 切换
        vec = SubprocLadderVecEnvV3(
            2, base_seed=201, mode='meta_teams', max_turns=20,
            obs_version='b99', opp_obs_version='b99', extra_p0_obs_version='legacy',
        )
        try:
            batch = vec.reset_all()
            self.assertIn('unit_mechanisms', batch[0][0][0])
            self.assertIn('unit_mechanisms', batch[0][0][1])
            refs = vec.get_pub0_refs()
            self.assertEqual(len(refs), 2)
            self.assertNotIn('unit_mechanisms', refs[0])

            # 仅切 env 0 为 legacy
            p1_one = vec.set_opp_obs_version('legacy', env_idx=0)
            self.assertEqual(len(p1_one), 1)
            self.assertNotIn('unit_mechanisms', p1_one[0])

            # 全局切 skip
            p1_skip = vec.set_opp_obs_version('skip')
            self.assertEqual(p1_skip, [None, None])

            # 全局切回 b99
            p1_b99 = vec.set_opp_obs_version('b99')
            self.assertIn('unit_mechanisms', p1_b99[0])
            self.assertIn('unit_mechanisms', p1_b99[1])
        finally:
            vec.close()

    def test_02_v4_warmstart_critic_assertion_and_opp_heads_grad(self):
        self.assertTrue(RUN_G_PATH.is_file(), f'缺少 {RUN_G_PATH}')
        model = build_model_v3('v4').to('cpu')
        st = train_ppo_v3.load_init_actor_into_model(model, RUN_G_PATH, torch.device('cpu'))
        self.assertEqual(st['src_arch'], 'v3_2')
        self.assertEqual(st['dst_arch'], 'v4')

        # mech_adapter 5 个输出层保持零初始化
        for name in ('unit_out', 'relation_out', 'skill_delta', 'gate_delta', 'switch_delta'):
            layer = getattr(model.mech_adapter, name)
            self.assertTrue(torch.equal(layer.weight, torch.zeros_like(layer.weight)))
            self.assertTrue(torch.equal(layer.bias, torch.zeros_like(layer.bias)))

        # 对纯 Actor 导出调用 init-critic 必须硬报错
        with self.assertRaises(ValueError):
            train_ppo_v3.load_init_critic_into_model(model, RUN_G_PATH, torch.device('cpu'))

        # 合法 Critic checkpoint 可成功加载
        with tempfile.TemporaryDirectory() as td:
            src_full = build_model_v3('v3_2')
            for k, p in src_full.named_parameters():
                if k.startswith('value_head.'):
                    p.data.fill_(0.123)
            c_path = Path(td) / 'full_critic.pt'
            torch.save({'arch': 'v3_2', 'model': src_full.state_dict()}, c_path)
            cst = train_ppo_v3.load_init_critic_into_model(model, c_path, torch.device('cpu'))
            self.assertGreater(cst['loaded_critic_keys'], 0)
            for k, p in model.named_parameters():
                if k.startswith('value_head.'):
                    self.assertTrue(torch.allclose(p, torch.full_like(p, 0.123)))

        # 验证 opp_switch_head / opp_action_head 收到非零梯度
        env = LadderBattleEnvV3(mode='meta_teams', obs_version='b99', seed=303)
        (pub0, _), (priv0, _), (m0, _) = env.reset(seed=303)
        o_seq = {k: v.unsqueeze(0) for k, v in collate_public_obs_v3([pub0]).items()}
        p_seq = torch.tensor([[priv0]], dtype=torch.float32)
        m_seq = torch.tensor([[m0]], dtype=torch.bool)
        a_seq = torch.tensor([[int(np.nonzero(m0)[0][0])]], dtype=torch.long)
        d_seq = torch.tensor([[False]], dtype=torch.bool)
        h0 = model.init_hidden(1)
        lp, ent, val, feat = model.evaluate_sequences(o_seq, p_seq, m_seq, a_seq, d_seq, h0, return_opp_preds=True)
        opp_tgt = torch.tensor([[1]], dtype=torch.long)
        loss = -lp.mean() + 0.5 * val.pow(2).mean() + 0.2 * model.compute_opp_pred_loss(feat, opp_tgt)
        model.zero_grad()
        loss.backward()
        sw_grad = sum(p.grad.abs().sum().item() for p in model.opp_switch_head.parameters() if p.grad is not None)
        ac_grad = sum(p.grad.abs().sum().item() for p in model.opp_action_head.parameters() if p.grad is not None)
        self.assertGreater(sw_grad, 0.0)
        self.assertGreater(ac_grad, 0.0)

    def test_03_load_bc_demos_b99_bool_dtypes_and_version_check(self):
        env = LadderBattleEnvV3(mode='meta_teams', obs_version='b99', seed=404)
        (pub0, _), _, (m0, _) = env.reset(seed=404)
        payload = {}
        for k, v in pub0.items():
            arr = np.asarray([v])
            if k in B99_BOOL_KEYS:
                arr = arr.astype(bool)
            payload[f'train_{k}'] = arr
        payload['train_mask'] = np.asarray([m0], dtype=bool)
        payload['train_action'] = np.asarray([int(np.nonzero(m0)[0][0])], dtype=np.int64)
        payload['train_weight'] = np.asarray([1.0], dtype=np.float32)
        payload['meta_json'] = np.array(json.dumps({'obs_version': 'b99'}))

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'demos_b99.npz'
            np.savez_compressed(str(p), **payload)
            tr, _, meta = train_ppo_v3._load_bc_demos_v3(p, torch.device('cpu'), expected_obs_version='b99')
            self.assertEqual(meta['obs_version'], 'b99')
            for bk in B99_BOOL_KEYS:
                self.assertEqual(tr['obs'][bk].dtype, torch.bool, f'{bk} 必须保持 torch.bool')
            for fk in B99_FLOAT_KEYS:
                self.assertEqual(tr['obs'][fk].dtype, torch.float32)

            with self.assertRaises(ValueError):
                train_ppo_v3._load_bc_demos_v3(p, torch.device('cpu'), expected_obs_version='legacy')

    def test_04_critic_warmup_and_grouped_lr(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            src_full = build_model_v3('v3_2')
            c_path = td_p / 'critic.pt'
            torch.save({'arch': 'v3_2', 'model': src_full.state_dict()}, c_path)

            # 单步手动验证 Critic-only warmup 冻结语义与 4 组 LR
            model = build_model_v3('v4')
            args = train_ppo_v3.parse_args([
                '--arch', 'v4', '--obs-version', 'b99',
                '--adapter-lr', '1e-4', '--critic-lr', '2e-4',
                '--heads-lr', '3e-5', '--backbone-lr', '1e-5',
            ])
            opt, grouped = train_ppo_v3.build_ppo_optimizer(model, args)
            self.assertTrue(grouped)
            names = [g['name'] for g in opt.param_groups]
            self.assertEqual(names, ['adapter', 'critic', 'heads', 'backbone'])
            lrs = {g['name']: g['lr'] for g in opt.param_groups}
            self.assertAlmostEqual(lrs['adapter'], 1e-4)
            self.assertAlmostEqual(lrs['critic'], 2e-4)
            self.assertAlmostEqual(lrs['heads'], 3e-5)
            self.assertAlmostEqual(lrs['backbone'], 1e-5)

            snap = {n: p.detach().clone() for n, p in model.named_parameters()}
            env = LadderBattleEnvV3(mode='meta_teams', obs_version='b99', seed=505)
            (pub0, _), (priv0, _), (m0, _) = env.reset(seed=505)
            o_seq = {k: v.unsqueeze(0) for k, v in collate_public_obs_v3([pub0]).items()}
            p_seq = torch.tensor([[priv0]], dtype=torch.float32)
            m_seq = torch.tensor([[m0]], dtype=torch.bool)
            a_seq = torch.tensor([[int(np.nonzero(m0)[0][0])]], dtype=torch.long)
            d_seq = torch.tensor([[False]], dtype=torch.bool)
            h0 = model.init_hidden(1)

            # Warmup step: 仅 value_head.* 更新
            for n, p in model.named_parameters():
                p.requires_grad_(n.startswith('value_head.'))
            _, _, val = model.evaluate_sequences(o_seq, p_seq, m_seq, a_seq, d_seq, h0)
            loss = 0.5 * (val - 1.0).pow(2).mean()
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            vh_changed = False
            for n, p in model.named_parameters():
                if n.startswith('value_head.'):
                    if not torch.equal(p.detach(), snap[n]):
                        vh_changed = True
                else:
                    self.assertTrue(torch.equal(p.detach(), snap[n]), f'Warmup 不得修改非 Critic 参数: {n}')
            self.assertTrue(vh_changed)

            # Regular step: 4 组全部解冻并更新
            for p in model.parameters():
                p.requires_grad_(True)
            snap2 = {n: p.detach().clone() for n, p in model.named_parameters()}
            lp, ent, val, feat, _ = train_ppo_v3._evaluate_sequences_with_logp_all(model, o_seq, p_seq, m_seq, a_seq, d_seq, h0)
            loss2 = -lp.mean() + 0.5 * (val - 0.5).pow(2).mean() - 0.01 * ent.mean() + 0.1 * model.compute_opp_pred_loss(feat, torch.tensor([[1]]))
            opt.zero_grad(set_to_none=True)
            loss2.backward()
            opt.step()
            changed_groups = set()
            for n, p in model.named_parameters():
                if not torch.equal(p.detach(), snap2[n]):
                    if n.startswith('mech_adapter.'):
                        changed_groups.add('adapter')
                    elif n.startswith('value_head.'):
                        changed_groups.add('critic')
                    elif n.startswith(train_ppo_v3.HEAD_PREFIXES):
                        changed_groups.add('heads')
                    else:
                        changed_groups.add('backbone')
            self.assertEqual(changed_groups, {'adapter', 'critic', 'heads', 'backbone'})

    def test_05_ref_model_isolation_and_cross_version_anchor_kl(self):
        v4 = build_model_v3('v4')
        train_ppo_v3.load_init_actor_into_model(v4, RUN_G_PATH, torch.device('cpu'))
        ref = load_actor_bundle_v3(RUN_G_PATH, device='cpu')
        ref.eval()
        for p in ref.parameters():
            p.requires_grad_(False)
        self.assertIsNot(v4, ref)

        env = LadderBattleEnvV3(mode='meta_teams', obs_version='b99', extra_p0_obs_version='legacy', seed=606)
        (pub0_b99, _), (priv0, _), (m0, _) = env.reset(seed=606)
        pub0_leg = env.last_pub0_ref

        o_b99 = collate_public_obs_v3([pub0_b99])
        o_leg = collate_public_obs_v3([pub0_leg])
        mk = torch.tensor([m0], dtype=torch.bool)
        with torch.no_grad():
            _, _, _, _, r_probs = ref.act(o_leg, None, mk, ref.init_hidden(1), deterministic=True)
        o_seq = {k: v.unsqueeze(0) for k, v in o_b99.items()}
        lp, ent, val, feat, lp_all = train_ppo_v3._evaluate_sequences_with_logp_all(
            v4, o_seq, torch.tensor([[priv0]], dtype=torch.float32), mk.unsqueeze(0),
            torch.tensor([[int(np.nonzero(m0)[0][0])]], dtype=torch.long),
            torch.tensor([[False]], dtype=torch.bool), v4.init_hidden(1),
        )
        rp = r_probs.unsqueeze(0)
        valid_rp = (rp > 1e-8) & mk.unsqueeze(0)
        safe_rp = torch.where(valid_rp, rp, torch.ones_like(rp))
        safe_lp = torch.where(valid_rp, lp_all, torch.zeros_like(lp_all))
        anc_kl = torch.where(valid_rp, rp * (torch.log(safe_rp) - safe_lp), torch.zeros_like(rp)).sum(dim=-1).mean()
        self.assertTrue(bool(torch.isfinite(anc_kl)))
        self.assertFalse(hasattr(ref, '_last_mech_ctx'))

    def test_06_hetero_eval_and_export_search_load(self):
        v4 = build_model_v3('v4')
        train_ppo_v3.load_init_actor_into_model(v4, RUN_G_PATH, torch.device('cpu'))
        res = train_ppo_v3.evaluate_vs_v3_baseline(
            v4, U480_PATH, games=1, mode='meta_teams', max_turns=25,
            device='cpu', eval_base_seed=10000, obs_version='b99',
            opp_obs_version='legacy', swapped_sides=True, workers=1,
        )
        self.assertEqual(res['games'], 2)
        self.assertIn('score_rate', res)
        self.assertIn('active_switch_rate', res)
        self.assertIsNotNone(res['seat1_wr'])

        with tempfile.TemporaryDirectory() as td:
            out_p = Path(td) / 'actor_v4.pt'
            train_ppo_v3._export_actor_compat(v4, out_p, obs_version='b99')
            raw = torch.load(out_p, map_location='cpu', weights_only=False)
            self.assertEqual(raw['arch'], 'v4')
            self.assertEqual(raw['obs_version'], 'b99')
            self.assertEqual(raw['schema_hash'], B99_SCHEMA_HASH)
            self.assertEqual(raw['mechanism_vocab_hash'], MECHANISM_VOCAB_HASH)
            self.assertFalse(any(k.startswith('value_head.') for k in raw['actor_state_dict']))

            reloaded = load_actor_bundle_v3(out_p, device='cpu')
            env = LadderBattleEnvV3(mode='meta_teams', obs_version='b99', seed=707)
            env.reset(seed=707)
            legal = env.legal_commands(0)
            ag = SearchAgentV3(reloaded, device='cpu', depth=1, num_worlds=1, time_budget_ms=2000, obs_version='b99', seed=707)
            ag.reset()
            act = ag.select_action(env.game, 0, env.tracker, legal, deterministic=True)
            cmd = env._cmd_from_action(0, int(act))
            self.assertIn(cmd, legal)


if __name__ == '__main__':
    unittest.main()
