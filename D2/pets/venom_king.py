"""幻鸩毒王与如意毒王插件（无血脉）。"""
from pets.base import PetPlugin, cleanse


class VenomKingBase(PetPlugin):
    talent_override = ('无血脉', 0)
    innate_immunities = frozenset({'睡眠', '恐惧', '冰冻', '麻醉', '迷惑', '混乱'})
    ult_sid = 0
    seal_sid = 0
    wing_sid = 0
    eye_sid = 0
    dark_sid = 0
    ult_field = True
    wing_field = False
    eye_zhenshou_cleanse_scale = False

    def _slot_ult(self, pet):
        for idx, s in enumerate(pet.skills):
            if s.sid == self.ult_sid:
                return idx
        return None

    def on_enter_always(self, game, side, old, turn):
        pet, mem = game.info(side)
        front = game.battle.teams[side].front
        idx = self._slot_ult(pet)
        if idx is not None:
            front.defence['potion_allow'] = [idx]
        if mem.get('zhenshou'):
            front.immune_down = True

    def on_round_prepare(self, game, side, pet, mem):
        if mem.get('zhenshou'):
            game.battle.teams[side].front.immune_down = True

    def is_skill_immune(self, game, side, pet, mem, status):
        return bool(mem.get('zhenshou') or self.name in game.battle.teams[side].shared.get('venom_immune_names', ()))

    def on_skill(self, cast, sid):
        if sid == self.ult_sid:
            self._do_ult(cast)
            return True
        if sid == self.seal_sid:
            self._do_seal(cast)
            return True
        if sid == self.wing_sid:
            self._do_wing(cast)
            return True
        if sid == self.eye_sid:
            self._do_eye(cast)
            return True
        if sid == self.dark_sid:
            self._do_dark(cast)
            return True
        return super().on_skill(cast, sid)

    def _do_ult(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum)
        for idx, s in enumerate(c.p.skills):
            if idx != c.k and c.own[idx] < s.pp:
                c.restore(s.pp - c.own[idx], slots=[idx])
        c.u.change('魔攻', 2)
        if self.ult_field:
            c.field('瘴气', 6)
        c.m['zhenshou'] = True
        names = c.a.shared.setdefault('venom_immune_names', [])
        if self.name not in names:
            names.append(self.name)
        c.u.immune_down = True

    def _do_seal(self, c):
        if c.i != c.j:
            was_bound = '束缚' in c.v.ticks
            c.status('束缚')
            c.delete(2)
            if was_bound:
                c.power = 0
                if c.v.hp > 0:
                    c.strike(999)
        if not c.m.get('zhenshou'):
            if c.i != c.j:
                if c.v.hp > 0:
                    for k, v in list(c.v.stages.items()):
                        if v > 0:
                            c.v.change(k, mode='invert', force=True, bypass_lock=True)
                c.l['_venom_seal_heal'] = True
        else:
            c.out['force_crit'] = True
            c.l['_venom_seal_splash'] = True

    def _do_wing(self, c):
        if self.wing_field:
            c.field('瘴气', 6)
        c.heal(c.u.maximum * 30 // 100)
        ally_heal = c.u.maximum * 20 // 100
        for idx in c.a.bench():
            c.a.members[idx].heal(ally_heal)
        if c.first:
            if not c.m.get('zhenshou'):
                c.l['convert_later'] = c.turn
            else:
                foe_loc = c.g.info(1 - c.i)[1]['local']
                foe_loc['reverse'] = max(foe_loc.get('reverse', -1), c.turn)
                foe_loc['reverse_neg_bonus'] = max(foe_loc.get('reverse_neg_bonus', -1), c.turn)

    def _do_eye(self, c):
        if c.i != c.j:
            res = c.g.apply_status(c.j, '迷惑', source=c.i)
            c.log('迷惑', result=res)
            if res == '免疫':
                c.restore(1, exclude=c.k)
        if not c.m.get('zhenshou'):
            if c.v.hp > 0 and c.j != c.i:
                c.r['power_weak'] = {
                    'pct': 60,
                    'until': c.turn + 1,
                    'source': [c.i, c.a.active],
                    'perm': False,
                }
                c.sustain('power_weak_timer', 1)
                c.l['power_weak_target'] = [c.j, c.d.active]
            before_ticks = list(c.u.ticks)
            before_negs = {k: v for k, v in c.u.stages.items() if v < 0}
            cleanse(c.u)
            if c.i != c.j and c.v.hp > 0:
                for st in before_ticks:
                    if st not in c.u.ticks:
                        c.g.apply_status(c.j, st, source=c.i)
                for k, v in before_negs.items():
                    if c.u.stages.get(k, 0) > v:
                        c.v.change(k, v, force=False)
        else:
            if self.eye_zhenshou_cleanse_scale:
                before_ticks = set(c.u.ticks)
                before_negs = {k for k, v in c.u.stages.items() if v < 0}
                cleanse(c.u)
                cleansed = sum(1 for st in before_ticks if st not in c.u.ticks) + sum(
                    1 for k in before_negs if c.u.stages.get(k, 0) >= 0
                )
                c.u.change('魔攻', 1 + cleansed)
            else:
                cleanse(c.u)
                c.u.change('魔攻', 2)

    def _do_dark(self, c):
        if c.i != c.j:
            c.status('剧毒')
            if c.v.hp > 0:
                c.strike((c.v.maximum - c.v.hp) * 35 // 100)
        if not c.m.get('zhenshou'):
            if c.i != c.j and c.last is not None:
                c.delete(5, [c.last])
        else:
            empty_cnt = sum(v == 0 for v in c.own)
            c.power = 120 * (c.u.maximum + (c.u.maximum - c.u.hp)) // c.u.maximum + 30 * empty_cnt

    def on_cast_after(self, c):
        if c.l.pop('_venom_seal_heal', False) and c.u.hp > 0:
            total = c.output + getattr(c, 'fixed_loss', 0)
            if total > 0:
                c.heal(total)
        if c.l.pop('_venom_seal_splash', False) and c.i != c.j and c.output > 0:
            amt = c.output * 30 // 100
            if amt > 0:
                c.splash(amt)

    def status_badges(self, game, side, slot, mem):
        return ['鸩兽形态' if mem.get('zhenshou') else '蔷薇形态']


class HuanzhenPlugin(VenomKingBase):
    name = '幻鸩毒王'
    ult_sid = 1760
    seal_sid = 1761
    wing_sid = 1763
    eye_sid = 1762
    dark_sid = 1764
    default_skills = (1760, 1761, 1763, 1762)
    skill_pool = (1760, 1761, 1763, 1762, 1764, 1438)
    self_target_skills = frozenset({1760, 1763})
    protected_skills = frozenset({1760})
    independent_skills = {1761: ('效果',), 1764: ('效果',)}
    crest = (
        '#b86bff',
        '#4c1d7a',
        'M24 5c-4 7-11 11-11 20a11 11 0 0 0 22 0c0-9-7-13-11-20Zm-5 19a5 5 0 0 1 10 0c0 3-2 6-5 8-3-2-5-5-5-8Z',
    )
    skill_tips = {
        '万毒鸩羽': '净化回满，重置其他技 PP，+2 魔攻召瘴气 6 回合；永久进入鸩兽形态（免疫异常与负面）。PP 免疫删除且仅可被药剂回复。',
        '寂灭封印': '束缚并删全技 2 PP（已束缚则取消威力打 999 固伤）；蔷薇强置穿透锁强倒置敌正强并吸血，鸩兽必暴且 30% 波及。miss 仍生效。',
        '娑罗蔓羽': '回 30% 血并回存活队友 20% 自身最大精力；蔷薇受后手伤转治疗，鸩兽使对手后手回血变毒奶且按负面等级加伤。',
        '幻魅之瞳': '迷惑对手（被免回其他 1 PP）；蔷薇虚弱敌 60% 1 回合（换下延续）并转移自身异常负面，鸩兽净化+2 魔攻。必中。',
        '暗天蚀日': '剧毒并追 35% 敌已损固伤；蔷薇删最近技 5 PP，鸩兽按自身已损与空 PP 技能数大幅增威。miss 仍生效。',
    }


class RuyiVenomPlugin(VenomKingBase):
    name = '如意毒王'
    ult_sid = 2070
    seal_sid = 2071
    wing_sid = 2073
    eye_sid = 2072
    dark_sid = 2074
    ult_field = False
    wing_field = True
    eye_zhenshou_cleanse_scale = True
    default_skills = (2070, 2071, 2073, 2072)
    skill_pool = (2070, 2071, 2073, 2072, 2074, 1438)
    self_target_skills = frozenset({2070, 2073})
    protected_skills = frozenset({2070})
    independent_skills = {2071: ('效果',), 2074: ('效果',)}
    crest = (
        '#c77dff',
        '#5b189a',
        'M24 5c-4 7-11 11-11 20a11 11 0 0 0 22 0c0-9-7-13-11-20Zm0 10 5 9-5 9-5-9Z',
    )
    skill_tips = {
        '如意': '净化回满，重置其他技 PP，+2 魔攻；永久进入如意使者形态（免疫异常与负面）。PP 免疫删除且仅可被药剂回复。',
        '安康': '束缚并删全技 2 PP（已束缚则取消威力打 999 固伤）；蔷薇强置穿透锁强倒置敌正强并吸血，鸩兽必暴且 30% 波及。miss 仍生效。',
        '顺心': '召瘴气 6 回合，回 30% 血并回存活队友 20% 自身最大精力；蔷薇受后手伤转治疗，鸩兽使对手后手回血变毒奶且按负面等级加伤。',
        '和气': '迷惑对手（被免回其他 1 PP）；蔷薇虚弱敌 60% 1 回合（换下延续）并转移自身异常负面，如意使者净化并强化 1+净化的异常与负面项数级魔攻。必中。',
        '祸福': '剧毒并追 35% 敌已损固伤；蔷薇删最近技 5 PP，鸩兽按自身已损与空 PP 技能数大幅增威。miss 仍生效。',
    }



class _VenomPrePlugin(VenomKingBase):
    ult_sid = 0
    seal_sid = 1761
    wing_sid = 1763
    eye_sid = 1762
    dark_sid = 1764
    default_skills = (1761, 1763, 1762, 1764)
    skill_pool = (1761, 1763, 1762, 1764, 1438)
    supplemental_skills = frozenset({1761, 1763, 1762, 1764, 1438})
    self_target_skills = frozenset({1763})
    independent_skills = {1761: ('效果',), 1764: ('效果',)}


class ManyuDuhouPlugin(_VenomPrePlugin):
    name = '蔓羽毒后'
    crest = ('#ab47bc', '#4a148c', 'M24 5c-4 7-11 11-11 20a11 11 0 0 0 22 0c0-9-7-13-11-20z')


class JinyingXianziPlugin(_VenomPrePlugin):
    name = '堇楹仙子'
    crest = ('#ba68c8', '#6a1b9a', 'M24 5c-4 7-11 11-11 20a11 11 0 0 0 22 0c0-9-7-13-11-20z')


class ZiweiLangerPlugin(_VenomPrePlugin):
    name = '紫薇莨儿'
    crest = ('#ce93d8', '#7b1fa2', 'M24 5c-4 7-11 11-11 20a11 11 0 0 0 22 0c0-9-7-13-11-20z')
