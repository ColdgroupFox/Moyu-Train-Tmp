"""V3.3 实战交互 CLI：人机对弈（--mode pvp）与战术军师（--mode advisor / --advisor）。"""
import argparse
from pathlib import Path
import random
import sys

D2_DIR = Path(__file__).resolve().parent.parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

from ai_v2.bots_v2 import HeuristicBotV2
from ai_v2.obs_v2 import action_to_idx
from ai_v2.team_pool import TeamPool
from ai_v3.env_v3 import LadderBattleEnvV3
from ai_v3.model_v3 import build_model_v3, load_actor_bundle_v3
from ai_v3.panel_infer_v3 import HIDDEN_STAT_NAMES
from ai_v3.search_v3 import SearchAgentV3


def _fmt_pet_line(game, side: int, slot: int, is_active: bool) -> str:
    m = game.battle.teams[side].members[slot]
    p = game.spec[side][slot]
    mark = '*' if is_active else ' '
    status = ','.join(m.ticks.keys()) if m.ticks else ''
    stages = ' '.join(f'{k}{v:+d}' for k, v in m.stages.items() if v) if is_active else ''
    sh = f'盾{m.shield}' if (is_active and m.shield > 0) else ''
    extra = ' '.join(x for x in (status, stages, sh) if x)
    return f"  [{slot}]{mark} {p.name:<8} ({'/'.join(p.types):<4}) HP {max(0, m.hp):>4}/{m.maximum:<4} {extra}"


def _cmd_label(game, side: int, cmd: str) -> str:
    t = game.battle.teams[side]
    if cmd.startswith('m') and len(cmd) == 2 and cmd[1].isdigit():
        k = int(cmd[1])
        sk = game.spec[side][t.active].skills[k]
        pp = game.pp[side][t.active][k]
        return f'{cmd} {sk.name} (威{sk.power}/速{sk.priority}/PP{pp}/{sk.pp})'
    if cmd.startswith('s') and len(cmd) == 2 and cmd[1].isdigit():
        s = int(cmd[1])
        m = game.battle.teams[side].members[s]
        p = game.spec[side][s]
        return f'{cmd} 换->{p.name} (HP {m.hp}/{m.maximum})'
    return cmd


def _render_board(env: LadderBattleEnvV3):
    g = env.game
    w = g.fields.weather
    e = g.fields.environment
    print('=' * 72)
    print(f"回合 {g.turn + 1} | 天气: {w.active or '无'}({w.rounds if w.active else 0}) | 环境: {e.active or '无'}({e.rounds if e.active else 0})")
    print('[己方 Side 0]')
    for i in range(len(g.spec[0])):
        print(_fmt_pet_line(g, 0, i, i == g.battle.teams[0].active))
    print('[敌方 Side 1]')
    for i in range(len(g.spec[1])):
        print(_fmt_pet_line(g, 1, i, i == g.battle.teams[1].active))


def _render_advisor(agent: SearchAgentV3, env: LadderBattleEnvV3):
    info = agent.last_search_info
    print(f"\n[V3.3 军师] 耗时 {info.get('elapsed_ms', 0):.1f} ms | 估值={info.get('value_source', '?')} | 求解={info.get('solver', '?')}")
    cands = info.get('candidates', [])[:3]
    for rank, c in enumerate(cands, 1):
        print(f"  Top-{rank}: {_cmd_label(env.game, 0, c['cmd']):<34} | EV={c['ev']:+.4f} | 先验={c['raw_prior']:.3f} | 策略权重={c['weight']:.3f}")
    opps = info.get('opp_responses', [])[:2]
    if opps:
        opp_txt = ', '.join(f"{o['cmd']}({o['prior']:.2f})" for o in opps)
        print(f"  敌方预测应对: {opp_txt}")
    opp_slot = env.game.battle.teams[1].active
    infer = env.tracker.infer[0]
    parts = []
    for st in HIDDEN_STAT_NAMES:
        lo, hi, conf, _ = infer.get_interval(opp_slot, st)
        parts.append(f'{st}[{int(lo)}~{int(hi)},{conf:.0%}]')
    print('  敌方五维推断: ' + ' '.join(parts))


def _pick_team(pool: TeamPool, spec: str, rng: random.Random):
    if not spec or spec == 'random':
        return rng.choice(pool.templates)['members']
    idx = int(spec)
    return pool.templates[idx % len(pool.templates)]['members']


def _load_or_fallback_model(ckpt_path: str):
    p = Path(ckpt_path)
    if p.is_file():
        return load_actor_bundle_v3(p, device='cpu')
    print(f'[Warn] 未找到权重 {p}，使用未训练临时 V3.2 模型做演练。')
    m = build_model_v3('v3_2', d_model=64, dim_feedforward=128, num_layers=2, hidden_dim=64)
    m.has_trained_value = False
    m.eval()
    return m


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Roco AI V3.3 实战对弈 & 战术军师 CLI')
    p.add_argument('--mode', choices=('pvp', 'advisor'), default='pvp')
    p.add_argument('--advisor', action='store_true', help='在 pvp 模式下同时显示战术军师推荐')
    p.add_argument('--checkpoint', type=str, default=str(Path(__file__).parent / 'checkpoints' / 'v3_2_u480.pt'))
    p.add_argument('--depth', type=int, default=1)
    p.add_argument('--worlds', type=int, default=3)
    p.add_argument('--solver', choices=('regret', 'expected'), default='regret')
    p.add_argument('--cover-moves', dest='cover_moves', action='store_true', default=True, help='根搜索追加全部合法技能（默认开启）')
    p.add_argument('--no-cover-moves', dest='cover_moves', action='store_false', help='关闭根搜索全技能覆盖')
    p.add_argument('--development', choices=('off', 'progress', 'forecast', 'routes'), default=None,
                   help='发育估值模式（depth=1 时默认 routes）')
    p.add_argument('--team0', type=str, default='0', help='meta_teams 索引或 random')
    p.add_argument('--team1', type=str, default='1', help='meta_teams 索引或 random')
    p.add_argument('--seed', type=int, default=10000)
    p.add_argument('--max-turns', type=int, default=100)
    p.add_argument('--dry-run-turns', type=int, default=0, help='非交互自动演练 N 回合')
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    rng = random.Random(args.seed)
    pool = TeamPool()
    t0 = _pick_team(pool, args.team0, rng)
    t1 = _pick_team(pool, args.team1, rng)
    env = LadderBattleEnvV3(mode='meta_teams', team_pool=pool, max_turns=args.max_turns, use_pbrs=False, seed=args.seed)
    env.reset(seed=args.seed, team0=t0, team1=t1)

    model = _load_or_fallback_model(args.checkpoint)
    show_advisor = (args.mode == 'advisor') or args.advisor or (args.dry_run_turns > 0)
    dev_mode = args.development if args.development is not None else ('routes' if args.depth == 1 else 'off')
    agent_side0 = SearchAgentV3(
        model, depth=args.depth, num_worlds=args.worlds, solver=args.solver,
        cover_moves=args.cover_moves, development=dev_mode, seed=args.seed + 11,
    )
    agent_side0.reset()
    ai_opp = SearchAgentV3(
        model, depth=args.depth, num_worlds=args.worlds, solver=args.solver,
        cover_moves=args.cover_moves, development=dev_mode, seed=args.seed + 29,
    )
    ai_opp.reset()
    bot_opp = HeuristicBotV2(seed=args.seed + 37)

    turns_run = 0
    while not env.done:
        _render_board(env)
        legal0 = env.legal_commands(0)
        legal1 = env.legal_commands(1)
        if show_advisor:
            rec_a0 = agent_side0.select_action(env.game, 0, env.tracker, legal0, deterministic=True)
            _render_advisor(agent_side0, env)
        else:
            rec_a0 = None

        print('\n可选动作:')
        for i, c in enumerate(legal0):
            print(f'  ({i}) {_cmd_label(env.game, 0, c)}')

        if args.dry_run_turns > 0:
            a0 = rec_a0 if rec_a0 is not None else action_to_idx(legal0[0])
            a1 = bot_opp.select_action(env.game, 1, legal1)
            print(f"\n[DryRun] Side0 执行: {agent_side0.last_search_info.get('cmd', legal0[0])}")
        else:
            raw = input('\n请输入动作编号或指令 (如 0 / m0 / s1，q 退出): ').strip()
            if raw.lower() in ('q', 'quit', 'exit'):
                print('已退出对局。')
                return 0
            if raw.isdigit() and int(raw) < len(legal0):
                a0 = action_to_idx(legal0[int(raw)])
            elif raw in legal0:
                a0 = action_to_idx(raw)
            else:
                a0 = rec_a0 if rec_a0 is not None else action_to_idx(legal0[0])
                print(f'[提示] 输入无效，自动采用默认动作: {legal0[0]}')

            if args.mode == 'pvp':
                a1 = ai_opp.select_action(env.game, 1, env.tracker, legal1, deterministic=True)
            else:
                a1 = bot_opp.select_action(env.game, 1, legal1)

        _, _, _, _, done, info = env.step(a0, a1)
        turns_run += 1
        if args.dry_run_turns > 0 and turns_run >= args.dry_run_turns:
            print(f'\n[DryRun 完成] 已运行 {turns_run} 回合，当前存活: {info["alive"][0]} vs {info["alive"][1]}')
            return 0
        if done:
            _render_board(env)
            print(f"\n对局结束! 胜者={info['winner']} 回合={info['turn']} 存活={info['alive']}")
            return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
