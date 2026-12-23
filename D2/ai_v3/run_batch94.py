"""Batch 94 一键可断点续跑调度入口（本地与 Colab 通用）。"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

D2_DIR = Path(__file__).resolve().parent.parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

from ai_v3.eval_search_v3 import compute_paired_seed_comparison, compute_single_tier_vs_half_ci
from ai_v3.public_value_v3 import compute_file_sha256
from ai_v3.train_public_value_v3 import (
    EXPECTED_RUN_G_SHA256,
    EXPECTED_U480_SHA256,
    build_batch94_seed_plan,
    collect_value_dataset,
    run_same_root_comparison,
    train_public_value_head,
)

TIERS = [
    ('H', 0.00),
    ('I', 0.15),
    ('J', 0.30),
    ('K', 0.50),
]


def _run_eval_tier(
    *,
    run_dir: Path,
    tier: str,
    weight: float,
    run_g_path: Path,
    u480_path: Path,
    pv_path: Path,
    eval_seed: int,
    games: int,
    workers: int,
    subdir: str = 'eval',
) -> Path:
    rep_dir = run_dir / subdir / f'tier_{tier.lower()}'
    out_json = rep_dir / f'eval_{games * 2}g_d1_w3_osw2_regret.json'
    if out_json.is_file():
        print(f'[Resume] skip {tier} (found {out_json})', flush=True)
        return out_json
    cmd = [
        sys.executable, '-u', str(D2_DIR / 'ai_v3' / 'eval_search_v3.py'),
        '--checkpoint', str(run_g_path),
        '--expected-sha256', EXPECTED_RUN_G_SHA256,
        '--opp-checkpoint', str(u480_path),
        '--expected-opp-sha256', EXPECTED_U480_SHA256,
        '--opponents', 'opp_search',
        '--mode', 'meta_teams',
        '--games', str(games),
        '--swapped-sides',
        '--eval-seed', str(eval_seed),
        '--max-turns', '100',
        '--depth', '1',
        '--worlds', '3',
        '--top-k-me', '5',
        '--top-k-opp-moves', '3',
        '--top-k-opp-switches', '2',
        '--solver', 'regret',
        '--value-nn-weight', '0',
        '--opp-public-value-weight', '0',
        '--time-budget-ms', '1000',
        '--workers', str(workers),
        '--public-value-weight', str(weight),
        '--report-dir', str(rep_dir),
    ]
    if weight > 0.0:
        cmd.extend(['--public-value-checkpoint', str(pv_path)])
    print(f'[Tier {tier} w={weight:.2f}] running {games * 2} games (eval_seed={eval_seed})...', flush=True)
    subprocess.run(cmd, check=True)
    return out_json


def _summarize_tiers(run_dir: Path, games: int = 64) -> dict:
    objs = {}
    rows = {}
    vs_half = {}
    for tier, w in TIERS:
        fp = run_dir / 'eval' / f'tier_{tier.lower()}' / f'eval_{games * 2}g_d1_w3_osw2_regret.json'
        if not fp.is_file():
            raise FileNotFoundError(f'缺少档位报告: {fp}')
        objs[tier] = json.loads(fp.read_text(encoding='utf-8'))
        rows[tier] = objs[tier]['per_game_rows']['opp_search']
        vs_half[tier] = compute_single_tier_vs_half_ci(rows[tier], n_boot=10000, seed=42)

    paired = {
        'I_minus_H': compute_paired_seed_comparison(rows['H'], rows['I'], strict_alignment=True, n_boot=10000, seed=42),
        'J_minus_H_primary': compute_paired_seed_comparison(rows['H'], rows['J'], strict_alignment=True, n_boot=10000, seed=42),
        'K_minus_H': compute_paired_seed_comparison(rows['H'], rows['K'], strict_alignment=True, n_boot=10000, seed=42),
    }
    summary = {
        'tiers': {t: {'weight': w, 'summary': objs[t]['results']['opp_search'], 'vs_half': vs_half[t], 'elapsed_s': objs[t]['elapsed_s']} for t, w in TIERS},
        'paired_vs_H': paired,
    }
    out_p = run_dir / 'paired_summary.json'
    out_p.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print('[SUMMARY SAVED]', out_p, flush=True)
    return summary


def main(argv=None):
    p = argparse.ArgumentParser(description='Batch 94 纯公开胜负价值头与四档融合消融可续跑入口')
    p.add_argument('--run-dir', type=str, default=str(D2_DIR / 'results' / 'fix_batch94' / 'run_20261223'))
    p.add_argument('--run-g-path', type=str, default=str(D2_DIR / 'results' / 'fix_batch93' / 'weights' / 'run_g.pt'))
    p.add_argument('--u480-path', type=str, default=str(D2_DIR / 'ai_v3' / 'checkpoints' / 'v3_2_u480.pt'))
    p.add_argument('--stage', type=str, default='collect,train,same_root,speed')
    p.add_argument('--workers', type=int, default=6)
    p.add_argument('--eval-games', type=int, default=64)
    p.add_argument('--speed-games', type=int, default=4)
    args = p.parse_args(argv)

    run_dir = Path(args.run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    run_g_p = Path(args.run_g_path)
    u480_p = Path(args.u480_path)
    if compute_file_sha256(run_g_p) != EXPECTED_RUN_G_SHA256:
        raise ValueError(f'Run G SHA-256 不匹配: {run_g_p}')
    if compute_file_sha256(u480_p) != EXPECTED_U480_SHA256:
        raise ValueError(f'u480 SHA-256 不匹配: {u480_p}')

    split_p = run_dir / '数据划分.json'
    if split_p.is_file():
        seed_plan = json.loads(split_p.read_text(encoding='utf-8'))
    else:
        seed_plan = build_batch94_seed_plan()
        split_p.write_text(json.dumps(seed_plan, ensure_ascii=False, indent=2), encoding='utf-8')

    stages = [s.strip() for s in args.stage.split(',') if s.strip()]
    pv_p = run_dir / 'public_value_head.pt'

    for st in stages:
        if st == 'collect':
            res = collect_value_dataset(
                run_dir=run_dir, run_g_path=run_g_p, u480_path=u480_p,
                seed_plan=seed_plan, workers=args.workers,
            )
            print('[COLLECT DONE]', json.dumps(res, ensure_ascii=False), flush=True)
        elif st in ('train', 'offline'):
            train_public_value_head(run_dir=run_dir, run_g_path=run_g_p)
        elif st == 'same_root':
            res = run_same_root_comparison(run_dir=run_dir, run_g_path=run_g_p, seed_plan=seed_plan)
            print('[SAME ROOT DONE]', json.dumps({k: v for k, v in res.items() if k != 'samples'}, ensure_ascii=False), flush=True)
        elif st == 'speed':
            for tier, w in TIERS:
                _run_eval_tier(
                    run_dir=run_dir, tier=tier, weight=w,
                    run_g_path=run_g_p, u480_path=u480_p, pv_path=pv_p,
                    eval_seed=600000, games=args.speed_games, workers=args.workers,
                    subdir='speed',
                )
        elif st == 'eval_all':
            for tier, w in TIERS:
                _run_eval_tier(
                    run_dir=run_dir, tier=tier, weight=w,
                    run_g_path=run_g_p, u480_path=u480_p, pv_path=pv_p,
                    eval_seed=300000, games=args.eval_games, workers=args.workers,
                )
        elif st in ('eval_h', 'eval_i', 'eval_j', 'eval_k'):
            t_char = st[-1].upper()
            w = dict(TIERS)[t_char]
            _run_eval_tier(
                run_dir=run_dir, tier=t_char, weight=w,
                run_g_path=run_g_p, u480_path=u480_p, pv_path=pv_p,
                eval_seed=300000, games=args.eval_games, workers=args.workers,
            )
        elif st == 'summarize':
            _summarize_tiers(run_dir, games=args.eval_games)
        else:
            raise ValueError(f'未知阶段: {st}')


if __name__ == '__main__':
    main()
