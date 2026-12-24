"""Batch 103a 专项单测：V4 b99 公开价值头 + routes 共存、跨版本防错挂、零泄漏扰动、16 局面镜像对称与端到端冒烟。"""
from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path
import random
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

import numpy as np
import torch

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

from ai_v3 import eval_search_v3 as es3
from ai_v3 import search_v3 as s3
from ai_v3 import tactics95 as t95
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import UniversalBattleACV4
from ai_v3.public_value_v3 import (
    PUBLIC_OBS_VERSION_BY_OBS,
    PublicValueHeadV3,
    compute_actor_state_sha256,
    load_public_value_head,
    public_obs_version_for,
    save_public_value_head,
)
from ai_v3.train_public_value_v3 import (
    build_v4_seed_plan,
    collect_public_value_dataset_generic,
    train_public_value_head_generic,
)


class _BoomModule(torch.nn.Module):
    def forward(self, *args, **kwargs):
        raise RuntimeError('严禁调用特权 Critic value_head！')


def _build_small_v4(seed: int = 103):
    torch.manual_seed(seed)
    m = UniversalBattleACV4(
        d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64, mech_width=32,
    )
    m.has_trained_value = False
    m.eval()
    h = PublicValueHeadV3(in_dim=64, hidden_dim=32, obs_version='b99')
    h.eval()
    return m, h


class TestBatch103(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(1)
        cls.pool, cls.teams = t95.pool_and_teams()
        cls.model, cls.pv_b99 = _build_small_v4(103)

    def _new_env(self, idx: int, side: int = 0, seed: int | None = None) -> LadderBattleEnvV3:
        sd = (951001 + 37 * idx) if seed is None else seed
        a, b = self.teams[idx], self.teams[18 + idx]
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, use_pbrs=False, max_turns=100, seed=sd, obs_version='b99')
        env.reset(seed=sd, team0=(b if side else a), team1=(a if side else b))
        return env

    def test_v4_b99_routes_coexist_and_default_zero_regression(self):
        """V4 b99 + pv_head + routes 在 'all' 与 'mid' 下均正常融合；w=0.0 逐位一致。"""
        env = self._new_env(0, side=0)
        for pvw in ('all', 'mid'):
            ag = s3.SearchAgentV3(
                self.model, device='cpu', depth=1, num_worlds=3,
                top_k_me=5, top_k_opp_moves=3, top_k_opp_switches=2,
                solver='regret', time_budget_ms=5000.0,
                public_value_weight=0.15, public_value_head=self.pv_b99,
                public_value_worlds=pvw,
                cover_moves=True, development='routes', obs_version='b99',
                seed=951001 + 777,
            )
            ag.reset()
            d = t95.decide(env, 0, ag)
            self.assertEqual(d['public_value_fused_calls'], 1)
            self.assertEqual(d['public_value_worlds'], pvw)
            self.assertIn('pub_v+tac', d['value_source'])
            self.assertGreater(d['public_value_nonterm_leaves'], 0)

        # public_value_weight=0.0 时与默认全关 B98 bit-for-bit 一致
        ag0 = s3.SearchAgentV3(
            self.model, device='cpu', depth=1, num_worlds=3,
            cover_moves=True, development='routes', obs_version='b99',
            public_value_weight=0.0, seed=951001 + 777,
        )
        ag1 = s3.SearchAgentV3(
            self.model, device='cpu', depth=1, num_worlds=3,
            cover_moves=True, development='routes', obs_version='b99',
            seed=951001 + 777,
        )
        ag0.reset()
        ag1.reset()
        d0 = t95.decide(env, 0, ag0)
        d1 = t95.decide(env, 0, ag1)
        self.assertEqual(d0['cmd'], d1['cmd'])
        self.assertEqual(d0['payoff_matrix'], d1['payoff_matrix'])
        self.assertEqual(d0['me_evs'], d1['me_evs'])
        self.assertEqual(d0['public_value_fused_calls'], 0)

        # 仍禁止特权 value_nn_weight 与 development='routes' 共存
        with self.assertRaises(ValueError):
            s3.SearchAgentV3(
                self.model, device='cpu', depth=1, value_nn_weight=0.2,
                development='routes', obs_version='legacy',
            )

        # 验证 CLI 对称参数
        args_def = es3.parse_args([])
        self.assertEqual(args_def.public_value_worlds, 'all')
        self.assertEqual(args_def.opp_public_value_worlds, 'all')
        args_mid = es3.parse_args(['--public-value-worlds', 'mid', '--opp-public-value-worlds', 'mid'])
        self.assertEqual(args_mid.public_value_worlds, 'mid')
        self.assertEqual(args_mid.opp_public_value_worlds, 'mid')

    def test_cross_version_mismatch_rejected(self):
        """legacy 头挂 b99 搜索或 b99 头挂 legacy 搜索，及 load_public_value_head 错版本均必抛 ValueError。"""
        pv_legacy = PublicValueHeadV3(in_dim=64, hidden_dim=32, obs_version='legacy')
        with self.assertRaises(ValueError):
            s3.SearchAgentV3(
                self.model, device='cpu', public_value_weight=0.15,
                public_value_head=pv_legacy, obs_version='b99', development='routes',
            )
        with self.assertRaises(ValueError):
            s3.SearchAgentV3(
                self.model, device='cpu', public_value_weight=0.15,
                public_value_head=self.pv_b99, obs_version='legacy', development='routes',
            )
        tmp = Path(tempfile.mkdtemp(prefix='roco_b103_ver_'))
        try:
            hp = tmp / 'pv_b99.pt'
            save_public_value_head(hp, self.pv_b99, meta={
                'actor_arch': self.model.arch,
                'actor_state_sha256': compute_actor_state_sha256(self.model),
                'obs_version': 'b99',
            })
            reloaded, meta = load_public_value_head(
                hp, expected_actor=self.model, expected_obs_version=public_obs_version_for('b99'),
            )
            self.assertEqual(reloaded.obs_version, 'b99')
            self.assertEqual(reloaded.public_obs_version, PUBLIC_OBS_VERSION_BY_OBS['b99'])
            self.assertEqual(meta['obs_version'], 'b99')
            with self.assertRaises(ValueError):
                load_public_value_head(hp, expected_actor=self.model, expected_obs_version=public_obs_version_for('legacy'))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_zero_leak_perturbation_all_and_mid(self):
        """V4 b99 + routes + pv_head ('all'/'mid') 扰动敌方隐藏五维与 RNG 100% 不变且零调用特权路径。"""
        def _boom(*args, **kwargs):
            raise RuntimeError('严禁调用 extract_privileged_obs_v2！')

        env1 = self._new_env(1, side=0, seed=961001)
        env2 = self._new_env(1, side=0, seed=961001)
        g1, tr1 = copy.deepcopy(env1.game), copy.deepcopy(env1.tracker)
        g2, tr2 = copy.deepcopy(env2.game), copy.deepcopy(env2.tracker)
        g2.spec = (
            g2.spec[0],
            tuple(replace(p, attack=999, defense=1, magic=999, resist=1, speed=999, intimacy=100) for p in g2.spec[1]),
        )
        g2.rng = random.Random(88888888)

        old_vh = self.model.value_head
        self.model.value_head = _BoomModule()
        try:
            with mock.patch('ai_v3.search_v3.extract_privileged_obs_v2', side_effect=_boom):
                for pvw in ('all', 'mid'):
                    ag1 = s3.SearchAgentV3(
                        self.model, device='cpu', depth=1, num_worlds=3,
                        public_value_weight=0.15, public_value_head=self.pv_b99,
                        public_value_worlds=pvw, cover_moves=True,
                        development='routes', obs_version='b99', time_budget_ms=5000.0, seed=777,
                    )
                    ag2 = s3.SearchAgentV3(
                        self.model, device='cpu', depth=1, num_worlds=3,
                        public_value_weight=0.15, public_value_head=self.pv_b99,
                        public_value_worlds=pvw, cover_moves=True,
                        development='routes', obs_version='b99', time_budget_ms=5000.0, seed=777,
                    )
                    ag1.reset()
                    ag2.reset()
                    a1 = ag1.select_action(g1, 0, tr1, env1.legal_commands(0), deterministic=True)
                    a2 = ag2.select_action(g2, 0, tr2, env2.legal_commands(0), deterministic=True)
                    self.assertEqual(a1, a2)
                    self.assertEqual(ag1.last_search_info['payoff_matrix'], ag2.last_search_info['payoff_matrix'])
        finally:
            self.model.value_head = old_vh

    def test_mirror_symmetry_16_all_and_mid(self):
        """16 个固定局面 S0/S1 镜像对称：'all' 与 'mid' 均 exact 16/16 且 max_gap == 0.0。"""
        for pvw in ('all', 'mid'):
            for idx in range(16):
                seed = 951001 + 37 * idx
                ref = None
                for side in (0, 1):
                    env = self._new_env(idx, side=side, seed=seed)
                    ag = s3.SearchAgentV3(
                        self.model, device='cpu', depth=1, num_worlds=3,
                        top_k_me=5, top_k_opp_moves=3, top_k_opp_switches=2,
                        solver='regret', time_budget_ms=5000.0,
                        public_value_weight=0.15, public_value_head=self.pv_b99,
                        public_value_worlds=pvw, cover_moves=True,
                        development='routes', obs_version='b99',
                        seed=seed + 777 - side * 131,
                    )
                    ag.reset()
                    info = t95.decide(env, side, ag)
                    if side == 0:
                        ref = info
                        continue
                    self.assertEqual(ref['me_cmds'], info['me_cmds'], f'pvw={pvw} idx={idx}')
                    self.assertEqual(ref['opp_cmds'], info['opp_cmds'], f'pvw={pvw} idx={idx}')
                    gap = float(np.max(np.abs(np.array(ref['payoff_matrix']) - np.array(info['payoff_matrix']))))
                    self.assertEqual(gap, 0.0, f'pvw={pvw} idx={idx} gap={gap}')
                    self.assertEqual(ref['cmd'], info['cmd'], f'pvw={pvw} idx={idx}')

    def test_end_to_end_smoke_train_and_mid_speedup(self):
        """端到端 CPU 冒烟：2 局采集 -> λ=1.0 与 λ=0.6 训 2ep -> 保存重载 -> 挂入 SearchAgentV3 + 实测 mid 加速。"""
        tmp = Path(tempfile.mkdtemp(prefix='roco_b103_smoke_'))
        try:
            cfg = {'d_model': 64, 'dim_feedforward': 128, 'num_layers': 2, 'hidden_dim': 64, 'mech_width': 32}
            actor_p = tmp / 'actor_v4.pt'
            critic_p = tmp / 'latest_critic.pt'
            sd_full = {k: v.detach().cpu() for k, v in self.model.state_dict().items()}
            sd_actor = {k: v for k, v in sd_full.items() if not k.startswith('value_head.')}
            torch.save({'arch': 'v4', 'obs_version': 'b99', 'config': cfg, 'actor_state_dict': sd_actor}, str(actor_p))
            torch.save({'arch': 'v4', 'obs_version': 'b99', 'config': cfg, 'model': sd_full}, str(critic_p))

            plan = build_v4_seed_plan(raw_seed_groups=1, search_seed_groups=0, base_seed=910000, split_seed=42)
            self.assertTrue(plan['counts']['zero_overlap_verified'])
            manifest = collect_public_value_dataset_generic(
                run_dir=tmp / 'run_l1', actor_path=actor_p, opp_path=actor_p,
                critic_path=critic_p, obs_version='b99', opp_obs_version='b99',
                seed_plan=plan, max_turns=12, workers=1,
            )
            self.assertEqual(manifest['total_games'], 2)
            self.assertEqual(manifest['sim_errs'], 0)
            shutil.copytree(tmp / 'run_l1' / 'value_data', tmp / 'run_l06' / 'value_data')

            off1 = train_public_value_head_generic(
                run_dir=tmp / 'run_l1', actor_path=actor_p, obs_version='b99',
                outcome_mix_lambda=1.0, max_epochs=2, batch_size=32, hidden_dim=32,
            )
            off06 = train_public_value_head_generic(
                run_dir=tmp / 'run_l06', actor_path=actor_p, obs_version='b99',
                outcome_mix_lambda=0.6, max_epochs=2, batch_size=32, hidden_dim=32,
            )
            self.assertLessEqual(off1['reload_max_abs_diff'], 1e-6)
            self.assertLessEqual(off06['reload_max_abs_diff'], 1e-6)
            self.assertEqual(off06['public_obs_version'], PUBLIC_OBS_VERSION_BY_OBS['b99'])

            from ai_v3.model_v3 import load_actor_bundle_v3
            reloaded_actor = load_actor_bundle_v3(actor_p, device='cpu')
            reloaded_head, _ = load_public_value_head(
                tmp / 'run_l06' / 'public_value_head.pt',
                expected_actor=reloaded_actor, expected_actor_path=actor_p,
                expected_obs_version=public_obs_version_for('b99'),
            )
            env = self._new_env(0, side=0)
            # 实测 'all' vs 'mid' 单回合耗时
            times = {}
            for pvw in ('all', 'mid'):
                ag = s3.SearchAgentV3(
                    reloaded_actor, device='cpu', depth=1, num_worlds=3,
                    public_value_weight=0.15, public_value_head=reloaded_head,
                    public_value_worlds=pvw, cover_moves=True,
                    development='routes', obs_version='b99', time_budget_ms=5000.0, seed=777,
                )
                ag.reset()
                t0 = time.perf_counter()
                d = t95.decide(env, 0, ag)
                times[pvw] = (time.perf_counter() - t0) * 1000.0
                self.assertEqual(d['public_value_fused_calls'], 1)
            print(f"\n[Batch103 Speed] all={times['all']:.1f}ms, mid={times['mid']:.1f}ms, saved={times['all']-times['mid']:.1f}ms ({times['all']/max(1e-6,times['mid']):.2f}x)")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
