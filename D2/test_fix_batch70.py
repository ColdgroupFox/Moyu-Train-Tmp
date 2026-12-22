"""Batch 70 专项单测：最后 9 只 1 费宠（大收官最终批）。"""
import unittest

import ladder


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


class Batch70Tests(unittest.TestCase):
    # ---- 3400 大鼻子叮咚 ----
    def test_dabizi_dingdong_all_fixes(self):
        mate = ladder.load('琴澜鸣鹤')
        c = _make_cast('大鼻子叮咚', (3890, 3891, 3892, 3893), sid_idx=0, ally_bench=[mate])
        # 被驱逐进入狂暴（通过 lifecycle.finish_expels 真实调用链验证）
        c.g.battle.expel(1, 0, 1)
        c.g.battle.finish_expels([], c.g.rng, engine=c.g)
        self.assertTrue(c.g.memory[0][0].get('dingdong_berserk'))

        # on_stages_changed 仅对手主动技能提升双攻才加零落
        c2 = _make_cast('大鼻子叮咚', (3890, 3891, 3892, 3893), sid_idx=0)
        c2.g._active_cast = None
        c2.plugin.on_stages_changed(c2.g, 0, c2.p, c2.m, {}, {}, {}, {'攻击': 1})
        self.assertEqual(c2.l.get('lingluo', 0), 0)

        foe_cast = ladder.Cast(c2.g, c2.g.battle, 1, c2.q.skills[0], False, 0)
        c2.g._active_cast = foe_cast
        c2.plugin.on_stages_changed(c2.g, 0, c2.p, c2.m, {}, {}, {}, {'攻击': 1})
        self.assertEqual(c2.l.get('lingluo', 0), 1)

        # on_cast_passive 排除 follow 续段
        c2.follow = True
        c2.u.hp = 100
        c2.plugin.on_cast_passive(c2)
        self.assertEqual(c2.u.hp, 100)
        c2.follow = False
        c2.plugin.on_cast_passive(c2)
        self.assertEqual(c2.u.hp, 115)

    # ---- 3403 倒牛奶柴可 ----
    def test_daoniunai_chaike_all_fixes(self):
        # 屏障上场护盾上限 200
        c = _make_cast('倒牛奶柴可', (3901, 3902, 3903, 1426), sid_idx=0)
        c.u.maximum = 600
        c.u.hp = 100  # 100 + 250 = 350 -> 200
        c.plugin.on_enter(c.g, 0, None, 1)
        self.assertEqual(c.u.shield, 200)

        # 3901 退场护盾系数 50%
        c.l['chaihua_active'] = c.turn + 3
        c.u.hp = 400  # lost = 200 -> 50 + 100 = 150
        c.plugin.on_exit(c.g, 0, 0, c.p, c.m)
        self.assertEqual(c.a.shared['next_entry_shield'], 150)

        # 3901 主动变化技当回合仅首段固伤减 40
        c2 = _make_cast('倒牛奶柴可', (3901, 3902, 3903, 1426), sid_idx=0)
        c2.l['chaihua_active'] = c2.turn + 3
        c2.plugin.on_skill(c2, 3901)
        _, f1, _ = c2.plugin.on_segment_pre(c2.g, 0, c2.p, c2.m, 0, 100, None, [], [])
        _, f2, _ = c2.plugin.on_segment_pre(c2.g, 0, c2.p, c2.m, 0, 100, None, [], [])
        self.assertEqual(f1, 60)
        self.assertEqual(f2, 100)

        # 3902 先固伤再判血（固伤前 hp < foe.hp，固伤后 hp >= foe.hp 时不应触发回 100 血）
        c3 = _make_cast('倒牛奶柴可', (3901, 3902, 3903, 1426), sid_idx=1)
        c3.u.hp = 200
        c3.v.hp = 220
        c3.g.selected[1] = 0
        c3.plugin.on_skill(c3, 3902)
        self.assertFalse(c3.r.get('lost_mark'))

        # 3903 固伤次数绑定当前自然回合
        c4 = _make_cast('倒牛奶柴可', (3901, 3902, 3903, 1426), sid_idx=2)
        c4.l['naig_fixed_turn'] = c4.turn - 1
        c4.l['naig_fixed_cnt'] = 2
        c4.g.selected[1] = 0
        c4.enemy[0] = 4
        c4.plugin.on_skill(c4, 3903)
        self.assertEqual(c4.enemy[0], 2)  # 仅基础 2 PP，不跨回合叠加

    # ---- 3406 迪斯佩尔 ----
    def test_disipeier_all_fixes(self):
        c = _make_cast('迪斯佩尔', (3907, 3908, 3909, 1112), sid_idx=3)
        c.l['tunyue_red'] = c.turn + 1
        c.g._segment_power = True
        n, _ = c.plugin.on_segment_after_merge(c.g, 0, c.p, c.m, 100, None)
        self.assertEqual(n, 65)

        c.u.hp = c.u.maximum
        c.plugin.on_cast_passive(c)
        self.assertEqual(c.m['satiety'], 2)

    # ---- 3410 眠境艾拉 ----
    def test_mianjing_aila_2985_restore(self):
        c = _make_cast('眠境艾拉', (3920, 3921, 3922, 2985), sid_idx=3)
        c.own[:] = [1, 1, 1, 5]
        c.plugin.on_skill(c, 2985)
        self.assertEqual(c.own[:3], [2, 2, 2])

    # ---- 3420 烁戟锡拉 ----
    def test_shuoji_xila_all_fixes(self):
        # 2680 先手转敌主属性（而非 foe_def_types）、镜像回血、波及敌方场下最高血单只
        fb1 = ladder.load('琴澜鸣鹤')
        fb2 = ladder.load('琴澜鸣鹤')
        c = _make_cast('烁戟锡拉', (3931, 3933, 3932, 2680), sid_idx=3, first=True, foe_bench=[fb1, fb2])
        params = c.plugin.on_attack_params(c)
        self.assertEqual(params.get('skill_element'), c.v.types[0])
        self.assertNotIn('foe_def_types', params)

        c.plugin.on_skill(c, 2680)
        c.u.hp = 100
        c.plugin.on_heal_after(c.g, 0, 1, c.p, c.m, 60, '技能')
        self.assertEqual(c.u.hp, 160)

        c.d.members[1].hp = 120
        c.d.members[2].hp = 300
        foe_cast = ladder.Cast(c.g, c.g.battle, 1, c.q.skills[0], False, 0)
        foe_cast.output = 100
        c.plugin.on_foe_active_cast(foe_cast, True, 0)
        self.assertEqual(c.d.members[1].hp, 120)
        self.assertEqual(c.d.members[2].hp, 250)

        # 3933 后手 PP 回复减半（向上取整）
        c2 = _make_cast('烁戟锡拉', (3931, 3933, 3932, 2680), sid_idx=1, first=False)
        c2.l['zhanlan_watch'] = c2.turn + 2
        c2.l['zhanlan_rec'] = 0
        c2.g.selected[1] = 0
        c2.g.first = 0
        c2.plugin.on_order(c2.g, 0, 0, c2.u, c2.p, c2.m)
        c2.enemy[0] = 0
        c2.g.change_pp(1, 3, slots=[0])
        self.assertEqual(c2.enemy[0], 1)  # 3 // 2 = 1（减半部分向上取整）

        # 血脉溺海秘法：首格克制但本次未克制时追 30% 威伤固伤（上限 200）
        c3 = _make_cast('烁戟锡拉', (3931, 3933, 3932, 3934), sid_idx=2)
        c3.l['_xila_slot0_eff_after'] = True
        c3.out['effective'] = False
        c3.output = 500
        foe_hp3 = c3.v.hp
        c3.plugin.on_cast_after(c3)
        self.assertEqual(foe_hp3 - c3.v.hp, 150)

        # 3934 先手 +2 使用后清零
        c4 = _make_cast('烁戟锡拉', (3931, 3933, 3932, 3934), sid_idx=3, first=True)
        c4.m['shenying_prio_bonus'] = 2
        c4.plugin.on_skill(c4, 3934)
        self.assertEqual(c4.m.get('shenying_prio_bonus', 0), 0)

    # ---- 3374 拂影游侠 ----
    def test_fuying_ranger_3837_miss_certain(self):
        c = _make_cast('拂影游侠', (3836, 3837, 3838, 3839), sid_idx=1)
        c.m['yang'] = 2
        c.m['yin'] = 0
        c.plugin.on_cast_miss(c)
        self.assertTrue(c.l.get('qiankun_next_up30'))

        c2 = _make_cast('拂影游侠', (3836, 3837, 3838, 3839), sid_idx=1)
        c2.m['yang'] = 0
        c2.m['yin'] = 2
        c2.plugin.on_cast_miss(c2)
        self.assertTrue(c2.l.get('qiankun_next_fixed120'))

    # ---- 3432 姝绒 ----
    def test_shurong_unawake_passive_and_full_frame(self):
        c = _make_cast('姝绒', (3968, 3969, 3970, 3971), sid_idx=0, awake=False)
        c.l['paper'] = 10
        c.u.hp = 100
        c.plugin.on_cast_passive(c)
        self.assertEqual(c.l['paper'], 10)
        self.assertEqual(c.u.hp, 100)

        # 未满幅不消耗残影（确认误报跳过）
        c2 = _make_cast('姝绒', (3968, 3969, 3970, 3971), sid_idx=2, awake=True)
        c2.m['full_frame'] = False
        c2.m['blur_photos'] = 2
        pw = c2.plugin.on_attack_power(c2, 100)
        self.assertEqual(pw, 100)
        self.assertEqual(c2.m['blur_photos'], 2)

    # ---- 3171 硕果格兰 ----
    def test_shuoguo_gelan_all_fixes(self):
        # 2906 乱花迷眼：同时有异常与负面时仅转换 1 项
        c = _make_cast('硕果格兰', (3263, 3264, 3265, 2906), sid_idx=3)
        c.v.ticks['中毒'] = 1
        c.v.change('防御', -2, force=True)
        c.plugin.skill_2906(c)
        st_changed = '中毒' not in c.v.ticks
        neg_changed = c.v.stages.get('防御', 0) != -2
        self.assertNotEqual(st_changed, neg_changed)

        # 3264 夏木阴阴：换下 / 阵亡清空敌方 next_status='寄生'
        c2 = _make_cast('硕果格兰', (3263, 3264, 3265, 3266), sid_idx=1)
        c2.l['xiamu_parasite'] = c2.turn + 4
        c2.d.next_status = '寄生'
        c2.plugin.on_exit(c2.g, 0, 0, c2.p, c2.m)
        self.assertEqual(c2.d.next_status, '')

        c2.d.next_status = '寄生'
        c2.plugin.on_ko(c2.g, 0, 0, c2.p, c2.m, lambda *a, **kw: None)
        self.assertEqual(c2.d.next_status, '')

    # ---- 3368 荷裳仙灵 ----
    def test_heshang_xianling_all_fixes(self):
        c = _make_cast('荷裳仙灵', (3820, 3821, 3822, 1632), sid_idx=1)
        self.assertNotIn(1632, c.plugin.self_target_skills)

        # 3821 仅免疫对手后手施加的非掉血异常
        c.l['shuip_imm_turn'] = c.turn
        c.g.first = 0
        c.g._status_source = 1
        self.assertTrue(c.plugin.is_immune(c.g, 0, c.p, c.m, '恐惧'))
        c.g.first = 1
        self.assertFalse(c.plugin.is_immune(c.g, 0, c.p, c.m, '恐惧'))

        # 3821 先手值记录任意一方换下失效
        c.g.selected[1] = 0
        c.plugin.on_skill(c, 3821)
        self.assertIn('shuip_rec_prio', c.l)
        self.assertNotIn('shuip_rec_prio', c.m)
        c.plugin.on_foe_exit(c.g, 0, 1, 0, c.p, c.m)
        self.assertNotIn('shuip_rec_prio', c.l)


if __name__ == '__main__':
    unittest.main()
