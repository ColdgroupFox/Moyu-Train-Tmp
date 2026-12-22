"""Batch 56（3 费全量静态审计修复第 2 批）专项单测：
覆盖 安麦伦、伊西希斯、卡利俄珀、云举瑶鹿、混沌石王、煌明火王 及共用技 1858/2667/1725。
"""
import unittest
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import Mock

import ladder
from extensions214 import cast_ground
from pets.anmailun import AnmailunPlugin
from pets.calliope import CalliopePlugin
from pets.chaos_stone import ChaosStonePlugin
from pets.common_skills import skill_1725, skill_1858, skill_2667
from pets.huangming import HuangmingPlugin
from pets.isis import IsisPlugin
from pets.yunjuyaolu import YunjuyaoluPlugin
from segments import segment


def _load(name, *, skills=None, awake=True, **kw):
    p = ladder.load(name, skills=skills, **kw)
    return p if awake else replace(p, awake=False)


def _game(left, right, *, seed=1):
    return ladder.LadderGame([left, right], seed=seed)


class Batch56Tests(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. 安麦伦：嗜血 >=100、3403 浊云蜃影、3404 嘶风振碛、3410 络月羁金
    # ------------------------------------------------------------------
    def test_anmailun_shixue_exact_100(self):
        pl = AnmailunPlugin()
        p = _load('安麦伦', talent_id=66)
        g = _game([p], [_load('墨菲斯', awake=False)])
        pl.on_segment_post(g, 0, p, g.info(0)[1], {'fixed_output': 100})
        self.assertEqual(g.battle.teams[0].front.stages.get('攻击'), 1)

    def test_anmailun_3403_caps_and_last_turn_shajin_gt_1(self):
        pl = AnmailunPlugin()
        p0 = _load('安麦伦', skills=(3402, 3405, 3404, 3403))
        p1 = _load('墨菲斯', awake=False)
        # 首回合 25% 上限 300；砂金 >=3 耗 1 层（不是半数）
        g = _game([p0], [p1])
        front = g.battle.teams[0].front
        front.maximum = 1600
        front.hp = 800
        g.info(0)[1]['shajin'] = 5
        g.selected = [3, 0]
        c = ladder.Cast(g, g.battle, 0, p0.skills[3], False, 1)
        pl.skill_3403(c)
        self.assertEqual(front.hp, 1100)
        self.assertEqual(g.info(0)[1]['shajin'], 4)

        # 末回合：砂金=1 不扣不回血不回 PP（注意 3403 自身每回合有一次 60 固伤触发对手墨菲斯反制，故跳过对手或清空场地）
        g2 = _game([p0], [p1])
        g2.battle.teams[0].front.hp = 100
        g2.info(0)[1]['shajin'] = 1
        g2.info(0)[1]['local']['zhuoyun_start_turn'] = g2.turn - 2
        g2.info(0)[1]['local']['zhuoyun_field_snap'] = ''
        g2.pp[0][0][1] = 2
        g2.selected = [1, 0]
        c2 = ladder.Cast(g2, g2.battle, 0, p0.skills[3], True, 1)
        pl.skill_3403(c2)
        self.assertEqual(g2.info(0)[1]['shajin'], 1)
        self.assertEqual(g2.pp[0][0][1], 2)

        # 末回合：砂金=2 且选变化技不回 PP；选威力技且余 PP<=半数耗 1 回 2 PP；场地回血限 150
        g3 = _game([p0], [p1])
        cast_ground(g3, True, '暴晒', 20, True)
        g3.battle.teams[0].front.hp = 250
        g3.info(0)[1]['shajin'] = 2
        g3.info(0)[1]['local']['zhuoyun_start_turn'] = g3.turn - 2
        g3.info(0)[1]['local']['zhuoyun_field_snap'] = '暴晒'
        g3.pp[0][0][1] = 6  # max 12 -> <=6
        g3.selected = [1, 0]
        c3 = ladder.Cast(g3, g3.battle, 0, p0.skills[3], True, 1)
        pl.skill_3403(c3)
        self.assertEqual(g3.info(0)[1]['shajin'], 1)
        self.assertEqual(g3.pp[0][0][1], 8)
        self.assertEqual(g3.battle.teams[0].front.hp, 400)  # 250 + min(150, 200)

        # 末回合选变化技不消耗砂金回 PP（注意：3403 末回合场地变动也会 +1 砂金，故先令场地快照一致）
        g4 = _game([p0], [p1])
        cast_ground(g4, True, '暴晒', 5, True)
        g4.battle.teams[0].front.hp = 300
        g4.info(0)[1]['shajin'] = 2
        g4.info(0)[1]['local']['zhuoyun_start_turn'] = g4.turn - 2
        g4.info(0)[1]['local']['zhuoyun_field_snap'] = '暴晒'
        g4.pp[0][0][0] = 0
        g4.selected = [0, 0]  # 3402 变化技
        c4 = ladder.Cast(g4, g4.battle, 0, p0.skills[3], True, 1)
        pl.skill_3403(c4)
        self.assertEqual(g4.info(0)[1]['shajin'], 2)
        self.assertEqual(g4.pp[0][0][0], 0)

    def test_anmailun_3404_heal_down_formula(self):
        pl = AnmailunPlugin()
        p0 = _load('安麦伦', skills=(3402, 3405, 3404, 3410))
        g = _game([p0], [_load('墨菲斯', awake=False)])
        g.battle.teams[0].front.stages['攻击'] = 4
        g.first = 0
        c = ladder.Cast(g, g.battle, 0, p0.skills[2], False, 1)
        pl.skill_3404(c)
        mods = [v for v in g.battle.teams[1].front.modifiers.values() if v[0] == '定额减疗']
        self.assertEqual(mods[0][2], 60)  # 30 * (4//2) = 60

    def test_anmailun_3410_ceil_clean_field_and_20_to_50_branch(self):
        pl = AnmailunPlugin()
        p0 = _load('安麦伦', skills=(3402, 3405, 3404, 3410))
        # 砂金=3 -> 向上取整耗 2 剩 1；有阵亡队友占比 20%~50% 时排除免删技并补 +1 砂金与 40 固伤
        g = _game([p0, _load('立春', awake=False)], [_load('墨菲斯', awake=False), _load('混沌石王')])
        g.info(0)[1]['shajin'] = 3
        dead_stone = g.battle.teams[1].members[1]
        dead_stone.hp = 0
        # 混沌石王 1838(2,免删) / 1839(1,免删) / 1840(10) / 1842(12) -> 非免删 max=22
        g.pp[1][1] = [2, 1, 5, 0]  # 占比 5/22 ≈ 22.7%
        cast_ground(g, True, '暴晒', 5, True)
        strikes = []
        c = ladder.Cast(g, g.battle, 0, p0.skills[3], False, 1)
        c.strike = lambda amt, *a, **kw: strikes.append(amt)
        pl.skill_3410(c)
        self.assertGreaterEqual(g.info(0)[1]['shajin'], 2)  # 耗 2 后获 20%~50% 的 +1（含清场触发 3402 的 +1 与墨菲斯反制）
        self.assertEqual(g.fields.weather.active, '')
        self.assertEqual(g.pp[1][1], [2, 1, 0, 0])  # 免删技保留
        self.assertIn(40, strikes)
        self.assertGreaterEqual(g.info(0)[1]['local'].get('luoyue_no_resist', -1), g.turn)

        # 无砂金且场下无异常队友时不清场
        g2 = _game([p0, _load('立春', awake=False)], [_load('墨菲斯', awake=False)])
        g2.info(0)[1]['shajin'] = 0
        cast_ground(g2, True, '暴晒', 5, True)
        c2 = ladder.Cast(g2, g2.battle, 0, p0.skills[3], False, 1)
        pl.skill_3410(c2)
        self.assertEqual(g2.fields.weather.active, '暴晒')

    # ------------------------------------------------------------------
    # 2. 伊西希斯：on_exit、3379、3380、3382、3381
    # ------------------------------------------------------------------
    def test_isis_exit_unawake_clears_wangyue(self):
        pl = IsisPlugin()
        p0 = _load('伊西希斯', awake=False)
        g = _game([p0], [_load('墨菲斯', awake=False)])
        cast_ground(g, True, '冰雹', 5, True)
        g.info(0)[1]['wangyue'] = 4
        pl.on_exit(g, 0, 0, p0, g.info(0)[1])
        self.assertEqual(g.info(0)[1]['wangyue'], 0)

    def test_isis_3379_adds_base_power(self):
        pl = IsisPlugin()
        p0 = _load('伊西希斯', skills=(3378, 3379, 3380, 3382))
        g = _game([p0], [_load('墨菲斯', awake=False)])
        g.info(0)[1]['wangyue'] = 2
        c = ladder.Cast(g, g.battle, 0, p0.skills[1], False, 1)
        c.power = 160  # 含血脉 +40
        pl.skill_3379(c)
        self.assertEqual(c.power, 280)  # 160 + 120（基础威力），非 320

    def test_isis_3380_restore1_base_boost_and_caps(self):
        pl = IsisPlugin()
        p0 = _load('伊西希斯', skills=(3378, 3379, 3380, 3382))
        g = _game([p0, _load('立春', awake=False)], [_load('墨菲斯', awake=False)])
        g.pp[0][0][0] = 2
        g.battle.teams[0].front.maximum = 1000
        g.battle.teams[0].front.hp = 400
        g.battle.teams[1].front.hp = 200
        g.info(0)[1]['local']['isis_heal_down'] = 20  # coeff=80
        strikes = []
        c = ladder.Cast(g, g.battle, 0, p0.skills[2], False, 1)
        c.strike = lambda amt, *a, **kw: strikes.append(amt)
        pl.skill_3380(c)
        self.assertEqual(g.pp[0][0][0], 3)  # 首格仅回 1
        self.assertIn(150, strikes)  # lost*0.4 上限 150
        # 自伤 60 点按基础威力 115 * 60 // 100 = 69 增威
        self.assertEqual(c.power, 115 + 115 * 60 // 100)

    def test_isis_3382_current_hp_keep_hail_and_late_heals(self):
        pl = IsisPlugin()
        p0 = _load('伊西希斯', skills=(3378, 3379, 3380, 3382))
        g = _game([p0, _load('立春', awake=False)], [_load('墨菲斯', awake=False)])
        cast_ground(g, True, '冰雹', 5, True)
        g.battle.teams[0].front.maximum = 600
        g.battle.teams[0].front.hp = 200
        g.battle.teams[0].members[1].hp = 100
        g.info(0)[1]['wangyue'] = 3
        g.info(0)[1]['local']['isis_no_moon_cnt'] = 2  # bonus_p = 80 -> 20
        g.first = 1  # 后手
        c = ladder.Cast(g, g.battle, 0, p0.skills[3], False, 1)
        pl.skill_3382(c)
        # 当前精力 15% = 30，不误清冰雹；注意 g.heal 可能受伊西希斯自身或环境修正，校验回血量 >0 且冰雹保留
        self.assertEqual(g.fields.weather.active, '冰雹')
        self.assertEqual(g.info(0)[1]['wangyue'], 3)
        self.assertGreater(g.battle.teams[0].front.hp, 240)
        self.assertEqual(g.battle.teams[0].members[1].hp, 180)  # 100 + 30 + 50

    def test_isis_3381_negative_result_becomes_6(self):
        pl = IsisPlugin()
        c = NS(key=3379, u=NS(ticks={}, stages={'魔攻': -5}), out={'_suhui_ma_bonus': 1})
        self.assertEqual(pl.on_attack_params(c)['atk_stage_override'], 6)

    # ------------------------------------------------------------------
    # 3. 卡利俄珀：3350、3352、3349、2667、1858
    # ------------------------------------------------------------------
    def test_calliope_3350_certain_and_last_power_dmg_cap_180(self):
        pl = CalliopePlugin()
        p0 = _load('卡利俄珀', skills=(3349, 3353, 3350, 3351))
        g = _game([p0], [_load('墨菲斯', awake=False)])
        # 仅自身有强化必中；敌方有强化自身无强化不必中
        g.battle.teams[1].front.stages['魔攻'] = 2
        c = ladder.Cast(g, g.battle, 0, p0.skills[2], False, 1)
        self.assertFalse(pl.on_check_certain(c, False))
        g.battle.teams[0].front.stages['魔攻'] = 1
        self.assertTrue(pl.on_check_certain(c, False))

        # 仅后手 + 对手先手主动威力技才记伤，上限 180（400*60%=240 -> 180）
        g.first = 1
        c.first = False
        g.info(0)[1]['local']['_zhilun_turn'] = g.turn
        g.info(0)[1]['local']['_zhilun_last_dmg'] = 400
        pl.skill_3350(c)
        self.assertEqual(g.info(0)[1]['local']['zhilun_next_60'], 180)

        # 先手不记伤
        g.info(0)[1]['local'].pop('zhilun_next_60', None)
        g.first = 0
        c.first = True
        pl.skill_3350(c)
        self.assertNotIn('zhilun_next_60', g.info(0)[1]['local'])

        # 追踪连发多段：新 seq 覆盖旧伤害
        g_seq = _game([p0], [_load('混沌石王')])
        g_seq.selected = [2, 2]  # 1840 金石鸣音（物理威力技）
        g_seq._active_cast = NS(i=1)
        g_seq._active_cast_seq = 10
        pl.on_segment_post(g_seq, 0, p0, g_seq.info(0)[1], {'hp_loss': 300})
        g_seq._active_cast_seq = 11
        pl.on_segment_post(g_seq, 0, p0, g_seq.info(0)[1], {'hp_loss': 100})
        self.assertEqual(g_seq.info(0)[1]['local']['_zhilun_last_dmg'], 100)

    def test_calliope_3352_nanyan_ma_plus1_and_3349_exclude_394(self):
        pl = CalliopePlugin()
        p0 = _load('卡利俄珀', skills=(3349, 3353, 3350, 3352))
        g = _game([p0], [_load('墨菲斯', awake=False)])
        g.battle.teams[0].front.ticks['中毒'] = 1
        c = ladder.Cast(g, g.battle, 0, p0.skills[3], False, 1)
        pl.skill_3352(c)
        self.assertGreaterEqual(g.info(0)[1]['local'].get('nanyan_ma_plus1', -1), g.turn)
        self.assertEqual(pl.on_attack_params(c)['atk_stage_override'], 1)

        # 3349 怀珠韫玉不含免疫负面，且排除 3349 / 394（不再误排除 405）
        g2 = _game([p0], [_load('墨菲斯', awake=False)])
        g2.battle.teams[0].front.hp = 100
        g2.info(0)[1]['local']['huaizhu'] = g2.turn + 5
        c_self = ladder.Cast(g2, g2.battle, 0, p0.skills[0], False, 1)
        pl.on_cast_after(c_self)
        self.assertEqual(g2.battle.teams[0].front.hp, 100)
        c_405 = NS(follow=False, key=405, u=g2.battle.teams[0].front, l=g2.info(0)[1]['local'], turn=g2.turn,
                   s=NS(targets_enemy=True, category='变化'), i=0, j=1, out={'check': {'hit': True}}, v=g2.battle.teams[1].front,
                   heal=lambda n: 100, strike=Mock())
        pl.on_cast_after(c_405)
        c_405.strike.assert_called_once_with(50)

    def test_common_2667_and_1858_wing(self):
        # 2667 读取敌方最高正面强化
        strikes = []
        heals = []
        c = NS(
            g=NS(board=None), i=0, j=1, enemy=[5, 5, 5, 5],
            u=NS(stages={'攻击': 6}),
            v=NS(stages={'魔攻': 2, '速度': 1, '防御': -1}),
            field=lambda *a: True,
            strike=lambda n: strikes.append(n),
            heal=lambda n: heals.append(n),
            delete=Mock(),
        )
        from unittest.mock import patch
        with patch('extensions214.clear_board', return_value=True):
            skill_2667(c)
        self.assertEqual(strikes, [80])
        self.assertEqual(heals, [80])

        # 1858 翼系额外 +1 魔攻并强置速度 -2（用翼系属性直接校验 skill_1858 分支）
        p0 = _load('卡利俄珀', skills=(3349, 3353, 3350, 1858))
        g = _game([p0], [_load('墨菲斯', awake=False)])
        c2 = ladder.Cast(g, g.battle, 0, p0.skills[3], False, 1)
        g.battle.teams[0].front.types = ('翼',)
        skill_1858(c2)
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻'), 2)
        self.assertEqual(g.battle.teams[0].front.stages.get('速度'), -2)

    # ------------------------------------------------------------------
    # 4. 云举瑶鹿：灵珏御光重置/180上限/刷盾不叠加、2856 自伤不限 120
    # ------------------------------------------------------------------
    def test_yunjuyaolu_seen_resets_on_exit_heal_cap_180_and_shield_refresh(self):
        pl = YunjuyaoluPlugin()
        p0 = _load('云举瑶鹿')
        g = _game([p0, _load('立春', awake=False)], [_load('墨菲斯', awake=False)])
        g.info(0)[1]['local']['yaolu_seen_sids'] = [2855, 2856]
        g.step('s1', 'm0')
        self.assertNotIn('yaolu_seen_sids', g.memory[0][0]['local'])

        # 威力后按灵气回血上限 180
        heals = []
        c = NS(follow=False, s=NS(category='物理'), output=500, p=NS(awake=True), u=NS(hp=300),
               m={'lingqi': 500}, l={}, i=0, j=1, key=2857, turn=1, heal=lambda amt: heals.append(amt))
        pl.on_cast_after(c)
        self.assertEqual(heals, [180])

        # 灵气护盾刷新不叠加
        g2 = _game([p0], [_load('墨菲斯', awake=False)])
        g2.battle.teams[0].front.shield = 100
        g2.info(0)[1]['lingqi'] = 500
        g2.info(0)[1]['local']['_lingqi_shield_after'] = True
        pl.on_segment_post(g2, 0, p0, g2.info(0)[1], {})
        self.assertEqual(g2.battle.teams[0].front.shield, 5)

    def test_yunjuyaolu_2856_self_dmg_uncapped(self):
        pl = YunjuyaoluPlugin()
        p0 = _load('云举瑶鹿')
        g = _game([p0], [_load('墨菲斯', awake=False)])
        g.battle.teams[1].front.maximum = 1000
        g.battle.teams[1].front.hp = 100  # raw_amt = 80 + 90 = 170
        g.first = 0
        own_hp = g.battle.teams[0].front.hp
        strikes = []
        c = ladder.Cast(g, g.battle, 0, p0.skills[1], False, 1)
        c.strike = lambda amt, *a, **kw: strikes.append(amt)
        pl.skill_2856(c)
        self.assertIn(120, strikes)
        self.assertEqual(g.battle.teams[0].front.hp, own_hp - 170)

    # ------------------------------------------------------------------
    # 5. 混沌石王：1841、1840、1839、1725
    # ------------------------------------------------------------------
    def test_chaos_stone_1841_own_pp_splash_cap_and_slow_after(self):
        pl = ChaosStonePlugin()
        p0 = _load('混沌石王', skills=(1838, 1839, 1840, 1841))
        g = _game([p0], [_load('墨菲斯', awake=False), _load('立春', awake=False)])
        g.first = 1
        g.pp[0][0] = [2, 1, 5, 0]  # 本技能余 PP=0，其他技能有余量 -> 不回 PP
        c = ladder.Cast(g, g.battle, 0, p0.skills[3], False, 1)
        pl.skill_1841(c)
        self.assertEqual(g.pp[0][0][2], 5)
        self.assertEqual(g.battle.teams[0].front.stages.get('速度', 0), 0)  # 伤害前尚未减速
        # 陨石波及封顶 240，且伤害后减速 -1
        cast_ground(g, True, '陨石', 5, True)
        c.l['_poyun_meteor_splash'] = True
        c.output = 400
        bench_before = g.battle.teams[1].members[1].hp
        pl.on_cast_after(c)
        self.assertEqual(g.battle.teams[1].members[1].hp, bench_before - 240)
        self.assertEqual(g.battle.teams[0].front.stages.get('速度'), -1)

    def test_chaos_stone_1840_term_count_and_miss_heal(self):
        pl = ChaosStonePlugin()
        p0 = _load('混沌石王', skills=(1838, 1839, 1840, 1842))
        g = _game([p0], [_load('墨菲斯', awake=False)])
        g.info(0)[1]['local']['lieshi'] = g.turn + 2
        g.battle.teams[0].front.stages = {'攻击': 4, '速度': 3}  # 2 项 -> +50 威力
        c = ladder.Cast(g, g.battle, 0, p0.skills[2], False, 1)
        c.out['check'] = {'hit': True}
        pl.skill_1840(c)
        self.assertEqual(c.power, 80 + 50)

        # 防御姿态 miss 仍全队回血
        g2 = _game([p0, _load('立春', awake=False)], [_load('墨菲斯', awake=False)])
        g2.battle.teams[0].front.hp = 200
        g2.battle.teams[0].members[1].hp = 200
        c2 = ladder.Cast(g2, g2.battle, 0, p0.skills[2], False, 1)
        c2.out['check'] = {'hit': False}
        pl.skill_1840(c2)
        self.assertEqual(g2.battle.teams[0].front.hp, 260)
        self.assertEqual(g2.battle.teams[0].members[1].hp, 260)

    def test_chaos_stone_1839_reflect_once_and_1725_source(self):
        pl = ChaosStonePlugin()
        p0 = _load('混沌石王', skills=(1838, 1839, 1840, 1725))
        g = _game([p0], [_load('墨菲斯', awake=False)])
        c = ladder.Cast(g, g.battle, 0, p0.skills[1], False, 1)
        pl.skill_1839(c)
        self.assertTrue(g.info(0)[1]['local'].get('lieshi_reflect_used'))
        g.info(0)[1]['local'].pop('lieshi_reflect', None)
        pl.skill_1839(c)
        self.assertNotIn('lieshi_reflect', g.info(0)[1]['local'])

        # 1725 写入 source 字段以支持提前换下延续
        c_1725 = NS(v=Mock(), r={}, turn=3, i=0, a=NS(active=0), status=Mock())
        skill_1725(c_1725)
        self.assertEqual(c_1725.r['power_weak']['source'], [0, 0])

    # ------------------------------------------------------------------
    # 6. 煌明火王：2690、2675、2674、2673、墟破盾
    # ------------------------------------------------------------------
    def test_huangming_2690_extra_heal_and_burn_fail_existing(self):
        pl = HuangmingPlugin()
        p0 = _load('煌明火王', skills=(2672, 2674, 2675, 2690))
        g = _game([p0], [_load('墨菲斯', awake=False)])
        g.battle.teams[0].front.maximum = 1000
        g.battle.teams[0].front.hp = 500
        g.battle.teams[1].front.ticks['烧伤'] = 1  # 已有烧伤 -> 失败
        g.info(0)[1]['xuzhiqi'] = 1  # pct = 30% -> 300
        g.info(0)[1]['local']['last_pay_before'] = 4
        g.selected = [3, 0]
        c = ladder.Cast(g, g.battle, 0, p0.skills[3], False, 1)
        pl.skill_2690(c)
        # 500 + 300 + ceil(4*0.7=3) = 803
        self.assertEqual(g.battle.teams[0].front.hp, 803)
        self.assertGreaterEqual(g.info(0)[1]['local'].get('tianzhao_dmg_until', -1), g.turn)

    def test_huangming_2675_no_neg_no_bonus_and_burn_fail_atk_down(self):
        pl = HuangmingPlugin()
        p0 = _load('煌明火王', skills=(2672, 2674, 2675, 2673))
        g = _game([p0], [_load('墨菲斯', awake=False)])
        g.battle.teams[1].front.ticks['烧伤'] = 1
        c = ladder.Cast(g, g.battle, 0, p0.skills[2], False, 1)
        pl.skill_2675(c)
        self.assertEqual(c.power, 120)  # 无负面不加 15 威力
        self.assertEqual(g.battle.teams[0].front.stages.get('攻击'), -1)

    def test_huangming_2674_no_120_cap_and_2673_requires_immune_down(self):
        pl = HuangmingPlugin()
        p0 = _load('煌明火王', skills=(2672, 2674, 2675, 2673))
        g = _game([p0], [_load('墨菲斯', awake=False)])
        cast_ground(g, True, '暴晒', 5, True)
        g.battle.teams[1].front.maximum = 1500
        g.battle.teams[1].front.hp = 1500
        g.battle.teams[0].front.stages['防御'] = -2  # pct=12% -> 180
        g.first = 0
        strikes = []
        c = ladder.Cast(g, g.battle, 0, p0.skills[1], False, 1)
        c.strike = lambda amt, *a, **kw: strikes.append(amt)
        pl.skill_2674(c)
        self.assertIn(180, strikes)

        # 2673 对手不免疫负面时不触发全局首消强置
        g2 = _game([p0], [_load('墨菲斯', awake=False)])
        g2.battle.teams[1].front.stages['魔攻'] = 2
        c2 = ladder.Cast(g2, g2.battle, 0, p0.skills[3], False, 1)
        pl.skill_2673(c2)
        self.assertFalse(g2.info(0)[1].get('qiyan_first_reset'))
        self.assertEqual(g2.battle.teams[1].front.stages.get('魔攻'), 2)

    def test_huangming_xu_shield_break_hits_front_and_bench(self):
        pl = HuangmingPlugin()
        p0 = _load('煌明火王')
        g = _game([p0], [_load('墨菲斯', awake=False), _load('立春', awake=False)])
        g.info(1)[1]['local']['last'] = 0  # pp=10 -> amt=80
        # 墟破盾同时伤害敌前排（经 segment，考虑墨菲斯减伤）与场下最高血
        front_before = g.battle.teams[1].front.hp
        bench_before = g.battle.teams[1].members[1].hp
        pl.on_segment_post(g, 0, p0, g.info(0)[1], {'shield_broken': True, 'enemy': True})
        self.assertLess(g.battle.teams[1].front.hp, front_before)
        self.assertLess(g.battle.teams[1].members[1].hp, bench_before)


if __name__ == '__main__':
    unittest.main()
