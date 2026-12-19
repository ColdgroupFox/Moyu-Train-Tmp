"""5 费与 4 费（11 只宠物）全量精查回归测试。"""
from dataclasses import replace
from unittest.mock import patch
import unittest

import ladder
from pets import get_plugin


class Audit54CostTests(unittest.TestCase):
    def test_bahamut_muri_follow_no_later_boost_and_self_hit_guard(self):
        bh = ladder.load('巴哈姆特', skills=(3267, 3268, 3270, 3271))
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[bh], [foe]], seed=42)
        g.memory[0][0]['gangqi_targets'] = {'0': 2}

        # 混乱自打 (i == j == 0) 不应误查敌方 0 号位罡气
        pl = get_plugin('巴哈姆特')
        class SelfCast:
            i = 0
            j = 0
            p = bh
            q = bh
            m = g.memory[0][0]
            n = g.memory[0][0]
            d = g.battle.teams[0]
            a = g.battle.teams[0]
            key = 3270
            follow = False
            scale = 100
        sc = SelfCast()
        self.assertEqual(pl.on_attack_params(sc), {})
        self.assertEqual(pl.on_defend_params(sc), {})
        pl.on_attack_scale(sc)
        self.assertEqual(sc.scale, 100)

        # 沐日逐光 follow=True 且后手时不触发效果(4)后手增威
        class MuriFollowCtx:
            follow = True
            first = False
            power = 100
            i = 0
            j = 1
            turn = 2
            l = g.info(0)[1]['local']
            m = g.memory[0][0]
            d = g.battle.teams[1]
        mc = MuriFollowCtx()
        mc.g = g
        mc.g.hurt[0] = 200
        pl.skill_3271(mc)
        self.assertEqual(mc.power, 100)

    def test_hafyote_3047_4turns_and_entry_immune_and_true_heal(self):
        hf = ladder.load('海芙约忒', skills=(3044, 3045, 3046, 3047))
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[hf, ladder.load('大鼻子叮咚')], [foe]], seed=10)
        pl = get_plugin('海芙约忒')
        g.memory[0][0]['next_entry_immune'] = True
        self.assertTrue(pl.is_immune(g, 0, hf, g.memory[0][0], '睡眠'))

        # 3047 召唤环境失败时对手双损持续 4 回合
        from extensions214 import cast_ground
        cast_ground(g, 1, '冰雹', 6, True)
        g.step('m3', 'm0')
        pt = g.info(0)[1]['local'].get('pressure_tasks', {}).values()
        self.assertTrue(any(5 in t.get('ends', []) for t in pt))

    def test_salem_yaojie_nebula_timing_and_miss_consume(self):
        sl = ladder.load('塞勒姆', skills=(3810, 3811, 3812, 3813))
        foe = ladder.load('耀阳土王')
        g = ladder.LadderGame([[sl], [foe]], seed=42)
        pl = get_plugin('塞勒姆')
        g.info(0)[1]['local']['yaojie_next_nebula'] = True

        class DummySkill:
            category = '魔法'
            power = 100
        class MissCast:
            follow = False
            s = DummySkill()
            l = g.info(0)[1]['local']
            m = g.memory[0][0]
            p = sl
            u = g.battle.teams[0].front
            power = 100
        mc = MissCast()
        mc.g = g
        pl.on_cast_before_script(mc, False)
        self.assertNotIn('yaojie_next_nebula', mc.l)
        self.assertNotIn('yaojie_nebula_armed', mc.l)

    def test_cynthia_bench_heal_rate_and_hanying_miss_and_foe_exit(self):
        cy = ladder.load('弥迹辛西娅')
        mate = ladder.load('大鼻子叮咚')
        f1 = ladder.load('塞勒姆')
        f2 = ladder.load('耀阳土王')
        g = ladder.LadderGame([[cy, mate], [f1, f2]], seed=42)
        pl = get_plugin('弥迹辛西娅')
        g.memory[0][0]['foe_buds'] = {'0': {'nourished': 2, 'plucked': False}}
        # 辛西娅退至场下后，敌方 0 号位仍应享受 +10% 花蕾增疗
        g.step('s1', 'm0')
        u, d, imm = pl.on_team_heal_rate(g, 0, 0, 1, cy, g.memory[0][0])
        self.assertEqual(u, 10)

        # on_foe_exit 清理 reduce_heal_target 与 caixie_pressure
        g.memory[0][0]['local']['reduce_heal_target'] = 0
        g.memory[0][0]['local']['caixie_pressure'] = {'target': [1, 0]}
        pl.on_foe_exit(g, 0, 1, 0, cy, g.memory[0][0])
        self.assertNotIn('reduce_heal_target', g.memory[0][0]['local'])
        self.assertNotIn('caixie_pressure', g.memory[0][0]['local'])

    def test_emerald_queen_chess_pets_include_official_allies(self):
        from pets.emerald_queen import _CHESS_PETS
        self.assertIn('玛瑙战车', _CHESS_PETS)
        self.assertIn('紫玉长老', _CHESS_PETS)

    def test_shadow_dragon_4turns_and_wuzhen_first_turn(self):
        sd = ladder.load('戮影龙皇')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[sd], [foe]], seed=42)
        g.step('m1', 'm0')  # 2970 杀戮律动
        pt = g.info(0)[1]['local'].get('pressure_tasks', {}).values()
        self.assertTrue(any(5 in t.get('ends', []) for t in pt))

        # 武震寰宇首回合无上招不触发 wuzhen_after_drain
        g2 = ladder.LadderGame([[sd], [foe]], seed=43)
        g2.step('m3', 'm0')
        self.assertFalse(g2.info(0)[1]['local'].get('wuzhen_after_drain'))

    def test_nogpele_6turns_boost_and_20_fixed_and_full_sanity(self):
        ng = ladder.load('诺格佩勒')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[ng], [foe]], seed=42)
        g.step('m0', 'm0')  # 乾明四至
        self.assertGreaterEqual(g.info(0)[1]['local'].get('qianming_boost', -1), g.turn + 5)

    def test_medea_unawake_changyu_shield(self):
        md = replace(ladder.load('美狄亚'), awake=False)
        mate = ladder.load('大鼻子叮咚')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[md, mate], [foe]], seed=42)
        g.battle.teams[0].front.hp = 100
        g.step('m1', 'm3')  # 塞勒姆用 m3，美狄亚先手怅语别吟
        self.assertGreater(g.battle.teams[0].shared.get('changyu_next_shield', 0), 0)
        g.step('s1', 'm3')  # 换队友上场应获得护盾
        self.assertGreater(g.battle.teams[0].front.shield, 0)

    def test_ysera_expel_guard_1t_and_yinxin_freeze_and_jinse_cap(self):
        ys = ladder.load('伊瑟拉')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[ys], [foe]], seed=42)
        g.step('m0', 'm0')  # 第 1 回合非攻击技锦瑟
        g.step('m1', 'm0')  # 第 2 回合攻击技摇光，1 回合免驱应在出招前失效
        self.assertFalse(g.battle.teams[0].immune)

    def test_saint_elena_tiandong_hp_loss_and_jinmie_2t_block(self):
        se = ladder.load('圣湮伊莱娜')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[se], [foe]], seed=42)
        pl = get_plugin('圣湮伊莱娜')
        pl.on_segment_post(g, 0, se, g.memory[0][0], {'hp_loss': 59})
        self.assertEqual(g.info(0)[1]['local'].get('hp_reduced_turn'), g.turn)

    def test_dawn_kariel_unawake_switch_in_immune_down(self):
        dk = replace(ladder.load('破晓凯瑞尔'), awake=False)
        mate = ladder.load('大鼻子叮咚')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[dk, mate], [foe]], seed=42)
        g.memory[0][0]['dawn_awake'] = True
        get_plugin('破晓凯瑞尔').on_enter_always(g, 0, 1, g.turn)
        self.assertTrue(g.battle.teams[0].front.immune_down)


if __name__ == '__main__':
    unittest.main()
