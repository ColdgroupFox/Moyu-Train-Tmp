"""Batch 83 综合验收单测：32 套入库阵容、强规则陪练、UniversalBattleAC 与 PPO 短程冒烟。"""
import json
import math
import py_compile
import random
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import torch

from ai_v2 import (
    ACTION_DIM,
    HeuristicBotV2,
    LadderBattleEnv,
    RandomBotV2,
    TeamPool,
    UniversalBattleAC,
    collate_public_obs,
    get_catalog,
    load_actor_bundle,
    stack_public_obs_seq,
    validate_team_spec,
)
from ai_v2 import train_ppo_v2


class AiV2TrainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = get_catalog()
        cls.pool = TeamPool(catalog=cls.catalog)

    def test_all_meta_teams_valid_and_playable(self):
        # 8 套基准队 + 28 套 roco_teams 合法队 = 36 套
        self.assertGreaterEqual(len(self.pool.templates), 36)
        rng = random.Random(2026)
        env = LadderBattleEnv(mode='meta_teams', team_pool=self.pool, max_turns=40, seed=7)
        for idx, tmpl in enumerate(self.pool.templates):
            cost = validate_team_spec(tmpl['members'], catalog=self.catalog, exact_cost=False)
            self.assertLessEqual(cost, 16, msg=f"{tmpl['id']} 费用超上限: {cost}")
            opp_tmpl = self.pool.templates[(idx + 1) % len(self.pool.templates)]
            (_, _), _, (m0, m1) = env.reset(
                seed=5000 + idx,
                team0=tmpl['members'],
                team1=opp_tmpl['members'],
            )
            for _ in range(25):
                l0 = [i for i, v in enumerate(m0) if v]
                l1 = [i for i, v in enumerate(m1) if v]
                self.assertTrue(l0 and l1)
                _, _, (m0, m1), _, done, _ = env.step(rng.choice(l0), rng.choice(l1))
                if done:
                    break

    def test_heuristic_v2_beats_random_v2_40_games(self):
        env = LadderBattleEnv(mode='meta_teams', team_pool=self.pool, max_turns=100, shaping_coef=0.0, seed=101)
        heur = HeuristicBotV2(seed=11)
        rand = RandomBotV2(seed=22)
        wins = 0
        draws = 0
        games = 40
        for g_idx in range(games):
            env.reset(seed=7000 + g_idx * 13)
            heur_side = 0 if g_idx < 20 else 1
            done = False
            while not done:
                l0 = env.legal_commands(0)
                l1 = env.legal_commands(1)
                if heur_side == 0:
                    a0 = heur.select_action(env.game, 0, l0)
                    a1 = rand.select_action(env.game, 1, l1)
                else:
                    a0 = rand.select_action(env.game, 0, l0)
                    a1 = heur.select_action(env.game, 1, l1)
                _, _, _, _, done, info = env.step(a0, a1)
            if info['winner'] == heur_side:
                wins += 1
            elif info['winner'] == -1:
                draws += 1
        win_rate = wins / games
        print(f'\n[HeuristicBotV2 vs RandomBotV2] {wins}/{games} wins ({win_rate * 100:.1f}%), draws={draws}')
        self.assertGreaterEqual(win_rate, 0.75, f'HeuristicBotV2 胜率未达 75%: {wins}/{games}')

    def test_universal_ac_forward_backward_bptt_and_mask(self):
        torch.manual_seed(42)
        model = UniversalBattleAC(hidden_dim=128)
        n_params = sum(p.numel() for p in model.parameters())
        print(f'\n[UniversalBattleAC hidden=128] params={n_params:,}')
        model256 = UniversalBattleAC(hidden_dim=256)
        print(f'[UniversalBattleAC hidden=256] params={sum(p.numel() for p in model256.parameters()):,}')

        env = LadderBattleEnv(mode='meta_teams', team_pool=self.pool, max_turns=40, seed=1)
        (pub0, _), (priv0, _), (m0, _) = env.reset(seed=1)

        # 构造带显式非法动作的 mask，验证概率精确为 0.0
        obs_t = collate_public_obs([pub0])
        priv_t = torch.tensor([priv0], dtype=torch.float32)
        test_mask = [False] * ACTION_DIM
        test_mask[0] = True
        test_mask[2] = True
        mask_t = torch.tensor([test_mask], dtype=torch.bool)
        h = model.init_hidden(1)
        act, lp, val, next_h, probs = model.act(obs_t, priv_t, mask_t, h)
        self.assertIn(int(act.item()), (0, 2))
        for i, ok in enumerate(test_mask):
            if not ok:
                self.assertEqual(float(probs[0, i].item()), 0.0)
        self.assertAlmostEqual(float(probs.sum().item()), 1.0, places=5)
        self.assertTrue(torch.isfinite(lp).all() and torch.isfinite(val).all())

        # BPTT 序列反传 + done_seq 隐状态重置精确验证
        T, B = 4, 2
        obs_step = collate_public_obs([pub0, pub0])
        obs_seq = stack_public_obs_seq([obs_step] * T)
        priv_seq = torch.tensor([[priv0, priv0]] * T, dtype=torch.float32)
        mask_seq = torch.tensor([[test_mask, test_mask]] * T, dtype=torch.bool)
        act_seq = torch.zeros((T, B), dtype=torch.long)
        done_seq = torch.zeros((T, B), dtype=torch.bool)
        done_seq[1, 0] = True  # env 0 在 t=1 结束，t=2 隐状态必须清零

        h0 = torch.randn(1, B, model.hidden_dim)
        new_lp, ent, new_val = model.evaluate_sequences(obs_seq, priv_seq, mask_seq, act_seq, done_seq, h0)
        loss = -new_lp.mean() + 0.5 * (new_val ** 2).mean() - 0.01 * ent.mean()
        loss.backward()
        has_grad = [p.grad is not None and torch.isfinite(p.grad).all() for p in model.parameters()]
        self.assertTrue(all(has_grad))

        # 独立验证 env 0 在 t=2 起（done_seq[1,0]=True 后）等价于零隐状态启动
        with torch.no_grad():
            single_obs = stack_public_obs_seq([collate_public_obs([pub0])] * 2)
            s_lp, _, s_val = model.evaluate_sequences(
                single_obs,
                torch.tensor([[priv0]] * 2, dtype=torch.float32),
                torch.tensor([[test_mask]] * 2, dtype=torch.bool),
                torch.zeros((2, 1), dtype=torch.long),
                torch.zeros((2, 1), dtype=torch.bool),
                model.init_hidden(1),
            )
            self.assertAlmostEqual(float(new_lp[2, 0].item()), float(s_lp[0, 0].item()), places=5)
            self.assertAlmostEqual(float(new_val[2, 0].item()), float(s_val[0, 0].item()), places=5)

        # 验证导出/加载 actor bundle 推理完全一致
        tmp_dir = Path(tempfile.mkdtemp(prefix='roco_ac_test_'))
        try:
            bundle_p = tmp_dir / 'actor.pt'
            model.eval()
            model.export_actor_bundle(bundle_p)
            loaded = load_actor_bundle(bundle_p)
            a_ref, _, _, _, p_ref = model.act(obs_t, None, mask_t, model.init_hidden(1), deterministic=True)
            a_got, _, _, _, p_got = loaded.act(obs_t, None, mask_t, loaded.init_hidden(1), deterministic=True)
            self.assertEqual(int(a_ref.item()), int(a_got.item()))
            self.assertTrue(torch.allclose(p_ref, p_got, atol=1e-6))
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_train_ppo_v2_cpu_smoke_and_resume(self):
        tmp_dir = Path(tempfile.mkdtemp(prefix='roco_ppo_v2_smoke_'))
        try:
            args1 = train_ppo_v2.parse_args([
                '--pool-mode', 'curriculum',
                '--meta-pool-ratio', '0.5',
                '--coach-prob', '0.5',
                '--pfsp-prob', '0.25',
                '--num-envs', '2',
                '--rollout-steps', '8',
                '--total-updates', '2',
                '--num-minibatches', '2',
                '--ppo-epochs', '1',
                '--hidden-dim', '64',
                '--pool-interval', '1',
                '--eval-interval', '2',
                '--eval-games', '2',
                '--export-loss-reports', '1',
                '--save-dir', str(tmp_dir),
                '--device', 'cpu',
                '--seed', '123',
            ])
            train_ppo_v2.train(args1)
            self.assertTrue((tmp_dir / 'latest.pt').is_file())
            self.assertTrue((tmp_dir / 'actor_latest.pt').is_file())
            self.assertTrue((tmp_dir / 'pool' / 'snap_000001.pt').is_file())
            self.assertTrue((tmp_dir / 'metrics.jsonl').is_file())

            # 验证 --resume 从 update 2 续训至 update 3
            args2 = train_ppo_v2.parse_args([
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
                '--export-loss-reports', '1',
                '--save-dir', str(tmp_dir),
                '--resume',
                '--device', 'cpu',
                '--seed', '123',
            ])
            train_ppo_v2.train(args2)
            rows = [
                json.loads(l)
                for l in (tmp_dir / 'metrics.jsonl').read_text(encoding='utf-8').splitlines()
                if l.strip()
            ]
            self.assertEqual([r['update'] for r in rows], [1, 2, 3])
            self.assertTrue(all(math.isfinite(r['pg_loss']) and math.isfinite(r['vf_loss']) for r in rows))
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_ailisaiya_huitian_218(self):
        import ladder
        aili = ladder.load('爱丽赛亚', skills=(3699, 3700, 3701, 218))
        foe = ladder.load('爱丽赛亚', skills=(3699, 3700, 3701, 218))
        g = ladder.LadderGame([[aili], [foe]], seed=42)
        u = g.battle.teams[0].front
        expected_heal = u.maximum // 2
        u.hp = 100
        g.step('m3', 'm3')
        u_after = g.battle.teams[0].front
        self.assertEqual(u_after.hp, min(u_after.maximum, 100 + expected_heal))

    def test_batch84_reward_shaping_and_defaults(self):
        # 1) 验证 Stage 1.5 默认超参
        defaults = train_ppo_v2.parse_args([])
        self.assertEqual(defaults.rollout_steps, 128)
        self.assertAlmostEqual(defaults.gamma, 0.995)
        self.assertAlmostEqual(defaults.gae_lambda, 0.95)
        self.assertAlmostEqual(defaults.ent_start, 0.02)
        self.assertAlmostEqual(defaults.ent_end, 0.01)
        self.assertAlmostEqual(defaults.shaping_coef, 0.03)
        self.assertAlmostEqual(defaults.coach_prob, 0.45)
        self.assertAlmostEqual(defaults.pfsp_prob, 0.30)
        self.assertEqual(defaults.eval_games, 32)

        # 2) 连续 3 回合复读同一变化技且对手未掉血/未吃控 -> 触发 -stall_penalty
        env = LadderBattleEnv(
            mode='meta_teams',
            team_pool=self.pool,
            max_turns=40,
            shaping_coef=0.03,
            stall_penalty=0.015,
            boost_risk_coef=0.008,
            seed=42,
        )
        t_pair = [
            {'name': '爱丽赛亚', 'skills': [3699, 3700, 3701, 218]},
            {'name': '雾影灵仙'},
            {'name': '赤翼牦牛'},
            {'name': '织魇帅帅'},
            {'name': '阿努拉尼'},
            {'name': '晨曦凯露儿'},
        ]
        env.reset(seed=42, team0=t_pair, team1=t_pair)
        # 双方满血连续复读 218 回天（m3）：第 3 回合必须扣 stall_penalty，且无单纯回血正分
        env.game.battle.teams[0].front.hp = 200
        env.game.battle.teams[1].front.hp = env.game.battle.teams[1].front.maximum
        _, _, _, (r1, _), _, _ = env.step('m3', 'm3')
        self.assertAlmostEqual(r1, 0.0, places=6)
        _, _, _, (r2, _), _, _ = env.step('m3', 'm3')
        self.assertAlmostEqual(r2, 0.0, places=6)
        _, _, _, (r3, _), _, _ = env.step('m3', 'm3')
        self.assertLessEqual(r3, -0.015 + 1e-6)

        # 3) 敌方正强化 >= +3 -> 产生负风险 shaping 信号
        env.reset(seed=43, team0=t_pair, team1=t_pair)
        env.game.battle.teams[1].front.stages['魔攻'] = 4
        _, _, _, (r_boost, _), _, _ = env.step('m3', 'm3')
        self.assertLessEqual(r_boost, -0.008 * 2 + 1e-6)

    def test_evaluate_vs_bot_v2_error_isolation(self):
        class _BoomOnceBot:
            def __init__(self, seed: int = 0):
                self.calls = 0

            def select_action(self, game, side: int, legal_cmds: list[str]) -> int:
                self.calls += 1
                if self.calls == 1:
                    raise ValueError('无有效异常结算')
                from ai_v2.obs_v2 import action_to_idx
                return action_to_idx(legal_cmds[0])

        tmp_dir = Path(tempfile.mkdtemp(prefix='roco_eval_iso_'))
        try:
            err_log = tmp_dir / 'ep_errs.log'
            model = UniversalBattleAC(hidden_dim=64)
            w, d, t = train_ppo_v2.evaluate_vs_bot_v2(
                model,
                _BoomOnceBot,
                games=3,
                mode='meta_teams',
                max_turns=25,
                device='cpu',
                seed=19,
                tag='iso_test',
                err_log_path=err_log,
            )
            self.assertTrue(model.training)
            self.assertTrue(math.isfinite(w) and math.isfinite(d) and math.isfinite(t))
            self.assertTrue(err_log.is_file())
            rows = [json.loads(l) for l in err_log.read_text(encoding='utf-8').splitlines() if l.strip()]
            self.assertEqual(len(rows), 1)
            self.assertIn('无有效异常结算', rows[0]['error'])
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_colab_notebook_v2_valid(self):
        ai_v2_dir = Path(__file__).resolve().parent / 'ai_v2'
        for py_file in sorted(ai_v2_dir.glob('*.py')):
            py_compile.compile(str(py_file), doraise=True)
        nb = json.loads((ai_v2_dir / 'colab_train_v2.ipynb').read_text(encoding='utf-8'))
        self.assertEqual(nb.get('nbformat'), 4)
        self.assertGreaterEqual(len(nb.get('cells', [])), 6)


if __name__ == '__main__':
    unittest.main()
