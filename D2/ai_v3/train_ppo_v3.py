"""V3.1 通用明牌 6v6 PPO 训练器（固定种子考场 + 行为诊断 + V2 权重直接对抗）。"""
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
from ai_v2.model_v2 import collate_public_obs, load_actor_bundle
from ai_v2.obs_v2 import PublicBattleTracker, extract_public_obs_v2, summarize_turn_events_v2, zero_delta
from ai_v3.env_v3 import LadderBattleEnvV3, SubprocLadderVecEnvV3
from ai_v3.model_v3 import (
    UniversalBattleACV3,
    UniversalBattleACV32,
    build_model_v3,
    collate_public_obs_v3,
    load_actor_bundle_v3,
    slice_public_obs_v3,
    stack_public_obs_seq_v3,
)
from ai_v3.obs_v3 import ACTION_DIM, PRIVILEGED_OBS_DIM


def fixed_eval_seeds(games: int, base_seed: int = 10000) -> list[int]:
    """固定种子考场（消除不同 update 间随机种子波动）。"""
    return [base_seed + i * 37 for i in range(games)]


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
def evaluate_vs_bot_v3(
    actor: UniversalBattleACV3,
    bot_cls,
    *,
    games: int = 64,
    mode: str = 'meta_teams',
    max_turns: int = 100,
    device: str = 'cpu',
    eval_base_seed: int = 10000,
    loss_report_dir: Path | None = None,
    max_loss_reports: int = 0,
    tag: str = 'eval',
    err_log_path: Path | None = None,
) -> dict:
    """使用固定种子考场评估胜率与行为诊断（主动换宠率、重复无收益防控率）。"""
    actor.eval()
    record = bool(loss_report_dir is not None and max_loss_reports > 0)
    env = LadderBattleEnvV3(mode=mode, max_turns=max_turns, use_pbrs=False, record_log=record, seed=eval_base_seed)
    seeds = fixed_eval_seeds(games, eval_base_seed)
    wins = draws = total_turns = completed = exported = 0
    free_sw_cnt = active_sw_cnt = noop_guard_cnt = action_steps = 0

    if record:
        loss_report_dir.mkdir(parents=True, exist_ok=True)

    try:
        for g_idx, g_seed in enumerate(seeds):
            bot = bot_cls(seed=g_seed + 1)
            try:
                (pub0, _), _, (m0, _) = env.reset(seed=g_seed)
                h = actor.init_hidden(1, device=device)
                done = False
                info = {'turn': 0, 'winner': -1}
                while not done:
                    obs_t = collate_public_obs_v3([pub0], device=device)
                    mask_t = torch.tensor([m0], dtype=torch.bool, device=device)
                    act0, _, _, h, _ = actor.act(obs_t, None, mask_t, h, deterministic=True)
                    a0 = int(act0.item())
                    a1 = bot.select_action(env.game, 1, env.legal_commands(1))
                    (pub0, _), _, (m0, _), _, done, info = env.step(a0, a1)
                    if info.get('phase') == '行动':
                        action_steps += 1
                    if info.get('free_switch_opportunity'):
                        free_sw_cnt += 1
                        if info.get('active_switch'):
                            active_sw_cnt += 1
                    if info.get('repeat_noop_guard'):
                        noop_guard_cnt += 1
                completed += 1
                total_turns += info['turn']
                if info['winner'] == 0:
                    wins += 1
                elif info['winner'] == -1:
                    draws += 1
                elif record and exported < max_loss_reports:
                    exported += 1
                    (loss_report_dir / f'{tag}_loss_{exported:02d}.md').write_text(
                        env.format_battle_report_md(), encoding='utf-8',
                    )
            except Exception as exc:
                report = {
                    'stage': 'eval_v3', 'tag': tag, 'game_idx': g_idx, 'seed': g_seed,
                    'error': f'{type(exc).__name__}: {exc}', 'traceback': traceback.format_exc(),
                }
                if err_log_path is not None:
                    err_log_path.parent.mkdir(parents=True, exist_ok=True)
                    with err_log_path.open('a', encoding='utf-8') as efh:
                        efh.write(json.dumps(report, ensure_ascii=False) + '\n')
                print(f'[EvalWarn] {tag} game={g_idx} skipped: {type(exc).__name__}: {exc}', flush=True)
    finally:
        actor.train()

    if completed == 0:
        return {'win_rate': 0.0, 'draw_rate': 0.0, 'avg_turns': 0.0, 'active_switch_rate': 0.0, 'repeat_noop_guard_rate': 0.0}
    return {
        'win_rate': wins / completed,
        'draw_rate': draws / completed,
        'avg_turns': total_turns / completed,
        'active_switch_rate': active_sw_cnt / max(1, free_sw_cnt),
        'repeat_noop_guard_rate': noop_guard_cnt / max(1, action_steps),
    }


@torch.no_grad()
def evaluate_vs_v2_baseline(
    actor_v3: UniversalBattleACV3,
    v2_bundle_path: Path,
    *,
    games: int = 64,
    mode: str = 'meta_teams',
    max_turns: int = 100,
    device: str = 'cpu',
    eval_base_seed: int = 10000,
) -> dict:
    """在相同固定种子考场让 V3.1 与冻结的 V2 权重（actor_best_heuristic.pt）直接对抗。"""
    v2_actor = load_actor_bundle(v2_bundle_path, device=device)
    actor_v3.eval()
    env = LadderBattleEnvV3(mode=mode, max_turns=max_turns, use_pbrs=False, seed=eval_base_seed)
    seeds = fixed_eval_seeds(games, eval_base_seed)
    wins = draws = total_turns = completed = 0

    try:
        for g_seed in seeds:
            try:
                (pub0_v3, _), _, (m0, m1) = env.reset(seed=g_seed)
                g = env.game
                v2_tracker = PublicBattleTracker()
                v2_tracker.reset(g.battle.teams[0].active, g.battle.teams[1].active)
                v2_last_delta = zero_delta()
                h3 = actor_v3.init_hidden(1, device=device)
                h2 = v2_actor.init_hidden(1, device=device)
                done = False
                info = {'turn': 0, 'winner': -1}
                while not done:
                    o3 = collate_public_obs_v3([pub0_v3], device=device)
                    mk0 = torch.tensor([m0], dtype=torch.bool, device=device)
                    a3, _, _, h3, _ = actor_v3.act(o3, None, mk0, h3, deterministic=True)

                    pub1_v2 = extract_public_obs_v2(g, 1, v2_last_delta, v2_tracker)
                    o2 = collate_public_obs([pub1_v2], device=device)
                    mk1 = torch.tensor([m1], dtype=torch.bool, device=device)
                    a2, _, _, h2, _ = v2_actor.act(o2, None, mk1, h2, deterministic=True)

                    act0, act1 = int(a3.item()), int(a2.item())
                    ab = (g.battle.teams[0].active, g.battle.teams[1].active)
                    hpb = (g.battle.teams[0].front.hp, g.battle.teams[1].front.hp)
                    mxh = (g.battle.teams[0].front.maximum, g.battle.teams[1].front.maximum)
                    shb = (g.battle.teams[0].front.shield, g.battle.teams[1].front.shield)
                    tkb = (set(g.battle.teams[0].front.ticks.keys()), set(g.battle.teams[1].front.ticks.keys()))
                    cmd0 = env._cmd_from_action(0, act0)
                    cmd1 = env._cmd_from_action(1, act1)

                    (pub0_v3, _), _, (m0, m1), _, done, info = env.step(act0, act1)

                    aa = (g.battle.teams[0].active, g.battle.teams[1].active)
                    hpa = (g.battle.teams[0].front.hp, g.battle.teams[1].front.hp)
                    sha = (g.battle.teams[0].front.shield, g.battle.teams[1].front.shield)
                    tka = (set(g.battle.teams[0].front.ticks.keys()), set(g.battle.teams[1].front.ticks.keys()))
                    v2_tracker.update_from_events([], (cmd0, cmd1), ab, aa, front_hp_before=hpb, front_hp_after=hpa, ticks_before=tkb, ticks_after=tka)
                    _, v2_last_delta = summarize_turn_events_v2([], (cmd0, cmd1), hpb, mxh, hpa, shb, sha, False, False)
                completed += 1
                total_turns += info['turn']
                if info['winner'] == 0:
                    wins += 1
                elif info['winner'] == -1:
                    draws += 1
            except Exception as exc:
                print(f'[V2EvalWarn] seed={g_seed} skipped: {type(exc).__name__}: {exc}', flush=True)
    finally:
        actor_v3.train()

    if completed == 0:
        return {'win_rate': 0.0, 'draw_rate': 0.0, 'avg_turns': 0.0}
    return {'win_rate': wins / completed, 'draw_rate': draws / completed, 'avg_turns': total_turns / completed}


@torch.no_grad()
def evaluate_vs_v3_baseline(
    actor,
    baseline_path: Path,
    *,
    games: int = 64,
    mode: str = 'meta_teams',
    max_turns: int = 100,
    device: str = 'cpu',
    eval_base_seed: int = 10000,
) -> dict:
    """在相同固定种子考场让当前模型与冻结的 V3.1 冠军权重直接正面对抗。"""
    base_actor = load_actor_bundle_v3(baseline_path, device=device)
    actor.eval()
    env = LadderBattleEnvV3(mode=mode, max_turns=max_turns, use_pbrs=False, seed=eval_base_seed)
    seeds = fixed_eval_seeds(games, eval_base_seed)
    wins = draws = total_turns = completed = 0
    try:
        for g_seed in seeds:
            try:
                (pub0, pub1), _, (m0, m1) = env.reset(seed=g_seed)
                h0 = actor.init_hidden(1, device=device)
                h1 = base_actor.init_hidden(1, device=device)
                done = False
                info = {'turn': 0, 'winner': -1}
                while not done:
                    o0 = collate_public_obs_v3([pub0], device=device)
                    mk0 = torch.tensor([m0], dtype=torch.bool, device=device)
                    a0, _, _, h0, _ = actor.act(o0, None, mk0, h0, deterministic=True)

                    o1 = collate_public_obs_v3([pub1], device=device)
                    mk1 = torch.tensor([m1], dtype=torch.bool, device=device)
                    a1, _, _, h1, _ = base_actor.act(o1, None, mk1, h1, deterministic=True)

                    (pub0, pub1), _, (m0, m1), _, done, info = env.step(int(a0.item()), int(a1.item()))
                completed += 1
                total_turns += info['turn']
                if info['winner'] == 0:
                    wins += 1
                elif info['winner'] == -1:
                    draws += 1
            except Exception as exc:
                print(f'[V31EvalWarn] seed={g_seed} skipped: {type(exc).__name__}: {exc}', flush=True)
    finally:
        actor.train()
    if completed == 0:
        return {'win_rate': 0.0, 'draw_rate': 0.0, 'avg_turns': 0.0}
    return {'win_rate': wins / completed, 'draw_rate': draws / completed, 'avg_turns': total_turns / completed}


def _load_bc_demos_v3(path: Path, device: torch.device) -> tuple[dict, dict | None, dict]:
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
            if name in ('mask', 'action', 'opp_action', 'weight', 'episode_id', 'step_idx', 'supervise_mask'):
                continue
            arr = data[k]
            dtype = torch.long if name.endswith('_ids') else torch.float32
            obs[name] = torch.from_numpy(arr).to(device=device, dtype=dtype)
        n = int(data[f'{prefix}_action'].shape[0])
        opp_arr = data[f'{prefix}_opp_action'] if f'{prefix}_opp_action' in data else np.full((n,), -1, dtype=np.int64)
        ep_arr = data[f'{prefix}_episode_id'] if f'{prefix}_episode_id' in data else np.arange(n, dtype=np.int64)
        st_arr = data[f'{prefix}_step_idx'] if f'{prefix}_step_idx' in data else np.zeros((n,), dtype=np.int64)
        sup_arr = data[f'{prefix}_supervise_mask'] if f'{prefix}_supervise_mask' in data else np.ones((n,), dtype=bool)
        return {
            'obs': obs,
            'mask': torch.from_numpy(data[f'{prefix}_mask']).to(device=device, dtype=torch.bool),
            'action': torch.from_numpy(data[f'{prefix}_action']).to(device=device, dtype=torch.long),
            'opp_action': torch.from_numpy(opp_arr).to(device=device, dtype=torch.long),
            'weight': torch.from_numpy(data[f'{prefix}_weight']).to(device=device, dtype=torch.float32),
            'episode_id': torch.from_numpy(ep_arr).to(device=device, dtype=torch.long),
            'step_idx': torch.from_numpy(st_arr).to(device=device, dtype=torch.long),
            'supervise_mask': torch.from_numpy(sup_arr).to(device=device, dtype=torch.bool),
        }

    tr = _split('train')
    if tr is None:
        raise ValueError(f'{path} 缺少 train_* 样本')
    return tr, _split('val'), meta


def _slice_bc_batch(split: dict, idx: torch.Tensor):
    return (
        {k: v[idx] for k, v in split['obs'].items()},
        split['mask'][idx],
        split['action'][idx],
        split['opp_action'][idx],
        split['weight'][idx],
        split['episode_id'][idx],
        split['supervise_mask'][idx],
    )


def _group_episode_spans(episode_ids: torch.Tensor) -> list[tuple[int, int]]:
    ep_list = episode_ids.detach().cpu().tolist()
    if not ep_list:
        return []
    spans: list[tuple[int, int]] = []
    start = 0
    for i in range(1, len(ep_list)):
        if ep_list[i] != ep_list[start]:
            spans.append((start, i))
            start = i
    spans.append((start, len(ep_list)))
    return spans


def _iter_episode_batches(episode_ids: torch.Tensor, max_batch_steps: int, rng: random.Random) -> list[torch.Tensor]:
    """按整局打乱拼批，绝不打散局内步序，确保 GRU 连续记忆口径一致。"""
    spans = _group_episode_spans(episode_ids)
    rng.shuffle(spans)
    batches: list[torch.Tensor] = []
    cur: list[int] = []
    for s, e in spans:
        seg_len = e - s
        if cur and len(cur) + seg_len > max_batch_steps:
            batches.append(torch.tensor(cur, dtype=torch.long, device=episode_ids.device))
            cur = []
        cur.extend(range(s, e))
    if cur:
        batches.append(torch.tensor(cur, dtype=torch.long, device=episode_ids.device))
    return batches


def _binary_auroc(labels: np.ndarray, scores: np.ndarray) -> float | None:
    """精确秩统计 AUROC（无 sklearn 依赖）；全正或全负返回 None。"""
    y = np.asarray(labels, dtype=np.int64)
    s = np.asarray(scores, dtype=np.float64)
    n_pos = int((y == 1).sum())
    n_neg = int((y == 0).sum())
    if n_pos == 0 or n_neg == 0:
        return None
    order = np.argsort(s, kind='mergesort')
    ranks = np.empty_like(s, dtype=np.float64)
    i = 0
    n = len(s)
    while i < n:
        j = i
        while j + 1 < n and s[order[j + 1]] == s[order[i]]:
            j += 1
        avg_rank = 0.5 * (i + j) + 1.0
        ranks[order[i : j + 1]] = avg_rank
        i = j + 1
    pos_rank_sum = float(ranks[y == 1].sum())
    return (pos_rank_sum - n_pos * (n_pos + 1) / 2.0) / float(n_pos * n_neg)


@torch.no_grad()
def evaluate_bc_metrics_v3(model, val_split: dict | None, batch_size: int = 512, *, reset_every_step: bool = False) -> dict:
    """按对局轨迹连续传递 GRU 隐状态评估真人验证集（仅在 episode_id 切换时清零）。"""
    empty = {
        'human_top1': None, 'human_switch_top1': None,
        'own_switch_prob': None, 'opp_switch_prob': None,
        'opp_switch_acc': None, 'opp_switch_auroc': None, 'opp_switch_brier': None,
    }
    if val_split is None or val_split['action'].numel() == 0:
        return empty
    was_training = model.training
    model.eval()
    try:
        ep_ids_all = val_split['episode_id']
        spans = _group_episode_spans(ep_ids_all)
        idx_batches: list[torch.Tensor] = []
        cur: list[int] = []
        for s, e in spans:
            if cur and len(cur) + (e - s) > batch_size:
                idx_batches.append(torch.tensor(cur, dtype=torch.long, device=ep_ids_all.device))
                cur = []
            cur.extend(range(s, e))
        if cur:
            idx_batches.append(torch.tensor(cur, dtype=torch.long, device=ep_ids_all.device))

        correct = sup_total = 0.0
        sw_correct = sw_total = 0.0
        own_sw_prob_sum = 0.0
        opp_sw_correct = opp_sw_total = 0.0
        opp_sw_labels: list[int] = []
        opp_sw_scores: list[float] = []
        has_opp_head = hasattr(model, 'predict_opponent_probs')

        for idx in idx_batches:
            obs_b, mask_b, act_b, opp_b, _, ep_b, sup_b = _slice_bc_batch(val_split, idx)
            use_ep = None if reset_every_step else ep_b
            if hasattr(model, 'forward_policy_and_opp_seq'):
                probs, sw_probs, _ = model.forward_policy_and_opp_seq(obs_b, mask_b, episode_ids=use_ep)
            else:
                logits, _ = model.forward_policy_logits(obs_b, h=None)
                logits = logits.masked_fill(~mask_b, -1e9)
                probs = torch.softmax(logits, dim=-1)
                sw_probs = model.predict_opponent_probs(obs_b, h=None)[0] if has_opp_head else None

            preds = probs.argmax(dim=-1)
            if sup_b.any():
                correct += float((preds[sup_b] == act_b[sup_b]).float().sum().item())
                sup_total += float(sup_b.sum().item())
                own_sw_prob_sum += float(probs[sup_b, 4:10].sum(dim=-1).sum().item())
                sw_m = sup_b & (act_b >= 4)
                if sw_m.any():
                    sw_correct += float((preds[sw_m] == act_b[sw_m]).float().sum().item())
                    sw_total += float(sw_m.sum().item())
            if sw_probs is not None:
                opp_v = opp_b >= 0
                if opp_v.any():
                    opp_pred_sw = sw_probs.argmax(dim=-1)
                    opp_tgt_sw = (opp_b >= 4).long()
                    opp_sw_correct += float((opp_pred_sw[opp_v] == opp_tgt_sw[opp_v]).float().sum().item())
                    opp_sw_total += float(opp_v.sum().item())
                    opp_sw_labels.extend(opp_tgt_sw[opp_v].cpu().tolist())
                    opp_sw_scores.extend(sw_probs[opp_v, 1].cpu().tolist())

        opp_auroc = None
        opp_brier = None
        opp_sw_prob = None
        if opp_sw_labels:
            y_arr = np.asarray(opp_sw_labels, dtype=np.float64)
            p_arr = np.asarray(opp_sw_scores, dtype=np.float64)
            opp_sw_prob = float(p_arr.mean())
            opp_brier = float(((p_arr - y_arr) ** 2).mean())
            opp_auroc = _binary_auroc(opp_sw_labels, opp_sw_scores)

        return {
            'human_top1': (correct / sup_total) if sup_total > 0 else None,
            'human_switch_top1': (sw_correct / sw_total) if sw_total > 0 else None,
            'own_switch_prob': (own_sw_prob_sum / sup_total) if sup_total > 0 else None,
            'opp_switch_prob': opp_sw_prob,
            'opp_switch_acc': (opp_sw_correct / opp_sw_total) if opp_sw_total > 0 else None,
            'opp_switch_auroc': opp_auroc,
            'opp_switch_brier': opp_brier,
        }
    finally:
        if was_training:
            model.train()


@torch.no_grad()
def evaluate_bc_top1_v3(model, val_split: dict | None, batch_size: int = 512) -> float | None:
    return evaluate_bc_metrics_v3(model, val_split, batch_size=batch_size)['human_top1']


def run_bc_pretrain_v3(
    model,
    train_split: dict,
    val_split: dict | None,
    *,
    epochs: int = 6,
    batch_size: int = 256,
    lr: float = 1e-3,
    label_smoothing: float = 0.05,
    weight_decay: float = 1e-4,
    opp_pred_coef: float = 0.10,
    seed: int = 42,
) -> dict:
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    ep_rng = random.Random(seed)
    is_v32 = getattr(model, 'arch', 'v3_1') == 'v3_2'
    last_loss = last_tr_acc = 0.0
    last_metrics = {
        'human_top1': None, 'human_switch_top1': None,
        'own_switch_prob': None, 'opp_switch_prob': None,
        'opp_switch_acc': None, 'opp_switch_auroc': None, 'opp_switch_brier': None,
    }
    model.train()
    for ep in range(1, epochs + 1):
        batches = _iter_episode_batches(train_split['episode_id'], max_batch_steps=batch_size, rng=ep_rng)
        ep_loss = ep_acc = 0.0
        cnt = 0
        for idx in batches:
            obs_b, mask_b, act_b, opp_b, w_b, ep_b, sup_b = _slice_bc_batch(train_split, idx)
            if is_v32:
                loss, acc = model.compute_bc_loss(
                    obs_b, mask_b, act_b, weights=w_b, label_smoothing=label_smoothing,
                    opp_actions=opp_b, opp_pred_coef=opp_pred_coef, episode_ids=ep_b,
                )
            else:
                loss, acc = model.compute_bc_loss(
                    obs_b, mask_b, act_b, weights=w_b, label_smoothing=label_smoothing,
                    episode_ids=ep_b,
                )
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            bs = int(sup_b.sum().item()) or 1
            ep_loss += float(loss.item()) * bs
            ep_acc += float(acc.item()) * bs
            cnt += bs
        last_loss = ep_loss / max(1, cnt)
        last_tr_acc = ep_acc / max(1, cnt)
        last_metrics = evaluate_bc_metrics_v3(model, val_split)
        auroc_txt = f"{last_metrics['opp_switch_auroc']:.3f}" if last_metrics['opp_switch_auroc'] is not None else 'n/a'
        print(
            f"[BC-{getattr(model, 'arch', 'v3')}] epoch={ep:02d}/{epochs:02d} loss={last_loss:.4f} "
            f"train_top1={last_tr_acc:.3f} val_top1={last_metrics['human_top1']:.4f} "
            f"sw_top1={last_metrics['human_switch_top1'] if last_metrics['human_switch_top1'] is not None else 'n/a'} "
            f"opp_sw_acc={last_metrics['opp_switch_acc'] if last_metrics['opp_switch_acc'] is not None else 'n/a'} "
            f"opp_auroc={auroc_txt}",
            flush=True,
        )
    return {
        'bc_epochs': epochs,
        'bc_loss': round(last_loss, 4),
        'bc_train_top1': round(last_tr_acc, 4),
        'bc_val_top1': round(last_metrics['human_top1'], 4) if last_metrics['human_top1'] is not None else None,
        'human_switch_top1': round(last_metrics['human_switch_top1'], 4) if last_metrics['human_switch_top1'] is not None else None,
        'own_switch_prob': round(last_metrics['own_switch_prob'], 4) if last_metrics['own_switch_prob'] is not None else None,
        'opp_switch_prob': round(last_metrics['opp_switch_prob'], 4) if last_metrics['opp_switch_prob'] is not None else None,
        'opp_switch_acc': round(last_metrics['opp_switch_acc'], 4) if last_metrics['opp_switch_acc'] is not None else None,
        'opp_switch_auroc': round(last_metrics['opp_switch_auroc'], 4) if last_metrics['opp_switch_auroc'] is not None else None,
        'opp_switch_brier': round(last_metrics['opp_switch_brier'], 4) if last_metrics['opp_switch_brier'] is not None else None,
    }


def _sample_pfsp_snapshot(pool_paths: list[Path], pool_stats: dict, rng: random.Random) -> Path:
    cands = pool_paths[-16:]
    weights = []
    n = len(cands)
    for idx, p in enumerate(cands):
        st = pool_stats.get(p.name, {'w': 1.0, 'n': 2.0})
        wr = st['w'] / max(1.0, st['n'])
        recency = 0.5 + 0.5 * ((idx + 1) / n)
        weights.append(max(0.05, (1.0 - wr) ** 1.5) * recency)
    return rng.choices(cands, weights=weights, k=1)[0]


def _save_best_ckpt(model, save_dir: Path, prefix: str, score_key: str, score: float, update: int) -> None:
    torch.save({'arch': getattr(model, 'arch', 'v3_1'), 'model': model.state_dict(), 'update': update, score_key: score}, save_dir / f'{prefix}.pt')
    model.export_actor_bundle(save_dir / f'actor_{prefix}.pt')


def _save_best_heuristic(model, save_dir: Path, score: float, update: int) -> None:
    _save_best_ckpt(model, save_dir, 'best_heuristic', 'vs_heuristic', score, update)


def train(args):
    device = torch.device(args.device if (args.device == 'cpu' or torch.cuda.is_available()) else 'cpu')
    save_dir = Path(args.save_dir)
    pool_dir = save_dir / 'pool'
    loss_dir = save_dir / 'loss_reports'
    save_dir.mkdir(parents=True, exist_ok=True)
    pool_dir.mkdir(parents=True, exist_ok=True)

    model = build_model_v3(args.arch, hidden_dim=args.hidden_dim).to(device)
    is_v32 = getattr(model, 'arch', 'v3_1') == 'v3_2'
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr, eps=1e-5)

    bc_train, bc_val, bc_meta = (None, None, {})
    if args.bc_demos:
        bc_path = Path(args.bc_demos)
        if not bc_path.exists():
            raise FileNotFoundError(f'找不到 V3 BC 演示文件: {bc_path}')
        bc_train, bc_val, bc_meta = _load_bc_demos_v3(bc_path, device)
        print(f'[BC-{args.arch}] Loaded {bc_path}: train={bc_train["action"].shape[0]} val={bc_val["action"].shape[0] if bc_val else 0} meta={bc_meta}', flush=True)

    v2_path = Path(args.v2_baseline) if args.v2_baseline else None
    if v2_path is not None and not v2_path.exists():
        print(f'[Warn] v2_baseline 未找到，跳过对抗评估: {v2_path}', flush=True)
        v2_path = None
    v31_path = Path(args.v3_1_baseline) if args.v3_1_baseline else None
    if v31_path is not None and not v31_path.exists():
        print(f'[Warn] v3_1_baseline 未找到，跳过对抗评估: {v31_path}', flush=True)
        v31_path = None

    start_update = 1
    best_heuristic = -1.0
    best_v3_1 = -1.0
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
        best_v3_1 = float(ckpt.get('best_v3_1', -1.0))
        print(f'[Resume-{args.arch}] Loaded {latest_path} at update {start_update - 1} (best_heur={best_heuristic:.3f}, best_v3_1={best_v3_1:.3f})', flush=True)

    if bc_train is not None and start_update == 1 and args.bc_pretrain_epochs > 0:
        bc_res = run_bc_pretrain_v3(
            model, bc_train, bc_val,
            epochs=args.bc_pretrain_epochs, batch_size=args.bc_batch_size,
            lr=args.bc_lr, label_smoothing=args.bc_label_smoothing,
            weight_decay=args.bc_weight_decay, opp_pred_coef=args.opp_pred_coef, seed=args.seed,
        )
        torch.save({'arch': args.arch, 'model': model.state_dict(), 'bc_meta': bc_meta, 'bc_res': bc_res}, save_dir / 'bc_init.pt')
        if args.eval_games > 0:
            err_log = save_dir / 'ep_errs.log'
            r_rand = evaluate_vs_bot_v3(
                model, RandomBotV2, games=args.eval_games, mode='meta_teams',
                max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                tag='u000000_bc_rand', err_log_path=err_log,
            )
            r_heur = evaluate_vs_bot_v3(
                model, HeuristicBotV2, games=args.eval_games, mode='meta_teams',
                max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                loss_report_dir=loss_dir, max_loss_reports=args.export_loss_reports,
                tag='u000000_bc', err_log_path=err_log,
            )
            row = {
                'update': 0, 'arch': args.arch, 'phase': 'bc_pretrain', **bc_res,
                'vs_random': round(r_rand['win_rate'], 3),
                'vs_heuristic': round(r_heur['win_rate'], 3),
                'eval_turns': round(r_heur['avg_turns'], 1),
                'active_switch_rate': round(r_heur['active_switch_rate'], 4),
                'repeat_noop_guard_rate': round(r_heur['repeat_noop_guard_rate'], 4),
            }
            if bc_res.get('bc_val_top1') is not None:
                row['human_top1'] = bc_res['bc_val_top1']
            if v2_path is not None:
                rv2 = evaluate_vs_v2_baseline(
                    model, v2_path, games=args.eval_games, mode='meta_teams',
                    max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                )
                row['vs_v2_baseline'] = round(rv2['win_rate'], 3)
            if v31_path is not None:
                rv31 = evaluate_vs_v3_baseline(
                    model, v31_path, games=args.eval_games, mode='meta_teams',
                    max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                )
                row['vs_v3_1'] = round(rv31['win_rate'], 3)
                if rv31['win_rate'] > best_v3_1:
                    best_v3_1 = rv31['win_rate']
                    _save_best_ckpt(model, save_dir, 'best_v3_1', 'vs_v3_1', best_v3_1, 0)
            if r_heur['win_rate'] > best_heuristic:
                best_heuristic = r_heur['win_rate']
                _save_best_heuristic(model, save_dir, best_heuristic, 0)
            with (save_dir / 'metrics.jsonl').open('a', encoding='utf-8') as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + '\n')
            print(row, flush=True)
        optimizer = torch.optim.Adam(model.parameters(), lr=args.lr, eps=1e-5)

    if args.total_updates <= 0:
        return

    opp_model = copy.deepcopy(model).to(device)
    opp_model.eval()
    rng = random.Random(args.seed)
    bc_n = int(bc_train['action'].shape[0]) if bc_train is not None else 0
    bc_aux_horizon = max(1, int(args.total_updates * 0.25))

    init_mode = 'meta_teams' if args.pool_mode == 'curriculum' else args.pool_mode
    vec = SubprocLadderVecEnvV3(
        args.num_envs,
        base_seed=args.seed,
        mode=init_mode,
        max_turns=args.max_turns,
        use_pbrs=not args.no_pbrs,
        pbrs_gamma=args.gamma,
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
            cur_mode = _pick_mode(args.pool_mode, rng, args.meta_pool_ratio)
            vec.set_mode(cur_mode)

            r_opp = rng.random()
            selected_snap: Path | None = None
            if r_opp < args.coach_prob:
                opp_kind = 'coach'
            elif r_opp < args.coach_prob + args.tactical_prob:
                opp_kind = 'tactical'
            elif pool_paths and r_opp < args.coach_prob + args.tactical_prob + args.pfsp_prob:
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
            opp_act_buf = torch.full((T, B), -1, dtype=torch.long, device=device)
            logp_buf = torch.zeros((T, B), dtype=torch.float32, device=device)
            val_buf = torch.zeros((T, B), dtype=torch.float32, device=device)
            rew_buf = torch.zeros((T, B), dtype=torch.float32, device=device)
            done_buf = torch.zeros((T, B), dtype=torch.float32, device=device)

            h0_start = h0.detach().clone()
            ep_wins = ep_cnt = ep_turns = ep_errs = 0

            for t in range(T):
                o0_t = collate_public_obs_v3(pub0_list, device=device)
                p0_t = torch.from_numpy(priv0).to(device)
                m0_t = torch.from_numpy(mask0).to(device)
                a0, lp0, v0, h0, _ = model.act(o0_t, p0_t, m0_t, h0)

                if opp_kind == 'coach':
                    a1_list = [-1] * B
                elif opp_kind == 'tactical':
                    a1_list = [-2] * B
                else:
                    o1_t = collate_public_obs_v3(pub1_list, device=device)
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
                    if ep_info and 'error' not in ep_info:
                        opp_act_buf[t, i] = int(ep_info.get('opp_public_act', -1))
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
                o0_last = collate_public_obs_v3(pub0_list, device=device)
                p0_last = torch.from_numpy(priv0).to(device)
                m0_last = torch.from_numpy(mask0).to(device)
                _, _, last_val, _, _ = model.act(o0_last, p0_last, m0_last, h0)
                adv, ret = _compute_gae(rew_buf, val_buf, done_buf, last_val, gamma=args.gamma, lam=args.gae_lambda)
                adv = (adv - adv.mean()) / (adv.std() + 1e-8)

            obs_seq = stack_public_obs_seq_v3(obs_seq_steps)
            done_bool = done_buf > 0.5
            mb_size = max(1, B // args.num_minibatches)
            bc_aux_cur = 0.0
            if bc_train is not None and args.bc_aux_coef > 0.0 and update <= bc_aux_horizon:
                bc_aux_cur = args.bc_aux_coef * max(0.0, 1.0 - (update - 1) / bc_aux_horizon)

            pg_losses, vf_losses, ent_vals, bc_aux_vals, opp_losses = [], [], [], [], []
            for _ in range(args.ppo_epochs):
                perm = torch.randperm(B, device=device)
                for start in range(0, B, mb_size):
                    idx = perm[start : start + mb_size]
                    if is_v32 and args.opp_pred_coef > 0.0:
                        new_lp, ent, new_val, feat_seq = model.evaluate_sequences(
                            slice_public_obs_v3(obs_seq, idx),
                            priv_buf[:, idx],
                            mask_buf[:, idx],
                            act_buf[:, idx],
                            done_bool[:, idx],
                            h0_start[:, idx],
                            return_opp_preds=True,
                        )
                    else:
                        new_lp, ent, new_val = model.evaluate_sequences(
                            slice_public_obs_v3(obs_seq, idx),
                            priv_buf[:, idx],
                            mask_buf[:, idx],
                            act_buf[:, idx],
                            done_bool[:, idx],
                            h0_start[:, idx],
                        )
                        feat_seq = None
                    ratio = torch.exp(new_lp - logp_buf[:, idx])
                    mb_adv = adv[:, idx]
                    s1 = ratio * mb_adv
                    s2 = torch.clamp(ratio, 1.0 - args.clip_coef, 1.0 + args.clip_coef) * mb_adv
                    pg_loss = -torch.min(s1, s2).mean()
                    vf_loss = 0.5 * ((new_val - ret[:, idx]) ** 2).mean()
                    ent_loss = ent.mean()
                    loss = pg_loss + args.vf_coef * vf_loss - ent_coef * ent_loss

                    if feat_seq is not None:
                        op_loss = model.compute_opp_pred_loss(feat_seq, opp_act_buf[:, idx])
                        loss = loss + args.opp_pred_coef * op_loss
                        opp_losses.append(float(op_loss.item()))

                    if bc_aux_cur > 0.0 and bc_n > 0:
                        b_idx = _iter_episode_batches(bc_train['episode_id'], max_batch_steps=args.bc_batch_size, rng=rng)[0]
                        obs_b, mask_b, act_b, opp_b, w_b, ep_b, _ = _slice_bc_batch(bc_train, b_idx)
                        if is_v32:
                            aux_loss, _ = model.compute_bc_loss(
                                obs_b, mask_b, act_b, weights=w_b, label_smoothing=args.bc_label_smoothing,
                                opp_actions=opp_b, opp_pred_coef=args.opp_pred_coef, episode_ids=ep_b,
                            )
                        else:
                            aux_loss, _ = model.compute_bc_loss(
                                obs_b, mask_b, act_b, weights=w_b, label_smoothing=args.bc_label_smoothing,
                                episode_ids=ep_b,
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
                'update': update, 'arch': args.arch, 'mode': cur_mode, 'opp': opp_kind,
                'sps': round(sps, 1),
                'pg_loss': round(float(np.mean(pg_losses)), 4),
                'vf_loss': round(float(np.mean(vf_losses)), 4),
                'entropy': round(float(np.mean(ent_vals)), 4),
                'bc_aux_coef': round(bc_aux_cur, 4),
                'ep_win': round(ep_wins / max(1, ep_cnt), 3),
                'ep_cnt': ep_cnt, 'ep_errs': ep_errs,
                'avg_turn': round(ep_turns / max(1, ep_cnt), 1),
            }
            if opp_losses:
                log_row['opp_pred_loss'] = round(float(np.mean(opp_losses)), 4)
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
                r_rand = evaluate_vs_bot_v3(
                    model, RandomBotV2, games=args.eval_games, mode='meta_teams',
                    max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                    tag=f'u{update:06d}_rand', err_log_path=err_log,
                )
                r_heur = evaluate_vs_bot_v3(
                    model, HeuristicBotV2, games=args.eval_games, mode='meta_teams',
                    max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                    loss_report_dir=loss_dir, max_loss_reports=args.export_loss_reports,
                    tag=f'u{update:06d}', err_log_path=err_log,
                )
                log_row['vs_random'] = round(r_rand['win_rate'], 3)
                log_row['vs_heuristic'] = round(r_heur['win_rate'], 3)
                log_row['eval_turns'] = round(r_heur['avg_turns'], 1)
                log_row['active_switch_rate'] = round(r_heur['active_switch_rate'], 4)
                log_row['repeat_noop_guard_rate'] = round(r_heur['repeat_noop_guard_rate'], 4)
                if bc_val is not None:
                    bm = evaluate_bc_metrics_v3(model, bc_val)
                    for mk in ('human_top1', 'human_switch_top1', 'own_switch_prob', 'opp_switch_prob', 'opp_switch_acc', 'opp_switch_auroc', 'opp_switch_brier'):
                        if bm.get(mk) is not None:
                            log_row[mk] = round(bm[mk], 4)
                if v2_path is not None:
                    rv2 = evaluate_vs_v2_baseline(
                        model, v2_path, games=args.eval_games, mode='meta_teams',
                        max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                    )
                    log_row['vs_v2_baseline'] = round(rv2['win_rate'], 3)
                if v31_path is not None:
                    rv31 = evaluate_vs_v3_baseline(
                        model, v31_path, games=args.eval_games, mode='meta_teams',
                        max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                    )
                    log_row['vs_v3_1'] = round(rv31['win_rate'], 3)
                    if rv31['win_rate'] > best_v3_1:
                        best_v3_1 = rv31['win_rate']
                        _save_best_ckpt(model, save_dir, 'best_v3_1', 'vs_v3_1', best_v3_1, update)

                if r_heur['win_rate'] > best_heuristic:
                    best_heuristic = r_heur['win_rate']
                    _save_best_heuristic(model, save_dir, best_heuristic, update)

                torch.save({
                    'arch': args.arch,
                    'model': model.state_dict(),
                    'optimizer': optimizer.state_dict(),
                    'update': update,
                    'pool_stats': pool_stats,
                    'best_heuristic': best_heuristic,
                    'best_v3_1': best_v3_1,
                    'args': vars(args),
                }, latest_path)
                model.export_actor_bundle(save_dir / 'actor_latest.pt')

            with (save_dir / 'metrics.jsonl').open('a', encoding='utf-8') as fh:
                fh.write(json.dumps(log_row, ensure_ascii=False) + '\n')
            print(log_row, flush=True)
    finally:
        vec.close()


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='V3.2 明牌 6v6 通用多宠 PPO 训练器')
    p.add_argument('--arch', choices=('v3_1', 'v3_2'), default='v3_2')
    p.add_argument('--pool-mode', choices=('meta_teams', 'meta_pool', 'full_pool', 'curriculum'), default='curriculum')
    p.add_argument('--meta-pool-ratio', type=float, default=0.20)
    p.add_argument('--coach-prob', type=float, default=0.15)
    p.add_argument('--tactical-prob', type=float, default=0.10)
    p.add_argument('--pfsp-prob', type=float, default=0.45)
    p.add_argument('--num-envs', type=int, default=12)
    p.add_argument('--rollout-steps', type=int, default=128)
    p.add_argument('--total-updates', type=int, default=500)
    p.add_argument('--num-minibatches', type=int, default=4)
    p.add_argument('--ppo-epochs', type=int, default=3)
    p.add_argument('--gamma', type=float, default=0.995)
    p.add_argument('--gae-lambda', type=float, default=0.95)
    p.add_argument('--hidden-dim', type=int, default=256)
    p.add_argument('--lr', type=float, default=2e-4)
    p.add_argument('--clip-coef', type=float, default=0.15)
    p.add_argument('--vf-coef', type=float, default=0.5)
    p.add_argument('--opp-pred-coef', type=float, default=0.10)
    p.add_argument('--ent-start', type=float, default=0.015)
    p.add_argument('--ent-end', type=float, default=0.005)
    p.add_argument('--no-pbrs', action='store_true')
    p.add_argument('--jitter-pct', type=float, default=0.0)
    p.add_argument('--shuffle-lead', action='store_true')
    p.add_argument('--max-turns', type=int, default=100)
    p.add_argument('--pool-interval', type=int, default=20)
    p.add_argument('--eval-interval', type=int, default=20)
    p.add_argument('--eval-games', type=int, default=64)
    p.add_argument('--eval-seed', type=int, default=10000)
    p.add_argument('--export-loss-reports', type=int, default=2)
    p.add_argument('--bc-demos', type=str, default='')
    p.add_argument('--bc-pretrain-epochs', type=int, default=6)
    p.add_argument('--bc-batch-size', type=int, default=256)
    p.add_argument('--bc-lr', type=float, default=1e-3)
    p.add_argument('--bc-label-smoothing', type=float, default=0.05)
    p.add_argument('--bc-weight-decay', type=float, default=1e-4)
    p.add_argument('--bc-aux-coef', type=float, default=0.08)
    p.add_argument('--v2-baseline', type=str, default='')
    p.add_argument('--v3-1-baseline', type=str, default='')
    p.add_argument('--save-dir', type=str, default='D2/ai_v3/checkpoints')
    p.add_argument('--resume', action='store_true')
    p.add_argument('--device', type=str, default='cuda')
    p.add_argument('--seed', type=int, default=42)
    return p.parse_args(argv)


if __name__ == '__main__':
    train(parse_args())
