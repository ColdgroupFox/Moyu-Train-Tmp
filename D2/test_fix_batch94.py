"""Batch 94 专项单元测试：纯公开价值头零泄露、禁止调用特权路径、H 零漂移、严格配对与重载绑定。"""
import copy
from dataclasses import replace
import json
from pathlib import Path
import random
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np
import torch

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

from ai_v2.team_pool import TeamPool
from ai_v3 import (
    PUBLIC_VALUE_LEAF_SCALE,
    LadderBattleEnvV3,
    PublicValueHeadV3,
    SearchAgentV3,
    UniversalBattleACV32,
    collate_public_obs_v3,
    compute_actor_state_sha256,
    compute_paired_seed_comparison,
    compute_single_tier_vs_half_ci,
    extract_public_obs_v3,
    load_actor_bundle_v3,
    load_public_value_head,
    save_public_value_head,
)
from ai_v3.train_public_value_v3 import (
    _label_for_viewer,
    build_batch94_seed_plan,
    compute_view_step_weights,
)


class _BoomModule(torch.nn.Module):
    def forward(self, *args, **kwargs):
        raise RuntimeError('严禁调用旧特权 Critic！')


class _ConstHead(torch.nn.Module):
    def __init__(self, in_dim: int, logit: float):
        super().__init__()
        self.in_dim = in_dim
        self.logit = float(logit)
        self.dummy = torch.nn.Parameter(torch.zeros(1))

    def forward(self, feat: torch.Tensor) -> torch.Tensor:
        return torch.full((feat.shape[0],), self.logit, dtype=feat.dtype, device=feat.device)


class Batch94Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pool = TeamPool()

    def test_zero_leakage_blocks_privileged_and_critic_and_positive_control(self):
        model = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        model.has_trained_value = False
        model.eval()
        head = PublicValueHeadV3(in_dim=64, hidden_dim=32)
        head.eval()

        def _boom(*args, **kwargs):
            raise RuntimeError('严禁调用旧特权特征提取或旧 Critic！')

        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=600000)
        env.reset(seed=600000)
        g1 = copy.deepcopy(env.game)
        tr1 = copy.deepcopy(env.tracker)
        g2 = copy.deepcopy(env.game)
        tr2 = copy.deepcopy(env.tracker)
        # 扰动敌方隐藏五维、努力、亲密度与真实 RNG
        opp_mut = tuple(
            replace(p, attack=999, defense=1, magic=999, resist=1, speed=999, ev=(252, 252, 0, 0, 0, 0), intimacy=100)
            for p in g2.spec[1]
        )
        g2.spec = (g2.spec[0], opp_mut)
        g2.rng = random.Random(999999)

        old_vh = model.value_head
        model.value_head = _BoomModule()
        try:
            with mock.patch('ai_v3.search_v3.extract_privileged_obs_v2', side_effect=_boom):
                ag1 = SearchAgentV3(
                    model, device='cpu', depth=1, num_worlds=2, time_budget_ms=5000.0,
                    value_nn_weight=0.0, public_value_weight=0.30, public_value_head=head, seed=777,
                )
                ag1.reset()
                a1 = ag1.select_action(g1, 0, tr1, env.legal_commands(0), deterministic=True)
                si1 = ag1.last_search_info

                ag2 = SearchAgentV3(
                    model, device='cpu', depth=1, num_worlds=2, time_budget_ms=5000.0,
                    value_nn_weight=0.0, public_value_weight=0.30, public_value_head=head, seed=777,
                )
                ag2.reset()
                a2 = ag2.select_action(g2, 0, tr2, env.legal_commands(0), deterministic=True)
                si2 = ag2.last_search_info
        finally:
            model.value_head = old_vh

        self.assertEqual(a1, a2)
        self.assertEqual(si1['value_source'], 'pub_v+tac')
        self.assertEqual(si1['public_value_fused_calls'], 1)
        self.assertGreater(si1['public_value_nonterm_leaves'], 0)
        np.testing.assert_allclose(si1['payoff_matrix'], si2['payoff_matrix'], atol=1e-6)

        # 阳性对照：修改可见 HP 与 PP，公开观测必须改变
        g3 = copy.deepcopy(env.game)
        g3.battle.teams[1].front.hp = max(1, g3.battle.teams[1].front.hp // 2)
        g3.pp[0][g3.battle.teams[0].active][0] = 0
        p1 = extract_public_obs_v3(g1, 0, tr1)
        p3 = extract_public_obs_v3(g3, 0, tr1)
        self.assertFalse(np.allclose(p1['opp_slot_feats'], p3['opp_slot_feats']))
        self.assertFalse(np.allclose(p1['own_slot_feats'], p3['own_slot_feats']))

    def test_h_zero_matches_pre_change_reference_snapshot(self):
        ref_p = D2_DIR / 'results' / 'fix_batch94' / 'run_20261223' / 'pre_change_h_ref.json'
        run_g_p = D2_DIR / 'results' / 'fix_batch93' / 'weights' / 'run_g.pt'
        if not ref_p.is_file() or not run_g_p.is_file():
            self.skipTest('pre_change_h_ref.json or run_g.pt not present')
        refs = json.loads(ref_p.read_text(encoding='utf-8'))
        model = load_actor_bundle_v3(str(run_g_p), device='cpu')
        for r in refs:
            sd = int(r['seed'])
            env = LadderBattleEnvV3(mode='meta_teams', max_turns=100, use_pbrs=False, seed=sd)
            env.reset(seed=sd)
            ag = SearchAgentV3(
                model, device='cpu', depth=1, num_worlds=3,
                top_k_me=5, top_k_opp_moves=3, top_k_opp_switches=2,
                solver='regret', time_budget_ms=10000.0,
                value_nn_weight=0.0, public_value_weight=0.0,
                cover_moves=False, development='off', seed=sd + 777,
            )
            ag.reset()
            a0 = ag.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
            si = ag.last_search_info
            self.assertEqual(int(a0), r['action_id'])
            self.assertEqual(si['cmd'], r['cmd'])
            self.assertEqual(si['me_action_ids'], r['me_action_ids'])
            self.assertEqual(si['opp_action_ids'], r['opp_action_ids'])
            self.assertEqual(si['value_source'], 'tac')
            self.assertEqual(si['public_value_fused_calls'], 0)
            # Batch 98 修复 search_v3._boost_threat 的 '物攻' -> '攻击' 真 Bug；
            # 无物攻正强化分支（非 600000）仍应与历史冻结快照逐格一致；600000 仅验证在旧错键下逐格一致。
            if sd != 600000:
                np.testing.assert_allclose(si['payoff_matrix'], r['payoff_matrix'], atol=1e-6)
                np.testing.assert_allclose(si['search_policy_probs'], r['search_policy_probs'], atol=1e-6)
            else:
                from ai_v3 import search_v3 as _s3
                orig_bt = _s3._boost_threat
                def _legacy_bt(stages, hp_ratio):
                    if hp_ratio <= 0.0:
                        return 0.0
                    atk_s = max(0, int(stages.get('物攻', 0) or 0))
                    mag_s = max(0, int(stages.get('魔攻', 0) or 0))
                    spd_s = max(0, int(stages.get('速度', 0) or 0))
                    top_off = max(atk_s, mag_s)
                    off_threat = min(0.36, 0.015 * top_off + 0.015 * max(0, top_off - 1) ** 2)
                    return (off_threat + 0.010 * spd_s) * (0.45 + 0.55 * hp_ratio)
                env2 = LadderBattleEnvV3(mode='meta_teams', max_turns=100, use_pbrs=False, seed=sd)
                env2.reset(seed=sd)
                ag2 = SearchAgentV3(
                    model, device='cpu', depth=1, num_worlds=3,
                    top_k_me=5, top_k_opp_moves=3, top_k_opp_switches=2,
                    solver='regret', time_budget_ms=10000.0,
                    value_nn_weight=0.0, public_value_weight=0.0,
                    cover_moves=False, development='off', seed=sd + 777,
                )
                ag2.reset()
                with mock.patch.object(_s3, '_boost_threat', side_effect=_legacy_bt):
                    ag2.select_action(env2.game, 0, env2.tracker, env2.legal_commands(0), deterministic=True)
                si2 = ag2.last_search_info
                np.testing.assert_allclose(si2['payoff_matrix'], r['payoff_matrix'], atol=1e-6)
                np.testing.assert_allclose(si2['search_policy_probs'], r['search_policy_probs'], atol=1e-6)

    def test_fusion_formula_terminal_skip_validation_and_reload_binding(self):
        model = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        model.eval()
        head = _ConstHead(64, logit=2.0)  # p ~= 0.8808, V_leaf ~= +0.7007
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=42)
        env.reset(seed=42)

        # 验证非法组合拒绝
        with self.assertRaises(ValueError):
            SearchAgentV3(model, value_nn_weight=0.0, public_value_weight=0.30, public_value_head=None)
        with self.assertRaises(ValueError):
            SearchAgentV3(model, value_nn_weight=0.20, public_value_weight=0.30, public_value_head=head)
        with self.assertRaises(ValueError):
            SearchAgentV3(model, public_value_weight=1.5, public_value_head=head)

        # 验证精确融合公式 S = (1-w)*T + w*V_leaf，且终局跳过网络
        g_live = copy.deepcopy(env.game)
        g_term = copy.deepcopy(env.game)
        g_term.outcome = 0
        expected_v = PUBLIC_VALUE_LEAF_SCALE * (2.0 * float(torch.sigmoid(torch.tensor(2.0)).item()) - 1.0)

        ag = SearchAgentV3(model, device='cpu', public_value_weight=0.30, public_value_head=head)
        ag.reset()
        root_h = model.init_hidden(1)
        scores, src, meta = ag._score_leaves_batch(
            [g_live, g_term, None], [env.tracker, env.tracker, None], 0, root_h,
            use_nn_value=False, use_public_value=True,
        )
        self.assertEqual(src, 'pub_v+tac')
        self.assertEqual(meta['fused_calls'], 1)
        self.assertEqual(meta['nonterm_leaves'], 1)
        self.assertEqual(meta['terminal_leaves'], 1)
        self.assertAlmostEqual(float(scores[0]), 0.70 * float(meta['tac_arr'][0]) + 0.30 * expected_v, places=6)
        self.assertAlmostEqual(float(scores[1]), float(meta['tac_arr'][1]), places=6)
        self.assertTrue(np.isnan(scores[2]))

        # 验证保存/重载绑定与错哈希拒绝
        tmp = Path(tempfile.mkdtemp(prefix='roco_b94_head_'))
        try:
            real_head = PublicValueHeadV3(in_dim=64, hidden_dim=32)
            hp = tmp / 'pv.pt'
            save_public_value_head(hp, real_head, meta={
                'actor_arch': model.arch,
                'actor_state_sha256': compute_actor_state_sha256(model),
            })
            reloaded, _ = load_public_value_head(hp, expected_actor=model, device='cpu')
            x = torch.randn(4, 64)
            with torch.no_grad():
                torch.testing.assert_close(real_head(x), reloaded(x), atol=1e-6, rtol=0.0)

            # 另一模型参数哈希必须拒绝
            other_m = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
            with self.assertRaises(ValueError):
                load_public_value_head(hp, expected_actor=other_m, device='cpu')
            with self.assertRaises(FileNotFoundError):
                load_public_value_head(tmp / 'missing.pt', expected_actor=model, device='cpu')
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_seed_plan_disjoint_labels_weights_and_gru_seq_vs_step(self):
        plan = build_batch94_seed_plan()
        self.assertTrue(plan['counts']['zero_overlap_verified'])
        self.assertEqual(plan['counts']['total_value_games'], 480)
        self.assertEqual(_label_for_viewer(0, 0), 1.0)
        self.assertEqual(_label_for_viewer(0, 1), 0.0)
        self.assertEqual(_label_for_viewer(-1, 0), 0.5)
        self.assertEqual(_label_for_viewer(-1, 1), 0.5)
        w = compute_view_step_weights(7, view_weight=0.5)
        self.assertAlmostEqual(float(w.sum()), 0.5, places=6)

        # 验证离线整局序列 GRU 与在线逐步推进一致
        model = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        model.eval()
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=31)
        pubs, _, _ = env.reset(seed=31)
        step_feats = []
        pub_seq = []
        h = model.init_hidden(1)
        for _ in range(4):
            pub_seq.append(pubs[0])
            obs_1 = collate_public_obs_v3([pubs[0]])
            with torch.no_grad():
                _, h, f_t, _ = model.evaluate_leaves_batch(obs_1, None, h)
            step_feats.append(f_t[0])
            l0, l1 = env.legal_commands(0), env.legal_commands(1)
            acts = ('m0', 'm1', 'm2', 'm3', 's0', 's1', 's2', 's3', 's4', 's5', 'wait')
            pubs, _, _, _, done, _ = env.step(acts.index(l0[0]), acts.index(l1[0]))
            if done:
                break
        obs_all = collate_public_obs_v3(pub_seq)
        with torch.no_grad():
            emb_all, _ = model.encode_public_with_tokens(obs_all)
            seq_feats = model._run_gru_by_episodes(emb_all, torch.zeros(len(pub_seq), dtype=torch.long))
        torch.testing.assert_close(torch.stack(step_feats, dim=0), seq_feats, atol=1e-5, rtol=1e-5)

    def test_no_state_pollution_and_strict_paired_alignment(self):
        model = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        model.eval()
        head = PublicValueHeadV3(in_dim=64, hidden_dim=32)
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=55)
        env.reset(seed=55)
        hp_before = [m.hp for m in env.game.battle.teams[0].members] + [m.hp for m in env.game.battle.teams[1].members]
        rng_before = env.game.rng.getstate()
        tr_hist_len = len(env.tracker.history[0])

        ag = SearchAgentV3(model, public_value_weight=0.50, public_value_head=head, time_budget_ms=5000.0, seed=123)
        ag.reset()
        ag.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
        hp_after = [m.hp for m in env.game.battle.teams[0].members] + [m.hp for m in env.game.battle.teams[1].members]
        self.assertEqual(hp_before, hp_after)
        self.assertEqual(rng_before, env.game.rng.getstate())
        self.assertEqual(tr_hist_len, len(env.tracker.history[0]))

        # 严格配对检查
        good_a = [
            {'seed': 10, 'subject_side': 0, 'result': 1, 'team0_names': ['A'], 'team1_names': ['B'], 'opp_checkpoint_sha256': 'x'},
            {'seed': 10, 'subject_side': 1, 'result': -1, 'team0_names': ['A'], 'team1_names': ['B'], 'opp_checkpoint_sha256': 'x'},
        ]
        good_b = [
            {'seed': 10, 'subject_side': 0, 'result': 1, 'team0_names': ['A'], 'team1_names': ['B'], 'opp_checkpoint_sha256': 'x'},
            {'seed': 10, 'subject_side': 1, 'result': 1, 'team0_names': ['A'], 'team1_names': ['B'], 'opp_checkpoint_sha256': 'x'},
        ]
        res = compute_paired_seed_comparison(good_a, good_b, strict_alignment=True, n_boot=100)
        self.assertAlmostEqual(res['paired_diff_b_minus_a'], 0.5, places=5)
        self.assertAlmostEqual(compute_single_tier_vs_half_ci(good_b, n_boot=100)['score_rate'], 1.0, places=5)

        # 重复席位 / 缺席位 / 错阵容 / 错模型 均须抛 ValueError
        dup_seat = [good_a[0], dict(good_a[0])]
        with self.assertRaises(ValueError):
            compute_paired_seed_comparison(dup_seat, good_b, strict_alignment=True)
        miss_seat = [good_a[0]]
        with self.assertRaises(ValueError):
            compute_paired_seed_comparison(miss_seat, good_b, strict_alignment=True)
        bad_team = [dict(good_b[0], team0_names=['C']), good_b[1]]
        with self.assertRaises(ValueError):
            compute_paired_seed_comparison(good_a, bad_team, strict_alignment=True)
        bad_opp = [dict(good_b[0], opp_checkpoint_sha256='y'), good_b[1]]
        with self.assertRaises(ValueError):
            compute_paired_seed_comparison(good_a, bad_opp, strict_alignment=True)


if __name__ == '__main__':
    unittest.main()
