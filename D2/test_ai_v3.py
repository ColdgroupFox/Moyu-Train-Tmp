"""Batch 88 (Roco AI V3.1) 全量单元测试：明牌 6v6、零泄露、鏖斗保护、面板反推、PBRS、历史与端到端冒烟。"""
import copy
import json
import math
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import torch

from ai_v2.team_pool import TeamPool, get_catalog
from ai_v3 import (
    ACTION_DIM,
    ACTIVE_SKILL_FEAT_DIM_V3,
    GLOBAL_FEAT_DIM_V3,
    HISTORY_LEN,
    HISTORY_STEP_DIM,
    MATCHUP_FEAT_DIM,
    PANEL_INFER_PER_SLOT_DIM,
    SKILL_SEMANTIC_DIM,
    SLOT_FEAT_DIM_V3,
    EventTrackerV3,
    LadderBattleEnvV3,
    PanelInferV3,
    SearchAgentV3,
    SwitchPressBot,
    UniversalBattleACV3,
    UniversalBattleACV32,
    build_belief_state,
    build_calibrated_distill_targets,
    build_distill_record,
    build_model_v3,
    collate_public_obs_v3,
    compute_distill_sample_weight,
    compute_masked_hierarchical_distill_loss,
    compute_potential,
    compute_scene_weight,
    detect_scene_tags,
    evaluate_state_v3,
    extract_public_obs_v3,
    generate_distill_smoke,
    get_skill_semantic,
    load_actor_bundle_v3,
    load_distill_shard,
    read_realtime_mechanisms,
    save_distill_shard,
    solve_simultaneous_game,
    validate_distill_record,
)
from ai_v3 import play_cli_v3, train_ppo_v3
from ai_v3.obs_v3 import SLOT_SKILLS_START_V3


class AiV3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = get_catalog()
        cls.pool = TeamPool(catalog=cls.catalog)

    def test_skill_meta_cache_and_semantics(self):
        vec = get_skill_semantic(3810)  # 塞勒姆 瑶阶惊鸿
        self.assertEqual(len(vec), SKILL_SEMANTIC_DIM)
        self.assertTrue(all(math.isfinite(x) for x in vec))
        self.assertEqual(vec[2], 1.0)  # 变化技

    def test_open_6v6_all_pets_and_24_skills_visible(self):
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=42)
        (pub0, pub1), _, _ = env.reset(seed=42)
        for obs in (pub0, pub1):
            self.assertEqual(len(obs['global_feats']), GLOBAL_FEAT_DIM_V3)
            self.assertEqual(len(obs['turn_history']), HISTORY_LEN)
            self.assertEqual(len(obs['turn_history'][0]), HISTORY_STEP_DIM)
            self.assertEqual(len(obs['active_skill_feats']), 4)
            self.assertEqual(len(obs['active_skill_feats'][0]), ACTIVE_SKILL_FEAT_DIM_V3)
            self.assertEqual(len(obs['opp_panel_infer']), 6)
            self.assertEqual(len(obs['opp_panel_infer'][0]), PANEL_INFER_PER_SLOT_DIM)
            for prefix in ('own', 'opp'):
                self.assertEqual(sum(1 for pid in obs[f'{prefix}_pet_ids'] if pid > 0), 6)
                self.assertEqual(sum(1 for row in obs[f'{prefix}_skill_ids'] for sid in row if sid > 0), 24)
                for sf in obs[f'{prefix}_slot_feats']:
                    self.assertEqual(len(sf), SLOT_FEAT_DIM_V3)
                    self.assertTrue(all(math.isfinite(x) for x in sf))

    def test_enemy_non_hp_stats_strict_zero_leakage(self):
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=7)
        base_team = self.pool.templates[0]['members']
        (pub_before, _), _, _ = env.reset(seed=7, team0=base_team, team1=base_team)
        g = env.game
        # 敌方 slot 0..5 的非 HP 五维在 obs_v3['opp_slot_feats'] 中恒为 0
        for s in range(6):
            self.assertEqual(pub_before['opp_slot_feats'][s][6:11], [0.0, 0.0, 0.0, 0.0, 0.0])

        # 篡改敌方全部 6 宠真实攻击/防御/魔攻/魔防/速度（不动 HP/PP），观测必须逐字节一致
        snap_before = json.dumps(pub_before, sort_keys=True)
        from dataclasses import replace
        g.spec = (
            g.spec[0],
            tuple(
                replace(spec, attack=999, defense=999, magic=999, resist=999, speed=999)
                for spec in g.spec[1]
            ),
        )
        pub_after = extract_public_obs_v3(g, 0, env.tracker)
        self.assertEqual(snap_before, json.dumps(pub_after, sort_keys=True))

    def test_lizun_lion_entry_protection_and_immune(self):
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=19)
        t_lion = [
            {'name': '砾尊狂狮'},
            {'name': '塞勒姆'},
            {'name': '美狄亚'},
            {'name': '雾影灵仙'},
            {'name': '艾莉丝贝斯'},
            {'name': '赤翼牦牛'},
        ]
        env.reset(seed=19, team0=t_lion, team1=t_lion)
        mech = read_realtime_mechanisms(env.game, 0, 0, turns_on_field=0)
        self.assertTrue(mech['is_immune_now'], '砾尊狂狮鏖斗刚上场时实时免疫必须为 True')
        self.assertEqual(mech['entry_protect_uses'], 2, '砾尊狂狮鏖斗刚上场时剩余保护次数必须为 2')

        # 验证特征向量已写入对应位：slot_feats[38]=imm_now, [39]=entry_protect_uses/4
        pub0 = extract_public_obs_v3(env.game, 0, env.tracker)
        sf0 = pub0['own_slot_feats'][0]
        # base(6)+own_only(5)+pub_build(6)+statuses(13)+stages(8) = 38
        self.assertEqual(sf0[38 + 1], 1.0)
        self.assertAlmostEqual(sf0[38 + 2], 0.5, places=5)

    def test_panel_infer_v3_narrows_and_contains_truth(self):
        infer = PanelInferV3(6)
        infer.reset([('塞勒姆', (50, 50, 50, 50, 50, 0))] + [None] * 5)
        lo0, hi0, c0, n0 = infer.get_interval(0, 'def')
        self.assertEqual(n0, 0)
        self.assertEqual(c0, 0.0)

        # 构造真值 D_true = 420, A_known = 500, P = 100, mult = 1.0
        true_def = 420.0
        base_dmg = int(42 * 100 * 500 / (50 * true_def) + 2)
        dmg1 = int(base_dmg * 0.85)
        dmg2 = int(base_dmg * 0.99)
        self.assertTrue(lo0 <= true_def <= hi0)

        ok1 = infer.update_from_damage(
            0, is_opp_defending=True, is_magic=False,
            damage=dmg1, power=100, known_stat=500.0, mult=1.0, stage_mult=1.0,
        )
        ok2 = infer.update_from_damage(
            0, is_opp_defending=True, is_magic=False,
            damage=dmg2, power=100, known_stat=500.0, mult=1.0, stage_mult=1.0,
        )
        self.assertTrue(ok1 and ok2)
        lo2, hi2, c2, n2 = infer.get_interval(0, 'def')
        self.assertEqual(n2, 2)
        self.assertGreater(c2, 0.3)
        self.assertLess(hi2 - lo2, (hi0 - lo0) * 0.7)
        self.assertTrue(lo2 <= true_def <= hi2, f'真值 {true_def} 必须落在反推区间 [{lo2}, {hi2}] 内')

    def test_pbrs_terminal_zero_and_no_switch_farming(self):
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, max_turns=60, use_pbrs=True, pbrs_gamma=1.0, seed=31)
        env.reset(seed=31)
        # 连续来回换宠：验证 PBRS 在 gamma=1.0 下净累积奖励严格等于 Phi(s_final) - Phi(s_0)（零刷分漏洞）
        g = env.game
        phi_0 = compute_potential(g, 0, done=False)
        total_r = 0.0
        bench0 = g.battle.teams[0].bench()[0]
        _, _, _, (r1, _), _, _ = env.step(f's{bench0}', 'wait')
        total_r += r1
        _, _, _, (r2, _), _, _ = env.step('s0', 'wait')
        total_r += r2
        phi_2 = compute_potential(g, 0, done=False)
        self.assertAlmostEqual(total_r, phi_2 - phi_0, places=6)
        # 验证 8 回合历史正确记录了换宠而非误判回血
        hist = env.tracker.get_history_matrix(0)
        self.assertEqual(hist[-1][0], 1.0)  # own_switched
        self.assertLessEqual(hist[-1][2], 0.0)  # exiting_hp_delta 未被换上满血宠误判为回血
        # 验证终局势函数精确归零
        self.assertEqual(compute_potential(g, 0, done=True), 0.0)

    def test_v3_skill_slot_permutation_equivariance(self):
        torch.manual_seed(13)
        model = UniversalBattleACV3(hidden_dim=64)
        model.eval()
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, max_turns=20, seed=11)
        (pub0, _), _, _ = env.reset(seed=11)
        pub_swap = copy.deepcopy(pub0)

        # 交换 slot 0 的技能槽 0 (m0) 与 3 (m3)
        pub_swap['own_skill_ids'][0][0], pub_swap['own_skill_ids'][0][3] = (
            pub_swap['own_skill_ids'][0][3], pub_swap['own_skill_ids'][0][0],
        )
        pub_swap['own_skill_sem'][0][0], pub_swap['own_skill_sem'][0][3] = (
            pub_swap['own_skill_sem'][0][3], pub_swap['own_skill_sem'][0][0],
        )
        sf0 = pub_swap['own_slot_feats'][0]
        b = SLOT_SKILLS_START_V3
        s0, s3 = sf0[b : b + 5], sf0[b + 15 : b + 20]
        sf0[b : b + 5], sf0[b + 15 : b + 20] = s3, s0
        pub_swap['active_skill_ids'][0], pub_swap['active_skill_ids'][3] = (
            pub_swap['active_skill_ids'][3], pub_swap['active_skill_ids'][0],
        )
        pub_swap['active_skill_feats'][0], pub_swap['active_skill_feats'][3] = (
            pub_swap['active_skill_feats'][3], pub_swap['active_skill_feats'][0],
        )
        pub_swap['action_mem'][0], pub_swap['action_mem'][3] = (
            pub_swap['action_mem'][3], pub_swap['action_mem'][0],
        )

        with torch.no_grad():
            lr, _ = model.forward_policy_logits(collate_public_obs_v3([pub0]))
            ls, _ = model.forward_policy_logits(collate_public_obs_v3([pub_swap]))

        self.assertAlmostEqual(float(lr[0, 0]), float(ls[0, 3]), delta=1e-5)
        self.assertAlmostEqual(float(lr[0, 3]), float(ls[0, 0]), delta=1e-5)
        for idx in (1, 2, 4, 5, 6, 7, 8, 9, 10):
            self.assertAlmostEqual(float(lr[0, idx]), float(ls[0, idx]), delta=1e-5)

    def test_demos_v3_and_bc_to_ppo_resume_smoke(self):
        demos_path = Path(__file__).resolve().parent / 'ai_v3' / 'human_demos_v3.npz'
        self.assertTrue(demos_path.is_file(), f'缺少 {demos_path}')
        self.assertLess(demos_path.stat().st_size, 20 * 1024 * 1024)
        data = np.load(str(demos_path), allow_pickle=False)
        meta = json.loads(str(data['meta_json']))
        self.assertEqual(meta['avg_opp_visible_pets'], 6.0)
        self.assertGreaterEqual(meta['avg_opp_visible_skills'], 23.5)

        tmp_dir = Path(tempfile.mkdtemp(prefix='roco_v3_smoke_'))
        try:
            args1 = train_ppo_v3.parse_args([
                '--arch', 'v3_1',
                '--bc-demos', str(demos_path),
                '--bc-pretrain-epochs', '2',
                '--bc-aux-coef', '0.08',
                '--pool-mode', 'meta_teams',
                '--num-envs', '2',
                '--rollout-steps', '8',
                '--total-updates', '2',
                '--num-minibatches', '2',
                '--ppo-epochs', '1',
                '--hidden-dim', '64',
                '--pool-interval', '1',
                '--eval-interval', '2',
                '--eval-games', '2',
                '--export-loss-reports', '0',
                '--save-dir', str(tmp_dir),
                '--device', 'cpu',
                '--seed', '7',
            ])
            train_ppo_v3.train(args1)
            self.assertTrue((tmp_dir / 'best_heuristic.pt').is_file())
            self.assertTrue((tmp_dir / 'actor_best_heuristic.pt').is_file())

            args2 = train_ppo_v3.parse_args([
                '--arch', 'v3_1',
                '--bc-demos', str(demos_path),
                '--bc-pretrain-epochs', '2',
                '--pool-mode', 'meta_teams',
                '--num-envs', '2',
                '--rollout-steps', '8',
                '--total-updates', '3',
                '--num-minibatches', '2',
                '--ppo-epochs', '1',
                '--hidden-dim', '64',
                '--pool-interval', '1',
                '--eval-interval', '3',
                '--eval-games', '2',
                '--export-loss-reports', '0',
                '--save-dir', str(tmp_dir),
                '--resume',
                '--device', 'cpu',
                '--seed', '7',
            ])
            train_ppo_v3.train(args2)
            rows = [json.loads(l) for l in (tmp_dir / 'metrics.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
            self.assertEqual([r['update'] for r in rows], [0, 1, 2, 3])
            self.assertIn('active_switch_rate', rows[0])
            self.assertIn('repeat_noop_guard_rate', rows[0])
            self.assertIn('human_top1', rows[-1])
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_v32_params_forward_and_matchup_zero_leakage(self):
        model = UniversalBattleACV32()
        n_params = sum(p.numel() for p in model.parameters())
        print(f'\n[UniversalBattleACV32] params={n_params:,}')
        self.assertGreaterEqual(n_params, 1_500_000)
        self.assertLessEqual(n_params, 2_600_000)

        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=42)
        (pub0, _), _, (m0, _) = env.reset(seed=42)
        mat = pub0['matchup_6x6']
        self.assertEqual(len(mat), 6)
        self.assertEqual(len(mat[0]), 6)
        self.assertEqual(len(mat[0][0]), MATCHUP_FEAT_DIM)
        self.assertTrue(all(math.isfinite(x) for row in mat for cell in row for x in cell))

        # 篡改敌方全部非 HP 五维，matchup_6x6 与整个 obs_v3 必须逐字节不变
        snap_before = json.dumps(pub0, sort_keys=True)
        from dataclasses import replace
        g = env.game
        g.spec = (
            g.spec[0],
            tuple(replace(spec, attack=999, defense=999, magic=999, resist=999, speed=999) for spec in g.spec[1]),
        )
        pub_after = extract_public_obs_v3(g, 0, env.tracker)
        self.assertEqual(snap_before, json.dumps(pub_after, sort_keys=True))

    def test_v32_hierarchical_head_mask_replacement_and_equivariance(self):
        torch.manual_seed(17)
        model = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        model.eval()
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=11)
        (pub0, _), _, _ = env.reset(seed=11)
        obs_t = collate_public_obs_v3([pub0])

        # 1) 常规回合（技能+换宠）、阵亡补位（仅换宠）、仅技能（单类）
        masks = [
            [True, True, True, True, False, True, True, False, True, True, False],
            [False, False, False, False, False, True, True, True, False, False, False],
            [True, False, True, False, False, False, False, False, False, False, False],
        ]
        for mk in masks:
            mk_t = torch.tensor([mk], dtype=torch.bool)
            _, _, _, _, probs = model.act(obs_t, None, mk_t, model.init_hidden(1))
            self.assertTrue(torch.isfinite(probs).all())
            self.assertAlmostEqual(float(probs.sum().item()), 1.0, places=5)
            for i, ok in enumerate(mk):
                if not ok:
                    self.assertEqual(float(probs[0, i].item()), 0.0)

        # 2) m0 <-> m3 严格置换等变性
        pub_swap = copy.deepcopy(pub0)
        pub_swap['own_skill_ids'][0][0], pub_swap['own_skill_ids'][0][3] = (
            pub_swap['own_skill_ids'][0][3], pub_swap['own_skill_ids'][0][0],
        )
        pub_swap['own_skill_sem'][0][0], pub_swap['own_skill_sem'][0][3] = (
            pub_swap['own_skill_sem'][0][3], pub_swap['own_skill_sem'][0][0],
        )
        sf0 = pub_swap['own_slot_feats'][0]
        b = SLOT_SKILLS_START_V3
        s0, s3 = sf0[b : b + 5], sf0[b + 15 : b + 20]
        sf0[b : b + 5], sf0[b + 15 : b + 20] = s3, s0
        pub_swap['active_skill_ids'][0], pub_swap['active_skill_ids'][3] = (
            pub_swap['active_skill_ids'][3], pub_swap['active_skill_ids'][0],
        )
        pub_swap['active_skill_feats'][0], pub_swap['active_skill_feats'][3] = (
            pub_swap['active_skill_feats'][3], pub_swap['active_skill_feats'][0],
        )
        pub_swap['action_mem'][0], pub_swap['action_mem'][3] = (
            pub_swap['action_mem'][3], pub_swap['action_mem'][0],
        )
        full_m = torch.tensor([[True] * 10 + [False]], dtype=torch.bool)
        with torch.no_grad():
            lr, _ = model.forward_policy_logits(obs_t, mask=full_m)
            ls, _ = model.forward_policy_logits(collate_public_obs_v3([pub_swap]), mask=full_m)
        self.assertAlmostEqual(float(lr[0, 0]), float(ls[0, 3]), delta=1e-4)
        self.assertAlmostEqual(float(lr[0, 3]), float(ls[0, 0]), delta=1e-4)
        for idx in (1, 2, 4, 5, 6, 7, 8, 9):
            self.assertAlmostEqual(float(lr[0, idx]), float(ls[0, idx]), delta=1e-4)

    def test_v32_opp_action_head_grad_and_predict_probs(self):
        model = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=23)
        (pub0, _), _, (m0, _) = env.reset(seed=23)
        obs_t = collate_public_obs_v3([pub0])

        sw_probs, act_probs = model.predict_opponent_probs(obs_t)
        self.assertEqual(tuple(sw_probs.shape), (1, 2))
        self.assertEqual(tuple(act_probs.shape), (1, ACTION_DIM))
        self.assertAlmostEqual(float(sw_probs.sum().item()), 1.0, places=5)
        self.assertAlmostEqual(float(act_probs.sum().item()), 1.0, places=5)

        mask_t = torch.tensor([m0], dtype=torch.bool)
        act_t = torch.tensor([next(i for i, v in enumerate(m0) if v)], dtype=torch.long)
        opp_t = torch.tensor([5], dtype=torch.long)
        loss, _ = model.compute_bc_loss(obs_t, mask_t, act_t, opp_actions=opp_t, opp_pred_coef=0.10)
        loss.backward()
        self.assertIsNotNone(model.opp_switch_head[0].weight.grad)
        self.assertIsNotNone(model.opp_action_head[0].weight.grad)
        self.assertGreater(float(model.opp_switch_head[0].weight.grad.abs().sum().item()), 0.0)

        # 验证 SwitchPressBot 零异常合法输出
        bot = SwitchPressBot(seed=5)
        a_bot = bot.select_action(env.game, 1, env.legal_commands(1))
        self.assertTrue(0 <= a_bot < ACTION_DIM)

    def test_v32_vs_v31_cross_arch_eval_and_bc_ppo_resume_smoke(self):
        demos_path = Path(__file__).resolve().parent / 'ai_v3' / 'human_demos_v3.npz'
        data = np.load(str(demos_path), allow_pickle=False)
        self.assertIn('train_matchup_6x6', data.files)
        self.assertIn('train_opp_action', data.files)

        tmp_dir = Path(tempfile.mkdtemp(prefix='roco_v32_smoke_'))
        try:
            v31_model = build_model_v3('v3_1', hidden_dim=64)
            v31_bundle = tmp_dir / 'v31_actor.pt'
            v31_model.export_actor_bundle(v31_bundle)
            loaded_v31 = load_actor_bundle_v3(v31_bundle)
            self.assertEqual(loaded_v31.arch, 'v3_1')

            run_dir = tmp_dir / 'run'
            args1 = train_ppo_v3.parse_args([
                '--arch', 'v3_2',
                '--bc-demos', str(demos_path),
                '--bc-pretrain-epochs', '2',
                '--opp-pred-coef', '0.10',
                '--coach-prob', '0.15',
                '--tactical-prob', '0.15',
                '--pfsp-prob', '0.40',
                '--num-envs', '2',
                '--rollout-steps', '8',
                '--total-updates', '2',
                '--num-minibatches', '2',
                '--ppo-epochs', '1',
                '--hidden-dim', '64',
                '--pool-interval', '1',
                '--eval-interval', '2',
                '--eval-games', '2',
                '--export-loss-reports', '0',
                '--v3-1-baseline', str(v31_bundle),
                '--save-dir', str(run_dir),
                '--device', 'cpu',
                '--seed', '7',
            ])
            train_ppo_v3.train(args1)
            self.assertTrue((run_dir / 'best_v3_1.pt').is_file())
            self.assertTrue((run_dir / 'actor_best_v3_1.pt').is_file())
            self.assertEqual(load_actor_bundle_v3(run_dir / 'actor_best_v3_1.pt').arch, 'v3_2')

            args2 = train_ppo_v3.parse_args([
                '--arch', 'v3_2',
                '--bc-demos', str(demos_path),
                '--bc-pretrain-epochs', '2',
                '--num-envs', '2',
                '--rollout-steps', '8',
                '--total-updates', '3',
                '--num-minibatches', '2',
                '--ppo-epochs', '1',
                '--hidden-dim', '64',
                '--pool-interval', '1',
                '--eval-interval', '3',
                '--eval-games', '2',
                '--export-loss-reports', '0',
                '--v3-1-baseline', str(v31_bundle),
                '--save-dir', str(run_dir),
                '--resume',
                '--device', 'cpu',
                '--seed', '7',
            ])
            train_ppo_v3.train(args2)
            rows = [json.loads(l) for l in (run_dir / 'metrics.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
            self.assertEqual([r['update'] for r in rows], [0, 1, 2, 3])
            self.assertIn('vs_v3_1', rows[0])
            self.assertIn('human_switch_top1', rows[0])
            self.assertIn('opp_switch_acc', rows[0])
            self.assertIn('opp_pred_loss', rows[1])
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_v33_search_zero_leakage(self):
        """篡改真实引擎中敌方隐藏五维/EV 及 game.seed/game.rng，SearchAgentV3 输出与收益矩阵必须 100% 一致。"""
        from dataclasses import replace
        import random
        torch.manual_seed(3)
        model = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        model.has_trained_value = False
        model.eval()

        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=42)
        env.reset(seed=42)
        legal0 = env.legal_commands(0)

        a1 = SearchAgentV3(model, depth=1, num_worlds=3, time_budget_ms=5000.0, seed=777)
        a1.reset()
        act1 = a1.select_action(env.game, 0, env.tracker, legal0, deterministic=True)
        info1 = copy.deepcopy(a1.last_search_info)

        # 篡改敌方全部隐藏五维、ev、以及真实 seed/rng
        g = env.game
        g.seed = 987654321
        g.rng = random.Random(987654321)
        g.spec = (
            g.spec[0],
            tuple(
                replace(sp, attack=999, defense=999, magic=999, resist=999, speed=999, ev=(255, 255, 255, 255, 255, 255))
                for sp in g.spec[1]
            ),
        )
        a2 = SearchAgentV3(model, depth=1, num_worlds=3, time_budget_ms=5000.0, seed=777)
        a2.reset()
        act2 = a2.select_action(env.game, 0, env.tracker, legal0, deterministic=True)
        info2 = a2.last_search_info

        self.assertEqual(act1, act2)
        self.assertEqual(info1['cmd'], info2['cmd'])
        self.assertEqual(info1['payoff_matrix'], info2['payoff_matrix'])

    def test_v33_search_no_state_pollution(self):
        """depth 1 与 depth 2 搜索前后真实引擎状态与 RNG 状态必须完全不变。"""
        torch.manual_seed(5)
        model = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        model.has_trained_value = False
        model.eval()
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=19)
        env.reset(seed=19)

        obs_before = json.dumps(env.game.observe(), sort_keys=True)
        rng_before = env.game.rng.getstate()

        for depth in (1, 2):
            ag = SearchAgentV3(model, depth=depth, num_worlds=2, time_budget_ms=2000.0, seed=101)
            ag.reset()
            ag.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
            self.assertEqual(obs_before, json.dumps(env.game.observe(), sort_keys=True))
            self.assertEqual(rng_before, env.game.rng.getstate())

    def test_v33_forced_switch_and_ko_replacement(self):
        """常规回合强制保留主动换宠候选；阵亡补位阶段评估全部合法替补。"""
        torch.manual_seed(7)
        model = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        model.has_trained_value = False
        model.eval()
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=11)
        env.reset(seed=11)

        ag = SearchAgentV3(model, depth=1, num_worlds=2, top_k_me=5, forced_switches=2, seed=202)
        ag.reset()
        ag.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
        sw_cands = [c['cmd'] for c in ag.last_search_info['candidates'] if c['cmd'].startswith('s')]
        self.assertGreaterEqual(len(sw_cands), 2)

        # 构造阵亡补位阶段
        env.game.battle.teams[0].front.hp = 0
        rep_legal = env.legal_commands(0)
        self.assertTrue(rep_legal and all(c.startswith('s') for c in rep_legal))
        ag.select_action(env.game, 0, env.tracker, rep_legal, deterministic=True)
        cand_cmds = {c['cmd'] for c in ag.last_search_info['candidates']}
        self.assertEqual(cand_cmds, set(rep_legal))

    def test_v33_low_hp_kill_intuition(self):
        """对手前排仅剩 30 HP 时，搜索器应显著偏好能完成斩杀的威力技能。"""
        torch.manual_seed(11)
        model = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        model.has_trained_value = False
        model.eval()
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=10000)
        env.reset(seed=10000)
        g = env.game
        g.battle.teams[1].front.hp = 30
        g.battle.teams[1].front.shield = 0
        # 若己方前排有威力输出技，确认搜索给出的首选动作是威力技（或直接产生更高 EV）
        own_pet = g.spec[0][g.battle.teams[0].active]
        has_power = any(int(getattr(sk, 'power', 0) or 0) > 0 for sk in own_pet.skills)
        if not has_power:
            self.skipTest('首发宠无威力技')
        ag = SearchAgentV3(model, depth=1, num_worlds=1, forced_switches=2, solver='expected', seed=303)
        ag.reset()
        a = ag.select_action(g, 0, env.tracker, env.legal_commands(0), deterministic=True)
        chosen = ag.last_search_info['cmd']
        self.assertTrue(chosen.startswith('m'), f'对手仅 30 HP 时应优先斩杀而非 {chosen}: {ag.last_search_info["candidates"]}')
        self.assertGreater(int(getattr(own_pet.skills[int(chosen[1:])], 'power', 0) or 0), 0)

    def test_v33_batched_value_depth2_and_cli_dry_run(self):
        """覆盖 has_trained_value=True/False、depth=2、超时兜底、regret/expected 及 play_cli_v3 --dry-run-turns 3。"""
        torch.manual_seed(13)
        model = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        model.eval()
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=42)
        env.reset(seed=42)

        # has_trained_value=True -> nn+tac（仅在显式 value_nn_weight > 0 时启用 NN 价值头）
        model.has_trained_value = True
        ag_nn = SearchAgentV3(model, depth=1, num_worlds=2, value_nn_weight=0.30, time_budget_ms=2000.0, seed=1)
        ag_nn.reset()
        ag_nn.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
        self.assertEqual(ag_nn.last_search_info['value_source'], 'nn+tac')

        # has_trained_value=False + depth=2
        model.has_trained_value = False
        ag_d2 = SearchAgentV3(model, depth=2, num_worlds=2, time_budget_ms=2000.0, seed=2)
        ag_d2.reset()
        ag_d2.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
        self.assertEqual(ag_d2.last_search_info['value_source'], 'tac')
        self.assertTrue(ag_d2.last_search_info['did_depth2'])

        # 超时兜底（budget=0ms 仍应至少完成 1 个世界并正常返回）
        ag_to = SearchAgentV3(model, depth=2, num_worlds=3, time_budget_ms=0.0, seed=3)
        ag_to.reset()
        ag_to.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
        self.assertEqual(ag_to.last_search_info['worlds_done'], 1)
        self.assertTrue(ag_to.last_search_info['timed_out'])

        # solver 单元测试
        mat = np.array([[0.8, -0.2], [0.1, 0.3]])
        x, y, ev = solve_simultaneous_game(mat, np.array([0.5, 0.5]), np.array([0.5, 0.5]), solver='regret', iters=25)
        self.assertAlmostEqual(float(x.sum()), 1.0, places=5)
        self.assertAlmostEqual(float(y.sum()), 1.0, places=5)
        self.assertEqual(ev.shape, (2,))

        # play_cli_v3 非交互 dry-run 冒烟（若无权重则自动走临时模型）
        rc = play_cli_v3.main(['--mode', 'advisor', '--dry-run-turns', '3', '--depth', '1', '--worlds', '2', '--checkpoint', '__nonexistent__.pt'])
        self.assertEqual(rc, 0)

    def test_v34_opp_intimacy_zero_leakage(self):
        """敌方亲密度必须恒被屏蔽为 0.0，己方亲密度正常编码，维度严格保持不变。"""
        from dataclasses import replace
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=7)
        env.reset(seed=7)
        g = env.game
        pub_before = extract_public_obs_v3(g, 0, env.tracker)
        self.assertEqual(len(pub_before['opp_slot_feats'][0]), SLOT_FEAT_DIM_V3)
        for s in range(6):
            self.assertEqual(pub_before['opp_slot_feats'][s][13], 0.0)

        snap_before = json.dumps(pub_before, sort_keys=True)
        g.spec = (
            g.spec[0],
            tuple(replace(sp, intimacy=100) for sp in g.spec[1]),
        )
        pub_after_opp = extract_public_obs_v3(g, 0, env.tracker)
        self.assertEqual(snap_before, json.dumps(pub_after_opp, sort_keys=True))

        # 己方亲密度变化应正常体现在 own_slot_feats[0][13]
        g.spec = (
            (replace(g.spec[0][0], intimacy=80),) + g.spec[0][1:],
            g.spec[1],
        )
        pub_after_own = extract_public_obs_v3(g, 0, env.tracker)
        self.assertAlmostEqual(pub_after_own['own_slot_feats'][0][13], 0.80, places=5)

    def test_v34_bc_sequence_gru_episode_reset(self):
        """验证 BC 序列前向按连续 episode_id 传递 GRU 隐状态，仅在 episode_id 切换时清零。"""
        torch.manual_seed(29)
        model = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        model.eval()
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=42)
        (pub_a, _), _, (m_a, _) = env.reset(seed=42)
        (pub_b, _), _, (m_b, _) = env.reset(seed=99)

        # 拼装两局：[A, B] (ep=[0, 0]) 与 [B] 单独运行 (ep=[1])
        obs_cat = collate_public_obs_v3([pub_a, pub_b, pub_b])
        mask_cat = torch.tensor([m_a, m_b, m_b], dtype=torch.bool)
        ep_cat = torch.tensor([0, 0, 1], dtype=torch.long)

        obs_single = collate_public_obs_v3([pub_b])
        mask_single = torch.tensor([m_b], dtype=torch.bool)
        ep_single = torch.tensor([0], dtype=torch.long)

        with torch.no_grad():
            p_cat, sw_cat, _ = model.forward_policy_and_opp_seq(obs_cat, mask_cat, episode_ids=ep_cat)
            p_single, sw_single, _ = model.forward_policy_and_opp_seq(obs_single, mask_single, episode_ids=ep_single)

        # idx=2 是新 episode 的第 1 步，必须与单独运行 [B] 逐位一致
        self.assertTrue(torch.allclose(p_cat[2], p_single[0], atol=1e-5))
        self.assertTrue(torch.allclose(sw_cat[2], sw_single[0], atol=1e-5))
        # idx=1 延续了 episode 0 中 A 的隐状态，应与单独运行 [B] 不同
        self.assertGreater(float((p_cat[1] - p_single[0]).abs().max().item()), 1e-5)

        # 验证 compute_bc_loss 接收 episode_ids 与 weight=0 占位屏蔽正常反传
        act_t = torch.tensor([next(i for i, v in enumerate(m_a) if v), next(i for i, v in enumerate(m_b) if v), next(i for i, v in enumerate(m_b) if v)], dtype=torch.long)
        w_t = torch.tensor([1.0, 0.0, 1.0], dtype=torch.float32)
        loss, acc = model.compute_bc_loss(obs_cat, mask_cat, act_t, weights=w_t, episode_ids=ep_cat)
        self.assertTrue(torch.isfinite(loss))
        self.assertTrue(0.0 <= float(acc.item()) <= 1.0)

    def test_v34_matrix_action_id_alignment_and_distill_io(self):
        """验证 payoff_matrix 行列与 me_action_ids/opp_action_ids 严格对齐、searched_mask 准确、蒸馏分片无损回读。"""
        torch.manual_seed(31)
        model = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        model.has_trained_value = False
        model.eval()
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=42)
        (pub0, _), _, _ = env.reset(seed=42)

        ag = SearchAgentV3(model, depth=1, num_worlds=2, top_k_me=5, top_k_opp_moves=3, top_k_opp_switches=2, seed=55)
        ag.reset()
        ag.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
        info = ag.last_search_info

        me_ids = info['me_action_ids']
        opp_ids = info['opp_action_ids']
        pm = info['payoff_matrix']
        self.assertEqual(len(pm), len(me_ids))
        self.assertEqual(len(pm[0]), len(opp_ids))
        # 对手换宠位默认扩充至 2
        self.assertGreaterEqual(sum(1 for aid in opp_ids if 4 <= aid < 10), 2)
        # 未搜索合法动作概率必须为 0.0 且 searched_mask 为 False
        for aid in range(ACTION_DIM):
            if info['legal_mask'][aid] and aid not in me_ids:
                self.assertFalse(info['searched_mask'][aid])
                self.assertEqual(info['search_policy_probs'][aid], 0.0)

        # 生成 1 局蒸馏冒烟样本并完整保存/回读校验
        tmp_dir = Path(tempfile.mkdtemp(prefix='roco_v34_distill_'))
        try:
            shard_path = tmp_dir / 'smoke_shard.npz'
            loaded, loaded_meta = generate_distill_smoke(model, num_games=1, max_steps_per_game=3, out_path=shard_path, seed=10000)
            self.assertGreaterEqual(len(loaded), 1)
            self.assertEqual(loaded_meta['num_records'], len(loaded))
            for rec in loaded:
                validate_distill_record(rec)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_v34_depth2_timeout_rollback_and_sim_errs(self):
        """验证 depth=2 超时整层回退到完整 1-ply、以及正常 depth=2 使用推进后的 sim_tracker 与 h_ply1。"""
        torch.manual_seed(37)
        model = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        model.has_trained_value = False
        model.eval()
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=19)
        env.reset(seed=19)
        legal0 = env.legal_commands(0)

        # 纯 1-ply 基准
        ag1 = SearchAgentV3(model, depth=1, num_worlds=2, time_budget_ms=5000.0, seed=404)
        ag1.reset()
        act1 = ag1.select_action(env.game, 0, env.tracker, legal0, deterministic=True)
        pm1 = ag1.last_search_info['payoff_matrix']

        # depth=2 但预算 0ms：必须整层回退到完整 1-ply（只跑 1 个世界）
        ag2_to = SearchAgentV3(model, depth=2, num_worlds=2, time_budget_ms=0.0, seed=404)
        ag2_to.reset()
        ag2_to.select_action(env.game, 0, env.tracker, legal0, deterministic=True)
        self.assertFalse(ag2_to.last_search_info['did_depth2'])
        self.assertTrue(ag2_to.last_search_info['depth2_fallback_to_ply1'])

        # 正常预算 depth=2：成功展开所有已完成世界且无异常
        ag2 = SearchAgentV3(model, depth=2, num_worlds=2, time_budget_ms=10000.0, seed=404)
        ag2.reset()
        ag2.select_action(env.game, 0, env.tracker, legal0, deterministic=True)
        self.assertTrue(ag2.last_search_info['did_depth2'])
        self.assertFalse(ag2.last_search_info['depth2_fallback_to_ply1'])
        self.assertEqual(ag2.last_search_info['sim_errs'], 0)
        self.assertEqual(len(ag2.last_search_info['world_payoff_matrices']), 2)
        self.assertEqual(len(pm1), len(ag2.last_search_info['payoff_matrix']))

    def test_v35_masked_hierarchical_distill_loss_no_unsearched_penalty(self):
        """验证掩码分层蒸馏损失对未搜索合法动作梯度严格为 0.0，且 gate/skill/switch 三头均有正常梯度。"""
        gate_logits = torch.tensor([[0.1, -0.2, -1.0]], requires_grad=True)
        sk_logits = torch.tensor([[0.4, 0.2, -0.1, 0.5]], requires_grad=True)
        sw_logits = torch.tensor([[0.0, 0.3, -0.2, 0.1, 0.4, -0.5]], requires_grad=True)
        log_probs_legal = torch.log_softmax(torch.zeros((1, ACTION_DIM)), dim=-1)

        # 仅搜索技能 {0, 1} 与换宠 {1, 4}（即动作 5, 8）；未搜索技能 {2, 3} 与未搜索换宠 {0, 2, 3, 5}
        searched = torch.zeros((1, ACTION_DIM), dtype=torch.bool)
        searched[0, [0, 1, 5, 8]] = True
        teacher_p = torch.zeros((1, ACTION_DIM))
        teacher_p[0, 0] = 0.25
        teacher_p[0, 1] = 0.15
        teacher_p[0, 5] = 0.45
        teacher_p[0, 8] = 0.15
        raw_p = torch.full((1, ACTION_DIM), 1.0 / ACTION_DIM)
        sup = torch.tensor([True])
        w = torch.tensor([2.5])
        pure_nat = torch.tensor([False])

        losses = compute_masked_hierarchical_distill_loss(
            gate_logits, sk_logits, sw_logits, log_probs_legal,
            searched, teacher_p, raw_p, sup, w, pure_nat,
            anchor_kl_coef=0.0,
            switch_gate_pos_weight=4.0,
            anchor_all_supervised=False,
        )
        g_gate, g_sk, g_sw = torch.autograd.grad(losses['total'], [gate_logits, sk_logits, sw_logits])
        # 未搜索技能 2, 3 梯度严格为 0
        self.assertEqual(float(g_sk[0, 2].item()), 0.0)
        self.assertEqual(float(g_sk[0, 3].item()), 0.0)
        # 已搜索技能 0, 1 梯度非零
        self.assertGreater(float(g_sk[0, [0, 1]].abs().sum().item()), 1e-4)
        # 未搜索换宠 0, 2, 3, 5 梯度严格为 0
        for idx in (0, 2, 3, 5):
            self.assertEqual(float(g_sw[0, idx].item()), 0.0)
        # 已搜索换宠 1, 4 与门控梯度非零
        self.assertGreater(float(g_sw[0, [1, 4]].abs().sum().item()), 1e-4)
        self.assertGreater(float(g_gate[0, :2].abs().sum().item()), 1e-4)
        self.assertEqual(compute_scene_weight(['natural']), 1.0)
        self.assertEqual(compute_scene_weight(['natural', 'low_hp_kill']), 3.0)
        self.assertEqual(compute_distill_sample_weight(['natural', 'stay_switch_divergence'], q_sw=0.02, ev_gap=0.005), 1.0)
        self.assertEqual(compute_distill_sample_weight(['natural', 'stay_switch_divergence'], q_sw=0.50, ev_gap=0.005), 1.8)

        # 验证 build_calibrated_distill_targets 未搜索位严格为 0，低差距保持 raw 偏好，高差距翻盘
        rp_c = np.zeros((ACTION_DIM,), dtype=np.float32)
        rp_c[0], rp_c[1], rp_c[2], rp_c[5] = 0.70, 0.20, 0.05, 0.05
        sp_c = np.zeros((ACTION_DIM,), dtype=np.float32)
        sp_c[1], sp_c[0], sp_c[5] = 0.90, 0.08, 0.02
        op_c = np.zeros((ACTION_DIM,), dtype=np.float32)
        op_c[0] = 1.0
        tgt_lo, gap_lo = build_calibrated_distill_targets(
            [0, 1, 5], [0], [[0.10], [0.105], [-0.20]], sp_c, rp_c, op_c, True,
        )
        self.assertEqual(float(tgt_lo[2]), 0.0)
        self.assertGreater(float(tgt_lo[0]), float(tgt_lo[1]))
        self.assertAlmostEqual(gap_lo, 0.005, places=5)
        tgt_hi, gap_hi = build_calibrated_distill_targets(
            [0, 1, 5], [0], [[0.10], [0.30], [-0.20]], sp_c, rp_c, op_c, True,
        )
        self.assertEqual(float(tgt_hi[2]), 0.0)
        self.assertGreater(float(tgt_hi[1]), float(tgt_hi[0]))
        self.assertAlmostEqual(gap_hi, 0.20, places=5)

        # 验证 UniversalBattleACV32.forward_distill_seq 全链路可微
        model = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
        env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=42)
        (pub0, _), _, (m0, _) = env.reset(seed=42)
        out = model.forward_distill_seq(
            collate_public_obs_v3([pub0]),
            torch.tensor([m0], dtype=torch.bool),
            episode_ids=torch.tensor([0], dtype=torch.long),
        )
        self.assertEqual(tuple(out['gate_logits'].shape), (1, 3))
        self.assertEqual(tuple(out['sk_logits'].shape), (1, 4))
        self.assertEqual(tuple(out['sw_logits'].shape), (1, 6))

    def test_v35_distill_generate_train_reload_smoke(self):
        """端到端冒烟：2 局迷你采集 (seed>=50000, sim_errs=0) -> 1 epoch 迷你蒸馏 -> 保存/重载推理。"""
        from ai_v3 import generate_distill_v3, distill_train_v3
        tmp_dir = Path(tempfile.mkdtemp(prefix='roco_v35_smoke_'))
        try:
            init_m = UniversalBattleACV32(d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
            init_pt = tmp_dir / 'init.pt'
            init_m.export_actor_bundle(init_pt)

            data_dir = tmp_dir / 'data'
            manifest = generate_distill_v3.generate_dataset(
                checkpoint=str(init_pt),
                out_dir=data_dir,
                target_steps=0,
                max_games=2,
                start_seed=50000,
                max_turns=12,
                worlds=1,
                workers=1,
                shard_games=2,
                time_budget_ms=1000.0,
            )
            self.assertEqual(manifest['sim_errs'], 0)
            self.assertGreaterEqual(manifest['total_steps'], 2)

            out_pt = tmp_dir / 'v3_5_student.pt'
            args = distill_train_v3.parse_args([
                '--data-dir', str(data_dir),
                '--init-checkpoint', str(init_pt),
                '--human-demos', '__none__.npz',
                '--out', str(out_pt),
                '--epochs', '1',
                '--batch-size', '32',
                '--device', 'cpu',
            ])
            distill_train_v3.train_distill(args)
            self.assertTrue(out_pt.is_file())

            reloaded = load_actor_bundle_v3(out_pt, device='cpu')
            self.assertEqual(reloaded.arch, 'v3_2')
            env = LadderBattleEnvV3(mode='meta_teams', team_pool=self.pool, seed=50001)
            (pub0, _), _, (m0, _) = env.reset(seed=50001)
            a, _, _, _, probs = reloaded.act(
                collate_public_obs_v3([pub0]), None, torch.tensor([m0], dtype=torch.bool),
                reloaded.init_hidden(1), deterministic=True,
            )
            self.assertTrue(torch.isfinite(probs).all())
            ag = SearchAgentV3(reloaded, depth=1, num_worlds=1, seed=50001)
            ag.reset()
            a_s = ag.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
            self.assertTrue(0 <= a_s < ACTION_DIM)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
