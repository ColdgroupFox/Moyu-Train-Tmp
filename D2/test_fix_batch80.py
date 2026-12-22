"""Batch 80 专项回归测试：第二批单视角实机录像高置信差异根因修复。"""
from dataclasses import replace
from pathlib import Path
import sys
import unittest

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import ladder  # noqa: E402
from extensions214 import cast_ground  # noqa: E402
from pets import get_plugin  # noqa: E402


def _make_cast(name, sid, *, skills=None, foe='戴安娜', bench=(), foe_bench=(), talent=None, first=True, follow=False, seed=80, foe_awake=False):
    pet = ladder.load(name, skills=skills, talent_id=talent)
    rival = ladder.load(foe)
    if not foe_awake:
        rival = replace(rival, awake=False)
    t0 = [pet] + [ladder.load(x) for x in bench]
    t1 = [rival] + [ladder.load(x) for x in foe_bench]
    g = ladder.LadderGame([t0, t1], seed=seed)
    g.turn = 1
    g.first = 0 if first else 1
    g.before = [0, 0]
    g.hurt = [0, 0]
    sk = next(s for s in pet.skills if s.sid == sid)
    idx = pet.skills.index(sk)
    g.selected = [idx, 0]
    return ladder.Cast(g, g.battle, 0, sk, follow, 1)


class Batch80Tests(unittest.TestCase):
    # 1. 碎镜冰龙王 90050 冰霜映魄：±2 级限制尊重对手 immune_down
    def test_suijing_stage_abs_cap_respects_immune_down(self):
        c = _make_cast('碎镜冰龙王', 90050, skills=(90050, 90052, 90053, 90054), foe='混沌石王')
        c.l['bingshuang_yingpo'] = c.turn + 5
        c.v.stages['速度'] = 3
        c.v.immune_down = True
        c.plugin._apply_foe_stage_cap(c.g, 0, c.l)
        self.assertEqual(c.v.stages['速度'], 3)

        c.v.immune_down = False
        c.plugin._apply_foe_stage_cap(c.g, 0, c.l)
        self.assertEqual(c.v.stages['速度'], 2)

    # 2. 安麦伦 3405 平川开垒：清场地令砂金 4->5 后，on_before_power_hit 触发 hanhai_full
    def test_anmailun_3405_clear_field_triggers_hanhai_full(self):
        c = _make_cast('安麦伦', 3405, skills=(3402, 3405, 3404, 3410))
        c.l['hanhai'] = c.turn + 5
        cast_ground(c.g, 0, '沃土', 4, True)
        c.m['shajin'] = 4
        c.plugin.on_cast_before_script(c, True)
        self.assertFalse(getattr(c, 'hanhai_full', False))
        c.u.stages['攻击'] = 0
        c.plugin.skill_3405(c)
        self.assertEqual(c.m['shajin'], 5)
        c.plugin.on_before_power_hit(c)
        self.assertTrue(getattr(c, 'hanhai_full', False))
        c.out['output'] = 120
        c.own[:] = [1, 8, 8, 5]
        c.plugin.on_cast_after(c)
        self.assertEqual(c.u.stages.get('攻击'), 2)  # 清场 +1，hanhai_full +1
        self.assertEqual(c.own[2], 9)

    # 3. 戴安娜 2379 玉凝：多段攻击跨过 3 层月蚀达 4 后仅删回 1 PP
    def test_daianna_yuning_multi_segment_counts_final_yueshi(self):
        g = ladder.LadderGame([[ladder.load('戴安娜')], [ladder.load('圣湮伊莱娜')]], seed=1)
        g.memory[0][0]['local']['yuning'] = g.turn + 4
        g.memory[0][0]['local']['yueshi'] = 1
        g.memory[1][0]['local']['immune'] = g.turn + 4
        g.selected[0] = 0
        g.selected[1] = 0
        pl = get_plugin('戴安娜')
        foe_cast = ladder.Cast(g, g.battle, 1, g.info(1)[0].skills[0], False, 0)
        pp_before = list(g.pp[1][0])
        # 固伤(1->2) + 威力(2->3) + 威力后固伤(3->4)
        pl.on_segment_post(g, 0, g.spec[0][0], g.memory[0][0], {'output': 80, 'power_output': 0})
        pl.on_segment_post(g, 0, g.spec[0][0], g.memory[0][0], {'output': 120, 'power_output': 120})
        pl.on_segment_post(g, 0, g.spec[0][0], g.memory[0][0], {'output': 50, 'power_output': 0})
        pl.on_cast_reaction(foe_cast, True)
        self.assertEqual(g.memory[0][0]['local']['yueshi'], 4)
        self.assertEqual(pp_before[0] - g.pp[1][0][0], 1)

    # 4. 织魇帅帅 3667 谎言剧幕：末回合按实时场地与上回合末场地差值计算并等量回血
    def test_zhiyan_3667_final_turn_field_diff_and_heal(self):
        c = _make_cast('织魇帅帅', 3667, skills=(3665, 3666, 3667, 3668), follow=True)
        cast_ground(c.g, 0, '血月', 3, True)
        c.plugin.on_round_end_team(c.g, 0, 0)
        self.assertEqual(c.l['prev_f_rounds'], 3)
        # 本回合场地被清为 0 -> diff = |0 - 3| = 3 -> amt = min(120, 30+90) = 120 且回等量 120
        c.g.board = c.g.board.clear('无条件', 0)
        c.g.fields = ladder.project(c.g.board)
        c.u.hp = 100
        c.plugin.skill_3667(c)
        fx_ev = [e for e in c.out['events'] if e.get('event') == '固伤']
        self.assertEqual(fx_ev[0]['raw'], 120)
        self.assertEqual(c.u.hp, 220)

    # 5. 俄尔普斯 羽换宫移：无音阶且基础先手差=1 时顺序触发 ①+② 并真回音阶层数血
    def test_orpheus_bloodline_step1_and_step2_sequential(self):
        pet = ladder.load('俄尔普斯', skills=(3452, 3453, 3454, 3456))
        foe0 = replace(ladder.load('戴安娜'), awake=False)
        foe1 = replace(ladder.load('朝曦冰夕'), awake=False)  # slot 1 -> active+1 = 2
        g = ladder.LadderGame(([pet], [foe0, foe1]), seed=1)
        g.battle.teams[1].active = 1
        g.turn = 1
        g.first = 0
        # 3452 prio=14, 1604 prio=15 -> diff == 1
        g.selected = [0, 0]
        c = ladder.Cast(g, g.battle, 0, pet.skills[0], False, 1)
        c.own[0] = 5
        c.u.hp = 100
        c.plugin.on_cast_passive(c)
        # ① +2, ② +1 -> 3 层；回首格 1 PP；真回 3 血
        self.assertEqual(c.r.get('orpheus_scale'), 3)
        self.assertEqual(c.own[0], 6)
        self.assertEqual(c.u.hp, 103)

    # 6. 艾克斯菲特 3916 算力负载：不再额外造成固伤段
    def test_exfett_3916_no_extra_fixed_damage(self):
        c = _make_cast('艾克斯菲特', 3916, skills=(3915, 3916, 3917, 3918))
        c.u.hp = 100
        c.plugin.skill_3916(c)
        self.assertFalse(any(e.get('event') == '固伤' for e in c.out.get('events', ())))
        self.assertGreater(c.u.hp, 100)

    # 7. 赑瑞玄龟 3807 济寿散蚨：净化除速度外负面强化时尊重 强化减效正向
    def test_xuangui_3807_respects_pos_half(self):
        c = _make_cast('赑瑞玄龟', 3807, skills=(3807, 3808, 3805, 3806))
        c.u.stages = {'魔防': -2, '速度': -1, '闪避': -1}
        c.u.modify('time_rewound_half', '强化减效正向', '全部', 50, 9999)
        c.plugin.skill_3807(c)
        self.assertEqual(c.u.stages.get('魔防'), -1)
        self.assertEqual(c.u.stages.get('速度'), -1)
        self.assertEqual(c.u.stages.get('闪避'), -1)

    # 8. 爱丽赛亚 3699 蹁若棄云：先手开 3699 当回合对手后手出招即扣 1 PP
    def test_ailisaiya_3699_same_turn_foe_del(self):
        c = _make_cast('爱丽赛亚', 3699, skills=(3699, 3700, 3701, 216), foe='华魇萌少', foe_awake=True)
        c.g.turn = 1
        c.plugin.skill_3699(c)
        c.plugin.on_cast_after(c)
        foe_cast = ladder.Cast(c.g, c.g.battle, 1, c.q.skills[0], False, 0)
        before = c.g.pp[1][0][0]
        c.plugin.on_foe_active_cast(foe_cast, True, 0)
        self.assertEqual(c.g.pp[1][0][0], before - 1)


if __name__ == '__main__':
    unittest.main()
