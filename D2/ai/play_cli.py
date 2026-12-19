"""终端人机 16 费镜像对打 CLI（支持对打 HeuristicBot 或已训练的 Actor 权重）。"""
import argparse
from pathlib import Path
import sys

D2_DIR = Path(__file__).resolve().parent.parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import pets as pet_reg
from ai.bots import HeuristicBot
from ai.env import MirrorBattleEnv
from ai.obs import ACTION_DIM, ACTIONS, PRIVILEGED_OBS_DIM, PUBLIC_OBS_DIM, action_to_idx


def _badges_for(game, side: int) -> list[str]:
    team = game.battle.teams[side]
    slot = team.active
    pet = game.spec[side][slot]
    mem = game.memory[side][slot]
    badges = []
    pl = pet_reg.get_plugin(pet.name)
    if pl is not None:
        badges.extend(pl.status_badges(game, side, slot, mem))
    opp = 1 - side
    opp_slot = game.battle.teams[opp].active
    opp_pet = game.spec[opp][opp_slot]
    opp_mem = game.memory[opp][opp_slot]
    opp_pl = pet_reg.get_plugin(opp_pet.name)
    if opp_pl is not None:
        badges.extend(opp_pl.foe_status_badges(game, opp, opp_slot, opp_mem, side, slot))
    return badges


def _cmd_label(game, side: int, cmd: str) -> str:
    if cmd == 'wait':
        return '等待'
    if cmd.startswith('m'):
        idx = int(cmd[1:])
        pet = game.spec[side][game.battle.teams[side].active]
        return pet.skills[idx].name
    if cmd.startswith('s'):
        idx = int(cmd[1:])
        return f"换上 {game.spec[side][idx].name}"
    return cmd


def _render_state(env: MirrorBattleEnv):
    g = env.game
    w = g.fields.weather
    e = g.fields.environment
    pending = env.pending_sides()
    phase_tag = ' [阵亡补位]' if pending else ''
    print(f"\n=== 回合 {g.turn}{phase_tag} | 天气: {w.active or '无'}({w.rounds}) | 环境: {e.active or '无'}({e.rounds}) ===")
    for side, label in ((0, '己方'), (1, '敌方')):
        t = g.battle.teams[side]
        f = t.front
        pet = g.spec[side][t.active]
        pps = g.pp[side][t.active]
        st = {k: v for k, v in f.stages.items() if v}
        tk = list(f.ticks)
        bd = _badges_for(g, side)
        print(
            f"  [{label}] {pet.name} HP:{f.hp}/{f.maximum} 盾:{f.shield} "
            f"强化:{st or '无'} 异常:{tk or '无'} 标记:{bd or '无'}"
        )
        if side == 0:
            sk_str = ' | '.join(
                f"m{idx}:{s.name}({s.element}{s.power or '--'},先手{s.priority},{pps[idx]}/{s.pp})"
                for idx, s in enumerate(pet.skills)
            )
            print(f"         技能: {sk_str}")
            bench_str = ' | '.join(
                f"s{idx}:{g.spec[0][idx].name}({m.hp}/{m.maximum}"
                + ('[场上]' if idx == t.active else ('[阵亡]' if m.hp <= 0 else ''))
                + ')'
                for idx, m in enumerate(t.members)
            )
            print(f"         阵容: {bench_str}")
        else:
            rev = env.revealed[0]
            foe_str = ' | '.join(
                f"{idx}:{g.spec[1][idx].name if idx in rev else '未登场'}"
                + (f"({m.hp}/{m.maximum})" if idx in rev else '')
                for idx, m in enumerate(t.members)
            )
            alive_cnt = sum(1 for m in t.members if m.hp > 0)
            print(f"         敌阵(存活{alive_cnt}/6): {foe_str}")


def main():
    p = argparse.ArgumentParser(description='16 费镜像人机对打')
    p.add_argument('--ckpt', type=str, default='', help='可选：已训练的 actor_latest.pt 路径，留空则对打 HeuristicBot')
    p.add_argument('--deterministic', action='store_true', help='AI 固定选概率最高的一招')
    p.add_argument('--show-probs', action='store_true', help='显示 AI 的 Top-3 出招概率')
    p.add_argument('--seed', type=int, default=42)
    args = p.parse_args()

    env = MirrorBattleEnv(max_turns=100, shaping_coef=0.0, seed=args.seed)
    (pub0, pub1), _, (m0, m1) = env.reset(seed=args.seed)

    actor = None
    h1 = None
    if args.ckpt:
        import torch
        from ai.model import MirrorRecurrentAC

        ckpt = torch.load(args.ckpt, map_location='cpu', weights_only=False)
        actor = MirrorRecurrentAC(PUBLIC_OBS_DIM, PRIVILEGED_OBS_DIM, ACTION_DIM, ckpt.get('hidden_dim', 256))
        actor.load_state_dict(ckpt['actor_state_dict'], strict=False)
        actor.eval()
        h1 = actor.init_hidden(1)
        print(f"已加载 AI 权重: {args.ckpt}")
    else:
        bot = HeuristicBot(seed=args.seed + 1)
        print("当前对手: HeuristicBot（规则基准）")

    done = False
    while not done:
        _render_state(env)
        legal0 = env.legal_commands(0)
        print(f"合法动作: {legal0}")
        cmd0 = input("请输入己方动作 (如 m0 / s1 / wait): ").strip()
        while cmd0 not in legal0:
            cmd0 = input(f"非法动作，请重输 {legal0}: ").strip()
        a0 = action_to_idx(cmd0)

        top_str = ''
        if actor is not None:
            import torch

            o1_t = torch.tensor(pub1, dtype=torch.float32).unsqueeze(0)
            m1_t = torch.tensor(m1, dtype=torch.bool).unsqueeze(0)
            act1, _, _, h1, probs = actor.act(o1_t, None, m1_t, h1, deterministic=args.deterministic)
            a1 = int(act1.item())
            if args.show_probs:
                pr = probs[0].tolist()
                top3 = sorted(
                    ((i, pr[i]) for i in range(len(pr)) if m1[i]),
                    key=lambda x: -x[1],
                )[:3]
                top_str = ' | AI思考: ' + ', '.join(
                    f"{_cmd_label(env.game, 1, ACTIONS[i])}({p*100:.1f}%)" for i, p in top3
                )
        else:
            a1 = bot.select_action(env.game, 1, env.legal_commands(1))

        lbl0 = _cmd_label(env.game, 0, cmd0)
        lbl1 = _cmd_label(env.game, 1, ACTIONS[a1])
        hp_b = (env.game.battle.teams[0].front.hp, env.game.battle.teams[1].front.hp)
        (pub0, pub1), _, (m0, m1), _, done, info = env.step(a0, a1)
        hp_a = (env.game.battle.teams[0].front.hp, env.game.battle.teams[1].front.hp)
        print(f"-> 你: {lbl0} | 对手: {lbl1}{top_str}")
        print(f"   血量变化: 己方 {hp_b[0]}->{hp_a[0]} | 敌方 {hp_b[1]}->{hp_a[1]}")

    print(f"\n对局结束！胜者: {info['winner']}（0=己方, 1=敌方, -1=平局），总回合: {info['turn']}")


if __name__ == '__main__':
    main()
