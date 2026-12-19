"""《初等洛学》与《初等天梯实战教材1.2》2 费宠物机制专项测试。"""
from unittest import TestCase

import arena
import ladder
import pets
from segments import segment


class TestPet2CostTextbook(TestCase):
    def test_pierce_and_non_inducible_and_accuracy_metadata(self):
        self.assertFalse(pets.get_skill(1324).inducible)
        self.assertEqual(pets.get_skill(344).base_accuracy, 90)
        yuzun = ladder.load('蹦天御尊')
        self.assertFalse(yuzun.skills[2].inducible)
        huiyue = ladder.load('辉月土王')
        self.assertTrue(huiyue.skills[1].pierce)

    def test_jiye_mowang_independent_new_target_marks(self):
        cfg = arena.defaults()
        cfg['seed'] = 901
        cfg['teams'][0] = [
            dict(arena.build('寂夜魔王'), skill_ids=(2710, 2711, 2712, 2713)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m2', 'm0')  # 漆骨生花
        foe_mem = a.game.memory[1][0]
        self.assertTrue(foe_mem.get('jiye_seen_2712'))
        self.assertFalse(foe_mem.get('jiye_seen_2713'))
        if 'm3' in a.legal(0) and a.legal(1):
            a.step('m3', a.legal(1)[0])  # 呼星唤魅仍独立触发新目标
            self.assertTrue(a.game.info(1)[1].get('jiye_seen_2713'))

    def test_lingrui_zhuque_nanlu_keeps_negative_stages_and_zhuxing_refreshes_blind(self):
        cfg = arena.defaults()
        cfg['seed'] = 902
        cfg['teams'][0] = [
            dict(arena.build('灵瑞朱雀'), skill_ids=(2891, 2892, 2893, 2894)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.game.battle.teams[0].front.change('魔攻', -2)
        a.step('m0', 'm0')  # 南陆祺光仅净异常不净负面
        self.assertEqual(a.game.battle.teams[0].front.stages.get('魔攻', 0), -2)
        a.step('m3', 'm0')  # 珠星垂影致盲 0 号格
        self.assertIn('0', a.game.info(1)[1].get('blind', {}))
        a.step('m3', 'm1')  # 珠星垂影改致盲 1 号格并清除旧致盲
        blind = a.game.info(1)[1].get('blind', {})
        self.assertNotIn('0', blind)
        self.assertIn('1', blind)

    def test_poqi_youwang_lunhui_defers_revive_on_non_enemy_lethal(self):
        cfg = arena.defaults()
        cfg['seed'] = 903
        cfg['teams'][0] = [
            dict(arena.build('破启幽王'), skill_ids=(2429, 2432, 2430, 2431)),
            arena.build(ladder.INK),
        ]
        cfg['teams'][1] = [arena.build(ladder.PAN), arena.build(ladder.DRAGON)]
        a = arena.Arena(cfg)
        a.step('m0', 'm0')  # 轮回阵
        front = a.game.battle.teams[0].front
        pp_before = list(a.game.pp[0][0])
        hp_before = front.hp
        segment(a.game, 0, hp_before + 500, source=1, bypass=True, enemy_skill=False)
        self.assertTrue(a.game.info(0)[1]['local'].get('lunhui_pending_revive'))
        self.assertEqual(a.game.pp[0][0], pp_before)
        segment(a.game, 0, 50, source=1, enemy_skill=True)
        self.assertFalse(a.game.info(0)[1]['local'].get('lunhui_pending_revive'))
        self.assertNotEqual(a.game.pp[0][0], pp_before)
