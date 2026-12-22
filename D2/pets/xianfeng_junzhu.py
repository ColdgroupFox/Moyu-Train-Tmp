"""极丶先锋君主（2374）宠物插件。"""
from pets.base import PetPlugin, cleanse, reset
from pets.common_skills import SUPPLEMENTAL_META


class XianfengJunzhuPlugin(PetPlugin):
    name = '极丶先锋君主'
    talent_override = (0, '')
    innate_immunities = frozenset({'睡眠', '冰冻', '恐惧', '麻醉', '迷惑', '混乱', '束缚'})
    default_skills = (1638, 1639, 1640, 1442)
    skill_pool = (1638, 1639, 1640, 1442, 1410, 90021)
    supplemental_skills = frozenset({90021})
    extra_skill_meta = SUPPLEMENTAL_META
    self_target_skills = frozenset({1638})
    crest = ('#eceff1', '#37474f', 'M24 6l12 10-4 20H16l-4-20z')
    skill_tips = {
        '白与黑': '净化自身异常与负面强化，回 40% 最大精力；PP 偶数为天使形态、奇数或未带为恶魔形态。',
        '魔与道': '恶魔形态非必中，删全 2 PP 并恐惧（免疫波及 30% 基础魔攻）；天使形态必中，+2 魔攻并全队存活回 30% 基础魔攻。',
        '因与果': '恶魔形态必中，威力前非强重置敌正面并追 150% 威伤固伤；天使形态非必中，回其他 2 PP 并虚弱 50% 威伤 1 回合（立即换下延续）。',
        '互相伤害': '依已损与异常负面造成固伤后净化自身。必中。',
        '吸风饮露': '删最近技 5 PP，回 50+35% 已损精力。miss 仍生效。',
    }

    @staticmethod
    def _is_angel(pet, pp_row):
        for idx, s in enumerate(pet.skills):
            if s.sid == 1638:
                return pp_row[idx] % 2 == 0
        return False

    def on_check_certain(self, cast, certain):
        angel = self._is_angel(cast.p, cast.own)
        if cast.key == 1639:
            return angel
        if cast.key == 1640:
            return not angel
        return certain

    def on_cast_after(self, cast):
        if cast.l.pop('yinguo_after', False):
            if self._is_angel(cast.p, cast.own):
                cast.restore(2, exclude=cast.k)
                cast.r['power_weak'] = {'pct': 50, 'until': cast.turn, 'owner': (cast.i, cast.a.active)}
            elif cast.output > 0 and cast.v.hp > 0:
                cast.strike(cast.output * 150 // 100)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        opp_loc = game.info(1 - side)[1].get('local', {})
        pw = opp_loc.get('power_weak')
        if pw and pw.get('owner') == (side, exiting_slot):
            pw['perm'] = True

    def status_badges(self, game, side, slot, mem):
        pet = game.spec[side][slot]
        return ['天使形态' if self._is_angel(pet, game.pp[side][slot]) else '恶魔形态']

    def skill_1638(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 40 // 100)

    def skill_1639(self, c):
        if self._is_angel(c.p, c.own):
            c.u.change('魔攻', 2)
            amt = c.p.magic * 30 // 100
            if amt > 0:
                c.heal(amt)
                for idx, m in enumerate(c.a.members):
                    if idx != c.a.active and m.hp > 0:
                        m.heal(amt)
        else:
            c.delete(2)
            if c.status('恐惧') == '免疫':
                c.splash(c.p.magic * 30 // 100)

    def skill_1640(self, c):
        if not self._is_angel(c.p, c.own):
            reset(c.v, force=False)
        c.l['yinguo_after'] = True
