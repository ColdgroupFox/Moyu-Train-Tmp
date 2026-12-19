"""P9 全图鉴引擎实战录像对拍校准回归测试。"""
from pathlib import Path
import unittest

import ladder
from extensions214 import cast_ground
import replay_p9_calibrate as p9


ARCHIVE = Path(__file__).resolve().parent / 'results' / 'p81_1797238695144' / 'paired-7.zip'


class ReplayP9CalibrateTests(unittest.TestCase):
    def test_paired7_calibration_accuracy(self):
        self.assertTrue(ARCHIVE.exists())
        tables, summary = p9.run(ARCHIVE)
        self.assertEqual(summary['局数'], 7)
        self.assertEqual(summary['总回合'], 340)
        self.assertGreaterEqual(summary['先手严格准确率'], 0.90)
        self.assertEqual(summary['伤害严格可比击数'], 36)
        in_range = summary['P9严格前态结果'].get('区间内', 0)
        self.assertGreaterEqual(in_range, 32)
        self.assertGreater(in_range, summary['P85严格前态结果'].get('区间内', 0))
        self.assertEqual(len(tables['伤害引擎对拍']), 36)

    def test_huayan_youling_intercepts_fear_and_locks_field(self):
        hy = ladder.load('华魇萌少', skills=(3642, 3640, 3639, 3641))
        cx = ladder.load('晨曦凯露儿', skills=(2331, 2330, 2332, 2333))
        g = ladder.LadderGame([[hy], [cx]], seed=42)
        self.assertEqual(g.memory[0][0]['youling'], 3)
        g.step('m2', 'm3')
        self.assertEqual(g.memory[0][0]['youling'], 2)
        self.assertIn('恐惧', g.memory[0][0]['perm_immune_statuses'])
        self.assertEqual(g.board.sides[0].kind, '锁定')

    def test_huayan_youying_reflect_and_clear_env(self):
        hy = ladder.load('华魇萌少', skills=(3642, 3640, 3639, 3641))
        cx = ladder.load('晨曦凯露儿', skills=(2331, 2330, 2332, 2333))
        g = ladder.LadderGame([[hy], [cx]], seed=42)
        g.step('m2', 'm3')  # 无天气下 幽影沉吟 + 后手 青霄丹霞
        hy_loss = g.battle.teams[0].front.maximum - g.battle.teams[0].front.hp
        self.assertGreater(hy_loss, 0)
        # 在乐园环境下使用 3639 幽影沉吟应清场并锁定 3 回合（回合末结算后剩 2 回合）
        g2 = ladder.LadderGame([[hy], [cx]], seed=42)
        cast_ground(g2, 0, '乐园', 4, True)
        g2.step('m2', 'm0')
        self.assertEqual(g2.board.sides[0].kind, '锁定')
        self.assertGreaterEqual(g2.board.sides[0].left, 2)

    def test_shurong_paper_heal_ignores_heal_reduction(self):
        sr = ladder.load('姝绒')
        foe = ladder.load('云举瑶鹿')
        g = ladder.LadderGame([[sr], [foe]], seed=42)
        g.memory[0][0]['local']['paper'] = 9
        g.memory[1][0]['reduction'] = [30, g.turn + 2]
        g.battle.teams[0].front.hp = 400
        g.step('m0', 'm0')
        # 构图 45% 回血受 30% 减疗，但相纸提示性回血 8 点不受减疗影响
        self.assertGreater(g.battle.teams[0].front.hp, 400)

    def test_jiye_blood_legacy_real_heal_under_miasma(self):
        jy = ladder.load('寂夜魔王')
        foe = ladder.load('美狄亚')
        g = ladder.LadderGame([[jy], [foe]], seed=42)
        cast_ground(g, 0, '瘴气', 6, True)
        g.battle.teams[0].front.hp = 400
        g.step('m3', 'm0')  # 呼星唤魅对新目标 +1 且未斩杀 +1，共 2 层传承并真实回血 2
        self.assertEqual(g.memory[0][0]['blood_legacy'], 2)
        self.assertGreaterEqual(g.battle.teams[0].front.hp, 402)

    def test_p9_calibrate_restores_anyue_swap_guard(self):
        md = ladder.load('美狄亚')
        pd = ladder.load('厄影潘多拉')
        g = ladder.LadderGame([[pd], [md]], seed=42)
        view_side = {
            'id': 2928,
            'hp': 600,
            'maxHp': 721,
            'stages': [0] * 8,
            'guards': [{'skillId': 2646, 'turns': 5}],
        }
        p9._apply_view_to_team(g, 1, view_side)
        loc = g.memory[1][0]['local']
        self.assertIn('anyue_swap', loc)
        self.assertIn(loc.get('anyue_mode'), ('mag_to_phys', 'phys_to_mag'))

    def test_pandora_share_damage_requires_alive_adjacent(self):
        pd_solo = ladder.load('厄影潘多拉')
        atk1 = ladder.load('塞勒姆')
        g1 = ladder.LadderGame([[atk1], [pd_solo]], seed=42)
        g1.step('m3', 'm0')
        solo_loss = g1.battle.teams[1].front.maximum - g1.battle.teams[1].front.hp

        pd_team = ladder.load('厄影潘多拉')
        mate = ladder.load('塞勒姆')
        atk2 = ladder.load('塞勒姆')
        g2 = ladder.LadderGame([[atk2], [pd_team, mate]], seed=42)
        g2.step('m3', 'm0')
        team_loss = g2.battle.teams[1].front.maximum - g2.battle.teams[1].front.hp
        mate_loss = g2.battle.teams[1].members[1].maximum - g2.battle.teams[1].members[1].hp
        self.assertGreater(mate_loss, 0)
        self.assertGreater(solo_loss, team_loss)

    def test_salem_can_load_common_skill_1581(self):
        cs_path = Path(__file__).resolve().parent / 'pets' / 'common_skills.py'
        self.assertIn('1581', cs_path.read_text(encoding='utf-8'))

    def test_medea_indicator_heal_ignores_heal_reduction(self):
        md = ladder.load('美狄亚')
        foe = ladder.load('云举瑶鹿')
        g = ladder.LadderGame([[md], [foe]], seed=42)
        g.memory[1][0]['reduction'] = [50, g.turn + 2]
        g.battle.teams[0].front.hp = 300
        g.step('m0', 'm0')
        self.assertGreater(g.battle.teams[0].front.hp, 300)

    def test_wuying_reflect_uses_pre_reduction_n(self):
        wy = ladder.load('雾影灵仙', skills=(3634, 3631, 3632, 3409))
        atk = ladder.load('塞勒姆')
        g = ladder.LadderGame([[wy], [atk]], seed=42)
        g.battle.teams[0].front.defence['percent'] = 50
        g.step('m3', 'm3')
        self.assertLess(g.battle.teams[1].front.hp, g.battle.teams[1].front.maximum)

    def test_cross_pet_local_memory_initialized_for_all_slots(self):
        t0 = [ladder.load(n) for n in ('塞勒姆', '美狄亚', '厄影潘多拉', '姝绒', '华魇萌少', '阿努拉尼')]
        t1 = [ladder.load(n) for n in ('冥光绮涟', '混沌石王', '晨曦凯露儿', '寂夜魔王', '乾坤武圣', '琴澜鸣鹤')]
        g = ladder.LadderGame([t0, t1], seed=42)
        for si in (0, 1):
            for idx in range(6):
                self.assertIn('local', g.memory[si][idx])

    def test_cross_pet_stage_lock_does_not_cancel_other_lock(self):
        import pets as pet_reg
        qk = ladder.load('乾坤武圣')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[qk], [foe]], seed=42)
        g.battle.teams[1].front.locked = True
        fl = g.memory[1][0]['local']
        fl['bore_locked'] = True
        fl['bubian_locked'] = True
        g.memory[0][0]['local']['bore_lock_target'] = [1, 0]
        pet_reg.get_plugin('乾坤武圣').on_duration_expire(g, 0, qk, g.memory[0][0], 'bore_lock_timer', 0, lambda *a, **kw: None)
        self.assertTrue(g.battle.teams[1].front.locked)

    def test_cross_pet_suijing_ko_clears_foe_stage_cap_and_next_entry_shield_stacks(self):
        import pets as pet_reg
        sj = ladder.load('碎镜冰龙王')
        hx = ladder.load('虹霞翼虫')
        xg = ladder.load('玄光锦瑶')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[sj, hx, xg], [foe]], seed=42)
        g.battle.teams[1].front.defence['stage_abs_cap'] = 2
        pet_reg.get_plugin('碎镜冰龙王').on_ko(g, 0, 0, sj, g.memory[0][0], lambda *a, **kw: None)
        self.assertNotIn('stage_abs_cap', g.battle.teams[1].front.defence)
        pet_reg.get_plugin('虹霞翼虫').on_exit(g, 0, 1, hx, g.memory[0][1])
        g.enter(0, 0, 2)
        # next_entry_shield 应正确传递给下场入场队友
        ck = ladder.load('倒牛奶柴可')
        g2 = ladder.LadderGame([[sj, ck], [foe]], seed=42)
        g2.battle.teams[0].shared['next_entry_shield'] = 150
        g2.battle.teams[0].active = 1
        g2.enter(0, 0, 2)
        self.assertGreaterEqual(g2.battle.teams[0].front.shield, 150)

    def test_p9_calibrate_dawn_kariel_guard_ids(self):
        self.assertEqual(p9._GUARD_SUSTAIN_KEY.get(2104), 'no_power')
        self.assertNotIn(2103, p9._GUARD_SUSTAIN_KEY)
        self.assertEqual(p9._GUARD_SUSTAIN_KEY.get(3267), 'shanzhi')

    def test_p9_simulate_engine_span_crit_first_and_rescue_loss(self):
        import replay_p83 as q
        pets_cat = q.p.source.catalog()[0]
        slm_id = next(pid for pid, info in pets_cat.items() if info['pet'] == '塞勒姆')
        jy_id = next(pid for pid, info in pets_cat.items() if info['pet'] == '寂夜魔王')
        hy_id = next(pid for pid, info in pets_cat.items() if info['pet'] == '华魇萌少')
        view_crit = {
            'clientOwn': {'id': slm_id, 'hp': 650, 'maxHp': 650, 'stages': [0] * 8, 'guards': []},
            'clientRival': {'id': jy_id, 'hp': 654, 'maxHp': 654, 'stages': [0] * 8, 'guards': []},
        }
        base_x = {'技能': 3812, '类别': '魔法', '己格': 1, '分支': '普通', '场地': '星云', '首个主动块': False}
        norm_lo, norm_hi = p9._simulate_engine_span(view_crit, None, base_x, pets_cat)
        crit_lo, crit_hi = p9._simulate_engine_span(view_crit, None, {**base_x, '分支': '暴击'}, pets_cat)
        # 暴击注入生效（暴击区间约为普通 2 倍）且后手流云天籁不会误触先手召冰雹
        self.assertGreater(crit_lo, norm_lo)
        self.assertGreater(crit_hi, norm_hi)
        # 宣叙凝华触发华魇萌少游灵锁血回血时，仍返回实际威力扣血而非 0
        view_rescue = {
            'clientOwn': {'id': slm_id, 'hp': 650, 'maxHp': 650, 'stages': [0] * 8, 'guards': []},
            'clientRival': {'id': hy_id, 'hp': 95, 'maxHp': 633, 'stages': [0] * 8, 'guards': []},
        }
        rescue_lo, rescue_hi = p9._simulate_engine_span(
            view_rescue, None, {**base_x, '技能': 3814, '场地': '冰雹', '首个主动块': True}, pets_cat
        )
        self.assertGreater(rescue_lo, 0)
        self.assertEqual(rescue_hi, 94)


if __name__ == '__main__':
    unittest.main()
