"""地爆天星首回合的两种闪避，用普通对战检验，不安装回放适配器。"""
from dataclasses import replace
import unittest
import ladder


class Dibao(unittest.TestCase):
    def battle(self, types, *, pp=1, move='m3', song=True):
        earth = ladder.load('耀阳土王') if song else ladder.load('耀阳土王',skills=(2038,2041,2040,2037))
        foe = replace(ladder.load('帽兜小玉'), types=types, hit=185)
        g = ladder.LadderGame([[earth],[foe]],seed=4)
        if song:
            g.pp[0][0][0] = pp
        g.step('m1',move)
        e = next(e['detail'] for e in g.history[-1]['events'] if e['event']=='效果' and e['side']==1)
        return g,e['check']

    def test_effective_types_without_song_spent(self):
        for types in [('冰',),('火','冰'),('水',),('草',),('神草',)]:
            with self.subTest(types=types):
                g,info=self.battle(types)
                self.assertEqual(info['reason'],'必闪')
                self.assertFalse(info['hit'])
                self.assertNotIn('鞋子',g.info(0)[1].get('maodou_clothes',()))
                self.assertEqual(g.pp[0][0][0],1)
                self.assertEqual(g.battle.teams[1].front.stages.get('魔攻',0),0)

    def test_ice_move_from_non_effective_pet(self):
        for song in [False,True]:
            g,info=self.battle(('火',),song=song)
            self.assertTrue(info['hit'])
            self.assertIn('鞋子',g.info(0)[1]['maodou_clothes'])

    def test_exhausted_song_independent_of_type(self):
        g,info=self.battle(('火',),pp=0)
        self.assertEqual(info['reason'],'闪避后手')
        self.assertFalse(info['hit'])

    def test_sure_hit_still_wins(self):
        g,info=self.battle(('冰',),move='m2')
        self.assertTrue(info['hit'])
        self.assertEqual(info['reason'],'必中')
