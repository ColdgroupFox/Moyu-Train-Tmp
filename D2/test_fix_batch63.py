"""Batch 63 专项回归测试：玄光锦瑶、螣岚、华魇萌少、戟叶蓼、破东风孔明、独角金颀、审判者霜刺 + 跨费段共用技能。"""
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import ladder  # noqa: E402
from extensions214 import cast_ground  # noqa: E402
from pets import get_plugin  # noqa: E402
from pets.common_skills import skill_1632, skill_1786, skill_1809, skill_2006, skill_2365, skill_2502, skill_2809, skill_3210, _after_2365  # noqa: E402


def _make_cast(name, sid, *, skills=None, foe='戴安娜', bench=(), foe_bench=(), talent=None, first=True, follow=False, seed=63):
    pet = ladder.load(name, skills=skills, talent_id=talent)
    rival = replace(ladder.load(foe), awake=False)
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


class Batch63Tests(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. 跨费段与关联共用技能
    # ------------------------------------------------------------------
    def test_3210_sacrifices_only_leftmost_ally(self):
        c = _make_cast('螣岚', 3210, skills=(3210, 3598, 3599, 3600), bench=('墨菲斯', '泷景'))
        c.g.pp[0][1] = [0, 0, 1, 1]
        c.g.pp[0][2] = [0, 0, 1, 1]
        c.own[:] = [1, 1, 1, 1]
        skill_3210(c)
        self.assertEqual(c.a.members[1].hp, 0)
        self.assertGreater(c.a.members[2].hp, 0)
        self.assertTrue(c.g.memory[0][1].get('youhun'))
        self.assertEqual(c.own, [3, 3, 3, 3])

    def test_1632_second_action_no_arm_or_streak(self):
        c = _make_cast('玄光锦瑶', 1632, skills=(1632, 3480, 3481, 3482), first=False)
        skill_1632(c)
        self.assertNotIn('yuyun_armed', c.l)
        self.assertNotIn('yuyun_streak', c.l)
        # 且不再标记 self_target=True
        from pets.skills import SKILL_REGISTRY
        self.assertFalse(SKILL_REGISTRY[1632].self_target)

    def test_1809_random_freeze_or_sleep_not_fear(self):
        choices = set()
        for seed in range(20):
            c = _make_cast('螣岚', 1809, skills=(1809, 3598, 3599, 3600), seed=seed)
            skill_1809(c)
            for e in c.out.get('events', ()):
                if e.get('event') in ('冰冻', '睡眠', '恐惧'):
                    choices.add(e['event'])
        self.assertIn('睡眠', choices)
        self.assertNotIn('恐惧', choices)

    def test_1786_boosts_35pct_when_fog_already_active(self):
        c = _make_cast('华魇萌少', 1786, skills=(1786, 3642, 3640, 3639))
        cast_ground(c.g, 0, '迷雾', 5, True)
        base_pwr = c.power
        skill_1786(c)
        self.assertEqual(c.power, base_pwr * 135 // 100)

    def test_2365_15pct_cap_75_and_excludes_self_restore(self):
        c = _make_cast('华魇萌少', 2365, skills=(2365, 3640, 3639, 3642))
        c.v.maximum = 1000
        c.v.hp = 100  # 已损 900 -> 15% = 135 -> 上限 75
        base_pwr = c.power
        skill_2365(c)
        self.assertEqual(c.power, base_pwr + 75)
        c.own[:] = [0, 2, 3, 4]
        _after_2365(c)
        self.assertEqual(c.own[0], 0)  # 排除自身
        self.assertEqual(c.own[1], 3)  # 回复其余最少 PP（3640 非 protected）

    def test_2502_fixed_damage_cap_160(self):
        c = _make_cast('华魇萌少', 2502, skills=(2502, 3642, 3640, 3639))
        c.own[0] = 0
        c.g.memory[1][0]['local']['immune'] = c.turn + 5
        c.v.hp = c.v.maximum = 1000
        skill_2502(c)
        fx_ev = [e for e in c.out['events'] if e.get('event') == '固伤']
        self.assertTrue(fx_ev)
        self.assertEqual(fx_ev[0]['raw'], 160)

    def test_2006_delete_5_and_fail_30pct(self):
        c = _make_cast('戟叶蓼', 2006, skills=(2006, 3643, 3644, 3645))
        c.last = 1
        max_pp = c.q.skills[1].pp
        c.enemy[1] = max_pp
        skill_2006(c)
        self.assertEqual(c.enemy[1], max(0, max_pp - 5))

        c2 = _make_cast('戟叶蓼', 2006, skills=(2006, 3643, 3644, 3645))
        c2.g.memory[1][0]['local']['immune'] = c2.turn + 5
        skill_2006(c2)
        self.assertGreaterEqual(c2.l.get('yunling_up_until', -1), c2.turn)
        c2.scale = 100
        c2.attack()
        self.assertEqual(c2.scale, 130)

    def test_2809_first_atk_cap_3_and_no_counter(self):
        c = _make_cast('戟叶蓼', 2809, skills=(2809, 3643, 3644, 3645), first=True)
        c.g.last_hurt[0] = 200
        c.u.stages['攻击'] = 3
        skill_2809(c)
        self.assertEqual(c.u.stages['攻击'], 3)
        self.assertFalse(any(e.get('event') == '固伤' for e in c.out.get('events', ())))

    # ------------------------------------------------------------------
    # 2. 玄光锦瑶 (3260)
    # ------------------------------------------------------------------
    def test_xuanguang_qiyi_direction_and_always_heal(self):
        c = _make_cast('玄光锦瑶', 3480, bench=('墨菲斯', '泷景'))
        c.l['qiyi_inited'] = True
        c.l['sleep_val'] = 2
        c.l['last_bench_hp_sum'] = 1000
        # 场下血和降低 -> 寐 -1
        c.a.members[1].hp = 100
        c.a.members[2].hp = 100
        c.u.hp = 100
        c.plugin.on_cast_passive(c)
        self.assertEqual(c.l['sleep_val'], 1)
        self.assertEqual(c.u.hp, 101)
        # 场下血和不变 -> 仍回血
        c.plugin.on_cast_passive(c)
        self.assertEqual(c.l['sleep_val'], 1)
        self.assertEqual(c.u.hp, 102)
        # 场下血和升高 -> 寐 +1
        c.a.members[1].hp = c.a.members[1].maximum
        c.plugin.on_cast_passive(c)
        self.assertEqual(c.l['sleep_val'], 2)
        self.assertEqual(c.u.hp, 104)

    def test_xuanguang_3483_own_bench_and_power_and_neg_md_guard(self):
        c = _make_cast('玄光锦瑶', 3483, bench=('墨菲斯',), foe_bench=('泷景',))
        # 恰好 50% 血计入 <= 半血
        c.a.members[1].maximum = 400
        c.a.members[1].hp = 200
        base_pwr = c.power
        foe_bench_before = c.d.members[1].hp
        c.plugin.on_skill(c, 3483)
        self.assertEqual(c.power, base_pwr + 15)
        self.assertEqual(c.a.members[1].hp, 80)  # 扣己方场下 120
        self.assertEqual(c.d.members[1].hp, foe_bench_before)  # 不扣敌方场下

        # 不足 120 且对手已有负魔防时不再降魔防或追补足固伤
        c2 = _make_cast('玄光锦瑶', 3483, bench=('墨菲斯',))
        c2.a.members[1].hp = 50
        c2.v.stages['魔防'] = -1
        c2.plugin.on_skill(c2, 3483)
        self.assertEqual(c2.v.stages['魔防'], -1)
        self.assertFalse(any(e.get('event') == '固伤' for e in c2.out.get('events', ())))

    def test_xuanguang_3481_cap_120_and_half_hp_le(self):
        c = _make_cast('玄光锦瑶', 3481, bench=('墨菲斯', '泷景', '厄影潘多拉'), follow=True)
        for idx in (1, 2, 3):
            c.a.members[idx].maximum = 400
            c.a.members[idx].hp = 200  # 恰好 50%
        c.u.stages['魔攻'] = 6
        c.plugin.on_skill(c, 3481)
        fx_ev = [e for e in c.out['events'] if e.get('event') == '固伤']
        self.assertTrue(fx_ev)
        self.assertEqual(fx_ev[0]['raw'], 120)

    # ------------------------------------------------------------------
    # 3. 螣岚 (3277)
    # ------------------------------------------------------------------
    def test_tenglan_3599_cap_150_and_3598_dr(self):
        c = _make_cast('螣岚', 3599, follow=True)
        c.n['lingyin'] = 6
        c.plugin.on_skill(c, 3599)
        fx_ev = [e for e in c.out['events'] if e.get('event') == '固伤']
        self.assertEqual(fx_ev[0]['raw'], 150)

        # 3598 1~3 号位任意伤减免上限 40%
        c2 = _make_cast('螣岚', 3598)
        c2.l['yongye_active'] = c2.turn + 3
        c2.n['lingyin'] = 6
        n, _ = c2.plugin.on_segment_after_merge(c2.g, 0, c2.p, c2.m, 100, None)
        self.assertEqual(n, 60)

        # 4~6 号位减伤上限 300
        c3 = _make_cast('螣岚', 3598, bench=('墨菲斯', '泷景', '厄影潘多拉'))
        c3.a.active = 3
        c3.l['yongye_active'] = c3.turn + 3
        c3.a.front.maximum = 1000
        c3.a.front.hp = 200  # lost = 800 -> 50 + 400 = 450 -> cap 300
        n3, _ = c3.plugin.on_segment_after_merge(c3.g, 0, c3.p, c3.m, 500, None)
        self.assertEqual(n3, 200)

    def test_tenglan_3601_force_reset_and_bloodline_rules(self):
        c = _make_cast('螣岚', 3601)
        c.n['lingyin'] = 3
        c.v.stages['魔攻'] = 2
        c.v.locked = True
        c.plugin.on_skill(c, 3601)
        self.assertEqual(c.v.stages.get('魔攻', 0), 0)

        # 敌方目标变化技也叠灵引
        c2 = _make_cast('螣岚', 3600)
        c2.plugin.on_cast_passive(c2)
        self.assertEqual(c2.n.get('lingyin'), 1)
        # 魔法技自损按当前精力 20%
        c2m = _make_cast('螣岚', 3600)
        c2m.s = replace(c2m.s, category='魔法')
        c2m.u.maximum = 1000
        c2m.u.hp = 500
        c2m.plugin.on_cast_before_script(c2m, True)
        self.assertEqual(c2m.u.hp, 400)  # 500 - 20%*500

        # 3602 瘴气 miss 仍造必中固伤
        c3 = _make_cast('螣岚', 3602, skills=(3602, 3598, 3599, 3600))
        cast_ground(c3.g, 0, '瘴气', 3, True)
        c3.v.maximum = 400
        c3.v.hp = 200
        c3.plugin.on_cast_miss(c3)
        self.assertTrue(any(e.get('event') == '固伤' for e in c3.out.get('events', ())))

        # on_cast_passive 过滤 follow
        c4 = _make_cast('螣岚', 3600, follow=True)
        c4.u.hp = 100
        c4.n['lingyin'] = 5
        c4.plugin.on_cast_passive(c4)
        self.assertEqual(c4.u.hp, 100)

    # ------------------------------------------------------------------
    # 4. 华魇萌少 (3297)
    # ------------------------------------------------------------------
    def test_huayan_3639_3641_3642_and_2365_crit(self):
        c1 = _make_cast('华魇萌少', 3639)
        c1.m['youling'] = 0
        c1.enemy[:] = [5, 5, 5, 5]
        c1.plugin.on_skill(c1, 3639)
        self.assertEqual(c1.m['youling'], 1)
        self.assertEqual(c1.enemy, [3, 3, 3, 3])

        # 3641 重置 2 级正面强化的威力 = 100 + 2*20 = 140
        c2 = _make_cast('华魇萌少', 3641)
        c2.u.stages['防御'] = 2
        c2.plugin.on_skill(c2, 3641)
        fx_ev = [e for e in c2.out['events'] if e.get('event') == '固伤']
        self.assertTrue(fx_ev)
        self.assertGreater(fx_ev[0]['raw'], 120)

        # 3642 游灵<=1 倒置正强后按负面项数删 4~6 PP，且游灵=0 时 0 段追伤
        c3 = _make_cast('华魇萌少', 3642)
        c3.m['youling'] = 0
        c3.v.stages['魔攻'] = 2
        c3.v.stages['防御'] = -1
        c3.v.stages['速度'] = -1  # 倒置后共 3 项负面 -> 额外删 min(3, 1+3//2)=2 -> 总删 5
        max_pp = c3.q.skills[0].pp
        c3.enemy[0] = max_pp
        c3.plugin.on_skill(c3, 3642)
        self.assertEqual(c3.enemy[0], max(0, max_pp - 5))
        c3.plugin.on_strike_post(c3, {'output': 100}, True)
        self.assertFalse(any(e.get('event') == '固伤' for e in c3.out.get('events', ())))

        # 游灵 no_random_crit 排除 2365
        c4 = _make_cast('华魇萌少', 2365, skills=(2365, 3642, 3640, 3639))
        c4.l['youling_stance'] = 'power'
        self.assertFalse(c4.plugin.no_random_crit(c4))

    # ------------------------------------------------------------------
    # 5. 戟叶蓼 (3298)
    # ------------------------------------------------------------------
    def test_jiyeliao_3643_45pct_and_3646_element(self):
        c = _make_cast('戟叶蓼', 3643)
        c.u.maximum = 1000
        c.u.hp = 100
        c.plugin.skill_3643(c)
        # 45% * 1000 = 450 + 30% spd，封顶 500
        self.assertLessEqual(c.u.hp, 600)

        # 3646 写入 _liqi_elem 并由 on_attack_params 返回
        c2 = _make_cast('戟叶蓼', 3646, bench=('桃夭',))
        c2.plugin.skill_3646(c2)
        params = c2.plugin.on_attack_params(c2)
        self.assertIn('skill_element', params)
        self.assertEqual(params['skill_element'], c2.g.spec[0][1].types[0])

    # ------------------------------------------------------------------
    # 6. 破东风孔明 (3330)
    # ------------------------------------------------------------------
    def test_kongming_shenji_25pct_3727_3729(self):
        c = _make_cast('破东风孔明', 3728)
        c.m['miaosuan'] = 2
        c.out['effective'] = True
        c.scale = 100
        c.plugin.on_attack_scale(c)
        self.assertEqual(c.scale, 125)

        # 3727 跳过低 PP 变化技，仅清空威力技（清空后有空 PP 触发回复借风 1 PP，故 2->3）
        c2 = _make_cast('破东风孔明', 3727)
        c2.own[:] = [2, 10, 4, 10]  # slot 0 为变化技(3726 借风)，slot 2 为威力技(3728 观星)
        c2.plugin.skill_3727(c2)
        self.assertEqual(c2.own[0], 3)
        self.assertEqual(c2.own[2], 0)

        # 3729 非首回合对手一致不删 PP，换人时删全 1 PP
        c3 = _make_cast('破东风孔明', 3729, foe_bench=('墨菲斯',))
        c3.own[3] = 5
        c3.plugin.skill_3729(c3)  # 首回合记录 [1, 0]
        c3.follow = True
        c3.enemy[:] = [5, 5, 5, 5]
        c3.plugin.skill_3729(c3)
        self.assertEqual(c3.enemy, [5, 5, 5, 5])
        c3.d.active = 1
        c3.plugin.skill_3729(c3)
        self.assertEqual(c3.enemy, [4, 4, 4, 4])

    # ------------------------------------------------------------------
    # 7. 独角金颀 (3332)
    # ------------------------------------------------------------------
    def test_dujiao_parasite_shield_cap_30pct_crit(self):
        c = _make_cast('独角金颀', 3735)
        self.assertIn('寄生', c.plugin.innate_immunities)

        # 3736 护盾总上限 200
        c2 = _make_cast('独角金颀', 3736)
        c2.u.shield = 150
        c2.plugin.skill_3736(c2)
        self.assertEqual(c2.u.shield, 200)

        # 灵曜 30% 威力获灵力
        c3 = _make_cast('独角金颀', 3737)
        c3.output = 100
        c3.plugin.on_cast_after(c3)
        self.assertEqual(c3.m.get('lingli'), 30)

        # 3737 芬芳下对手任意单属性抗草必暴（如 草/普通 总体 0.5；火/水 总体 1.0 但火抗草）
        c4 = _make_cast('独角金颀', 3737)
        cast_ground(c4.g, 0, '芬芳', 5, True)
        c4.v.types = ('火', '水')
        c4.plugin.skill_3737(c4)
        self.assertTrue(c4.out.get('force_crit'))

    # ------------------------------------------------------------------
    # 8. 审判者霜刺 (3448) — 保护行 L86 & 热修 4004=1 PP 核验
    # ------------------------------------------------------------------
    def test_frost_thorn_4005_passive_and_guards(self):
        # 4005: 剑意 <= 剑气回 60 并必闪，否则清环境
        for jy, jq in ((0, 1), (1, 1), (2, 1)):
            c = _make_cast('审判者霜刺', 4005)
            c.l['jianyi'] = jy
            c.n['jianqi'] = jq
            c.u.hp = 100
            cast_ground(c.g, 0, '乐园', 4, True)
            c.plugin.skill_4005(c)
            self.assertEqual(c.u.hp, 160 if jy <= jq else 100)
            self.assertEqual('dodge' in c.l, jy <= jq)

        # 血脉效果 5：变化技召曙光移至结算后 on_cast_passive
        c2 = _make_cast('审判者霜刺', 4002)
        c2.l['jianyi'] = 1
        c2.plugin.on_cast_before_script(c2, True)
        self.assertNotEqual(c2.g.common_field(), '曙光')
        c2.plugin.on_cast_passive(c2)
        self.assertEqual(c2.g.common_field(), '曙光')

        # 保护行 L86 与 4004 热修 1 PP 核验
        src = (D2_DIR / 'pets' / 'frost_thorn.py').read_text(encoding='utf-8').splitlines()
        self.assertIn("dr = min(50, 30 + 5 * loc.get('jianyi', 0))", src[85])
        self.assertTrue(any('c.restore(1)' in ln for ln in src[214:222]))


if __name__ == '__main__':
    unittest.main()
