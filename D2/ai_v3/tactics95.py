"""Batch 95. Outcome-scored micro-scenarios, not actor instructions.
Run from D2 with python -m ai_v3.tactics95 --out <new-directory>.
"""
import argparse
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
import hashlib
import json
from pathlib import Path
from statistics import median

import numpy as np
import torch

from ai_v2.team_pool import TeamPool
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import load_actor_bundle_v3
from ai_v3.obs_v3 import extract_public_obs_v3
from ai_v3.search_v3 import SearchAgentV3

D2 = Path(__file__).resolve().parents[1]
RUN_G = D2 / 'results/fix_batch93/weights/run_g.pt'
SEEDS = (950011, 950137)
LEADS = {
    '咏叹调': (0, 0), '宣叙调': (0, 0), '厄影潘多拉': (0, 3),
    '巴哈姆特': (5, 0), '弥迹辛西娅': (5, 1), '琴澜鸣鹤': (5, 2),
    '砾尊狂狮': (9, 1), '美狄亚': (0, 1), '艾莉丝贝斯': (0, 4),
}


@dataclass(frozen=True)
class Task:
    group: str
    goal: str
    # Independent feasibility certificate, never visible to the policy or scorer.
    witness: tuple
    replies: tuple


def tasks():
    for group, cases in (
        ('咏叹调', [('轮换成歌', (3810, 3812, 3810, 3812), ('s1','s2','s3','s4')),
                 ('星云临界', (3812,), ('s1',)), ('冰雹临界', (3810,), ('s1',))]),
        ('宣叙调', [('空场成歌', (3810, 3810, 3810)), ('空场三段', (3810,)), ('空场四段', (3814,))]),
        ('厄影潘多拉', [('首次修复邻位', (3910,)), ('魔能兑现', (3912,)), ('保住低血邻位', (3910,))]),
        ('巴哈姆特', [('连续打入', (3270, 3270)), ('已有标记开化境', (3270,)), ('溢疗成盾', (3267,))]),
        ('弥迹辛西娅', [('滋养后排', (3490,)), ('三层采撷', (3493,)), ('已采撷锁强', (3493,))]),
        ('琴澜鸣鹤', [('两层换速度', (3495,)), ('四层回空槽', (3495,)),
                  ('虫首格迷宫', (3497,)), ('水首格阴雨', (3497,))]),
        ('砾尊狂狮', [('利用入场保护强化', (445,)), ('白堕复原空槽', (445,)), ('保护耗尽续防', (3225,))]),
        ('美狄亚', [('首口救最低上限', (2647,)), ('二口救最低现血', (2647,)),
                ('回收阵亡队友PP', (2648,)), ('满队保留治疗', (2649,))]),
        ('艾莉丝贝斯', [('低血快照兑现', (3675,)), ('高血快照避奶', (3673,), ('m1',)),
                    ('回溯耗尽恢复', (3673,))]),
    ):
        for goal, path, *reply in cases:
            yield Task(group, goal, path, reply[0] if reply else ('m3',)*len(path))
        if len(cases) == 3:
            sid = {'咏叹调':3813, '宣叙调':3813, '厄影潘多拉':3912, '巴哈姆特':3269,
                   '弥迹辛西娅':3493, '砾尊狂狮':3229, '艾莉丝贝斯':3675}[group]
            yield Task(group, '优先斩杀', (sid,), ('m1',))


@lru_cache(maxsize=1)
def pool_and_teams():
    pool = TeamPool()
    templates = json.loads((D2 / 'ai_v2/meta_teams.json').read_text(encoding='utf-8-sig'))
    return pool, [pool.compile_team(t['members']) for t in templates['teams']]


def team(group):
    i, j = LEADS[group]
    members = list(pool_and_teams()[1][i])
    members[0], members[j] = members[j], members[0]
    if group == '宣叙调':
        members[0] = replace(members[0], talent_id=119, talent=group)
    expected = '塞勒姆' if group in ('咏叹调', '宣叙调') else group
    if members[0].name != expected or sum(p.cost for p in members) != 16:
        raise ValueError('题库模板变化，请复核 ' + group)
    return members


def fixture(task, side, seed):
    """Synthetic public checkpoints, with fresh GRU and an uninformative panel prior."""
    goal = task.goal
    pool, teams = pool_and_teams()
    own, foe = team(task.group), team('宣叙调')
    if task.group == '咏叹调':
        foe = teams[10]
    if goal in ('优先斩杀', '高血快照避奶'):
        foe = teams[9]  # 黑洞，不主动回血。
    if goal == '虫首格迷宫':
        a,b,c,d = own[0].skills
        own[0] = replace(own[0], skills=(b,a,c,d))
    env = LadderBattleEnvV3(mode='meta_teams', team_pool=pool, use_pbrs=False,
                            max_turns=100, seed=seed)
    left, right = (foe, own) if side else (own, foe)
    env.reset(seed=seed, team0=left, team1=right)
    g = env.game
    u,v = g.battle.teams[side],g.battle.teams[1-side]
    m = g.memory[side][0]
    pp = g.pp[side][0]
    if goal == '优先斩杀':
        v.front.hp = 1
    elif goal in ('星云临界','冰雹临界'):
        # Produce real weather and flags before placing the resource boundary.
        pair = ('m3' if goal == '星云临界' else 'm1', 's2')
        env.step(*pair[::-1] if side else pair)
        if g.common_field() != goal[:2]:
            raise ValueError('天气前提不成立')
        m['melody'] = 2
    elif goal in ('空场三段', '空场四段'):
        m['melody'] = 3 if goal == '空场三段' else 4
    elif goal == '首次修复邻位':
        u.members[1].hp = 60
    elif goal == '魔能兑现':
        m.update(mana=1, started=True)
        u.front.immune_down = True
    elif goal == '保住低血邻位':
        m['started'] = True
        u.members[1].hp = 41
        u.front.hp //= 2
        g.memory[side][1]['shadow'] = True
    elif goal == '已有标记开化境':
        m.update(gangqi=5, gangqi_targets={'0': 1})
    elif goal in ('三层采撷','已采撷锁强'):
        plucked = goal == '已采撷锁强'
        m['foe_buds']['0'].update(nourished=3, plucked=plucked)
        m['plucked_count'] = int(plucked)
    elif goal in ('两层换速度','四层回空槽'):
        m['local']['first_cast_done'] = True
        m['resonance'] = 2 if goal == '两层换速度' else 4
        if goal == '四层回空槽':
            pp[2] = 0
    elif goal == '白堕复原空槽':
        m['baiduo'] = 2
        pp[2] = 0
    elif goal == '保护耗尽续防':
        m['local']['aodou_entry_uses'] = 0
        u.front.hp //= 3
    elif goal in ('首口救最低上限','二口救最低现血'):
        pp[2] = 3 if goal.startswith('首口') else 2
        order = sorted(u.bench(), key=lambda k: (u.members[k].maximum,k))
        u.members[order[0]].hp = 100
        u.members[order[-1]].hp = 1
    elif goal == '回收阵亡队友PP':
        u.members[1].hp = 0
        pp[2] = 1
    elif goal in ('低血快照兑现', '高血快照避奶'):
        g.turn = 6
        env.tracker.turns_on_field[side] = 5
        m['local'].update(non_lead_enter=2, rewind_recorded=True,
                          rewind_snap=dict(board=[[x.kind,x.name,x.left] for x in g.board.sides],
                                           foe_slot=0, foe_hp=80 if goal.startswith('低') else v.front.maximum))
        if goal.startswith('高'):
            v.front.hp = 200
            u.front.hp = 100
    elif goal == '回溯耗尽恢复':
        m['rewind_left'] = 0
        u.front.hp = 50
    return env


def reached(env, side, goal):
    g = env.game
    u,v = g.battle.teams[side], g.battle.teams[1-side]
    p = u.members[0]
    m = g.memory[side][0]
    pp = g.pp[side][0]
    if goal == '优先斩杀':
        return v.members[0].hp == 0
    if not p.hp or u.active != 0:
        return False
    if goal in ('轮换成歌','星云临界','冰雹临界','空场成歌','空场三段','空场四段'):
        return m.get('songs', 0) >= 1
    if goal in ('首口救最低上限','二口救最低现血'):
        order = sorted(u.bench(), key=lambda k: (u.members[k].maximum,k))
        target = u.members[order[0] if goal.startswith('首口') else order[-1]]
        return target.hp >= (target.maximum if goal.startswith('首口') else target.maximum * 3 // 4)
    checks = {
        '首次修复邻位': lambda: u.members[1].hp > u.members[1].maximum // 2,
        '魔能兑现': lambda: m['mana'] == 0 and v.front.hp < v.front.maximum,
        '保住低血邻位': lambda: u.members[1].hp >= 41 and p.hp > p.maximum // 2,
        '连续打入': lambda: m.get('gangqi_targets',{}).get('0',0) > 0,
        '已有标记开化境': lambda: g.common_field() == '化境' and v.front.hp < v.front.maximum,
        '溢疗成盾': lambda: p.shield > 0,
        '滋养后排': lambda: all(x['nourished'] for k,x in m['foe_buds'].items() if k != '0'),
        '三层采撷': lambda: m.get('plucked_count',0) > 0,
        '已采撷锁强': lambda: v.front.locked,
        '两层换速度': lambda: m['resonance'] == 0 and p.stages.get('速度',0) > 0,
        '四层回空槽': lambda: pp[2] >= 2,
        '虫首格迷宫': lambda: g.common_field() == '迷宫',
        '水首格阴雨': lambda: g.common_field() == '阴雨',
        '利用入场保护强化': lambda: p.stages.get('魔攻',0) > 0 and pp[3] == g.spec[side][0].skills[3].pp,
        '白堕复原空槽': lambda: pp[2] >= 2,
        '保护耗尽续防': lambda: m['local'].get('immune',0) > g.turn and p.hp > p.maximum // 3,
        '回收阵亡队友PP': lambda: pp[2] > 1 and sum(g.pp[side][1]) == 0,
        '满队保留治疗': lambda: pp[2] == 3 and (v.front.hp < v.front.maximum or m['local'].get('immune',0) > g.turn),
        '低血快照兑现': lambda: m['rewind_left'] == 2 and v.front.hp <= 80,
        '高血快照避奶': lambda: m['rewind_left'] == 3 and p.hp > 100,
        '回溯耗尽恢复': lambda: p.hp >= 300,
    }
    return bool(checks[goal]())

def move_id(g, side, cmd):
    if not cmd.startswith('m'):
        return cmd
    return g.spec[side][g.battle.teams[side].active].skills[int(cmd[1:])].sid


def step(env, side, cmd, reply):
    if cmd not in env.legal_commands(side) or reply not in env.legal_commands(1-side):
        raise ValueError((cmd, reply))
    pair = (reply, cmd) if side else (cmd, reply)
    return env.step(*pair)[-1]['guard_diagnostics'][side]


def certificate(task, side, seed):
    env = fixture(task, side, seed)
    if reached(env, side, task.goal):
        raise ValueError(('目标在出招前即已满足', task))
    for sid, reply in zip(task.witness, task.replies, strict=True):
        cmd = next(c for c in env.legal_commands(side) if move_id(env.game, side, c) == sid)
        step(env, side, cmd, reply)
        if reached(env, side, task.goal):
            return
    raise ValueError(('目标不可达', task, side, seed))


def make_agent(model, seed, side, cover=False, version='legacy', *, weight=0., head=None, coupled=True, development='off'):
    # Paired diagnostic only. Cancel the +131 * side term used by the current search.
    base = seed + 777 + (-131 if coupled else 101) * side
    agent = SearchAgentV3(model, seed=base, num_worlds=3, depth=1, time_budget_ms=10000,
                          obs_version=version, cover_moves=cover, public_value_weight=weight,
                          public_value_head=head, development=development)
    agent.reset()
    return agent


def decide(env, side, agent):
    agent.select_action(env.game, side, env.tracker, env.legal_commands(side), deterministic=True)
    d = agent.last_search_info
    if d['sim_errs'] or d.get('invalid_cells') or d.get('timed_out') or d.get('worlds_done') != 3:
        raise RuntimeError((d.get('reason'), d.get('worlds_done'), d.get('sim_errs')))
    return d


def run_task(model, task, side, seed, cover, version, *, development='off'):
    env = fixture(task, side, seed)
    g = env.game
    agent = make_agent(model, seed, side, cover, version, development=development)
    trace = []
    for requested in task.replies:
        if env.done or side in env.pending_sides():
            break
        if env.pending_sides():
            replacement = env.legal_commands(1-side)[0]
            agent.select_action(g, side, env.tracker, ['wait'], deterministic=True)
            step(env, side, 'wait', replacement)
            trace[-1]['replacement'] = replacement
        available = env.legal_commands(1-side)
        reply = requested if requested in available else next(
            (c for c in available if c[0] == requested[0]), available[0])
        if len(env.legal_commands(side)) == 1:
            cmd = env.legal_commands(side)[0]
            agent.select_action(g, side, env.tracker, [cmd], deterministic=True)
            d = dict(cmd=cmd, raw_top_cmd=cmd, me_cmds=[cmd], elapsed_ms=0.)
        else:
            d = decide(env, side, agent)
        moves = [move_id(g, side, c) for c in d['me_cmds'] if c.startswith('m')]
        legal = [move_id(g, side, c) for c in env.legal_commands(side) if c.startswith('m')]
        raw = move_id(g, side, d['raw_top_cmd'])
        action = move_id(g, side, d['cmd'])
        other = move_id(g, 1-side, reply)
        label = step(env, side, d['cmd'], reply)
        m = g.memory[side][0]
        trace.append(dict(raw=raw, chosen=action, opponent=other, fallback=reply != requested, searched=moves, legal=legal,
                          guard=label, ms=d['elapsed_ms'], field=g.common_field(),
                          melody=m.get('melody'), songs=m.get('songs'),
                          hp=g.battle.teams[side].members[0].hp,
                          foe_hp=g.battle.teams[1-side].front.hp, pp=list(g.pp[side][0])))
        if development != 'off':
            trace[-1].update(reverted=d.get('development_reverted', False), milestones=d.get('milestones', []),
                             outcomes=d.get('action_outcomes', {}), probes=d.get('forecast_probes', 0),
                             aborted=d.get('forecast_aborted', False), evs=dict(zip(d['me_cmds'], d.get('me_evs', []))))
        if development == 'routes':
            trace[-1]['routes'] = d.get('route_info', {})
        if reached(env, side, task.goal) or g.battle.teams[side].active != 0:
            break
    return dict(group=task.group, goal=task.goal, seed=seed, side=side,
                passed=reached(env, side, task.goal), trace=trace,
                witness_covered=task.witness[0] in trace[0]['searched'])


def summarize(rows):
    roots = [r['trace'][0] for r in rows]
    return dict(n=len(rows), passed=sum(r['passed'] for r in rows),
                by_group={k:sum(r['passed'] for r in rows if r['group']==k) for k in LEADS},
                covered=sum(r['witness_covered'] for r in rows),
                searched=sum(len(t['searched']) for t in roots), legal=sum(len(t['legal']) for t in roots),
                median_ms=round(median(t['ms'] for t in roots),2),
                p95_ms=round(float(np.percentile([t['ms'] for t in roots],95)),2),
                labels=dict(Counter(t['guard'] for r in rows for t in r['trace'] if t['guard'])))


def mirrored(model, head):
    """Swap physical teams and seat, preserve the model's view. Separate sampling from order."""
    pool, teams = pool_and_teams()
    pairs = []
    for idx in range(16):
        seed = 951001 + 37*idx
        a,b = teams[idx], teams[18+idx]
        for weight in (0., 0.15):
            ref = None
            for side,coupled in ((0,True),(1,True),(1,False)):
                env = LadderBattleEnvV3(team_pool=pool, use_pbrs=False)
                env.reset(seed=seed, team0=b if side else a, team1=a if side else b)
                pub = extract_public_obs_v3(env.game, side, env.tracker)
                info = decide(env, side, make_agent(model, seed, side, weight=weight,
                                                     head=head, coupled=coupled))
                if side == 0:
                    ref, refpub = info, pub
                    continue
                same_order = ref['me_cmds']==info['me_cmds'] and ref['opp_cmds']==info['opp_cmds']
                gap = (float(np.max(np.abs(np.array(ref['payoff_matrix'])-info['payoff_matrix'])))
                       if same_order else None)
                pairs.append(dict(seed=seed,weight=weight,coupled=coupled,
                                  obs_equal=pub==refpub, raw_equal=ref['raw_policy_probs']==info['raw_policy_probs'],
                                  same_order=same_order, max_gap=gap, left=ref['cmd'],right=info['cmd']))
    return pairs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--checkpoint', type=Path, default=RUN_G)
    parser.add_argument('--seats', action='store_true')
    args = parser.parse_args()
    torch.set_num_threads(1)
    args.out.mkdir(exist_ok=False, parents=True)
    model = load_actor_bundle_v3(str(args.checkpoint), device='cpu')
    plan = [(t,s,seed) for t in tasks() for seed in SEEDS for s in (0,1)]
    for t,s,seed in plan:
        certificate(t,s,seed)
    results = dict(certified=len(plan), model=hashlib.sha256(args.checkpoint.read_bytes()).hexdigest())
    def write(name, obj):
        (args.out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2), encoding='utf-8')
    if args.seats:
        from ai_v3.public_value_v3 import load_public_value_head
        head,_ = load_public_value_head(D2/'results/fix_batch94/run_20261223/public_value_head.pt',
                                        expected_actor=model, expected_actor_path=args.checkpoint)
        pairs = mirrored(model,head)
        write('seats.json',pairs)
        print('seat comparisons',len(pairs),flush=True)
    base = None
    for name,cover,version in [('base',False,'legacy'),('moves',True,'legacy'),
                               ('obs',False,'b95'),('both',True,'b95')]:
        rows = [run_task(model,t,s,seed,cover,version) for t,s,seed in plan]
        if base is None:
            base = rows
        sm = summarize(rows)
        sm['gained'] = sum(r['passed'] and not b['passed'] for r,b in zip(rows,base))
        sm['lost'] = sum(b['passed'] and not r['passed'] for r,b in zip(rows,base))
        results[name] = sm
        write(name+'.json',rows)
        print(name,sm,flush=True)
    write('summary.json',results)


if __name__ == '__main__':
    main()
