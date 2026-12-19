"""Batch 37 单元测试：琴澜鸣鹤鹤鸣九皋变化技首招不回 PP、跳过回合道具清 last 与 1842 孤壑分疆碎岩压力补记。"""
import unittest
import ladder
import replay_diff_audit as rda


class TestFixBatch37(unittest.TestCase):
    def test_qinlan_heming_change_skill_no_first_restore(self):
        """鹤鸣九皋(98)登场首招为变化技 3497 浮影撷秀时，不触发全技能 +1 PP 回复（1797667525228:M2R1/R8）。"""
        ql = ladder.load('琴澜鸣鹤', talent_id=98, skills=(3498, 3496, 3495, 3497))
        foe = ladder.load('雾影灵仙')
        g = ladder.LadderGame([[ql], [foe]], seed=1)
        g.pp[0][0] = [10, 9, 8, 6]
        g.step('m3', 'm0')
        # 3497 消耗 1 PP (6->5)，3496 保持 9（不回 +1 PP）
        self.assertEqual(g.pp[0][0][3], 5)
        self.assertEqual(g.pp[0][0][1], 9)
        self.assertTrue(g.info(0)[1]['local'].get('first_cast_done'))

    def test_qinlan_heming_attack_first_restore_preserved(self):
        """鹤鸣九皋(98)登场首招为威力技 3494 时，仍保留全技能 +1 PP 回复（1797670225815:M2R3）。"""
        ql = ladder.load('琴澜鸣鹤', talent_id=98, skills=(3494, 3496, 3495, 3497))
        foe = ladder.load('混沌石王')
        g = ladder.LadderGame([[ql], [foe]], seed=1)
        g.pp[0][0] = [12, 12, 8, 4]
        g.step('m0', 'm0')
        # 3494 扣 1 再回 1 = 12；3497 从 4 回 1 = 5
        self.assertEqual(g.pp[0][0][0], 12)
        self.assertEqual(g.pp[0][0][3], 5)

    def test_skipped_turn_item_clears_last(self):
        """跳过回合中使用道具(skillType=3)的一方应清空 local['last']（1797692414422:M2R13->R14）。"""
        s = ladder.load('塞勒姆', skills=(3814, 3812, 3813, 3810))
        p = ladder.load('厄影潘多拉', skills=(3914, 3913, 3912, 3910))
        g = ladder.LadderGame([[s], [p]], seed=1)
        g.info(0)[1].setdefault('local', {})['last'] = 1
        blocks = [{
            'kind': 'action',
            'actor': {'side': 'self', 'type': 3, 'slot': 1},
            'skillType': 3,
            'skillId': 16842759,
            'impacts': [],
        }]
        rda._record_bench_from_blocks(g, blocks, {}, skipped_turn=True)
        self.assertIsNone(g.info(0)[1]['local'].get('last'))

    def test_skipped_turn_1842_applies_suiyan_pressure(self):
        """跳过回合中对手使用 1842 孤壑分疆时，应补记己方碎岩标记与 (3, '石') 额外耗 PP 压力（1797670225815:M2R5->R6）。"""
        ql = ladder.load('琴澜鸣鹤', talent_id=98, skills=(3494, 3496, 3495, 3497))
        cs = ladder.load('混沌石王')
        g = ladder.LadderGame([[ql], [cs]], seed=1)
        blocks = [{
            'kind': 'action',
            'actor': {'side': 'rival', 'type': 3, 'slot': 1},
            'skillType': 1,
            'skillId': 1842,
            'impacts': [],
        }]
        rda._record_bench_from_blocks(g, blocks, {}, skipped_turn=True)
        tloc = g.info(0)[1]['local']
        self.assertTrue(tloc.get('suiyan_mark'))
        self.assertIn((3, '石'), tloc.get('pressure', []))
        self.assertEqual(g.info(1)[1]['local'].get('suiyan_target'), [0, 0])


if __name__ == '__main__':
    unittest.main()
