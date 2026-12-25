"""V3.1 明牌 6v6 强化学习环境：PBRS 势函数奖励 + 行为诊断统计 + 多进程采样。"""
import multiprocessing as mp
from pathlib import Path
import random
import sys
import traceback

from ai_v2.team_pool import TeamPool
from ai_v3.obs_v3 import (
    ACTION_DIM,
    ACTIONS,
    EventTrackerV3,
    extract_privileged_obs_v2,
    extract_public_obs_v3,
    legal_mask,
    read_realtime_mechanisms,
)
from ai_v3.skill_meta_v3 import is_clear_boost_skill, is_guard_skill, is_offense_skill
from arena import ManualGame
import turn_core


def _team_hp_ratio(team) -> float:
    cur = sum(max(0, m.hp) for m in team.members)
    mx = sum(max(1, m.maximum) for m in team.members)
    return cur / max(1, mx)


def _team_alive(team) -> int:
    return sum(1 for m in team.members if m.hp > 0)


def compute_team_resource_value(game, side: int) -> float:
    """队伍资源价值 R(team) ∈ [0, 1]:
    0.45 * 存活费用占比 + 0.35 * 费用加权精力占比 + 0.20 * 关键功能覆盖（存活且有 PP 的防控/清强/输出）。
    """
    team = game.battle.teams[side]
    specs = game.spec[side]
    orig_cost = sum((int(getattr(p, 'cost', 0) or 0) or 1) for p in specs) or 1
    alive_cost = 0
    weighted_hp = 0.0
    has_guard = False
    has_clear = False
    has_offense = False

    for idx, m in enumerate(team.members):
        if m.hp <= 0:
            continue
        p = specs[idx]
        c = int(getattr(p, 'cost', 0) or 0) or 1
        alive_cost += c
        hp_r = max(0.0, min(1.0, m.hp / max(1, m.maximum)))
        weighted_hp += c * hp_r
        pps = game.pp[side][idx]
        for sk_idx, sk in enumerate(p.skills[:4]):
            cur_pp = pps[sk_idx] if sk_idx < len(pps) else 0
            if cur_pp <= 0:
                continue
            sid = int(getattr(sk, 'sid', 0) or 0)
            if is_guard_skill(sid):
                has_guard = True
            if is_clear_boost_skill(sid):
                has_clear = True
            if is_offense_skill(sid, sk):
                has_offense = True

    alive_cost_ratio = min(1.0, alive_cost / orig_cost)
    cost_weighted_hp_ratio = min(1.0, weighted_hp / orig_cost)
    func_cov = (float(has_guard) + float(has_clear) + float(has_offense)) / 3.0
    return 0.45 * alive_cost_ratio + 0.35 * cost_weighted_hp_ratio + 0.20 * func_cov


def compute_potential(game, side: int, *, scale: float = 0.10, done: bool = False) -> float:
    """PBRS 势函数 Phi(s) = scale * (R_own - R_opp)；真实终局恒为 0.0。"""
    if done:
        return 0.0
    r_own = compute_team_resource_value(game, side)
    r_opp = compute_team_resource_value(game, 1 - side)
    return scale * (r_own - r_opp)


def _guard_snapshot(g, side, cmd):
    """Only instrument possible legacy no-ops. Never sent to the policy or reward."""
    if not cmd.startswith('m'):
        return None
    team = g.battle.teams[side]
    skill = g.spec[side][team.active].skills[int(cmd[1:])]
    if int(skill.power or 0) > 0 or not is_guard_skill(skill.sid):
        return None
    if not read_realtime_mechanisms(g, side, team.active)['is_immune_now']:
        return None
    return (skill.sid, _guard_state(g, side, team.active))


def _guard_state(g, side, slot):
    team = g.battle.teams[side]
    m = g.memory[side][slot]
    loc = m.get('local', {})
    progress = tuple(m.get(k, 0) for k in (
        'songs', 'melody', 'mana', 'resonance', 'douqi', 'baiduo', 'plucked_count'))
    # Signed stats permit detection of cleansing negative stages too.
    resources = tuple(x for p in team.members for x in (p.hp, p.shield)) + tuple(
        x for pp in g.pp[side] for x in pp) + tuple(team.members[slot].stages.get(k, 0)
        for k in ('攻击', '防御', '魔攻', '魔防', '速度', '命中', '闪避'))
    return (progress, resources, frozenset(team.members[slot].ticks),
            (g.fields.weather.active, g.fields.environment.active), loc.get('immune', -1))


def _guard_result(g, side, slot, snapshot, events):
    sid, (progress, resources, ticks, board, expiry) = snapshot
    if not any(e.get('side') == side and e['event'] in ('效果', '改向效果')
               and not e.get('detail', {}).get('follow')
               and e.get('detail', {}).get('id') == sid for e in events):
        return 'unexecuted'
    after, res, now, fields, until = _guard_state(g, side, slot)
    if any(b > a for a, b in zip(progress, after)):
        return 'progress'
    if any(b > a for a, b in zip(resources, res)) or ticks - now or fields != board:
        return 'other_change'
    if until > expiry:
        return 'extension'
    return 'no_visible_gain'


class LadderBattleEnvV3:
    """V3.1 通用明牌 6v6 对战环境（PBRS 势函数塑形 + 专项行为诊断）。"""

    def __init__(
        self,
        *,
        mode: str = 'meta_teams',
        team_pool: TeamPool | None = None,
        mirror: bool = False,
        max_turns: int = 100,
        use_pbrs: bool = True,
        pbrs_gamma: float = 0.995,
        pbrs_scale: float = 0.10,
        jitter_pct: float = 0.0,
        shuffle_lead: bool = False,
        mutate_prob: float = 0.5,
        randomize_skills: bool = False,
        exact_cost: bool = True,
        record_log: bool = False,
        obs_version: str = "legacy",
        opp_obs_version: str | None = None,
        extra_p0_obs_version: str | None = None,
        seed: int = 0,
    ):
        self.mode = mode
        self.team_pool = team_pool or TeamPool()
        self.mirror = mirror
        self.max_turns = max_turns
        self.use_pbrs = use_pbrs
        self.pbrs_gamma = pbrs_gamma
        self.pbrs_scale = pbrs_scale
        self.jitter_pct = jitter_pct
        self.shuffle_lead = shuffle_lead
        self.mutate_prob = mutate_prob
        self.randomize_skills = randomize_skills
        self.exact_cost = exact_cost
        self.record_log = record_log
        if obs_version not in ('legacy', 'b95', 'b99'):
            raise ValueError(f'未知观测版本: {obs_version}')
        self.obs_version = obs_version
        if opp_obs_version is None:
            self.opp_obs_version = obs_version
        elif opp_obs_version in ('legacy', 'b95', 'b99', 'skip'):
            self.opp_obs_version = opp_obs_version
        else:
            raise ValueError(f'未知对手观测版本: {opp_obs_version}')
        if extra_p0_obs_version is not None and extra_p0_obs_version not in ('legacy', 'b95', 'b99'):
            raise ValueError(f'未知额外 p0 参考观测版本: {extra_p0_obs_version}')
        self.extra_p0_obs_version = extra_p0_obs_version
        self.last_pub0_ref: dict | None = None
        self.rng = random.Random(seed)
        self.game: ManualGame | None = None
        self.tracker = EventTrackerV3()
        self.done = False
        self.winner: int | None = None
        self.matchup_meta: dict = {}
        self.current_seed: int = seed
        self.recent_cmds: list[tuple[str, str]] = []
        self._battle_log: list[dict] = []
        self._phi_prev: tuple[float, float] = (0.0, 0.0)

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
        pub0 = extract_public_obs_v3(g, 0, self.tracker, version=self.obs_version)
        if self.opp_obs_version == 'skip':
            pub1 = None
        else:
            pub1 = extract_public_obs_v3(g, 1, self.tracker, version=self.opp_obs_version)
        if self.extra_p0_obs_version is not None:
            if self.extra_p0_obs_version == self.obs_version:
                self.last_pub0_ref = pub0
            else:
                self.last_pub0_ref = extract_public_obs_v3(g, 0, self.tracker, version=self.extra_p0_obs_version)
        else:
            self.last_pub0_ref = None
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
        self.tracker.reset(self.game)
        self.done = False
        self.winner = None
        self.recent_cmds = []
        self._battle_log = []
        self._phi_prev = (
            compute_potential(self.game, 0, scale=self.pbrs_scale, done=False),
            compute_potential(self.game, 1, scale=self.pbrs_scale, done=False),
        )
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
        legal0 = self.legal_commands(0)
        legal1 = self.legal_commands(1)
        cmd0 = self._cmd_from_action(0, act0)
        cmd1 = self._cmd_from_action(1, act1)
        self.recent_cmds.append((cmd0, cmd1))
        if len(self.recent_cmds) > 200:
            self.recent_cmds.pop(0)

        pending = self.pending_sides()
        phase = '补位' if pending else '行动'

        active_before = (g.battle.teams[0].active, g.battle.teams[1].active)
        slot_hp_before = (
            [m.hp for m in g.battle.teams[0].members],
            [m.hp for m in g.battle.teams[1].members],
        )
        slot_max_hp = (
            [m.maximum for m in g.battle.teams[0].members],
            [m.maximum for m in g.battle.teams[1].members],
        )
        sh_before = (g.battle.teams[0].front.shield, g.battle.teams[1].front.shield)
        ticks_before = (
            set(g.battle.teams[0].front.ticks.keys()),
            set(g.battle.teams[1].front.ticks.keys()),
        )
        own_stages_before = (
            dict(g.battle.teams[0].front.stages),
            dict(g.battle.teams[1].front.stages),
        )
        own_skills_before = (
            list(g.spec[0][active_before[0]].skills),
            list(g.spec[1][active_before[1]].skills),
        )
        guards = (None, None) if pending else (
            _guard_snapshot(g, 0, cmd0), _guard_snapshot(g, 1, cmd1))
        w_before = g.fields.weather.active
        e_before = g.fields.environment.active
        names_before = (g.spec[0][active_before[0]].name, g.spec[1][active_before[1]].name)
        cmd_desc = (self._describe_cmd(0, cmd0), self._describe_cmd(1, cmd1)) if self.record_log else (cmd0, cmd1)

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

        self.tracker.update_from_events(
            g,
            events,
            (cmd0, cmd1),
            active_before,
            slot_hp_before,
            slot_max_hp,
            sh_before,
            ticks_before,
            is_replacement=bool(pending),
            weather_changed=(g.fields.weather.active != w_before),
            env_changed=(g.fields.environment.active != e_before),
            own_stages_before=own_stages_before,
            own_skills_before=own_skills_before,
        )

        # 行为诊断（专供固定种子考场汇报，不参与奖励塑形）
        has_sk0 = any(c.startswith('m') for c in legal0)
        has_sw0 = any(c.startswith('s') for c in legal0)
        free_switch_opp = (not pending) and has_sk0 and has_sw0
        active_switch = free_switch_opp and cmd0.startswith('s')
        guard_labels = ['', '']
        for side, snapshot in enumerate(guards):
            if snapshot is None:
                continue
            opp = 1 - side
            target = g.battle.teams[opp]
            if (target.members[active_before[opp]].hp >= slot_hp_before[opp][active_before[opp]]
                    and sum(max(0, v) for v in target.front.stages.values()) >=
                    sum(max(0, v) for v in own_stages_before[opp].values())):
                guard_labels[side] = _guard_result(g, side, active_before[side], snapshot, events)
        repeat_noop_guard = bool(guard_labels[0])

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
                'hp_before': (slot_hp_before[0][active_before[0]], slot_hp_before[1][active_before[1]]),
                'hp_after': (g.battle.teams[0].front.hp, g.battle.teams[1].front.hp),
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
            r_term = (1.0, -1.0) if winner == 0 else ((-1.0, 1.0) if winner == 1 else (0.0, 0.0))
        else:
            r_term = (0.0, 0.0)

        if self.use_pbrs:
            phi_next = (
                compute_potential(g, 0, scale=self.pbrs_scale, done=self.done),
                compute_potential(g, 1, scale=self.pbrs_scale, done=self.done),
            )
            gamma_step = 1.0 if pending else self.pbrs_gamma
            rew0 = r_term[0] + gamma_step * phi_next[0] - self._phi_prev[0]
            rew1 = r_term[1] + gamma_step * phi_next[1] - self._phi_prev[1]
            self._phi_prev = phi_next
        else:
            rew0, rew1 = r_term

        info = {
            'turn': g.turn,
            'winner': winner,
            'alive': (_team_alive(g.battle.teams[0]), _team_alive(g.battle.teams[1])),
            'outcome': g.outcome,
            'seed': self.current_seed,
            'phase': phase,
            'free_switch_opportunity': free_switch_opp,
            'active_switch': active_switch,
            'repeat_noop_guard': repeat_noop_guard,
            'guard_diagnostics': tuple(guard_labels),
            'opp_public_act': -1 if pending else int(self.tracker.last_opp_public_action[0]),
        }
        pub, priv, masks = self._obs_bundle()
        if self.extra_p0_obs_version is not None:
            info['pub0_ref'] = self.last_pub0_ref
        return pub, priv, masks, (rew0, rew1), self.done, info

    def export_battle_report(self) -> dict:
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
        rep = self.export_battle_report()
        m0 = rep['matchup'].get('team0', {})
        m1 = rep['matchup'].get('team1', {})
        lines = [
            f"# V3 战报 (seed={rep['seed']}, turns={rep['turns']}, winner={rep['winner']}, outcome={rep['outcome']})",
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
        return '\n'.join(lines) + '\n'


def _worker_loop_v3(conn, cfg: dict):
    d2_dir = str(Path(__file__).resolve().parent.parent)
    if d2_dir not in sys.path:
        sys.path.insert(0, d2_dir)
    from ai_v2.bots_v2 import HeuristicBotV2
    from ai_v3.bots_v3 import RotationBotV3, SwitchPressBot

    env = LadderBattleEnvV3(
        mode=cfg['mode'],
        max_turns=cfg['max_turns'],
        use_pbrs=cfg['use_pbrs'],
        pbrs_gamma=cfg['pbrs_gamma'],
        pbrs_scale=cfg['pbrs_scale'],
        jitter_pct=cfg['jitter_pct'],
        shuffle_lead=cfg['shuffle_lead'],
        exact_cost=cfg['exact_cost'],
        obs_version=cfg.get('obs_version', 'legacy'),
        opp_obs_version=cfg.get('opp_obs_version', None),
        extra_p0_obs_version=cfg.get('extra_p0_obs_version', None),
        seed=cfg['seed'],
    )
    coach = HeuristicBotV2(seed=cfg['seed'] + 1009)
    tactical = SwitchPressBot(seed=cfg['seed'] + 2027)
    rotation = RotationBotV3(seed=cfg['seed'] + 3037)
    err_reports: list[dict] = []

    while True:
        cmd, payload = conn.recv()
        if cmd == 'close':
            conn.close()
            break
        elif cmd == 'reset':
            conn.send(env.reset(seed=payload))
        elif cmd == 'set_mode':
            env.mode = str(payload)
            conn.send(True)
        elif cmd == 'set_opp_obs_version':
            new_ver = env.obs_version if payload is None else str(payload)
            if new_ver not in ('legacy', 'b95', 'b99', 'skip'):
                raise ValueError(f'未知对手观测版本: {new_ver}')
            env.opp_obs_version = new_ver
            if new_ver == 'skip' or env.game is None:
                conn.send(None)
            else:
                conn.send(extract_public_obs_v3(env.game, 1, env.tracker, version=new_ver))
        elif cmd == 'get_pub0_ref':
            conn.send(env.last_pub0_ref)
        elif cmd == 'get_errors':
            conn.send(list(err_reports))
            err_reports.clear()
        elif cmd == 'step':
            a0, a1 = payload
            try:
                if a1 == -1:
                    a1 = coach.select_action(env.game, 1, env.legal_commands(1))
                elif a1 == -2:
                    a1 = tactical.select_action(env.game, 1, env.legal_commands(1))
                elif a1 == -3:
                    a1 = rotation.select_action(env.game, 1, env.legal_commands(1))
                pub, priv, masks, rews, done, info = env.step(a0, a1)
                if done:
                    ep_info = dict(info)
                    pub, priv, masks = env.reset()
                    if env.extra_p0_obs_version is not None:
                        ep_info['pub0_ref'] = env.last_pub0_ref
                    conn.send((pub, priv, masks, rews, True, ep_info))
                else:
                    conn.send((pub, priv, masks, rews, False, info))
            except Exception as exc:
                report = {
                    'seed': env.current_seed,
                    'mode': env.mode,
                    'team0': env.matchup_meta.get('team0', {}).get('names', []),
                    'team1': env.matchup_meta.get('team1', {}).get('names', []),
                    'recent_cmds': list(env.recent_cmds[-20:]),
                    'error': f'{type(exc).__name__}: {exc}',
                    'traceback': traceback.format_exc(),
                }
                err_reports.append(report)
                pub, priv, masks = env.reset()
                ep_info = {'error': report['error'], 'seed': report['seed']}
                if env.extra_p0_obs_version is not None:
                    ep_info['pub0_ref'] = env.last_pub0_ref
                conn.send((pub, priv, masks, (0.0, 0.0), True, ep_info))


class SubprocLadderVecEnvV3:
    """带异常隔离的 V3.1 多进程并行采样池。"""

    def __init__(
        self,
        num_envs: int,
        *,
        base_seed: int = 0,
        mode: str = 'meta_teams',
        max_turns: int = 100,
        use_pbrs: bool = True,
        pbrs_gamma: float = 0.995,
        pbrs_scale: float = 0.10,
        jitter_pct: float = 0.0,
        shuffle_lead: bool = False,
        exact_cost: bool = True,
        obs_version: str = 'legacy',
        opp_obs_version: str | None = None,
        extra_p0_obs_version: str | None = None,
    ):
        if obs_version not in ('legacy', 'b95', 'b99'):
            raise ValueError(f'未知观测版本: {obs_version}')
        if opp_obs_version is not None and opp_obs_version not in ('legacy', 'b95', 'b99', 'skip'):
            raise ValueError(f'未知对手观测版本: {opp_obs_version}')
        if extra_p0_obs_version is not None and extra_p0_obs_version not in ('legacy', 'b95', 'b99'):
            raise ValueError(f'未知额外 p0 参考观测版本: {extra_p0_obs_version}')
        self.num_envs = num_envs
        self.obs_version = obs_version
        self.opp_obs_version = obs_version if opp_obs_version is None else opp_obs_version
        self.extra_p0_obs_version = extra_p0_obs_version
        ctx = mp.get_context('spawn')
        self._conns = []
        self._procs = []
        for i in range(num_envs):
            parent_conn, child_conn = ctx.Pipe()
            cfg = {
                'mode': mode,
                'max_turns': max_turns,
                'use_pbrs': use_pbrs,
                'pbrs_gamma': pbrs_gamma,
                'pbrs_scale': pbrs_scale,
                'jitter_pct': jitter_pct,
                'shuffle_lead': shuffle_lead,
                'exact_cost': exact_cost,
                'obs_version': obs_version,
                'opp_obs_version': self.opp_obs_version,
                'extra_p0_obs_version': extra_p0_obs_version,
                'seed': base_seed + i * 9973,
            }
            p = ctx.Process(target=_worker_loop_v3, args=(child_conn, cfg), daemon=True)
            p.start()
            child_conn.close()
            self._conns.append(parent_conn)
            self._procs.append(p)

    def reset_all(self):
        for c in self._conns:
            c.send(('reset', None))
        return [c.recv() for c in self._conns]

    def set_mode(self, mode: str) -> None:
        for c in self._conns:
            c.send(('set_mode', mode))
        for c in self._conns:
            c.recv()

    def set_opp_obs_version(self, opp_obs_version: str | None, env_idx: int | list[int] | tuple[int, ...] | None = None) -> list[dict | None]:
        """动态切换全局或指定 env 的对手观测版本，并返回刷新后的当前 pub1 列表。"""
        if opp_obs_version is not None and opp_obs_version not in ('legacy', 'b95', 'b99', 'skip'):
            raise ValueError(f'未知对手观测版本: {opp_obs_version}')
        if env_idx is None:
            targets = list(range(self.num_envs))
            self.opp_obs_version = self.obs_version if opp_obs_version is None else opp_obs_version
        elif isinstance(env_idx, int):
            targets = [env_idx]
        else:
            targets = [int(i) for i in env_idx]
        for i in targets:
            self._conns[i].send(('set_opp_obs_version', opp_obs_version))
        return [self._conns[i].recv() for i in targets]

    def get_pub0_refs(self) -> list[dict | None]:
        for c in self._conns:
            c.send(('get_pub0_ref', None))
        return [c.recv() for c in self._conns]

    def step_all(self, acts0: list[int], acts1: list[int]):
        for c, a0, a1 in zip(self._conns, acts0, acts1):
            c.send(('step', (int(a0), int(a1))))
        return [c.recv() for c in self._conns]

    def get_error_reports(self) -> list[dict]:
        out: list[dict] = []
        for c in self._conns:
            c.send(('get_errors', None))
        for c in self._conns:
            out.extend(c.recv())
        return out

    def close(self) -> None:
        for c in self._conns:
            try:
                c.send(('close', None))
                c.close()
            except Exception:
                pass
        for p in self._procs:
            p.join(timeout=3)
            if p.is_alive():
                p.terminate()
