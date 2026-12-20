"""Batch 38 末次回放校正与潘多拉时序。"""
import unittest
import ladder
import replay_diff_audit as audit


def game():
    pan = ladder.load('厄影潘多拉', skills=(3914,3913,3912,3911))
    salem = ladder.load('塞勒姆')
    return ladder.LadderGame([[pan, salem], [salem]], seed=42)


def action(sid, kind=1):
    return dict(kind='action', actor=dict(side='self',slot=1), skillId=sid,
                skillType=kind, impacts=[])


class Timing(unittest.TestCase):
    def test_first_cast_heal_before_payment_once(self):
        g = game()
        ally = g.battle.teams[0].members[1]
        ally.hp = 100
        g.step('m0','m0')
        ally = g.battle.teams[0].members[1]
        self.assertEqual(ally.hp, ally.maximum-40)
        self.assertFalse(g.memory[0][1].get('shadow'))
        g.step('m0','m0')
        ally = g.battle.teams[0].members[1]
        self.assertEqual(ally.hp, ally.maximum-80)

    def test_new_shadow_not_counted_before_payment(self):
        g = game()
        g.memory[0][0]['started'] = True
        ally = g.battle.teams[0].members[1]
        ally.hp = ally.maximum//2+10
        g.step('m0','m0')
        ally = g.battle.teams[0].members[1]
        self.assertTrue(g.memory[0][1]['shadow'])
        self.assertEqual(ally.stages.get('闪避'), -1)
        self.assertEqual(g.battle.teams[0].front.stages.get('魔攻',0), 0)

    def test_opening_order_and_unseen_ally(self):
        pets = [dict(slot=2,id=3407),dict(slot=1,id=3362)]
        catalog = {3407:dict(pet='厄影潘多拉'),3362:dict(pet='塞勒姆')}
        teams, ids = audit._build_match_rosters([],{},catalog,opening=dict(teams=dict(self=dict(pets=pets))))
        self.assertEqual(ids[0],{3362:0,3407:1})
        self.assertEqual(len(teams[0]),2)

    def test_recorded_follow_and_empty_frame(self):
        g = game()
        local = g.info(0)[1]['local']
        def skipped(*acts):
            audit._record_bench_from_blocks(g,acts,{},skipped_turn=True)
        skipped(action(3913))
        self.assertEqual(local['follow'],[1])
        skipped(action(3914),action(3913,5))
        self.assertEqual(local['follow'],[1])
        skipped(action(3912),action(3913))
        self.assertEqual(local['follow'],[])
        g.battle.teams[0].members[1].hp=1
        skipped(action(3913))
        self.assertEqual(local['follow'],[1,1])

    def test_no_double_spend_after_simulated_follow(self):
        g=game()
        local=g.info(0)[1]['local']
        local['follow']=[1]
        acts=[action(3914),action(3913)]
        audit._record_bench_from_blocks(g,acts,{},pending={(0,0):(1,1)})
        self.assertEqual(local['follow'],[1])
        audit._record_bench_from_blocks(g,acts,{},pending={(0,0):(1,)})
        self.assertEqual(local['follow'],[])

    def test_potion_stale_same_slot_only(self):
        item=action(100,3)
        item['impacts']=[dict(hpObserved=True,hpDelta=300,hpLeft=470,side='self',slot=0)]
        view=dict(clientOwn=dict(index=1,hp=170,maxHp=530))
        prev=dict(blocks=[item])
        self.assertEqual(audit._after_items(view,prev)['clientOwn']['hp'],470)
        self.assertEqual(view['clientOwn']['hp'],170)
        view['clientOwn']['index']=2
        self.assertEqual(audit._after_items(view,prev),view)
        view['clientOwn'].update(index=1,hp=222)
        self.assertEqual(audit._after_items(view,prev),view)


class Review38(unittest.TestCase):
    def test_heming_restore_on_first_status_only(self):
        ql = ladder.load('琴澜鸣鹤', talent_id=98, skills=(3498,3496,3495,3497))
        g = ladder.LadderGame([[ql],[ladder.load('雾影灵仙')]], seed=1)
        g.pp[0][0] = [10,9,8,6]
        g.step('m3','m0')
        self.assertEqual(g.pp[0][0][1::2], [10,6])
        g.step('m3','m0')
        self.assertEqual(g.pp[0][0][1::2], [10,5])

    def test_blood_from_opening_overrides_votes(self):
        from unittest.mock import patch
        p = dict(slot=1,id=3266,blood=dict(id=57))
        with patch.object(audit,'_infer_match_talents',return_value={(0,3266):98}):
            teams,_=audit._build_match_rosters([],{}, {3266:dict(pet='琴澜鸣鹤')},
                opening=dict(teams=dict(self=dict(pets=[p]))))
        self.assertEqual(teams[0][0].talent_id,57)

    def test_unique_mirror_and_collision(self):
        from unittest.mock import patch
        def match(reverse):
            left=dict(pets=[dict(slot=1,id=100,maxHp=600,panel=dict(panelSpeed=300))])
            right=dict(pets=[dict(slot=1,id=200,maxHp=500,panel=dict(panelSpeed=301))])
            block=dict(kind='action',actor=dict(side='rival' if reverse else 'self', slot=1),
                       skillType=1,skillId=3812)
            return dict(opening=dict(teams=dict(self=right if reverse else left,
                        rival=left if reverse else right)), events=[dict(round=1,blocks=[block])])
        a,b=match(False),match(True)
        with patch.object(audit.q.p.raw,'settlements',side_effect=lambda m:m['events']):
            self.assertEqual(audit._paired_panels({1:a}),{})
            self.assertEqual(audit._paired_panels({1:a,2:b})[1],{200:{'panelSpeed':301}})
            self.assertEqual(audit._paired_panels({1:a,2:b,3:b}),{})
            b['events'][0]['blocks'][0]['skillId']=3814
            self.assertEqual(audit._paired_panels({1:a,2:b}),{})
