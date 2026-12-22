"""Batch 46 三费双视角。用最小局面验证触发条件，不依赖本地录像。"""
import unittest
from unittest.mock import patch

import ladder
from phases import sustain
import replay_diff_audit as audit
from segments import segment


def duel(name, skills=None):
    pet = ladder.load(name, skills=skills) if skills else ladder.load(name)
    return ladder.LadderGame([[pet], [ladder.load('卡利俄珀')]], seed=1)


def action(sid, typ=1, slot=1, impacts=()):
    return dict(kind='action', actor=dict(side='self', slot=slot), skillType=typ,
                skillId=sid, impacts=impacts)


SLOTS = {0: {1: 0, 2: 1}, 1: {1: 0}}


class Battle46(unittest.TestCase):
    def test_load_restores_jump_without_active_timer(self):
        g = duel('艾克斯菲特')
        g.pp[0][0][0] = 2
        g.step('m1', 'm0')
        self.assertEqual(g.pp[0][0][0], 3)

    def test_load_stacks_first_slot_blood_and_targets_by_id(self):
        g = duel('艾克斯菲特', (3916, 3919, 3917, 3915))
        g.pp[0][0] = [8, 9, 9, 0]
        g.step('m0', 'm0')
        self.assertEqual(g.pp[0][0], [7, 10, 10, 2])

    def test_load_without_jump_does_not_restore_other_skills(self):
        g = duel('艾克斯菲特', (3917, 3916, 3919, 3918))
        g.pp[0][0] = [4, 4, 4, 4]
        g.step('m1', 'm0')
        self.assertEqual(g.pp[0][0], [4, 3, 4, 4])

    def test_tajiang_pays_to_half_then_converts_dream(self):
        g = duel('圣裁战龙王')
        g.battle.teams[0].front.stages['魔防'] = -1
        g.step('m2', 'm0')
        front = g.battle.teams[0].front
        self.assertEqual(front.hp, front.maximum // 2)
        self.assertEqual(front.shield, 150)
        self.assertEqual(g.common_field(), '龙阵')
        self.assertNotIn('_tajiang_cost', g.info(0)[1]['local'])
        front.shield = 0
        self.assertEqual(segment(g, 0, 90, source=1)['output'], 50)

    def test_tajiang_only_positive_attack_no_cost(self):
        g = duel('圣裁战龙王')
        g.battle.teams[0].front.stages['攻击'] = 1
        g.step('m2', 'm0')
        self.assertEqual(g.common_field(), '梦境')
        self.assertEqual(g.battle.teams[0].front.stages['攻击'], 2)

    def test_kebi_separates_purification_and_immunity(self):
        for protected in (True, False):
            with self.subTest(protected=protected):
                g = duel('卡利俄珀')
                g.turn = 2
                g.first = 0
                g.pp[0][0][0] = 1
                local = g.info(0)[1]['local']
                local.update(kebi_immune_turn=2, kebi_slot=3)
                if protected:
                    sustain(local, 'immune', 3, 0, 1)
                self.assertEqual(g.apply_status(0, '诅咒', source=1), '免疫')
                self.assertEqual(local['kebi_immune_turn'], 2)
                self.assertEqual(g.pp[0][0][0], 1 if protected else 3)
                self.assertEqual(local.get('follow', []), [] if protected else [3])
                self.assertEqual(local.get('kebi_bonus', 0), 0 if protected else 50)

    def test_chiguang_rear_uses_pre_cast_history(self):
        g = duel('凌羽圣翼王')
        g.info(0)[1]['local']['last'] = 0
        g.pp[0][0][0] = 2
        g.step('m3', 'm0')
        self.assertEqual(g.pp[0][0], [3, 10, 12, 9])

    def test_chiguang_follow_previous_and_extra_are_separate(self):
        g = duel('凌羽圣翼王')
        local = g.info(0)[1]['local']
        local.update(last=1, cast=1, follow=[3])
        g.pp[0][0] = [2, 4, 8, 4]
        g.step('m2', 'm1')
        self.assertEqual(g.pp[0][0], [3, 5, 7, 4])


class Replay46(unittest.TestCase):
    def test_duplicate_species_match_only_by_unique_slot(self):
        left = dict(pets=[dict(slot=k, id=10, maxHp=500, panel=dict(panelSpeed=270+k))
                          for k in (1, 2)])
        right = dict(pets=[dict(slot=1, id=20, maxHp=600, panel=dict(panelSpeed=300))])
        a = dict(opening=dict(teams=dict(self=left, rival=right)))
        b = dict(opening=dict(teams=dict(self=right, rival=left)))
        def timeline(match):
            block = action(1760)
            if match is b:
                block['actor']['side'] = 'rival'
            return [dict(round=1, blocks=[block])]
        with patch.object(audit.q.p.raw, 'settlements', side_effect=timeline):
            paired = audit._paired_panels({1:a, 2:b})
            self.assertEqual(paired[2], {(1, 10): dict(panelSpeed=271), (2, 10): dict(panelSpeed=272)})
            self.assertEqual(audit._paired_panels({1:a, 2:b, 3:b}), {})
            left['pets'][1]['slot'] = 1
            self.assertEqual(audit._paired_panels({1:a, 2:b}), {})

    def test_previous_pp_needs_known_side_slot_and_skill_order(self):
        g = duel('艾克斯菲特')
        order = [dict(id=s.sid) for s in g.spec[1][0].skills]
        opening = dict(teams=dict(rival=dict(pets=[dict(slot=1, skills=order)])))
        original = list(g.pp[1][0])
        impact = dict(side='rival', slot=1, pp=[1, 2, 3, 4])
        def sync(imp):
            audit._sync_prior_rival_pp(g, dict(blocks=[action(3916, impacts=[imp])]),
                                       opening, SLOTS)
        sync(dict(impact, side='self'))
        sync(dict(impact, slot=3))
        sync(dict(impact, pp=[1]))
        order.reverse()
        sync(impact)
        self.assertEqual(g.pp[1][0], original)
        order.reverse()
        sync(impact)
        self.assertEqual(g.pp[1][0], [1, 2, 3, 4])

    def test_skipped_silent_jump_once_and_only_observed_source(self):
        g = duel('艾克斯菲特')
        g.turn = 1
        local = g.info(0)[1]['local']
        for key in ('immune', 'siwei_jump'):
            sustain(local, key, 5, 0, 1)
        audit._sync_skipped_sources(g, [action(3915, 5, 2), action(3917)], SLOTS)
        self.assertEqual(local['durations']['siwei_jump'][1], 5)
        audit._sync_skipped_sources(g, [action(3915, 5)] * 2, SLOTS)
        self.assertEqual(local['durations']['siwei_jump'][1], 4)
        self.assertEqual(local['durations']['immune'][1], 4)
        self.assertEqual(g.turn, 1)
        self.assertFalse(local.get('siwei_final_done'))

    def test_skipped_xingkong_preserves_actual_slot(self):
        g = duel('凌羽圣翼王', (2571, 2573, 2572, 2570))
        audit._sync_skipped_sources(g, [action(2570, 5)], SLOTS)
        self.assertNotIn('last', g.info(0)[1]['local'])
        audit._sync_skipped_sources(g, [action(2570)], SLOTS)
        local = g.info(0)[1]['local']
        self.assertEqual(local['last'], 3)
        self.assertEqual(local['durations']['immune'][:2], [3, 6])

    def test_skipped_ko_does_not_double_count_visible_stage(self):
        first = ladder.load('幻鸩毒王')
        pan = ladder.load('厄影潘多拉')
        foe = ladder.load('艾克斯菲特')
        g = ladder.LadderGame([[first, pan], [foe]], seed=1)
        g.memory[0][0]['shadow'] = True
        hit = dict(side='self', slot=1, hpLeft=0, hpObserved=False)
        audit._sync_skipped_sources(g, [action(3917, impacts=[hit])], SLOTS)
        self.assertGreater(g.battle.teams[0].front.hp, 0)
        hit['hpObserved'] = True
        audit._sync_skipped_sources(g, [action(3917, impacts=[hit])], SLOTS)
        def view(slot):
            return dict(index=slot, hp=300, maxHp=500, stages=[0,0,2,0,0,0,0])
        v = dict(clientOwn=view(2), clientRival=view(1))
        bench = {}
        audit._sync_round_state(g, v, {}, bench_state=bench, slot_to_idx=SLOTS)
        self.assertTrue(bench[0,0]['dead'])
        self.assertEqual(g.info(0)[1]['mana'], 1)
        self.assertEqual(g.battle.teams[0].front.stages['魔攻'], 2)

