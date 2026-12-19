import unittest as u
from mechanics import *
from catalog import export,ROOT
import tempfile,json
from pathlib import Path
class Tests(u.TestCase):
    def test_hp(self):self.assertEqual(stat(165,31,255,100,hp=True,bond=20,guardian=10),564)
    def test_nature(self):self.assertEqual(stat(155,31,252,100,nature=110,gear=10),459)
    def test_ev(self):self.assertEqual(stat(50,0,3,100),stat(50,0,0,100))
    def test_iv(self):self.assertRaises(ValueError,stat,1,32,0,100)
    def test_boost(self):self.assertEqual([boosted(100,k) for k in (-6,-1,0,1,6)],[25,F(200,3),100,150,400])
    def test_stage(self):self.assertRaises(ValueError,boosted,100,7)
    def test_floor(self):self.assertEqual(damage(99,100,101,110,roll=81,relation='2',critical=True),dict(level_factor=41,base=77,normal=124,result=248))
    def test_roll(self):self.assertEqual([damage(100,100,100,100,roll=r)['result'] for r in (80,100)],[68,86])
    def test_no_power(self):self.assertRaises(ValueError,damage,100,0,100,100,roll=90)
    def test_multipliers(self):self.assertEqual([damage(100,100,100,100,roll=100,relation=k)['result'] for k in ('1/3','1/2','1','2','3')],[28,43,86,172,258])
    def test_tie(self):self.assertIsNone(order(Action(10,90),Action(10,90))[0])
    def test_reverse(self):self.assertEqual(order(Action(9,30),Action(8,300),environment='梦境')[0],1)
    def test_gale(self):self.assertEqual(order(Action(9,30,True),Action(9,300),weather='疾风')[0],0)
    def test_mist(self):self.assertEqual(order(Action(8,301,ghost_move=True),Action(9,300),weather='迷雾')[0],0)
    def test_book(self):self.assertEqual(order(Action(9,150,force=1),Action(9,160))[0],0)
    def test_conflict(self):self.assertIsNone(order(Action(9,30,True),Action(9,300),'疾风','梦境')[0])
    def test_events(self):
        events=sequence(1,((2,),(4,1)))
        self.assertEqual([e[2] for e in events if e[0]=='多回合行动'],[1,4,2])
        self.assertEqual([e[1] for e in events if e[0]=='异常结算'],[0,1])
        self.assertEqual(sum(e[0]=='每次行动后' for e in events),5)
    def test_spend(self):self.assertEqual([spend(4,True,d) for d in (True,False)],[3,2])
    def test_empty(self):self.assertRaises(ValueError,spend,0)
    def test_loss(self):self.assertEqual([status_loss(k,501,1) for k in ('中毒','烧伤','寄生','剧毒')],[62,62,62,31])
    def test_limit(self):self.assertEqual(status_loss('剧毒',1000,10),500)
    def test_duration(self):self.assertEqual(status_loss('寄生',1000,9),0)
    def test_lock(self):self.assertEqual(replace_field('A','B',True),'A')
    def test_pp(self):
        self.assertEqual(pp_delta([0,1,6],[3,5,6],-1),[0,0,5])
        self.assertEqual(pp_delta([0,1,6],[3,5,6],1,1),[1,1,6])
    def test_after(self):self.assertEqual([before_power(i,995) for i in (2,3)],[0,99])
    def test_cap(self):self.assertEqual(before_power(3,2345),200)
    def test_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=export(ROOT.parent/'output/ladder.sqlite',Path(tmp))
            self.assertEqual(result,json.loads((ROOT/'results/rules.json').read_bytes()))
            self.assertEqual((Path(tmp)/'coverage.csv').read_bytes(),(ROOT/'results/coverage.csv').read_bytes())
            self.assertFalse(result['pilot']['ready_for_training'])
            moves={x['skill_id']:x['priority'] for x in result['practical']['moves']}
            self.assertEqual(order(Action(moves[3382],100),Action(moves[3380],110))[0],0)
if __name__=='__main__':u.main()

