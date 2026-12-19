"""伊里斯、伊莉斯、艾克斯菲特及 4 个共用候选技回归测试。"""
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


class IrisElisExfettTests(unittest.TestCase):
    def test_iris_and_elis_refraction_bloodline_and_signature_skills(self):
        # 1. 双宠独立加载与场下 7 次威力技触发第 1 次折射（+1 魔攻、+5% 回复、+30 威力、登场重补强化）
        g = _game([ladder.PAN, '伊里斯', '伊莉斯'], [replace(ladder.load(ladder.TEA), awake=False)])
        self.assertEqual(g.spec[0][1].pid, 3422)
        self.assertEqual(g.spec[0][2].pid, 3423)
        for _ in range(7):
            g.battle.teams[0].front.hp = g.battle.teams[0].front.maximum
            g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
            g.step('m3', g.legal(1)[0])
        self.assertEqual(g.memory[0][1]['refract'], 1)
        self.assertEqual(g.memory[0][2]['refract'], 1)
        self.assertEqual(g.battle.teams[0].members[1].stages.get('魔攻'), 1)

        # 换上伊里斯：若登场时魔攻<1也会重补至1，且折射>=1光系获得登场队友非神系克制面（无视星云）并强制重置敌正面
        g.battle.teams[0].members[1].stages['魔攻'] = -2
        g.step('s1', g.legal(1)[0])
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻'), 1)
        g.board = g.board.cast(ground('星云', 3))
        g.battle.teams[1].front.locked = True
        g.battle.teams[1].front.stages['防御'] = 2
        g.memory[0][1]['ally_types'] = ['翼']
        g.step('m2', g.legal(1)[0])  # 光风绣虹（光系）
        ev = [e for e in g.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertEqual(ev['relation'], '2')
        self.assertEqual(g.battle.teams[1].front.stages.get('防御', 0), 0)

        # 2. 3938 幻彩陆离：6 回合曙光/减伤/非光增伤 20%
        g2 = _game(['伊里斯'], [replace(ladder.load(ladder.INK), awake=False)])
        g2.step('m0', 'm0')
        self.assertEqual(g2.fields.weather.active, '曙光')
        self.assertEqual(segment(g2, 0, 200, source=1)['output'], 110)  # 200 - (70 + 10*2) = 110
        g2.step('m1', g2.legal(1)[0])  # 独步云霓（翼系非光）享 +20% 增伤
        self.assertTrue(any(e.get('event') == '效果' and e.get('side') == 0 for e in g2.history[-1]['events']))

        # 3. 3941 一啸长空：敌用变化技删全技 PP 并回独步云霓 PP，连发 2 回合；折射 3 次必中
        g3 = _game(['伊莉斯'], [replace(ladder.load(ladder.PAN), awake=False, dodge=500)])
        g3.memory[0][0]['refract'] = 3
        g3.pp[0][0][1] = 5
        g3.step('m3', 'm0')  # 敌用变化技魔能初现
        self.assertEqual(g3.pp[0][0][1], 6)
        g3.step('m3', 'm0')  # 敌同属性 -> 连发 2 回合
        follow_evs = [e for e in g3.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0 and e['detail'].get('follow')]
        self.assertTrue(len(follow_evs) == 2 or g3.memory[0][0]['local'].get('follow', []).count(3) >= 2)

        # 4. awake=False 时技能型效果正常、血脉不触发
        iris_unawake = replace(ladder.load('伊里斯'), awake=False)
        g4 = _game([ladder.PAN, iris_unawake], [ladder.INK])
        g4.step('m3', 'm0')
        self.assertEqual(g4.memory[0][1].get('radiance', 0), 0)

    def test_shared_candidate_skills_for_iris_and_elis(self):
        iris_shared = ladder.load('伊里斯', skills=(3804, 2280, 2541, 3131))
        # 1. 3804 雪霰铃歌：被抵抗下次威力前召星云；未抵抗当回合固伤 +25%
        g = _game([iris_shared], [replace(ladder.load(ladder.QUEEN), awake=False)])
        g.battle.teams[1].front.stages['闪避'] = -6
        g.step('m0', 'm3')  # 冰打机械 1/2 抵抗
        self.assertTrue(g.memory[0][0]['local'].get('xuexian_next_nebula'))
        g.battle.teams[1].front.hp = g.battle.teams[1].front.maximum
        g.step('m3', g.legal(1)[0])  # 下次威力技前召星云
        self.assertEqual(g.fields.weather.active, '星云')

        # 2. 2280 卦辞：miss 仍触发下回合先手 +2 与复制负面
        g2 = _game([iris_shared], [replace(ladder.load(ladder.INK), awake=False, dodge=9999)])
        g2.battle.teams[1].front.stages['攻击'] = 2
        g2.battle.teams[1].front.stages['防御'] = -2
        g2.step('m1', 'm0')
        self.assertEqual(g2.battle.teams[0].front.stages.get('攻击'), -1)
        self.assertEqual(g2.battle.teams[0].front.stages.get('防御'), -2)
        self.assertEqual(g2.memory[0][0]['local'].get('guaci_prio_turn'), g2.turn + 1)

        # 3. 2541 雷怒：对电/草/龙系必中+20 威；3131 烛天龙焰：烧伤禁疗 1 回合
        g3 = _game([iris_shared], [replace(ladder.load(ladder.DRAGON), awake=False, dodge=9999)])
        g3.step('m2', 'm0')  # 雷怒打龙系必中
        ev = [e for e in g3.history[-1]['events'] if e.get('event') == '效果' and e.get('side') == 0][0]['detail']
        self.assertTrue(ev['check']['hit'])
        g3.step('m3', g3.legal(1)[0])  # 烛天龙焰烧伤禁疗
        self.assertGreaterEqual(g3.memory[1][0]['local'].get('blocked', -1), g3.turn)

    def test_exfett_ev_bloodline_and_skills_and_replay(self):
        # 1. EV 编译持久化 + 血脉(1)劣势攻转优势攻获[演算] + 血脉(2)首格电回 PP + 血脉(3) 252 EV 增益
        cfg = arena.defaults()
        ex_cfg = arena.build('艾克斯菲特')
        ex_cfg['ev'] = [252, 252, 0, 0, 0, 0]  # 精力252(+80回血)、物攻252(+50物理威力)
        cfg['teams'][0] = [ex_cfg, arena.build(ladder.INK)]
        cfg['teams'][1] = [dict(arena.build(ladder.TEA), awake=False)]
        a = arena.Arena(cfg)
        self.assertEqual(a.game.spec[0][0].ev, (252, 252, 0, 0, 0, 0))
        a.game.pp[0][0][1] = 5
        a.step('m0', 'm3')  # 3915 思维跳跃(首格电系) -> 回其他技 1 PP，dur=4
        self.assertEqual(a.game.pp[0][0][1], 6)
        self.assertEqual(a.game.fields.weather.active, '雷暴')
        self.assertEqual(a.game.memory[0][0]['local']['durations']['siwei_jump'][1], 4)

        # 3916 算力负载（魔法技，物攻高时转为物理伤害并获[演算]+1，且缩短思维跳跃至倒数第2回合）
        a.step('m1', 'm0')
        self.assertEqual(a.game.memory[0][0]['calc'], 1)
        self.assertEqual(a.game.memory[0][0]['local']['durations']['siwei_jump'][1], 2)

        # 2. 3918 结构转换：按演算追加回合，且当回合主动威力 <=200 转物理固伤
        ex_full = ladder.load('艾克斯菲特', skills=(3915, 3916, 3917, 3918), ev=(252, 252, 0, 0, 0, 0))
        g2 = _game([ex_full], [replace(ladder.load(ladder.QUEEN), awake=False)])
        g2.battle.teams[1].front.stages['闪避'] = -6
        g2.memory[0][0]['calc'] = 1
        g2.step('m3', 'm3')  # 结构转换追加 1 回合
        self.assertTrue(g2.memory[0][0]['local'].get('follow') or any(
            e.get('event') == '效果' and e.get('side') == 0 and e['detail'].get('follow') for e in g2.history[-1]['events']
        ))

        # 3. 3919 算法优化：3 演算召雷暴+清环境+耗 2 演算追加 1 回合
        ex_opt = ladder.load('艾克斯菲特', skills=(3915, 3916, 3917, 3919), ev=(252, 252, 0, 0, 0, 0))
        g3 = _game([ex_opt], [replace(ladder.load(ladder.TEA), awake=False)])
        g3.board = g3.board.cast(ground('龙阵', 3))
        g3.memory[0][0]['calc'] = 3
        g3.step('m3', 'm0')
        self.assertEqual(g3.fields.environment.active, '')
        self.assertEqual(g3.fields.weather.active, '雷暴')
        self.assertEqual(g3.memory[0][0]['calc'], 2)  # 3 - 2 + 1(劣势类型再获1层)

        # 4. Arena.replay() 确定性一致
        rec = a.record()
        self.assertEqual(arena.Arena.replay(rec).observe()['battle'], a.observe()['battle'])

    def test_audit_regressions_iris_shared_and_exfett(self):
        # 3804 雪霰铃歌未被抵抗时，自身威力后固伤 30*ice_cnt 同步吃到 +25% 增幅
        iris_shared = ladder.load('伊里斯', skills=(3804, 2280, 2541, 3131))
        g = _game([iris_shared], [replace(ladder.load(ladder.DRAGON), awake=False)])
        g.battle.teams[1].front.stages['闪避'] = -6
        g.step('m0', 'm3')  # 冰打龙 2 倍克制
        self.assertEqual(g.memory[0][0]['local'].get('xuexian_fixed_up_turn'), g.turn)

        # 艾克斯菲特：未觉醒时即使触发 3916 也不触发 3917 EV 效果
        ex_unawake = replace(ladder.load('艾克斯菲特', skills=(3915, 3916, 3917, 3918), ev=(252, 252, 252, 252, 252, 252)), awake=False)
        g2 = _game([ex_unawake], [replace(ladder.load(ladder.TEA), awake=False)])
        g2.step('m1', 'm3')  # 3916
        g2.battle.teams[1].front.stages['攻击'] = 3
        g2.step('m2', g2.legal(1)[0])  # 3917 迭代跃升（未觉醒不重置敌物攻）
        self.assertEqual(g2.battle.teams[1].front.stages.get('攻击'), 3)
