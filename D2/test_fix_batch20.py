"""目标、显示、命中来源与续段边界。"""
import unittest
from dataclasses import replace

from effects import Move
from game import Skill
from ladder import skill_sure, Technique
from replay_roster import metadata_skill
from test_fix_batch19 import make


class HitPolicy(unittest.TestCase):
    def test_only_enemy_intercepted(self):
        for target in ('自身','全场','对方'):
            for mode in ('必闪','闪避后手','致盲','属性'):
                for sure in (False,True):
                    with self.subTest(target=target,mode=mode,sure=sure):
                        _,d=Move(3,3,blind=int(mode=='致盲')).cast(
                            target=target,sure=sure,dodge=mode if mode in ('必闪','闪避后手') else '',
                            later=True,elemental=mode=='属性',blind_self=True,observed=True)
                        intercepted = (mode in ('闪避后手','属性')) or target=='对方'
                        miss=intercepted and not sure
                        self.assertEqual((d['hit'],d['display_miss'],d['evaded']),
                                         (not miss,miss,miss and mode!='致盲'))

    def test_no_apparent_self_miss(self):
        for mode in ('必闪','闪避后手'):
            _,d=Move(1,1).cast(target='自身',sure=True,dodge=mode,later=True,miss_on_dodge=True)
            self.assertFalse(d['display_miss'] or d['evaded'])

    def test_self_cast_with_real_window(self):
        for pet,sid in [('帽兜小玉',3983),('圣湮伊莱娜',2433)]:
            c=make(pet,sid)
            self.assertTrue(c.s.sure)
            c.s=replace(c.s,sure=False)
            c.m['blind_turns']={'0':3}
            c.r['later']=c.turn
            c.first=False
            self.assertFalse(c.check())
            self.assertTrue(c.out['check']['display_miss'])
            c.r.pop('later',None)
            c.r['dodge']=c.turn
            self.assertTrue(c.check())
            self.assertFalse(c.out['check']['display_miss'])

    def test_default_and_optout(self):
        self.assertTrue(Skill('普通',3,power=1).sure)
        self.assertTrue(Technique('普通',3).sure)
        self.assertFalse(Skill('指定',3,power=1,sure=False).sure)
        for hint in ('','常规','必中'):
            self.assertTrue(skill_sure(1,hint))
        for hint in ('非必中','可被闪避','首回合非必中·有未命中说明'):
            self.assertFalse(skill_sure(1,hint))
        for pet,sid in [('耀阳土王',2038),('极丶魔尾战猫',2006)]:
            c=make(pet,sid)
            c.r['later']=c.turn
            self.assertFalse(c.check())

    def test_metadata(self):
        self.assertTrue(metadata_skill({'id':434}).sure)
        for sid in (1147,1357):
            self.assertFalse(metadata_skill({'id':sid}).sure)

    def test_first_only_under_blind(self):
        for pet,sid in [('塞勒姆',3813),('巴哈姆特',3268),('卡利俄珀',3351),('织魇帅帅',3667)]:
            for follow in (False,True):
                c=make(pet,sid,follow=follow)
                c.m['blind']={'0':1}
                self.assertEqual(c.check(),not follow)
