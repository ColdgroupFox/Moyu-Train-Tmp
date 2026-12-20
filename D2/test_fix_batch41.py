"""按逐动帧检查扣费、回 PP 及未达阈值时的分支。"""
import unittest
import ladder
from unittest.mock import Mock
from effects import Board, Ground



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


class SalemCosts(unittest.TestCase):
    def test_red_mirror_open_field_and_rain(self):
        for kind,name,expected in [('无','',True),('天气','阴雨',False)]:
            with self.subTest(kind=kind):
                cx=ladder.load('晨曦凯露儿',skills=(2331,2330,2332,2333))
                s=ladder.load('塞勒姆',skills=(3814,3812,3813,3810))
                g=ladder.LadderGame([[cx],[ladder.load('安麦伦'),s]],seed=1)
                g.board=Board((Ground(kind,name,4 if name else 0),)*2)
                g.step('m2','s1')
                self.assertEqual('hongjing_extra_pp' in g.memory[0][0]['local'],expected)
                g.pp[1][1][0]=8
                g.step('m1','m0')
                pay=next(x['detail'] for x in g.history[-1]['events']
                         if x['event']=='消耗PP' and x['side']==1)
                self.assertEqual(pay['remaining'],6 if expected else 7)

    def test_recitative_sequence(self):
        for charmed in (False,True):
            c=cast_for('塞勒姆',3814,skills=(3814,3812,3813,3810))
            c.status=Mock()
            c.strike=Mock()
            c.heal=Mock()
            c.m['charmed_targets']=[0] if charmed else [1]
            steps=[]
            c.delete.side_effect=lambda n:steps.append(('delete',n))
            c.restore.side_effect=lambda n,exclude:steps.append(('restore',n,exclude))
            c.plugin.skill_3814(c)
            self.assertEqual(steps,[('delete',1),('restore',1,0)]+[('delete',1)]*charmed)


class QinlanBoundaries(unittest.TestCase):
    def test_clear_and_restore_only_other_empty_slots(self):
        for layers in (1,2,4):
            c=cast_for('琴澜鸣鹤',3495)
            c.m['resonance']=layers
            c.strike=c.heal=c.extend_sustain=c.sustain=Mock()
            c.own[:]=[0,0,5,5]
            c.plugin.skill_3495(c)
            self.assertEqual(c.m['resonance'],0)
            self.assertEqual(c.u.stages.get('速度',0),int(layers>=2))
            if layers>=2:
                c.delete.assert_called_once_with(2)
            else:
                c.delete.assert_not_called()
            if layers==4:
                c.restore.assert_called_once_with(2,slots=[0])
            else:
                c.restore.assert_not_called()

    def test_3498_hp_threshold_after_damage(self):
        for hp in (499,500,699,700):
            c=cast_for('琴澜鸣鹤',3498,skills=(3498,3496,3495,3497))
            c.v.maximum=1000
            c.v.hp=hp
            c.l['_guiyi_after']=True
            c.plugin.on_cast_after(c)
            self.assertEqual(c.u.stages.get('攻击',0),int(hp>=500))
            self.assertEqual(c.restore.called,hp>=500)
            self.assertEqual(c.delete.called,hp>=700)
