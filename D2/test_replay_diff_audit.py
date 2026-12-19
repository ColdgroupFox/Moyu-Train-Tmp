"""全回合连续录像 Diff 自动抓 Bug 机单元测试。"""
from pathlib import Path
import tempfile
import unittest
import zipfile

import replay_diff_audit as rda


PAIRED7 = Path(__file__).resolve().parent / 'results' / 'p81_1797238695144' / 'paired-7.zip'


class ReplayDiffAuditTests(unittest.TestCase):
    def test_paired7_full_round_audit(self):
        self.assertTrue(PAIRED7.exists())
        summary, diffs, grouped_top = rda.run(PAIRED7)
        self.assertEqual(summary['局数'], 7)
        self.assertEqual(summary['总回合'], 340)
        self.assertGreaterEqual(summary['成功审计回合数'], 250)
        self.assertIsInstance(diffs, list)
        self.assertIsInstance(grouped_top, list)
        self.assertLessEqual(summary['分类统计'].get('ENGINE_ERR', 0), 5)

    def test_archive_without_manifest_skips_incomplete(self):
        with zipfile.ZipFile(PAIRED7) as src, tempfile.TemporaryDirectory() as td:
            zp = Path(td) / 'no_manifest.zip'
            names = [n for n in src.namelist() if n != 'manifest.json']
            first_stem = sorted(n for n in names if n.endswith('.jsonl'))[0][:-6]
            with zipfile.ZipFile(zp, 'w') as dst:
                dst.writestr(f'{first_stem}.jsonl', src.read(f'{first_stem}.jsonl'))
                dst.writestr(f'{first_stem}.evidence.json', src.read(f'{first_stem}.evidence.json'))
                dst.writestr('broken_only.jsonl', '{"round": 1}\n')
            summary, _, _ = rda.run(zp)
            self.assertEqual(summary['局数'], 1)
            self.assertEqual(summary['跳过残局数'], 1)
            self.assertGreater(summary['成功审计回合数'], 10)

    def test_yaoyang_shenghui_cannot_overwrite_weather(self):
        import ladder
        from extensions214 import cast_ground
        yy = ladder.load('耀阳土王')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[yy], [foe]], seed=42)
        cast_ground(g, 0, '冰雹', 6, True)
        foe_pp_before = sum(g.pp[1][0])
        g.step('m2', 'm0')  # 2040 圣辉地焰在冰雹下召唤沃土失败，不会变为沃土且删对手全技 1PP
        self.assertNotEqual(g.common_field(), '沃土')
        self.assertLess(sum(g.pp[1][0]), foe_pp_before)

        g2 = ladder.LadderGame([[yy], [foe]], seed=42)
        cast_ground(g2, 0, '铁壁', 6, True)
        g2.step('m2', 'm0')  # 铁壁环境下可正常覆盖为沃土
        self.assertEqual(g2.common_field(), '沃土')

    def test_shenhai_chisha_3143_uses_hunt_mark(self):
        import ladder
        from pets.common_skills import skill_3143
        sh = ladder.load('蜃海齿鲨')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[sh], [foe, ladder.load('耀阳土王')]], seed=42)
        r_mem = {'hunt_mark': 4}
        class DummySlot:
            active = 1
        class DummyCtx:
            def __init__(self, game, round_mem):
                self.g = game
                self.i = 0
                self.j = 1
                self.k = 3143
                self.follow = True
                self.u = sh
                self.p = None
                self.v = foe
                self.d = DummySlot()
                self.l = {'miji_slot': 0, 'follow': [3143]}
                self.r = round_mem
            def strike(self, dmg):
                self._dmg = dmg
            def heal(self, dmg):
                pass
            def delete(self, n):
                pass
            def restore(self, n, exclude=None):
                pass
        from unittest.mock import patch
        with patch('rules215.stat', return_value=200):
            skill_3143(DummyCtx(g, r_mem))
        self.assertEqual(r_mem.get('hunt_mark'), 5)
        self.assertNotIn('hunting', r_mem)

    def test_dabizi_dingdong_indicator_heal_ignores_reduction(self):
        from unittest.mock import patch
        import ladder
        from pets import get_plugin
        dd_plugin = get_plugin('大鼻子叮咚')
        dd = ladder.load('大鼻子叮咚')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[dd], [foe]], seed=42)
        l = {'lingluo': 2, 'follow': [3479]}
        class DummyPet:
            awake = True
        class DummySkill:
            category = '变化'
        class DummyCtx:
            def __init__(self, game, last_mem):
                self.g = game
                self.i = 0
                self.l = last_mem
                self.p = DummyPet()
                self.s = DummySkill()
        with patch.object(g, 'heal', wraps=g.heal) as mock_heal:
            dd_plugin.on_cast_passive(DummyCtx(g, l))
            mock_heal.assert_called_once_with(0, 30, source='真实回血')

    def test_mianjing_aila_garble_lifecycle_and_liangzi_dodge(self):
        import ladder
        from pets import get_plugin
        aila = ladder.load('眠境艾拉')
        f1 = ladder.load('塞勒姆')
        f2 = ladder.load('耀阳土王')
        g = ladder.LadderGame([[aila, ladder.load('大鼻子叮咚')], [f1, f2]], seed=42)
        g.step('m0', 'm0')  # 艾拉施放 3920 量子壁垒
        g.step('m1', 'm0')  # 艾拉施放 3921 乱码连袭挂乱码
        self.assertGreaterEqual(g.memory[1][0].get('garble', 0), 1)

        # 验证量子壁垒期间带乱码对手触发 on_defend_dodge
        aila_pl = get_plugin('眠境艾拉')
        class DummySkill:
            targets_enemy = True
        class DummyCast:
            def __init__(self, game):
                self.turn = game.turn
                self.r = game.info(0)[1]['local']
                self.m = game.memory[1][0]
                self.s = DummySkill()
        self.assertEqual(aila_pl.on_defend_dodge(DummyCast(g)), '必闪')

        # 对手换人，场下保留 garble
        g.step('m1', 's1')
        self.assertGreaterEqual(g.memory[1][0].get('garble', 0), 1)

        # 艾拉使用 3922 像素过山车清除场下 garble
        g.step('m2', 'm0')
        self.assertEqual(g.memory[1][0].get('garble', 0), 0)

        # 艾拉换下（on_exit）时敌方全队 garble 清零
        g.memory[1][1]['garble'] = 2
        aila_pl.on_exit(g, 0, 0, aila, g.memory[0][0])
        self.assertEqual(sum(m.get('garble', 0) for m in g.memory[1]), 0)

        # 自身阵亡（on_ko）同样清零敌方全队 garble
        g.memory[1][1]['garble'] = 2
        aila_pl.on_ko(g, 0, 0, aila, g.memory[0][0], lambda *a, **kw: None)
        self.assertEqual(sum(m.get('garble', 0) for m in g.memory[1]), 0)

    def test_dodge_foe_slots_clears_on_foe_switch(self):
        import ladder
        qz = ladder.load('青钟翾狐')
        f1 = ladder.load('塞勒姆')
        f2 = ladder.load('耀阳土王')
        g = ladder.LadderGame([[qz], [f1, f2]], seed=42)
        g.info(0)[1]['local']['dodge_foe_slots'] = {'0': g.turn + 3}
        g.step('m0', 's1')  # 对手换宠
        self.assertNotIn('dodge_foe_slots', g.info(0)[1]['local'])

    def test_xikeli_foe_partner_progress_resets_on_switch(self):
        import ladder
        xk = ladder.load('希柯莉')
        f1 = ladder.load('塞勒姆')
        f2 = ladder.load('耀阳土王')
        g = ladder.LadderGame([[xk, ladder.load('大鼻子叮咚')], [f1, f2]], seed=42)
        g.step('m1', 'm0')  # 对敌 1 次
        self.assertEqual(g.info(0)[1]['local'].get('foe_hit_cnt', {}).get('0'), 1)
        g.step('m1', 's1')  # 对手换宠，0 号槽进度应清零
        self.assertNotIn('0', g.info(0)[1]['local'].get('foe_hit_cnt', {}))
        # 希柯莉换下再换回，未满 3 次进度清零
        g.step('s1', 'm0')
        self.assertNotIn('foe_hit_cnt', g.memory[0][0])

    def test_ailisaiya_shilun_clears_on_exit(self):
        import ladder
        al = ladder.load('爱丽赛亚')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[al, ladder.load('大鼻子叮咚')], [foe]], seed=42)
        g.step('m0', 'm0')
        g.info(0)[1]['local']['shilun'] = 120
        g.step('s1', 'm0')  # 爱丽赛亚换下
        self.assertNotIn('shilun', g.memory[0][0])
        self.assertEqual(g.memory[0][0]['local'].get('shilun', 0), 0)

    def test_pandora_audit_regressions(self):
        from dataclasses import replace
        import ladder
        from pets import get_plugin
        pan = ladder.load('厄影潘多拉', skills=(3910, 3913, 3914, 3912))
        mate = ladder.load('大鼻子叮咚')
        foe = ladder.load('塞勒姆')
        g = ladder.LadderGame([[pan, mate], [foe]], seed=42)

        # 1 & 2. 魔能仅在主动首段威力技消耗，且消耗至 0 后实时解除免疫负面
        g.memory[0][0]['mana'] = 1
        g.step('m1', 'm0')  # 首回合主动 3913 消耗 1 魔能
        self.assertEqual(g.memory[0][0].get('mana', 0), 0)
        self.assertFalse(g.battle.teams[0].front.immune_down)
        # 补 1 层魔能后，follow=True 时不应消耗魔能
        g.memory[0][0]['mana'] = 1
        pl = get_plugin('厄影潘多拉')
        class DummyCastFollow:
            follow = True
            power = 90
            p = pan
            m = g.memory[0][0]
            l = g.info(0)[1]['local']
            scale = 100
        pl.on_cast_before_script(DummyCastFollow(), True)
        self.assertEqual(g.memory[0][0].get('mana', 0), 1)

        # 3. 3914 魇梦哀歌多项负面转移只回 1 PP
        g2 = ladder.LadderGame([[ladder.load('厄影潘多拉', skills=(3910, 3913, 3914, 3912)), ladder.load('大鼻子叮咚')], [ladder.load('塞勒姆')]], seed=43)
        g2.pp[0][0][2] = 9  # 3914 缺 3 PP
        u = g2.battle.teams[0].front
        for st in ('攻击', '防御', '速度'):
            u.change(st, -1, force=True)
        g2.step('m2', 'm0')
        self.assertEqual(g2.pp[0][0][2], 9)  # 扣 1 + 回 1 = 净变化 0

        # 4. 未觉醒潘多拉不触发 priority_bonus / on_ally_enter
        pan_unawake = replace(ladder.load('厄影潘多拉', skills=(3910, 3913, 3914, 3912)), awake=False)
        g3 = ladder.LadderGame([[pan_unawake, ladder.load('大鼻子叮咚')], [ladder.load('塞勒姆')]], seed=44)
        g3.memory[0][0]['mana'] = 2
        pl = get_plugin('厄影潘多拉')
        self.assertEqual(pl.priority_bonus(g3, 0, pan_unawake, g3.memory[0][0], pan_unawake.skills[1]), 0)

    def test_ap2_follow_guard_regressions(self):
        from dataclasses import replace
        import ladder
        from pets import get_plugin

        class DummySkill:
            category = '魔法'
            power = 100

        # 1. 塞勒姆（宣叙调）follow=True 不加旋律/不转歌/不加倍威
        salem = replace(ladder.load('塞勒姆'), talent='宣叙调')
        g_salem = ladder.LadderGame([[salem], [ladder.load('耀阳土王')]], seed=1)
        g_salem.memory[0][0]['melody'] = 5
        g_salem.memory[0][0]['songs'] = 1
        class SalemCast:
            follow = True
            s = DummySkill()
            l = g_salem.info(0)[1]['local']
            m = g_salem.memory[0][0]
            p = salem
            u = g_salem.battle.teams[0].front
            g = g_salem
            power = 100
        sc = SalemCast()
        get_plugin('塞勒姆').on_cast_before_script(sc, True)
        self.assertEqual(sc.m['melody'], 5)
        self.assertEqual(sc.m['songs'], 1)
        self.assertEqual(sc.power, 100)

        # 2. 弥迹辛西娅 follow=True 不消费 hanying_ignore_def
        cyn = ladder.load('弥迹辛西娅')
        g_cyn = ladder.LadderGame([[cyn], [ladder.load('塞勒姆')]], seed=2)
        g_cyn.info(0)[1]['local']['hanying_ignore_def'] = True
        class CynCast:
            follow = True
            i = 0
            j = 1
            s = DummySkill()
            l = g_cyn.info(0)[1]['local']
            m = g_cyn.memory[0][0]
            p = cyn
            u = g_cyn.battle.teams[0].front
            v = g_cyn.battle.teams[1].front
            d = g_cyn.battle.teams[1]
            power = 100
            turn = 1
        get_plugin('弥迹辛西娅').on_cast_before_script(CynCast(), True)
        self.assertTrue(g_cyn.info(0)[1]['local'].get('hanying_ignore_def'))

        # 3. 破东风孔明 follow=True 不消耗 miaosuan
        km = ladder.load('破东风孔明')
        g_km = ladder.LadderGame([[km], [ladder.load('塞勒姆')]], seed=3)
        g_km.memory[0][0]['miaosuan'] = 3
        class KmCast:
            follow = True
            p = km
            m = g_km.memory[0][0]
            out = {'effective': True}
            scale = 100
        kc = KmCast()
        get_plugin('破东风孔明').on_attack_scale(kc)
        self.assertEqual(kc.m['miaosuan'], 3)
        self.assertEqual(kc.scale, 100)

        # 4. 黑小虎 follow=True 不消费 shixue_next_pow
        hxh = ladder.load('黑小虎')
        g_hxh = ladder.LadderGame([[hxh], [ladder.load('塞勒姆')]], seed=4)
        g_hxh.info(0)[1]['local']['shixue_next_pow'] = 50
        class HxhCast:
            follow = True
            p = hxh
            s = DummySkill()
            l = g_hxh.info(0)[1]['local']
            power = 100
        hc = HxhCast()
        get_plugin('黑小虎').on_cast_before_script(hc, True)
        self.assertEqual(hc.l.get('shixue_next_pow'), 50)
        self.assertEqual(hc.power, 100)

        # 5. 幻梦天使 follow=True 不消费 fangyi_next
        hm = ladder.load('幻梦天使')
        g_hm = ladder.LadderGame([[hm], [ladder.load('塞勒姆')]], seed=5)
        g_hm.info(0)[1]['local']['fangyi_next'] = True
        class HmCast:
            follow = True
            s = DummySkill()
            l = g_hm.info(0)[1]['local']
            u = g_hm.battle.teams[0].front
            turn = 1
            first = False
        get_plugin('幻梦天使').on_cast_before_script(HmCast(), True)
        self.assertTrue(g_hm.info(0)[1]['local'].get('fangyi_next'))


if __name__ == '__main__':
    unittest.main()
