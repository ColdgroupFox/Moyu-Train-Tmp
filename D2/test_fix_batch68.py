"""Batch 68 专项单测：10 只 1 费宠 + 2 个纯 1 费共用技（1310 / 3186）。"""
import unittest

import ladder
from phases import remaining_sustain
from pets.common_skills import skill_1310, skill_3186


def _make_cast(
    pet_name,
    skills,
    foe_name='琴澜鸣鹤',
    foe_skills=None,
    sid_idx=0,
    first=True,
    foe_bench=None,
    ally_bench=None,
    seed=1,
    talent=None,
    awake=True,
):
    p = ladder.load(pet_name, skills=skills)
    if talent is not None:
        object.__setattr__(p, 'talent_id', talent)
    object.__setattr__(p, 'awake', awake)
    foe = ladder.load(foe_name, skills=foe_skills) if foe_skills else ladder.load(foe_name)
    t0 = [p] + list(ally_bench or [])
    t1 = [foe] + list(foe_bench or [])
    g = ladder.LadderGame([t0, t1], seed=seed)
    g.before = [0, 0]
    g.first = 0 if first else 1
    g.selected = [sid_idx, 0]
    return ladder.Cast(g, g.battle, 0, p.skills[sid_idx], False, 1)


class Batch68Tests(unittest.TestCase):
    # ---- 2881 冬瓜吨吨 ----
    def test_donggua_3767_shield_break_by_first_foe_deletes_pp(self):
        c = _make_cast('冬瓜吨吨', (3766, 3767, 2165, 1725), sid_idx=1, first=False)
        c.g.cast_weather = None
        c.field('阴雨', 4, True)
        c.plugin.skill_3767(c)
        self.assertTrue(c.l.get('fangua_shield_watch'))
        self.assertGreater(c.u.shield, 0)

        # 对手先手破盾：立即删对手该先手技能 2 PP
        c.g.selected[1] = 0
        foe_pp_before = c.enemy[0]
        c.g._segment_enemy_skill = True
        c.g.first = 1
        c.plugin.on_segment_post(c.g, 0, c.p, c.m, {'enemy': True, 'shield_broken': True})
        self.assertEqual(c.enemy[0], max(0, foe_pp_before - 2))
        self.assertFalse(c.l.get('fangua_shield_watch'))

        # 对手后手破盾：不删除 PP
        c2 = _make_cast('冬瓜吨吨', (3766, 3767, 2165, 1725), sid_idx=1, first=True)
        c2.l['fangua_shield_watch'] = True
        c2.g.selected[1] = 0
        foe_pp2 = c2.enemy[0]
        c2.g._segment_enemy_skill = True
        c2.g.first = 0
        c2.plugin.on_segment_post(c2.g, 0, c2.p, c2.m, {'enemy': True, 'shield_broken': True})
        self.assertEqual(c2.enemy[0], foe_pp2)

    def test_donggua_3767_after_resist_cap_and_effective_splash(self):
        # 抵抗追固伤上限 150
        c = _make_cast('冬瓜吨吨', (3766, 3767, 2165, 1725), sid_idx=1)
        c.l['fangua_after'] = True
        c.out['relation'] = '1/2'
        c.u.shield = 200
        foe_hp = c.v.hp
        c.plugin.on_cast_after(c)
        self.assertEqual(foe_hp - c.v.hp, 150)

        # 克制波及：双方全部强化等级绝对值之和 * 5 + 10 * 敌方场下存活数
        bench_foe = ladder.load('琴澜鸣鹤')
        c2 = _make_cast('冬瓜吨吨', (3766, 3767, 2165, 1725), sid_idx=1, foe_bench=[bench_foe])
        c2.l['fangua_after'] = True
        c2.out['relation'] = '2'
        c2.u.change('攻击', 2, force=True)
        c2.u.change('速度', -1, force=True)
        c2.v.change('魔攻', 3, force=True)
        c2.v.change('防御', -2, force=True)
        # 绝对值之和 = 2+1+3+2 = 8 -> 5*8 + 10*1 = 50
        mate_hp = c2.d.members[1].hp
        c2.plugin.on_cast_after(c2)
        self.assertEqual(mate_hp - c2.d.members[1].hp, 50)

    # ---- 2985 权天使·肆意 ----
    def test_quantianshi_2732_2735_2753_2733(self):
        # 2732 青霄松风：全部 8 回合
        c = _make_cast('权天使·肆意', (2732, 2733, 2734, 2735), sid_idx=0)
        c.plugin.skill_2732(c)
        self.assertEqual(remaining_sustain(c.l, 'immune', c.turn), 8)
        self.assertEqual(remaining_sustain(c.l, 'negative', c.turn), 8)
        self.assertEqual(remaining_sustain(c.l, 'qingxiao', c.turn), 8)
        self.assertEqual(c.g.fields.weather.active, '曙光')
        self.assertEqual(c.g.fields.weather.rounds, 8)

        # 2735 乘风万里：无 400/500 上限
        c2 = _make_cast('权天使·肆意', (2732, 2733, 2734, 2735), sid_idx=3)
        c2.v.maximum = 4000
        c2.v.hp = 1000  # lost = 3000 -> 20% = 600 (> 400)
        c2.l['chengfeng_after'] = True
        c2.plugin.on_cast_after(c2)
        self.assertEqual(1000 - c2.v.hp, 600)

        c2b = _make_cast('权天使·肆意', (2732, 2733, 2734, 2735), sid_idx=3)
        c2b.v.maximum = 4000
        c2b.v.hp = 1000  # lost = 3000 -> 曙光 25% = 750 (> 500)
        c2b.field('曙光', 5, True)
        c2b.l['chengfeng_after'] = True
        c2b.plugin.on_cast_after(c2b)
        self.assertEqual(1000 - c2b.v.hp, 750)

        # 2753 平地花式：物防 -6 但不免疫负面时，应走 100 固伤分支而非 200 删全 2PP
        c3 = _make_cast('权天使·肆意', (2732, 2733, 2734, 2753), sid_idx=3)
        c3.v.change('防御', -6, force=True)
        c3.v.immunity = ['烧伤']
        foe_hp = c3.v.hp
        foe_pp = list(c3.enemy)
        c3.plugin.skill_2753(c3)
        self.assertEqual(foe_hp - c3.v.hp, 100)
        self.assertEqual(list(c3.enemy), foe_pp)

        # 2733 飞宇云浮：魔攻上限 3 级
        c4 = _make_cast('权天使·肆意', (2732, 2733, 2734, 2735), sid_idx=1)
        c4.u.change('魔攻', 3, force=True)
        c4.plugin.skill_2733(c4)
        self.assertEqual(c4.u.stages.get('魔攻', 0), 3)

    # ---- 3004 阿努拉尼 ----
    def test_anulani_2799_2798_2797(self):
        # 2799 后手抵抗：其他技 +1 PP，本技能额外 +1 PP
        c = _make_cast('阿努拉尼', (2796, 2797, 2798, 2799), sid_idx=3, first=False)
        c.own[:] = [1, 1, 1, 1]
        c.l['shihun_after'] = True
        c.out['relation'] = '1/2'
        c.plugin.on_cast_after(c)
        self.assertEqual(c.own, [2, 2, 2, 2])

        # 2799 miss：前半段必中(+1 物攻、删本回合 2 PP / 或净化回 PP) 照常生效，且保留 2796 miss 触发
        c2 = _make_cast('阿努拉尼', (2796, 2797, 2798, 2799), sid_idx=3, first=True)
        c2.l['youming'] = c2.turn + 2
        c2.r['last'] = 1
        c2.g.selected[1] = 0
        c2.u.hp = c2.u.maximum - 200
        foe_pp0 = c2.enemy[0]
        foe_pp1 = c2.enemy[1]
        c2.plugin.on_cast_miss(c2)
        self.assertEqual(c2.u.stages.get('攻击', 0), 1)
        self.assertEqual(c2.enemy[0], max(0, foe_pp0 - 2))
        self.assertLess(c2.enemy[1], foe_pp1)
        self.assertFalse(c2.l.get('shihun_after'))
        self.assertNotIn(2799, c2.plugin.independent_skills)

        # 2798 防御性断言：reset() 仅重置正面强化，保留负面强化
        c3 = _make_cast('阿努拉尼', (2796, 2797, 2798, 2799), sid_idx=2)
        c3.u.change('攻击', 2, force=True)
        c3.u.change('防御', -2, force=True)
        c3.v.change('魔攻', -3, force=True)
        c3.plugin.skill_2798(c3)
        self.assertNotIn('攻击', c3.u.stages)
        self.assertEqual(c3.u.stages.get('防御'), -2)
        self.assertEqual(c3.v.stages.get('魔攻'), -3)

        # 2797 on_ko：忽略免删槽位
        dead_mate = ladder.load('琴澜鸣鹤')
        c4 = _make_cast('阿努拉尼', (2796, 2797, 2798, 2799), sid_idx=1, foe_bench=[dead_mate])
        c4.l['wangling'] = c4.turn + 2
        c4.d.members[1].hp = 0
        c4.d.members[1].defence['protected'] = (0,)
        c4.g.pp[1][1][:] = [10, 0, 0, 0]
        foe_active_pp0 = c4.enemy[0]
        c4.plugin.on_ko(c4.g, 0, 0, c4.p, c4.m, lambda *a, **kw: None)
        # 仅免删槽有 PP -> 视作无剩余 PP，保护槽未被清零且额外删场上 1 PP
        self.assertEqual(c4.g.pp[1][1][0], 10)
        self.assertEqual(c4.enemy[0], max(0, foe_active_pp0 - 3))

    # ---- 3130 潞虹 + 1310 迷之微笑 ----
    def test_luhong_3162_3163_3164_and_1310(self):
        # 3162 魔攻上限 3 级
        c = _make_cast('潞虹', (3162, 3163, 3164, 1310), sid_idx=0)
        c.l['yunqi'] = c.turn + 3
        c.l['yunqi_set_turn'] = c.turn - 1
        c.u.change('魔攻', 3, force=True)
        c.plugin.on_cast_after(c)
        self.assertEqual(c.u.stages.get('魔攻', 0), 3)

        # 3163 仅回复对手场下当前精力最低存活宠（靠左优先）
        b1 = ladder.load('琴澜鸣鹤')
        b2 = ladder.load('琴澜鸣鹤')
        c2 = _make_cast('潞虹', (3162, 3163, 3164, 1310), sid_idx=1, foe_bench=[b1, b2])
        c2.d.members[1].hp = 200
        c2.d.members[2].hp = 100
        c2.l['wuyeti_after'] = True
        amt = c2.p.magic * 20 // 100
        c2.plugin.on_cast_after(c2)
        self.assertEqual(c2.d.members[1].hp, 200)
        self.assertEqual(c2.d.members[2].hp, 100 + amt)

        # 3164 对敌方不锁 1 血
        c3 = _make_cast('潞虹', (3162, 3163, 3164, 1310), sid_idx=2)
        c3.v.hp = 10
        c3.plugin.skill_3164(c3)
        self.assertEqual(c3.v.hp, 0)

        # 1310 先净化再造成固伤
        c4 = _make_cast('潞虹', (3162, 3163, 3164, 1310), sid_idx=3)
        c4.u.ticks['中毒'] = 1
        c4.u.change('攻击', -1, force=True)
        order = []
        orig_strike = c4.strike

        def spy_strike(n, *a, **kw):
            order.append(('strike', len(c4.u.ticks), sum(1 for v in c4.u.stages.values() if v < 0), n))
            return orig_strike(n, *a, **kw)

        c4.strike = spy_strike
        skill_1310(c4)
        self.assertEqual(order[0][0], 'strike')
        self.assertEqual(order[0][1], 0)
        self.assertEqual(order[0][2], 0)
        self.assertEqual(order[0][3], 110)  # 10 + 50 * 2

    # ---- 3141 虹霞翼虫 ----
    def test_hongxia_3187_3188_3189_3190_1397(self):
        # 3187 仅回场下存活，公式 10 * (基础先手 + 起舞)
        ally = ladder.load('琴澜鸣鹤')
        c = _make_cast('虹霞翼虫', (3187, 3188, 3189, 3190), sid_idx=0, ally_bench=[ally])
        c.field('阴雨', 4, True)
        c.l['qiwu'] = 2
        c.u.hp = 100
        c.a.members[1].hp = 100
        c.plugin.skill_3187(c)
        self.assertEqual(c.u.hp, 450)  # 仅吃到 350，不吃清场回血
        self.assertEqual(c.a.members[1].hp, 100 + 10 * (c.s.priority + 2))

        # 3188 del_n = max(0, 3 - qiwu) & 排除自身槽位 & 4回合护盾不含自身
        ally2 = ladder.load('琴澜鸣鹤')
        c2 = _make_cast('虹霞翼虫', (3187, 3188, 3189, 3190), sid_idx=1, ally_bench=[ally2])
        c2.own[:] = [5, 0, 5, 5]
        c2.enemy[:] = [5, 8, 5, 5]
        c2.plugin.skill_3188(c2)  # qiwu -> 1, del_n = 2
        self.assertEqual(c2.l['qiwu'], 1)
        self.assertEqual(c2.enemy[1], 6)
        self.assertEqual(c2.own[1], 0)  # 自身槽位不回
        self.assertEqual(c2.own[0], 7)  # 其他最少靠左槽位 +2

        c2.l['lingbo_expel'] = True
        c2.plugin.on_round_end_team(c2.g, 0, 0)
        self.assertEqual(c2.g.battle.teams[0].shared['next_entry_shield'], 50)

        # 3189 先手波及上限 60，后手不波及
        foe_b = ladder.load('琴澜鸣鹤')
        c3 = _make_cast('虹霞翼虫', (3187, 3188, 3189, 3190), sid_idx=2, first=True, foe_bench=[foe_b])
        c3.l['tiaozhu_after'] = True
        c3.output = 300
        mb_hp = c3.d.members[1].hp
        c3.plugin.on_cast_after(c3)
        self.assertEqual(mb_hp - c3.d.members[1].hp, 60)

        foe_b2 = ladder.load('琴澜鸣鹤')
        c3b = _make_cast('虹霞翼虫', (3187, 3188, 3189, 3190), sid_idx=2, first=False, foe_bench=[foe_b2])
        c3b.l['tiaozhu_after'] = True
        c3b.output = 300
        mb_hp2 = c3b.d.members[1].hp
        c3b.plugin.on_cast_after(c3b)
        self.assertEqual(c3b.d.members[1].hp, mb_hp2)

        # 3190 无属性物理固伤 roll=100 上限 120 / 240
        c4 = _make_cast('虹霞翼虫', (3187, 3188, 3189, 3190), sid_idx=3)
        c4.r['previous_cast'] = 0
        c4.g.selected[1] = 0
        object.__setattr__(c4.q.skills[0], 'power', 500)
        foe_hp = c4.v.hp
        c4.plugin.skill_3190(c4)
        self.assertEqual(foe_hp - c4.v.hp, 240)

        # 1397 扫尾降防延后到伤害后
        c5 = _make_cast('虹霞翼虫', (3187, 3188, 3189, 1397), sid_idx=3)
        c5.plugin.skill_1397(c5)
        self.assertEqual(c5.v.stages.get('防御', 0), 0)
        c5.output = 100
        c5.plugin.on_cast_after(c5)
        self.assertEqual(c5.v.stages.get('防御', 0), -1)

    # ---- 3238 赤翼牦牛 ----
    def test_chiyi_maoniu_all_fixes(self):
        # 3440 先手固伤 20%威+10%血 上限 120，怒火值等额
        c = _make_cast('赤翼牦牛', (3438, 3439, 3440, 3441), sid_idx=2, first=True)
        c.l['fenyun_after'] = True
        c.output = 400
        c.u.hp = 600  # 80 + 60 = 140 -> 120
        foe_hp = c.v.hp
        c.plugin.on_cast_after(c)
        self.assertEqual(foe_hp - c.v.hp, 120)
        self.assertEqual(c.m['nuhuo'], 120)

        # 3440 重置 1 级双防向上取整降 1 级
        c2 = _make_cast('赤翼牦牛', (3438, 3439, 3440, 3441), sid_idx=2)
        c2.v.change('攻击', 1, force=True)
        c2.plugin.skill_3440(c2)
        self.assertEqual(c2.u.stages.get('防御', 0), -1)
        self.assertEqual(c2.u.stages.get('魔防', 0), -1)

        # 反刍 2.① 连用消耗怒火上限 120 并追等额固伤
        c3 = _make_cast('赤翼牦牛', (3438, 3439, 3440, 3441), sid_idx=2)
        c3.l['previous_cast'] = 2
        c3.m['nuhuo'] = 600  # 25% = 150 -> cap 120
        foe_hp3 = c3.v.hp
        c3.plugin.on_cast_before_script(c3, True)
        self.assertEqual(c3.m['nuhuo'], 480)
        self.assertEqual(foe_hp3 - c3.v.hp, 120)

        # 反刍 2.② 护盾不叠加，焰影 +1
        c4 = _make_cast('赤翼牦牛', (3438, 3439, 3440, 3441), sid_idx=2)
        c4.m['nuhuo'] = c4.u.maximum
        c4.m['yanying'] = 1
        c4.u.shield = 80
        c4.plugin.on_cast_passive(c4)
        self.assertEqual(c4.u.shield, 80)  # max(80, 50)
        self.assertEqual(c4.m['yanying'], 2)

        # 反刍 1 取原始伤害值 output 而非 after_shield
        c5 = _make_cast('赤翼牦牛', (3438, 3439, 3440, 3441), sid_idx=2)
        c5.g._segment_power = True
        c5.plugin.on_segment_post(c5.g, 0, c5.p, c5.m, {'output': 220, 'after_shield': 100})
        self.assertEqual(c5.m['nuhuo'], 70)

    # ---- 3249 轰鼓元帅 ----
    def test_honggu_yuanshuai_all_fixes(self):
        # 3459 向上取整 1 + ceil(lz_pp * 0.4)
        c = _make_cast('轰鼓元帅', (3459, 3460, 3461, 1921), sid_idx=2)
        c.sustain('pingzhen', 3)
        c.l['tianlei'] = 1
        c.own[1] = 2  # 2*0.4=0.8 -> ceil=1 -> extra=2
        params = c.plugin.on_attack_params(c)
        self.assertEqual(params['atk_stage_override'], 2)

        # 3461 威后固伤上限 120
        c2 = _make_cast('轰鼓元帅', (3459, 3460, 3461, 1921), sid_idx=2)
        c2.l['bo_shan_after'] = True
        c2.output = 400
        foe_hp = c2.v.hp
        c2.plugin.on_cast_after(c2)
        self.assertEqual(foe_hp - c2.v.hp, 120)

        # 血脉：非专属技回雷杼 2 PP
        c3 = _make_cast('轰鼓元帅', (3459, 3460, 3461, 1921), sid_idx=3)
        c3.own[1] = 1
        c3.plugin.on_cast_passive(c3)
        self.assertEqual(c3.own[1], 3)

        # 3461 消耗地火重置暴击强化
        c4 = _make_cast('轰鼓元帅', (3459, 3460, 3461, 1921), sid_idx=2)
        c4.l['dihuo'] = 1
        c4.u.critical = 2
        c4.v.change('防御', 1, force=True)
        c4.plugin.skill_3461(c4)
        self.assertEqual(c4.l['dihuo'], 0)
        self.assertEqual(c4.u.critical, 0)

        # 2348 雷暴 4 回合 & 已有雷暴吸取 20% 血回复自身
        c5 = _make_cast('轰鼓元帅', (3459, 3460, 3461, 2348), sid_idx=3)
        c5.plugin.skill_2348(c5)
        self.assertEqual(c5.g.fields.weather.active, '雷暴')
        self.assertEqual(c5.g.fields.weather.rounds, 4)

        c5.u.hp = 100
        foe_hp5 = c5.v.hp
        c5.plugin.skill_2348(c5)
        drained = foe_hp5 - c5.v.hp
        self.assertGreater(drained, 0)
        self.assertEqual(c5.u.hp, 100 + drained)

        # 3460 持地火天气修正抵消暴晒/阴雨并保留雷暴
        c6 = _make_cast('轰鼓元帅', (3459, 3460, 3461, 1921), sid_idx=1)
        c6.l['dihuo'] = 1
        c6.field('雷暴', 4, True)
        c6.scale = 100
        c6.plugin.on_attack_scale(c6)
        self.assertEqual(c6.scale, 135)

        c6.field('暴晒', 4, True)
        c6.scale = 100
        c6.plugin.on_attack_scale(c6)
        self.assertEqual(c6.scale * 140 // 100, 100)

        c6.field('阴雨', 4, True)
        c6.scale = 100
        c6.plugin.on_attack_scale(c6)
        self.assertEqual(c6.scale * 60 // 100, 100)

    # ---- 3257 空灵糖心 + 3186 涤瑕 ----
    def test_kongling_tangxin_3473_and_3186(self):
        c = _make_cast('空灵糖心', (3473, 3474, 3475, 3186), sid_idx=0)
        c.u.hp = 100
        total_pp = sum(s.pp for s in c.p.skills)
        c.plugin.skill_3473(c)
        self.assertEqual(c.l['candy'], total_pp)
        self.assertEqual(c.u.hp, 100 + c.u.maximum * 50 // 100 + total_pp)

        # 相邻队友回血上限 200
        mate = ladder.load('琴澜鸣鹤')
        c2 = _make_cast('空灵糖心', (3473, 3474, 3475, 3186), sid_idx=0, ally_bench=[mate])
        c2.sustain('youtang', 3)
        c2.l['candy'] = 10
        c2.l['previous_selected'] = 0
        c2.l['pp_prev_turn'] = [5, 5, 5, 5]
        c2.own[0] = 0  # diff = 5 -> 50*5=250 -> cap 200
        c2.a.members[1].hp = 100
        c2.plugin.on_round_prepare(c2.g, 0, c2.p, c2.m)
        self.assertEqual(c2.a.members[1].hp, 300)

        # 3186 涤瑕敌免疫负面时物攻上限 3 级
        c3 = _make_cast('空灵糖心', (3473, 3474, 3475, 3186), sid_idx=3)
        c3.v.immune_down = True
        c3.u.change('攻击', 3, force=True)
        skill_3186(c3)
        self.assertEqual(c3.u.stages.get('攻击', 0), 3)

    # ---- 3261 黑小虎 ----
    def test_heixiaohu_all_fixes(self):
        # 3485 不免疫负面，且减威上限 60
        c = _make_cast('黑小虎', (3485, 3486, 3487, 3488), sid_idx=0)
        c.plugin.skill_3485(c)
        self.assertEqual(remaining_sustain(c.l, 'negative', c.turn), 0)
        self.assertFalse(c.u.immune_down)
        c.m['gongli'] = 12
        foe_cast = ladder.Cast(c.g, c.g.battle, 1, c.q.skills[0], False, c.turn)
        self.assertEqual(c.plugin.on_defend_power(foe_cast, 100), 40)

        # 3486 血月 3 回合、删 last、自伤按当前精力 15%、额外回合功力 >=10 加 2
        c2 = _make_cast('黑小虎', (3485, 3486, 3487, 3488), sid_idx=1)
        c2.u.hp = 200
        c2.g.selected[1] = 0
        c2.r['previous_selected'] = 0
        c2.r['last'] = 1
        c2.last = 1
        c2.d.members[0].defence.pop('protected', None)
        c2.enemy[1] = 8
        c2.plugin.skill_3486(c2)
        self.assertEqual(c2.g.fields.weather.active, '血月')
        self.assertEqual(c2.g.fields.weather.rounds, 3)
        self.assertEqual(c2.enemy[1], 4)
        self.assertEqual(c2.u.hp, 170)  # 200 - 200*15//100

        c2.m['gongli'] = 10
        c2.l['tianmo_extra_after'] = True
        c2.plugin.on_cast_after(c2)
        self.assertEqual(c2.m['gongli'], 12)

        # 嗜血固伤 == 100 +1 物攻；降物攻不受 output == 0 限制
        c3 = _make_cast('黑小虎', (3485, 3486, 3487, 3488), sid_idx=1)
        c3.plugin.on_segment_post(c3.g, 0, c3.p, c3.m, {'fixed_loss': 100})
        self.assertEqual(c3.u.stages.get('攻击', 0), 1)
        c3.u.change('攻击', 1, force=True)  # -> 2
        c3.output = 0
        c3.plugin.on_cast_passive(c3)
        self.assertEqual(c3.u.stages.get('攻击', 0), 1)

        # 3488：12 层回全 2 PP；不足 12 层向下取整消耗（如 3 层耗 1 剩 2）
        c4 = _make_cast('黑小虎', (3485, 3486, 3487, 3488), sid_idx=3)
        c4.m['gongli'] = 12
        c4.own[:] = [1, 1, 1, 1]
        c4.plugin.skill_3488(c4)
        self.assertEqual(c4.own, [3, 3, 3, 3])
        self.assertEqual(c4.m['gongli'], 0)

        c4.m['gongli'] = 3
        c4.plugin.skill_3488(c4)
        self.assertEqual(c4.m['gongli'], 2)

    # ---- 3294 雾影灵仙 ----
    def test_wuying_lingxian_all_fixes(self):
        # 3632 仅速度正面强化必中
        c = _make_cast('雾影灵仙', (3634, 3631, 3632, 3633), sid_idx=2)
        c.u.change('魔攻', 2, force=True)
        self.assertFalse(c.plugin.on_check_certain(c, False))
        c.u.change('速度', 1, force=True)
        self.assertTrue(c.plugin.on_check_certain(c, False))

        # 3632 按实际删 PP 数从左往右跳过本技能回 1 PP
        c.r['last'] = 1
        c.last = 1
        c.enemy[1] = 1
        c.own[:] = [1, 1, 1, 1]
        c.plugin.skill_3632(c)
        self.assertEqual(c.enemy[1], 0)
        self.assertEqual(c.own, [2, 1, 1, 1])

        # 3409 仅 hp <= 20% max 且有盾时耗 min(100, shield) 回 1.5 倍，反超则取消换血
        c2 = _make_cast('雾影灵仙', (3634, 3631, 3632, 3409), sid_idx=3)
        c2.u.maximum = 500
        c2.u.hp = 100  # exactly 20%
        c2.u.shield = 120
        c2.v.hp = 200
        c2.plugin.skill_3409(c2)
        self.assertEqual(c2.u.shield, 20)
        self.assertEqual(c2.u.hp, 250)  # 反超 200，不换血
        self.assertEqual(c2.v.hp, 200)

        # 1743 护盾刷新不叠加
        c3 = _make_cast('雾影灵仙', (3634, 3631, 3632, 1743), sid_idx=3)
        c3.u.shield = 100
        c3.plugin.skill_1743(c3)
        self.assertEqual(c3.u.shield, c3.u.maximum)

        # 3634 先手威力技后 +2 速度在 on_cast_after 触发
        c4 = _make_cast('雾影灵仙', (3634, 3631, 3632, 3633), sid_idx=2, first=True)
        c4.l['tengwu'] = c4.turn + 2
        self.assertFalse(hasattr(c4.plugin, 'on_cast_before_script') and 'tengwu' in (c4.plugin.on_cast_before_script.__code__.co_consts))
        c4.plugin.on_cast_after(c4)
        self.assertEqual(c4.u.stages.get('速度', 0), 2)


if __name__ == '__main__':
    unittest.main()
