"""Batch 47 三费双视角。小局面与帧级审计，不依赖本地录像。"""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import field_core
import replay_diff_audit as audit
from pets.common_skills import skill_90011
from pets.shelly import ShellyPlugin
from pets.suijing_binglongwang import SuijingBinglongwangPlugin
import ladder
from rules28 import ground, project
from effects import Board
from replay_state import alias


def duel():
    feier = ladder.load('龙之飞儿', skills=tuple(map(alias, (101, 1584, 1445, 1585))))
    ice = ladder.load('碎镜冰龙王', skills=tuple(map(alias, (4001, 4000, 3999, 3997))))
    g = ladder.LadderGame([[feier], [ice]], seed=1)
    g.board = Board().cast(ground('冰雹', 4))
    g.fields = project(g.board)
    g.pp[1][0] = [7, 12, 10, 5]
    g.memory[1][0]['shuangqi'] = 0
    g.battle.teams[1].front.shield = 0
    return g


class Battle47(unittest.TestCase):
    def test_original_skill_slots(self):
        g = duel()
        self.assertEqual([s.name for s in g.spec[0][0].skills],
                         ['守护之力', '真龙水晶', '混乱龙息', '御龙斩击'])

    def test_reflect_before_first_slot_recovery(self):
        g = duel()
        amounts = []
        heal = ladder.Cast.heal

        def record(c, value):
            if c.i == 1:
                amounts.append(value)
            return heal(c, value)

        with patch.object(ladder.Cast, 'heal', record):
            g.step('m2', 'm0')
        target = g.battle.teams[1].front
        self.assertEqual(target.stages, {'攻击': 1, '魔防': -1})
        self.assertNotIn('混乱', target.ticks)
        self.assertEqual(g.pp[1][0], [5, 12, 10, 5])
        self.assertEqual(g.pp[0][0], [25, 6, 2, 15])
        self.assertEqual(g.memory[1][0]['shuangqi'], 1)
        self.assertEqual(amounts, [10])

    def test_late_breath_has_no_bounce(self):
        c = NS(i=1, j=0, v=Mock(), first=False, l={})
        skill_90011(c)
        c.v.change.assert_called_once_with('攻击', 1)
        self.assertNotIn('bounce', c.l)

    def test_ice_passive_weather_and_nonfirst_slot(self):
        g = duel()
        p = SuijingBinglongwangPlugin()
        c = NS(g=g, follow=False, k=1, p=g.spec[1][0], u=g.battle.teams[1].front,
               s=NS(power=100), m={'shuangqi': 3}, l={}, heal=Mock(), restore=Mock())
        p.on_cast_before_script(c, True)
        p.on_post_follow_clear(c)
        c.heal.assert_called_once_with(30)
        c.restore.assert_not_called()
        g.board = Board()
        g.fields = project(g.board)
        p.on_cast_before_script(c, True)
        p.on_post_follow_clear(c)
        self.assertEqual(c.m['shuangqi'], 5)
        c.heal.assert_called_with(50)

    def test_ice_excludes_follow_and_missing_skill(self):
        g = duel()
        p = SuijingBinglongwangPlugin()
        c = NS(g=g, follow=True, k=0, p=g.spec[1][0], u=g.battle.teams[1].front,
               s=NS(power=90), m={'shuangqi': 4}, l={}, heal=Mock(), restore=Mock())
        p.on_post_follow_clear(c)
        c.follow = False
        c.p = NS(skills=[])
        p.on_post_follow_clear(c)
        c.heal.assert_not_called()
        c.restore.assert_not_called()

    def test_cap_foe_only_and_ends_on_exit(self):
        g = duel()
        p = SuijingBinglongwangPlugin()
        foe, own = (t.front for t in g.battle.teams)
        foe.stages.update(魔攻=4, 速度=-4)
        own.stages.update(魔攻=3)
        p._apply_foe_stage_cap(g, 1, {'bingshuang_yingpo': g.turn + 1})
        self.assertEqual(foe.stages, {'魔攻': 2, '速度': -2})
        self.assertEqual(own.stages['魔攻'], 3)
        p.on_exit(g, 1, 0, *g.info(1))
        foe.change('魔攻', 1)
        self.assertEqual(foe.stages['魔攻'], 3)

    def test_dragon_field_filters_non_dragon_pp_once(self):
        g = ladder.LadderGame([[ladder.load('雪莉再生机', skills=(2625, 2624, 2623, 2622))],
                               [ladder.load('圣裁战龙王')]], seed=1)
        g.board = Board().cast(ground('龙阵', 4))
        g.before = [0, 0]
        g.pp[0][0] = [3, 10, 6, 2]
        c = NS(i=0, j=1, g=g, u=g.battle.teams[0].front, v=g.battle.teams[1].front,
               p=g.spec[0][0], follow=False, log=Mock())
        for _ in range(2):
            field_core.power_event(c, {'power_output': 100})
        self.assertEqual(g.pp[0][0], [2, 10, 5, 2])

    def shelly_cast(self, pp, previous):
        g = ladder.LadderGame([[ladder.load('雪莉再生机')], [ladder.load('厄影潘多拉')]], seed=1)
        g.before = [0, 0]
        g.pp[0][0] = pp
        return NS(g=g, u=g.battle.teams[0].front, p=g.spec[0][0], own=pp, i=0,
                  key=2625, follow=False, l={'prev_other_pp': previous})

    def test_crystal_bonus_not_tied_to_empty(self):
        for remaining, loss, expected in [(0, 4, 1), (0, 5, 2), (1, 4, 1), (1, 5, 2)]:
            with self.subTest(remaining=remaining, loss=loss):
                c = self.shelly_cast([remaining, 5, 11, 8], 24 + loss)
                ShellyPlugin().on_cast_passive(c)
                self.assertEqual(c.own[0], expected)

    def test_crystals_previous_action_not_turn_start(self):
        c = self.shelly_cast([0, 9, 12, 10], 32)
        c.l['shelly_first_use'] = True
        plugin = ShellyPlugin()
        plugin.on_cast_passive(c)
        self.assertEqual(c.own[0], 2)
        c.own[:] = [1, 6, 12, 10]
        plugin.on_round_prepare(c.g, 0, c.p, {'local': c.l})
        c.own[:] = [1, 5, 11, 8]
        plugin.on_cast_passive(c)
        self.assertEqual(c.own[0], 2)
        self.assertEqual(c.l['prev_other_pp'], 24)

    def test_a101_rebases_and_follow_does_not_collect(self):
        c = self.shelly_cast([0, 6, 10, 7], 32)
        plugin = ShellyPlugin()
        c.key = 2622
        plugin.on_cast_passive(c)
        self.assertEqual(c.l['prev_other_pp'], 23)
        c.key, c.follow = 2624, True
        c.own[1] = 0
        plugin.on_cast_passive(c)
        self.assertEqual(c.l['prev_other_pp'], 23)
        self.assertEqual(c.own[0], 0)

    def test_same_species_round_trip(self):
        p = ladder.load('幻鸩毒王')
        g = ladder.LadderGame([[p, p], [ladder.load('雪莉再生机')]], seed=1)
        pid = {0: {p.pid: 0}}
        slots = {0: {1: 0, 6: 1}}
        v = dict(id=p.pid, index=6, hp=400, skills=[dict(id=p.skills[0].sid, pp=2)])
        pre = audit._sync_own_pp(g, v, pid, slots)
        g.pp[0][0][0] = 5

        def differences():
            return audit._check_own_pp_diff(g, 1, 1, v, {'clientOwn': v}, pid, pre,
                                            {p.pid: {'pet': p.name}}, {}, False, False, slots)

        self.assertEqual(differences(), [])
        g.pp[0][1][0] = 1
        self.assertEqual(differences()[0]['引擎结果'], '1')

    def test_audit_match_forwards_match_slot_table(self):
        p = ladder.load('幻鸩毒王')
        q = ladder.load('雪莉再生机')
        v = dict(clientOwn=dict(id=p.pid, index=6, hp=400, maxHp=500,
                                skills=[dict(id=p.skills[0].sid, pp=2)]),
                 clientRival=dict(id=q.pid, index=1, hp=400, maxHp=500))
        contexts = [(r, v, None, None) for r in (1, 2)]

        def rosters(*args, slot_to_idx_out, **kwargs):
            slot_to_idx_out[0].update({1: 0, 6: 1})
            slot_to_idx_out[1][1] = 0
            return [[p, p], [q]], {0: {p.pid: 0}, 1: {q.pid: 0}}

        # 仅替换解包和发动，实际走同步、选槽和逐项检查。
        with (patch.object(audit, '_augment_cats_with_p13', side_effect=lambda a, b: (a, b)),
              patch.object(audit.q.p, 'inspect', return_value={}),
              patch.object(audit.q.p.raw, 'settlements', return_value=[dict(round=1, blocks=[])]),
              patch.object(audit.q, 'contexts', return_value=contexts),
              patch.object(audit, '_build_match_rosters', side_effect=rosters),
              patch.object(audit, '_extract_cmds', return_value=('m0', 'm0')),
              patch.object(ladder.LadderGame, 'step', return_value=None)):
            done, errors = audit.audit_match(1, {}, '', {p.pid: {'pet': p.name}, q.pid: {'pet': q.name}}, {})
        self.assertEqual(done, 1)
        self.assertEqual(errors, [])
