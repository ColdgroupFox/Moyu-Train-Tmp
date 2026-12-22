"""耀阳土王（2560）宠物插件（血脉：15 日月之眼）。"""
from affinity import TABLE
from phases import remaining_sustain
from timing import activate_third_plugin
from pets.base import PetPlugin, cleanse, reset


class YaoyangTuwangPlugin(PetPlugin):
    name = '耀阳土王'
    default_skills = (2039, 2041, 2040, 2037)
    skill_pool = (2039, 2041, 2040, 2037, 2038)
    self_target_skills = frozenset({2039, 2037})
    repeat_skills = {2041: 4}
    independent_skills = {2041: ('效果',)}
    protected_skills = frozenset({2039})
    own_restore_exception_skills = frozenset({2039})
    crest = ('#ffb300', '#6d4c41', 'M24 4l5 10 11 2-8 8 2 11-10-5-10 5 2-11-8-8 11-2z')
    skill_tips = {
        '耀阳颂': '净化回满血并回其他技 5 PP，免疫后手任意伤；免疫负面 2 回合且本场永久免疫异常。PP 免删不可回。',
        '地爆天星': '连续 5 回合降非神系克制伤 25%，每回合叠地爆固伤回等量血（含空 PP*10）；首回合免控 3 回合、净负面回血回 PP、令敌额外耗 1 PP；面对草/冰/水/神水/神火/神草属性对手获 1 回必闪，耀阳颂耗尽另闪避后手。miss 仍生效。',
        '圣辉地焰': '依地爆增威，召沃土 6 回合（成功回首格/失败删全 1）；耀阳颂耗尽必暴但回血减半，未耗尽强重置敌正面删回 PP；清仇恨或净阵亡辉月土王造 9999 固伤。必中。',
        '混天沌地': '回 50% 已损精力，5 回合免异常召沃土；有异常负面净化并回自身与辉月土王全技 1 PP 且 5 回合免负；召失败回最少 PP 技 2 PP。',
        '地动山摇': '恐惧（免疫回本技 1 PP）；5 回合圣辉地焰波及 50%（耀阳颂耗尽 30%）。miss 仍生效。',
    }

    @staticmethod
    def _2039_exhausted(c):
        for idx, s in enumerate(c.p.skills):
            if s.sid == 2039:
                return c.own[idx] <= 0
        return False

    def is_skill_immune(self, game, side, pet, mem, status):
        return bool(mem.get('yaoyang_perm_immune'))

    def on_before_power_hit(self, cast):
        if cast.p.awake and cast.i != cast.j and cast.v.shield > 0:
            cast.v.shield = 0
            cast.log('日月之眼清盾')

    def on_power_immune_intercept(self, cast, output):
        return (
            cast.i != cast.j
            and cast.r.get('yaoyang_immune_later_turn') == cast.turn
            and not cast.first
        )

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if mem.get('local', {}).get('yaoyang_immune_later_turn') == game.turn:
            if getattr(game, 'first', None) == side and getattr(game, '_segment_enemy', True):
                return 0, 0, cap
        return main, fixed, cap

    def on_defend_scale(self, cast):
        if remaining_sustain(cast.r, 'dibao_red', cast.turn) > 0:
            if cast.out.get('effective') and cast.out.get('relation_element') not in ('神火', '神水', '神草'):
                cast.scale = cast.scale * 75 // 100

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        game.memory[foe_side][exiting_slot].pop('dibao', None)

    def extra_pp_cost(self, game, actor_side, owner_side, owner_pet, owner_mem, skill):
        if actor_side != owner_side and remaining_sustain(owner_mem.get('local', {}), 'dibao_extra_pp', game.turn) > 0:
            return True
        return False

    def on_cast_before_script(self, cast, hit):
        if not cast.follow:
            cast.l.pop('yaoyang_immune_later_turn', None)

    def on_cast_after(self, cast):
        if cast.l.pop('shenghui_after', False) and cast.output > 0:
            pct = 20 if cast.l.pop('shenghui_half_heal', False) else 40
            cast.heal(cast.output * pct // 100)
            if remaining_sustain(cast.l, 'didong_splash', cast.turn) > 0:
                sp_pct = 30 if self._2039_exhausted(cast) else 50
                cast.splash(cast.output * sp_pct // 100)

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        cnt = game.info(foe_side)[1].get('dibao', 0)
        return [f'地爆 {cnt}'] if cnt > 0 else []

    def skill_2039(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum)
        c.restore(5, exclude=c.k)
        c.l['yaoyang_immune_later_turn'] = c.turn
        c.sustain('negative', 2)
        c.u.immune_down = True
        c.m['yaoyang_perm_immune'] = True

    def skill_2041(self, c):
        if not c.follow:
            c.sustain('dibao_red', 5)
            c.extend_sustain('immune', 3)
            if c.u.ticks or any(v < 0 for v in c.u.stages.values()):
                cleanse(c.u)
                c.heal(30)
                c.restore(1, slots=[c.k])
            c.sustain('dibao_extra_pp', 5)
            opp = 1 - c.i
            activate_third_plugin([c.g.info(x)[1]['local'] for x in (0, 1)], c.l, [opp, c.b.teams[opp].active])
            if any(t in ('草', '冰', '水', '神水', '神火', '神草') for t in c.v.types):
                c.sustain('dodge', 1)
            if self._2039_exhausted(c):
                c.sustain('later', 1)
        foe_mem = c.g.info(c.j)[1]
        cnt = min(5, foe_mem.get('dibao', 0) + 1)
        foe_mem['dibao'] = cnt
        empty_pp = sum(1 for x in c.own if x <= 0)
        amt = 50 + 5 * cnt + 10 * empty_pp
        c.strike(amt)
        c.heal(amt)

    def skill_2040(self, c):
        foe_mem = c.g.info(c.j)[1]
        c.power += 20 * foe_mem.get('dibao', 0)
        if c.field('沃土', 6):
            first_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid != 2039), None)
            if first_slot is not None:
                c.restore(1, slots=[first_slot])
        else:
            c.delete(1)
        ex = self._2039_exhausted(c)
        c.l['shenghui_half_heal'] = ex
        c.l['shenghui_after'] = True
        if ex:
            c.out['force_crit'] = True
        else:
            tot = reset(c.v, force=True, rule='穿透锁强')
            if tot > 0:
                c.delete(min(3, tot))
                rest = min(3, (tot + 1) // 2)
                if rest > 0:
                    c.restore(rest, exclude_ids=(2039,))
                    for idx, pet in enumerate(c.g.spec[c.i]):
                        if idx != c.a.active and pet.name == '辉月土王':
                            c.g.change_pp(c.i, rest, member=idx)
        trig_9999 = False
        if foe_mem.pop('hate_mark', False):
            trig_9999 = True
        for idx, pet in enumerate(c.g.spec[c.i]):
            if idx != c.a.active and pet.name == '辉月土王':
                m = c.a.members[idx]
                if m.hp <= 0 and (m.ticks or any(v < 0 for v in m.stages.values())):
                    cleanse(m)
                    trig_9999 = True
        if trig_9999:
            c.strike(9999)
