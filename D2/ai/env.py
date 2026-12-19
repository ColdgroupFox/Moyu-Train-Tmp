"""16 费镜像 6v6 双人强化学习环境与多进程向量化环境。"""
import multiprocessing as mp
import random
from pathlib import Path
import sys

import turn_core
from arena import ManualGame
from ai.team_preset import build_mirror_team
from ai.obs import (
    ACTION_DIM,
    ACTIONS,
    extract_privileged_obs,
    extract_public_obs,
    legal_mask,
    summarize_turn_events,
    zero_delta,
)


def _team_hp_ratio(team) -> float:
    cur = sum(max(0, m.hp) for m in team.members)
    mx = sum(max(1, m.maximum) for m in team.members)
    return cur / max(1, mx)


def _team_alive(team) -> int:
    return sum(1 for m in team.members if m.hp > 0)


class MirrorBattleEnv:
    """支持真实手动阵亡补位、摸鱼迷雾观测与非对称特权 Critic 的镜像对战环境。"""

    def __init__(
        self,
        *,
        max_turns: int = 100,
        shaping_coef: float = 0.05,
        jitter_pct: float = 0.0,
        shuffle_lead: bool = False,
        seed: int = 0,
    ):
        self.max_turns = max_turns
        self.shaping_coef = shaping_coef
        self.jitter_pct = jitter_pct
        self.shuffle_lead = shuffle_lead
        self.rng = random.Random(seed)
        self.game: ManualGame | None = None
        self.revealed = ({0}, {0})
        self.last_delta = (zero_delta(), zero_delta())
        self.done = False

    def pending_sides(self) -> list[int]:
        if self.game is None or self.game.outcome is not None:
            return []
        return [
            i for i in (0, 1)
            if not self.game.battle.teams[i].front.hp and self.game.battle.teams[i].bench()
        ]

    def legal_commands(self, side: int) -> list[str]:
        if self.done or self.game is None or self.game.outcome is not None:
            return []
        pending = self.pending_sides()
        if pending:
            return turn_core.replacement_options(
                self.game.battle.teams[side],
                side,
                pending,
                self.game.battle.restricted[side],
            )
        return self.game.legal(side)

    def _obs_bundle(self):
        g = self.game
        pub0 = extract_public_obs(g, 0, self.last_delta[0], self.revealed[0])
        pub1 = extract_public_obs(g, 1, self.last_delta[1], self.revealed[1])
        priv0 = extract_privileged_obs(g, 0)
        priv1 = extract_privileged_obs(g, 1)
        m0 = legal_mask(['wait'] if self.done else (self.legal_commands(0) or ['wait']))
        m1 = legal_mask(['wait'] if self.done else (self.legal_commands(1) or ['wait']))
        return (pub0, pub1), (priv0, priv1), (m0, m1)

    def reset(self, seed: int | None = None):
        if seed is not None:
            self.rng.seed(seed)
        g_seed = self.rng.randint(0, 2**31 - 1)
        t0 = build_mirror_team(self.rng, jitter_pct=self.jitter_pct, shuffle_lead=self.shuffle_lead)
        t1 = build_mirror_team(self.rng, jitter_pct=self.jitter_pct, shuffle_lead=self.shuffle_lead)
        self.game = ManualGame([t0, t1], seed=g_seed, limit=self.max_turns + 5)
        self.revealed = ({self.game.battle.teams[1].active}, {self.game.battle.teams[0].active})
        self.last_delta = (zero_delta(), zero_delta())
        self.done = False
        return self._obs_bundle()

    def _cmd_from_action(self, side: int, act) -> str:
        cmd = ACTIONS[act] if isinstance(act, int) else act
        legal = self.legal_commands(side)
        if not legal:
            return 'wait'
        if cmd not in legal:
            cmd = legal[0]
        return cmd

    def step(self, act0, act1):
        g = self.game
        cmd0 = self._cmd_from_action(0, act0)
        cmd1 = self._cmd_from_action(1, act1)

        alive_before = (_team_alive(g.battle.teams[0]), _team_alive(g.battle.teams[1]))
        hp_ratio_before = (_team_hp_ratio(g.battle.teams[0]), _team_hp_ratio(g.battle.teams[1]))
        front_hp_before = (g.battle.teams[0].front.hp, g.battle.teams[1].front.hp)
        front_max_hp = (g.battle.teams[0].front.maximum, g.battle.teams[1].front.maximum)
        sh_before = (g.battle.teams[0].front.shield, g.battle.teams[1].front.shield)
        w_before = g.fields.weather.active
        e_before = g.fields.environment.active

        pending = self.pending_sides()
        if pending:
            events = []
            cmds = (cmd0, cmd1)
            for i in pending:
                t = g.battle.teams[i]
                old = t.active
                choice = None if cmds[i] == 'wait' else int(cmds[i][1])
                if t.front.hp or (choice is not None and choice not in t.bench()):
                    continue
                slot = g.battle.switch(i, choice, rng=g.rng, engine=g)
                g.enter(i, old, g.turn + 1)
                events.append(dict(event='阵亡补位', side=i, slot=slot, old=old))
                g.outcome = turn_core.elimination(g.battle.teams)
                if g.outcome is not None:
                    break
        else:
            events = g.step_fast(cmd0, cmd1)

        # 更新双方可见的敌方已登场槽位
        self.revealed[0].add(g.battle.teams[1].active)
        self.revealed[1].add(g.battle.teams[0].active)

        front_hp_after = (g.battle.teams[0].front.hp, g.battle.teams[1].front.hp)
        sh_after = (g.battle.teams[0].front.shield, g.battle.teams[1].front.shield)
        self.last_delta = summarize_turn_events(
            events,
            (cmd0, cmd1),
            front_hp_before,
            front_max_hp,
            front_hp_after,
            sh_before,
            sh_after,
            g.fields.weather.active != w_before,
            g.fields.environment.active != e_before,
        )

        # 终局与截断判定
        winner = None
        if g.outcome in (0, 1):
            winner = g.outcome
            self.done = True
        elif g.outcome == 'draw':
            winner = -1
            self.done = True
        elif g.outcome is not None or g.turn >= self.max_turns:
            self.done = True
            a0, a1 = _team_alive(g.battle.teams[0]), _team_alive(g.battle.teams[1])
            if a0 != a1:
                winner = 0 if a0 > a1 else 1
            else:
                r0, r1 = _team_hp_ratio(g.battle.teams[0]), _team_hp_ratio(g.battle.teams[1])
                if abs(r0 - r1) > 1e-6:
                    winner = 0 if r0 > r1 else 1
                else:
                    winner = -1  # 平局

        # 奖励计算
        if self.done:
            if winner == 0:
                rew0, rew1 = 1.0, -1.0
            elif winner == 1:
                rew0, rew1 = -1.0, 1.0
            else:
                rew0, rew1 = 0.0, 0.0
        else:
            alive_after = (_team_alive(g.battle.teams[0]), _team_alive(g.battle.teams[1]))
            hp_ratio_after = (_team_hp_ratio(g.battle.teams[0]), _team_hp_ratio(g.battle.teams[1]))
            d_kill0 = (alive_before[1] - alive_after[1]) - (alive_before[0] - alive_after[0])
            d_hp0 = (hp_ratio_after[0] - hp_ratio_after[1]) - (hp_ratio_before[0] - hp_ratio_before[1])
            rew0 = self.shaping_coef * (d_kill0 + 0.2 * d_hp0)
            rew1 = -rew0

        info = {
            'turn': g.turn,
            'winner': winner,
            'alive': (_team_alive(g.battle.teams[0]), _team_alive(g.battle.teams[1])),
        }
        pub, priv, masks = self._obs_bundle()
        return pub, priv, masks, (rew0, rew1), self.done, info


def _worker_loop(conn, env_kwargs):
    d2_dir = str(Path(__file__).resolve().parent.parent)
    if d2_dir not in sys.path:
        sys.path.insert(0, d2_dir)
    from ai.env import MirrorBattleEnv

    env = MirrorBattleEnv(**env_kwargs)
    while True:
        cmd, data = conn.recv()
        if cmd == 'reset':
            conn.send(env.reset(data))
        elif cmd == 'step':
            a0, a1 = data
            pub, priv, masks, rews, done, info = env.step(a0, a1)
            ep_info = dict(info) if done else None
            if done:
                pub, priv, masks = env.reset()
            conn.send((pub, priv, masks, rews, done, ep_info))
        elif cmd == 'set_shaping':
            env.shaping_coef = float(data)
            conn.send(True)
        elif cmd == 'close':
            conn.close()
            break


class SubprocMirrorVecEnv:
    """多进程并行镜像环境（使用 spawn 上下文，兼容 Windows 与 Linux/Colab）。"""

    def __init__(self, num_envs: int, *, base_seed: int = 0, **env_kwargs):
        self.num_envs = num_envs
        ctx = mp.get_context('spawn')
        self._conns = []
        self._procs = []
        for idx in range(num_envs):
            parent_conn, child_conn = ctx.Pipe()
            kw = dict(env_kwargs, seed=base_seed + idx * 1009)
            p = ctx.Process(target=_worker_loop, args=(child_conn, kw), daemon=True)
            p.start()
            child_conn.close()
            self._conns.append(parent_conn)
            self._procs.append(p)

    def reset_all(self):
        for idx, c in enumerate(self._conns):
            c.send(('reset', None))
        return [c.recv() for c in self._conns]

    def step_all(self, acts0, acts1):
        for c, a0, a1 in zip(self._conns, acts0, acts1):
            c.send(('step', (int(a0), int(a1))))
        return [c.recv() for c in self._conns]

    def set_shaping(self, coef: float):
        for c in self._conns:
            c.send(('set_shaping', coef))
        for c in self._conns:
            c.recv()

    def close(self):
        for c in self._conns:
            try:
                c.send(('close', None))
            except Exception:
                pass
        for p in self._procs:
            p.join(timeout=2)
