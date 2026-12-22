"""Batch 85 回归单测：replay.py statuses() 多异常结算边界守卫与评估异常隔离。"""
import json
import math
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from random import Random
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))

from audit import Fields, Subject, status_event
from mechanics import Action
from replay import review_round
from ai_v2 import UniversalBattleAC
from ai_v2.obs_v2 import action_to_idx
from ai_v2.train_ppo_v2 import evaluate_vs_bot_v2


class _ClearLaterStatusEngine:
    """最小 stub：在 recover(False) 时模拟回调清掉后续异常。"""

    def __init__(self, target_subject: Subject, clear_key: str):
        self.target_subject = target_subject
        self.clear_key = clear_key
        self.selection = [None, None]
        self.rules = {'wake': []}
        self.battle = None
        self.board = SimpleNamespace(sides=(SimpleNamespace(name=''), SimpleNamespace(name='')))
        self._acting_side = None
        self.pending_exits = False
        self.turn = 1
        self.selected = [0, 0]
        self.recover_calls = 0

    def info(self, i):
        return (None, {'local': {}})

    def tick_slot(self, i, slot, emit):
        pass

    def silent_follow(self, i, slot, emit):
        pass

    def expire_before_effects(self, first, redirected, emit):
        pass

    def started(self, i, slot, mask, emit):
        pass

    def finished(self, i, slot, emit):
        pass

    def notify_cannot_act(self, i):
        pass

    def cancel_selection(self, i):
        pass

    def action_hook(self, side, name, emit):
        pass

    def end_fields(self):
        return Fields()

    def recover(self, enemy):
        self.recover_calls += 1
        # 模拟前序异常触发的回调清除了后续异常 '寄生'
        self.target_subject.ticks.pop(self.clear_key, None)


class _KillInNotifyEngine(_ClearLaterStatusEngine):
    """最小 stub：在 notify_cannot_act 中使目标阵亡以测试 sequence 为空进入 L263。"""

    def __init__(self, target_side_holder):
        super().__init__(None, '')
        self.target_side_holder = target_side_holder

    def notify_cannot_act(self, i):
        self.target_side_holder[1 - i].hp = 0

    def recover(self, enemy):
        pass


class _FlakyMockBot:
    """第 1 次选招抛 ValueError('无有效异常结算')，后续正常出招。"""

    def __init__(self, seed: int = 0):
        self.rng = Random(seed)
        self.calls = 0

    def select_action(self, game, side: int, legal_cmds: list[str]) -> int:
        self.calls += 1
        if self.calls == 1:
            raise ValueError('无有效异常结算')
        return action_to_idx(legal_cmds[0])


class Batch85StatusesBoundaryTests(unittest.TestCase):
    def test_statuses_skips_cleared_later_status(self):
        # 烧伤 与 寄生 属于不同异常组，模拟烧伤后回调清除寄生
        p0 = Subject(500, 500, ('普通',))
        p1 = Subject(500, 500, ('普通',))
        p1.ticks['烧伤'] = 0
        p1.ticks['寄生'] = 0

        # 用真实 p1 在 review_round 内部 deepcopy 前的引用无法被 stub 改写，
        # 因此通过一个只改 ps[1] 的特殊 engine 验证：在 recover 回调中通过 __init__ 绑定的列表找到对象
        class _DynClearEngine(_ClearLaterStatusEngine):
            def __init__(self):
                super().__init__(None, '寄生')
                self.ps_ref = None

            def started(self, i, slot, mask, emit):
                pass

            def recover(self, enemy):
                self.recover_calls += 1
                if self.ps_ref is not None:
                    self.ps_ref[1].ticks.pop('寄生', None)

        eng = _DynClearEngine()
        # 通过 on_order 捕获 review_round 内部的 ps 引用
        def _capture_ps(first, ps):
            eng.ps_ref = ps

        ps, _, log = review_round(
            [p0, p1],
            [Action(8, 100), Action(8, 50)],
            Fields(),
            party=SimpleNamespace(
                teams=[SimpleNamespace(members=[p0], active=0), SimpleNamespace(members=[p1], active=0)],
                marks=[],
                suppressed=None,
            ),
            engine=eng,
            on_order=_capture_ps,
        )
        settled_statuses = [e['status'] for e in log if e.get('event') == '异常结算']
        self.assertIn('烧伤', settled_statuses)
        self.assertNotIn('寄生', settled_statuses)
        self.assertNotIn('寄生', ps[1].ticks)
        self.assertGreaterEqual(eng.recover_calls, 1)

    def test_statuses_stops_when_prior_status_kills(self):
        # p1 仅 1 HP，同时携带 烧伤 与 寄生：烧伤结算直接致死后，应立刻停止并跳过 寄生
        p0 = Subject(500, 500, ('普通',))
        p1 = Subject(500, 1, ('普通',))
        p1.ticks['烧伤'] = 0
        p1.ticks['寄生'] = 0

        ps, _, log = review_round(
            [p0, p1],
            [Action(8, 100), Action(8, 50)],
            Fields(),
            simulation_rng=Random(1),
        )
        self.assertEqual(ps[1].hp, 0)
        settled = [e['status'] for e in log if e.get('event') == '异常结算']
        self.assertEqual(settled, ['烧伤'])
        self.assertEqual(log[-1]['reason'], '异常致死')

    def test_statuses_stops_if_dead_before_loop_and_audit_contract_kept(self):
        # 1) 直接非法调用 audit.status_event 仍须抛出 ValueError('无有效异常结算')
        dead = Subject(500, 0, ('普通',))
        dead.ticks['烧伤'] = 0
        foe = Subject(500, 500, ('普通',))
        with self.assertRaises(ValueError) as ctx:
            status_event(dead, foe, '烧伤')
        self.assertIn('无有效异常结算', str(ctx.exception))

        # 2) 若行动前某侧已被取消且回调令对手阵亡，L263 不应误进 statuses() 抛异常
        p0 = Subject(500, 500, ('普通',))
        p0.ticks['冰冻'] = 1
        p1 = Subject(500, 500, ('普通',))
        p1.ticks['烧伤'] = 0
        eng = _KillInNotifyEngine(None)

        def _capture(first, ps):
            eng.target_side_holder = ps

        ps, _, log = review_round(
            [p0, p1],
            [Action(8, 100), Action(8, 50)],
            Fields(),
            passive=('换宠', None),
            party=SimpleNamespace(
                teams=[SimpleNamespace(members=[p0], active=0), SimpleNamespace(members=[p1], active=0)],
                marks=[],
                suppressed=None,
            ),
            engine=eng,
            on_order=_capture,
            simulation_rng=Random(1),
        )
        self.assertEqual(ps[1].hp, 0)
        self.assertEqual(log[-1]['reason'], '对方阵亡')
        self.assertFalse(any(e.get('event') == '异常结算' for e in log))

    def test_evaluate_vs_bot_v2_isolates_runtime_error(self):
        tmp_dir = Path(tempfile.mkdtemp(prefix='roco_b85_eval_'))
        try:
            err_log = tmp_dir / 'ep_errs.log'
            model = UniversalBattleAC(hidden_dim=64)
            w, d, t = evaluate_vs_bot_v2(
                model,
                _FlakyMockBot,
                games=3,
                mode='meta_teams',
                max_turns=25,
                device='cpu',
                seed=77,
                tag='b85_test',
                err_log_path=err_log,
            )
            self.assertTrue(model.training)
            self.assertTrue(math.isfinite(w) and math.isfinite(d) and math.isfinite(t))
            self.assertTrue(err_log.is_file())
            lines = [json.loads(l) for l in err_log.read_text(encoding='utf-8').splitlines() if l.strip()]
            self.assertEqual(len(lines), 1)
            self.assertEqual(lines[0]['stage'], 'eval')
            self.assertIn('无有效异常结算', lines[0]['error'])
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
