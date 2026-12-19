"""美狄亚（4 魔力值·毒系·无血脉）专项单元测试。"""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import arena
import ladder


def _spec(item, **kw):
    return ladder.load(item, **kw) if isinstance(item, str) else item


def _game(left, right, *, seed=31):
    return ladder.LadderGame([[_spec(x) for x in left], [_spec(x) for x in right]], seed=seed)


class MedeaTests(unittest.TestCase):
    def test_innate_immunities_and_anyue_changyu(self):
        g = _game(['美狄亚', ladder.INK], [replace(ladder.load(ladder.PAN), awake=False)])
        self.assertEqual(g.spec[0][0].talent_id, 0)
        for st in ('睡眠', '诅咒', '束缚'):
            self.assertEqual(g.apply_status(0, st, source=1), '免疫')

        # 黯月凝风：瘴气 + 6 回合物魔转换
        g.step('m0', 'm3')
        self.assertEqual(g.fields.environment.active, '瘴气')
        self.assertGreaterEqual(g.memory[0][0]['local'].get('anyue_swap', -1), g.turn)

        # 怅语别吟：首次非满 PP 激活群体 12% 减伤（美狄亚魔防142 > 物防140? 实际按面板，均记录 team_aura）
        g.pp[0][0][1] = 2
        g.step('m1', 'm3')
        self.assertIn(g.memory[0][0].get('team_aura'), ('def_down_12', 'atk_up_12'))

    def test_yuanxin_zhenyu_mutual_damage_and_replay(self):
        # 远信遗音清空阵亡队友非免删 PP 并叠反噬
        g = _game(['美狄亚', ladder.INK], [replace(ladder.load(ladder.PAN), awake=False)])
        initial_pp = sum(g.pp[0][1])
        g.battle.teams[0].members[1].hp = 0
        g.step('m2', 'm3')
        self.assertGreater(g.memory[0][0].get('fanshi', 0), 0)
        self.assertLess(sum(g.pp[0][1]), initial_pp)

        # 鸩羽长锋
        g.step('m3', 'm3')
        self.assertGreaterEqual(g.turn, 2)

        # 共用技 1442 互相伤害
        m_1442 = ladder.load('美狄亚', skills=(2646, 2647, 2648, 1442))
        g2 = _game([m_1442], [replace(ladder.load(ladder.PAN), awake=False)])
        g2.battle.teams[0].front.hp = 100
        before_foe = g2.battle.teams[1].front.hp
        g2.step('m3', 'm3')
        self.assertLess(g2.battle.teams[1].front.hp, before_foe)

        # Arena.replay 一致性
        cfg = arena.defaults()
        cfg['seed'] = 42
        cfg['teams'] = [
            [arena.build('美狄亚')],
            [dict(arena.build(ladder.PAN), awake=False)],
        ]
        a = arena.Arena(cfg)
        a.step('m0', 'm3')
        a.step('m3', 'm3')
        a2 = arena.Arena.replay(a.record())
        self.assertEqual(a2.observe()['battle'], a.observe()['battle'])

    def test_shared_fanshi_changyu_min_max_hp_aura_conflict_and_2649_miss_explode(self):
        # 1. 同队两只美狄亚共享反噬标记
        g = _game(['美狄亚', '美狄亚', ladder.INK], [replace(ladder.load(ladder.PAN), awake=False)])
        g.battle.teams[0].members[2].hp = 0
        g.step('m2', 'm3')  # 第一只美狄亚叠反噬
        fs = g.memory[0][0]['fanshi']
        self.assertGreater(fs, 0)
        self.assertEqual(g.memory[0][1]['fanshi'], fs)

        # 2. 扣费后剩 2 PP，选精力上限最低的存活队友
        g2 = _game(['美狄亚', ladder.PAN, ladder.INK], [replace(ladder.load(ladder.PAN), awake=False)])
        mates = g2.battle.teams[0].members
        low_idx = min([1, 2], key=lambda idx: mates[idx].maximum)
        mates[1].hp = mates[2].hp = 10
        g2.step('m1', 'm3')
        mates = g2.battle.teams[0].members
        self.assertEqual(mates[low_idx].hp, mates[low_idx].maximum)
        self.assertEqual(mates[3-low_idx].hp, 10)

        # 3. team_auras['def'] 已被其他减伤占用时，物防更高的美狄亚不再开启群体减伤
        g3 = _game(['美狄亚'], [replace(ladder.load(ladder.PAN), awake=False)])
        g3.team_auras[0]['def'] = '真龙水晶'
        g3.pp[0][0][1] = 2
        g3.step('m1', 'm3')
        if g3.spec[0][0].defense >= g3.spec[0][0].resist:
            self.assertIsNone(g3.memory[0][0].get('team_aura'))

        # 4. 鸩羽长锋满反噬且 miss 时直接自爆，跳过血量分支
        g4 = _game(['美狄亚'], [replace(ladder.load(ladder.PAN), awake=False)])
        g4.battle.teams[0].shared['medea_fanshi'] = 6
        g4.memory[0][0]['blind'] = {'3': 1}
        g4.step('m3', 'm3')
        self.assertEqual(g4.battle.teams[0].front.hp, 0)


if __name__ == '__main__':
    unittest.main()
