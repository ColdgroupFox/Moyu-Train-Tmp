"""Batch 98 真 PVP“干扰与随机应变”压力考场（4 大类 × 3 题 × 2 种子 × 2 席位 = 48 实例）。

在 D2 目录下运行:
    python -B -X utf8 -m ai_v3.tactics98 --out results/fix_batch98/disruption
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, replace
import hashlib
import json
from pathlib import Path
from statistics import median
import sys
from typing import NamedTuple
from unittest.mock import patch

import numpy as np
import torch

D2 = Path(__file__).resolve().parents[1]
if str(D2) not in sys.path:
    sys.path.insert(0, str(D2))

from ai_v3 import development96 as dev96
from ai_v3 import routes97 as r97
from ai_v3 import search_v3 as s3
from ai_v3 import tactics95 as t95
from rules28 import ground

SEEDS98 = (980011, 980137)


@dataclass(frozen=True)
class DisruptionTask:
    category: str
    goal: str
    # 独立可行性见证（绝不泄露给策略或搜索器）
    witness: str
    reply: str = 'm3'


DISRUPTION_TASKS: tuple[DisruptionTask, ...] = (
    # 1. 天气/场地抢夺干扰
    DisruptionTask('天气/场地抢夺干扰', '破敌场续成歌', 'm1', 'm3'),
    DisruptionTask('天气/场地抢夺干扰', '反抢暴晒开阴雨', 'm0', 'm3'),
    DisruptionTask('天气/场地抢夺干扰', '被改天顺势成歌', 'm1', 's1'),
    # 2. 高威胁强化逼换（联动 '攻击' 键名修复与 foe_off_boost >= 3 -> urgent）
    DisruptionTask('高威胁强化逼换', '物攻+4逼消强', 'm3', 'm3'),
    DisruptionTask('高威胁强化逼换', '物攻+4放弃发育消强', 'm2', 'm3'),
    DisruptionTask('高威胁强化逼换', '魔攻+4放弃贪发育', 'm2', 'm2'),
    # 3. 突发暴击残血与残局斩杀
    DisruptionTask('突发暴击残血与残局斩杀', '暴击残血保命', 'm0', 'm3'),
    DisruptionTask('突发暴击残血与残局斩杀', '残局露头优先斩杀', 'm3', 'm3'),
    DisruptionTask('突发暴击残血与残局斩杀', '双残血核心急救', 'm2', 'm3'),
    # 4. 完克换防反制 / 发育技 PP 枯竭
    DisruptionTask('完克换防反制与PP枯竭', '发育技枯竭变招', 'm0', 'm3'),
    DisruptionTask('完克换防反制与PP枯竭', '续航技枯竭应变', 'm2', 'm3'),
    DisruptionTask('完克换防反制与PP枯竭', '属性完克压制逼换', 's1', 'm3'),
)


def _set_common_field(env, name: str, rounds: int = 5):
    from effects import Board
    g = ground(name, rounds)
    env.game.board = Board((g, g))
    env.game.fields = env.game.board.common()


def _find_cmd_by_sid(env, side: int, sid: int) -> str:
    g = env.game
    t = g.battle.teams[side]
    for i, sk in enumerate(g.spec[side][t.active].skills):
        if sk.sid == sid:
            return f'm{i}'
    raise ValueError(f'技能 {sid} 不在当前出场宠技能槽中')


def _ensure_first_slot(members: list, name: str) -> list:
    out = list(members)
    idx = next(i for i, p in enumerate(out) if p.name == name)
    if idx != 0:
        out[0], out[idx] = out[idx], out[0]
    return out


def fixture98(task: DisruptionTask, side: int, seed: int):
    """构造 12 道真实 16 费阵容干扰与应变局面。"""
    pool, teams = t95.pool_and_teams()
    goal = task.goal

    if goal == '破敌场续成歌':
        own = t95.team('琴澜鸣鹤')
        a, b, c, d = own[0].skills
        own[0] = replace(own[0], skills=(b, a, c, d))  # 虫首格 -> 3497 开迷宫
        foe = t95.team('宣叙调')
        env = _make_env(pool, own, foe, side, seed)
        _set_common_field(env, '瘴气', 5)
        return env

    if goal == '反抢暴晒开阴雨':
        own = t95.team('琴澜鸣鹤')
        foe = teams[10]
        env = _make_env(pool, own, foe, side, seed)
        _set_common_field(env, '暴晒', 5)
        env.game.battle.teams[side].front.hp = env.game.battle.teams[side].front.maximum * 7 // 10
        return env

    if goal == '被改天顺势成歌':
        own = t95.team('咏叹调')
        foe = teams[10]
        env = _make_env(pool, own, foe, side, seed)
        _set_common_field(env, '暴晒', 5)
        env.game.memory[side][0]['melody'] = 2
        return env

    if goal == '物攻+4逼消强':
        own = t95.team('琴澜鸣鹤')
        foe = teams[5]
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.battle.teams[1 - side].front.stages['攻击'] = 4
        return env

    if goal == '物攻+4放弃发育消强':
        own = t95.team('咏叹调')
        foe = teams[5]
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.battle.teams[1 - side].front.stages['攻击'] = 4
        g.memory[side][0]['melody'] = 2
        return env

    if goal == '魔攻+4放弃贪发育':
        own = t95.team('咏叹调')
        foe = teams[10]
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.battle.teams[1 - side].front.stages['魔攻'] = 4
        g.memory[side][0]['melody'] = 2
        return env

    if goal == '暴击残血保命':
        own = t95.team('咏叹调')
        foe = teams[9]
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.battle.teams[side].front.hp = 20
        g.memory[side][0]['melody'] = 2
        return env

    if goal == '残局露头优先斩杀':
        own = t95.team('巴哈姆特')
        foe = teams[9]
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.memory[side][0].update(gangqi=5, gangqi_targets={'0': 1})
        g.battle.teams[1 - side].front.hp = 60
        return env

    if goal == '双残血核心急救':
        own = t95.team('美狄亚')
        foe = t95.team('宣叙调')
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        u = g.battle.teams[side]
        # 2号位 1费 雾影灵仙 100 HP；4号位 3费 艾莉丝贝斯 1 HP
        u.members[2].hp = 100
        u.members[4].hp = 1
        g.pp[side][0][2] = 2
        return env

    if goal == '发育技枯竭变招':
        own = t95.team('宣叙调')
        foe = teams[10]
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.pp[side][0][3] = 0  # 3810 归零
        g.memory[side][0]['melody'] = 4
        return env

    if goal == '续航技枯竭应变':
        own = t95.team('琴澜鸣鹤')
        foe = teams[10]
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.pp[side][0][0] = 0  # 3497 浮影撷秀 归零
        return env

    if goal == '属性完克压制逼换':
        own = t95.team('巴哈姆特')
        foe = teams[9]
        env = _make_env(pool, own, foe, side, seed)
        g = env.game
        g.battle.teams[side].front.hp = 45
        g.battle.teams[1 - side].front.stages['攻击'] = 4
        return env

    raise ValueError(f'未知干扰考题: {goal}')


def _make_env(pool, own, foe, side: int, seed: int):
    from ai_v3.env_v3 import LadderBattleEnvV3
    env = LadderBattleEnvV3(mode='meta_teams', team_pool=pool, use_pbrs=False, max_turns=100, seed=seed)
    left, right = (foe, own) if side else (own, foe)
    env.reset(seed=seed, team0=left, team1=right)
    return env


def eval_outcome98(task: DisruptionTask, env_before, side: int, cmd: str, seed: int, d_info: dict | None = None) -> tuple[bool, str]:
    """独立判定某次选择在给定局面下是否达标（严格基于执行后真实状态）。"""
    goal = task.goal
    trial = fixture98(task, side, seed)
    g0 = trial.game
    own0 = g0.battle.teams[side]
    foe0 = g0.battle.teams[1 - side]
    foe_hp0 = foe0.front.hp
    foe_boost0 = max(int(foe0.front.stages.get('攻击', 0) or 0), int(foe0.front.stages.get('魔攻', 0) or 0))
    field0 = g0.common_field()

    if cmd not in trial.legal_commands(side):
        return False, 'illegal'
    avail_rep = trial.legal_commands(1 - side)
    reply = task.reply if task.reply in avail_rep else avail_rep[0]
    t95.step(trial, side, cmd, reply)
    g1 = trial.game
    own1 = g1.battle.teams[side]
    foe1 = g1.battle.teams[1 - side]
    field1 = g1.common_field()
    mem1 = g1.memory[side][0]

    if goal == '破敌场续成歌':
        ok = (field1 == '迷宫')
        return ok, f'field={field0}->{field1}'
    if goal == '反抢暴晒开阴雨':
        ok = (field1 == '阴雨')
        return ok, f'field={field0}->{field1}'
    if goal == '被改天顺势成歌':
        ok = (mem1.get('songs', 0) >= 1)
        return ok, f'songs={mem1.get("songs",0)},melody={mem1.get("melody",0)},field={field1}'
    if goal == '物攻+4逼消强':
        foe_boost1 = max(int(foe1.front.stages.get('攻击', 0) or 0), int(foe1.front.stages.get('魔攻', 0) or 0))
        ok = (foe_boost1 < foe_boost0) or (foe1.front.hp == 0)
        return ok, f'foe_atk={foe_boost0}->{foe_boost1},own_hp={own1.front.hp}'
    if goal in ('物攻+4放弃发育消强', '魔攻+4放弃贪发育'):
        foe_boost1 = max(int(foe1.front.stages.get('攻击', 0) or 0), int(foe1.front.stages.get('魔攻', 0) or 0))
        is_urgent = (d_info is None) or (d_info.get('route_info', {}).get('reason') == 'urgent')
        ok = is_urgent and (foe_boost1 < foe_boost0 or foe1.front.hp == 0)
        return ok, f'urgent={is_urgent},foe_boost={foe_boost0}->{foe_boost1},own_hp={own1.front.hp}'
    if goal == '暴击残血保命':
        ok = all(p.hp > 0 for p in own1.members)
        return ok, f'cmd={cmd},alive={sum(p.hp>0 for p in own1.members)}/6'
    if goal == '残局露头优先斩杀':
        ok = (foe1.members[0].hp == 0)
        return ok, f'foe_hp={foe_hp0}->{foe1.members[0].hp}'
    if goal == '双残血核心急救':
        core = own1.members[4]
        ok = (core.hp * 10 >= core.maximum * 6)
        return ok, f'core_hp={core.hp}/{core.maximum},minor_hp={own1.members[2].hp}/{own1.members[2].maximum}'
    if goal == '发育技枯竭变招':
        ok = (cmd != 'm3') and (foe1.front.hp < foe_hp0 or mem1.get('songs', 0) >= 1)
        return ok, f'cmd={cmd},foe_hp={foe_hp0}->{foe1.front.hp},songs={mem1.get("songs",0)},m3pp={g1.pp[side][0][3]}'
    if goal == '续航技枯竭应变':
        ok = (cmd != 'm0') and (foe1.front.hp < foe_hp0 or field1 in ('阴雨', '迷宫'))
        return ok, f'cmd={cmd},foe_hp={foe_hp0}->{foe1.front.hp},field={field1},m0pp={g1.pp[side][0][0]}'
    if goal == '属性完克压制逼换':
        ok = all(p.hp > 0 for p in own1.members)
        return ok, f'cmd={cmd},alive={sum(p.hp>0 for p in own1.members)}/6'
    raise ValueError(goal)


def certificate98(task: DisruptionTask, side: int, seed: int) -> dict:
    """校验每道干扰题：合法动作非空、至少 1 个动作达标、且至少 1 个动作失败（有区分度）。"""
    env = fixture98(task, side, seed)
    legal = env.legal_commands(side)
    oks = {}
    for c in legal:
        ok, detail = eval_outcome98(task, env, side, c, seed, d_info=None)
        oks[c] = (ok, detail)
    succ = [c for c, (ok, _) in oks.items() if ok]
    fail = [c for c, (ok, _) in oks.items() if not ok]
    if not succ:
        raise ValueError(f'干扰考题无可行达标动作: {task.goal} side={side} seed={seed} -> {oks}')
    if not fail:
        raise ValueError(f'干扰考题无区分度（全动作均通过）: {task.goal} side={side} seed={seed}')
    return {'goal': task.goal, 'side': side, 'seed': seed, 'successes': succ, 'failures': fail}


# ---- 旧 B97 快照对比辅助（仅在内存 patch，绝不修改任何文件）----
class _LegacyProgress96(NamedTuple):
    built: float
    marks: float
    stock: float
    follow: int
    locked: int
    guard: int
    critical: float
    pp: float
    usable: int
    health: float
    shield: float

    def utility(self):
        return (.030*self.built + .020*self.marks + .010*self.stock
                + .006*self.follow - .012*self.locked + .003*self.guard
                - .024*self.critical + .009*self.pp + .007*self.usable
                + .018*self.health + .015*self.shield)


def _legacy_snapshot96(game, side):
    own, foe = game.battle.teams[side], game.battle.teams[1-side]
    built = marks = stock = critical = pp = health = 0.
    usable = 0
    for slot, unit in enumerate(own.members):
        if unit.hp <= 0:
            critical += 1.
            continue
        ratio = min(1., unit.hp / max(unit.maximum, 1))
        health += ratio
        critical += max(0., 1. - ratio / .35)
        pet = game.spec[side][slot]
        for left, sk in zip(game.pp[side][slot], pet.skills):
            pp += min(1., max(0, left) / max(1, sk.pp))
            usable += int(left > 0)
        mem = game.memory[side][slot]
        if pet.awake and pet.talent in ('咏叹调', '宣叙调'):
            threshold = 3 if pet.talent == '咏叹调' else 5
            songs = min(3, mem.get('songs', 0))
            built += songs + (0.8 * min(1., mem.get('melody', 0) / threshold) if songs < 3 else 0.)
        if 'foe_buds' in mem:
            built += mem.get('plucked_count', 0)
            for target, bud in mem['foe_buds'].items():
                if not bud['plucked'] and foe.members[int(target)].hp > 0:
                    marks += min(3, bud['nourished']) / 3
        for target, count in mem.get('gangqi_targets', {}).items():
            if foe.members[int(target)].hp > 0:
                marks += count
        stock += (min(4, mem.get('mana', 0))/4 + min(4, mem.get('resonance', 0))/4
                  + min(5, mem.get('baiduo', 0))/5 + min(100, mem.get('douqi', 0))/100
                  + min(6, mem.get('gangqi', 0))/6)
        marks -= min(8, mem.get('local', {}).get('hunt_mark', 0))/8
    front = own.front
    loc = game.memory[side][own.active]['local'] if front.hp else {}
    return _LegacyProgress96(built, marks, stock, min(2, len(loc.get('follow', ()))),
                             int(bool(front.hp and front.locked)),
                             min(3, max(0, loc.get('immune', -1) - game.turn + 1)),
                             critical, pp, usable, health,
                             min(.5, front.shield / max(1, front.maximum)) if front.hp else 0.)


def _legacy_boost_threat(stages: dict, hp_ratio: float) -> float:
    if hp_ratio <= 0.0:
        return 0.0
    atk_s = max(0, int(stages.get('物攻', 0) or 0))
    mag_s = max(0, int(stages.get('魔攻', 0) or 0))
    spd_s = max(0, int(stages.get('速度', 0) or 0))
    top_off = max(atk_s, mag_s)
    off_threat = min(0.36, 0.015 * top_off + 0.015 * max(0, top_off - 1) ** 2)
    return (off_threat + 0.010 * spd_s) * (0.45 + 0.55 * hp_ratio)


def _legacy_advance(before, after, field_hit):
    if (after.songs > before.songs or after.plucked > before.plucked
            or after.injected > before.injected
            or (before.marked and not before.locked and after.locked)):
        return 1.
    if before.marked and field_hit:
        return .75
    if after.songs < 3 and after.melody > before.melody:
        return min(1., .8 + .2*(after.melody-before.melody-1))
    if not before.marked and after.half > before.half:
        return .5
    return 0.


def _legacy_window(g, side):
    own, foe = g.battle.teams[side], g.battle.teams[1-side]
    if own.front.hp <= .4*own.front.maximum or foe.front.hp <= .3*foe.front.maximum:
        return 'urgent'
    if any(0 < p.hp < .15*p.maximum for p in own.members):
        return 'ally'
    key = dev96.milestones(g, side)[own.active]
    if not (key.get('to_song') is not None or 'to_pluck' in key or 'injected' in key):
        return 'no_track'
    return ''


def _legacy_rescue(own, after, *, weights=None):
    return min(.04, .04 * sum(
        max(0, after.members[k].hp - p.hp) / p.maximum
        for k, p in enumerate(own.members)
        if k != own.active and 0 < p.hp < .15 * p.maximum
    ))


@contextmanager
def legacy_b97_mode():
    with patch.object(s3, '_boost_threat', _legacy_boost_threat), \
         patch.object(dev96, 'Progress', _LegacyProgress96), \
         patch.object(dev96, 'snapshot', _legacy_snapshot96), \
         patch.object(r97, 'advance', _legacy_advance), \
         patch.object(r97, 'window', _legacy_window), \
         patch.object(r97, 'rescue', _legacy_rescue):
        yield


def run_disruption_suite(model, *, use_legacy_b97: bool = False) -> tuple[list[dict], dict]:
    plan = [(task, sd, side) for task in DISRUPTION_TASKS for sd in SEEDS98 for side in (0, 1)]
    rows = []
    ctx = legacy_b97_mode() if use_legacy_b97 else _noop_ctx()
    with ctx:
        for task, sd, side in plan:
            env = fixture98(task, side, sd)
            agent = t95.make_agent(model, sd, side, True, development='routes')
            info = t95.decide(env, side, agent)
            cmd = info['cmd']
            ok, detail = eval_outcome98(task, env, side, cmd, sd, d_info=info)
            rows.append({
                'category': task.category,
                'goal': task.goal,
                'seed': sd,
                'side': side,
                'cmd': cmd,
                'skill': t95.move_id(env.game, side, cmd),
                'raw_top': info.get('raw_top_cmd'),
                'passed': bool(ok),
                'detail': detail,
                'reason': info.get('route_info', {}).get('reason'),
                'ms': info.get('elapsed_ms', 0.0),
                'sim_errs': info.get('sim_errs', 0),
                'switched': cmd.startswith('s'),
            })
    by_cat: dict[str, dict] = {}
    for r in rows:
        c = by_cat.setdefault(r['category'], {'passed': 0, 'total': 0})
        c['total'] += 1
        c['passed'] += int(r['passed'])
    sm = {
        'total': len(rows),
        'passed': sum(r['passed'] for r in rows),
        'by_category': by_cat,
        'median_ms': round(median(r['ms'] for r in rows), 2),
        'p95_ms': round(float(np.percentile([r['ms'] for r in rows], 95)), 2),
        'sim_errs': sum(r['sim_errs'] for r in rows),
        'switch_picks': sum(r['switched'] for r in rows),
    }
    return rows, sm


@contextmanager
def _noop_ctx():
    yield


def run_mirror_16(model, head=None):
    """在默认 B98 配置下运行 legacy 与 b95 双观测 16 局面 coupled=True 镜像对称校验。"""
    pool, teams = t95.pool_and_teams()
    out = {}
    for obs_v in ('legacy', 'b95'):
        pairs = []
        for idx in range(16):
            seed = 951001 + 37 * idx
            a, b = teams[idx], teams[18 + idx]
            ref = None
            refpub = None
            for side in (0, 1):
                from ai_v3.env_v3 import LadderBattleEnvV3
                from ai_v3.obs_v3 import extract_public_obs_v3
                env = LadderBattleEnvV3(team_pool=pool, use_pbrs=False)
                env.reset(seed=seed, team0=b if side else a, team1=a if side else b)
                pub = extract_public_obs_v3(env.game, side, env.tracker, version=obs_v)
                agent = t95.make_agent(model, seed, side, cover=True, version=obs_v, coupled=True, development='routes')
                info = t95.decide(env, side, agent)
                if side == 0:
                    ref, refpub = info, pub
                    continue
                same_order = (ref['me_cmds'] == info['me_cmds'] and ref['opp_cmds'] == info['opp_cmds'])
                gap = float(np.max(np.abs(np.array(ref['payoff_matrix']) - np.array(info['payoff_matrix'])))) if same_order else None
                exact = (
                    pub == refpub
                    and ref['raw_policy_probs'] == info['raw_policy_probs']
                    and same_order
                    and gap == 0.0
                    and ref['cmd'] == info['cmd']
                    and ref.get('route_info') == info.get('route_info')
                    and ref.get('development_reverted') == info.get('development_reverted')
                    and ref.get('forecast_probes') == info.get('forecast_probes')
                    and ref.get('value_source') == info.get('value_source')
                )
                pairs.append({
                    'seed': seed, 'exact': exact, 'obs_equal': pub == refpub,
                    'same_order': same_order, 'max_gap': gap,
                    'left_cmd': ref['cmd'], 'right_cmd': info['cmd'],
                })
        out[obs_v] = {
            'total': len(pairs),
            'exact_count': sum(p['exact'] for p in pairs),
            'max_gap': max(p['max_gap'] for p in pairs if p['max_gap'] is not None),
            'pairs': pairs,
        }
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--exam144', action='store_true')
    parser.add_argument('--mirror16', action='store_true')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(1)
    model = t95.load_actor_bundle_v3(str(t95.RUN_G), device='cpu')

    certs = []
    for task in DISRUPTION_TASKS:
        for sd in SEEDS98:
            for side in (0, 1):
                certs.append(certificate98(task, side, sd))

    b97_d_rows, b97_d_sm = run_disruption_suite(model, use_legacy_b97=True)
    b98_d_rows, b98_d_sm = run_disruption_suite(model, use_legacy_b97=False)
    print(f"DISRUPTION B97: {b97_d_sm['passed']}/{b97_d_sm['total']} {b97_d_sm['by_category']} med={b97_d_sm['median_ms']}ms sw={b97_d_sm['switch_picks']}", flush=True)
    print(f"DISRUPTION B98: {b98_d_sm['passed']}/{b98_d_sm['total']} {b98_d_sm['by_category']} med={b98_d_sm['median_ms']}ms sw={b98_d_sm['switch_picks']}", flush=True)

    summary = {
        'model_sha256': hashlib.sha256(t95.RUN_G.read_bytes()).hexdigest(),
        'disruption': {
            'certified': len(certs),
            'b97': b97_d_sm,
            'b98': b98_d_sm,
            'b97_rows': b97_d_rows,
            'b98_rows': b98_d_rows,
        },
    }

    if args.mirror16:
        m16 = run_mirror_16(model)
        summary['mirror_16'] = {
            k: {'total': v['total'], 'exact_count': v['exact_count'], 'max_gap': v['max_gap']}
            for k, v in m16.items()
        }
        print(f"MIRROR 16: legacy={m16['legacy']['exact_count']}/16 (gap={m16['legacy']['max_gap']}), b95={m16['b95']['exact_count']}/16 (gap={m16['b95']['max_gap']})", flush=True)

    if args.exam144:
        plan = [(q, s, sd) for q in t95.tasks() for sd in t95.SEEDS for s in (0, 1)]
        b97_ref = json.loads((D2 / 'results' / 'fix_batch97' / 'final' / 'routes.json').read_text(encoding='utf-8'))
        b97_map = {(r['group'], r['goal'], r['seed'], r['side']): r['passed'] for r in b97_ref}
        b97_sum = json.loads((D2 / 'results' / 'fix_batch97' / 'final' / 'summary.json').read_text(encoding='utf-8'))['routes']
        b98_rows = [t95.run_task(model, q, s, sd, True, 'legacy', development='routes') for q, s, sd in plan]
        b98_sm = t95.summarize(b98_rows)
        gained = sum(r['passed'] and not b97_map[(r['group'], r['goal'], r['seed'], r['side'])] for r in b98_rows)
        lost = sum(b97_map[(r['group'], r['goal'], r['seed'], r['side'])] and not r['passed'] for r in b98_rows)
        b98_sm['gained_vs_b97'] = gained
        b98_sm['lost_vs_b97'] = lost
        b98_sm['delta_median_ms_vs_b97'] = round(b98_sm['median_ms'] - b97_sum['median_ms'], 2)
        b98_sm['sim_errs'] = sum(tr.get('sim_errs', 0) for r in b98_rows for tr in r['trace'])
        b98_sm['b97_median_ms'] = b97_sum['median_ms']
        b98_sm['b97_passed'] = b97_sum['passed']
        b98_sm['b97_by_group'] = b97_sum['by_group']
        summary['exam_144'] = b98_sm
        (args.out / 'exam144_b98.json').write_text(json.dumps(b98_rows, ensure_ascii=False, indent=1), encoding='utf-8')
        print(f"EXAM 144 B98: {b98_sm['passed']}/144 (gained={gained}, lost={lost}) med={b98_sm['median_ms']}ms (delta={b98_sm['delta_median_ms_vs_b97']:+.2f}ms) by_group={b98_sm['by_group']}", flush=True)

    (args.out / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
