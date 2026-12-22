"""Stage 1 通用多宠 Recurrent Masked PPO 训练脚本（课程宠池 + 教官/PFSP/自对弈混合对手池）。"""
import argparse
import copy
import json
from pathlib import Path
import random
import sys
import time
import traceback

D2_DIR = Path(__file__).resolve().parent.parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import numpy as np
import torch
import torch.nn as nn

from ai_v2.bots_v2 import HeuristicBotV2, RandomBotV2
from ai_v2.env_v2 import LadderBattleEnv, SubprocLadderVecEnv
from ai_v2.model_v2 import (
    UniversalBattleAC,
    collate_public_obs,
    slice_public_obs,
    stack_public_obs_seq,
)
from ai_v2.obs_v2 import ACTION_DIM, PRIVILEGED_OBS_DIM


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
    return adv, adv + values


def _pick_mode(pool_mode: str, rng: random.Random, meta_pool_ratio: float = 0.2) -> str:
    if pool_mode == 'curriculum':
        return 'meta_pool' if rng.random() < meta_pool_ratio else 'meta_teams'
    return pool_mode


@torch.no_grad()
def evaluate_vs_bot_v2(
    actor: UniversalBattleAC,
    bot_cls,
    *,
    games: int = 16,
    mode: str = 'meta_teams',
    max_turns: int = 100,
    device: str = 'cpu',
    seed: int = 999,
    loss_report_dir: Path | None = None,
    max_loss_reports: int = 0,
    tag: str = 'eval',
    err_log_path: Path | None = None,
):
    actor.eval()
    record = bool(loss_report_dir is not None and max_loss_reports > 0)
    env = LadderBattleEnv(mode=mode, max_turns=max_turns, shaping_coef=0.0, record_log=record, seed=seed)
    bot = bot_cls(seed=seed + 1)
    wins = 0
    draws = 0
    total_turns = 0
    completed = 0
    eval_errs = 0
    exported = 0

    if record:
        loss_report_dir.mkdir(parents=True, exist_ok=True)

    try:
        for g_idx in range(games):
            g_seed = seed + g_idx * 31
            try:
                (pub0, _), _, (m0, _) = env.reset(seed=g_seed)
                h = actor.init_hidden(1, device=device)
                done = False
                info = {'turn': 0, 'winner': -1}
                while not done:
                    obs_t = collate_public_obs([pub0], device=device)
                    mask_t = torch.tensor([m0], dtype=torch.bool, device=device)
                    act0, _, _, h, _ = actor.act(obs_t, None, mask_t, h, deterministic=True)
                    a0 = int(act0.item())
                    a1 = bot.select_action(env.game, 1, env.legal_commands(1))
                    (pub0, _), _, (m0, _), _, done, info = env.step(a0, a1)
                completed += 1
                total_turns += info['turn']
                if info['winner'] == 0:
                    wins += 1
                elif info['winner'] == -1:
                    draws += 1
                elif record and exported < max_loss_reports:
                    exported += 1
                    out_p = loss_report_dir / f'{tag}_loss_{exported:02d}.md'
                    out_p.write_text(env.format_battle_report_md(), encoding='utf-8')
            except Exception as exc:
                eval_errs += 1
                report = {
                    'stage': 'eval',
                    'tag': tag,
                    'game_idx': g_idx,
                    'seed': env.current_seed,
                    'mode': env.mode,
                    'team0': env.matchup_meta.get('team0', {}).get('names', []),
                    'team1': env.matchup_meta.get('team1', {}).get('names', []),
                    'recent_cmds': list(env.recent_cmds[-20:]),
                    'error': f'{type(exc).__name__}: {exc}',
                    'traceback': traceback.format_exc(),
                }
                if err_log_path is not None:
                    err_log_path.parent.mkdir(parents=True, exist_ok=True)
                    with err_log_path.open('a', encoding='utf-8') as efh:
                        efh.write(json.dumps(report, ensure_ascii=False) + '\n')
                print(
                    f'[EvalWarn] {tag} game={g_idx} skipped due to {type(exc).__name__}: {exc}',
                    flush=True,
                )
                continue
    finally:
        actor.train()

    if completed == 0:
        return 0.0, 0.0, 0.0
    return wins / completed, draws / completed, total_turns / completed


def _sample_pfsp_snapshot(pool_paths: list[Path], pool_stats: dict, rng: random.Random) -> Path:
    """按 PFSP 逆胜率 + 偏重近期快照加权采样历史对手。"""
    cands = pool_paths[-16:]
    weights = []
    n = len(cands)
    for idx, p in enumerate(cands):
        st = pool_stats.get(p.name, {'w': 1.0, 'n': 2.0})
        win_rate = st['w'] / max(1.0, st['n'])
        recency = 0.5 + 0.5 * ((idx + 1) / n)
        # 对我们胜率越低（或尚未交手）的对手权重越高
        w = max(0.05, (1.0 - win_rate) ** 1.5) * recency
        weights.append(w)
    return rng.choices(cands, weights=weights, k=1)[0]


def _load_bc_demos(path: Path, device: torch.device) -> tuple[dict, dict | None, dict]:
    """加载 extract_human_demos.py 产出的 human_demos.npz。"""
    data = np.load(str(path), allow_pickle=False)
    meta = json.loads(str(data['meta_json'])) if 'meta_json' in data else {}

    def _split(prefix: str) -> dict | None:
        if f'{prefix}_action' not in data:
            return None
        obs = {}
        for k in data.files:
            if not k.startswith(f'{prefix}_'):
                continue
            name = k[len(prefix) + 1:]
            if name in ('mask', 'action', 'weight'):
                continue
            arr = data[k]
            dtype = torch.long if name.endswith('_ids') else torch.float32
            obs[name] = torch.from_numpy(arr).to(device=device, dtype=dtype)
        return {
            'obs': obs,
            'mask': torch.from_numpy(data[f'{prefix}_mask']).to(device=device, dtype=torch.bool),
            'action': torch.from_numpy(data[f'{prefix}_action']).to(device=device, dtype=torch.long),
            'weight': torch.from_numpy(data[f'{prefix}_weight']).to(device=device, dtype=torch.float32),
        }

    train_split = _split('train')
    val_split = _split('val')
    if train_split is None:
        raise ValueError(f'{path} 缺少 train_* 样本')
    return train_split, val_split, meta


def _slice_bc_batch(split: dict, idx: torch.Tensor) -> tuple[dict, torch.Tensor, torch.Tensor, torch.Tensor]:
    obs = {k: v[idx] for k, v in split['obs'].items()}
    return obs, split['mask'][idx], split['action'][idx], split['weight'][idx]


@torch.no_grad()
def evaluate_bc_top1(model: UniversalBattleAC, val_split: dict | None, batch_size: int = 512) -> float | None:
    if val_split is None or val_split['action'].numel() == 0:
        return None
    was_training = model.training
    model.eval()
    try:
        n = int(val_split['action'].shape[0])
        correct = 0.0
        for start in range(0, n, batch_size):
            end = min(n, start + batch_size)
            idx = torch.arange(start, end, device=val_split['action'].device)
            obs_b, mask_b, act_b, _ = _slice_bc_batch(val_split, idx)
            _, acc = model.compute_bc_loss(obs_b, mask_b, act_b, weights=None, label_smoothing=0.0)
            correct += float(acc.item()) * (end - start)
        return correct / max(1, n)
    finally:
        if was_training:
            model.train()


def run_bc_pretrain(
    model: UniversalBattleAC,
    train_split: dict,
    val_split: dict | None,
    *,
    epochs: int = 12,
    batch_size: int = 256,
    lr: float = 1e-3,
    label_smoothing: float = 0.05,
    weight_decay: float = 1e-4,
    seed: int = 42,
) -> dict:
    """使用人类胜方演示执行 BC 预热（AdamW + 加权 masked CE + label smoothing）。"""
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    gen = torch.Generator(device=train_split['action'].device)
    gen.manual_seed(seed)
    n = int(train_split['action'].shape[0])
    last_loss = 0.0
    last_tr_acc = 0.0
    last_val_acc = None
    model.train()
    for ep in range(1, epochs + 1):
        perm = torch.randperm(n, generator=gen, device=train_split['action'].device)
        ep_loss, ep_acc, cnt = 0.0, 0.0, 0
        for start in range(0, n, batch_size):
            idx = perm[start : start + batch_size]
            obs_b, mask_b, act_b, w_b = _slice_bc_batch(train_split, idx)
            loss, acc = model.compute_bc_loss(
                obs_b, mask_b, act_b, weights=w_b, label_smoothing=label_smoothing,
            )
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            bs = int(idx.shape[0])
            ep_loss += float(loss.item()) * bs
            ep_acc += float(acc.item()) * bs
            cnt += bs
        last_loss = ep_loss / max(1, cnt)
        last_tr_acc = ep_acc / max(1, cnt)
        last_val_acc = evaluate_bc_top1(model, val_split)
        print(
            f'[BC] epoch={ep:02d}/{epochs:02d} loss={last_loss:.4f} '
            f'train_top1={last_tr_acc:.3f} val_top1={last_val_acc if last_val_acc is not None else "n/a"}',
            flush=True,
        )
    return {
        'bc_epochs': epochs,
        'bc_loss': round(last_loss, 4),
        'bc_train_top1': round(last_tr_acc, 4),
        'bc_val_top1': round(last_val_acc, 4) if last_val_acc is not None else None,
    }


def _save_best_heuristic(model: UniversalBattleAC, save_dir: Path, score: float, update: int) -> None:
    torch.save(
        {
            'model': model.state_dict(),
            'update': update,
            'vs_heuristic': score,
        },
        save_dir / 'best_heuristic.pt',
    )
    model.export_actor_bundle(save_dir / 'actor_best_heuristic.pt')


def train(args):
    device = torch.device(args.device if (args.device == 'cpu' or torch.cuda.is_available()) else 'cpu')
    save_dir = Path(args.save_dir)
    pool_dir = save_dir / 'pool'
    loss_dir = save_dir / 'loss_reports'
    save_dir.mkdir(parents=True, exist_ok=True)
    pool_dir.mkdir(parents=True, exist_ok=True)

    model = UniversalBattleAC(hidden_dim=args.hidden_dim).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr, eps=1e-5)

    bc_train, bc_val, bc_meta = (None, None, {})
    if args.bc_demos:
        bc_path = Path(args.bc_demos)
        if not bc_path.exists():
            raise FileNotFoundError(f'找不到 BC 演示文件: {bc_path}')
        bc_train, bc_val, bc_meta = _load_bc_demos(bc_path, device)
        print(
            f'[BC] Loaded {bc_path}: train={bc_train["action"].shape[0]} '
            f'val={bc_val["action"].shape[0] if bc_val else 0} meta={bc_meta}',
            flush=True,
        )

    start_update = 1
    best_heuristic = -1.0
    pool_paths: list[Path] = sorted(pool_dir.glob('snap_*.pt'))
    pool_stats: dict[str, dict[str, float]] = {}
    latest_path = save_dir / 'latest.pt'
    if args.resume and latest_path.exists():
        ckpt = torch.load(latest_path, map_location=device, weights_only=False)
        model.load_state_dict(ckpt['model'])
        optimizer.load_state_dict(ckpt['optimizer'])
        start_update = int(ckpt.get('update', 0)) + 1
        pool_stats = dict(ckpt.get('pool_stats', {}))
        best_heuristic = float(ckpt.get('best_heuristic', -1.0))
        print(f'[Resume] Loaded {latest_path} at update {start_update - 1} (best_heur={best_heuristic:.3f})', flush=True)

    # 非 resume 且提供 --bc-demos 时先执行 BC 预热并立即做基线评估
    if bc_train is not None and start_update == 1 and args.bc_pretrain_epochs > 0:
        bc_res = run_bc_pretrain(
            model,
            bc_train,
            bc_val,
            epochs=args.bc_pretrain_epochs,
            batch_size=args.bc_batch_size,
            lr=args.bc_lr,
            label_smoothing=args.bc_label_smoothing,
            weight_decay=args.bc_weight_decay,
            seed=args.seed,
        )
        torch.save({'model': model.state_dict(), 'bc_meta': bc_meta, 'bc_res': bc_res}, save_dir / 'bc_init.pt')
        err_log = save_dir / 'ep_errs.log'
        if args.eval_games > 0:
            w_rand, _, _ = evaluate_vs_bot_v2(
                model, RandomBotV2, games=args.eval_games, mode='meta_teams',
                max_turns=args.max_turns, device=str(device), seed=args.seed,
                tag='u000000_bc_rand', err_log_path=err_log,
            )
            w_heur, _, t_heur = evaluate_vs_bot_v2(
                model, HeuristicBotV2, games=args.eval_games, mode='meta_teams',
                max_turns=args.max_turns, device=str(device), seed=args.seed + 500,
                loss_report_dir=loss_dir, max_loss_reports=args.export_loss_reports,
                tag='u000000_bc', err_log_path=err_log,
            )
            bc_row = {
                'update': 0,
                'phase': 'bc_pretrain',
                **bc_res,
                'vs_random': round(w_rand, 3),
                'vs_heuristic': round(w_heur, 3),
                'eval_turns': round(t_heur, 1),
            }
            if bc_res.get('bc_val_top1') is not None:
                bc_row['human_top1'] = bc_res['bc_val_top1']
            if w_heur > best_heuristic:
                best_heuristic = w_heur
                _save_best_heuristic(model, save_dir, best_heuristic, 0)
            with (save_dir / 'metrics.jsonl').open('a', encoding='utf-8') as fh:
                fh.write(json.dumps(bc_row, ensure_ascii=False) + '\n')
            print(bc_row, flush=True)
        # 重置 PPO 优化器（避免 BC AdamW 状态污染）
        optimizer = torch.optim.Adam(model.parameters(), lr=args.lr, eps=1e-5)

    if args.total_updates <= 0:
        return

    opp_model = copy.deepcopy(model).to(device)
    opp_model.eval()
    rng = random.Random(args.seed)
    bc_n = int(bc_train['action'].shape[0]) if bc_train is not None else 0
    bc_aux_horizon = max(1, int(args.total_updates * 0.30))

    init_mode = 'meta_teams' if args.pool_mode == 'curriculum' else args.pool_mode
    vec = SubprocLadderVecEnv(
        args.num_envs,
        base_seed=args.seed,
        mode=init_mode,
        max_turns=args.max_turns,
        shaping_coef=args.shaping_coef,
        jitter_pct=args.jitter_pct,
        shuffle_lead=args.shuffle_lead,
    )

    try:
        batch = vec.reset_all()
        pub0_list = [b[0][0] for b in batch]
        priv0 = np.array([b[1][0] for b in batch], dtype=np.float32)
        mask0 = np.array([b[2][0] for b in batch], dtype=bool)
        pub1_list = [b[0][1] for b in batch]
        mask1 = np.array([b[2][1] for b in batch], dtype=bool)

        h0 = model.init_hidden(args.num_envs, device=device)
        h1 = opp_model.init_hidden(args.num_envs, device=device)

        for update in range(start_update, args.total_updates + 1):
            t_start = time.perf_counter()
            frac = 1.0 - (update - 1) / max(1, args.total_updates)
            ent_coef = args.ent_end + (args.ent_start - args.ent_end) * max(0.0, frac)
            shaping_horizon = max(1, int(args.total_updates * 0.6))
            shaping_frac = max(0.0, 1.0 - (update - 1) / shaping_horizon)
            shaping = args.shaping_coef * shaping_frac
            vec.set_shaping(shaping)

            # 课程宠池切换（curriculum 模式下混合 meta_teams 与 meta_pool 变阵）
            cur_mode = _pick_mode(args.pool_mode, rng, args.meta_pool_ratio)
            vec.set_mode(cur_mode)

            # 对手类型采样：coach (HeuristicBotV2) / PFSP 历史快照 / 最新自对弈
            r_opp = rng.random()
            selected_snap: Path | None = None
            if r_opp < args.coach_prob:
                opp_kind = 'coach'
            elif pool_paths and r_opp < args.coach_prob + args.pfsp_prob:
                opp_kind = 'pfsp'
                selected_snap = _sample_pfsp_snapshot(pool_paths, pool_stats, rng)
                opp_model.load_state_dict(torch.load(selected_snap, map_location=device, weights_only=False))
                opp_model.eval()
            else:
                opp_kind = 'self'
                opp_model.load_state_dict(model.state_dict())
                opp_model.eval()

            T, B = args.rollout_steps, args.num_envs
            obs_seq_steps: list[dict[str, torch.Tensor]] = []
            priv_buf = torch.zeros((T, B, PRIVILEGED_OBS_DIM), dtype=torch.float32, device=device)
            mask_buf = torch.zeros((T, B, ACTION_DIM), dtype=torch.bool, device=device)
            act_buf = torch.zeros((T, B), dtype=torch.long, device=device)
            logp_buf = torch.zeros((T, B), dtype=torch.float32, device=device)
            val_buf = torch.zeros((T, B), dtype=torch.float32, device=device)
            rew_buf = torch.zeros((T, B), dtype=torch.float32, device=device)
            done_buf = torch.zeros((T, B), dtype=torch.float32, device=device)

            h0_start = h0.detach().clone()
            ep_wins, ep_cnt, ep_turns, ep_errs = 0, 0, 0, 0

            for t in range(T):
                o0_t = collate_public_obs(pub0_list, device=device)
                p0_t = torch.from_numpy(priv0).to(device)
                m0_t = torch.from_numpy(mask0).to(device)

                a0, lp0, v0, h0, _ = model.act(o0_t, p0_t, m0_t, h0)

                if opp_kind == 'coach':
                    a1_list = [-1] * B
                else:
                    o1_t = collate_public_obs(pub1_list, device=device)
                    m1_t = torch.from_numpy(mask1).to(device)
                    a1, _, _, h1, _ = opp_model.act(o1_t, None, m1_t, h1)
                    a1_list = a1.cpu().numpy().tolist()

                obs_seq_steps.append(o0_t)
                priv_buf[t] = p0_t
                mask_buf[t] = m0_t
                act_buf[t] = a0
                logp_buf[t] = lp0
                val_buf[t] = v0

                results = vec.step_all(a0.cpu().numpy().tolist(), a1_list)
                for i, (pb, pv, ms, rws, dn, ep_info) in enumerate(results):
                    rew_buf[t, i] = rws[0]
                    done_buf[t, i] = 1.0 if dn else 0.0
                    pub0_list[i] = pb[0]
                    priv0[i] = pv[0]
                    mask0[i] = ms[0]
                    pub1_list[i] = pb[1]
                    mask1[i] = ms[1]
                    if dn:
                        h0[:, i, :] = 0.0
                        h1[:, i, :] = 0.0
                        if ep_info:
                            if 'error' in ep_info:
                                ep_errs += 1
                            else:
                                ep_cnt += 1
                                ep_turns += ep_info.get('turn', 0)
                                won = ep_info.get('winner') == 0
                                if won:
                                    ep_wins += 1
                                if selected_snap is not None:
                                    st = pool_stats.setdefault(selected_snap.name, {'w': 0.0, 'n': 0.0})
                                    st['n'] += 1.0
                                    if won:
                                        st['w'] += 1.0

            with torch.no_grad():
                o0_last = collate_public_obs(pub0_list, device=device)
                p0_last = torch.from_numpy(priv0).to(device)
                m0_last = torch.from_numpy(mask0).to(device)
                _, _, last_val, _, _ = model.act(o0_last, p0_last, m0_last, h0)
                adv, ret = _compute_gae(rew_buf, val_buf, done_buf, last_val, gamma=args.gamma, lam=args.gae_lambda)
                adv = (adv - adv.mean()) / (adv.std() + 1e-8)

            obs_seq = stack_public_obs_seq(obs_seq_steps)
            done_bool = done_buf > 0.5
            mb_size = max(1, B // args.num_minibatches)
            bc_aux_cur = 0.0
            if bc_train is not None and args.bc_aux_coef > 0.0 and update <= bc_aux_horizon:
                bc_aux_cur = args.bc_aux_coef * max(0.0, 1.0 - (update - 1) / bc_aux_horizon)

            pg_losses, vf_losses, ent_vals, bc_aux_vals = [], [], [], []
            for _ in range(args.ppo_epochs):
                perm = torch.randperm(B, device=device)
                for start in range(0, B, mb_size):
                    idx = perm[start : start + mb_size]
                    new_lp, ent, new_val = model.evaluate_sequences(
                        slice_public_obs(obs_seq, idx),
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

                    if bc_aux_cur > 0.0 and bc_n > 0:
                        b_sz = min(args.bc_batch_size, bc_n)
                        b_idx = torch.randint(0, bc_n, (b_sz,), device=device)
                        obs_b, mask_b, act_b, w_b = _slice_bc_batch(bc_train, b_idx)
                        aux_loss, _ = model.compute_bc_loss(
                            obs_b, mask_b, act_b, weights=w_b, label_smoothing=args.bc_label_smoothing,
                        )
                        loss = loss + bc_aux_cur * aux_loss
                        bc_aux_vals.append(float(aux_loss.item()))

                    optimizer.zero_grad()
                    loss.backward()
                    nn.utils.clip_grad_norm_(model.parameters(), 0.5)
                    optimizer.step()

                    pg_losses.append(float(pg_loss.item()))
                    vf_losses.append(float(vf_loss.item()))
                    ent_vals.append(float(ent_loss.item()))

            dt = time.perf_counter() - t_start
            sps = (T * B) / max(1e-6, dt)
            log_row = {
                'update': update,
                'mode': cur_mode,
                'opp': opp_kind,
                'sps': round(sps, 1),
                'pg_loss': round(float(np.mean(pg_losses)), 4),
                'vf_loss': round(float(np.mean(vf_losses)), 4),
                'entropy': round(float(np.mean(ent_vals)), 4),
                'bc_aux_coef': round(bc_aux_cur, 4),
                'ep_win': round(ep_wins / max(1, ep_cnt), 3),
                'ep_cnt': ep_cnt,
                'ep_errs': ep_errs,
                'avg_turn': round(ep_turns / max(1, ep_cnt), 1),
            }
            if bc_aux_vals:
                log_row['bc_aux_loss'] = round(float(np.mean(bc_aux_vals)), 4)

            if ep_errs > 0:
                err_reports = vec.get_error_reports()
                if err_reports:
                    with (save_dir / 'ep_errs.log').open('a', encoding='utf-8') as efh:
                        for rep in err_reports:
                            efh.write(json.dumps({'update': update, **rep}, ensure_ascii=False) + '\n')

            if update % args.pool_interval == 0:
                snap_p = pool_dir / f'snap_{update:06d}.pt'
                torch.save(model.state_dict(), snap_p)
                pool_paths.append(snap_p)

            if update % args.eval_interval == 0 or update == args.total_updates:
                err_log = save_dir / 'ep_errs.log'
                w_rand, _, _ = evaluate_vs_bot_v2(
                    model, RandomBotV2, games=args.eval_games, mode='meta_teams',
                    max_turns=args.max_turns, device=str(device), seed=args.seed + update,
                    tag=f'u{update:06d}_rand', err_log_path=err_log,
                )
                w_heur, _, t_heur = evaluate_vs_bot_v2(
                    model, HeuristicBotV2, games=args.eval_games, mode='meta_teams',
                    max_turns=args.max_turns, device=str(device), seed=args.seed + update + 500,
                    loss_report_dir=loss_dir, max_loss_reports=args.export_loss_reports,
                    tag=f'u{update:06d}', err_log_path=err_log,
                )
                log_row['vs_random'] = round(w_rand, 3)
                log_row['vs_heuristic'] = round(w_heur, 3)
                log_row['eval_turns'] = round(t_heur, 1)
                if bc_val is not None:
                    h_top1 = evaluate_bc_top1(model, bc_val)
                    if h_top1 is not None:
                        log_row['human_top1'] = round(h_top1, 4)

                if w_heur > best_heuristic:
                    best_heuristic = w_heur
                    _save_best_heuristic(model, save_dir, best_heuristic, update)

                torch.save(
                    {
                        'model': model.state_dict(),
                        'optimizer': optimizer.state_dict(),
                        'update': update,
                        'pool_stats': pool_stats,
                        'best_heuristic': best_heuristic,
                        'args': vars(args),
                    },
                    latest_path,
                )
                model.export_actor_bundle(save_dir / 'actor_latest.pt')

            with (save_dir / 'metrics.jsonl').open('a', encoding='utf-8') as fh:
                fh.write(json.dumps(log_row, ensure_ascii=False) + '\n')
            print(log_row, flush=True)
    finally:
        vec.close()


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Stage 1 通用多宠 16 费 Recurrent Masked PPO 训练器')
    p.add_argument('--pool-mode', choices=('meta_teams', 'meta_pool', 'full_pool', 'curriculum'), default='curriculum')
    p.add_argument('--meta-pool-ratio', type=float, default=0.20)
    p.add_argument('--coach-prob', type=float, default=0.45)
    p.add_argument('--pfsp-prob', type=float, default=0.30)
    p.add_argument('--num-envs', type=int, default=8)
    p.add_argument('--rollout-steps', type=int, default=128)
    p.add_argument('--total-updates', type=int, default=500)
    p.add_argument('--num-minibatches', type=int, default=4)
    p.add_argument('--ppo-epochs', type=int, default=4)
    p.add_argument('--gamma', type=float, default=0.995)
    p.add_argument('--gae-lambda', type=float, default=0.95)
    p.add_argument('--hidden-dim', type=int, default=256)
    p.add_argument('--lr', type=float, default=3e-4)
    p.add_argument('--clip-coef', type=float, default=0.2)
    p.add_argument('--vf-coef', type=float, default=0.5)
    p.add_argument('--ent-start', type=float, default=0.02)
    p.add_argument('--ent-end', type=float, default=0.01)
    p.add_argument('--shaping-coef', type=float, default=0.03)
    p.add_argument('--jitter-pct', type=float, default=0.02)
    p.add_argument('--shuffle-lead', action='store_true')
    p.add_argument('--max-turns', type=int, default=100)
    p.add_argument('--pool-interval', type=int, default=10)
    p.add_argument('--eval-interval', type=int, default=20)
    p.add_argument('--eval-games', type=int, default=32)
    p.add_argument('--export-loss-reports', type=int, default=2)
    p.add_argument('--bc-demos', type=str, default='')
    p.add_argument('--bc-pretrain-epochs', type=int, default=12)
    p.add_argument('--bc-batch-size', type=int, default=256)
    p.add_argument('--bc-lr', type=float, default=1e-3)
    p.add_argument('--bc-label-smoothing', type=float, default=0.05)
    p.add_argument('--bc-weight-decay', type=float, default=1e-4)
    p.add_argument('--bc-aux-coef', type=float, default=0.15)
    p.add_argument('--save-dir', type=str, default='D2/ai_v2/checkpoints')
    p.add_argument('--resume', action='store_true')
    p.add_argument('--device', type=str, default='cuda')
    p.add_argument('--seed', type=int, default=42)
    return p.parse_args(argv)


if __name__ == '__main__':
    train(parse_args())
