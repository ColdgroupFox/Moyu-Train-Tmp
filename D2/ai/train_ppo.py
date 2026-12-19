"""Recurrent Masked PPO + 非对称 Critic + PFSP 历史池训练脚本（支持 Colab Pro 断点续训）。"""
import argparse
import copy
import json
import random
from pathlib import Path
import sys
import time

D2_DIR = Path(__file__).resolve().parent.parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import numpy as np
import torch
import torch.nn as nn

from ai.bots import HeuristicBot, RandomBot
from ai.env import MirrorBattleEnv, SubprocMirrorVecEnv
from ai.model import MirrorRecurrentAC
from ai.obs import ACTION_DIM, PRIVILEGED_OBS_DIM, PUBLIC_OBS_DIM


def _compute_gae(rewards, values, dones, last_value, gamma=0.995, lam=0.95):
    T, B = rewards.shape
    adv = torch.zeros_like(rewards)
    gae = torch.zeros(B, device=rewards.device)
    for t in reversed(range(T)):
        next_val = last_value if t == T - 1 else values[t + 1]
        non_term = 1.0 - dones[t]
        delta = rewards[t] + gamma * next_val * non_term - values[t]
        gae = delta + gamma * lam * non_term * gae
        adv[t] = gae
    returns = adv + values
    return adv, returns


@torch.no_grad()
def evaluate_vs_bot(actor: MirrorRecurrentAC, bot_cls, games: int = 20, device: str = 'cpu', seed: int = 999):
    actor.eval()
    env = MirrorBattleEnv(max_turns=100, shaping_coef=0.0, seed=seed)
    bot = bot_cls(seed=seed + 1)
    wins = 0
    draws = 0
    total_turns = 0
    for g_idx in range(games):
        (pub0, _), (priv0, _), (m0, _) = env.reset(seed=seed + g_idx * 17)
        h = actor.init_hidden(1, device=device)
        done = False
        while not done:
            obs_t = torch.tensor(pub0, dtype=torch.float32, device=device).unsqueeze(0)
            mask_t = torch.tensor(m0, dtype=torch.bool, device=device).unsqueeze(0)
            act0, _, _, h, _ = actor.act(obs_t, None, mask_t, h, deterministic=True)
            a0 = int(act0.item())
            a1 = bot.select_action(env.game, 1, env.legal_commands(1))
            (pub0, _), _, (m0, _), _, done, info = env.step(a0, a1)
        total_turns += info['turn']
        if info['winner'] == 0:
            wins += 1
        elif info['winner'] == -1:
            draws += 1
    actor.train()
    return wins / max(1, games), draws / max(1, games), total_turns / max(1, games)


def train(args):
    device = torch.device(args.device if torch.cuda.is_available() or args.device == 'cpu' else 'cpu')
    save_dir = Path(args.save_dir)
    pool_dir = save_dir / 'pool'
    save_dir.mkdir(parents=True, exist_ok=True)
    pool_dir.mkdir(parents=True, exist_ok=True)

    model = MirrorRecurrentAC(PUBLIC_OBS_DIM, PRIVILEGED_OBS_DIM, ACTION_DIM, args.hidden_dim).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr, eps=1e-5)

    start_update = 1
    pool_paths: list[Path] = sorted(pool_dir.glob('snap_*.pt'))
    latest_path = save_dir / 'latest.pt'
    if args.resume and latest_path.exists():
        ckpt = torch.load(latest_path, map_location=device, weights_only=False)
        model.load_state_dict(ckpt['model'])
        optimizer.load_state_dict(ckpt['optimizer'])
        start_update = int(ckpt.get('update', 0)) + 1
        print(f"[Resume] Loaded {latest_path} at update {start_update - 1}", flush=True)

    opp_model = copy.deepcopy(model).to(device)
    opp_model.eval()
    rng = random.Random(args.seed)

    vec = SubprocMirrorVecEnv(
        args.num_envs,
        base_seed=args.seed,
        max_turns=100,
        shaping_coef=args.shaping_coef,
        jitter_pct=args.jitter_pct,
        shuffle_lead=args.shuffle_lead,
    )

    try:
        batch = vec.reset_all()
        pub0 = np.array([b[0][0] for b in batch], dtype=np.float32)
        priv0 = np.array([b[1][0] for b in batch], dtype=np.float32)
        mask0 = np.array([b[2][0] for b in batch], dtype=bool)
        pub1 = np.array([b[0][1] for b in batch], dtype=np.float32)
        mask1 = np.array([b[2][1] for b in batch], dtype=bool)

        h0 = model.init_hidden(args.num_envs, device=device)
        h1 = opp_model.init_hidden(args.num_envs, device=device)
        h0_init = h0.clone()

        for update in range(start_update, args.total_updates + 1):
            t_start = time.perf_counter()
            frac = 1.0 - (update - 1) / max(1, args.total_updates)
            ent_coef = args.ent_end + (args.ent_start - args.ent_end) * max(0.0, frac)
            shaping = args.shaping_coef * max(0.0, frac)
            vec.set_shaping(shaping)

            # 采样对手快照（最新 / PFSP 历史池）
            if pool_paths and rng.random() < 0.5:
                snap = rng.choice(pool_paths[-12:])
                opp_model.load_state_dict(torch.load(snap, map_location=device, weights_only=False))
            else:
                opp_model.load_state_dict(model.state_dict())
            opp_model.eval()

            T, B = args.rollout_steps, args.num_envs
            obs_buf = torch.zeros((T, B, PUBLIC_OBS_DIM), dtype=torch.float32, device=device)
            priv_buf = torch.zeros((T, B, PRIVILEGED_OBS_DIM), dtype=torch.float32, device=device)
            mask_buf = torch.zeros((T, B, ACTION_DIM), dtype=torch.bool, device=device)
            act_buf = torch.zeros((T, B), dtype=torch.long, device=device)
            logp_buf = torch.zeros((T, B), dtype=torch.float32, device=device)
            val_buf = torch.zeros((T, B), dtype=torch.float32, device=device)
            rew_buf = torch.zeros((T, B), dtype=torch.float32, device=device)
            done_buf = torch.zeros((T, B), dtype=torch.float32, device=device)

            h0_start = h0.detach().clone()
            ep_wins, ep_cnt, ep_turns = 0, 0, 0

            for t in range(T):
                o0_t = torch.from_numpy(pub0).to(device)
                p0_t = torch.from_numpy(priv0).to(device)
                m0_t = torch.from_numpy(mask0).to(device)
                o1_t = torch.from_numpy(pub1).to(device)
                m1_t = torch.from_numpy(mask1).to(device)

                a0, lp0, v0, h0, _ = model.act(o0_t, p0_t, m0_t, h0)
                a1, _, _, h1, _ = opp_model.act(o1_t, None, m1_t, h1)

                obs_buf[t] = o0_t
                priv_buf[t] = p0_t
                mask_buf[t] = m0_t
                act_buf[t] = a0
                logp_buf[t] = lp0
                val_buf[t] = v0

                results = vec.step_all(a0.cpu().numpy(), a1.cpu().numpy())
                for i, (pb, pv, ms, rws, dn, ep_info) in enumerate(results):
                    rew_buf[t, i] = rws[0]
                    done_buf[t, i] = 1.0 if dn else 0.0
                    pub0[i], priv0[i], mask0[i] = pb[0], pv[0], ms[0]
                    pub1[i], mask1[i] = pb[1], ms[1]
                    if dn:
                        h0[:, i, :] = 0.0
                        h1[:, i, :] = 0.0
                        if ep_info:
                            ep_cnt += 1
                            ep_turns += ep_info['turn']
                            if ep_info['winner'] == 0:
                                ep_wins += 1

            with torch.no_grad():
                o0_last = torch.from_numpy(pub0).to(device)
                p0_last = torch.from_numpy(priv0).to(device)
                m0_last = torch.from_numpy(mask0).to(device)
                _, _, last_val, _, _ = model.act(o0_last, p0_last, m0_last, h0)
                adv, ret = _compute_gae(rew_buf, val_buf, done_buf, last_val)
                adv = (adv - adv.mean()) / (adv.std() + 1e-8)

            # PPO 更新（按环境切分 minibatch 保持时序完整）
            done_bool = done_buf > 0.5
            mb_size = max(1, B // args.num_minibatches)
            pg_losses, vf_losses, ent_vals = [], [], []
            for _ in range(args.ppo_epochs):
                perm = torch.randperm(B, device=device)
                for start in range(0, B, mb_size):
                    idx = perm[start : start + mb_size]
                    new_lp, ent, new_val = model.evaluate_sequences(
                        obs_buf[:, idx],
                        priv_buf[:, idx],
                        mask_buf[:, idx],
                        act_buf[:, idx],
                        done_bool[:, idx],
                        h0_start[:, idx],
                    )
                    ratio = torch.exp(new_lp - logp_buf[:, idx])
                    mb_adv = adv[:, idx]
                    s1 = ratio * mb_adv
                    s2 = torch.clamp(ratio, 1.0 - args.clip_coef, 1.0 + args.clip_coef) * mb_adv
                    pg_loss = -torch.min(s1, s2).mean()
                    vf_loss = 0.5 * ((new_val - ret[:, idx]) ** 2).mean()
                    ent_loss = ent.mean()
                    loss = pg_loss + args.vf_coef * vf_loss - ent_coef * ent_loss

                    optimizer.zero_grad()
                    loss.backward()
                    nn.utils.clip_grad_norm_(model.parameters(), 0.5)
                    optimizer.step()

                    pg_losses.append(float(pg_loss.item()))
                    vf_losses.append(float(vf_loss.item()))
                    ent_vals.append(float(ent_loss.item()))

            dt = time.perf_counter() - t_start
            sps = (T * B) / max(1e-6, dt)
            win_r = ep_wins / max(1, ep_cnt)
            avg_t = ep_turns / max(1, ep_cnt)
            log_row = {
                'update': update,
                'sps': round(sps, 1),
                'pg_loss': round(float(np.mean(pg_losses)), 4),
                'vf_loss': round(float(np.mean(vf_losses)), 4),
                'entropy': round(float(np.mean(ent_vals)), 4),
                'self_win': round(win_r, 3),
                'avg_turn': round(avg_t, 1),
            }

            if update % args.pool_interval == 0:
                snap_p = pool_dir / f'snap_{update:06d}.pt'
                torch.save(model.state_dict(), snap_p)
                pool_paths.append(snap_p)

            if update % args.eval_interval == 0 or update == args.total_updates:
                w_rand, _, t_rand = evaluate_vs_bot(model, RandomBot, games=16, device=str(device), seed=args.seed + update)
                w_heur, _, t_heur = evaluate_vs_bot(model, HeuristicBot, games=16, device=str(device), seed=args.seed + update + 500)
                log_row['vs_random'] = round(w_rand, 3)
                log_row['vs_heuristic'] = round(w_heur, 3)
                log_row['eval_turns'] = round(t_heur, 1)

                torch.save({'model': model.state_dict(), 'optimizer': optimizer.state_dict(), 'update': update}, latest_path)
                model.export_actor_state(str(save_dir / 'actor_latest.pt'))

            with (save_dir / 'metrics.jsonl').open('a', encoding='utf-8') as fh:
                fh.write(json.dumps(log_row, ensure_ascii=False) + '\n')
            print(log_row, flush=True)
    finally:
        vec.close()


def parse_args():
    p = argparse.ArgumentParser(description='16 费镜像局 Recurrent Masked PPO 训练器')
    p.add_argument('--num-envs', type=int, default=8)
    p.add_argument('--rollout-steps', type=int, default=64)
    p.add_argument('--total-updates', type=int, default=500)
    p.add_argument('--num-minibatches', type=int, default=4)
    p.add_argument('--ppo-epochs', type=int, default=4)
    p.add_argument('--hidden-dim', type=int, default=256)
    p.add_argument('--lr', type=float, default=3e-4)
    p.add_argument('--clip-coef', type=float, default=0.2)
    p.add_argument('--vf-coef', type=float, default=0.5)
    p.add_argument('--ent-start', type=float, default=0.015)
    p.add_argument('--ent-end', type=float, default=0.005)
    p.add_argument('--shaping-coef', type=float, default=0.05)
    p.add_argument('--jitter-pct', type=float, default=0.03)
    p.add_argument('--shuffle-lead', action='store_true')
    p.add_argument('--pool-interval', type=int, default=10)
    p.add_argument('--eval-interval', type=int, default=20)
    p.add_argument('--save-dir', type=str, default='D2/ai/checkpoints')
    p.add_argument('--resume', action='store_true')
    p.add_argument('--device', type=str, default='cuda')
    p.add_argument('--seed', type=int, default=42)
    return p.parse_args()


if __name__ == '__main__':
    train(parse_args())
