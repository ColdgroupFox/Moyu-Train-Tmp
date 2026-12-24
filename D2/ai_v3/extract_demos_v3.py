"""从真实天梯录像集提取纯净明牌 6v6 胜局专家样本 -> D2/ai_v3/human_demos_v3.npz。"""
import argparse
import io
import json
from pathlib import Path
import random
import sys
import tempfile
import zipfile

D2_DIR = Path(__file__).resolve().parent.parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import numpy as np

from ai_v3.mechanisms99 import B99_SCHEMA_HASH, MECHANISM_VOCAB_HASH
from ai_v3.obs_v3 import (
    EventTrackerV3,
    action_to_idx,
    extract_public_obs_v3,
    legal_mask,
)
import ladder
import replay_diff_audit as rda


DEFAULT_ZIP_CANDIDATES = (
    Path(r'C:\Users\Cold Fox\Downloads\战斗录像集1.zip'),
    Path(r'C:\Users\Cold Fox\Desktop\Personal\ROCO\逆向\ForumLadder\战斗录像集1.zip'),
)


def _find_default_source() -> Path:
    for p in DEFAULT_ZIP_CANDIDATES:
        if p.exists():
            return p
    return DEFAULT_ZIP_CANDIDATES[0]


def _collect_pairs_from_zip(zf: zipfile.ZipFile, out_pairs: dict[str, dict]) -> None:
    for name in zf.namelist():
        if name.endswith('.zip'):
            try:
                with zipfile.ZipFile(io.BytesIO(zf.read(name))) as inner_zf:
                    _collect_pairs_from_zip(inner_zf, out_pairs)
            except Exception:
                continue
        elif name.endswith('.evidence.json'):
            stem = name[:-14].split('/')[-1]
            out_pairs.setdefault(stem, {}).setdefault('ev_bytes', zf.read(name))
        elif name.endswith('.jsonl'):
            stem = name[:-6].split('/')[-1]
            out_pairs.setdefault(stem, {}).setdefault('jl_bytes', zf.read(name))


def _collect_pairs(src: Path) -> dict[str, dict]:
    pairs: dict[str, dict] = {}
    if src.is_file() and src.suffix.lower() == '.zip':
        with zipfile.ZipFile(src) as zf:
            _collect_pairs_from_zip(zf, pairs)
    else:
        raise FileNotFoundError(f'找不到录像源: {src}')
    return {k: v for k, v in pairs.items() if 'ev_bytes' in v and 'jl_bytes' in v}


def _determine_self_won(d: dict, obs: dict[int, dict]) -> bool | None:
    if obs:
        last_round = max(obs.keys())
        for b in obs[last_round].get('blocks', []):
            if b.get('kind') == 'action' and b.get('skillType') == 4:
                side = (b.get('actor') or {}).get('side')
                if side == 'rival':
                    return True
                if side == 'self':
                    return False
    for ev in reversed(d.get('events') or []):
        if ev.get('phase') == 'result':
            own_hp = int((ev.get('clientOwn') or {}).get('hp', -1))
            riv_hp = int((ev.get('clientRival') or {}).get('hp', -1))
            if own_hp > 0 and riv_hp == 0:
                return True
            if riv_hp > 0 and own_hp == 0:
                return False
            break
    return None


def _obs_np_dtype(key: str):
    if key.endswith('_ids'):
        return np.int64
    if key.endswith('_known') or key.endswith('_applicable'):
        return np.bool_
    return np.float32


def _mask_unobservable_replay_b99(pub: dict) -> dict:
    """单视角真人录像无法可靠还原的敌侧内部机制位：保留 applicable 不变，诚实标 known=False 且值写 0.0。"""
    if 'unit_mechanisms' not in pub:
        return pub
    uv = pub['unit_mechanisms']
    uk = pub['unit_mechanisms_known']
    ua = pub['unit_mechanisms_applicable']
    # 敌方 6 槽 (6..11) 的内部入场保护余次(12)、自动续段余次(17)、末段标志(18)、下一击增益(20)
    for slot in range(6, 12):
        for dim in (12, 17, 18, 20):
            if ua[slot][dim]:
                uk[slot][dim] = False
                uv[slot][dim] = 0.0
            else:
                uk[slot][dim] = False
                uv[slot][dim] = 0.0
    return pub


def _pack_samples(samples: list[dict]) -> dict[str, np.ndarray]:
    if not samples:
        raise ValueError('未提取到任何有效 V3.1 专家样本')
    obs_keys = list(samples[0]['obs'].keys())
    packed: dict[str, np.ndarray] = {}
    for k in obs_keys:
        arr = np.array([s['obs'][k] for s in samples])
        packed[k] = arr.astype(_obs_np_dtype(k))
    packed['mask'] = np.array([s['mask'] for s in samples], dtype=bool)
    packed['action'] = np.array([s['action'] for s in samples], dtype=np.int64)
    packed['opp_action'] = np.array([s.get('opp_action', -1) for s in samples], dtype=np.int64)
    packed['weight'] = np.array([s['weight'] for s in samples], dtype=np.float32)
    packed['episode_id'] = np.array([s['episode_id'] for s in samples], dtype=np.int64)
    packed['step_idx'] = np.array([s['step_idx'] for s in samples], dtype=np.int64)
    packed['supervise_mask'] = np.array([s['supervise_mask'] for s in samples], dtype=bool)
    return packed


def extract_demos_v3(
    src_path: Path,
    out_path: Path,
    *,
    val_ratio: float = 0.15,
    seed: int = 42,
    obs_version: str = 'legacy',
) -> dict:
    if obs_version not in ('legacy', 'b95', 'b99'):
        raise ValueError(f'未知 obs_version: {obs_version}')
    pairs = _collect_pairs(src_path)
    pets_cat = rda.q.p.source.catalog()[0]
    skills_cat = rda.q.catalog()
    pets_cat, skills_cat = rda._augment_cats_with_p13(pets_cat, skills_cat)

    match_records: list[dict] = []
    stats = {
        'total_pairs': len(pairs),
        'ladder_6v6_aligned': 0,
        'ladder_6v6_self_wins': 0,
        'used_matches': 0,
        'skipped_unloaded': 0,
        'skipped_steps_err': 0,
        'skipped_steps_filter': 0,
        'pre_obs_illegal_own': 0,
        'pre_obs_illegal_opp': 0,
        'replay_patched_steps': 0,
        'active_switches': 0,
        'free_switch_steps': 0,
        'opp_pet_sum': 0,
        'opp_skill_sum': 0,
    }

    with tempfile.TemporaryDirectory(prefix='roco_human_demos_v3_') as td:
        td_path = Path(td)
        for idx, (stem, entry) in enumerate(sorted(pairs.items())):
            try:
                d = json.loads(entry['ev_bytes'].decode('utf-8'))
                jp = td_path / f'{idx:04d}.jsonl'
                jp.write_bytes(entry['jl_bytes'])
                m = rda.q.p.inspect(d, jp)
            except Exception:
                continue

            if m.get('evidence') != 'aligned' or not m.get('finished'):
                continue
            op = m.get('opening') or {}
            # 仅保留完整天梯 6v6（mode == 17 且双方满编 6 宠）
            if int(op.get('mode') or 0) != 17:
                continue
            self_op_pets = (op.get('teams') or {}).get('self', {}).get('pets', [])
            rival_op_pets = (op.get('teams') or {}).get('rival', {}).get('pets', [])
            if len(self_op_pets) != 6 or len(rival_op_pets) != 6:
                continue
            stats['ladder_6v6_aligned'] += 1

            obs = {e['round']: e for e in rda.q.p.raw.settlements(m)}
            if not obs:
                continue
            self_won = _determine_self_won(d, obs)
            if self_won is not True:
                continue
            stats['ladder_6v6_self_wins'] += 1

            ctxs = list(rda.q.contexts(d, m))
            slot_to_idx = {0: {}, 1: {}}
            teams, pid_to_slot = rda._build_match_rosters(
                ctxs, obs, pets_cat,
                opening=op,
                battle_bonuses=False,
                slot_to_idx_out=slot_to_idx,
            )
            if len(teams[0]) != 6 or len(teams[1]) != 6:
                stats['skipped_unloaded'] += 1
                continue

            slots, indices = rda._official_slots(op, ctxs, pid_to_slot, slot_to_idx=slot_to_idx)
            g = ladder.LadderGame([teams[0], teams[1]], seed=42)
            tracker = EventTrackerV3()
            tracker.reset(g)
            ctx_by_round = {n: view for n, view, _, _ in ctxs if view}
            bench_state: dict = {}
            total_turns = max(obs.keys())
            match_weight = 1.25 if total_turns >= 20 else 1.0

            match_samples: list[dict] = []
            for n, ev in sorted(obs.items()):
                view = ctx_by_round.get(n)
                if not view:
                    continue
                previous = obs.get(n - 1, {})
                rda._sync_prior_rival_pp(g, previous, op, indices)
                view = rda._after_items(view, previous)
                if not rda._sync_round_state(g, view, pid_to_slot, round_no=n, bench_state=bench_state, slot_to_idx=slot_to_idx):
                    continue
                issues, _ = [], []
                c0, c1 = rda._extract_cmds(
                    g, ev, view, pid_to_slot, slots, ctx_by_round.get(n + 1), issues, None, slot_to_idx=slot_to_idx,
                )
                if not c0 or not c1:
                    rda._record_bench_from_blocks(g, ev.get('blocks', []), bench_state, skipped_turn=True, indices=indices)
                    continue
                rda._expire_skipped_yanxia(g, view, obs, n)
                rda._sync_own_pp(g, view['clientOwn'], pid_to_slot, slot_to_idx=slot_to_idx)

                # 先冻结仅基于行动前公开状态构建的观测与合法掩码，严禁被后续回放同步补丁污染！
                legal_cmds0 = list(g.legal(0))
                opp_legal_pre = list(g.legal(1))
                mask0 = legal_mask(legal_cmds0 or ['wait'])
                pub0 = extract_public_obs_v3(g, 0, tracker, version=obs_version)
                if obs_version == 'b99':
                    pub0 = _mask_unobservable_replay_b99(pub0)

                act0_raw = action_to_idx(c0) if c0 in ('m0', 'm1', 'm2', 'm3', 's0', 's1', 's2', 's3', 's4', 's5') else -1
                opp_act_raw = action_to_idx(c1) if c1 in ('m0', 'm1', 'm2', 'm3', 's0', 's1', 's2', 's3', 's4', 's5') else -1
                own_legal_pre = (0 <= act0_raw <= 9 and mask0[act0_raw] and sum(mask0) > 1)
                opp_legal_pre_ok = (0 <= opp_act_raw <= 9 and c1 in opp_legal_pre)

                if not own_legal_pre:
                    stats['pre_obs_illegal_own'] += 1
                    stats['skipped_steps_filter'] += 1
                if not opp_legal_pre_ok:
                    stats['pre_obs_illegal_opp'] += 1

                # 为保证 GRU 按局连续传递隐状态，所有对齐回合均保留 (episode_id, step_idx)；
                # 非法/未公开标签仅屏蔽监督损失与评估计分，绝不打断时间序列。
                if own_legal_pre:
                    has_sk = any(c.startswith('m') for c in legal_cmds0)
                    has_sw = any(c.startswith('s') for c in legal_cmds0)
                    if has_sk and has_sw:
                        stats['free_switch_steps'] += 1
                        if act0_raw >= 4:
                            stats['active_switches'] += 1
                    stats['opp_pet_sum'] += sum(1 for pid in pub0['opp_pet_ids'] if pid > 0)
                    stats['opp_skill_sum'] += sum(1 for row in pub0['opp_skill_ids'] for sid in row if sid > 0)
                    act0_stored = act0_raw
                    sup_ok = True
                    step_weight = match_weight
                else:
                    first_legal = next((i for i, v in enumerate(mask0) if v), 0)
                    act0_stored = first_legal
                    sup_ok = False
                    step_weight = 0.0

                match_samples.append({
                    'obs': pub0,
                    'mask': mask0,
                    'action': act0_stored,
                    'opp_action': opp_act_raw if opp_legal_pre_ok else -1,
                    'weight': step_weight,
                    'episode_id': len(match_records),
                    'step_idx': len(match_samples),
                    'supervise_mask': sup_ok,
                })

                # 仅在观测冻结并入队后，才为推进同步回放引擎做残留状态补齐（不回写决策前观测）
                patched_this_step = False
                for si, cmd in ((0, c0), (1, c1)):
                    if cmd.startswith('m'):
                        k = int(cmd[1:])
                        slot = g.battle.teams[si].active
                        if g.pp[si][slot][k] <= 0:
                            g.pp[si][slot][k] = 1
                            patched_this_step = True
                    local = g.info(si)[1].get('local', {})
                    lock = local.get('induce')
                    if lock and cmd != f'm{lock[0]}' and cmd not in g.legal(si):
                        local.pop('induce', None)
                        local.pop('induce_detached', None)
                        local.pop('induce_source', None)
                        patched_this_step = True
                    if cmd != 'wait' and cmd not in g.legal(si) and 'wait' in g.legal(si):
                        local.pop('follow', None)
                        if local.get('cannot_act_turn') == g.turn:
                            local.pop('cannot_act_turn', None)
                        front = g.battle.teams[si].front
                        for _ctrl in ('迷惑', '冰冻', '睡眠', '恐惧', '麻醉', '石化'):
                            if _ctrl in front.ticks:
                                front.ticks.pop(_ctrl, None)
                                patched_this_step = True
                if patched_this_step:
                    stats['replay_patched_steps'] += 1

                active_before = (g.battle.teams[0].active, g.battle.teams[1].active)
                slot_hp_before = ([m.hp for m in g.battle.teams[0].members], [m.hp for m in g.battle.teams[1].members])
                slot_max_hp = ([m.maximum for m in g.battle.teams[0].members], [m.maximum for m in g.battle.teams[1].members])
                sh_before = (g.battle.teams[0].front.shield, g.battle.teams[1].front.shield)
                ticks_before = (set(g.battle.teams[0].front.ticks.keys()), set(g.battle.teams[1].front.ticks.keys()))
                stages_before = (dict(g.battle.teams[0].front.stages), dict(g.battle.teams[1].front.stages))
                skills_before = (list(g.spec[0][active_before[0]].skills), list(g.spec[1][active_before[1]].skills))
                w_before = g.fields.weather.active
                e_before = g.fields.environment.active

                try:
                    events = g.step_fast(c0, c1)
                except Exception:
                    stats['skipped_steps_err'] += 1
                    continue

                tracker.update_from_events(
                    g,
                    events,
                    (c0, c1),
                    active_before,
                    slot_hp_before,
                    slot_max_hp,
                    sh_before,
                    ticks_before,
                    is_replacement=False,
                    weather_changed=(g.fields.weather.active != w_before),
                    env_changed=(g.fields.environment.active != e_before),
                    own_stages_before=stages_before,
                    own_skills_before=skills_before,
                )

            if any(s['supervise_mask'] for s in match_samples):
                stats['used_matches'] += 1
                match_records.append({
                    'stem': stem,
                    'turns': total_turns,
                    'samples': match_samples,
                })

    rng = random.Random(seed)
    rng.shuffle(match_records)
    n_val = max(1, int(round(len(match_records) * val_ratio))) if len(match_records) >= 2 else 0
    val_matches = match_records[:n_val]
    train_matches = match_records[n_val:] if n_val else match_records

    train_samples = [s for m in train_matches for s in m['samples']]
    val_samples = [s for m in val_matches for s in m['samples']]

    payload: dict[str, np.ndarray] = {}
    for k, v in _pack_samples(train_samples).items():
        payload[f'train_{k}'] = v
    if val_samples:
        for k, v in _pack_samples(val_samples).items():
            payload[f'val_{k}'] = v

    # 统计仅以 supervise_mask==True 的有效监督步为分母
    sup_total = sum(1 for s in train_samples if s['supervise_mask']) + sum(1 for s in val_samples if s['supervise_mask'])
    total_steps = len(train_samples) + len(val_samples)
    meta = {
        'total_pairs': stats['total_pairs'],
        'ladder_6v6_aligned': stats['ladder_6v6_aligned'],
        'ladder_6v6_self_wins': stats['ladder_6v6_self_wins'],
        'used_matches': stats['used_matches'],
        'skipped_unloaded': stats['skipped_unloaded'],
        'skipped_steps_err': stats['skipped_steps_err'],
        'skipped_steps_filter': stats['skipped_steps_filter'],
        'pre_obs_illegal_own': stats['pre_obs_illegal_own'],
        'pre_obs_illegal_opp': stats['pre_obs_illegal_opp'],
        'replay_patched_steps': stats['replay_patched_steps'],
        'train_matches': len(train_matches),
        'val_matches': len(val_matches),
        'train_steps': len(train_samples),
        'val_steps': len(val_samples),
        'total_steps': total_steps,
        'total_valid_steps': sup_total,
        'active_switches': stats['active_switches'],
        'free_switch_steps': stats['free_switch_steps'],
        'active_switch_ratio': round(stats['active_switches'] / max(1, stats['free_switch_steps']), 4),
        'avg_opp_visible_pets': round(stats['opp_pet_sum'] / max(1, sup_total), 2),
        'avg_opp_visible_skills': round(stats['opp_skill_sum'] / max(1, sup_total), 2),
        'val_ratio': val_ratio,
        'seed': seed,
        'obs_version': obs_version,
        'schema_hash': B99_SCHEMA_HASH if obs_version == 'b99' else '',
        'mechanism_vocab_hash': MECHANISM_VOCAB_HASH if obs_version == 'b99' else '',
        'source': str(src_path),
    }
    payload['meta_json'] = np.array(json.dumps(meta, ensure_ascii=False))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(str(out_path), **payload)
    meta['file_size_mb'] = round(out_path.stat().st_size / (1024 * 1024), 3)
    return meta


def main():
    p = argparse.ArgumentParser(description='从真实天梯录像提取明牌 6v6 胜局专家样本 (human_demos_v3.npz)')
    p.add_argument('--source', type=str, default=str(_find_default_source()))
    p.add_argument('--out', type=str, default=str(Path(__file__).resolve().parent / 'human_demos_v3.npz'))
    p.add_argument('--val-ratio', type=float, default=0.15)
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--obs-version', choices=('legacy', 'b95', 'b99'), default='legacy')
    args = p.parse_args()
    meta = extract_demos_v3(Path(args.source), Path(args.out), val_ratio=args.val_ratio, seed=args.seed, obs_version=args.obs_version)
    print(json.dumps(meta, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
