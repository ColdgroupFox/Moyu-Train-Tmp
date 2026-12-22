"""从真实天梯录像集（嵌套 zip / 目录）提取零泄露胜方专家决策样本 -> D2/ai_v2/human_demos.npz。"""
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

from ai_v2.obs_v2 import (
    ACTION_DIM,
    PublicBattleTracker,
    action_to_idx,
    extract_public_obs_v2,
    legal_mask,
    summarize_turn_events_v2,
    zero_delta,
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


def _collect_pairs_from_zip(zf: zipfile.ZipFile, out_pairs: dict[str, dict], source_tag: str) -> None:
    """递归扫描 zip 及其嵌套子 zip，按对局 stem 去重配对 (.evidence.json, .jsonl)。"""
    for name in zf.namelist():
        if name.endswith('.zip'):
            try:
                inner_bytes = zf.read(name)
                with zipfile.ZipFile(io.BytesIO(inner_bytes)) as inner_zf:
                    _collect_pairs_from_zip(inner_zf, out_pairs, f'{source_tag}!{name}')
            except Exception:
                continue
        elif name.endswith('.evidence.json'):
            stem = name[:-14].split('/')[-1]
            entry = out_pairs.setdefault(stem, {})
            if 'ev_bytes' not in entry:
                entry['ev_bytes'] = zf.read(name)
                entry['ev_src'] = f'{source_tag}!{name}'
        elif name.endswith('.jsonl'):
            stem = name[:-6].split('/')[-1]
            entry = out_pairs.setdefault(stem, {})
            if 'jl_bytes' not in entry:
                entry['jl_bytes'] = zf.read(name)
                entry['jl_src'] = f'{source_tag}!{name}'


def _collect_pairs(src: Path) -> dict[str, dict]:
    pairs: dict[str, dict] = {}
    if src.is_file() and src.suffix.lower() == '.zip':
        with zipfile.ZipFile(src) as zf:
            _collect_pairs_from_zip(zf, pairs, src.name)
    elif src.is_dir():
        for fp in sorted(src.rglob('*')):
            if fp.is_file() and fp.suffix.lower() == '.zip':
                try:
                    with zipfile.ZipFile(fp) as zf:
                        _collect_pairs_from_zip(zf, pairs, fp.name)
                except Exception:
                    continue
            elif fp.is_file() and fp.name.endswith('.evidence.json'):
                stem = fp.name[:-14]
                pairs.setdefault(stem, {})['ev_bytes'] = fp.read_bytes()
            elif fp.is_file() and fp.name.endswith('.jsonl'):
                stem = fp.name[:-6]
                pairs.setdefault(stem, {})['jl_bytes'] = fp.read_bytes()
    else:
        raise FileNotFoundError(f'找不到录像源: {src}')
    return {k: v for k, v in pairs.items() if 'ev_bytes' in v and 'jl_bytes' in v}


def _determine_self_won(d: dict, obs: dict[int, dict]) -> bool | None:
    """判定 self 是否获胜：True=self胜, False=self负, None=无法判定。"""
    if obs:
        last_round = max(obs.keys())
        for b in obs[last_round].get('blocks', []):
            if b.get('kind') == 'action' and b.get('skillType') == 4:
                side = (b.get('actor') or {}).get('side')
                if side == 'rival':
                    return True
                if side == 'self':
                    return False

    evs = d.get('events') or []
    for ev in reversed(evs):
        if ev.get('phase') == 'result':
            own_hp = int((ev.get('clientOwn') or {}).get('hp', -1))
            riv_hp = int((ev.get('clientRival') or {}).get('hp', -1))
            if own_hp > 0 and riv_hp == 0:
                return True
            if riv_hp > 0 and own_hp == 0:
                return False
            break
    return None


def _pack_samples(samples: list[dict]) -> dict[str, np.ndarray]:
    if not samples:
        raise ValueError('未提取到任何有效专家样本')
    obs_keys = list(samples[0]['obs'].keys())
    packed: dict[str, np.ndarray] = {}
    for k in obs_keys:
        arr = np.array([s['obs'][k] for s in samples])
        if k.endswith('_ids'):
            packed[k] = arr.astype(np.int64)
        else:
            packed[k] = arr.astype(np.float32)
    packed['mask'] = np.array([s['mask'] for s in samples], dtype=bool)
    packed['action'] = np.array([s['action'] for s in samples], dtype=np.int64)
    packed['weight'] = np.array([s['weight'] for s in samples], dtype=np.float32)
    return packed


def extract_demos(
    src_path: Path,
    out_path: Path,
    *,
    include_loser: bool = False,
    val_ratio: float = 0.15,
    seed: int = 42,
) -> dict:
    pairs = _collect_pairs(src_path)
    pets_cat = rda.q.p.source.catalog()[0]
    skills_cat = rda.q.catalog()
    pets_cat, skills_cat = rda._augment_cats_with_p13(pets_cat, skills_cat)

    match_records: list[dict] = []
    stats = {
        'total_pairs': len(pairs),
        'aligned_finished': 0,
        'self_wins': 0,
        'self_losses': 0,
        'unknown_outcome': 0,
        'used_matches': 0,
        'skipped_unloaded': 0,
        'skipped_steps_err': 0,
        'skipped_steps_filter': 0,
        'active_switches': 0,
    }

    with tempfile.TemporaryDirectory(prefix='roco_human_demos_') as td:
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
            stats['aligned_finished'] += 1

            obs = {e['round']: e for e in rda.q.p.raw.settlements(m)}
            if not obs:
                continue
            self_won = _determine_self_won(d, obs)
            if self_won is True:
                stats['self_wins'] += 1
            elif self_won is False:
                stats['self_losses'] += 1
            else:
                stats['unknown_outcome'] += 1
                continue

            if not self_won and not include_loser:
                continue

            ctxs = list(rda.q.contexts(d, m))
            slot_to_idx = {0: {}, 1: {}}
            teams, pid_to_slot = rda._build_match_rosters(
                ctxs, obs, pets_cat,
                opening=m.get('opening'),
                battle_bonuses=False,
                slot_to_idx_out=slot_to_idx,
            )
            if not teams[0] or not teams[1]:
                stats['skipped_unloaded'] += 1
                continue

            slots, indices = rda._official_slots(
                m.get('opening') or {}, ctxs, pid_to_slot, slot_to_idx=slot_to_idx,
            )
            g = ladder.LadderGame([teams[0], teams[1]], seed=42)
            tracker = PublicBattleTracker()
            tracker.reset(g.battle.teams[0].active, g.battle.teams[1].active)
            last_delta = (zero_delta(), zero_delta())
            ctx_by_round = {n: view for n, view, _, _ in ctxs if view}
            bench_state: dict = {}
            total_turns = max(obs.keys())
            match_weight = 1.25 if total_turns >= 20 else 1.0
            if not self_won:
                match_weight = 0.5

            match_samples: list[dict] = []
            for n, ev in sorted(obs.items()):
                view = ctx_by_round.get(n)
                if not view:
                    continue
                previous = obs.get(n - 1, {})
                rda._sync_prior_rival_pp(g, previous, m.get('opening') or {}, indices)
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
                own_v = view['clientOwn']
                rda._sync_own_pp(g, own_v, pid_to_slot, slot_to_idx=slot_to_idx)

                # 为同步回放安全补齐残留状态（仅影响无法对齐的边缘回合）
                for si, cmd in ((0, c0), (1, c1)):
                    if cmd.startswith('m'):
                        k = int(cmd[1:])
                        slot = g.battle.teams[si].active
                        if g.pp[si][slot][k] <= 0:
                            g.pp[si][slot][k] = 1
                    local = g.info(si)[1].get('local', {})
                    lock = local.get('induce')
                    if lock and cmd != f'm{lock[0]}' and cmd not in g.legal(si):
                        local.pop('induce', None)
                        local.pop('induce_detached', None)
                        local.pop('induce_source', None)
                    if cmd != 'wait' and cmd not in g.legal(si) and 'wait' in g.legal(si):
                        local.pop('follow', None)
                        if local.get('cannot_act_turn') == g.turn:
                            local.pop('cannot_act_turn', None)
                        front = g.battle.teams[si].front
                        for _ctrl in ('迷惑', '冰冻', '睡眠', '恐惧', '麻醉', '石化'):
                            front.ticks.pop(_ctrl, None)

                # 在 g.step 之前采样 side=0 的零泄露公开观测与合法掩码
                legal_cmds0 = g.legal(0)
                mask0 = legal_mask(legal_cmds0 or ['wait'])
                pub0 = extract_public_obs_v2(g, 0, last_delta[0], tracker)
                act0 = action_to_idx(c0) if c0 in ('m0', 'm1', 'm2', 'm3', 's0', 's1', 's2', 's3', 's4', 's5') else -1
                if 0 <= act0 <= 9 and mask0[act0] and sum(mask0) > 1:
                    match_samples.append({
                        'obs': pub0,
                        'mask': mask0,
                        'action': act0,
                        'weight': match_weight,
                    })
                    if act0 >= 4:
                        stats['active_switches'] += 1
                else:
                    stats['skipped_steps_filter'] += 1

                active_before = (g.battle.teams[0].active, g.battle.teams[1].active)
                hp_before = (g.battle.teams[0].front.hp, g.battle.teams[1].front.hp)
                max_hp = (g.battle.teams[0].front.maximum, g.battle.teams[1].front.maximum)
                sh_before = (g.battle.teams[0].front.shield, g.battle.teams[1].front.shield)
                ticks_before = (
                    set(g.battle.teams[0].front.ticks.keys()),
                    set(g.battle.teams[1].front.ticks.keys()),
                )
                w_before = g.fields.weather.active
                e_before = g.fields.environment.active

                try:
                    events = g.step_fast(c0, c1)
                except Exception:
                    stats['skipped_steps_err'] += 1
                    continue

                active_after = (g.battle.teams[0].active, g.battle.teams[1].active)
                hp_after = (g.battle.teams[0].front.hp, g.battle.teams[1].front.hp)
                sh_after = (g.battle.teams[0].front.shield, g.battle.teams[1].front.shield)
                ticks_after = (
                    set(g.battle.teams[0].front.ticks.keys()),
                    set(g.battle.teams[1].front.ticks.keys()),
                )
                tracker.update_from_events(
                    events,
                    (c0, c1),
                    active_before,
                    active_after,
                    front_hp_before=hp_before,
                    front_hp_after=hp_after,
                    ticks_before=ticks_before,
                    ticks_after=ticks_after,
                )
                last_delta = summarize_turn_events_v2(
                    events,
                    (c0, c1),
                    hp_before,
                    max_hp,
                    hp_after,
                    sh_before,
                    sh_after,
                    g.fields.weather.active != w_before,
                    g.fields.environment.active != e_before,
                )

            if match_samples:
                stats['used_matches'] += 1
                match_records.append({
                    'stem': stem,
                    'turns': total_turns,
                    'self_won': bool(self_won),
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

    total_valid = len(train_samples) + len(val_samples)
    meta = {
        **stats,
        'train_matches': len(train_matches),
        'val_matches': len(val_matches),
        'train_steps': len(train_samples),
        'val_steps': len(val_samples),
        'total_valid_steps': total_valid,
        'active_switch_ratio': round(stats['active_switches'] / max(1, total_valid), 4),
        'include_loser': include_loser,
        'val_ratio': val_ratio,
        'seed': seed,
        'source': str(src_path),
    }
    payload['meta_json'] = np.array(json.dumps(meta, ensure_ascii=False))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(str(out_path), **payload)
    meta['file_size_mb'] = round(out_path.stat().st_size / (1024 * 1024), 3)
    return meta


def main():
    p = argparse.ArgumentParser(description='从真实天梯录像提取 BC 专家样本 (human_demos.npz)')
    p.add_argument('--source', type=str, default=str(_find_default_source()))
    p.add_argument('--out', type=str, default=str(Path(__file__).resolve().parent / 'human_demos.npz'))
    p.add_argument('--include-loser', action='store_true')
    p.add_argument('--val-ratio', type=float, default=0.15)
    p.add_argument('--seed', type=int, default=42)
    args = p.parse_args()
    meta = extract_demos(
        Path(args.source),
        Path(args.out),
        include_loser=args.include_loser,
        val_ratio=args.val_ratio,
        seed=args.seed,
    )
    print(json.dumps(meta, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
