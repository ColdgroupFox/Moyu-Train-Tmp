import unittest
import ladder


class Batch13(unittest.TestCase):
    def test_converted_marker_not_multiplier(self):
        def cast(force):
            g = ladder.LadderGame([[ladder.load('弥迹辛西娅', talent_id=100)],
                                   [ladder.load('塞勒姆', skills=(3814,3810,3812,3813))]], seed=7)
            g.memory[0][0]['plucked_count'] = 1
            if force:
                g.battle.teams[1].front.defence['force_crit'] = True
            else:
                g.battle.teams[0].front.defence['no_crit'] = True
            g.step('m0', 'm0')
            return next(e['detail'] for e in g.history[-1]['events']
                        if e['event']=='效果' and e['side']==1)
        a,b = cast(False),cast(True)
        self.assertTrue(a['power_to_fixed'] and b['power_to_fixed'])
        self.assertEqual((a['critical'],b['critical']), (False,True))
        self.assertEqual((a['crit_factor'],b['crit_factor']), (100,100))
        self.assertEqual(a['theory'], b['theory'])
        self.assertGreater(a['theory'], 0)

    def test_first_cast_transfers_after_application(self):
        for immune in (False, True):
            g = ladder.LadderGame([[ladder.load('琴澜鸣鹤',talent_id=98)],
                                   [ladder.load('圣湮伊莱娜')]], seed=9)
            g.turn = 1
            from types import SimpleNamespace
            import pets
            p,m = g.info(0)
            crane,other = (team.front for team in g.battle.teams)
            cast = SimpleNamespace(follow=False,p=p,s=p.skills[0],l=m['local'],u=crane,g=g,i=0,j=0,turn=g.turn,first=True)
            pets.get_plugin(p.name).on_cast_before_script(cast, True)
            if immune:
                g.info(1)[1]['local']['immune']=g.turn
            self.assertEqual(g.apply_status(0,'恐惧',source=1),'转移')
            self.assertNotIn('恐惧',crane.ticks)
            self.assertEqual('恐惧' in other.ticks,not immune)
            self.assertEqual(g.apply_status(0,'睡眠',source=1),'免疫')
            self.assertNotIn('睡眠', other.ticks)
            g.turn += 1
            self.assertEqual(g.apply_status(0,'恐惧',source=1),'已记录')
