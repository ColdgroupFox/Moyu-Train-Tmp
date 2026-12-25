"""V3.1 通用明牌 6v6 PPO 训练器（固定种子考场 + 行为诊断 + V2 权重直接对抗）。"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import copy
import json
import math
import os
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
import torch.nn.functional as F
from torch.distributions import Categorical

from ai_v2.bots_v2 import HeuristicBotV2, RandomBotV2
from ai_v2.model_v2 import collate_public_obs, load_actor_bundle
from ai_v2.obs_v2 import PublicBattleTracker, extract_public_obs_v2, summarize_turn_events_v2, zero_delta
from ai_v3.env_v3 import LadderBattleEnvV3, SubprocLadderVecEnvV3
from ai_v3.mechanisms99 import B99_SCHEMA_HASH, MECHANISM_VOCAB_HASH
from ai_v3.model_v3 import (
    UniversalBattleACV3,
    UniversalBattleACV32,
    build_model_v3,
    collate_public_obs_v3,
    compute_anchor_kl_v3,
    load_actor_bundle_v3,
    slice_public_obs_v3,
    stack_public_obs_seq_v3,
)
from ai_v3.obs_v3 import ACTION_DIM, PRIVILEGED_OBS_DIM
from ai_v3.train_distill_search_v3 import (
    collate_episode_chunk,
    compute_opp_calibration_losses,
    evaluate_distill_val,
    forward_trajectory_chunk,
    load_selfplay_trajectories,
)

BLIND_EVAL_SEED_FLOOR = 700000


def validate_eval_u200_seed(eval_u200_seed: int, eval_u200_games: int = 0) -> None:
    """硬断言 eval_u200_seed 及其全部派生种子严格 < 700000，严禁侵入盲测种子区。"""
    base = int(eval_u200_seed)
    if base >= BLIND_EVAL_SEED_FLOOR:
        raise ValueError(f'eval_u200_seed ({base}) 必须 < {BLIND_EVAL_SEED_FLOOR}，严禁侵入盲测种子区')
    games = int(eval_u200_games)
    if games < 0:
        raise ValueError(f'eval_u200_games ({games}) 不能为负数')
    if games > 0:
        if games < 2 or games % 2 != 0:
            raise ValueError(f'eval_u200_games ({games}) 必须为 >= 2 的偶数（耦合换边成对评测）')
        num_seeds = games // 2
        max_seed = base + (num_seeds - 1) * 37
        if max_seed >= BLIND_EVAL_SEED_FLOOR:
            raise ValueError(
                f'eval_u200 派生最大种子 ({max_seed}) >= {BLIND_EVAL_SEED_FLOOR}，严禁侵入盲测种子区'
            )


def compute_effective_opp_probs(args, fixed_probs: dict[str, float], anchor_prob: float) -> dict[str, float]:
    """按 anchor_prob 等比缩放重归一化原对手池概率，总和严格为 1.0。"""
    ap = float(anchor_prob)
    if ap < 0.0 or ap > 1.0:
        raise ValueError(f'anchor_opp_prob ({ap}) 必须在 [0.0, 1.0] 内')
    base_non_self = (
        float(args.coach_prob)
        + float(args.tactical_prob)
        + float(args.rotation_prob)
        + sum(float(v) for v in fixed_probs.values())
        + float(args.pfsp_prob)
    )
    if base_non_self > 1.0 + 1e-6:
        raise ValueError(f'对手采样概率总和超过 1.0: {base_non_self:.4f}')
    rem = 1.0 - ap
    eff = {
        'anchor_u200': ap,
        'coach': float(args.coach_prob) * rem,
        'tactical': float(args.tactical_prob) * rem,
        'rotation': float(args.rotation_prob) * rem,
        'pfsp': float(args.pfsp_prob) * rem,
        'fixed': {k: float(v) * rem for k, v in fixed_probs.items()},
        'self': max(0.0, (1.0 - base_non_self) * rem),
    }
    return eff


def should_save_best_u200(
    *,
    eval_vs_u200_wr: float | None,
    best_vs_u200_wr: float,
    require_opp_gate: bool,
    sp_val_opp_sw_auc: float | None,
    sp_val_opp_sw_mean_pred: float | None,
    min_opp_auc: float = 0.65,
    max_opp_sw_pred: float = 0.035,
    is_warmup: bool = False,
) -> tuple[bool, str]:
    """联合门控判定：刷新 eval_vs_u200_wr 且（如启用辅助监督）满足对手头 AUC 与校准均值门槛。"""
    if is_warmup or eval_vs_u200_wr is None:
        return False, 'warmup_or_no_eval'
    if float(eval_vs_u200_wr) <= float(best_vs_u200_wr):
        return False, 'wr_not_improved'
    if require_opp_gate:
        if sp_val_opp_sw_auc is None or float(sp_val_opp_sw_auc) < float(min_opp_auc):
            return False, 'opp_auc_below_threshold'
        if sp_val_opp_sw_mean_pred is None or float(sp_val_opp_sw_mean_pred) > float(max_opp_sw_pred):
            return False, 'opp_sw_pred_above_threshold'
    return True, 'ok'


def run_selfplay_opp_aux_step(
    model: nn.Module,
    optimizer: torch.optim.Optimizer,
    train_episodes: list[dict],
    obs_keys: list[str],
    device: torch.device,
    rng: random.Random,
    *,
    sw_coef: float,
    act_coef: float,
    num_batches: int = 2,
    seq_len: int = 64,
    batch_eps: int = 16,
    grad_clip: float = 0.5,
) -> dict:
    """紧接 PPO 更新后，在 Batch 107b train 轨迹上做截断 BPTT 无加权 opp_switch/opp_action 辅助更新。"""
    sw_c = float(sw_coef)
    act_c = float(act_coef)
    if (sw_c <= 0.0 and act_c <= 0.0) or int(num_batches) <= 0 or not train_episodes:
        return {'opp_aux_loss': None, 'opp_aux_sw_ce': None, 'opp_aux_act_ce': None, 'opp_aux_chunks': 0}

    sum_loss = sum_sw = sum_act = 0.0
    n_chunks = 0
    k = min(max(1, int(batch_eps)), len(train_episodes))
    for _ in range(int(num_batches)):
        cur_eps = rng.sample(train_episodes, k=k)
        h = model.init_hidden(len(cur_eps), device=device)
        pos = 0
        while cur_eps:
            active_idx, obs_t, batch_t, L, B = collate_episode_chunk(cur_eps, obs_keys, pos, int(seq_len), device)
            if not active_idx:
                break
            if len(active_idx) != len(cur_eps):
                cur_eps = [cur_eps[i] for i in active_idx]
                h = h[:, active_idx, :]
            h = h.detach()
            out = forward_trajectory_chunk(model, obs_t, batch_t['mask'], h, L, B)
            h = out['next_h']
            pos += L

            loss_sw, loss_act, sw_m, act_m = compute_opp_calibration_losses(
                out['opp_sw_logits'], out['opp_act_logits'], batch_t
            )
            has_sw = (sw_c > 0.0) and bool(sw_m.any().item())
            has_act = (act_c > 0.0) and bool(act_m.any().item())
            if not (has_sw or has_act):
                continue

            loss = out['opp_sw_logits'].sum() * 0.0
            if has_sw:
                loss = loss + sw_c * loss_sw
            if has_act:
                loss = loss + act_c * loss_act
            if not bool(torch.isfinite(loss).item()):
                raise RuntimeError(f'对手头辅助损失出现非有限值: {loss.item()}')

            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), max_norm=float(grad_clip))
            optimizer.step()

            sum_loss += float(loss.item())
            sum_sw += float(loss_sw.item()) if has_sw else 0.0
            sum_act += float(loss_act.item()) if has_act else 0.0
            n_chunks += 1

    if n_chunks == 0:
        return {'opp_aux_loss': 0.0, 'opp_aux_sw_ce': 0.0, 'opp_aux_act_ce': 0.0, 'opp_aux_chunks': 0}
    return {
        'opp_aux_loss': round(sum_loss / n_chunks, 6),
        'opp_aux_sw_ce': round(sum_sw / n_chunks, 6),
        'opp_aux_act_ce': round(sum_act / n_chunks, 6),
        'opp_aux_chunks': n_chunks,
    }


@torch.no_grad()
def evaluate_selfplay_opp_val(
    model: nn.Module,
    val_episodes: list[dict],
    obs_keys: list[str],
    device: str | torch.device,
    *,
    seq_len: int = 64,
    batch_episodes: int = 32,
) -> dict:
    """在 Batch 107b val 轨迹上评估对手头校准指标，严格恢复 model.training 状态。"""
    was_training = model.training
    try:
        vm = evaluate_distill_val(
            model, val_episodes, obs_keys, device,
            seq_len=seq_len, batch_episodes=batch_episodes,
        )
        return {
            'sp_val_opp_sw_auc': vm.get('opp_sw_auc'),
            'sp_val_opp_sw_nll': vm.get('opp_sw_nll'),
            'sp_val_opp_sw_mean_pred': vm.get('mean_pred_opp_sw_prob'),
            'sp_val_opp_act_top1': vm.get('opp_act_top1'),
            'sp_val_opp_act_nll': vm.get('opp_act_nll'),
        }
    finally:
        if was_training:
            model.train()

ADAPTER_PREFIXES = ('mech_adapter.',)
GATE_PREFIXES = ('gate_head.',)
HEAD_PREFIXES = ('gate_head.', 'skill_scorer.', 'switch_scorer.', 'opp_switch_head.', 'opp_action_head.')
CRITIC_PREFIXES = ('value_head.',)
# Batch 111: 严格仅解冻策略头 + 纯策略下游 mech_adapter（隔离上游编码器以锁定 feat 与 opp_*_head 输出误差==0.0）
POLICY_TRAINABLE_PREFIXES = (
    'gate_head.',
    'skill_scorer.',
    'switch_scorer.',
    'mech_adapter.action_encoder.',
    'mech_adapter.skill_delta.',
    'mech_adapter.gate_delta.',
    'mech_adapter.switch_delta.',
)
FREEZE_TRUNK_AND_OPP_TRAINABLE_PREFIXES = POLICY_TRAINABLE_PREFIXES + CRITIC_PREFIXES


def set_frozen_modules_eval(model: nn.Module) -> None:
    """强制所有参数全冻结的子模块处于 eval()（防止 Transformer Dropout 在训练期扰动冻结主干输出）。"""
    for name, mod in model.named_modules():
        if not name:
            continue
        params = list(mod.parameters(recurse=True))
        if params and all(not p.requires_grad for p in params):
            mod.eval()


def apply_freeze_trunk_and_opp(model: nn.Module) -> dict:
    """冻结主干/Transformer/GRU/opp_*_head 与 mech_adapter 上游，仅解冻策略头/策略机制下游与 value_head。"""
    trainable_names: list[str] = []
    frozen_names: list[str] = []
    trainable_params = 0
    frozen_params = 0
    by_prefix = {
        'gate_head': {'tensors': 0, 'params': 0},
        'skill_scorer': {'tensors': 0, 'params': 0},
        'switch_scorer': {'tensors': 0, 'params': 0},
        'mech_adapter_policy': {'tensors': 0, 'params': 0},
        'value_head': {'tensors': 0, 'params': 0},
    }
    for name, p in model.named_parameters():
        keep = name.startswith(FREEZE_TRUNK_AND_OPP_TRAINABLE_PREFIXES)
        p.requires_grad_(keep)
        cnt = int(p.numel())
        if keep:
            trainable_names.append(name)
            trainable_params += cnt
            if name.startswith('gate_head.'):
                bucket = 'gate_head'
            elif name.startswith('skill_scorer.'):
                bucket = 'skill_scorer'
            elif name.startswith('switch_scorer.'):
                bucket = 'switch_scorer'
            elif name.startswith('mech_adapter.'):
                bucket = 'mech_adapter_policy'
            else:
                bucket = 'value_head'
            by_prefix[bucket]['tensors'] += 1
            by_prefix[bucket]['params'] += cnt
        else:
            frozen_names.append(name)
            frozen_params += cnt
    set_frozen_modules_eval(model)
    return {
        'trainable_tensors': len(trainable_names),
        'trainable_params': trainable_params,
        'frozen_tensors': len(frozen_names),
        'frozen_params': frozen_params,
        'trainable_names': trainable_names,
        'frozen_names': frozen_names,
        'trainable_by_prefix': by_prefix,
    }


def capture_frozen_snapshot(model: nn.Module) -> dict[str, torch.Tensor]:
    """记录全部冻结张量的初始 CPU 副本，供保存前逐比特一致性硬断言使用。"""
    return {
        name: p.detach().cpu().clone()
        for name, p in model.named_parameters()
        if not p.requires_grad
    }


def assert_frozen_tensors_unchanged(
    model: nn.Module,
    frozen_snapshot: dict[str, torch.Tensor],
    *,
    context: str = '',
) -> int:
    """逐比特校验所有冻结张量未发生任何漂移。"""
    cur_sd = dict(model.named_parameters())
    checked = 0
    for k, ref_t in frozen_snapshot.items():
        if k not in cur_sd:
            raise RuntimeError(f'冻结张量缺失 ({context}): {k}')
        if not torch.equal(cur_sd[k].detach().cpu(), ref_t):
            raise RuntimeError(f'冻结张量发生漂移 ({context}): {k}')
        checked += 1
    return checked


def _safe_torch_save(obj, path: Path, *, retries: int = 3, delay_s: float = 1.0) -> None:
    """Colab Drive FUSE 防断连原子写盘：重试前确保父目录存在，临时文件原子替换。"""
    p = Path(path)
    last_exc: Exception | None = None
    for attempt in range(max(1, int(retries))):
        tmp_p = p.with_name(f'.{p.name}.tmp')
        try:
            os.makedirs(p.parent, exist_ok=True)
            torch.save(obj, str(tmp_p))
            os.replace(str(tmp_p), str(p))
            if hasattr(os, 'sync'):
                try:
                    os.sync()
                except OSError:
                    pass
            return
        except (OSError, RuntimeError) as exc:
            last_exc = exc
            try:
                if tmp_p.exists():
                    tmp_p.unlink()
            except OSError:
                pass
            if attempt + 1 < retries:
                time.sleep(delay_s * (attempt + 1))
    assert last_exc is not None
    raise last_exc


def _safe_append_jsonl(path: Path, row: dict, *, retries: int = 3, delay_s: float = 1.0) -> None:
    """Colab Drive FUSE 防断连追加 JSONL：每次重试前重建目录，flush + fsync。"""
    p = Path(path)
    line = json.dumps(row, ensure_ascii=False) + '\n'
    last_exc: Exception | None = None
    for attempt in range(max(1, int(retries))):
        try:
            os.makedirs(p.parent, exist_ok=True)
            with open(p, 'a', encoding='utf-8') as fh:
                fh.write(line)
                fh.flush()
                try:
                    os.fsync(fh.fileno())
                except OSError:
                    pass
            return
        except OSError as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(delay_s * (attempt + 1))
    assert last_exc is not None
    raise last_exc


def _safe_write_text(path: Path, text: str, *, retries: int = 3, delay_s: float = 1.0) -> None:
    p = Path(path)
    last_exc: Exception | None = None
    for attempt in range(max(1, int(retries))):
        try:
            os.makedirs(p.parent, exist_ok=True)
            with open(p, 'w', encoding='utf-8') as fh:
                fh.write(text)
                fh.flush()
            return
        except OSError as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(delay_s * (attempt + 1))
    assert last_exc is not None
    raise last_exc


def _tensor_dtype_for_obs(name: str):
    if name.endswith('_ids'):
        return torch.long
    if name.endswith(('_known', '_applicable', '_mask')):
        return torch.bool
    return torch.float32


def _export_actor_compat(model, path: Path, obs_version: str = 'legacy') -> None:
    p = Path(path)
    arch = getattr(model, 'arch', 'v3_1')
    state = {
        k: v.detach().cpu()
        for k, v in model.state_dict().items()
        if not k.startswith('value_head.') and not k.startswith('public_value_head.')
    }
    if arch in ('v3_2', 'v4'):
        payload = {
            'arch': arch,
            'obs_version': obs_version,
            'schema_hash': B99_SCHEMA_HASH if obs_version == 'b99' else getattr(model, 'schema_hash', ''),
            'mechanism_vocab_hash': MECHANISM_VOCAB_HASH if arch == 'v4' else getattr(model, 'mechanism_vocab_hash', ''),
            'base_checkpoint_sha256': getattr(model, 'base_checkpoint_sha256', ''),
            'actor_state_dict': state,
            'config': dict(model.config),
        }
    else:
        payload = {'arch': arch, 'actor_state_dict': state, 'config': dict(model.config)}
    _safe_torch_save(payload, p)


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
    obs_version: str = 'legacy',
    loss_report_dir: Path | None = None,
    max_loss_reports: int = 0,
    tag: str = 'eval',
    err_log_path: Path | None = None,
) -> dict:
    """使用固定种子考场评估胜率与行为诊断（主动换宠率、重复无收益防控率）。"""
    actor.eval()
    record = bool(loss_report_dir is not None and max_loss_reports > 0)
    env = LadderBattleEnvV3(
        mode=mode, max_turns=max_turns, use_pbrs=False, record_log=record,
        obs_version=obs_version, opp_obs_version='skip', seed=eval_base_seed,
    )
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
                    _safe_write_text(
                        loss_report_dir / f'{tag}_loss_{exported:02d}.md',
                        env.format_battle_report_md(),
                    )
            except Exception as exc:
                report = {
                    'stage': 'eval_v3', 'tag': tag, 'game_idx': g_idx, 'seed': g_seed,
                    'error': f'{type(exc).__name__}: {exc}', 'traceback': traceback.format_exc(),
                }
                if err_log_path is not None:
                    _safe_append_jsonl(err_log_path, report)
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
    obs_version: str = 'legacy',
) -> dict:
    """在相同固定种子考场让 V3.1/V4 与冻结的 V2 权重（actor_best_heuristic.pt）直接对抗。"""
    v2_actor = load_actor_bundle(v2_bundle_path, device=device)
    actor_v3.eval()
    env = LadderBattleEnvV3(
        mode=mode, max_turns=max_turns, use_pbrs=False,
        obs_version=obs_version, opp_obs_version='skip', seed=eval_base_seed,
    )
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


_V3_EVAL_WORKER: dict = {}


def _init_v3_eval_worker(cfg: dict):
    torch.set_num_threads(1)
    d2_dir = str(Path(__file__).resolve().parent.parent)
    if d2_dir not in sys.path:
        sys.path.insert(0, d2_dir)
    _V3_EVAL_WORKER['cfg'] = cfg
    _V3_EVAL_WORKER['actor'] = build_model_v3(cfg['arch'], **cfg['actor_cfg']).to('cpu')
    _V3_EVAL_WORKER['actor'].load_state_dict(cfg['actor_sd'])
    _V3_EVAL_WORKER['actor'].eval()
    _V3_EVAL_WORKER['base'] = load_actor_bundle_v3(cfg['baseline_path'], device='cpu')
    _V3_EVAL_WORKER['base'].eval()


def _run_one_v3_eval_game(task: tuple[int, int]) -> dict:
    g_seed, subject_side = task
    cfg = _V3_EVAL_WORKER['cfg']
    return _eval_single_v3_game(
        _V3_EVAL_WORKER['actor'],
        _V3_EVAL_WORKER['base'],
        g_seed=g_seed,
        subject_side=subject_side,
        mode=cfg['mode'],
        max_turns=cfg['max_turns'],
        obs_version=cfg['obs_version'],
        opp_obs_version=cfg['opp_obs_version'],
        device='cpu',
    )


@torch.no_grad()
def _eval_single_v3_game(
    actor,
    base_actor,
    *,
    g_seed: int,
    subject_side: int,
    mode: str,
    max_turns: int,
    obs_version: str,
    opp_obs_version: str,
    device: str,
) -> dict:
    opp_side = 1 - subject_side
    env_obs0 = obs_version if subject_side == 0 else opp_obs_version
    env_obs1 = opp_obs_version if subject_side == 0 else obs_version
    env = LadderBattleEnvV3(
        mode=mode, max_turns=max_turns, use_pbrs=False,
        obs_version=env_obs0, opp_obs_version=env_obs1, seed=g_seed,
    )
    (pub0, pub1), _, (m0, m1) = env.reset(seed=g_seed)
    h_subj = actor.init_hidden(1, device=device)
    h_opp = base_actor.init_hidden(1, device=device)
    done = False
    info = {'turn': 0, 'winner': -1, 'guard_diagnostics': ('', '')}
    free_sw = active_sw = noop_guard = action_steps = 0

    while not done:
        pending = env.pending_sides()
        legal_subj = env.legal_commands(subject_side)
        has_sk = any(c.startswith('m') for c in legal_subj)
        has_sw = any(c.startswith('s') for c in legal_subj)
        free_sw_now = (not pending) and has_sk and has_sw

        pub_subj, mask_subj = (pub0, m0) if subject_side == 0 else (pub1, m1)
        pub_opp, mask_opp = (pub1, m1) if subject_side == 0 else (pub0, m0)

        o_s = collate_public_obs_v3([pub_subj], device=device)
        mk_s = torch.tensor([mask_subj], dtype=torch.bool, device=device)
        a_s, _, _, h_subj, _ = actor.act(o_s, None, mk_s, h_subj, deterministic=True)

        o_o = collate_public_obs_v3([pub_opp], device=device)
        mk_o = torch.tensor([mask_opp], dtype=torch.bool, device=device)
        a_o, _, _, h_opp, _ = base_actor.act(o_o, None, mk_o, h_opp, deterministic=True)

        act_subj = int(a_s.item())
        act_opp = int(a_o.item())
        cmd_subj = env._cmd_from_action(subject_side, act_subj)
        a0, a1 = (act_subj, act_opp) if subject_side == 0 else (act_opp, act_subj)
        (pub0, pub1), _, (m0, m1), _, done, info = env.step(a0, a1)

        if not pending:
            action_steps += 1
        if free_sw_now:
            free_sw += 1
            if cmd_subj.startswith('s'):
                active_sw += 1
        if info['guard_diagnostics'][subject_side]:
            noop_guard += 1

    raw_w = int(info['winner'])
    result = 1 if raw_w == subject_side else (-1 if raw_w == opp_side else 0)
    return {
        'seed': g_seed,
        'subject_side': subject_side,
        'result': result,
        'turn': int(info['turn']),
        'free_sw': free_sw,
        'active_sw': active_sw,
        'noop_guard': noop_guard,
        'action_steps': action_steps,
    }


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
    obs_version: str = 'legacy',
    opp_obs_version: str | None = None,
    swapped_sides: bool = False,
    workers: int = 1,
) -> dict:
    """固定种子考场对抗冻结 V3/V3.2 权重（支持双边异构观测、换边对称、并行与主动换宠率统计）。"""
    base_actor = load_actor_bundle_v3(baseline_path, device=device)
    use_opp_ver = opp_obs_version or getattr(base_actor, 'obs_version', 'legacy')
    seeds = fixed_eval_seeds(games, eval_base_seed)
    sides = (0, 1) if swapped_sides else (0,)
    tasks = [(sd, s) for sd in seeds for s in sides]

    rows: list[dict] = []
    was_training = actor.training
    actor.eval()
    try:
        if workers > 1 and len(tasks) > 1:
            cpu_sd = {k: v.detach().cpu() for k, v in actor.state_dict().items()}
            wcfg = {
                'arch': getattr(actor, 'arch', 'v3_1'),
                'actor_cfg': dict(getattr(actor, 'config', {})),
                'actor_sd': cpu_sd,
                'baseline_path': str(baseline_path),
                'mode': mode,
                'max_turns': max_turns,
                'obs_version': obs_version,
                'opp_obs_version': use_opp_ver,
            }
            with ProcessPoolExecutor(max_workers=workers, initializer=_init_v3_eval_worker, initargs=(wcfg,)) as ex:
                futs = [ex.submit(_run_one_v3_eval_game, t) for t in tasks]
                for f in as_completed(futs):
                    try:
                        rows.append(f.result())
                    except Exception as exc:
                        print(f'[V31EvalWarn] skipped: {type(exc).__name__}: {exc}', flush=True)
        else:
            for sd, s in tasks:
                try:
                    rows.append(_eval_single_v3_game(
                        actor, base_actor, g_seed=sd, subject_side=s,
                        mode=mode, max_turns=max_turns,
                        obs_version=obs_version, opp_obs_version=use_opp_ver, device=device,
                    ))
                except Exception as exc:
                    print(f'[V31EvalWarn] seed={sd} side={s} skipped: {type(exc).__name__}: {exc}', flush=True)
    finally:
        if was_training:
            actor.train()

    if not rows:
        return {
            'games': 0, 'wins': 0, 'draws': 0, 'losses': 0,
            'win_rate': 0.0, 'score_rate': 0.0, 'draw_rate': 0.0,
            'seat0_wr': 0.0, 'seat1_wr': None, 'avg_turns': 0.0,
            'active_switch_rate': 0.0, 'repeat_noop_guard_rate': 0.0,
        }
    n = len(rows)
    wins = sum(1 for r in rows if r['result'] == 1)
    draws = sum(1 for r in rows if r['result'] == 0)
    losses = sum(1 for r in rows if r['result'] == -1)
    s0 = [r for r in rows if r['subject_side'] == 0]
    s1 = [r for r in rows if r['subject_side'] == 1]
    free_sw = sum(r['free_sw'] for r in rows)
    act_sw = sum(r['active_sw'] for r in rows)
    noop_g = sum(r['noop_guard'] for r in rows)
    act_steps = sum(r['action_steps'] for r in rows)
    w_pairs = t_pairs = l_pairs = 0
    if swapped_sides:
        by_seed: dict[int, list[dict]] = {}
        for r in rows:
            by_seed.setdefault(int(r['seed']), []).append(r)
        for pr in by_seed.values():
            if len(pr) != 2:
                continue
            sc = sum(1.0 if r['result'] == 1 else (0.5 if r['result'] == 0 else 0.0) for r in pr)
            if sc > 1.0:
                w_pairs += 1
            elif sc < 1.0:
                l_pairs += 1
            else:
                t_pairs += 1
    return {
        'games': n,
        'wins': wins,
        'draws': draws,
        'losses': losses,
        'win_rate': wins / n,
        'score_rate': (wins + 0.5 * draws) / n,
        'draw_rate': draws / n,
        'seat0_wr': (sum(1 for r in s0 if r['result'] == 1) / max(1, len(s0))),
        'seat1_wr': (sum(1 for r in s1 if r['result'] == 1) / len(s1)) if s1 else None,
        'w_pairs': w_pairs,
        't_pairs': t_pairs,
        'l_pairs': l_pairs,
        'avg_turns': sum(r['turn'] for r in rows) / n,
        'active_switch_rate': act_sw / max(1, free_sw),
        'repeat_noop_guard_rate': noop_g / max(1, act_steps),
    }


def _load_bc_demos_v3(
    path: Path,
    device: torch.device,
    *,
    expected_obs_version: str | None = None,
) -> tuple[dict, dict | None, dict]:
    with np.load(str(path), allow_pickle=False) as data:
        meta = json.loads(str(data['meta_json'])) if 'meta_json' in data else {}
        file_obs_ver = meta.get('obs_version', 'legacy')
        if expected_obs_version is not None and file_obs_ver != expected_obs_version:
            raise ValueError(
                f'BC 演示文件 {path} 的 obs_version={file_obs_ver} 与训练 --obs-version={expected_obs_version} 不一致'
            )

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
                dtype = _tensor_dtype_for_obs(name)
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
    gate_pos_weight: float = 1.0,
    seed: int = 42,
) -> dict:
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    ep_rng = random.Random(seed)
    is_v32 = getattr(model, 'arch', 'v3_1') in ('v3_2', 'v4')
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
                    gate_pos_weight=gate_pos_weight,
                )
            else:
                loss, acc = model.compute_bc_loss(
                    obs_b, mask_b, act_b, weights=w_b, label_smoothing=label_smoothing,
                    episode_ids=ep_b, gate_pos_weight=gate_pos_weight,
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


def run_gate_warmup_v3(
    model,
    train_split: dict,
    val_split: dict | None,
    *,
    epochs: int = 2,
    batch_size: int = 256,
    lr: float = 1e-4,
    label_smoothing: float = 0.05,
    gate_pos_weight: float = 3.0,
    seed: int = 42,
) -> dict:
    """极温和门控温启：冻结其余全部参数，仅以低学习率微调 gate_head.*。"""
    gate_params = []
    for name, p in model.named_parameters():
        is_gate = name.startswith(GATE_PREFIXES)
        p.requires_grad_(is_gate)
        if is_gate:
            gate_params.append(p)
    if not gate_params:
        for p in model.parameters():
            p.requires_grad_(True)
        return {'gate_warmup_epochs': 0, 'gate_warmup_skipped': True}

    before = evaluate_bc_metrics_v3(model, val_split)
    opt = torch.optim.Adam(gate_params, lr=float(lr), eps=1e-5)
    ep_rng = random.Random(seed + 106)
    is_v32 = getattr(model, 'arch', 'v3_1') in ('v3_2', 'v4')
    last_loss = 0.0
    try:
        model.train()
        for ep in range(1, epochs + 1):
            batches = _iter_episode_batches(train_split['episode_id'], max_batch_steps=batch_size, rng=ep_rng)
            ep_loss = 0.0
            cnt = 0
            for idx in batches:
                obs_b, mask_b, act_b, _, w_b, ep_b, sup_b = _slice_bc_batch(train_split, idx)
                if is_v32:
                    loss, _ = model.compute_bc_loss(
                        obs_b, mask_b, act_b, weights=w_b, label_smoothing=label_smoothing,
                        opp_actions=None, opp_pred_coef=0.0, episode_ids=ep_b,
                        gate_pos_weight=gate_pos_weight,
                    )
                else:
                    loss, _ = model.compute_bc_loss(
                        obs_b, mask_b, act_b, weights=w_b, label_smoothing=label_smoothing,
                        episode_ids=ep_b, gate_pos_weight=gate_pos_weight,
                    )
                opt.zero_grad(set_to_none=True)
                loss.backward()
                nn.utils.clip_grad_norm_(gate_params, 1.0)
                opt.step()
                bs = int(sup_b.sum().item()) or 1
                ep_loss += float(loss.item()) * bs
                cnt += bs
            last_loss = ep_loss / max(1, cnt)
    finally:
        for p in model.parameters():
            p.requires_grad_(True)

    after = evaluate_bc_metrics_v3(model, val_split)
    res = {
        'gate_warmup_epochs': int(epochs),
        'gate_warmup_lr': float(lr),
        'gate_pos_weight': float(gate_pos_weight),
        'gate_warmup_loss': round(last_loss, 4),
        'before_own_switch_prob': round(before['own_switch_prob'], 4) if before.get('own_switch_prob') is not None else None,
        'after_own_switch_prob': round(after['own_switch_prob'], 4) if after.get('own_switch_prob') is not None else None,
        'before_human_switch_top1': round(before['human_switch_top1'], 4) if before.get('human_switch_top1') is not None else None,
        'after_human_switch_top1': round(after['human_switch_top1'], 4) if after.get('human_switch_top1') is not None else None,
        'after_human_top1': round(after['human_top1'], 4) if after.get('human_top1') is not None else None,
    }
    print(f'[GateWarmup] {res}', flush=True)
    return res


def _save_best_ckpt(model, save_dir: Path, prefix: str, score_key: str, score: float, update: int, obs_version: str = 'legacy') -> None:
    _safe_torch_save({
        'arch': getattr(model, 'arch', 'v3_1'),
        'obs_version': obs_version,
        'schema_hash': B99_SCHEMA_HASH if obs_version == 'b99' else getattr(model, 'schema_hash', ''),
        'mechanism_vocab_hash': MECHANISM_VOCAB_HASH if getattr(model, 'arch', '') == 'v4' else getattr(model, 'mechanism_vocab_hash', ''),
        'model': model.state_dict(),
        'update': update,
        score_key: score,
    }, save_dir / f'{prefix}.pt')
    _export_actor_compat(model, save_dir / f'actor_{prefix}.pt', obs_version=obs_version)


def _save_best_heuristic(model, save_dir: Path, score: float, update: int, obs_version: str = 'legacy') -> None:
    _save_best_ckpt(model, save_dir, 'best_heuristic', 'vs_heuristic', score, update, obs_version=obs_version)


def load_init_actor_into_model(model: nn.Module, path: str | Path, device: torch.device) -> dict:
    """从 V3.2 Actor（如 run_g.pt）或已有 V4 权重热启动 Actor（保持 mech_adapter 零初始化）。"""
    ckpt = torch.load(str(path), map_location=device, weights_only=False)
    sd = ckpt.get('actor_state_dict')
    if sd is None:
        sd = ckpt.get('model', ckpt)
    dst_arch = getattr(model, 'arch', 'v3_1')
    src_arch = ckpt.get('arch') or (
        'v4' if any(k.startswith('mech_adapter.') for k in sd)
        else ('v3_2' if any('team_transformer' in k for k in sd) else 'v3_1')
    )
    filtered_sd = {
        k: v for k, v in sd.items()
        if not k.startswith('value_head.') and not k.startswith('public_value_head.')
    }
    res = model.load_state_dict(filtered_sd, strict=False)
    allow_missing = ('value_head.', 'public_value_head.')
    if src_arch == 'v3_2' and dst_arch == 'v4':
        allow_missing = allow_missing + ADAPTER_PREFIXES
    bad_missing = [k for k in res.missing_keys if not k.startswith(allow_missing)]
    bad_unexpected = [k for k in res.unexpected_keys if not k.startswith(('public_value_head.',))]
    if bad_missing or bad_unexpected:
        raise RuntimeError(
            f'init-actor 白名单校验失败 (src={src_arch}, dst={dst_arch}): '
            f'bad_missing={bad_missing[:10]}, bad_unexpected={bad_unexpected[:10]}'
        )
    skipped_critic = [k for k in sd if k.startswith('value_head.')]
    stats = {
        'src_arch': src_arch,
        'dst_arch': dst_arch,
        'loaded_keys': len(filtered_sd),
        'missing_allowed': len(res.missing_keys),
        'skipped_critic_keys': len(skipped_critic),
    }
    print(f'[InitActor] {path}: {stats}', flush=True)
    return stats


def load_init_critic_into_model(model: nn.Module, path: str | Path, device: torch.device) -> dict:
    """仅从含完整特权 Critic 的 checkpoint 加载 value_head.*，缺失或不匹配直接硬报错。"""
    ckpt = torch.load(str(path), map_location=device, weights_only=False)
    sd = ckpt.get('model') if isinstance(ckpt, dict) and 'model' in ckpt else ckpt
    if not isinstance(sd, dict):
        raise ValueError(f'init-critic 文件格式错误: {path}')
    vh_sd = {k: v for k, v in sd.items() if k.startswith(CRITIC_PREFIXES)}
    expected_vh = {k: v for k, v in model.state_dict().items() if k.startswith(CRITIC_PREFIXES)}
    if not vh_sd:
        raise ValueError(f'init-critic ({path}) 中未找到任何 value_head.* 权重，禁止静默随机初始化 Critic！')
    missing = sorted(set(expected_vh.keys()) - set(vh_sd.keys()))
    extra = sorted(set(vh_sd.keys()) - set(expected_vh.keys()))
    if missing or extra:
        raise ValueError(f'init-critic ({path}) 键集合不匹配: missing={missing}, extra={extra}')
    for k in expected_vh:
        if tuple(vh_sd[k].shape) != tuple(expected_vh[k].shape):
            raise ValueError(
                f'init-critic ({path}) 张量形状不匹配 {k}: src={tuple(vh_sd[k].shape)} vs dst={tuple(expected_vh[k].shape)}'
            )
    model.load_state_dict(vh_sd, strict=False)
    stats = {'loaded_critic_keys': len(vh_sd), 'src_path': str(path)}
    print(f'[InitCritic] {path}: {stats}', flush=True)
    return stats


def build_ppo_optimizer(model: nn.Module, args):
    """未指定分组 LR 时保持单组 Adam(args.lr)；指定任意分组 LR（含 gate_lr）时按组构建 Adam。
    严格仅接收 p.requires_grad == True 的参数，严禁把冻结参数放入优化器。
    """
    has_grouped = any(
        getattr(args, k, None) is not None
        for k in ('adapter_lr', 'critic_lr', 'heads_lr', 'backbone_lr', 'gate_lr')
    )
    if not has_grouped:
        trainable = [p for p in model.parameters() if p.requires_grad]
        if not trainable:
            raise RuntimeError('build_ppo_optimizer: 没有任何 requires_grad=True 的可训练参数')
        return torch.optim.Adam(trainable, lr=args.lr, eps=1e-5), False

    base_lr = float(args.lr)
    ad_lr = float(args.adapter_lr) if args.adapter_lr is not None else base_lr
    cr_lr = float(args.critic_lr) if args.critic_lr is not None else base_lr
    hd_lr = float(args.heads_lr) if args.heads_lr is not None else base_lr
    bb_lr = float(args.backbone_lr) if args.backbone_lr is not None else base_lr
    gt_lr = float(args.gate_lr) if args.gate_lr is not None else None

    ad_p, cr_p, hd_p, bb_p, gt_p = [], [], [], [], []
    for name, p in model.named_parameters():
        if not p.requires_grad:
            continue
        if name.startswith(ADAPTER_PREFIXES):
            ad_p.append(p)
        elif name.startswith(CRITIC_PREFIXES):
            cr_p.append(p)
        elif gt_lr is not None and name.startswith(GATE_PREFIXES):
            gt_p.append(p)
        elif name.startswith(HEAD_PREFIXES):
            hd_p.append(p)
        else:
            bb_p.append(p)
    groups = []
    if ad_p:
        groups.append({'params': ad_p, 'lr': ad_lr, 'name': 'adapter'})
    if cr_p:
        groups.append({'params': cr_p, 'lr': cr_lr, 'name': 'critic'})
    if gt_p:
        groups.append({'params': gt_p, 'lr': gt_lr, 'name': 'gate'})
    if hd_p:
        groups.append({'params': hd_p, 'lr': hd_lr, 'name': 'heads'})
    if bb_p:
        groups.append({'params': bb_p, 'lr': bb_lr, 'name': 'backbone'})
    if not groups:
        raise RuntimeError('build_ppo_optimizer: 没有任何 requires_grad=True 的可训练参数组')
    return torch.optim.Adam(groups, eps=1e-5), True


def _make_lr_scheduler(optimizer, lr_schedule: str, total_updates: int, critic_warmup_updates: int):
    eff_total = max(1, total_updates - critic_warmup_updates)
    if lr_schedule == 'constant':
        return None
    if lr_schedule == 'linear':
        def _fn(step_idx: int) -> float:
            prog = min(1.0, max(0.0, float(step_idx) / float(eff_total)))
            return max(0.1, 1.0 - 0.9 * prog)
        return torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda=_fn)
    if lr_schedule == 'cosine':
        def _fn(step_idx: int) -> float:
            prog = min(1.0, max(0.0, float(step_idx) / float(eff_total)))
            return 0.1 + 0.45 * (1.0 + math.cos(math.pi * prog))
        return torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda=_fn)
    raise ValueError(f'未知 lr_schedule: {lr_schedule}')


def _evaluate_sequences_with_logp_all(
    model,
    obs_seq: dict[str, torch.Tensor],
    priv_seq: torch.Tensor,
    mask_seq: torch.Tensor,
    act_seq: torch.Tensor,
    done_seq: torch.Tensor,
    h0: torch.Tensor,
    *,
    return_cond_logits: bool = False,
):
    """单次序列前向返回 (log_probs, entropy, values, feat_seq, log_probs_all)，不改动 model_v3.py。"""
    T, B = act_seq.shape
    flat_obs = {k: v.reshape(T * B, *v.shape[2:]) for k, v in obs_seq.items()}
    emb_flat, own_tok_flat = model.encode_public_with_tokens(flat_obs)
    mech_ctx_flat = getattr(model, '_last_mech_ctx', None)
    mech_ctx_seq = None
    if mech_ctx_flat is not None:
        uh, ah = mech_ctx_flat
        mech_ctx_seq = (
            uh.reshape(T, B, *uh.shape[1:]),
            ah.reshape(T, B, *ah.shape[1:]),
        )
    emb_seq = emb_flat.reshape(T, B, model.hidden_dim)
    own_tok_seq = own_tok_flat.reshape(T, B, 6, model.d_model)

    feats = []
    h = h0
    for t in range(T):
        out, h = model.gru(emb_seq[t : t + 1], h)
        feats.append(out.squeeze(0))
        if done_seq[t].any():
            keep = (~done_seq[t]).float().view(1, B, 1)
            h = h * keep

    feat_seq = torch.stack(feats, dim=0)
    _, sk_logits, sw_logits, log_probs_all = model._policy_parts(
        feat_seq, own_tok_seq, obs_seq['active_skill_ids'], obs_seq['active_skill_feats'], mask_seq,
        mech_ctx=mech_ctx_seq,
    )
    dist = Categorical(logits=log_probs_all)
    log_probs = dist.log_prob(act_seq)
    entropy = dist.entropy()
    values = model.value_head(torch.cat([feat_seq, priv_seq], dim=-1)).squeeze(-1)
    if return_cond_logits:
        return log_probs, entropy, values, feat_seq, log_probs_all, sk_logits, sw_logits
    return log_probs, entropy, values, feat_seq, log_probs_all


def train(args):
    validate_eval_u200_seed(args.eval_u200_seed, args.eval_u200_games)
    if float(args.anchor_opp_prob) > 0.0 and not args.anchor_opp_ckpt:
        raise ValueError('启用 --anchor-opp-prob > 0 时必须显式提供 --anchor-opp-ckpt')

    device = torch.device(args.device if (args.device == 'cpu' or torch.cuda.is_available()) else 'cpu')
    save_dir = Path(args.save_dir)
    pool_dir = save_dir / 'pool'
    loss_dir = save_dir / 'loss_reports'
    save_dir.mkdir(parents=True, exist_ok=True)
    pool_dir.mkdir(parents=True, exist_ok=True)

    obs_version = args.obs_version or ('b99' if args.arch == 'v4' else 'legacy')
    model = build_model_v3(args.arch, hidden_dim=args.hidden_dim).to(device)
    model.obs_version = obs_version
    is_v32 = getattr(model, 'arch', 'v3_1') in ('v3_2', 'v4')

    bc_train, bc_val, bc_meta = (None, None, {})
    if args.bc_demos:
        bc_path = Path(args.bc_demos)
        if not bc_path.exists():
            raise FileNotFoundError(f'找不到 V3 BC 演示文件: {bc_path}')
        bc_train, bc_val, bc_meta = _load_bc_demos_v3(bc_path, device, expected_obs_version=obs_version)
        print(f'[BC-{args.arch}] Loaded {bc_path}: train={bc_train["action"].shape[0]} val={bc_val["action"].shape[0] if bc_val else 0} obs={obs_version} meta={bc_meta}', flush=True)

    v2_path = Path(args.v2_baseline) if args.v2_baseline else None
    if v2_path is not None and not v2_path.exists():
        print(f'[Warn] v2_baseline 未找到，跳过对抗评估: {v2_path}', flush=True)
        v2_path = None
    v31_path = Path(args.v3_1_baseline) if args.v3_1_baseline else None
    if v31_path is not None and not v31_path.exists():
        print(f'[Warn] v3_1_baseline 未找到，跳过对抗评估: {v31_path}', flush=True)
        v31_path = None
    run_g_base_path = Path(args.run_g_baseline) if args.run_g_baseline else None
    if run_g_base_path is not None and not run_g_base_path.exists():
        print(f'[Warn] run_g_baseline 未找到，跳过对抗评估: {run_g_base_path}', flush=True)
        run_g_base_path = None
    u480_base_path = Path(args.u480_baseline) if args.u480_baseline else None
    if u480_base_path is not None and not u480_base_path.exists():
        print(f'[Warn] u480_baseline 未找到，跳过对抗评估: {u480_base_path}', flush=True)
        u480_base_path = None

    anchor_opp_path = Path(args.anchor_opp_ckpt) if args.anchor_opp_ckpt else None
    if anchor_opp_path is not None and not anchor_opp_path.exists():
        raise FileNotFoundError(f'找不到 anchor_opp_ckpt 权重: {anchor_opp_path}')

    selfplay_aux_ds = None
    if args.selfplay_aux_dir:
        selfplay_aux_ds = load_selfplay_trajectories(args.selfplay_aux_dir)
        print(
            f'[SelfPlayAux] Loaded {args.selfplay_aux_dir}: '
            f'train={selfplay_aux_ds["train_games"]}g/{len(selfplay_aux_ds["train_episodes"])}ep/{selfplay_aux_ds["train_steps"]}s '
            f'val={selfplay_aux_ds["val_games"]}g/{len(selfplay_aux_ds["val_episodes"])}ep/{selfplay_aux_ds["val_steps"]}s '
            f'sw_coef={args.opp_aux_sw_coef} act_coef={args.opp_aux_act_coef}',
            flush=True,
        )

    start_update = 1
    best_heuristic = -1.0
    best_v3_1 = -1.0
    best_run_g = -1.0
    best_u200 = -1.0
    pool_paths: list[Path] = sorted(pool_dir.glob('snap_*.pt'))
    pool_stats: dict[str, dict[str, float]] = {}
    latest_path = save_dir / 'latest.pt'
    resumed = False
    if args.resume and latest_path.exists():
        ckpt = torch.load(latest_path, map_location=device, weights_only=False)
        model.load_state_dict(ckpt['model'])
        start_update = int(ckpt.get('update', 0)) + 1
        pool_stats = dict(ckpt.get('pool_stats', {}))
        best_heuristic = float(ckpt.get('best_heuristic', -1.0))
        best_v3_1 = float(ckpt.get('best_v3_1', -1.0))
        best_run_g = float(ckpt.get('best_run_g', -1.0))
        best_u200 = float(ckpt.get('best_u200', -1.0))
        resumed = True
        print(f'[Resume-{args.arch}] Loaded {latest_path} at update {start_update - 1} (best_heur={best_heuristic:.3f}, best_v3_1={best_v3_1:.3f}, best_run_g={best_run_g:.3f}, best_u200={best_u200:.3f})', flush=True)
    else:
        if args.init_actor:
            load_init_actor_into_model(model, args.init_actor, device)
        if args.init_critic:
            load_init_critic_into_model(model, args.init_critic, device)

    freeze_trunk_and_opp = bool(getattr(args, 'freeze_trunk_and_opp', False))
    frozen_snapshot: dict[str, torch.Tensor] = {}
    eff_opp_pred_coef = float(args.opp_pred_coef)
    eff_opp_aux_sw_coef = float(args.opp_aux_sw_coef)
    eff_opp_aux_act_coef = float(args.opp_aux_act_coef)
    if freeze_trunk_and_opp:
        if eff_opp_pred_coef > 0.0 or eff_opp_aux_sw_coef > 0.0 or eff_opp_aux_act_coef > 0.0:
            print(
                f'[FreezeTrunkAndOpp] 自动跳过 opp_pred/opp_aux 反传 '
                f'(opp_pred={eff_opp_pred_coef}->0, aux_sw={eff_opp_aux_sw_coef}->0, aux_act={eff_opp_aux_act_coef}->0)，保留只读 val 评估',
                flush=True,
            )
        eff_opp_pred_coef = 0.0
        eff_opp_aux_sw_coef = 0.0
        eff_opp_aux_act_coef = 0.0
        freeze_info = apply_freeze_trunk_and_opp(model)
        frozen_snapshot = capture_frozen_snapshot(model)
        print(
            f"[FreezeTrunkAndOpp] trainable={freeze_info['trainable_tensors']}t/{freeze_info['trainable_params']}p "
            f"frozen={freeze_info['frozen_tensors']}t/{freeze_info['frozen_params']}p "
            f"by_prefix={freeze_info['trainable_by_prefix']}",
            flush=True,
        )

    optimizer, use_grouped_lr = build_ppo_optimizer(model, args)
    if freeze_trunk_and_opp:
        for grp in optimizer.param_groups:
            for p in grp['params']:
                if not p.requires_grad:
                    raise RuntimeError('优化器中混入了 requires_grad=False 的冻结参数！')
    if resumed and 'optimizer' in ckpt:
        try:
            optimizer.load_state_dict(ckpt['optimizer'])
        except Exception as exc:
            print(f'[ResumeWarn] optimizer state 跳过: {exc}', flush=True)
    lr_scheduler = _make_lr_scheduler(optimizer, args.lr_schedule, args.total_updates, args.critic_warmup_updates)

    if bc_train is not None and start_update == 1 and args.bc_pretrain_epochs > 0:
        bc_res = run_bc_pretrain_v3(
            model, bc_train, bc_val,
            epochs=args.bc_pretrain_epochs, batch_size=args.bc_batch_size,
            lr=args.bc_lr, label_smoothing=args.bc_label_smoothing,
            weight_decay=args.bc_weight_decay, opp_pred_coef=args.opp_pred_coef,
            gate_pos_weight=args.bc_gate_pos_weight, seed=args.seed,
        )
        _safe_torch_save({'arch': args.arch, 'obs_version': obs_version, 'model': model.state_dict(), 'bc_meta': bc_meta, 'bc_res': bc_res}, save_dir / 'bc_init.pt')
        if args.eval_games > 0:
            err_log = save_dir / 'ep_errs.log'
            r_rand = evaluate_vs_bot_v3(
                model, RandomBotV2, games=args.eval_games, mode='meta_teams',
                max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                obs_version=obs_version, tag='u000000_bc_rand', err_log_path=err_log,
            )
            r_heur = evaluate_vs_bot_v3(
                model, HeuristicBotV2, games=args.eval_games, mode='meta_teams',
                max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                obs_version=obs_version, loss_report_dir=loss_dir, max_loss_reports=args.export_loss_reports,
                tag='u000000_bc', err_log_path=err_log,
            )
            row = {
                'update': 0, 'arch': args.arch, 'obs_version': obs_version, 'phase': 'bc_pretrain', **bc_res,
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
                    obs_version=obs_version,
                )
                row['vs_v2_baseline'] = round(rv2['win_rate'], 3)
            if v31_path is not None:
                rv31 = evaluate_vs_v3_baseline(
                    model, v31_path, games=args.eval_games, mode='meta_teams',
                    max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                    obs_version=obs_version, swapped_sides=args.eval_swapped_sides, workers=args.eval_workers,
                )
                row['vs_v3_1'] = round(rv31['score_rate'], 3)
                if rv31['score_rate'] > best_v3_1:
                    best_v3_1 = rv31['score_rate']
                    _save_best_ckpt(model, save_dir, 'best_v3_1', 'vs_v3_1', best_v3_1, 0, obs_version=obs_version)
            if r_heur['win_rate'] > best_heuristic:
                best_heuristic = r_heur['win_rate']
                _save_best_heuristic(model, save_dir, best_heuristic, 0, obs_version=obs_version)
            _safe_append_jsonl(save_dir / 'metrics.jsonl', row)
            print(row, flush=True)
        optimizer, use_grouped_lr = build_ppo_optimizer(model, args)
        lr_scheduler = _make_lr_scheduler(optimizer, args.lr_schedule, args.total_updates, args.critic_warmup_updates)

    if bc_train is not None and start_update == 1 and args.gate_warmup_epochs > 0:
        gw_res = run_gate_warmup_v3(
            model, bc_train, bc_val,
            epochs=args.gate_warmup_epochs, batch_size=args.bc_batch_size,
            lr=args.gate_warmup_lr, label_smoothing=args.bc_label_smoothing,
            gate_pos_weight=args.bc_gate_pos_weight, seed=args.seed,
        )
        _safe_torch_save({'arch': args.arch, 'obs_version': obs_version, 'model': model.state_dict(), 'gw_res': gw_res}, save_dir / 'gate_warmup_init.pt')
        optimizer, use_grouped_lr = build_ppo_optimizer(model, args)
        lr_scheduler = _make_lr_scheduler(optimizer, args.lr_schedule, args.total_updates, args.critic_warmup_updates)

    if args.total_updates <= 0:
        return

    # 独立冻结参考模型（绝不与训练模型共享实例，防止 _last_mech_ctx 串扰）
    ref_model = None
    ref_obs_version = obs_version
    extra_p0_obs_version = None
    if args.anchor_kl_coef > 0.0:
        if args.ref_model:
            ref_model = load_actor_bundle_v3(args.ref_model, device=device)
            ref_obs_version = args.ref_obs_version or getattr(ref_model, 'obs_version', 'legacy')
        else:
            ref_model = copy.deepcopy(model).to(device)
            ref_obs_version = args.ref_obs_version or obs_version
        ref_model.eval()
        for p in ref_model.parameters():
            p.requires_grad_(False)
        if ref_obs_version != obs_version:
            extra_p0_obs_version = ref_obs_version
        print(f'[AnchorKL] coef={args.anchor_kl_coef} ref_arch={ref_model.arch} ref_obs={ref_obs_version} (separate_instance=True)', flush=True)

    # 动态同构对手模型（专用于 pfsp / self，绝不与外部 legacy 固定对手混用）
    opp_model = copy.deepcopy(model).to(device)
    opp_model.eval()
    for p in opp_model.parameters():
        p.requires_grad_(False)

    # 独立异构固定对手容器（各自保留独立 obs_version）
    fixed_opps: dict[str, dict] = {}
    if args.run_g_opp and args.run_g_opp_prob > 0.0:
        m_rg = load_actor_bundle_v3(args.run_g_opp, device=device)
        m_rg.eval()
        for p in m_rg.parameters():
            p.requires_grad_(False)
        fixed_opps['fixed_run_g'] = {
            'model': m_rg,
            'obs_version': args.run_g_obs_version or getattr(m_rg, 'obs_version', 'legacy'),
            'prob': float(args.run_g_opp_prob),
        }
        print(f"[FixedOpp] fixed_run_g prob={args.run_g_opp_prob} obs={fixed_opps['fixed_run_g']['obs_version']}", flush=True)
    if args.u480_opp and args.u480_opp_prob > 0.0:
        m_u = load_actor_bundle_v3(args.u480_opp, device=device)
        m_u.eval()
        for p in m_u.parameters():
            p.requires_grad_(False)
        fixed_opps['fixed_u480'] = {
            'model': m_u,
            'obs_version': args.u480_obs_version or getattr(m_u, 'obs_version', 'legacy'),
            'prob': float(args.u480_opp_prob),
        }
        print(f"[FixedOpp] fixed_u480 prob={args.u480_opp_prob} obs={fixed_opps['fixed_u480']['obs_version']}", flush=True)

    anchor_opp_model = None
    anchor_opp_obs_ver = obs_version
    if anchor_opp_path is not None:
        anchor_opp_model = load_actor_bundle_v3(anchor_opp_path, device=device)
        anchor_opp_model.eval()
        for p in anchor_opp_model.parameters():
            p.requires_grad_(False)
        anchor_opp_obs_ver = getattr(anchor_opp_model, 'obs_version', obs_version)
        print(
            f'[AnchorOpp] path={anchor_opp_path} prob={args.anchor_opp_prob} '
            f'obs={anchor_opp_obs_ver} eval_games={args.eval_u200_games} eval_seed={args.eval_u200_seed}',
            flush=True,
        )

    eff_probs = compute_effective_opp_probs(
        args,
        {fk: fobj['prob'] for fk, fobj in fixed_opps.items()},
        float(args.anchor_opp_prob) if anchor_opp_model is not None else 0.0,
    )
    if eff_probs['anchor_u200'] > 0.0:
        print(f'[OppPoolRenorm] {eff_probs}', flush=True)

    rng = random.Random(args.seed)
    bc_n = int(bc_train['action'].shape[0]) if bc_train is not None else 0
    bc_aux_horizon = int(args.bc_aux_horizon) if int(args.bc_aux_horizon) > 0 else max(1, int(args.total_updates * 0.25))

    init_mode = 'meta_teams' if args.pool_mode == 'curriculum' else args.pool_mode
    vec = SubprocLadderVecEnvV3(
        args.num_envs,
        base_seed=args.seed,
        mode=init_mode,
        max_turns=args.max_turns,
        use_pbrs=(not args.no_pbrs and float(args.pbrs_scale) > 0.0),
        pbrs_gamma=args.gamma,
        pbrs_scale=float(args.pbrs_scale),
        jitter_pct=args.jitter_pct,
        shuffle_lead=args.shuffle_lead,
        obs_version=obs_version,
        opp_obs_version=obs_version,
        extra_p0_obs_version=extra_p0_obs_version,
    )

    try:
        batch = vec.reset_all()
        pub0_list = [b[0][0] for b in batch]
        priv0 = np.array([b[1][0] for b in batch], dtype=np.float32)
        mask0 = np.array([b[2][0] for b in batch], dtype=bool)
        pub1_list = [b[0][1] for b in batch]
        mask1 = np.array([b[2][1] for b in batch], dtype=bool)
        pub0_ref_list = vec.get_pub0_refs() if extra_p0_obs_version is not None else list(pub0_list)

        h0 = model.init_hidden(args.num_envs, device=device)
        h1 = opp_model.init_hidden(args.num_envs, device=device)
        h_ref = ref_model.init_hidden(args.num_envs, device=device) if ref_model is not None else None
        cur_opp_obs_ver = obs_version
        prev_warmup = None

        for update in range(start_update, args.total_updates + 1):
            t_start = time.perf_counter()
            is_warmup = (update <= args.critic_warmup_updates)
            if is_warmup != prev_warmup:
                for name, p in model.named_parameters():
                    if is_warmup:
                        p.requires_grad_(name.startswith(CRITIC_PREFIXES))
                    elif freeze_trunk_and_opp:
                        p.requires_grad_(name.startswith(FREEZE_TRUNK_AND_OPP_TRAINABLE_PREFIXES))
                    else:
                        p.requires_grad_(True)
                if freeze_trunk_and_opp:
                    set_frozen_modules_eval(model)
                prev_warmup = is_warmup
            if freeze_trunk_and_opp:
                set_frozen_modules_eval(model)

            frac = 1.0 - (update - 1) / max(1, args.total_updates)
            ent_coef = args.ent_end + (args.ent_start - args.ent_end) * max(0.0, frac)
            cur_mode = _pick_mode(args.pool_mode, rng, args.meta_pool_ratio)
            vec.set_mode(cur_mode)

            # 对手采样（支持 anchor_u200 / coach / tactical / rotation / fixed_run_g / fixed_u480 / pfsp / self）
            r_opp = rng.random()
            cum = 0.0
            selected_snap: Path | None = None
            active_opp_model = None
            desired_opp_obs_ver = obs_version
            opp_kind = 'self'

            if eff_probs['anchor_u200'] > 0.0 and r_opp < (cum := cum + eff_probs['anchor_u200']):
                opp_kind = 'anchor_u200'
                active_opp_model = anchor_opp_model
                desired_opp_obs_ver = anchor_opp_obs_ver
            elif r_opp < (cum := cum + eff_probs['coach']):
                opp_kind = 'coach'
                desired_opp_obs_ver = 'skip'
            elif r_opp < (cum := cum + eff_probs['tactical']):
                opp_kind = 'tactical'
                desired_opp_obs_ver = 'skip'
            elif r_opp < (cum := cum + eff_probs['rotation']):
                opp_kind = 'rotation'
                desired_opp_obs_ver = 'skip'
            else:
                picked_fixed = False
                for fk, fobj in fixed_opps.items():
                    if r_opp < (cum := cum + eff_probs['fixed'][fk]):
                        opp_kind = fk
                        active_opp_model = fobj['model']
                        desired_opp_obs_ver = fobj['obs_version']
                        picked_fixed = True
                        break
                if not picked_fixed:
                    if pool_paths and r_opp < cum + eff_probs['pfsp']:
                        opp_kind = 'pfsp'
                        selected_snap = _sample_pfsp_snapshot(pool_paths, pool_stats, rng)
                        opp_model.load_state_dict(torch.load(selected_snap, map_location=device, weights_only=False))
                        opp_model.eval()
                    else:
                        opp_kind = 'self'
                        opp_model.load_state_dict(model.state_dict())
                        opp_model.eval()
                    active_opp_model = opp_model
                    desired_opp_obs_ver = obs_version

            if desired_opp_obs_ver != cur_opp_obs_ver:
                pub1_list = vec.set_opp_obs_version(desired_opp_obs_ver)
                cur_opp_obs_ver = desired_opp_obs_ver
                h1 = active_opp_model.init_hidden(args.num_envs, device=device) if active_opp_model is not None else opp_model.init_hidden(args.num_envs, device=device)
            elif active_opp_model is not None and h1.shape[-1] != getattr(active_opp_model, 'hidden_dim', h1.shape[-1]):
                h1 = active_opp_model.init_hidden(args.num_envs, device=device)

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
            ref_probs_buf = torch.zeros((T, B, ACTION_DIM), dtype=torch.float32, device=device) if (ref_model is not None and not is_warmup) else None

            h0_start = h0.detach().clone()
            ep_wins = ep_cnt = ep_turns = ep_errs = 0
            tr_free_sw = tr_act_sw = 0

            for t in range(T):
                o0_t = collate_public_obs_v3(pub0_list, device=device)
                p0_t = torch.from_numpy(priv0).to(device)
                m0_t = torch.from_numpy(mask0).to(device)
                a0, lp0, v0, h0, _ = model.act(o0_t, p0_t, m0_t, h0)

                if ref_model is not None and h_ref is not None:
                    with torch.no_grad():
                        o_ref_t = collate_public_obs_v3(pub0_ref_list, device=device) if extra_p0_obs_version is not None else o0_t
                        _, _, _, h_ref, r_probs = ref_model.act(o_ref_t, None, m0_t, h_ref, deterministic=True)
                        if ref_probs_buf is not None:
                            ref_probs_buf[t] = r_probs

                if opp_kind == 'coach':
                    a1_list = [-1] * B
                elif opp_kind == 'tactical':
                    a1_list = [-2] * B
                elif opp_kind == 'rotation':
                    a1_list = [-3] * B
                else:
                    o1_t = collate_public_obs_v3(pub1_list, device=device)
                    m1_t = torch.from_numpy(mask1).to(device)
                    a1, _, _, h1, _ = active_opp_model.act(o1_t, None, m1_t, h1)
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
                        if ep_info.get('free_switch_opportunity'):
                            tr_free_sw += 1
                            if ep_info.get('active_switch'):
                                tr_act_sw += 1
                    pub0_list[i] = pb[0]
                    priv0[i] = pv[0]
                    mask0[i] = ms[0]
                    pub1_list[i] = pb[1]
                    mask1[i] = ms[1]
                    if extra_p0_obs_version is not None:
                        pub0_ref_list[i] = ep_info.get('pub0_ref', pb[0]) if ep_info else pb[0]
                    if dn:
                        h0[:, i, :] = 0.0
                        h1[:, i, :] = 0.0
                        if h_ref is not None:
                            h_ref[:, i, :] = 0.0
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
            if (not is_warmup) and bc_train is not None and args.bc_aux_coef > 0.0 and update <= bc_aux_horizon:
                bc_aux_cur = args.bc_aux_coef * max(0.0, 1.0 - (update - 1) / bc_aux_horizon)

            pg_losses, vf_losses, ent_vals, bc_aux_vals, opp_losses, anc_kl_vals = [], [], [], [], [], []
            for _ in range(args.ppo_epochs):
                perm = torch.randperm(B, device=device)
                for start in range(0, B, mb_size):
                    idx = perm[start : start + mb_size]
                    if is_warmup:
                        # Critic-only warmup: 仅更新 value_head.*
                        _, _, new_val = model.evaluate_sequences(
                            slice_public_obs_v3(obs_seq, idx),
                            priv_buf[:, idx],
                            mask_buf[:, idx],
                            act_buf[:, idx],
                            done_bool[:, idx],
                            h0_start[:, idx],
                        )
                        vf_loss = 0.5 * ((new_val - ret[:, idx]) ** 2).mean()
                        loss = args.vf_coef * vf_loss
                        optimizer.zero_grad(set_to_none=True)
                        loss.backward()
                        vh_params = [p for n, p in model.named_parameters() if n.startswith(CRITIC_PREFIXES) and p.grad is not None]
                        nn.utils.clip_grad_norm_(vh_params, 0.5)
                        optimizer.step()
                        pg_losses.append(0.0)
                        vf_losses.append(float(vf_loss.item()))
                        ent_vals.append(0.0)
                        continue

                    sk_logits_mb = None
                    sw_logits_mb = None
                    if ref_probs_buf is not None and is_v32:
                        new_lp, ent, new_val, feat_seq, log_probs_all, sk_logits_mb, sw_logits_mb = _evaluate_sequences_with_logp_all(
                            model,
                            slice_public_obs_v3(obs_seq, idx),
                            priv_buf[:, idx],
                            mask_buf[:, idx],
                            act_buf[:, idx],
                            done_bool[:, idx],
                            h0_start[:, idx],
                            return_cond_logits=True,
                        )
                        if eff_opp_pred_coef <= 0.0:
                            feat_seq = None
                    elif is_v32 and eff_opp_pred_coef > 0.0:
                        new_lp, ent, new_val, feat_seq = model.evaluate_sequences(
                            slice_public_obs_v3(obs_seq, idx),
                            priv_buf[:, idx],
                            mask_buf[:, idx],
                            act_buf[:, idx],
                            done_bool[:, idx],
                            h0_start[:, idx],
                            return_opp_preds=True,
                        )
                        log_probs_all = None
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
                        log_probs_all = None

                    ratio = torch.exp(new_lp - logp_buf[:, idx])
                    mb_adv = adv[:, idx]
                    s1 = ratio * mb_adv
                    s2 = torch.clamp(ratio, 1.0 - args.clip_coef, 1.0 + args.clip_coef) * mb_adv
                    pg_loss = -torch.min(s1, s2).mean()
                    vf_loss = 0.5 * ((new_val - ret[:, idx]) ** 2).mean()
                    ent_loss = ent.mean()
                    loss = pg_loss + args.vf_coef * vf_loss - ent_coef * ent_loss

                    if ref_probs_buf is not None and log_probs_all is not None and args.anchor_kl_coef > 0.0:
                        rp = ref_probs_buf[:, idx]
                        anc_kl = compute_anchor_kl_v3(
                            args.anchor_kl_mode, log_probs_all, rp, mask_buf[:, idx],
                            sk_logits=sk_logits_mb, sw_logits=sw_logits_mb,
                        )
                        loss = loss + args.anchor_kl_coef * anc_kl
                        anc_kl_vals.append(float(anc_kl.item()))

                    if feat_seq is not None:
                        op_loss = model.compute_opp_pred_loss(feat_seq, opp_act_buf[:, idx])
                        loss = loss + eff_opp_pred_coef * op_loss
                        opp_losses.append(float(op_loss.item()))

                    if bc_aux_cur > 0.0 and bc_n > 0:
                        b_idx = _iter_episode_batches(bc_train['episode_id'], max_batch_steps=args.bc_batch_size, rng=rng)[0]
                        obs_b, mask_b, act_b, opp_b, w_b, ep_b, _ = _slice_bc_batch(bc_train, b_idx)
                        if is_v32:
                            aux_loss, _ = model.compute_bc_loss(
                                obs_b, mask_b, act_b, weights=w_b, label_smoothing=args.bc_label_smoothing,
                                opp_actions=opp_b, opp_pred_coef=eff_opp_pred_coef, episode_ids=ep_b,
                                gate_pos_weight=args.bc_gate_pos_weight,
                            )
                        else:
                            aux_loss, _ = model.compute_bc_loss(
                                obs_b, mask_b, act_b, weights=w_b, label_smoothing=args.bc_label_smoothing,
                                episode_ids=ep_b, gate_pos_weight=args.bc_gate_pos_weight,
                            )
                        loss = loss + bc_aux_cur * aux_loss
                        bc_aux_vals.append(float(aux_loss.item()))

                    optimizer.zero_grad(set_to_none=True)
                    loss.backward()
                    grad_params = [p for p in model.parameters() if p.requires_grad and p.grad is not None]
                    nn.utils.clip_grad_norm_(grad_params, 0.5)
                    optimizer.step()
                    pg_losses.append(float(pg_loss.item()))
                    vf_losses.append(float(vf_loss.item()))
                    ent_vals.append(float(ent_loss.item()))

            opp_aux_res = None
            if (not is_warmup) and selfplay_aux_ds is not None and (eff_opp_aux_sw_coef > 0.0 or eff_opp_aux_act_coef > 0.0):
                opp_aux_res = run_selfplay_opp_aux_step(
                    model,
                    optimizer,
                    selfplay_aux_ds['train_episodes'],
                    selfplay_aux_ds['obs_keys'],
                    device,
                    rng,
                    sw_coef=eff_opp_aux_sw_coef,
                    act_coef=eff_opp_aux_act_coef,
                    num_batches=args.opp_aux_batches,
                    seq_len=args.opp_aux_seq_len,
                    batch_eps=args.opp_aux_batch_eps,
                    grad_clip=0.5,
                )

            if lr_scheduler is not None and not is_warmup:
                lr_scheduler.step()

            dt = time.perf_counter() - t_start
            sps = (T * B) / max(1e-6, dt)
            log_row = {
                'update': update, 'arch': args.arch, 'obs_version': obs_version,
                'phase': 'critic_warmup' if is_warmup else 'ppo',
                'mode': cur_mode, 'opp': opp_kind,
                'sps': round(sps, 1),
                'pg_loss': round(float(np.mean(pg_losses)), 4),
                'vf_loss': round(float(np.mean(vf_losses)), 4),
                'entropy': round(float(np.mean(ent_vals)), 4),
                'bc_aux_coef': round(bc_aux_cur, 4),
                'train_active_switch_rate': round(tr_act_sw / max(1, tr_free_sw), 4),
                'ep_win': round(ep_wins / max(1, ep_cnt), 3),
                'ep_cnt': ep_cnt, 'ep_errs': ep_errs,
                'avg_turn': round(ep_turns / max(1, ep_cnt), 1),
            }
            if opp_aux_res is not None and opp_aux_res['opp_aux_loss'] is not None:
                log_row['opp_aux_loss'] = opp_aux_res['opp_aux_loss']
                log_row['opp_aux_sw_ce'] = opp_aux_res['opp_aux_sw_ce']
                log_row['opp_aux_act_ce'] = opp_aux_res['opp_aux_act_ce']
            if anc_kl_vals:
                log_row['anchor_kl'] = round(float(np.mean(anc_kl_vals)), 5)
                log_row['anchor_kl_mode'] = args.anchor_kl_mode
            if opp_losses:
                log_row['opp_pred_loss'] = round(float(np.mean(opp_losses)), 4)
            if bc_aux_vals:
                log_row['bc_aux_loss'] = round(float(np.mean(bc_aux_vals)), 4)

            if ep_errs > 0:
                err_reports = vec.get_error_reports()
                if err_reports:
                    for rep in err_reports:
                        _safe_append_jsonl(save_dir / 'ep_errs.log', {'update': update, **rep})

            if (not is_warmup) and update % args.pool_interval == 0:
                if frozen_snapshot:
                    assert_frozen_tensors_unchanged(model, frozen_snapshot, context=f'snap_u{update}')
                snap_p = pool_dir / f'snap_{update:06d}.pt'
                _safe_torch_save(model.state_dict(), snap_p)
                pool_paths.append(snap_p)

            if update % args.eval_interval == 0 or update == args.total_updates:
                err_log = save_dir / 'ep_errs.log'
                r_rand = evaluate_vs_bot_v3(
                    model, RandomBotV2, games=args.eval_games, mode='meta_teams',
                    max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                    obs_version=obs_version, tag=f'u{update:06d}_rand', err_log_path=err_log,
                )
                r_heur = evaluate_vs_bot_v3(
                    model, HeuristicBotV2, games=args.eval_games, mode='meta_teams',
                    max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                    obs_version=obs_version, loss_report_dir=loss_dir, max_loss_reports=args.export_loss_reports,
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
                        obs_version=obs_version,
                    )
                    log_row['vs_v2_baseline'] = round(rv2['win_rate'], 3)
                if v31_path is not None:
                    rv31 = evaluate_vs_v3_baseline(
                        model, v31_path, games=args.eval_games, mode='meta_teams',
                        max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                        obs_version=obs_version, swapped_sides=args.eval_swapped_sides, workers=args.eval_workers,
                    )
                    log_row['vs_v3_1'] = round(rv31['score_rate'], 3)
                    if rv31['score_rate'] > best_v3_1:
                        best_v3_1 = rv31['score_rate']
                        _save_best_ckpt(model, save_dir, 'best_v3_1', 'vs_v3_1', best_v3_1, update, obs_version=obs_version)
                if run_g_base_path is not None:
                    rrg = evaluate_vs_v3_baseline(
                        model, run_g_base_path, games=args.eval_games, mode='meta_teams',
                        max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                        obs_version=obs_version, opp_obs_version=args.run_g_obs_version,
                        swapped_sides=args.eval_swapped_sides, workers=args.eval_workers,
                    )
                    log_row['vs_run_g_raw'] = round(rrg['score_rate'], 4)
                    log_row['vs_run_g_active_sw'] = round(rrg['active_switch_rate'], 4)
                    if (not is_warmup) and rrg['score_rate'] > best_run_g:
                        best_run_g = rrg['score_rate']
                        _save_best_ckpt(model, save_dir, 'best_run_g', 'vs_run_g_raw', best_run_g, update, obs_version=obs_version)
                if u480_base_path is not None:
                    ru4 = evaluate_vs_v3_baseline(
                        model, u480_base_path, games=args.eval_games, mode='meta_teams',
                        max_turns=args.max_turns, device=str(device), eval_base_seed=args.eval_seed,
                        obs_version=obs_version, opp_obs_version=args.u480_obs_version,
                        swapped_sides=args.eval_swapped_sides, workers=args.eval_workers,
                    )
                    log_row['vs_u480_raw'] = round(ru4['score_rate'], 4)
                    log_row['vs_u480_active_sw'] = round(ru4['active_switch_rate'], 4)

                sp_val_metrics = None
                if selfplay_aux_ds is not None:
                    sp_val_metrics = evaluate_selfplay_opp_val(
                        model,
                        selfplay_aux_ds['val_episodes'],
                        selfplay_aux_ds['obs_keys'],
                        device,
                        seq_len=args.opp_aux_seq_len,
                        batch_episodes=max(16, int(args.opp_aux_batch_eps)),
                    )
                    for k_sp in ('sp_val_opp_sw_auc', 'sp_val_opp_sw_nll', 'sp_val_opp_sw_mean_pred', 'sp_val_opp_act_top1'):
                        log_row[k_sp] = sp_val_metrics.get(k_sp)

                if anchor_opp_path is not None and int(args.eval_u200_games) > 0:
                    ru200 = evaluate_vs_v3_baseline(
                        model, anchor_opp_path, games=int(args.eval_u200_games) // 2, mode='meta_teams',
                        max_turns=args.max_turns, device=str(device), eval_base_seed=int(args.eval_u200_seed),
                        obs_version=obs_version, opp_obs_version=anchor_opp_obs_ver,
                        swapped_sides=True, workers=args.eval_workers,
                    )
                    log_row['eval_vs_u200_wr'] = round(ru200['win_rate'], 4)
                    log_row['eval_vs_u200_pairs'] = {'w': ru200['w_pairs'], 't': ru200['t_pairs'], 'l': ru200['l_pairs']}
                    log_row['eval_vs_u200_active_sw_rate'] = round(ru200['active_switch_rate'], 4)
                    save_ok, gate_reason = should_save_best_u200(
                        eval_vs_u200_wr=ru200['win_rate'],
                        best_vs_u200_wr=best_u200,
                        require_opp_gate=(selfplay_aux_ds is not None),
                        sp_val_opp_sw_auc=sp_val_metrics.get('sp_val_opp_sw_auc') if sp_val_metrics else None,
                        sp_val_opp_sw_mean_pred=sp_val_metrics.get('sp_val_opp_sw_mean_pred') if sp_val_metrics else None,
                        min_opp_auc=args.best_u200_min_opp_auc,
                        max_opp_sw_pred=args.best_u200_max_opp_sw_pred,
                        is_warmup=is_warmup,
                    )
                    log_row['best_u200_saved'] = save_ok
                    log_row['best_u200_gate_reason'] = gate_reason
                    if save_ok:
                        if frozen_snapshot:
                            assert_frozen_tensors_unchanged(model, frozen_snapshot, context=f'best_u200_u{update}')
                        best_u200 = float(ru200['win_rate'])
                        _save_best_ckpt(model, save_dir, 'best_u200', 'eval_vs_u200_wr', best_u200, update, obs_version=obs_version)

                if r_heur['win_rate'] > best_heuristic:
                    if frozen_snapshot:
                        assert_frozen_tensors_unchanged(model, frozen_snapshot, context=f'best_heur_u{update}')
                    best_heuristic = r_heur['win_rate']
                    _save_best_heuristic(model, save_dir, best_heuristic, update, obs_version=obs_version)

                if frozen_snapshot:
                    n_verified = assert_frozen_tensors_unchanged(model, frozen_snapshot, context=f'latest_u{update}')
                    log_row['frozen_tensors_verified'] = n_verified
                    set_frozen_modules_eval(model)

                _safe_torch_save({
                    'arch': args.arch,
                    'obs_version': obs_version,
                    'schema_hash': B99_SCHEMA_HASH if obs_version == 'b99' else '',
                    'mechanism_vocab_hash': MECHANISM_VOCAB_HASH if args.arch == 'v4' else '',
                    'model': model.state_dict(),
                    'optimizer': optimizer.state_dict(),
                    'update': update,
                    'pool_stats': pool_stats,
                    'best_heuristic': best_heuristic,
                    'best_v3_1': best_v3_1,
                    'best_run_g': best_run_g,
                    'best_u200': best_u200,
                    'args': vars(args),
                }, latest_path)
                _export_actor_compat(model, save_dir / 'actor_latest.pt', obs_version=obs_version)

            _safe_append_jsonl(save_dir / 'metrics.jsonl', log_row)
            print(log_row, flush=True)
    finally:
        vec.close()


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='V3.2 / V4 明牌 6v6 通用多宠 PPO 训练器')
    p.add_argument('--arch', choices=('v3_1', 'v3_2', 'v4'), default='v3_2')
    p.add_argument('--obs-version', choices=('legacy', 'b95', 'b99'), default=None, help='默认 v4->b99，其余->legacy')
    p.add_argument('--init-actor', type=str, default='', help='热启动 Actor 权重路径（如 run_g.pt）')
    p.add_argument('--init-critic', type=str, default='', help='热启动 Critic 权重路径（如 best_v3_1.pt，须含 value_head.*）')
    p.add_argument('--critic-warmup-updates', type=int, default=0, help='前 N 个 update 仅更新 value_head.*')
    p.add_argument('--adapter-lr', type=float, default=None)
    p.add_argument('--critic-lr', type=float, default=None)
    p.add_argument('--heads-lr', type=float, default=None)
    p.add_argument('--gate-lr', type=float, default=None, help='可选单独为 gate_head.* 设置学习率')
    p.add_argument('--backbone-lr', type=float, default=None)
    p.add_argument('--lr-schedule', choices=('constant', 'linear', 'cosine'), default='constant')
    p.add_argument('--anchor-kl-coef', type=float, default=0.0)
    p.add_argument('--anchor-kl-mode', choices=('coupled', 'decoupled'), default='coupled', help='decoupled 时仅锚定条件技能/换宠分布，释放 gate_head')
    p.add_argument('--ref-model', type=str, default='', help='独立冻结参考模型路径（留空则深拷贝热启动初始模型）')
    p.add_argument('--ref-obs-version', choices=('', 'legacy', 'b95', 'b99'), default='')
    p.add_argument('--run-g-opp', type=str, default='', help='固定 run_g 对手权重路径')
    p.add_argument('--run-g-opp-prob', type=float, default=0.0)
    p.add_argument('--run-g-obs-version', choices=('legacy', 'b95', 'b99'), default='legacy')
    p.add_argument('--u480-opp', type=str, default='', help='固定 u480 对手权重路径')
    p.add_argument('--u480-opp-prob', type=float, default=0.0)
    p.add_argument('--u480-obs-version', choices=('legacy', 'b95', 'b99'), default='legacy')
    p.add_argument('--run-g-baseline', type=str, default='')
    p.add_argument('--u480-baseline', type=str, default='')
    p.add_argument('--eval-swapped-sides', action='store_true')
    p.add_argument('--eval-workers', type=int, default=1)
    p.add_argument('--pool-mode', choices=('meta_teams', 'meta_pool', 'full_pool', 'curriculum'), default='curriculum')
    p.add_argument('--meta-pool-ratio', type=float, default=0.20)
    p.add_argument('--coach-prob', type=float, default=0.15)
    p.add_argument('--tactical-prob', type=float, default=0.10)
    p.add_argument('--rotation-prob', type=float, default=0.0, help='纯通用高频轮转对手 RotationBotV3 采样占比')
    p.add_argument('--pfsp-prob', type=float, default=0.45)
    p.add_argument('--num-envs', type=int, default=12)
    p.add_argument('--rollout-steps', type=int, default=128)
    p.add_argument('--total-updates', '--updates', dest='total_updates', type=int, default=500)
    p.add_argument('--anchor-opp-ckpt', type=str, default='', help='冻结的 u200 对手权重路径（未传关闭）')
    p.add_argument('--anchor-opp-prob', type=float, default=0.0, help='rollout 对阵冻结 u200 的采样占比（默认 0.0）')
    p.add_argument('--eval-u200-games', type=int, default=0, help='耦合换边 vs u200 Raw 评测局数（偶数，0 关闭）')
    p.add_argument('--eval-u200-seed', type=int, default=650000, help='vs u200 评测起始种子（硬断言 < 700000）')
    p.add_argument('--selfplay-aux-dir', type=str, default='', help='Batch 107b 分片目录（未传关闭对手头辅助监督）')
    p.add_argument('--opp-aux-sw-coef', type=float, default=0.0, help='对手主动换宠无加权 CE 辅助系数（默认 0.0）')
    p.add_argument('--opp-aux-act-coef', type=float, default=0.0, help='对手动作 CE 辅助系数（默认 0.0）')
    p.add_argument('--opp-aux-batches', type=int, default=2, help='每次 update 抽取的截断 BPTT 辅助批数')
    p.add_argument('--opp-aux-seq-len', type=int, default=64, help='辅助监督截断 BPTT 长度')
    p.add_argument('--opp-aux-batch-eps', type=int, default=16, help='辅助监督每批并行轨迹数')
    p.add_argument('--best-u200-min-opp-auc', type=float, default=0.65, help='保存 actor_best_u200.pt 最低 opp_sw_auc 门槛')
    p.add_argument('--best-u200-max-opp-sw-pred', type=float, default=0.035, help='保存 actor_best_u200.pt 最高 mean_pred_opp_sw 门槛')
    p.add_argument('--freeze-trunk-and-opp', action='store_true', default=False, help='冻结主干/GRU/对手头及机制上游，仅训练策略头/策略机制下游与 Critic')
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
    p.add_argument('--pbrs-scale', type=float, default=0.10, help='PBRS 势函数塑形缩放系数（0.0 等价关闭）')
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
    p.add_argument('--bc-aux-horizon', type=int, default=0, help='BC 辅助监督线性退火截止 update（0 表示沿用 total_updates*0.25）')
    p.add_argument('--bc-gate-pos-weight', type=float, default=1.0, help='自由换宠正例 BC 损失加权倍数')
    p.add_argument('--gate-warmup-epochs', type=int, default=0, help='仅微调 gate_head.* 的温和温启轮数')
    p.add_argument('--gate-warmup-lr', type=float, default=1e-4, help='门控温启学习率')
    p.add_argument('--v2-baseline', type=str, default='')
    p.add_argument('--v3-1-baseline', type=str, default='')
    p.add_argument('--save-dir', type=str, default='D2/ai_v3/checkpoints')
    p.add_argument('--resume', action='store_true')
    p.add_argument('--device', type=str, default='cuda')
    p.add_argument('--seed', type=int, default=42)
    return p.parse_args(argv)


if __name__ == '__main__':
    train(parse_args())
