"""Batch 44 专项单测：覆盖 5/4 费双视角实机录包挖出的 6 处真 Bug 与 2 处审计修复。"""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ladder
import replay_diff_audit as rda


def _game(left, right, *, seed=11):
    return ladder.LadderGame(
        [[ladder.load(n) if isinstance(n, str) else n for n in row] for row in (left, right)],
        seed=seed,
    )


class FixBatch44Tests(unittest.TestCase):
    def test_cynthia_merged_on_before_power_hit(self):
        # 星临苏物非芬芳下威力前应 +1 魔攻，同时不丢失 hanying_ignore_def 武装
        g = _game(['弥迹辛西娅'], [replace(ladder.load(ladder.PAN), awake=False)])
        g.step('m1', 'm3')  # 3490 星临苏物
        g.memory[0][0]['local']['hanying_ignore_def'] = True
        g.step('m3', 'm3')  # 3493 皓彩泽芳（非芬芳）
        self.assertGreaterEqual(g.battle.teams[0].front.stages.get('魔攻', 0), 1)
        self.assertNotIn('hanying_ignore_def', g.memory[0][0]['local'])

    def test_nogpele_jindeng_base_magic_plus_one_without_status(self):
        # 2686 金灯烛夜在自身无任何异常/负面时仍提供基础 +1 魔攻，且不触发必闪
        nog = ladder.load('诺格佩勒', skills=(2682, 2683, 2684, 2686))
        g = _game([nog], [replace(ladder.load(ladder.PAN), awake=False)])
        g.step('m3', 'm3')
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻', 0), 1)
        self.assertNotIn('dodge', g.memory[0][0]['local'])

    def test_nogpele_sanity_deducted_after_skill_script(self):
        # 理智为 1 时使用 2684 若木凰仪恐惧免疫的伊瑟拉，当回合仍按非狂暴结算，回合结束后才扣至 0
        g = _game(['诺格佩勒'], ['伊瑟拉'])
        g.pp[0][0][0] = 1
        g.pp[0][0][1] = 4  # 2683
        g.pp[0][0][2] = 9  # 2684
        g.pp[0][0][3] = 11  # 2685（最前非保护未满槽，非狂暴应回此槽）
        g.step('m2', 'm3')
        self.assertEqual(g.pp[0][0][0], 0)   # 结算后扣理智 1 -> 0
        self.assertEqual(g.pp[0][0][1], 6)   # 非狂暴仅回最前未满槽 2683 +2 PP (4 -> 6)
        self.assertEqual(g.pp[0][0][2], 8)   # 仅自身消耗 1 PP (9 -> 8)

    def test_ysera_yinxin_resets_both_atk_and_spa(self):
        # 2600 银心威力伤害后应同时重置 '攻击' 与 '魔攻' 正面强化
        g = _game(['伊瑟拉'], ['诺格佩勒'])
        g.battle.teams[0].front.stages['攻击'] = 1
        g.battle.teams[0].front.stages['魔攻'] = 1
        g.step('m2', 'm0')
        self.assertEqual(g.battle.teams[0].front.stages.get('攻击', 0), 0)
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻', 0), 0)

    def test_dawn_zhuoxia_vs_shadow_dragon_shalu_no_counter(self):
        # 破晓凯瑞尔 2106 灼霞面对戮影龙皇 2970 杀戮律动后手闪避时 display_miss=True 且不触发命中反制
        g = _game(['戮影龙皇'], ['破晓凯瑞尔'])
        before_dawn_pp = list(g.pp[1][0])
        before_sd_pp = list(g.pp[0][0])
        g.step('m1', 'm2')
        self.assertEqual(before_dawn_pp[2] - g.pp[1][0][2], 1)  # 灼霞仅自身消耗 1 PP
        self.assertEqual(before_sd_pp[0] - g.pp[0][0][0], 2)    # 仅被灼霞删 2 PP，戮影未因反制额外 +1 PP

    def test_enhanced_field_no_extra_pp_after_nogpele_exits(self):
        # 诺格佩勒退场后，场上残留的加强暴晒不再额外扣 PP
        g = _game(['诺格佩勒', ladder.INK], [replace(ladder.load(ladder.PAN), awake=False)])
        g.step('m2', 'm0')  # 召加强暴晒
        g.step('s1', 'm0')  # 诺格佩勒退场
        before_foe_pp = g.pp[1][0][3]
        g.step('m0', 'm3')
        self.assertEqual(before_foe_pp - g.pp[1][0][3], 1)

    def test_replay_diff_audit_mirage_mapping(self):
        self.assertEqual(rda._WEATHER_ID_TO_FIELD.get(19), '海市蜃楼')

    def test_bahamut_muri_checks_pre_cast_gangqi_layers(self):
        # 巴哈姆特（寸劲）第 2 次非同系攻击用 3271 沐日逐光刚打入第 1 层罡气时，当回合不回 3270 PP；下回合才回
        baha = ladder.load('巴哈姆特', skills=(3270, 3271, 3268, 3267), talent_id=79)
        g = _game([baha], ['海芙约忒'])
        g.step('m0', 'm0')  # 第 1 次非同系攻击（飞霰流虹），attack_counts=1, layers=0
        g.pp[0][0][0] = 7
        g.step('m1', 'm0')  # 第 2 次非同系攻击（沐日逐光），当回合刚打入第 1 层罡气
        self.assertEqual(g.pp[0][0][0], 7)
        g.step('m1', 'm0')  # 再次使用沐日逐光（出招前已有 1 层罡气），此时回复 3270 1 PP
        self.assertEqual(g.pp[0][0][0], 8)

    def test_chenxi_hongjing_extra_pp_bound_to_hit_target(self):
        # R1 晨曦凯露儿 2332 无天气命中辉月土王(0号)，R2 对手换上塞勒姆(1号)，R3 塞勒姆只消耗 1 PP
        cx = ladder.load('晨曦凯露儿', skills=(2331, 2330, 2332, 2333))
        foe0 = ladder.load('辉月土王')
        foe1 = ladder.load('塞勒姆', skills=(3814, 3812, 3813, 3810))
        g = _game([cx], [foe0, foe1])
        g.step('m2', 'm0')  # R1: 红镜灼炎命中辉月土王
        g.step('m1', 's1')  # R2: 塞勒姆换上场
        g.pp[1][1][0] = 12
        g.step('m1', 'm0')  # R3: 塞勒姆使用 3814（不应触发红镜额外扣 PP）
        pay = next(x['detail'] for x in g.history[-1]['events'] if x['event'] == '消耗PP' and x['side'] == 1)
        self.assertEqual(pay['spent'], 1)


if __name__ == '__main__':
    unittest.main()
