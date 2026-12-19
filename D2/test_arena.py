import tempfile
import unittest
import json
from pathlib import Path
from random import Random
from arena import Arena,build,defaults,compile_pet,PETS,ACTIONS
from workbench import Workbench


class Configuration(unittest.TestCase):
    def test_panel_migration(self):
        from arena import migrate_panel_config
        cfg=defaults()
        for row in cfg['teams']:
            for pet in row:
                pet.update(level=49,guardian=[50]*6)
        migrated=migrate_panel_config(cfg)
        for row in migrated['teams']:
            for pet in row:
                result,_=compile_pet(pet)
                self.assertEqual((result.level,list(result.guardian)),(100,[50]*5+[0]))
        self.assertEqual(cfg['teams'][0][0]['level'],49)
        self.assertEqual(cfg['teams'][1][2]['guardian'][5],50)

    def test_same_as_d26(self):
        for n,p in PETS.items():
            self.assertEqual(compile_pet(build(n))[0],p)

    def test_stat_order(self):
        v=build('厄影潘多拉')
        v.update(nature='保守',intimacy=100,bond='灵犀',bonus=[0,3],
                 ev=[6,0,0,252,0,252],iv=[31,29,31,31,31,31])
        v['gear']=[dict(name='',stats=[0]*6,hit=0,dodge=0) for _ in range(3)]
        v['gear'][0]['stats'][3]=11
        v['guardian'][3]=20
        for x,n in zip(v['gear'],[65,60,60]):x['hit']=n
        p,r=compile_pet(v)
        self.assertEqual((p.hp,p.attack,p.magic,p.speed,p.hit),(492,138,502,387,185))
        self.assertEqual(r['bonus'],[20,0,0,20,0,0])

    def test_gear_fields(self):
        v=build('墨菲斯')
        v['gear']=[dict(name='',stats=[0]*6,hit=0,dodge=0) for _ in range(3)]
        v['gear'][1]['stats'][0]=60
        v['gear'][2]['dodge']=65
        p,_=compile_pet(v)
        self.assertEqual((p.hp,p.dodge),(537,65))

    def test_equipment_panel(self):
        v=build('泷景')
        v.update(intimacy=100,bond='形影',nature='勇敢',bonus=[20,20,10,0,0])
        v['base'][1],v['ev'][1],v['guardian'][1]=158,252,50
        for item,name in zip(v['gear'],['永恒时光','炽焰盔甲','日冕逢辉']):
            item['name']=name
        pet,r=compile_pet(v)
        self.assertEqual((r['bag'][1],pet.attack,pet.hit),(489,629,185))
        self.assertEqual(r['gear'],[120,90,90,0,0,0])
        v['gear'][1]['name']='疾风斗篷'
        v['gear'][2]['name']='月影流光'
        for sub,expected in [('暴击',(67,0,0)),('抗暴',(0,80,0)),('闪避',(0,0,185))]:
            for item in v['gear']:item['sub']=sub
            pet,r=compile_pet(v)
            self.assertEqual((pet.gear_crit,pet.gear_anti_crit,pet.dodge),expected)
            self.assertEqual((pet.hit,pet.attack),(0,539))
            self.assertEqual(r['gear'],[120,0,0,90,90,0])
        v['gear'][0]['enabled']=False
        self.assertEqual(compile_pet(v)[0].dodge,120)

    def test_equipment_validation(self):
        for bad in [dict(name='日冕逢辉'),dict(sub='速度'),dict(sub=['命中','闪避']),dict(hit=65)]:
            v=build('泷景')
            v['gear'][0].update(bad)
            self.assertRaises(ValueError,compile_pet,v)

    def test_unfinished_bond(self):
        v=build('泷景')
        v.update(intimacy=99,bond='形影',bonus=[1,5])
        self.assertEqual(compile_pet(v)[1]['bonus'],[0]*6)

    def test_intimacy_points(self):
        v=build('泷景')
        v.update(intimacy=100,bond='形影',nature='勇敢',bonus=[20,20,10,0,0])
        v['base'][1]=158
        v['ev'][1]=252
        p,r=compile_pet(v)
        self.assertEqual(r['bonus'],[30,30,10,0,0,0])
        self.assertEqual(p.attack,489)
        v.update(bond='友好',bonus=[10]*5)
        self.assertEqual(compile_pet(v)[1]['bonus'],[10]*5+[0])
        v.update(bonus=[20,0,20,0,10])
        self.assertEqual(compile_pet(v)[1]['bonus'],[20,0,20,0,10,0])
        self.assertEqual(compile_pet(dict(v,intimacy=99))[1]['bonus'],[0]*6)
        self.assertEqual(compile_pet(dict(v,bonus=[1,5]))[1]['bonus'],[0,10,0,0,0,0])

    def test_intimacy_limits(self):
        for points in ([30,0,0,0,0],[20,20,20,0,0],[5]*5,[-10]*5,[0]*5+[10]):
            with self.subTest(points=points):
                self.assertRaises(ValueError,compile_pet,dict(build('泷景'),bonus=points))

    def test_validation(self):
        for field,value in [('ev',[86]*6),('iv',[32]*6),('level',0),('types',['光','光']),
                            ('guardian',[51]*6),('nature','未知'),('bonus',[2,2])]:
            with self.subTest(field=field):
                self.assertRaises(ValueError,compile_pet,dict(build('泷景'),**{field:value}))

    def test_six(self):
        import pets
        team=[build(n) for n in pets.DEFAULT_ROSTER]
        a=Arena(dict(defaults(),teams=[team,team]))
        self.assertIn('s5',a.legal(0))
        a.step('s5','s3')
        self.assertEqual(a.game.info(0)[0].name,'噬元械龙')


class Timeline(unittest.TestCase):
    def test_rng_and_follow(self):
        a=Arena()
        a.step('s2','s2')
        a.step('m1','m0')
        first=a.step('m2','m1')
        self.assertTrue(any(e.get('detail',{}).get('follow') for e in a.steps[-1]['events']))
        a.seek(2)
        self.assertEqual(a.step('m2','m1'),first)
        a.seek(1)
        self.assertEqual(a.seek(3),first)

    def test_branch(self):
        a=Arena()
        a.step('m0','m0')
        a.step('m1','m1')
        a.seek(0)
        self.assertEqual(a.observe(),Arena().observe())
        a.step('s1','s2')
        self.assertEqual(len(a.snapshots),2)
        self.assertEqual(a.record()['actions'],[['s1','s2']])

    def test_bad_step_preserves_future(self):
        a=Arena()
        a.step('m2','m0')
        a.seek(0)
        save=a.record()
        self.assertRaises(ValueError,a.step,'s0','s0')
        self.assertEqual(save,a.record())

    def test_replacement(self):
        cfg=defaults()
        cfg['teams'][0][0]=build('圣裁战龙王')
        cfg['teams'][0][0]['initial']['hp']=1
        cfg['teams'][1][0]=build('噬元械龙')
        a=Arena(cfg)
        dead=a.step('m3','m2')
        self.assertEqual(dead['pending'],[0])
        self.assertEqual(dead['legal'],[['s1','s2'],['wait']])
        before=a.step('s2','wait')
        self.assertEqual(before['turn'],1)
        self.assertEqual(before['battle']['teams'][0]['active'],2)
        self.assertEqual(a.seek(1),dead)
        a.step('s1','wait')
        self.assertEqual(a.game.info(0)[0].name,'泷景')
        self.assertEqual(Arena.replay(a.record()).observe(),a.observe())

    def test_end_and_undo(self):
        a=Arena(dict(defaults(),limit=1))
        self.assertEqual(a.step('m0','m0')['outcome'],'limit')
        self.assertEqual(a.legal(0),[])
        self.assertIsNone(a.seek(0)['outcome'])

    def test_restore_cursor(self):
        a=Arena()
        a.step('m1','m1')
        v=a.step('m2','m2')
        a.seek(1)
        b=Arena.replay(json.loads(json.dumps(a.record())))
        self.assertEqual(a.observe(),b.observe())
        self.assertEqual(b.seek(2),v)

    def test_storage_atomicity(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'match.json'
            w=Workbench(path)
            w.call('step',['m0','m0'])
            self.assertRaises(ValueError,w.call,'load',{'version':'wrong'})
            w2=Workbench(path)
            self.assertEqual(w2.arena.observe(),w.arena.observe())

    def test_training_identical(self):
        for seed in range(6):
            rng=Random(seed)
            a=Arena(dict(defaults(),seed=seed,limit=60))
            b=Arena(a.config,keep=False)
            while a.game.outcome is None:
                st=a.observe()
                commands=[rng.choice([v for v,ok in zip(ACTIONS,mask) if ok]) for mask in st['mask']]
                self.assertEqual(a.step(*commands),b.step(*commands))
            self.assertFalse(b.snapshots)
            self.assertFalse(b.steps)
            self.assertEqual(Arena.replay(a.record()).observe(),a.observe())

