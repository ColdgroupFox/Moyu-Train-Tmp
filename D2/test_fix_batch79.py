"""Batch 79 专项回归测试：单视角实机录像高置信差异根因修复。"""
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import ladder  # noqa: E402
import replay_diff_audit as rda  # noqa: E402
from pets.longjing import LongjingPlugin  # noqa: E402


def _make_cast(name, sid, *, skills=None, foe='戴安娜', bench=(), foe_bench=(), talent=None, first=True, follow=False, seed=79, foe_awake=False):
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


class Batch79Tests(unittest.TestCase):
    # 1. 姝绒 3971 茄子：续段回合不再回复其他技能 1 PP
    def test_shurong_3971_follow_does_not_restore_pp(self):
        c_act = _make_cast('姝绒', 3971, skills=(3968, 3969, 3970, 3971), follow=False)
        c_act.own[:] = [2, 2, 2, 5]
        c_act.plugin.skill_3971(c_act)
        self.assertEqual(c_act.own, [3, 3, 3, 5])

        c_fol = _make_cast('姝绒', 3971, skills=(3968, 3969, 3970, 3971), follow=True)
        c_fol.own[:] = [2, 2, 2, 5]
        c_fol.plugin.skill_3971(c_fol)
        self.assertEqual(c_fol.own, [2, 2, 2, 5])

    # 2. 螣岚 3602 灵蛇噬：空槽 >= 2 时先回空槽+1，再回其他当前非空槽+1
    def test_tenglan_3602_empty_slots_restore(self):
        # 仅 1 个空槽：只回空槽 +1
        c1 = _make_cast('螣岚', 3602, skills=(3600, 3598, 3601, 3602))
        c1.own[:] = [0, 2, 5, 4]
        c1.plugin.on_skill(c1, 3602)
        self.assertEqual(c1.own, [1, 2, 5, 4])

        # 2 个空槽且本技能非空（复刻 M4 R72/75）：空槽合计 +2，其他非空 +1，本技能不 +1
        c2 = _make_cast('螣岚', 3602, skills=(3600, 3598, 3601, 3602))
        c2.own[:] = [0, 0, 10, 7]
        c2.plugin.on_skill(c2, 3602)
        self.assertEqual(c2.own, [2, 2, 11, 7])

        # 2 个空槽且包含本技能（复刻 M5 R14）：空槽(含本技)均 +1，其他空槽再 +1 = +2，其他非空 +1，本技仅 +1
        c3 = _make_cast('螣岚', 3602, skills=(3600, 3598, 3601, 3602))
        c3.own[:] = [3, 0, 4, 0]
        c3.plugin.on_skill(c3, 3602)
        self.assertEqual(c3.own, [4, 2, 5, 1])

    # 3. 螣岚 链灵引：+1 灵引移至 on_cast_passive（结算后、真实回血前）
    def test_tenglan_lingyin_timing_after_skill(self):
        # 3601 魔龙斩：4 层灵引不触发 5 层降防；结算消耗一半剩 2 层，on_cast_passive 再 +1 变 3 且真回 3
        c = _make_cast('螣岚', 3601, skills=(3600, 3598, 3601, 3602))
        c.n['lingyin'] = 4
        c.v.stages['防御'] = 0
        c.plugin.on_cast_before_script(c, True)
        self.assertEqual(c.n['lingyin'], 4)
        c.plugin.on_skill(c, 3601)
        self.assertEqual(c.v.stages.get('防御', 0), 0)
        c.plugin.on_cast_after(c)
        self.assertEqual(c.n['lingyin'], 2)
        c.u.hp = 100
        c.plugin.on_cast_passive(c)
        self.assertEqual(c.n['lingyin'], 3)
        self.assertEqual(c.u.hp, 103)

        # 3601：2 层灵引不触发 3 层全重置正面（仅触发自身降敌一半正面强化 2->1）
        c2 = _make_cast('螣岚', 3601, skills=(3600, 3598, 3601, 3602))
        c2.n['lingyin'] = 2
        c2.v.stages['魔攻'] = 2
        c2.plugin.on_cast_before_script(c2, True)
        c2.plugin.on_skill(c2, 3601)
        self.assertEqual(c2.v.stages.get('魔攻', 0), 1)

        # 3602：2 层灵引且己血>敌血时，不因血脉提前+1灵引而触发 3 层回 100 血
        c3 = _make_cast('螣岚', 3602, skills=(3600, 3598, 3601, 3602))
        c3.n['lingyin'] = 2
        c3.u.hp = 100
        c3.v.hp = 50
        c3.plugin.on_cast_before_script(c3, True)
        c3.plugin.on_skill(c3, 3602)
        self.assertEqual(c3.n['lingyin'], 2)
        self.assertEqual(c3.u.hp, 80)  # 仅扣除魔法技 20% 自损，未触发 3 灵引回 100 血

    # 4. 凌羽圣翼王 2573 重明万方：混乱成功回 3 PP 跳过免回技能 1565 与 2483
    def test_wing_king_2573_skips_1565_and_2483(self):
        c = _make_cast('凌羽圣翼王', 2573, skills=(2571, 2573, 2483, 1565))
        c.own[:] = [1, 5, 1, 0]
        c.plugin.skill_2573(c)
        self.assertEqual(c.own[0], 4)  # 2571 正常 +3
        self.assertEqual(c.own[2], 1)  # 2483 不回
        self.assertEqual(c.own[3], 0)  # 1565 不回

    # 5. 雾影灵仙 3633 浪涌虹流 & replay_diff_audit 白名单 3294:(6,71)
    def test_wuying_3633_mdef_drop_and_bloodline_whitelist(self):
        # 无护盾仅重置敌方 魔攻+1 -> 不强制降魔防
        c1 = _make_cast('雾影灵仙', 3633, skills=(3634, 3631, 3632, 3633))
        c1.u.shield = 0
        c1.v.stages['魔攻'] = 1
        c1.plugin.skill_3633(c1)
        self.assertEqual(c1.v.stages.get('魔攻', 0), 0)
        self.assertEqual(c1.v.stages.get('魔防', 0), 0)

        # 无护盾重置敌方正面防御 -> 强制降 1 魔防
        c2 = _make_cast('雾影灵仙', 3633, skills=(3634, 3631, 3632, 3633))
        c2.u.shield = 0
        c2.v.stages['防御'] = 1
        c2.plugin.skill_3633(c2)
        self.assertEqual(c2.v.stages.get('防御', 0), 0)
        self.assertEqual(c2.v.stages.get('魔防', 0), -1)

        # 重置负面强化 -> 强制降 1 魔防
        c3 = _make_cast('雾影灵仙', 3633, skills=(3634, 3631, 3632, 3633))
        c3.u.shield = 100
        c3.v.stages['攻击'] = -1
        c3.plugin.skill_3633(c3)
        self.assertEqual(c3.v.stages.get('攻击', 0), 0)
        self.assertEqual(c3.v.stages.get('魔防', 0), -1)

        # replay_diff_audit 开局 blood.id=71 正确识别为 3294->71
        opening = {
            'teams': {
                'self': {'pets': [{'slot': 1, 'id': 3294, 'maxHp': 684, 'blood': {'id': 71, 'level': 1}}]},
                'rival': {'pets': [{'slot': 1, 'id': 2030, 'maxHp': 671, 'blood': {'id': 0, 'level': 0}}]},
            }
        }
        pets_cat = {3294: {'pet_id': 3294, 'pet': '雾影灵仙'}, 2030: {'pet_id': 2030, 'pet': '乾镜双凤'}}
        t_stats = {}
        from collections import Counter
        tc = Counter()
        teams, _ = rda._build_match_rosters([], {}, pets_cat, talent_stats=tc, opening=opening)
        self.assertEqual(teams[0][0].talent_id, 71)
        self.assertEqual(tc['开局:3294->71'], 1)

    # 6. 赑瑞玄龟 3805 甘棠瑶草：先变动速度再判定速度差 >= 2
    def test_xuangui_3805_s_diff_after_speed_change(self):
        # 后手：回合初速度差 1，升敌 1 速后达 2 -> 回 50 血并续段 3 回合（共 4 回合）
        c_late = _make_cast('赑瑞玄龟', 3805, skills=(3807, 3808, 3805, 3806), first=False)
        c_late.u.stages['速度'] = 0
        c_late.v.stages['速度'] = 1
        c_late.u.hp = 100
        c_late.plugin.skill_3805(c_late)
        self.assertEqual(c_late.v.stages['速度'], 2)
        self.assertEqual(c_late.u.hp, 150)
        self.assertEqual(c_late.l.get('follow'), [2, 2, 2])

        # 先手：回合初速度差 1，降己 1 速后达 2 -> 同样回 50 血并续段 3 回合
        c_first = _make_cast('赑瑞玄龟', 3805, skills=(3807, 3808, 3805, 3806), first=True)
        c_first.u.stages['速度'] = -1
        c_first.v.stages['速度'] = 0
        c_first.u.hp = 100
        c_first.plugin.skill_3805(c_first)
        self.assertEqual(c_first.u.stages['速度'], -2)
        self.assertEqual(c_first.u.hp, 150)
        self.assertEqual(c_first.l.get('follow'), [2, 2, 2])

    # 7. 爱丽赛亚 3699 蹁若棄云：主动出招后对对手下一次主动行动扣 1 PP（含免删）
    def test_ailisaiya_3699_consecutive_turns_del_foe_pp(self):
        c = _make_cast('爱丽赛亚', 3699, skills=(3699, 3700, 3701, 216), foe='华魇萌少', foe_awake=True)
        c.g.turn = 1
        c.plugin.skill_3699(c)
        c.plugin.on_cast_after(c)
        self.assertTrue(c.l.get('pianruo_del_foe_armed'))

        # 第 1 回合同回合对手后手出招（免删技能 3642 也能扣） -> 立刻扣 1 PP 并消费 armed
        foe_sk = c.q.skills[0]
        foe_cast_t1 = ladder.Cast(c.g, c.g.battle, 1, foe_sk, False, 0)
        before_t1 = c.g.pp[1][0][0]
        c.plugin.on_foe_active_cast(foe_cast_t1, True, 0)
        self.assertEqual(c.g.pp[1][0][0], before_t1 - 1)
        self.assertFalse(c.l.get('pianruo_del_foe_armed'))

        # 第 2 回合爱丽赛亚后手主动出招 -> 重新挂上 armed，对手第 3 回合出招再扣 1 PP
        c.g.turn = 2
        c_t2 = ladder.Cast(c.g, c.g.battle, 0, c.p.skills[1], False, 1)
        c.plugin.on_cast_after(c_t2)
        self.assertTrue(c.l.get('pianruo_del_foe_armed'))

        c.g.turn = 3
        foe_cast_t3 = ladder.Cast(c.g, c.g.battle, 1, foe_sk, False, 0)
        before_t3 = c.g.pp[1][0][0]
        c.plugin.on_foe_active_cast(foe_cast_t3, True, 0)
        self.assertEqual(c.g.pp[1][0][0], before_t3 - 1)
        self.assertFalse(c.l.get('pianruo_del_foe_armed'))

    # 8. 泷景 3849 满血有效回血 & 灵芽 uses 仅在实际触发强化时累计
    def test_longjing_3849_effective_heal_and_energy_uses(self):
        pl = LongjingPlugin()
        # 满血实际增量 0，但 last_heal_effective = 120 > 80 -> 仅删 1 PP 且不叠盾
        deleted = []
        c = NS(
            key=3849, output=240,
            g=NS(last_heal_effective=120),
            u=NS(shield=0),
            heal=lambda amt: 0,
            delete=lambda n: deleted.append(n),
        )
        pl.on_cast_after(c)
        self.assertEqual(c.u.shield, 0)
        self.assertEqual(deleted, [1])

        # 灵芽 uses：变化技未触发反伤时不累计；3847 未受伤累计；威力技累计；满 4 次清空回 100 血 + 2 PP
        c2 = _make_cast('泷景', 3846, skills=(3846, 3847, 3848, 3849))
        c2.l['energy'] = 2
        c2.l['uses'] = 0
        c2.plugin.on_cast_passive(c2)  # 变化技 3846 不累计 uses
        self.assertEqual(c2.l['uses'], 0)

        # 威力技 3848 累计 2 次
        c_pow = _make_cast('泷景', 3848, skills=(3846, 3847, 3848, 3849))
        c_pow.l['energy'] = 2
        c_pow.l['uses'] = 1
        c_pow.energy = 2
        c_pow.plugin.on_cast_passive(c_pow)
        self.assertEqual(c_pow.l['uses'], 2)

        # 3847 未受伤在 uses=3 时触发第 4 次：叠盾 + 清空 energy/uses + 回 100 血 + 全技 +2 PP
        c_dai = _make_cast('泷景', 3847, skills=(3846, 3847, 3848, 3849))
        c_dai.l['energy'] = 2
        c_dai.l['uses'] = 3
        c_dai.energy = 2
        c_dai.u.hp = 200
        c_dai.g.pp[0][0] = [1, 2, 3, 4]
        c_dai.plugin.skill_3847(c_dai)
        self.assertEqual(c_dai.u.shield, 80)
        self.assertEqual(c_dai.l['energy'], 0)
        self.assertEqual(c_dai.l['uses'], 0)
        self.assertGreater(c_dai.u.hp, 200)
        self.assertEqual(c_dai.g.pp[0][0], [3, 4, 5, 6])

    # 9. 华魇萌少 3641 华光缚灵：读取减伤后 output 而非 fixed_output
    def test_huayan_3641_uses_mitigated_output(self):
        c = _make_cast('华魇萌少', 3641, skills=(3642, 3640, 3639, 3641))
        c.v.shield = 150  # 吸收后 output < 200，但 fixed_output >= 200
        c.u.stages['防御'] = 4
        c.enemy[:] = [5, 5, 5, 5]
        c.plugin.on_skill(c, 3641)
        fx_ev = [e for e in c.out['events'] if e.get('event') == '固伤']
        self.assertTrue(fx_ev)
        self.assertLess(fx_ev[0]['output'], 200)
        self.assertEqual(c.u.stages.get('魔攻', 0), 1)
        self.assertEqual(c.u.stages.get('魔防', 0), 1)
        self.assertEqual(c.enemy, [4, 4, 4, 4])
        self.assertFalse(c.l.get('follow'))


if __name__ == '__main__':
    unittest.main()
