"""Batch 31 单元测试：锁定 C1（破晓凯瑞尔灼霞刷新曙光）、C2（晨曦凯露儿红镜换宠后仍多耗 PP）、B34（厄影潘多拉场下替死不触发血脉）。"""
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from extensions214 import cast_ground
import ladder
import pets as pet_reg


class TestFixBatch31(unittest.TestCase):
    def test_c1_dawn_kariel_zhuoxia_refreshes_dawn_weather(self):
        """C1：曙光天气下使用灼霞 (2106) 会将曙光回合刷新至 6。"""
        dk = ladder.load('破晓凯瑞尔', skills=(2104, 2103, 2106, 2105))
        foe = ladder.load('混沌石王', skills=(1840, 1842, 1839, 1838))
        g = ladder.LadderGame([[dk], [foe]], seed=1)
        cast_ground(g, 0, '曙光', 2, True)
        self.assertEqual(g.fields.weather.rounds, 2)
        g.step('m2', 'm1')
        self.assertEqual(g.common_field(), '曙光')
        self.assertEqual(g.fields.weather.rounds, 5)  # 回合末扣 1 后余 5（即下回合快照 left=6）

    def test_c2_chenxi_hongjing_extra_pp_persists_after_foe_switch(self):
        """C2：红镜灼炎挂上的 hongjing_extra_pp 在对手换宠上场后依然生效。"""
        cx = ladder.load('晨曦凯露儿', skills=(2331, 2330, 2332, 2333))
        foe0 = ladder.load('安麦伦')
        foe1 = ladder.load('塞勒姆', skills=(3810, 3811, 3813, 3814))
        g = ladder.LadderGame([[cx], [foe0, foe1]], seed=1)
        # 首回合无天气释放红镜灼炎 (2332)
        g.step('m2', 's1')
        pl = pet_reg.get_plugin('晨曦凯露儿')
        owner_mem = g.memory[0][0]
        self.assertGreaterEqual(owner_mem.get('local', {}).get('hongjing_extra_pp', -1), g.turn)
        self.assertTrue(pl.extra_pp_cost(g, 1, 0, cx, owner_mem, foe1.skills[3]))

    def test_b34_pandora_bench_shadow_sacrifice_triggers_bloodline_once(self):
        """B34（Batch 59 依据 M3/M4 R34 实机帧更新）：觉醒潘多拉场下厄影队友替死触发 1 次魔攻+1/魔能+1，未觉醒不触发。"""
        pandora = ladder.load('厄影潘多拉')
        ally = ladder.load('安麦伦')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[pandora, ally], [foe]], seed=1)
        g.memory[0][1]['shadow'] = True
        pl = pet_reg.get_plugin('厄影潘多拉')
        saved = []
        rescued = pl.on_segment_rescue(g, 0, pandora, g.memory[0][0], saved)
        self.assertTrue(rescued)
        self.assertEqual(g.battle.teams[0].members[1].hp, 0)
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻', 0), 1)
        self.assertEqual(g.memory[0][0].get('mana', 0), 1)
        # old 为当前在场 active(0)，非场下阵亡槽位(1)，不应重复叠加
        pl.on_round_end_team(g, 0, 0)
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻', 0), 1)
        self.assertEqual(g.memory[0][0].get('mana', 0), 1)

        from dataclasses import replace
        pan_unawake = replace(ladder.load('厄影潘多拉'), awake=False)
        g2 = ladder.LadderGame([[pan_unawake, ladder.load('安麦伦')], [ladder.load('塞勒姆')]], seed=1)
        g2.memory[0][1]['shadow'] = True
        saved2 = []
        self.assertTrue(pl.on_segment_rescue(g2, 0, pan_unawake, g2.memory[0][0], saved2))
        self.assertEqual(g2.battle.teams[0].members[1].hp, 0)
        self.assertEqual(g2.battle.teams[0].front.stages.get('魔攻', 0), 0)
        self.assertEqual(g2.memory[0][0].get('mana', 0), 0)


    def test_b35_qiankun_bore_next_crit_persists_past_status_skill(self):
        """B35：乾坤武圣后手 3697 触发的必暴标记跨过中间变化技（3694），在下一次攻击技（3698）上生效并消费。"""
        qk = ladder.load('乾坤武圣', skills=(3698, 3697, 3696, 3694))
        foe = ladder.load('圣湮伊莱娜', skills=(2433, 2435, 2437, 2436))
        g = ladder.LadderGame([[qk], [foe]], seed=1)
        # R1：圣湮伊莱娜先手 2435（物理攻击），乾坤武圣后手 3697（般若澄明）
        g.step('m1', 'm1')
        self.assertTrue(g.memory[0][0]['local'].get('bore_next_crit'))
        # R2：乾坤武圣使用变化技 3694（涤尘净心），必暴标记应保留不被消费
        g.step('m3', 'm0')
        self.assertTrue(g.memory[0][0]['local'].get('bore_next_crit'))
        # R3：乾坤武圣使用攻击技 3698（一默如雷），应触发 force_crit 并消费标记
        pl = pet_reg.get_plugin('乾坤武圣')
        from types import SimpleNamespace
        cast = SimpleNamespace(
            g=g, i=0, j=1, p=qk, s=qk.skills[0], l=g.memory[0][0]['local'],
            follow=False, turn=g.turn, out={},
        )
        pl.on_before_power_hit(cast)
        self.assertTrue(cast.out.get('force_crit'))
        self.assertFalse(g.memory[0][0]['local'].get('bore_next_crit'))


if __name__ == '__main__':
    unittest.main()
