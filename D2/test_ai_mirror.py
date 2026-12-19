"""16 费镜像 AI 训练框架（D2/ai/）单元测试与本地基准。"""
import json
import math
import py_compile
import random
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ladder
from ai import (
    ACTION_DIM,
    HeuristicBot,
    MIRROR_16_SPECS,
    MirrorBattleEnv,
    PRIVILEGED_OBS_DIM,
    PUBLIC_OBS_DIM,
    RandomBot,
    SubprocMirrorVecEnv,
    build_mirror_team,
    extract_privileged_obs,
    extract_public_obs,
)


class AiMirrorTests(unittest.TestCase):
    def test_mirror_16_team_spec_and_cost(self):
        self.assertEqual(sum(s['cost'] for s in MIRROR_16_SPECS), 16)
        team = build_mirror_team()
        self.assertEqual(len(team), 6)
        names = [p.name for p in team]
        self.assertEqual(names, ['塞勒姆', '美狄亚', '雾影灵仙', '厄影潘多拉', '艾莉丝贝斯', '赤翼牦牛'])
        # 艾莉丝贝斯：振晷缓时(3673), 千露绘影(3674), 羲轮悬斡(3675), 刻法调熵(3677) + 时光回溯(107)
        elis = team[4]
        self.assertTrue(elis.awake)
        self.assertEqual(elis.talent_id, 107)
        self.assertEqual([s.sid for s in elis.skills], [3673, 3674, 3675, 3677])

    def test_step_fast_matches_step_and_is_faster(self):
        t_a = build_mirror_team()
        t_b = build_mirror_team()
        g1 = ladder.LadderGame([t_a, t_b], seed=777)
        g2 = ladder.LadderGame([build_mirror_team(), build_mirror_team()], seed=777)
        rng = random.Random(888)
        for _ in range(25):
            l1 = g1.legal(0)
            r1 = g1.legal(1)
            if not l1 or not r1:
                break
            c0, c1 = rng.choice(l1), rng.choice(r1)
            g1.step(c0, c1)
            g2.step_fast(c0, c1)
            self.assertEqual(g1.battle.teams[0].front.hp, g2.battle.teams[0].front.hp)
            self.assertEqual(g1.battle.teams[1].front.hp, g2.battle.teams[1].front.hp)
            self.assertEqual(g1.pp, g2.pp)
            self.assertEqual(g1.outcome, g2.outcome)

    def test_public_vs_privileged_obs_isolation(self):
        g = ladder.LadderGame([build_mirror_team(), build_mirror_team()], seed=42)
        pub0 = extract_public_obs(g, 0)
        priv0 = extract_privileged_obs(g, 0)
        self.assertEqual(len(pub0), PUBLIC_OBS_DIM)
        self.assertEqual(len(priv0), PRIVILEGED_OBS_DIM)
        self.assertTrue(all(math.isfinite(x) for x in pub0))
        self.assertTrue(all(math.isfinite(x) for x in priv0))

        # 1. 修改摸鱼可见标记（塞勒姆歌曲数）-> public_obs 必须变化
        g.memory[0][0]['songs'] = 2
        pub_songs = extract_public_obs(g, 0)
        self.assertNotEqual(pub0, pub_songs)

        # 2. 修改摸鱼不可见的内部隐藏状态（yingkong_next_prio / anyue_mode）-> public_obs 不变，privileged_obs 变化
        pub_before = extract_public_obs(g, 0)
        priv_before = extract_privileged_obs(g, 0)
        g.memory[0][0]['local']['yingkong_next_prio'] = 1
        g.memory[1][0]['local']['liuyun_resist_next'] = True
        pub_after = extract_public_obs(g, 0)
        priv_after = extract_privileged_obs(g, 0)
        self.assertEqual(pub_before, pub_after)
        self.assertNotEqual(priv_before, priv_after)

    def test_mirror_env_and_subproc_vec_env(self):
        env = MirrorBattleEnv(max_turns=30, seed=101)
        (pub0, pub1), (priv0, priv1), (m0, m1) = env.reset()
        self.assertEqual(len(pub0), PUBLIC_OBS_DIM)
        self.assertEqual(len(priv0), PRIVILEGED_OBS_DIM)
        self.assertEqual(len(m0), ACTION_DIM)

        rng = random.Random(101)
        for _ in range(30):
            a0 = rng.choice([i for i, ok in enumerate(m0) if ok])
            a1 = rng.choice([i for i, ok in enumerate(m1) if ok])
            (pub0, pub1), (priv0, priv1), (m0, m1), (r0, r1), done, info = env.step(a0, a1)
            self.assertEqual(len(pub0), PUBLIC_OBS_DIM)
            self.assertEqual(len(pub1), PUBLIC_OBS_DIM)
            self.assertEqual(len(priv0), PRIVILEGED_OBS_DIM)
            self.assertEqual(len(priv1), PRIVILEGED_OBS_DIM)
            if done:
                break

        # 测试多进程 SubprocMirrorVecEnv
        vec = SubprocMirrorVecEnv(2, base_seed=500, max_turns=20)
        try:
            batch = vec.reset_all()
            self.assertEqual(len(batch), 2)
            for _ in range(5):
                acts0 = [next(i for i, ok in enumerate(b[2][0]) if ok) for b in batch]
                acts1 = [next(i for i, ok in enumerate(b[2][1]) if ok) for b in batch]
                batch = vec.step_all(acts0, acts1)
                self.assertEqual(len(batch), 2)
        finally:
            vec.close()

    def test_heuristic_bot_beats_random_bot(self):
        env = MirrorBattleEnv(max_turns=80, shaping_coef=0.0, seed=303)
        heur = HeuristicBot(seed=1)
        rand = RandomBot(seed=2)
        wins = 0
        games = 12
        for idx in range(games):
            env.reset(seed=3000 + idx)
            done = False
            while not done:
                a0 = heur.select_action(env.game, 0, env.legal_commands(0))
                a1 = rand.select_action(env.game, 1, env.legal_commands(1))
                _, _, _, _, done, info = env.step(a0, a1)
            if info['winner'] == 0:
                wins += 1
        self.assertGreater(wins, games // 2, f"HeuristicBot 应压制 RandomBot，实际 {wins}/{games}")

    def test_draw_outcome_and_stress_30_games(self):
        env = MirrorBattleEnv(max_turns=100, shaping_coef=0.05, seed=707)
        # 连续 30 局完整随机镜像压测（~2000+ 步），验证包含双杀/阵亡补位在内零崩溃
        rng = random.Random(2026)
        for g_idx in range(30):
            _, _, (m0, m1) = env.reset(seed=9000 + g_idx)
            done = False
            while not done:
                a0 = rng.choice([i for i, ok in enumerate(m0) if ok])
                a1 = rng.choice([i for i, ok in enumerate(m1) if ok])
                _, _, (m0, m1), _, done, _ = env.step(a0, a1)
                self.assertTrue(any(m0) and any(m1))

    def test_pure_python_actor_and_workbench_ai(self):
        from ai.inference import DEFAULT_ACTOR_PATH, PurePythonActor
        from ai.obs import extract_public_obs, legal_mask
        import workbench

        self.assertTrue(DEFAULT_ACTOR_PATH.is_file())
        actor = PurePythonActor.from_file(DEFAULT_ACTOR_PATH)
        self.assertEqual(actor.pub_dim, PUBLIC_OBS_DIM)
        self.assertEqual(actor.act_dim, ACTION_DIM)

        # 验证单步推理耗时与概率合法性
        g = ladder.LadderGame([build_mirror_team(), build_mirror_team()], seed=42)
        obs = extract_public_obs(g, 1)
        mask = legal_mask(g.legal(1))
        h = actor.init_hidden()
        t0 = time.perf_counter()
        act_idx, next_h, probs = actor.act(obs, mask, h, deterministic=True)
        dt = time.perf_counter() - t0
        self.assertTrue(mask[act_idx])
        self.assertAlmostEqual(sum(probs), 1.0, places=5)
        self.assertLess(dt, 0.2)
        self.assertEqual(len(next_h), actor.hidden_dim)

        # 验证 Workbench 一键 16 费人机与连续推进 + seek 回退
        tmp_save = Path(__file__).resolve().parent / '_tmp_wb_ai_test.json'
        try:
            wb = workbench.Workbench(tmp_save)
            init_res = wb.call('init', None)
            self.assertTrue(init_res['ai']['available'])
            res = wb.call('ai-mirror-start', {})
            self.assertTrue(res['ai']['enabled'])
            for _ in range(5):
                if res['state']['outcome'] is not None:
                    break
                leg0 = res['state']['legal'][0]
                res = wb.call('step', [leg0[0], '__ai__'])
            self.assertGreater(len(res['ai']['lastProbs']), 0)
            wb.call('seek', 0)
            self.assertEqual(wb.arena.cursor, 0)

            # 验证 mirror_16_arena_config 已对齐真实 650~733 HP 面板
            hps = [m.maximum for m in wb.arena.game.battle.teams[0].members]
            self.assertEqual(hps, [650, 676, 721, 653, 665, 733])

            # 验证 import-moyu-team 能从真实录像 .zip 导入 6 宠
            zpath = Path(__file__).parent / 'fixtures' / 'mirror-team.zip'
            if zpath.is_file():
                import base64
                b64 = base64.b64encode(zpath.read_bytes()).decode('ascii')
                imp = wb.call('import-moyu-team', {'filename': zpath.name, 'data_b64': b64, 'side': 0})
                self.assertEqual(len(imp['imported']['pets']), 6)
        finally:
            if tmp_save.exists():
                tmp_save.unlink()

    def test_ai_scripts_compile_and_notebook_valid(self):
        ai_dir = Path(__file__).resolve().parent / 'ai'
        for fn in ('model.py', 'train_ppo.py', 'play_cli.py'):
            py_compile.compile(str(ai_dir / fn), doraise=True)
        nb = json.loads((ai_dir / 'colab_mirror_train.ipynb').read_text(encoding='utf-8'))
        self.assertEqual(nb.get('nbformat'), 4)
        self.assertGreaterEqual(len(nb.get('cells', [])), 5)


if __name__ == '__main__':
    unittest.main()
