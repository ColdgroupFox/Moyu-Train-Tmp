"""Batch 111 单测：--freeze-trunk-and-opp 精确冻结划分、逐比特不变性、opp 头零漂移与 SearchAgentV3 兼容。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import torch

from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import build_model_v3, load_actor_bundle_v3
from ai_v3.search_v3 import SearchAgentV3
from ai_v3.train_distill_search_v3 import collate_episode_chunk, load_selfplay_trajectories
from ai_v3.train_ppo_v3 import (
    FREEZE_TRUNK_AND_OPP_TRAINABLE_PREFIXES,
    apply_freeze_trunk_and_opp,
    build_ppo_optimizer,
    parse_args,
    set_frozen_modules_eval,
    train,
)

U200_PATH = D2_DIR / 'checkpoints' / 'v4_b99_u200.pt'
SMOKE_DATA_DIR = D2_DIR / 'results' / 'fix_batch107b_smoke'


class TestBatch111FreezeTrunkAndOpp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not U200_PATH.is_file():
            raise unittest.SkipTest(f'缺少本地权重: {U200_PATH}')
        if not SMOKE_DATA_DIR.is_dir():
            raise unittest.SkipTest(f'缺少本地冒烟分片: {SMOKE_DATA_DIR}')

    def test_default_compat_and_exact_freeze_partition(self):
        self.assertFalse(parse_args([]).freeze_trunk_and_opp)

        model = build_model_v3('v4')
        info = apply_freeze_trunk_and_opp(model)
        self.assertEqual(info['trainable_tensors'], 42)
        self.assertEqual(info['frozen_tensors'], 108)

        # 精确白名单校验
        for name in info['trainable_names']:
            self.assertTrue(name.startswith(FREEZE_TRUNK_AND_OPP_TRAINABLE_PREFIXES), f'意外解冻: {name}')
        for must_freeze in (
            'pet_emb.', 'talent_emb.', 'skill_emb.', 'slot_to_token.',
            'team_transformer.', 'token_norm.', 'team_flat_proj.', 'fusion.', 'res_block.', 'gru.',
            'opp_switch_head.', 'opp_action_head.',
            'mech_adapter.resource_emb.', 'mech_adapter.unit_encoder.',
            'mech_adapter.relation_encoder.', 'mech_adapter.unit_out.', 'mech_adapter.relation_out.',
        ):
            hits = [n for n in info['frozen_names'] if n.startswith(must_freeze)]
            self.assertTrue(hits, f'未找到应冻结前缀: {must_freeze}')
            for n in hits:
                self.assertFalse(dict(model.named_parameters())[n].requires_grad)

        # 冻结子模块必须处于 eval()
        for mod_name in ('team_transformer', 'gru', 'opp_switch_head', 'opp_action_head'):
            self.assertFalse(getattr(model, mod_name).training, f'{mod_name} 应处于 eval()')

        # 单组与分组优化器均零冻结参数混入
        for cli in (
            [],
            ['--adapter-lr', '1e-4', '--critic-lr', '1e-4', '--heads-lr', '1e-4', '--gate-lr', '1.5e-4', '--backbone-lr', '3e-5'],
        ):
            opt, _ = build_ppo_optimizer(model, parse_args(cli))
            opt_params = [p for g in opt.param_groups for p in g['params']]
            self.assertEqual(len(opt_params), 42)
            for p in opt_params:
                self.assertTrue(p.requires_grad)
            group_names = {g.get('name') for g in opt.param_groups if 'name' in g}
            self.assertNotIn('backbone', group_names)

    def test_frozen_bitwise_invariance_zero_opp_drift_and_policy_updates(self):
        ds = load_selfplay_trajectories(SMOKE_DATA_DIR)
        ep0 = ds['train_episodes'][0]
        _, obs_t, _, _, _ = collate_episode_chunk([ep0], ds['obs_keys'], 0, 8, torch.device('cpu'))

        init_model = load_actor_bundle_v3(U200_PATH, device='cpu')
        init_model.eval()
        with torch.no_grad():
            ref_sw, ref_act = init_model.predict_opponent_probs(obs_t, h=None)

        frozen_ref = {
            n: p.detach().cpu().clone()
            for n, p in init_model.named_parameters()
            if not n.startswith(FREEZE_TRUNK_AND_OPP_TRAINABLE_PREFIXES)
        }
        trainable_ref = {
            n: p.detach().cpu().clone()
            for n, p in init_model.named_parameters()
            if n.startswith(FREEZE_TRUNK_AND_OPP_TRAINABLE_PREFIXES) and not n.startswith('value_head.')
        }

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / 'b111_smoke'
            args = parse_args([
                '--arch', 'v4',
                '--obs-version', 'b99',
                '--init-actor', str(U200_PATH),
                '--freeze-trunk-and-opp',
                '--opp-pred-coef', '0.1',
                '--selfplay-aux-dir', str(SMOKE_DATA_DIR),
                '--opp-aux-sw-coef', '0.3',
                '--opp-aux-act-coef', '0.15',
                '--adapter-lr', '1e-4',
                '--critic-lr', '1e-4',
                '--heads-lr', '1e-4',
                '--gate-lr', '1.5e-4',
                '--backbone-lr', '3e-5',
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

            rows = [json.loads(l) for l in (out_dir / 'metrics.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[-1]['ep_errs'], 0)
            self.assertEqual(rows[-1]['frozen_tensors_verified'], 108)
            self.assertIn('sp_val_opp_sw_nll', rows[-1])

            ck = torch.load(str(out_dir / 'latest.pt'), map_location='cpu', weights_only=False)
            after_model = build_model_v3('v4', **ck.get('config', {}))
            after_model.load_state_dict(ck['model'])

            # 1) 108 个冻结张量逐比特全等
            for n, ref_t in frozen_ref.items():
                cur_t = dict(after_model.named_parameters())[n].detach().cpu()
                self.assertTrue(torch.equal(cur_t, ref_t), f'冻结张量发生变化: {n}')

            # 2) opp_switch_head / opp_action_head 输出误差严格 == 0.0（eval 与 train+set_frozen_modules_eval 均校验）
            after_model.eval()
            with torch.no_grad():
                cur_sw, cur_act = after_model.predict_opponent_probs(obs_t, h=None)
            self.assertEqual(float((cur_sw - ref_sw).abs().max().item()), 0.0)
            self.assertEqual(float((cur_act - ref_act).abs().max().item()), 0.0)

            after_model.train()
            apply_freeze_trunk_and_opp(after_model)
            set_frozen_modules_eval(after_model)
            with torch.no_grad():
                cur_sw_tr, cur_act_tr = after_model.predict_opponent_probs(obs_t, h=None)
            self.assertEqual(float((cur_sw_tr - ref_sw).abs().max().item()), 0.0)
            self.assertEqual(float((cur_act_tr - ref_act).abs().max().item()), 0.0)

            # 3) 策略头与 value_head 确实发生了非零更新且全部有限
            changed_policy = []
            for n, ref_t in trainable_ref.items():
                cur_t = dict(after_model.named_parameters())[n].detach().cpu()
                self.assertTrue(bool(torch.isfinite(cur_t).all().item()), f'非有限值: {n}')
                if not torch.equal(cur_t, ref_t):
                    changed_policy.append(n)
            self.assertTrue(any(n.startswith('gate_head.') for n in changed_policy), 'gate_head 未发生更新')
            self.assertTrue(any(n.startswith('skill_scorer.') for n in changed_policy), 'skill_scorer 未发生更新')
            self.assertTrue(any(n.startswith('switch_scorer.') for n in changed_policy), 'switch_scorer 未发生更新')

            # 4) actor_latest.pt 加载进 SearchAgentV3 (B98 默认) 推演 1 步无报错 sim_errs == 0
            raw_m = load_actor_bundle_v3(out_dir / 'actor_latest.pt', device='cpu')
            agent = SearchAgentV3(
                raw_m,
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
            env = LadderBattleEnvV3(mode='meta_teams', max_turns=20, use_pbrs=False, obs_version='b99', seed=653001)
            (pub0, _), _, (m0, _) = env.reset(seed=653001)
            agent.reset()
            a0 = int(agent.select_action(env.game, 0, env.tracker, env.legal_commands(0)))
            self.assertTrue(bool(m0[a0]))
            self.assertEqual(int((agent.last_search_info or {}).get('sim_errs', 0)), 0)

    def test_critic_warmup_transition_keeps_trunk_frozen(self):
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / 'b111_warmup'
            args = parse_args([
                '--arch', 'v4',
                '--obs-version', 'b99',
                '--init-actor', str(U200_PATH),
                '--freeze-trunk-and-opp',
                '--critic-warmup-updates', '1',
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
            rows = [json.loads(l) for l in (out_dir / 'metrics.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
            self.assertEqual(rows[0]['phase'], 'critic_warmup')
            self.assertEqual(rows[1]['phase'], 'ppo')
            self.assertEqual(rows[-1]['frozen_tensors_verified'], 108)


if __name__ == '__main__':
    unittest.main()
