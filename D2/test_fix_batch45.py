"""Batch 45 专项单测：3 费双视角修复第 1 批（审计脚本 + 毒王/踏云/孔雀/光雪莉/雪莉/希柯莉/阶段逻辑）。"""
import sys
import unittest
from pathlib import Path

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import ladder
import replay_diff_audit as rda
import replay_state
from extensions214 import cast_ground


class TestBatch45AuditFixes(unittest.TestCase):
    def test_1445_mapped_to_90011(self):
        self.assertEqual(replay_state.alias(1445), 90011)

    def test_blood_whitelist_and_unawakened_and_dup_pid(self):
        pets_cat = {
            2379: {'pet_id': 2379, 'pet': '幻鸩毒王'},
            3138: {'pet_id': 3138, 'pet': '赫苏'},
            3226: {'pet_id': 3226, 'pet': '安麦伦'},
            3409: {'pet_id': 3409, 'pet': '艾克斯菲特'},
        }
        opening = {
            'teams': {
                'self': {
                    'pets': [
                        {'slot': 1, 'id': 3138, 'blood': {'id': 62, 'level': 1}, 'skills': []},
                        {'slot': 2, 'id': 3226, 'blood': {'id': 88, 'level': 1}, 'skills': []},
                        {'slot': 3, 'id': 3409, 'blood': {'id': 128, 'level': 0}, 'skills': []},
                    ]
                },
                'rival': {
                    'pets': [
                        {'slot': 1, 'id': 2379, 'blood': {'id': 0, 'level': 0}, 'skills': [{'id': 1760}, {'id': 1761}, {'id': 1763}, {'id': 1762}]},
                        {'slot': 6, 'id': 2379, 'blood': {'id': 0, 'level': 0}, 'skills': [{'id': 1760}, {'id': 1761}, {'id': 1763}, {'id': 1764}]},
                    ]
                },
            }
        }
        slot_to_idx = {0: {}, 1: {}}
        teams, pid_to_slot = rda._build_match_rosters([], {}, pets_cat, opening=opening, slot_to_idx_out=slot_to_idx)
        self.assertEqual(teams[0][0].talent_id, 62)
        self.assertEqual(teams[0][1].talent_id, 88)
        self.assertFalse(teams[0][2].awake)
        # 同队两只 2379 均应保留，且槽 6 应加载 1764 暗天蚀日
        self.assertEqual(len(teams[1]), 2)
        self.assertEqual(slot_to_idx[1][1], 0)
        self.assertEqual(slot_to_idx[1][6], 1)
        self.assertIn(1764, [s.sid for s in teams[1][1].skills])
        self.assertEqual(pid_to_slot[1][2379], 0)


class TestBatch45VenomKing(unittest.TestCase):
    def test_ruyi_vs_huanzhen_field_and_eye_scale(self):
        ruyi = ladder.load('如意毒王', skills=(2070, 2071, 2073, 2072))
        hz = ladder.load('幻鸩毒王', skills=(1760, 1761, 1763, 1762))
        # 2073 顺心召瘴气，1763 娑罗蔓羽不召
        g = ladder.LadderGame([[ruyi], [hz]], seed=1)
        g.step('m2', 'm2')
        self.assertEqual(g.fields.environment.active, '瘴气')
        # 2070 如意不召瘴气，双方各自变身（1760 召瘴气），先用无干扰的 2070 vs 1763 验证 2070 不召瘴气
        g2 = ladder.LadderGame([[ruyi], [hz]], seed=1)
        g2.step('m0', 'm2')
        self.assertNotEqual(g2.fields.environment.active, '瘴气')
        # 第二回合：幻鸩用 1760 变身召瘴气，如意用 2072 和气（如意使者态，0 净化 -> +1 魔攻，2->3）
        g2.step('m3', 'm0')
        self.assertEqual(g2.battle.teams[0].front.stages.get('魔攻'), 3)
        self.assertEqual(g2.fields.environment.active, '瘴气')
        # 第三回合：双方对点 2072 / 1762，如意 3->4（+1），幻鸩 2->4（+2）
        g2.step('m3', 'm3')
        self.assertEqual(g2.battle.teams[0].front.stages.get('魔攻'), 4)
        self.assertEqual(g2.battle.teams[1].front.stages.get('魔攻'), 4)


class TestBatch45Tayun(unittest.TestCase):
    def test_1869_non_fragrant_restores_others_and_1872_restores_1(self):
        ty = ladder.load('踏云蹦影', skills=(1869, 1870, 1871, 1872))
        foe = ladder.load('圣裁战龙王', skills=(2939, 2940, 2941, 2942))
        g = ladder.LadderGame([[ty], [foe]], seed=1)
        g.pp[0][0] = [4, 4, 4, 4]
        g.step('m0', 'm0')  # 非芬芳：1869 耗 1，其他技能各回 1（5,5,5）
        self.assertEqual(g.pp[0][0][0], 3)
        self.assertEqual(g.pp[0][0][1:], [5, 5, 5])
        # 芬芳下 1869 回本技能 2 PP
        g2 = ladder.LadderGame([[ty], [foe]], seed=1)
        cast_ground(g2, 0, '芬芳', 5, True)
        g2.pp[0][0] = [4, 4, 4, 4]
        g2.step('m0', 'm0')
        self.assertEqual(g2.pp[0][0][0], 4)  # min(max=4, 4-1+2)
        # 1872 舞月追云召芬芳成功只回 1869 1 PP
        g3 = ladder.LadderGame([[ty], [foe]], seed=1)
        g3.pp[0][0] = [0, 4, 4, 4]
        g3.step('m3', 'm0')
        self.assertEqual(g3.fields.environment.active, '芬芳')
        self.assertEqual(g3.pp[0][0][0], 1)


class TestBatch45PeacockAndLightShelly(unittest.TestCase):
    def test_2478_shield_absorb_no_counter_and_restore_1(self):
        pk = ladder.load('光明孔雀女王', skills=(2477, 2478, 2479, 2483))
        foe = ladder.load('雪莉再生机', skills=(2622, 2623, 2624, 2625))
        g = ladder.LadderGame([[pk], [foe]], seed=1)
        # ma=2, spd=-2 -> 应回其他技 1 PP（互斥，非叠加）
        g.battle.teams[0].front.stages = {'魔攻': 2, '速度': -2}
        g.pp[0][0] = [4, 4, 4, 4]
        g.step('m1', 'm0')
        self.assertEqual(g.pp[0][0][0], 5)
        self.assertEqual(g.pp[0][0][2], 5)
        self.assertEqual(g.pp[0][0][3], 5)
        # 护盾全吸收 hp_loss=0 不触发反制删 3 PP（先手 2478 给 65 盾；用高防或低攻确保 2623 hp_loss=0）
        g2 = ladder.LadderGame([[pk], [foe]], seed=1)
        g2.battle.teams[0].front.stages['魔防'] = 6
        g2.pp[1][0] = [2, 10, 12, 10]
        g2.step('m1', 'm1')
        # 2623 被护盾全吸收 hp_loss=0 -> 不触发反制删 3 PP；仅耗 1(9) + 2478 删 1(8)
        self.assertEqual(g2.pp[1][0][1], 8)

    def test_2479_boosts_magic_before_deleting_pp(self):
        pk = ladder.load('光明孔雀女王', skills=(2477, 2478, 2479, 2483))
        foe = ladder.load('雪莉再生机', skills=(2622, 2623, 2624, 2625))
        g = ladder.LadderGame([[pk], [foe]], seed=1)
        g.memory[1][0]['local']['last'] = 1
        g.pp[1][0] = [2, 10, 12, 10]
        g.step('m2', 'm0')
        # 雪莉用 2622 A101再生先手回满其他技 PP，孔雀用 2479 先 +1 魔攻再删 last(=1) 2 PP
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻'), 1)
        self.assertEqual(g.pp[1][0][1], 10)  # 初始 10 被 2622 回满至上限 10 -> 删 2 剩 8
        # 验证非回满技能时确删 2 PP：
        g2 = ladder.LadderGame([[pk], [foe]], seed=1)
        g2.memory[1][0]['local']['last'] = 1
        g2.pp[1][0] = [2, 10, 12, 10]
        g2.step('m2', 'm1')  # 雪莉用 2623，不会回 2623 PP
        self.assertEqual(g2.pp[1][0][1], 7)  # 10 - 1(主动) - 2(2479删) = 7

    def test_1750_bounced_does_not_lock_foe_and_perm_lock_not_downgraded(self):
        ls = ladder.load('光之雪莉', skills=(1748, 1749, 1750, 1751))
        wk = ladder.load('凌羽圣翼王', skills=(1565, 2570, 2571, 2573))
        g = ladder.LadderGame([[ls], [wk]], seed=1)
        g.battle.teams[0].front.hp = 50  # < 25%
        g.battle.teams[1].front.stages['魔攻'] = 2
        g.step('m2', 'm0')  # wk 先手 1565 化羽归尘反弹后手 1750
        self.assertIn('魔攻', g.battle.teams[0].stage_locks)
        self.assertNotIn('魔攻', g.battle.teams[1].stage_locks)
        self.assertEqual(g.battle.teams[1].front.stages.get('魔攻'), 2)
        g.battle.teams[1].lock_stage('魔攻', duration=None, source='test_perm')
        self.assertFalse(g.battle.teams[1].lock_stage('魔攻', duration=1, source='金玉之锻'))
        self.assertIsNone(g.battle.teams[1].stage_locks['魔攻']['left'])


class TestBatch45ShellyAndXikeli(unittest.TestCase):
    def test_shelly_overdrive_pauses_on_exit_and_resumes_on_enter(self):
        sh = ladder.load('雪莉再生机', skills=(2622, 2623, 2624, 2625))
        mate = ladder.load('踏云蹦影', skills=(1869, 1870, 1871, 1872))
        foe = ladder.load('光明孔雀女王', skills=(2477, 2478, 2479, 2483))
        g = ladder.LadderGame([[sh, mate], [foe]], seed=1)
        g.step('m0', 'm0')  # 回合 1 开暴走（2+1=3 回合，持续至 turn=4）
        self.assertGreaterEqual(g.memory[0][0]['local'].get('shelly_overdrive', -1), g.turn)
        g.step('s1', 'm0')  # 回合 2 换下暂停
        self.assertIn('shelly_paused_od', g.memory[0][0])
        g.step('s0', 'm0')  # 回合 3 换回恢复
        self.assertNotIn('shelly_paused_od', g.memory[0][0])
        self.assertGreaterEqual(g.memory[0][0]['local'].get('shelly_overdrive', -1), g.turn)

    def test_xikeli_3615_stance_and_3616_reverse_and_3618_drop_del(self):
        xk = ladder.load('希柯莉', skills=(3615, 3616, 3618, 3619))
        mate = ladder.load('踏云蹦影', skills=(1869, 1870, 1871, 1872))
        iris = ladder.load('伊莉斯', skills=(3938, 3939, 3940, 3941))
        g = ladder.LadderGame([[xk, mate], [iris]], seed=1)
        # 3615 看上回合技能：prev_cast 为 3616 时，1 PP 不应变成 2 PP
        g.pp[0][0][0] = 1
        g.memory[0][0]['local']['previous_cast'] = 1
        g.step('m0', 'm0')
        self.assertEqual(g.pp[0][0][0], 1)
        # 3616 先手反转：被后手强制重置正面魔攻 +1 -> +2
        g2 = ladder.LadderGame([[xk, mate], [iris]], seed=1)
        g2.battle.teams[0].front.stages = {'魔攻': 1}
        g2.battle.teams[1].front.stages = {}
        g2.memory[1][0]['refract'] = 1
        g2.step('m1', 'm2')  # xk 先手 3616 获反转，iris 后手 3940 折射强制重置
        self.assertGreaterEqual(g2.battle.teams[0].front.stages.get('魔攻', 0), 2)
        # 3618 降敌双攻 1 级且当回合倒置舞伴负面即删敌全技 2 PP
        g3 = ladder.LadderGame([[xk, mate], [iris]], seed=1)
        g3.memory[0][0]['ally_partner'] = 1
        g3.battle.teams[0].members[1].stages['攻击'] = -1
        g3.battle.teams[1].front.stages = {'攻击': 1, '魔攻': 1}
        g3.pp[1][0] = [7, 10, 10, 10]
        g3.step('m2', 'm0')
        self.assertEqual(g3.battle.teams[1].front.stages.get('攻击', 0), 0)
        self.assertEqual(g3.battle.teams[1].front.stages.get('魔攻', 0), 0)
        # 3938 主动耗 1 + 3618 删 2 = 4
        self.assertEqual(g3.pp[1][0][0], 4)


if __name__ == '__main__':
    unittest.main()
