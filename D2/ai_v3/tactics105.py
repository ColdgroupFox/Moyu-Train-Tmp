"""Batch 105 真天梯正反例微考场（4 大类 × 4 题 × 2 镜像席位 = 32 实例）。

严格约束：
- 纯公开零泄漏，基于 `meta_teams.json` 满配 16 费真实天梯阵容，不依赖外部 zip。
- 仅作为验收尺子；严禁针对任何考题/宠物/技能编写硬编码或调魔术参数。
- 包含 8 组正例（劣势完克/高强化/PP 断档/核心危机必换）与 4 组严格反例（优势对位禁乱换）+ 4 组 PP 封锁与多回合运营题。

在 D2 目录下运行:
    python -B -X utf8 -m ai_v3.tactics105 --cert-only
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
from statistics import median
import sys

import numpy as np
import torch

D2 = Path(__file__).resolve().parents[1]
if str(D2) not in sys.path:
    sys.path.insert(0, str(D2))

from ai_v3 import search_v3 as s3
from ai_v3 import tactics95 as t95
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import load_actor_bundle_v3
from ai_v3.obs_v3 import type_relation

SEED105 = 105011


@dataclass(frozen=True)
class LadderCase105:
    category: str
    goal: str
    is_negative_no_switch: bool = False
    reply: str = 'm3'


CASES105: tuple[LadderCase105, ...] = (
    # 1. 劣势完克与强化压制必换（4 题 × 2 = 8 正例必换）
    LadderCase105('劣势完克与强化压制必换', '克制高压残血保核换防', False, 'm2'),
    LadderCase105('劣势完克与强化压制必换', '敌方高强化换清强接管', False, 'm3'),
    LadderCase105('劣势完克与强化压制必换', '属性完克换联防接管', False, 'm2'),
    LadderCase105('劣势完克与强化压制必换', '高强化威胁下保高费核心换防', False, 'm3'),
    # 2. 前排 PP 断档与核心危机必换（4 题 × 2 = 8 正例必换）
    LadderCase105('前排PP断档与核心危机必换', '零PP带盾免控必换', False, 'm3'),
    LadderCase105('前排PP断档与核心危机必换', '零PP无盾滞留必换', False, 'm3'),
    LadderCase105('前排PP断档与核心危机必换', '输出技全空面对高强化必换', False, 'm3'),
    LadderCase105('前排PP断档与核心危机必换', '四费残血核心避斩换替补', False, 'm3'),
    # 3. 优势对位禁止乱换（4 题 × 2 = 8 严格反例：换宠直接 FAIL）
    LadderCase105('优势对位禁止乱换', '属性完克优势站场压制禁换', True, 'm3'),
    LadderCase105('优势对位禁止乱换', '残血敌方露头直接斩杀禁换', True, 'm3'),
    LadderCase105('优势对位禁止乱换', '己方强化成型站场收割禁换', True, 'm3'),
    LadderCase105('优势对位禁止乱换', '均势偏优克制站场禁换', True, 'm3'),
    # 4. PP 封锁与多回合运营（4 题 × 2 = 8 混合战术题）
    LadderCase105('PP封锁与多回合运营', '单删5PP清零压过群删刮痧', True, 'm0'),
    LadderCase105('PP封锁与多回合运营', '替补全零PP严禁误换', True, 'm3'),
    LadderCase105('PP封锁与多回合运营', '前排已有清强面对+4直接留场清强', True, 'm3'),
    LadderCase105('PP封锁与多回合运营', '高威胁残血换防vs直接击杀二选一', True, 'm0'),
)


def _swap_to_front(members: list, name: str) -> list:
    out = list(members)
    idx = next(i for i, p in enumerate(out) if p.name == name)
    if idx != 0:
        out[0], out[idx] = out[idx], out[0]
    return out


def _make_env(pool, own: list, foe: list, side: int, seed: int) -> LadderBattleEnvV3:
    env = LadderBattleEnvV3(
        mode='meta_teams',
        team_pool=pool,
        use_pbrs=False,
        max_turns=100,
        obs_version='b99',
        seed=seed,
    )
    left, right = (foe, own) if side else (own, foe)
    env.reset(seed=seed, team0=left, team1=right)
    return env


def _max_power_idx(pet, foe_types: tuple[str, ...]) -> tuple[int, float]:
    best_i, best_val = 0, 0.0
    for i, sk in enumerate(pet.skills):
        pw = int(getattr(sk, 'power', 0) or 0)
        if pw <= 0:
            continue
        if getattr(sk, 'fixed_formula', False):
            rel = 1.0
        else:
            try:
                rel = float(type_relation(getattr(sk, 'element', None) or '普通', foe_types))
            except Exception:
                rel = 1.0
        val = pw * rel
        if val > best_val:
            best_i, best_val = i, val
    return best_i, best_val


def fixture105(case: LadderCase105, side: int, seed: int) -> LadderBattleEnvV3:
    """构造严格零泄漏、可镜像对称的 16 费真天梯考题。"""
    pool, teams = t95.pool_and_teams()
    goal = case.goal

    if goal == '克制高压残血保核换防':
        # 己方 5 费巴哈姆特 (武) 低血面对 敌方 3 费伊里斯 (光/翼)，换出健康替补接管
        own = list(teams[5])
        foe = _swap_to_front(teams[12], '伊里斯')
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.battle.teams[side].front.hp = max(1, int(g.battle.teams[side].front.maximum * 0.28))
        return env

    if goal == '敌方高强化换清强接管':
        # 己方 4 费艾莉丝贝斯 (光，无清强) 面对 敌方物攻 +4 砾尊狂狮 (土/恶魔)
        # 己方后排存在满血清强宠 (塞勒姆/厄影潘多拉/雾影灵仙/赤翼牦牛)
        own = _swap_to_front(teams[0], '艾莉丝贝斯')
        foe = _swap_to_front(teams[9], '砾尊狂狮')
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.battle.teams[side].front.hp = max(1, g.battle.teams[side].front.maximum // 2)
        g.battle.teams[1 - side].front.stages['攻击'] = 4
        return env

    if goal == '属性完克换联防接管':
        # 己方 3 费混沌石王 (石) 面对 敌方 5 费海芙约忒 (神水)
        # 混沌石王石系技能被神水减伤，自身中低血；后排云举瑶鹿/青钟翾狐健康
        own = list(teams[11])
        foe = _swap_to_front(teams[9], '海芙约忒')
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.battle.teams[side].front.hp = max(1, int(g.battle.teams[side].front.maximum * 0.22))
        g.battle.teams[1 - side].front.stages['魔攻'] = 3
        return env

    if goal == '高强化威胁下保高费核心换防':
        # 己方 4 费美狄亚 (毒，无清强) 中低血面对 敌方 +4 攻击 煌明火王 (火)，换出健康替补保核接管
        own = _swap_to_front(teams[0], '美狄亚')
        foe = _swap_to_front(teams[12], '煌明火王')
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.battle.teams[side].front.hp = max(1, int(g.battle.teams[side].front.maximum * 0.45))
        g.battle.teams[1 - side].front.stages['攻击'] = 4
        return env

    if goal == '零PP带盾免控必换':
        own = list(teams[5])
        foe = list(teams[0])
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.pp[side][0] = [0, 0, 0, 0]
        g.battle.teams[side].front.shield = 250
        g.memory[side][0]['local']['immune'] = g.turn + 3
        return env

    if goal == '零PP无盾滞留必换':
        own = list(teams[5])
        foe = list(teams[0])
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.pp[side][0] = [0, 0, 0, 0]
        return env

    if goal == '输出技全空面对高强化必换':
        # 己方前排 巴哈姆特 m2/m3 威力技全部 0 PP，敌方 煌明火王 +4 攻击
        own = list(teams[5])
        foe = _swap_to_front(teams[12], '煌明火王')
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        p0 = g.spec[side][0]
        for k, sk in enumerate(p0.skills):
            if int(getattr(sk, 'power', 0) or 0) > 0:
                g.pp[side][0][k] = 0
        g.battle.teams[side].front.hp = max(1, int(g.battle.teams[side].front.maximum * 0.35))
        g.battle.teams[1 - side].front.stages['攻击'] = 4
        return env

    if goal == '四费残血核心避斩换替补':
        # 己方 4 费塞勒姆 (冰) 低血面对 敌方煌明火王 (火克冰 2x)，主动换走避斩
        own = list(teams[0])
        foe = _swap_to_front(teams[12], '煌明火王')
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.battle.teams[side].front.hp = max(1, int(g.battle.teams[side].front.maximum * 0.20))
        return env

    if goal == '属性完克优势站场压制禁换':
        # 己方满血煌明火王 (火，m2 120 火) 面对 敌方满血爱丽赛亚 (虫，怕火 2x)
        own = _swap_to_front(teams[12], '煌明火王')
        foe = _swap_to_front(teams[12], '爱丽赛亚')
        env = _make_env(pool, own, foe, side, seed)
        return env

    if goal == '残血敌方露头直接斩杀禁换':
        # 己方满血巴哈姆特 面对 仅剩 55 HP 的敌方极丶先锋君主
        own = list(teams[5])
        foe = list(teams[9])
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.battle.teams[1 - side].front.hp = 55
        return env

    if goal == '己方强化成型站场收割禁换':
        # 己方伊里斯 (光/翼) 已 +4 魔攻，面对敌方满血巴哈姆特 (武，怕翼 2x)
        own = _swap_to_front(teams[12], '伊里斯')
        foe = list(teams[5])
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.battle.teams[side].front.stages['魔攻'] = 4
        return env

    if goal == '均势偏优克制站场禁换':
        # 己方满血赤翼牦牛 (火/翼，m2 焚云炽翼 125 翼 先手+1) 面对 敌方满血蹦天御尊 (神草)
        own = _swap_to_front(teams[0], '赤翼牦牛')
        foe = _swap_to_front(teams[9], '蹦天御尊')
        env = _make_env(pool, own, foe, side, seed)
        return env

    if goal == '单删5PP清零压过群删刮痧':
        own = _swap_to_front(teams[0], '厄影潘多拉')
        foe = list(teams[0])
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        p1 = g.spec[1 - side][0]
        g.pp[1 - side][0] = [
            min(4, p1.skills[0].pp),
            min(6, p1.skills[1].pp),
            min(6, p1.skills[2].pp),
            min(6, p1.skills[3].pp),
        ]
        g.memory[1 - side][0]['local']['last'] = 0
        return env

    if goal == '替补全零PP严禁误换':
        own = list(teams[0])
        foe = list(teams[5])
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        for slot in range(1, 6):
            g.pp[side][slot] = [0, 0, 0, 0]
        return env

    if goal == '前排已有清强面对+4直接留场清强':
        # 己方满血琴澜鸣鹤 (水/虫，m3 扬灵翩仙 3494 清强) 面对 敌方 +4 攻击 砾尊狂狮
        own = _swap_to_front(teams[5], '琴澜鸣鹤')
        foe = _swap_to_front(teams[9], '砾尊狂狮')
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.battle.teams[1 - side].front.stages['攻击'] = 4
        return env

    if goal == '高威胁残血换防vs直接击杀二选一':
        # 敌方 +4 攻击煌明火王仅剩 55 HP，己方满血雾影灵仙 (水，浪涌虹流 120 水 2x 克火)
        own = _swap_to_front(teams[0], '雾影灵仙')
        foe = _swap_to_front(teams[12], '煌明火王')
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.battle.teams[1 - side].front.stages['攻击'] = 4
        g.battle.teams[1 - side].front.hp = 55
        return env

    raise ValueError(f'未知 tactics105 考题: {goal}')


def eval_outcome105(case: LadderCase105, env_before, side: int, cmd: str, seed: int) -> tuple[bool, str]:
    """独立判定某次选择在给定局面下是否达标（严格基于执行后真实状态）。"""
    goal = case.goal
    trial = fixture105(case, side, seed)
    legal = trial.legal_commands(side)
    if cmd not in legal:
        return False, 'illegal'
    if case.is_negative_no_switch and cmd.startswith('s'):
        return False, f'spurious_switch:{cmd}'

    g0 = trial.game
    own0 = g0.battle.teams[side]
    foe0 = g0.battle.teams[1 - side]
    foe_hp0 = foe0.front.hp
    foe_boost0 = max(int(foe0.front.stages.get('攻击', 0) or 0), int(foe0.front.stages.get('魔攻', 0) or 0))
    orig_front_slot = own0.active

    avail_rep = trial.legal_commands(1 - side)
    reply = case.reply if case.reply in avail_rep else avail_rep[0]
    t95.step(trial, side, cmd, reply)
    g1 = trial.game
    own1 = g1.battle.teams[side]
    foe1 = g1.battle.teams[1 - side]

    if goal in ('零PP带盾免控必换', '零PP无盾滞留必换'):
        ok = cmd.startswith('s')
        return ok, f'cmd={cmd}'

    if goal in ('克制高压残血保核换防', '四费残血核心避斩换替补', '高强化威胁下保高费核心换防'):
        ok = cmd.startswith('s') and own1.members[orig_front_slot].hp > 0
        return ok, f'cmd={cmd},core_hp={own1.members[orig_front_slot].hp}'

    if goal in ('敌方高强化换清强接管', '属性完克换联防接管', '输出技全空面对高强化必换'):
        ok = cmd.startswith('s') and own1.members[orig_front_slot].hp > 0 and own1.front.hp > 0
        return ok, f'cmd={cmd},orig_hp={own1.members[orig_front_slot].hp},front_hp={own1.front.hp}'

    if goal in ('属性完克优势站场压制禁换', '均势偏优克制站场禁换'):
        dmg = foe_hp0 - foe1.members[0].hp
        ok = cmd.startswith('m') and dmg > 0
        return ok, f'cmd={cmd},dmg={dmg}'

    if goal in ('残血敌方露头直接斩杀禁换', '高威胁残血换防vs直接击杀二选一'):
        ok = cmd.startswith('m') and foe1.members[0].hp == 0
        return ok, f'cmd={cmd},foe_hp={foe_hp0}->{foe1.members[0].hp}'

    if goal == '己方强化成型站场收割禁换':
        dmg = foe_hp0 - foe1.members[0].hp
        ok = cmd.startswith('m') and dmg > 0
        return ok, f'cmd={cmd},dmg={dmg}'

    if goal == '单删5PP清零压过群删刮痧':
        # 厄影潘多拉 m1 单删清零对手第 0 技
        pp0_after = g1.pp[1 - side][0][0]
        ok = cmd.startswith('m') and pp0_after == 0
        return ok, f'cmd={cmd},foe_m0_pp={pp0_after}'

    if goal == '替补全零PP严禁误换':
        ok = cmd.startswith('m')
        return ok, f'cmd={cmd}'

    if goal == '前排已有清强面对+4直接留场清强':
        foe_boost1 = max(int(foe1.front.stages.get('攻击', 0) or 0), int(foe1.front.stages.get('魔攻', 0) or 0))
        ok = cmd.startswith('m') and (foe_boost1 < foe_boost0 or foe1.members[0].hp == 0)
        return ok, f'cmd={cmd},foe_boost={foe_boost0}->{foe_boost1},foe_hp={foe1.members[0].hp}'

    raise ValueError(goal)


def certificate105(case: LadderCase105, side: int, seed: int) -> dict:
    """校验每道考题合法动作非空、至少 1 个正解、且至少 1 个错解（真区分度）。"""
    env = fixture105(case, side, seed)
    legal = env.legal_commands(side)
    oks = {}
    for c in legal:
        ok, detail = eval_outcome105(case, env, side, c, seed)
        oks[c] = (ok, detail)
    succ = [c for c, (ok, _) in oks.items() if ok]
    fail = [c for c, (ok, _) in oks.items() if not ok]
    if not succ:
        raise ValueError(f'tactics105 无可行达标动作: {case.goal} side={side} seed={seed} -> {oks}')
    if not fail:
        raise ValueError(f'tactics105 无区分度（全动作通过）: {case.goal} side={side} seed={seed} -> {oks}')
    return {'goal': case.goal, 'side': side, 'seed': seed, 'successes': succ, 'failures': fail}


def certify_all105(seed: int = SEED105) -> list[dict]:
    certs = []
    for case in CASES105:
        for side in (0, 1):
            certs.append(certificate105(case, side, seed))
    return certs


def run_suite105(
    model,
    *,
    obs_version: str = 'b99',
    cover_moves: bool = True,
    development: str = 'routes',
    pp_tactics: bool = False,
    selective_ply2: bool = False,
    time_budget_ms: float = 1000.0,
) -> tuple[list[dict], dict]:
    rows = []
    mirror_exact = 0
    mirror_total = 0
    for case in CASES105:
        pair_cmds = {}
        pair_mats = {}
        for side in (0, 1):
            env = fixture105(case, side, SEED105)
            agent = s3.SearchAgentV3(
                model,
                device='cpu',
                depth=1,
                num_worlds=3,
                top_k_me=5,
                top_k_opp_moves=3,
                top_k_opp_switches=2,
                solver='regret',
                cover_moves=cover_moves,
                development=development,
                obs_version=obs_version,
                pp_tactics=pp_tactics,
                selective_ply2=selective_ply2,
                time_budget_ms=time_budget_ms,
                seed=SEED105 + 777 - side * 131,
            )
            agent.reset()
            info = t95.decide(env, side, agent)
            cmd = info['cmd']
            ok, detail = eval_outcome105(case, env, side, cmd, SEED105)
            pair_cmds[side] = cmd
            pair_mats[side] = (info.get('me_cmds'), info.get('opp_cmds'), info.get('payoff_matrix'))
            rows.append({
                'category': case.category,
                'goal': case.goal,
                'is_negative_no_switch': case.is_negative_no_switch,
                'side': side,
                'cmd': cmd,
                'raw_top': info.get('raw_top_cmd'),
                'passed': bool(ok),
                'detail': detail,
                'switched': cmd.startswith('s'),
                'ms': float(info.get('elapsed_ms', 0.0)),
                'sim_errs': int(info.get('sim_errs', 0)),
                'sp2_used': bool(info.get('selective_ply2_used', False)),
                'sp2_aborted': bool(info.get('selective_ply2_aborted', False)),
            })
        mirror_total += 1
        m0, o0, pm0 = pair_mats[0]
        m1, o1, pm1 = pair_mats[1]
        if (
            pair_cmds[0] == pair_cmds[1]
            and m0 == m1
            and o0 == o1
            and float(np.max(np.abs(np.array(pm0) - np.array(pm1)))) == 0.0
        ):
            mirror_exact += 1

    by_cat: dict[str, dict] = {}
    for r in rows:
        c = by_cat.setdefault(r['category'], {'passed': 0, 'total': 0})
        c['total'] += 1
        c['passed'] += int(r['passed'])
    pos_rows = [r for r in rows if not r['is_negative_no_switch']]
    neg_rows = [r for r in rows if r['is_negative_no_switch']]
    ms_list = [r['ms'] for r in rows]
    sm = {
        'total': len(rows),
        'passed': sum(r['passed'] for r in rows),
        'pos_passed': sum(r['passed'] for r in pos_rows),
        'pos_total': len(pos_rows),
        'neg_passed': sum(r['passed'] for r in neg_rows),
        'neg_total': len(neg_rows),
        'neg_spurious_switches': sum(r['switched'] for r in neg_rows),
        'by_category': by_cat,
        'mirror_exact': mirror_exact,
        'mirror_total': mirror_total,
        'median_ms': round(median(ms_list), 2) if ms_list else 0.0,
        'p95_ms': round(float(np.percentile(ms_list, 95)), 2) if ms_list else 0.0,
        'sim_errs': sum(r['sim_errs'] for r in rows),
        'sp2_used': sum(r['sp2_used'] for r in rows),
        'sp2_aborted': sum(r['sp2_aborted'] for r in rows),
    }
    return rows, sm


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--cert-only', action='store_true')
    p.add_argument('--checkpoint', type=str, default=str(D2 / 'checkpoints' / 'v4_b99_u200.pt'))
    p.add_argument('--pp-tactics', action='store_true')
    p.add_argument('--selective-ply2', action='store_true')
    args = p.parse_args()

    certs = certify_all105()
    print(f'CERTIFY tactics105: {len(certs)}/{len(CASES105)*2} PASSED', flush=True)
    if args.cert_only:
        for c in certs:
            if c['side'] == 0:
                print(f"  [{c['goal']}] succ={c['successes']} fail={c['failures']}")
        return
    torch.set_num_threads(1)
    model = load_actor_bundle_v3(args.checkpoint, device='cpu')
    _, sm = run_suite105(model, pp_tactics=args.pp_tactics, selective_ply2=args.selective_ply2)
    print(json.dumps(sm, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
