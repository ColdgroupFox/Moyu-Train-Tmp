"""Batch 59 单元测试：巴哈姆特飞霰流虹打入时机与彻甲+40判定、厄影潘多拉场下替死触发血脉。"""
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ladder
import pets as pet_reg


def _make_cast(pet_name, sid, *, foe='海芙约忒', talent=78, skills=None, awake=True):
    pet = ladder.load(pet_name, talent_id=talent, skills=skills)
    if not awake:
        pet = replace(pet, awake=False)
    foe_pet = ladder.load(foe)
    g = ladder.LadderGame([[pet], [foe_pet]], seed=1)
    k = next(i for i, s in enumerate(pet.skills) if s.sid == sid)
    return ladder.Cast(g, g.battle, 0, pet.skills[k], False, 1)


class TestFixBatch59(unittest.TestCase):
    def test_bahamut_3270_injects_before_fixed_dmg_and_no_double_inject(self):
        c = _make_cast('巴哈姆特', 3270, foe='海芙约忒', talent=78, skills=(3267, 3268, 3270, 3269))
        c.m['gangqi'] = 5
        c.m['gangqi_targets'] = {'0': 1}
        c.m['attack_counts'] = {'0': 1}
        c.u.hp = c.u.maximum - 100

        c.plugin.on_cast_before_script(c, True)
        self.assertEqual(c.l['pre_foe_layers'], 1)
        c.plugin.on_attack_scale(c)
        self.assertEqual(c.scale, 150)

        c.plugin.skill_3270(c)
        c.output = 280
        c.out['base_power'] = 165
        c.strike = Mock()
        c.heal = Mock()
        c.plugin.on_cast_after(c)

        # 打入第 2 层后追伤读 2 层：280 * 15 // 100 + 35 * 2 = 42 + 70 = 112
        self.assertEqual(c.m['gangqi'], 4)
        self.assertEqual(c.m['gangqi_targets']['0'], 2)
        c.strike.assert_called_once_with(112)
        # 出招前仅 1 层，不触发彻甲 +40 回血
        c.heal.assert_not_called()

        # 紧接调用 on_post_follow_clear 不应重复打入或扣罡气
        c.plugin.on_post_follow_clear(c)
        self.assertEqual(c.m['gangqi'], 4)
        self.assertEqual(c.m['gangqi_targets']['0'], 2)

    def test_bahamut_chejia_40_heal_triggers_when_pre_layers_ge2(self):
        c = _make_cast('巴哈姆特', 3270, foe='海芙约忒', talent=78, skills=(3267, 3268, 3270, 3269))
        c.m['gangqi'] = 4
        c.m['gangqi_targets'] = {'0': 2}
        c.plugin.on_cast_before_script(c, True)
        self.assertEqual(c.l['pre_foe_layers'], 2)
        c.output = 280
        c.out['base_power'] = 165
        c.strike = Mock()
        c.heal = Mock()
        c.plugin.on_cast_after(c)
        c.strike.assert_called_once_with(112)
        c.heal.assert_called_once_with(40)

    def test_bahamut_miss_still_injects_in_post_follow_clear(self):
        c = _make_cast('巴哈姆特', 3270, foe='海芙约忒', talent=78, skills=(3267, 3268, 3270, 3269))
        c.m['gangqi'] = 6
        c.m['attack_counts'] = {'0': 1}
        c.plugin.on_cast_before_script(c, False)
        c.plugin.on_cast_miss(c)
        c.plugin.on_post_follow_clear(c)
        self.assertEqual(c.m['gangqi'], 5)
        self.assertEqual(c.m['gangqi_targets']['0'], 1)

    def test_pandora_rescue_triggers_bloodline_awake_only(self):
        pandora = ladder.load('厄影潘多拉')
        ally = ladder.load('安麦伦')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[pandora, ally], [foe]], seed=1)
        g.memory[0][1]['shadow'] = True
        pl = pet_reg.get_plugin('厄影潘多拉')
        saved = []
        self.assertTrue(pl.on_segment_rescue(g, 0, pandora, g.memory[0][0], saved))
        self.assertEqual(saved, [1])
        self.assertEqual(g.battle.teams[0].members[1].hp, 0)
        self.assertEqual(g.battle.teams[0].front.hp, g.battle.teams[0].front.maximum)
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻', 0), 1)
        self.assertEqual(g.memory[0][0].get('mana', 0), 1)
        self.assertTrue(g.battle.teams[0].front.immune_down)
        pl.on_round_end_team(g, 0, 0)
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻', 0), 1)
        self.assertEqual(g.memory[0][0].get('mana', 0), 1)

        pan_unawake = replace(ladder.load('厄影潘多拉'), awake=False)
        g2 = ladder.LadderGame([[pan_unawake, ladder.load('安麦伦')], [ladder.load('塞勒姆')]], seed=1)
        g2.memory[0][1]['shadow'] = True
        saved2 = []
        self.assertTrue(pl.on_segment_rescue(g2, 0, pan_unawake, g2.memory[0][0], saved2))
        self.assertEqual(g2.battle.teams[0].members[1].hp, 0)
        self.assertEqual(g2.battle.teams[0].front.stages.get('魔攻', 0), 0)
        self.assertEqual(g2.memory[0][0].get('mana', 0), 0)


if __name__ == '__main__':
    unittest.main()
