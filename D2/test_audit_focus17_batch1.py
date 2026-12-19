import unittest
from dataclasses import replace
import ladder
from extensions214 import cast_ground
from segments import segment


def _load(name, *, skills=None, awake=True):
    pet = ladder.load(name, skills=skills)
    return pet if awake else replace(pet, awake=False)


def _make_game(name0, name1, *, skills0=None, skills1=None, team0=None, team1=None, awake0=True, awake1=True, seed=1):
    t0 = team0 if team0 is not None else [_load(name0, skills=skills0, awake=awake0)]
    t1 = team1 if team1 is not None else [_load(name1, skills=skills1, awake=awake1)]
    return ladder.LadderGame((t0, t1), seed=seed)


class AuditFocus17Batch1Tests(unittest.TestCase):
    def test_disipeier_relock_dage_and_2399_confusion(self):
        # 原锁定目标阵亡后可重新锁定新目标
        g = _make_game('迪斯佩尔', '俄尔普斯', team1=[_load('俄尔普斯'), _load('墨菲斯')])
        g.step('m0', 'm0')
        self.assertTrue(g.memory[1][0].get('disi_locked'))
        g.battle.teams[1].members[0].hp = 0
        g.battle.teams[1].active = 1
        g.enter(1, 0, 1)
        g.step('m0', 'm0')
        self.assertTrue(g.memory[1][1].get('disi_locked'))

        # 打嗝震先手反转 +2 -> +1 的负面降级
        g2 = _make_game('迪斯佩尔', '俄尔普斯')
        g2.battle.teams[0].front.change('攻击', 2, force=True)
        g2.info(0)[1]['local']['dage_rev_turn'] = g2.turn
        g2.on_stages_changed = None
        old_own = {'攻击': 2}
        g2.battle.teams[0].front.change('攻击', -1, force=True)
        import pets
        pets.get_plugin('迪斯佩尔').on_stages_changed(
            g2, 0, g2.info(0)[0], g2.info(0)[1], old_own, dict(g2.battle.teams[0].front.stages), {}, {}
        )
        self.assertEqual(g2.battle.teams[0].front.stages.get('攻击'), 3)

        # 恶灵呼啸混乱不禁锢自己
        g3 = _make_game('迪斯佩尔', '俄尔普斯')
        g3.battle.teams[0].front.ticks['混乱'] = 2
        g3.rng.random = lambda: 0.0
        g3.step('m3', 'm0')
        self.assertEqual(g3.battle.confined[0], 0)

    def test_lanyi_chunmeng_expel_and_cleanse(self):
        # 蓝莓果汁驱逐尊重敌方全队免驱
        g = _make_game('蓝漪水灵·醇梦', '俄尔普斯', team1=[_load('俄尔普斯'), _load('墨菲斯')])
        g.battle.teams[1].front.ticks['冰冻'] = 1
        g.battle.teams[1].expel_guard(True, 3)
        g.step('m0', 'wait')
        self.assertEqual(g.battle.teams[1].active, 0)

        # 口感鉴定尊重 no_cleanse_dot
        g2 = _make_game('蓝漪水灵·醇梦', '俄尔普斯')
        g2.pp[0][0][0] = 0
        g2.battle.teams[0].front.defence['no_cleanse_dot'] = True
        g2.battle.teams[0].front.ticks['烧伤'] = 1
        g2.step('m3', 'm0')
        self.assertEqual(g2.pp[0][0][0], 1)

    def test_ailisaiya_non_lead_and_board_index(self):
        # 非首发首次上场即触发流光转瞬
        g = _make_game('爱丽赛亚', '俄尔普斯', team0=[_load('俄尔普斯'), _load('爱丽赛亚')])
        g.step('s1', 'm0')
        self.assertTrue(g.info(0)[1]['local'].get('liuguang_active'))

        # 0 号位迷宫被清除时正确 +1 魔防
        g2 = _make_game('爱丽赛亚', '俄尔普斯')
        g2.step('m0', 'm0')
        cast_ground(g2, True, '铁壁', 4, True)
        self.assertEqual(g2.battle.teams[0].front.stages.get('魔防', 0), 1)

    def test_xielv_dimo_last_turn_and_confusion(self):
        # 辉光时域末回合仍触发反伤
        g = _make_game('协律迪莫', '俄尔普斯')
        g.info(0)[1]['local']['huiguang'] = g.turn + 1
        g.info(1)[1]['local']['lvdian'] = 5
        foe_hp = g.battle.teams[1].front.hp
        g.step('m1', 'm1')
        self.assertLess(g.battle.teams[1].front.hp, foe_hp)

        # 智械飞矛混乱不打自己 20% 血
        g2 = _make_game('协律迪莫', '俄尔普斯')
        g2.battle.teams[0].front.ticks['混乱'] = 2
        g2.battle.teams[0].front.hp = 100
        g2.rng.random = lambda: 0.0
        g2.step('m3', 'm0')
        self.assertGreater(g2.battle.teams[0].front.hp, 20)

    def test_zhiyan_shuaishuai_bind_follow_and_clear_weather(self):
        # 假面之邀束缚成功后正确设置 jiamian_follow_until
        g = _make_game('织魇帅帅', '俄尔普斯')
        g.step('m0', 'm0')
        self.assertGreaterEqual(g.info(0)[1]['local'].get('jiamian_follow_until', -1), g.turn)

        # 谎言剧幕清天气时保留铁壁环境
        g2 = _make_game('织魇帅帅', '俄尔普斯')
        g2.step('m0', 'm0')
        cast_ground(g2, True, '暴晒', 5, True)
        self.assertEqual(g2.fields.environment.active, '铁壁')
        g2.step('m2', 'm0')
        self.assertEqual(g2.fields.weather.active, '')
        self.assertEqual(g2.fields.environment.active, '铁壁')

    def test_shuijing_juren_unawake_dual_field_and_hexuan(self):
        # 未觉醒有盾不免控
        g = _make_game('超强水晶巨人', '俄尔普斯', awake0=False)
        g.battle.teams[0].front.shield = 100
        self.assertFalse(g.immune(0, '恐惧'))

        # 荷旋互生只重置对手正面双攻，不误清对手负面双攻
        g2 = _make_game('超强水晶巨人', '墨菲斯')
        g2.battle.teams[1].front.change('攻击', -2, force=True)
        g2.battle.teams[1].front.change('魔攻', 2, force=True)
        g2.step('m2', 'm0')
        self.assertEqual(g2.battle.teams[1].front.stages.get('攻击', 0), -2)
        self.assertEqual(g2.battle.teams[1].front.stages.get('魔攻', 0), 0)

        # 雷暴一击混乱不自打 9999
        g3 = _make_game('超强水晶巨人', '俄尔普斯', skills0=(3650, 3651, 3652, 2349))
        g3.battle.teams[0].front.ticks['混乱'] = 2
        g3.battle.teams[0].front.hp = 30
        g3.rng.random = lambda: 0.0
        g3.step('m3', 'm0')
        self.assertGreater(g3.battle.teams[0].front.hp, 0)


if __name__ == '__main__':
    unittest.main()
