"""1 费宠物 #51-55（极丶魔尾战猫、逆天玄武、火云邪神、鬼魅雪影、耀阳土王）专项测试。"""
from unittest import TestCase
import arena
import ladder


def _arena(pet0, pet1=ladder.PAN, *, seed=701, awake=True):
    cfg = arena.defaults()
    cfg['seed'] = seed
    p0 = dict(arena.build(pet0), awake=awake)
    cfg['teams'][0] = [p0, arena.build(ladder.INK)]
    cfg['teams'][1] = [arena.build(pet1), arena.build(ladder.PAN)]
    return arena.Arena(cfg)


class Test1CostBatch11(TestCase):
    def test_mowei_zhanmao_moweiyan_and_yinfeng(self):
        a = _arena('极丶魔尾战猫', seed=701)
        a.step('m0', 'm0')  # 魔尾焰
        self.assertTrue(a.game.immune(0, '睡眠'))
        a.step('m2', 'm0')  # 引风舞
        self.assertLess(a.game.battle.teams[1].front.hp, a.game.battle.teams[1].front.maximum)

    def test_nitian_xuanwu_shixiang_and_nizhuan(self):
        a = _arena('逆天玄武', seed=702)
        a.step('m0', 'm0')  # 筮象
        self.assertTrue(a.game.battle.teams[0].immune)
        a.step('m1', 'm0')  # 断彖
        self.assertGreaterEqual(a.game.info(1)[1].get('nizhuan', 0), 1)

    def test_huoyun_xieshen_maofa_and_chiyun(self):
        a = _arena('火云邪神', seed=703)
        a.game.battle.teams[0].front.change('魔攻', 2)
        a.step('m3', 'm0')  # 朱红烈焰 -> 毛发尽失强制重置自身强化并删敌PP
        self.assertEqual(a.game.battle.teams[0].front.stages.get('魔攻', 0), 0)

    def test_guimei_xueying_xueyu_and_guiying(self):
        a = _arena('鬼魅雪影', seed=704)
        a.step('m0', 'm0')  # 雪与冰心
        self.assertTrue(a.game.immune(0, '睡眠'))
        a.step('m2', 'm0')  # 诡影娃娃
        self.assertLess(a.game.battle.teams[1].members[1].hp, a.game.battle.teams[1].members[1].maximum)

    def test_yaoyang_tuwang_yaoyangsong_and_dibao(self):
        a = _arena('耀阳土王', seed=705)
        a.step('m0', 'm0')  # 耀阳颂
        self.assertEqual(a.game.pp[0][0][0], 0)
        self.assertTrue(a.game.immune(0, '睡眠'))
        a.step('m1', 'm0')  # 地爆天星
        self.assertGreaterEqual(a.game.info(1)[1].get('dibao', 0), 1)
