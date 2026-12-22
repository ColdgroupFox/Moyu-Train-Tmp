"""Batch 69 专项单测：10 只 1 费宠 + 纯 1 费共用技 1731 最炫风。"""
import unittest
from unittest import mock

import ladder
from phases import remaining_sustain
from pets.common_skills import _miss_1731, skill_1731


def _make_cast(
    pet_name,
    skills,
    foe_name='琴澜鸣鹤',
    foe_skills=None,
    sid_idx=0,
    first=True,
    foe_bench=None,
    ally_bench=None,
    seed=1,
    talent=None,
    awake=True,
):
    p = ladder.load(pet_name, skills=skills)
    if talent is not None:
        object.__setattr__(p, 'talent_id', talent)
    object.__setattr__(p, 'awake', awake)
    foe = ladder.load(foe_name, skills=foe_skills) if foe_skills else ladder.load(foe_name)
    t0 = [p] + list(ally_bench or [])
    t1 = [foe] + list(foe_bench or [])
    g = ladder.LadderGame([t0, t1], seed=seed)
    g.before = [0, 0]
    g.first = 0 if first else 1
    g.selected = [sid_idx, 0]
    return ladder.Cast(g, g.battle, 0, p.skills[sid_idx], False, 1)


class Batch69Tests(unittest.TestCase):
    # ---- 3299 岩鳞蜥蜴侠 ----
    def test_yanlin_xiyi_all_fixes(self):
        # 3647 未觉醒记录值：无下限 80，上限 144
        c = _make_cast('岩鳞蜥蜴侠', (3647, 3648, 3649, 1916), sid_idx=0, awake=False)
        c.l['shoulie_after'] = True
        c.output = 30
        c.plugin.on_cast_after(c)
        self.assertEqual(c.m['shoulie_rec'], 30)
        c.l['shoulie_after'] = True
        c.output = 200
        c.plugin.on_cast_after(c)
        self.assertEqual(c.m['shoulie_rec'], 144)

        # 3647 觉醒记录值：无下限 80，上限 120；防控到期清零
        c2 = _make_cast('岩鳞蜥蜴侠', (3647, 3648, 3649, 1916), sid_idx=0, awake=True)
        c2.l['shoulie_record_turn'] = True
        c2.l['shoulie_turn_hurt'] = 40
        c2.plugin.on_round_end_team(c2.g, 0, 0)
        self.assertEqual(c2.m['shoulie_rec'], 40)
        c2.plugin.on_duration_expire(c2.g, 0, c2.p, c2.m, 'shoulie', 0, lambda *a, **kw: None)
        self.assertEqual(c2.m['shoulie_rec'], 0)

        # 3647 主动限定：follow 时不清盾、不增固伤
        c2.m['shoulie_awake_used'] = True
        c2.v.shield = 100
        c2_st = ladder.Cast(c2.g, c2.g.battle, 0, c2.p.skills[1], True, 1)  # 3648 变化 follow
        c2.plugin.on_cast_before_script(c2_st, True)
        self.assertEqual(c2_st.v.shield, 100)

        c3 = _make_cast('岩鳞蜥蜴侠', (3647, 3648, 3649, 1916), sid_idx=1, awake=False)
        c3.l['shoulie_unawake_used'] = True
        c3.field('陨石', 3, True)
        c3.follow = True
        c3.g._active_cast = c3
        self.assertEqual(c3.plugin.on_fixed_scale(c3.g, 0, 1, c3.p, c3.m, 100), 100)

        # 3649 敌免疫负面不净化自身负面；先手减疗持续 1 回合
        c4 = _make_cast('岩鳞蜥蜴侠', (3647, 3648, 3649, 1916), sid_idx=2, first=True)
        c4.u.change('速度', -2, force=True)
        c4.v.immune_down = True
        c4.g.selected[1] = 0
        object.__setattr__(c4.q.skills[0], 'priority', 8)
        c4.plugin.skill_3649(c4)
        self.assertEqual(c4.u.stages.get('速度', 0), -2)
        mod = c4.v.modifiers.get('0/0/3649')
        self.assertIsNotNone(mod)
        self.assertEqual(mod[3], 1)

    # ---- 3306 织魇帅帅 ----
    def test_zhiyan_shuaishuai_all_fixes(self):
        # 1198 仅清除物防正面强化
        c = _make_cast('织魇帅帅', (3665, 3666, 3667, 1198), sid_idx=3)
        c.v.change('防御', 2, force=True)
        c.v.change('魔防', 2, force=True)
        c.plugin.skill_1198(c)
        self.assertNotIn('防御', c.v.stages)
        self.assertEqual(c.v.stages.get('魔防', 0), 2)

        # 3665 被动(4) 精力回复提升 1% * 谎言标记数
        c2 = _make_cast('织魇帅帅', (3665, 3666, 3667, 3668), sid_idx=0)
        c2.m['huangyan'] = 7
        self.assertEqual(c2.plugin.on_heal_rate(c2.g, 0, 0, c2.p, c2.m), (7, 0, False))

        # 3665 跟随回血每回合仅首次（含自身被动(4) 7% 增疗：50 * 1.07 = 53）
        c2.l['jiamian_follow_until'] = c2.turn + 3
        c2.u.hp = 100
        c2.plugin.on_heal_after(c2.g, 0, 1, c2.p, c2.m, 50, '技能')
        c2.plugin.on_heal_after(c2.g, 0, 1, c2.p, c2.m, 50, '技能')
        self.assertEqual(c2.u.hp, 153)

        # 3668：>=8 才必中，且消耗所有谎言标记
        c3 = _make_cast('织魇帅帅', (3665, 3666, 3667, 3668), sid_idx=3)
        c3.m['huangyan'] = 7
        self.assertFalse(c3.plugin.on_check_certain(c3, False))
        c3.m['huangyan'] = 8
        self.assertTrue(c3.plugin.on_check_certain(c3, False))
        c3.plugin.skill_3668(c3)
        self.assertEqual(c3.m['huangyan'], 0)

        # 3666 增威与异常基因回血限主动使用
        c4 = _make_cast('织魇帅帅', (3665, 3666, 3667, 3668), sid_idx=1)
        c4.follow = True
        c4.l['xuyan_power_until'] = c4.turn + 2
        base_pw = c4.power
        c4.plugin.on_cast_before_script(c4, True)
        self.assertEqual(c4.power, base_pw)
        c4.u.ticks['中毒'] = 1
        c4.u.hp = 100
        c4.plugin.on_cast_passive(c4)
        self.assertEqual(c4.u.hp, 100)

        # 异常基因 on_ko 排除自身行动致死
        c5 = _make_cast('织魇帅帅', (3665, 3666, 3667, 3668), sid_idx=0)
        c5.u.ticks['中毒'] = 1
        c5.g._segment_enemy = False
        c5.plugin.on_segment_post(c5.g, 0, c5.p, c5.m, {'knocked_out': True})
        foe_hp = c5.v.hp
        c5.plugin.on_ko(c5.g, 0, 0, c5.p, c5.m, lambda *a, **kw: None)
        self.assertEqual(c5.v.hp, foe_hp)

        # 异常基因防残留：先有敌方假死/致死标记 -> 后续未死伤害段清掉脏标记 -> 回合末非控制异常致死不触发亡语
        c6 = _make_cast('织魇帅帅', (3665, 3666, 3667, 3668), sid_idx=0)
        c6.u.ticks['中毒'] = 1
        c6.g._segment_enemy = True
        c6.plugin.on_segment_post(c6.g, 0, c6.p, c6.m, {'knocked_out': True})
        self.assertTrue(c6.l.get('ko_by_enemy_segment'))
        c6.plugin.on_segment_post(c6.g, 0, c6.p, c6.m, {'knocked_out': False})
        self.assertNotIn('ko_by_enemy_segment', c6.l)
        c6.g._active_cast = None
        foe_hp6 = c6.v.hp
        c6.plugin.on_ko(c6.g, 0, 0, c6.p, c6.m, lambda *a, **kw: None)
        self.assertEqual(c6.v.hp, foe_hp6)

        # 异常基因：真正敌方致死时仍正常触发固伤
        c6.g._segment_enemy = True
        c6.plugin.on_segment_post(c6.g, 0, c6.p, c6.m, {'knocked_out': True})
        c6.plugin.on_ko(c6.g, 0, 0, c6.p, c6.m, lambda *a, **kw: None)
        self.assertLess(c6.v.hp, foe_hp6)

    # ---- 3307 路西法 ----
    def test_lucifer_fixes_and_guhuo_engine(self):
        # 首次登场不回 3 血
        c = _make_cast('路西法', (3669, 3670, 3671, 3672), sid_idx=0)
        c.u.hp = 100
        c.m['entries'] = 1
        c.plugin.on_enter(c.g, 0, None, 1)
        self.assertEqual(c.u.hp, 100)

        # 狡黠⑤ 仅伤害 > 100 才消耗印记
        c2 = _make_cast('路西法', (3669, 3670, 3671, 3672), sid_idx=0)
        c2.m['jiaoxia'] = 2
        c2.g._segment_power = True
        c2.g._segment_effective = True
        n, cap = c2.plugin.on_segment_after_merge(c2.g, 0, c2.p, c2.m, 80, None)
        self.assertEqual(c2.m['jiaoxia'], 2)
        self.assertIsNone(cap)
        n2, cap2 = c2.plugin.on_segment_after_merge(c2.g, 0, c2.p, c2.m, 150, None)
        self.assertEqual(c2.m['jiaoxia'], 1)
        self.assertEqual(cap2, 100)

        # 防御性验证：engine ladder.py 已原生消费 guhuo
        c3 = _make_cast('路西法', (3669, 3670, 3671, 3672), sid_idx=3)
        c3.l['guhuo'] = True
        _, _, _, _, aff = c3._attack_inputs(False)
        self.assertLess(aff.multiplier, 1)

    # ---- 3313 协律迪莫 ----
    def test_xielv_dimo_2050_and_huiguang_engine(self):
        c = _make_cast('协律迪莫', (3690, 3689, 1754, 2050), sid_idx=3)
        c.v.maximum = 500
        c.v.hp = 200
        c.plugin.skill_2050(c)
        self.assertEqual(200 - c.v.hp, 100)  # 500 * 20% = 100

        # 防御性验证：engine ladder.py 已原生消费 next_entry_huiguang
        ally_light = ladder.load('协律迪莫')
        c2 = _make_cast('协律迪莫', (3690, 3689, 1754, 2050), sid_idx=0, ally_bench=[ally_light])
        c2.plugin.skill_3690(c2)
        c2.g.battle.teams[0].active = 1
        c2.g.memory[0][1]['local'] = {}
        c2.g.enter(0, 0, 2)
        self.assertGreater(c2.g.battle.teams[0].front.shield, 0)

    # ---- 3317 爱丽赛亚 ----
    def test_ailisaiya_all_fixes(self):
        # 3022 疾风回其他 1 PP & 强制降己物攻与敌优势攻
        c = _make_cast('爱丽赛亚', (3699, 3700, 3701, 3022), sid_idx=3)
        c.field('疾风', 4, True)
        c.own[:] = [1, 1, 1, 5]
        c.l['foe_prev_end_hp'] = (0, 100)
        c.v.hp = 200
        c.v.immune_down = True
        c.plugin.skill_3022(c)
        self.assertEqual(c.own[:3], [2, 2, 2])
        self.assertEqual(c.u.stages.get('攻击', 0), -1)
        stat = '攻击' if c.q.attack >= c.q.magic else '魔攻'
        self.assertEqual(c.v.stages.get(stat, 0), -1)

        # 3701 >50% 视敌魔防为 -1；>65% 增威 min(60, 10%*时轮)；任意环境（含迷宫）延 2 回合
        c2 = _make_cast('爱丽赛亚', (3699, 3700, 3701, 216), sid_idx=2)
        c2.u.maximum = 500
        c2.l['shilun'] = 260  # 52%
        self.assertEqual(c2.plugin.on_attack_params(c2).get('def_stage_override'), -1)
        c2.l['shilun'] = 450  # 90% -> +45 pow
        c2.field('迷宫', 3, False)
        base_pw = c2.power
        c2.plugin.skill_3701(c2)
        self.assertEqual(c2.power, base_pw + 45)
        self.assertEqual(c2.g.fields.environment.rounds, 5)

        # 3700 增威上限 100 & 首回合回其他 1 PP
        c3 = _make_cast('爱丽赛亚', (3699, 3700, 3701, 216), sid_idx=1)
        c3.l['shilun'] = 999
        c3.own[:] = [1, 5, 1, 1]
        base_pw3 = c3.power
        c3.plugin.skill_3700(c3)
        self.assertEqual(c3.power, base_pw3 + 100)
        self.assertEqual(c3.own[0], 2)

        # 3699 时轮仅累计威力伤害、迷宫被清仅 1 次、跟随回血仅首次、觉醒主动技后即设下回合删敌 1 PP
        c4 = _make_cast('爱丽赛亚', (3699, 3700, 3701, 216), sid_idx=0, awake=True)
        c4.plugin.skill_3699(c4)
        c4.g._segment_power = False
        c4.plugin.on_segment_post(c4.g, 0, c4.p, c4.m, {'hp_loss': 80, 'power_output': 0, 'power_loss': 0})
        self.assertEqual(c4.l.get('shilun', 0), 0)
        c4.g._segment_power = True
        c4.plugin.on_segment_post(c4.g, 0, c4.p, c4.m, {'hp_loss': 80, 'power_output': 60, 'power_loss': 60})
        self.assertEqual(c4.l.get('shilun', 0), 60)
        # 混合段（power_output=50, fixed_output=30, hp_loss=80, power_loss=50）仅累计 power_loss=50
        c4.plugin.on_segment_post(c4.g, 0, c4.p, c4.m, {'hp_loss': 80, 'power_output': 50, 'fixed_output': 30, 'power_loss': 50})
        self.assertEqual(c4.l.get('shilun', 0), 110)
        # 免伤威力+同段固伤（_segment_power=True 但 power_output=0）不累计
        c4.plugin.on_segment_post(c4.g, 0, c4.p, c4.m, {'hp_loss': 40, 'power_output': 0, 'fixed_output': 40, 'power_loss': 0})
        self.assertEqual(c4.l.get('shilun', 0), 110)

        from rules28 import ground
        old_b = c4.g.board
        new_b = c4.g.board.clear('无条件', 1)
        c4.plugin.on_board_change(c4.g, 0, c4.p, c4.m, old_b, new_b, 'clear')
        c4.plugin.on_board_change(c4.g, 0, c4.p, c4.m, old_b, new_b, 'clear')
        self.assertEqual(c4.u.stages.get('魔防', 0), 1)

        c4.l['pianruo_first_turn'] = False
        c4.u.hp = 100
        c4.plugin.on_heal_after(c4.g, 0, 1, c4.p, c4.m, 50, '技能')
        c4.plugin.on_heal_after(c4.g, 0, 1, c4.p, c4.m, 50, '技能')
        self.assertEqual(c4.u.hp, 150)

        c4.plugin.on_cast_after(c4)
        self.assertEqual(c4.l.get('pianruo_del_foe_next'), c4.turn + 1)

    # ---- 3339 绿藤协灵 ----
    def test_lvteng_xieling_all_fixes(self):
        # 1744 统计对手全部正面强化等级之和
        c = _make_cast('绿藤协灵', (3754, 3755, 3756, 1744), sid_idx=3)
        c.v.change('防御', 2, force=True)
        c.v.change('速度', 2, force=True)
        c.plugin.skill_1744(c)
        self.assertEqual(c.r['power_weak']['pct'], 50)  # 30 + 5*4

        # 2880 首回合双方场下水系增威（上限 40），后续按各自最大精力 15% 回血且含 15%
        w_mate = ladder.load('皓月洛神')
        c2 = _make_cast('绿藤协灵', (3754, 3755, 3756, 2880), sid_idx=3, ally_bench=[w_mate], foe_bench=[w_mate])
        base_pw = c2.power
        c2.plugin.skill_2880(c2)
        self.assertEqual(c2.power, base_pw + 16)  # 8 * 2

        c2.follow = True
        c2.a.members[0].maximum = 400
        c2.a.members[0].hp = 100
        c2.a.members[1].maximum = 600
        c2.a.members[1].hp = 100
        c2.v.maximum = 500
        c2.v.hp = 500
        with mock.patch.object(c2.g.rng, 'randint', return_value=15) as r_mock:
            c2.plugin.skill_2880(c2)
            r_mock.assert_called_once_with(15, 20)
        self.assertEqual(500 - c2.v.hp, 75)
        self.assertEqual(c2.a.members[0].hp, 160)
        self.assertEqual(c2.a.members[1].hp, 190)

    # ---- 3349 橙阳庆灵 + 1731 最炫风 ----
    def test_chengyang_qingling_and_1731(self):
        c = _make_cast('橙阳庆灵', (3772, 3773, 3774, 1394), sid_idx=0)
        self.assertIn(3774, c.plugin.own_restore_exception_skills)

        # 3772 有盾：按双防正面额外扣盾，庆典值 ceil(overflow * 0.5)
        mate1 = ladder.load('琴澜鸣鹤')
        c2 = _make_cast('橙阳庆灵', (3772, 3773, 3774, 1394), sid_idx=0, ally_bench=[mate1])
        c2.u.shield = 200
        c2.u.change('防御', 1, force=True)
        c2.u.change('魔防', 1, force=True)  # drop = 100 + 60 = 160 -> 40
        c2.a.members[1].hp = c2.a.members[1].maximum
        c2.plugin._wudong_tick(c2.g, 0, c2.p, c2.m)
        self.assertEqual(c2.u.shield, 40)
        self.assertEqual(c2.l['qingdian'], 1)  # (1+1)//2

        # 3773 有盾仅回变化技能最少 PP（idx 2=3774 为 PP 不可回复，按最小 PP 选中后被保护不增）
        c3 = _make_cast('橙阳庆灵', (3772, 3773, 3774, 1394), sid_idx=1)
        c3.u.shield = 50
        c3.own[:] = [3, 0, 2, 1]  # idx 1/3 为威力，idx 2 为 3774 不可回复，idx 0 为 3772 变化
        c3.plugin.skill_3773(c3)
        self.assertEqual(c3.own[1], 0)
        self.assertEqual(c3.own[2], 2)
        c3.own[0] = 1
        c3.plugin.skill_3773(c3)
        self.assertEqual(c3.own[0], 2)

        # 3773 无盾：必中、增威 30%*已损、无 750 护盾上限
        c4 = _make_cast('橙阳庆灵', (3772, 3773, 3774, 1394), sid_idx=1)
        c4.u.maximum = 1200
        c4.u.hp = 200  # lost = 1000
        self.assertTrue(c4.plugin.on_check_certain(c4, False))
        base_pw = c4.power
        c4.plugin.skill_3773(c4)
        self.assertEqual(c4.power, base_pw + 300)
        self.assertEqual(c4.u.shield, 1000)

        # 1394 随机数范围 40~75
        c5 = _make_cast('橙阳庆灵', (3772, 3773, 3774, 1394), sid_idx=3)
        with mock.patch.object(c5.g.rng, 'randint', return_value=75) as r_mock:
            c5.plugin.skill_1394(c5)
            r_mock.assert_called_once_with(40, 75)

        # 1731 最炫风：雌性 miss 不加魔攻，雄性 miss 仍清盾打固伤
        cf = _make_cast('赫斯提亚', (1730, 1731, 90037, 90036), sid_idx=1)
        cf.m['gender'] = '雌'
        _miss_1731(cf)
        self.assertEqual(cf.u.stages.get('魔攻', 0), 0)
        skill_1731(cf)
        self.assertEqual(cf.u.stages.get('魔攻', 0), 1)

        cm = _make_cast('橙阳庆灵', (3772, 3773, 3774, 1731), sid_idx=3)
        cm.m['gender'] = '雄'
        cm.u.shield = 100
        foe_hp = cm.v.hp
        _miss_1731(cm)
        self.assertEqual(cm.u.shield, 0)
        self.assertEqual(foe_hp - cm.v.hp, 100)

    # ---- 2392 赫斯提亚 ----
    def test_hesitiya_394_not_self_target(self):
        c = _make_cast('赫斯提亚', (1730, 1731, 90037, 394), sid_idx=3)
        self.assertNotIn(394, c.plugin.self_target_skills)

    # ---- 3381 皓月洛神 ----
    def test_haoyue_luoshen_all_fixes(self):
        # 1798 有空 PP 为己方场下血量最高队友回全技 1 PP
        b1 = ladder.load('琴澜鸣鹤')
        b2 = ladder.load('琴澜鸣鹤')
        c = _make_cast('皓月洛神', (3850, 3851, 1798, 2455), sid_idx=2, ally_bench=[b1, b2])
        c.own[0] = 0
        c.a.members[1].hp = 100
        c.a.members[2].hp = 300
        c.g.pp[0][1][:] = [1, 1, 1, 1]
        c.g.pp[0][2][:] = [1, 1, 1, 1]
        c.out['check'] = {'hit': True}
        c.plugin.on_skill(c, 1798)
        self.assertEqual(c.g.pp[0][1], [1, 1, 1, 1])
        self.assertEqual(c.g.pp[0][2], [2, 2, 2, 2])

        # 1798 无空 PP 先算全强化等级再重置，仅波及敌场下血量最高单只
        fb1 = ladder.load('琴澜鸣鹤')
        fb2 = ladder.load('琴澜鸣鹤')
        c2 = _make_cast('皓月洛神', (3850, 3851, 1798, 2455), sid_idx=2, foe_bench=[fb1, fb2])
        c2.own[:] = [2, 2, 2, 2]
        c2.v.maximum = 100
        c2.v.hp = 100
        c2.v.change('攻击', 2, force=True)
        c2.d.members[1].hp = 150
        c2.d.members[2].hp = 300
        c2.out['check'] = {'hit': True}
        c2.plugin.on_skill(c2, 1798)
        self.assertNotIn('攻击', c2.v.stages)
        self.assertEqual(c2.d.members[1].hp, 150)
        self.assertEqual(300 - c2.d.members[2].hp, 130)  # 30 + 50*2

        # 3850 场下回血上限 100
        m_big = ladder.load('琴澜鸣鹤')
        c3 = _make_cast('皓月洛神', (3850, 3851, 1798, 2455), sid_idx=0, ally_bench=[m_big])
        c3.l['yuehua_active'] = c3.turn + 3
        c3.a.members[1].maximum = 1000
        c3.a.members[1].hp = 100
        c3.plugin.on_cast_passive(c3)
        self.assertEqual(c3.a.members[1].hp, 200)

    # ---- 3390 冥光绮涟 ----
    def test_mingguang_qilian_all_fixes(self):
        # 3863 掉血异常易伤 25%
        c = _make_cast('冥光绮涟', (3863, 3864, 3865, 3324), sid_idx=0)
        c.plugin.on_skill(c, 3863)
        self.assertEqual(c.v.defence.get('dot_vuln_pct'), 25)

        # 3864 免疫赋予毒素受每回合最多 3 层上限约束
        c.l['feiying_imm_turn'] = c.turn
        c.plugin.on_immune_block(c.g, 0, c.p, c.m, '恐惧')  # +2 -> 2
        c.plugin.on_immune_block(c.g, 0, c.p, c.m, '睡眠')  # +1 -> 3 (capped)
        self.assertEqual(c.r['toxin'], 3)

        # 3865 按毒素增威 10*层数、固伤 10*层数、魔法降魔防 15% (def_pct=85)
        c2 = _make_cast('冥光绮涟', (3863, 3864, 3865, 3324), sid_idx=2)
        c2.g.switching = [False, False]
        c2.r['toxin'] = 6
        base_pw = c2.power
        foe_hp = c2.v.hp
        c2.plugin.on_skill(c2, 3865)
        self.assertEqual(c2.power, base_pw + 60)
        self.assertEqual(foe_hp - c2.v.hp, 60)
        self.assertEqual(c2.plugin.on_attack_params(c2).get('def_pct'), 85)
        object.__setattr__(c2.s, 'magic', False)
        self.assertEqual(c2.plugin.on_attack_params(c2), {})

        # 3324 阴雨增威上限 60
        c3 = _make_cast('冥光绮涟', (3863, 3864, 3865, 3324), sid_idx=3)
        c3.field('阴雨', 6, True)
        base_pw3 = c3.power
        c3.plugin.on_skill(c3, 3324)
        self.assertEqual(c3.power, base_pw3 + 60)


if __name__ == '__main__':
    unittest.main()
