"""Batch 40：按施法方验证主动槽、最近槽与对手的结算回复量。"""
import unittest
from unittest.mock import Mock
import ladder


def cast_for(name, sid, *, skills=None, allies=0):
    pet = ladder.load(name, skills=skills)
    foe = ladder.load('塞勒姆', skills=(3814, 3812, 3813, 3810))
    g = ladder.LadderGame([[pet] + [foe]*allies, [foe]], seed=40)
    s = next(s for s in pet.skills if s.sid == sid)
    g.selected = [pet.skills.index(s), 1]
    g.first = 0
    g.before = [0, 0]
    c = ladder.Cast(g, g.battle, 0, s, False, 1)
    c.delete = Mock()
    c.restore = Mock()
    c.field = Mock(return_value=False)
    return c


class CrossPP(unittest.TestCase):
    def elena(self):
        return cast_for('圣湮伊莱娜', 2436, skills=(2433, 2435, 2436, 2437))

    def test_recent_not_later_selection_or_follow(self):
        c = self.elena()
        c.last = 0
        c.r.update(selected=1, follows=[3])
        c.plugin.skill_2436(c)
        c.delete.assert_called_once_with(2, slots=[0])

    def test_single_before_group(self):
        c = self.elena()
        c.last = 1
        c.u.stages['攻击'] = 2
        c.v.stages['魔攻'] = 2
        c.plugin.skill_2436(c)
        self.assertEqual(c.delete.call_args_list, [((2,), {'slots':[1]}), ((2,), {})])

    def test_no_recent_or_miss(self):
        c = self.elena()
        c.plugin.skill_2436(c)
        c.last = 2
        c.plugin.on_cast_miss(c)
        c.delete.assert_not_called()

    def test_pp_slot_and_floor_in_battle(self):
        c = self.elena()
        g = c.g
        g.pp[1][0][3] = 2
        g.step('m2', 'm3')
        self.assertEqual(g.pp[1][0], [12, 10, 12, 0])

    def test_selected_before_opponent_moves(self):
        c = cast_for('弥迹辛西娅',3492)
        c.status = Mock()
        c.r.update(selected=1, last=0, cast=None, follows=[2])
        c.plugin.skill_3492(c)
        c.delete.assert_called_once_with(3, slots=[1])

    def test_no_selection_no_delete(self):
        c = cast_for('弥迹辛西娅',3492)
        c.status = Mock()
        c.g.selected[1] = None
        c.r.update(selected=None, last=1, cast=None, follows=[2])
        c.plugin.skill_3492(c)
        c.delete.assert_not_called()


class PandoraHealing(unittest.TestCase):
    def setup_cast(self, allies=1):
        return cast_for('厄影潘多拉',3911,skills=(3911,3912,3913,3914),allies=allies)

    def test_capped_gain_does_not_shrink_follow(self):
        for missing in (0, 7, 60):
            c = self.setup_cast()
            c.v.hp -= missing
            c.plugin.skill_3911(c)
            self.assertEqual(c.l['yanlun_foe_heal'], 20)
            self.assertEqual(c.v.hp, c.v.maximum - max(0,missing-20))
            c.follow = True
            c.strike = Mock()
            c.heal = Mock()
            c.plugin.skill_3911(c)
            c.strike.assert_called_once_with(70)
            c.heal.assert_called_once_with(70)

    def test_after_bonus_and_no_stale_receipt(self):
        c = self.setup_cast()
        c.v.modify('bonus','增疗','全部',25,2)
        c.plugin.skill_3911(c)
        self.assertEqual(c.l['yanlun_foe_heal'],25)
        c = self.setup_cast(0)
        c.g.last_heal_effective = 120
        c.plugin.skill_3911(c)
        self.assertEqual(c.l['yanlun_foe_heal'],0)

    def test_floor_only_during_debuff(self):
        c = self.setup_cast()
        c.plugin.skill_3911(c)
        c.v.hp -= 100
        self.assertEqual(c.g.heal(1,0),0)
        self.assertEqual(c.g.heal(1,20),1)
        c.v.expire_modifiers()
        self.assertEqual(c.g.heal(1,60),1)
        c.v.expire_modifiers()
        self.assertEqual(c.g.heal(1,20),20)
        c.v.modify('other','定额减疗','全部',60,2)
        self.assertEqual(c.g.heal(1,20),0)

    def test_block_beats_floor(self):
        c = self.setup_cast()
        c.plugin.skill_3911(c)
        c.v.hp -= 80
        c.r['blocked'] = c.g.turn
        self.assertEqual(c.g.heal(1,20),0)


class ReplayBonuses(unittest.TestCase):
    def test_observed_weapon_preserves_2685_condition(self):
        import replay_diff_audit as audit
        pet = dict(id=2962, slot=1, maxHp=660,
                   equipment=[dict(mainValue=90, mainAttr=1, subAttr=9, subValue=21)])
        team = dict(pets=[pet], guardian=dict(attack=50, magic=50, hp=50, speed=50))
        def load(enabled):
            rows,_=audit._build_match_rosters([],{}, {2962:dict(pet='诺格佩勒')},
                    opening=dict(teams=dict(rival=team)),battle_bonuses=enabled)
            return rows[1][0]
        bare, equipped = load(False),load(True)
        self.assertEqual((equipped.attack,equipped.magic),(bare.attack+140,bare.magic+50))
        self.assertGreater(equipped.attack,equipped.magic)
        self.assertEqual((equipped.hp,equipped.speed),(660,bare.speed))

    def test_mirror_stats_use_own_side_bonuses_once(self):
        import replay_diff_audit as audit
        pet = dict(id=3362,slot=1, maxHp=650)
        teams = dict(self=dict(pets=[pet], guardian=dict(magic=30)),
                     rival=dict(pets=[pet], guardian=dict(magic=50)))
        rows,_ = audit._build_match_rosters([],{}, {3362:dict(pet='塞勒姆')},
                 opening=dict(teams=teams),rival_panels={3362:dict(panelMagic=412,panelSpeed=301)},
                 battle_bonuses=True)
        self.assertEqual(rows[0][0].magic,ladder.load('塞勒姆').magic+30)
        self.assertEqual((rows[1][0].magic,rows[1][0].speed),(462,301))
