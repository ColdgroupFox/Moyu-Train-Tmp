"""通用多宠 16 费天梯强化学习环境（支持战报导出与多进程异常隔离）。"""
import multiprocessing as mp
from pathlib import Path
import random
import sys
import traceback

from arena import ManualGame
import turn_core
from ai_v2.obs_v2 import (
    ACTION_DIM,
    ACTIONS,
    PublicBattleTracker,
    extract_privileged_obs_v2,
    extract_public_obs_v2,
    legal_mask,
    summarize_turn_events_v2,
    zero_delta,
)
from ai_v2.team_pool import TeamPool


def _team_hp_ratio(team) -> float:
    cur = sum(max(0, m.hp) for m in team.members)
    mx = sum(max(1, m.maximum) for m in team.members)
    return cur / max(1, mx)


def _team_alive(team) -> int:
    return sum(1 for m in team.members if m.hp > 0)


class LadderBattleEnv:
    """支持全 178 宠动态阵容、严格战争迷雾、非对称特权 Critic 与可读战报导出的环境。"""

    def __init__(
        self,
        *,
        mode: str = 'meta_teams',
        team_pool: TeamPool | None = None,
        mirror: bool = False,
        max_turns: int = 100,
        shaping_coef: float = 0.03,
        stall_penalty: float = 0.015,
        boost_risk_coef: float = 0.008,
        jitter_pct: float = 0.0,
        shuffle_lead: bool = False,
        mutate_prob: float = 0.5,
        randomize_skills: bool = False,
        exact_cost: bool = True,
        record_log: bool = False,
        seed: int = 0,
    ):
        self.mode = mode
        self.team_pool = team_pool or TeamPool()
        self.mirror = mirror
        self.max_turns = max_turns
        self.shaping_coef = shaping_coef
        self.stall_penalty = stall_penalty
        self.boost_risk_coef = boost_risk_coef
        self.jitter_pct = jitter_pct
        self.shuffle_lead = shuffle_lead
        self.mutate_prob = mutate_prob
        self.randomize_skills = randomize_skills
        self.exact_cost = exact_cost
        self.record_log = record_log
        self.rng = random.Random(seed)
        self.game: ManualGame | None = None
        self.tracker = PublicBattleTracker()
        self.last_delta = (zero_delta(), zero_delta())
        self.done = False
        self.winner: int | None = None
        self.matchup_meta: dict = {}
        self.current_seed: int = seed
        self.recent_cmds: list[tuple[str, str]] = []
        self._battle_log: list[dict] = []
        self._repeat_status_cmd: list[tuple[int, str] | None] = [None, None]
        self._repeat_status_streak: list[int] = [0, 0]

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
        pub0 = extract_public_obs_v2(g, 0, self.last_delta[0], self.tracker)
        pub1 = extract_public_obs_v2(g, 1, self.last_delta[1], self.tracker)
        priv0 = extract_privileged_obs_v2(g, 0)
        priv1 = extract_privileged_obs_v2(g, 1)
        m0 = legal_mask(['wait'] if self.done else (self.legal_commands(0) or ['wait']))
        m1 = legal_mask(['wait'] if self.done else (self.legal_commands(1) or ['wait']))
        return (pub0, pub1), (priv0, priv1), (m0, m1)

    def reset(
        self,
        seed: int | None = None,
        *,
        mode: str | None = None,
        team0=None,
        team1=None,
        mirror: bool | None = None,
    ):
        if seed is not None:
            self.rng.seed(seed)
            self.current_seed = int(seed)
        else:
            self.current_seed = self.rng.randint(0, 2**31 - 1)
        use_mode = mode if mode is not None else self.mode
        use_mirror = self.mirror if mirror is None else mirror
        g_seed = self.rng.randint(0, 2**31 - 1)

        if team0 is not None and team1 is not None:
            t0 = self.team_pool.compile_team(team0, rng=self.rng) if isinstance(team0[0], dict) else list(team0)
            t1 = self.team_pool.compile_team(team1, rng=self.rng) if isinstance(team1[0], dict) else list(team1)
            self.matchup_meta = {
                'team0': {'mode': 'custom', 'names': [f.name for f in t0], 'cost': sum(self.team_pool.catalog.effective_cost(f.name) for f in t0)},
                'team1': {'mode': 'custom', 'names': [f.name for f in t1], 'cost': sum(self.team_pool.catalog.effective_cost(f.name) for f in t1)},
                'mirror': False,
            }
        else:
            t0, t1, self.matchup_meta = self.team_pool.sample_matchup(
                use_mode,
                rng=self.rng,
                mirror=use_mirror,
                jitter_pct=self.jitter_pct,
                shuffle_lead=self.shuffle_lead,
                mutate_prob=self.mutate_prob,
                randomize_skills=self.randomize_skills,
                exact_cost=self.exact_cost,
            )

        self.game = ManualGame([t0, t1], seed=g_seed, limit=self.max_turns + 5)
        self.tracker.reset(self.game.battle.teams[0].active, self.game.battle.teams[1].active)
        self.last_delta = (zero_delta(), zero_delta())
        self.done = False
        self.winner = None
        self.recent_cmds = []
        self._battle_log = []
        self._repeat_status_cmd = [None, None]
        self._repeat_status_streak = [0, 0]
        return self._obs_bundle()

    def _cmd_from_action(self, side: int, act) -> str:
        cmd = ACTIONS[act] if isinstance(act, int) else act
        legal = self.legal_commands(side)
        if not legal:
            return 'wait'
        if cmd not in legal:
            cmd = legal[0]
        return cmd

    def _describe_cmd(self, side: int, cmd: str) -> str:
        g = self.game
        t = g.battle.teams[side]
        if cmd.startswith('m') and len(cmd) == 2 and cmd[1].isdigit():
            idx = int(cmd[1])
            pet = g.spec[side][t.active]
            if idx < len(pet.skills):
                return f'{cmd}:{pet.skills[idx].name}'
        if cmd.startswith('s') and len(cmd) == 2 and cmd[1].isdigit():
            idx = int(cmd[1])
            if idx < len(g.spec[side]):
                return f'{cmd}:换{g.spec[side][idx].name}'
        return cmd

    def step(self, act0, act1):
        g = self.game
        cmd0 = self._cmd_from_action(0, act0)
        cmd1 = self._cmd_from_action(1, act1)
        self.recent_cmds.append((cmd0, cmd1))
        if len(self.recent_cmds) > 200:
            self.recent_cmds.pop(0)

        active_before = (g.battle.teams[0].active, g.battle.teams[1].active)
        alive_before = (_team_alive(g.battle.teams[0]), _team_alive(g.battle.teams[1]))
        hp_ratio_before = (_team_hp_ratio(g.battle.teams[0]), _team_hp_ratio(g.battle.teams[1]))
        front_hp_before = (g.battle.teams[0].front.hp, g.battle.teams[1].front.hp)
        front_max_hp = (g.battle.teams[0].front.maximum, g.battle.teams[1].front.maximum)
        sh_before = (g.battle.teams[0].front.shield, g.battle.teams[1].front.shield)
        ticks_before = (
            set(g.battle.teams[0].front.ticks.keys()),
            set(g.battle.teams[1].front.ticks.keys()),
        )
        off_stage_before = (
            max(g.battle.teams[0].front.stages.get('攻击', 0), g.battle.teams[0].front.stages.get('魔攻', 0)),
            max(g.battle.teams[1].front.stages.get('攻击', 0), g.battle.teams[1].front.stages.get('魔攻', 0)),
        )
        w_before = g.fields.weather.active
        e_before = g.fields.environment.active
        cmd_desc = (self._describe_cmd(0, cmd0), self._describe_cmd(1, cmd1)) if self.record_log else (cmd0, cmd1)
        names_before = (g.spec[0][active_before[0]].name, g.spec[1][active_before[1]].name)

        pending = self.pending_sides()
        phase = '补位' if pending else '行动'
        if not pending:
            for s, cmd in ((0, cmd0), (1, cmd1)):
                is_status_move = False
                if cmd.startswith('m') and len(cmd) == 2 and cmd[1].isdigit():
                    sk_idx = int(cmd[1])
                    pet = g.spec[s][active_before[s]]
                    if sk_idx < len(pet.skills) and pet.skills[sk_idx].power <= 0:
                        is_status_move = True
                if is_status_move:
                    key = (active_before[s], cmd)
                    if self._repeat_status_cmd[s] == key:
                        self._repeat_status_streak[s] += 1
                    else:
                        self._repeat_status_cmd[s] = key
                        self._repeat_status_streak[s] = 1
                else:
                    self._repeat_status_cmd[s] = None
                    self._repeat_status_streak[s] = 0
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

        active_after = (g.battle.teams[0].active, g.battle.teams[1].active)
        front_hp_after = (g.battle.teams[0].front.hp, g.battle.teams[1].front.hp)
        ticks_after = (
            set(g.battle.teams[0].front.ticks.keys()),
            set(g.battle.teams[1].front.ticks.keys()),
        )
        self.tracker.update_from_events(
            events,
            (cmd0, cmd1),
            active_before,
            active_after,
            front_hp_before=front_hp_before,
            front_hp_after=front_hp_after,
            ticks_before=ticks_before,
            ticks_after=ticks_after,
        )

        sh_after = (g.battle.teams[0].front.shield, g.battle.teams[1].front.shield)
        self.last_delta = summarize_turn_events_v2(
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

        if self.record_log:
            key_events = [
                e.get('event')
                for e in events
                if e.get('event') in ('准备阶段阵亡', '阵亡补位', '主动换宠', '驱逐结算', '逃跑', '对战结束')
            ]
            self._battle_log.append({
                'turn': g.turn,
                'phase': phase,
                'front_before': names_before,
                'cmds': cmd_desc,
                'hp_before': front_hp_before,
                'hp_after': front_hp_after,
                'weather': g.fields.weather.active,
                'env': g.fields.environment.active,
                'key_events': key_events,
            })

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
                    winner = -1
        self.winner = winner

        if self.done:
            if winner == 0:
                rew0, rew1 = 1.0, -1.0
            elif winner == 1:
                rew0, rew1 = -1.0, 1.0
            else:
                rew0, rew1 = 0.0, 0.0
        else:
            if self.shaping_coef <= 0.0:
                rew0, rew1 = 0.0, 0.0
            else:
                alive_after = (_team_alive(g.battle.teams[0]), _team_alive(g.battle.teams[1]))
                hp_ratio_after = (_team_hp_ratio(g.battle.teams[0]), _team_hp_ratio(g.battle.teams[1]))
                ticks_after = (
                    set(g.battle.teams[0].front.ticks.keys()),
                    set(g.battle.teams[1].front.ticks.keys()),
                )
                off_stage_after = (
                    max(g.battle.teams[0].front.stages.get('攻击', 0), g.battle.teams[0].front.stages.get('魔攻', 0)),
                    max(g.battle.teams[1].front.stages.get('攻击', 0), g.battle.teams[1].front.stages.get('魔攻', 0)),
                )
                rews = [0.0, 0.0]
                for s in (0, 1):
                    opp = 1 - s
                    d_kill = (alive_before[opp] - alive_after[opp]) - (alive_before[s] - alive_after[s])
                    # 仅对真实压低对手血线给正激励，己方单纯回血/叠盾得 0 分
                    opp_dmg = max(0.0, hp_ratio_before[opp] - hp_ratio_after[opp])
                    own_dmg = max(0.0, hp_ratio_before[s] - hp_ratio_after[s])
                    d_pressure = opp_dmg - 0.5 * own_dmg

                    stall_pen = 0.0
                    boost_pen = 0.0
                    disrupt_bonus = 0.0
                    if not pending:
                        if (
                            self._repeat_status_streak[s] >= 2
                            and hp_ratio_after[opp] >= hp_ratio_before[opp] - 1e-6
                            and front_hp_after[opp] >= front_hp_before[opp]
                            and not (ticks_after[opp] - ticks_before[opp])
                        ):
                            stall_pen = self.stall_penalty
                        if off_stage_after[opp] >= 3:
                            boost_pen = self.boost_risk_coef * (off_stage_after[opp] - 2)
                        if (
                            off_stage_before[opp] >= 3
                            and off_stage_after[opp] < 3
                            and active_after[opp] == active_before[opp]
                        ):
                            disrupt_bonus = 0.015

                    rews[s] = self.shaping_coef * (d_kill + 0.35 * d_pressure) - stall_pen - boost_pen + disrupt_bonus
                rew0, rew1 = rews[0], rews[1]

        info = {
            'turn': g.turn,
            'winner': winner,
            'alive': (_team_alive(g.battle.teams[0]), _team_alive(g.battle.teams[1])),
            'outcome': g.outcome,
            'seed': self.current_seed,
        }
        pub, priv, masks = self._obs_bundle()
        return pub, priv, masks, (rew0, rew1), self.done, info

    def export_battle_report(self) -> dict:
        """导出精简结构化战报，供大模型败局复盘诊断。"""
        g = self.game
        return {
            'seed': self.current_seed,
            'matchup': self.matchup_meta,
            'turns': g.turn if g is not None else 0,
            'winner': self.winner,
            'outcome': g.outcome if g is not None else None,
            'alive': (
                (_team_alive(g.battle.teams[0]), _team_alive(g.battle.teams[1]))
                if g is not None else (0, 0)
            ),
            'steps': list(self._battle_log),
        }

    def format_battle_report_md(self) -> str:
        """将精简战报格式化为 Markdown 表格。"""
        rep = self.export_battle_report()
        m0 = rep['matchup'].get('team0', {})
        m1 = rep['matchup'].get('team1', {})
        lines = [
            f"# 战报 (seed={rep['seed']}, turns={rep['turns']}, winner={rep['winner']}, outcome={rep['outcome']})",
            f"- Side 0 ({m0.get('cost', '?')}费): {', '.join(m0.get('names', []))}",
            f"- Side 1 ({m1.get('cost', '?')}费): {', '.join(m1.get('names', []))}",
            f"- 最终存活: {rep['alive'][0]} vs {rep['alive'][1]}",
            '',
            '| 回合 | 阶段 | 对位 | Side0 动作 | Side1 动作 | HP 变化 | 场地 | 事件 |',
            '|---:|---|---|---|---|---|---|---|',
        ]
        for row in rep['steps']:
            fb = f"{row['front_before'][0]} vs {row['front_before'][1]}"
            hp = f"{row['hp_before'][0]}->{row['hp_after'][0]} / {row['hp_before'][1]}->{row['hp_after'][1]}"
            fld = f"{row['weather'] or '-'}/{row['env'] or '-'}"
            evs = ', '.join(row['key_events']) or '-'
            lines.append(f"| {row['turn']} | {row['phase']} | {fb} | {row['cmds'][0]} | {row['cmds'][1]} | {hp} | {fld} | {evs} |")
        return '\n'.join(lines)


def _worker_loop(conn, worker_idx: int, env_kwargs: dict):
    d2_dir = str(Path(__file__).resolve().parent.parent)
    if d2_dir not in sys.path:
        sys.path.insert(0, d2_dir)
    from ai_v2.bots_v2 import HeuristicBotV2, RandomBotV2
    from ai_v2.env_v2 import LadderBattleEnv

    env = LadderBattleEnv(**env_kwargs)
    base_seed = int(env_kwargs.get('seed', 0))
    coach_bot = HeuristicBotV2(seed=base_seed + 7919)
    rand_bot = RandomBotV2(seed=base_seed + 104729)
    errors: list[dict] = []

    def _record_err(stage: str, exc: Exception) -> dict:
        report = {
            'worker_idx': worker_idx,
            'stage': stage,
            'seed': env.current_seed,
            'mode': env.mode,
            'team0': env.matchup_meta.get('team0', {}).get('names', []),
            'team1': env.matchup_meta.get('team1', {}).get('names', []),
            'recent_cmds': list(env.recent_cmds[-20:]),
            'error': f'{type(exc).__name__}: {exc}',
            'traceback': traceback.format_exc(),
        }
        errors.append(report)
        if len(errors) > 50:
            errors.pop(0)
        return report

    while True:
        cmd, data = conn.recv()
        if cmd == 'reset':
            try:
                if isinstance(data, dict):
                    conn.send(env.reset(data.get('seed'), mode=data.get('mode'), mirror=data.get('mirror')))
                else:
                    conn.send(env.reset(data))
            except Exception as exc:
                _record_err('reset', exc)
                conn.send(env.reset(env.rng.randint(0, 2**31 - 1)))
        elif cmd == 'step':
            a0, a1 = data
            try:
                if a1 == -1:
                    a1 = coach_bot.select_action(env.game, 1, env.legal_commands(1))
                elif a1 == -2:
                    a1 = rand_bot.select_action(env.game, 1, env.legal_commands(1))
                pub, priv, masks, rews, done, info = env.step(a0, a1)
                ep_info = dict(info) if done else None
                if done:
                    pub, priv, masks = env.reset()
                conn.send((pub, priv, masks, rews, done, ep_info))
            except Exception as exc:
                report = _record_err('step', exc)
                pub, priv, masks = env.reset(env.rng.randint(0, 2**31 - 1))
                conn.send((pub, priv, masks, (0.0, 0.0), True, {'error': report['error'], 'seed': report['seed']}))
        elif cmd == 'set_shaping':
            env.shaping_coef = float(data)
            conn.send(True)
        elif cmd == 'set_mode':
            env.mode = str(data)
            conn.send(True)
        elif cmd == 'get_errors':
            out = list(errors)
            errors.clear()
            conn.send(out)
        elif cmd == 'close':
            conn.close()
            break


class SubprocLadderVecEnv:
    """带单局异常捕获与安全重启的多进程并行通用天梯环境（spawn 模式）。"""

    def __init__(self, num_envs: int, *, base_seed: int = 0, **env_kwargs):
        self.num_envs = num_envs
        ctx = mp.get_context('spawn')
        self._conns = []
        self._procs = []
        for idx in range(num_envs):
            parent_conn, child_conn = ctx.Pipe()
            kw = dict(env_kwargs, seed=base_seed + idx * 1009)
            p = ctx.Process(target=_worker_loop, args=(child_conn, idx, kw), daemon=True)
            p.start()
            child_conn.close()
            self._conns.append(parent_conn)
            self._procs.append(p)

    def reset_all(self):
        for c in self._conns:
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

    def set_mode(self, mode: str):
        for c in self._conns:
            c.send(('set_mode', mode))
        for c in self._conns:
            c.recv()

    def get_error_reports(self) -> list[dict]:
        reports = []
        for c in self._conns:
            c.send(('get_errors', None))
            reports.extend(c.recv())
        return reports

    def close(self):
        for c in self._conns:
            try:
                c.send(('close', None))
            except Exception:
                pass
        for p in self._procs:
            p.join(timeout=2)
