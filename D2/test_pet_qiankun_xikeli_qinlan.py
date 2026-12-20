"""乾坤武圣、希柯莉、琴澜鸣鹤及共用技 3143 觅迹寻踪回归测试。"""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import arena
import ladder
from rules28 import ground
from segments import segment


def _spec(item, **kw):
    return ladder.load(item, **kw) if isinstance(item, str) else item


def _game(left, right, *, seed=19):
    return ladder.LadderGame([[_spec(x) for x in left], [_spec(x) for x in right]], seed=seed)


class QiankunXikeliQinlanTests(unittest.TestCase):
    def test_qiankun_kongxiang_dichen_and_skills(self):
        # 1. 天生免疫恐惧；首次致命伤锁 1 血并免疫本回合该技能后续伤，且赋予当前对手魔障
        g = _game(['乾坤武圣'], [replace(ladder.load(ladder.TEA), awake=False)])
        self.assertEqual(g.apply_status(0, '恐惧', source=1), '免疫')
        res = segment(g, 0, 9999, source=1, power=True)
        self.assertEqual(g.battle.teams[0].front.hp, 1)
        self.assertTrue(res.get('rescued'))
        self.assertTrue(g.memory[1][0].get('mozhang'))

        # 对手陷入魔障时，乾坤威力技必中必暴 +20% 伤、删全技 2 PP、回其他技 1 PP 并退出魔障
        g.battle.teams[0].front.hp = g.battle.teams[0].front.maximum
        g.pp[0][0][0] = 3
        g.step('m2', 'm3')  # 3696 万象云何
        ev = [e for e in g.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertTrue(ev['check']['hit'])
        self.assertTrue(ev['critical'])
        self.assertFalse(g.memory[1][0].get('mozhang'))
        self.assertEqual(g.pp[0][0][0], 4)

        # 2. 3694 涤尘净心：化境 + 自身免驱逐 + 双方无法概率暴击
        g2 = _game(['乾坤武圣'], [replace(ladder.load(ladder.INK), awake=False), ladder.PAN])
        g2.step('m0', 'm0')
        self.assertEqual(g2.fields.environment.active, '化境')
        exp_res = g2.battle.expel(1, 0)
        self.assertTrue(exp_res['immune'])

        # 3. 3194 待势乘时：2 号位对敌前 3 号位追 50% 固伤
        qk_daishi = ladder.load('乾坤武圣', skills=(3694, 3697, 3696, 3194))
        g3 = _game([ladder.PAN, qk_daishi], [replace(ladder.load(ladder.TEA), awake=False), ladder.INK])
        g3.step('s1', 'm3')
        bench_before = g3.battle.teams[1].members[1].hp
        g3.step('m3', 'm3')
        self.assertLess(g3.battle.teams[1].members[1].hp, bench_before)

    def test_xikeli_gongwu_miaowu_and_skills(self):
        # 1. 3615 妙舞凝睇：PP=1 裁虹之姿，PP=2 烬羽之姿；PP=0 上场免控 2 回合；退场赋新队友舞伴
        g = _game(['希柯莉', ladder.PAN], [replace(ladder.load(ladder.TEA), awake=False)])
        g.step('m2', 'm3')  # 3618 裁虹箑影 -> last_dance=3618
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
        g.step('m0', g.legal(1)[0])  # 3615 妙舞凝睇 -> PP 置为 1（裁虹之姿），基础速度 +100
        self.assertEqual(g.pp[0][0][0], 1)
        g.step('s1', g.legal(1)[0])  # 裁虹退场 -> 舞伴(PAN) 获 100 护盾
        self.assertEqual(g.memory[0][0].get('ally_partner'), 1)
        self.assertGreaterEqual(g.battle.teams[0].front.shield, 100)

        # 舞伴主动用威力技 -> 希柯莉 3615 PP=1>0 追 70 固伤并扣 1 PP 归 0
        g.step('m3', g.legal(1)[0])
        self.assertEqual(g.pp[0][0][0], 0)

    def test_qinlan_dual_talents_and_common_3143(self):
        # 1. 98 鹤鸣九皋：天生免睡眠/麻醉/诅咒，首次使用变化技也回全技能 1 PP
        g = _game(['琴澜鸣鹤'], [replace(ladder.load(ladder.TEA), awake=False)])
        for st in ('睡眠', '麻醉', '诅咒'):
            self.assertEqual(g.apply_status(0, st, source=1), '免疫')
        g.pp[0][0][1] = 5
        g.step('m0', 'm3')  # 3497 浮影撷秀
        self.assertEqual(g.pp[0][0][1], 6)
        self.assertEqual(g.fields.weather.active, '阴雨')

        # 2. 57 猎手：上场强置正负面后优势攻(物攻)与速度置 1 级，非首发赋狩猎印记
        ql_hunter = ladder.load('琴澜鸣鹤', talent_id=57, skills=(3497, 3495, 3496, 3143))
        g2 = _game([ladder.PAN, ql_hunter], [replace(ladder.load(ladder.INK), awake=False), ladder.TEA])
        g2.step('s1', 'm0')
        self.assertEqual(g2.battle.teams[0].front.stages.get('攻击'), 1)
        self.assertEqual(g2.battle.teams[0].front.stages.get('速度'), 1)
        self.assertGreaterEqual(g2.memory[1][0]['local'].get('hunt_mark', 0), 1)

        # 3. 共用技 3143 觅迹寻踪：首回合恐惧并打固伤吸血
        g2.step('m3', g2.legal(1)[0])
        self.assertEqual(g2.memory[0][1]['local'].get('miji_slot'), 0)

        # 4. Arena.replay() 确定性一致
        cfg = arena.defaults()
        cfg['teams'][0] = [dict(arena.build('琴澜鸣鹤'), talent_id=57)]
        cfg['teams'][1] = [dict(arena.build(ladder.TEA), awake=False)]
        a = arena.Arena(cfg)
        a.step('m0', 'm3')
        self.assertEqual(arena.Arena.replay(a.record()).observe()['battle'], a.observe()['battle'])

    def test_audit_regressions_qiankun_xikeli_qinlan(self):
        # 1. 乾坤武圣：3697 锁强 1 回合后自动解锁
        g = _game(['乾坤武圣'], [replace(ladder.load(ladder.TEA), awake=False)])
        g.battle.teams[1].front.stages['攻击'] = 1
        g.step('m1', 'm3')  # 3697 般若澄明
        self.assertTrue(g.battle.teams[1].front.locked)
        g.step('m0', 'm3')  # 下一回合结束计时，解锁
        self.assertFalse(g.battle.teams[1].front.locked)

        # 2. 希柯莉：3617 莲步生花仅自身已有 +3 魔攻时威力后重置并连发 3 回合
        xk = ladder.load('希柯莉', skills=(3615, 3616, 3617, 3618))
        g2 = _game([xk], [replace(ladder.load(ladder.TEA), awake=False)])
        g2.battle.teams[0].front.stages['魔攻'] = 3
        g2.step('m2', 'm3')
        self.assertEqual(g2.memory[0][0]['local'].get('lianbu_reset_ma'), 3)
        self.assertEqual(g2.memory[0][0]['local'].get('follow', []).count(2), 3)

        # 3. 琴澜鸣鹤：3494 扬灵翩仙强置敌正面后触发强置速度与 4 回合免负面
        g3 = _game(['琴澜鸣鹤'], [replace(ladder.load(ladder.TEA), awake=False)])
        g3.battle.teams[0].front.stages['速度'] = 2
        g3.battle.teams[1].front.stages['攻击'] = 2
        g3.step('m3', 'm3')  # 3494 扬灵翩仙
        self.assertEqual(g3.battle.teams[0].front.stages.get('速度', 0), 0)
        self.assertGreaterEqual(g3.memory[0][0]['local'].get('negative', -1), g3.turn)

        # 4. 琴澜鸣鹤：3497 变化技后即使 awake=False 也按敌狩猎印记真实回血
        ql_unawake = replace(ladder.load('琴澜鸣鹤'), awake=False)
        g4 = _game([ql_unawake], [replace(ladder.load(ladder.TEA), awake=False)])
        g4.memory[1][0]['local']['hunt_mark'] = 5
        g4.battle.teams[0].front.hp = 100
        g4.step('m0', 'm3')
        self.assertGreater(g4.battle.teams[0].front.hp, 100)
