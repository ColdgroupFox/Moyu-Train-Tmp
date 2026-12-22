"""雷嘉（2817）宠物插件（血脉：4 迅捷）。"""
import rules215 as fx
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, positive, is_negative_immune


class LeijiaPlugin(PetPlugin):
    name = '雷嘉'
    innate_immunities = frozenset({'恐惧', '麻醉'})
    default_skills = (2551, 2552, 2553, 1342)
    skill_pool = (2551, 2552, 2553, 1342, 1410, 1539, 507)
    self_target_skills = frozenset({2551})
    repeat_skills = {2552: 2}
    independent_skills = {2552: ('效果',)}
    crest = ('#ffe066', '#b58900', 'M26 4L12 24h10l-4 20 16-22H24z')
    skill_tips = {
        '瑶光启明': '净化回 50% 血，6 回合免控受伤-30% 并增强雷暴删 PP；依净化前迷惑混乱/正面/负面分别赋必中增伤、回 PP、受非电威伤删回 PP。',
        '星芒沉雾': '连续 3 回合固伤 15% 魔攻（上限 200）；首回合先手敌回血减半并跟回、闪避后手转移敌正面；后续回合删敌全 PP 并双倍回己当回合技 PP。miss 仍生效。',
        '鸣振重渊': '不免疫恐麻必暴删全 2 PP 回其他 1 PP；打水翼威力升至 130；打电草龙神草降 2 级魔防（失败删全 2 PP 并两段 65 全体伤）；均不满足降 1 级魔防（失败删全 1 PP 并一段 65 全体伤）。必中。',
        '超人射线': '威力前非强制重置敌正面强化，删全技 2 PP。miss 无效。',
        '吸风饮露': '删最近技 5 PP，回 50+35% 已损精力。miss 仍生效。',
        '秘法洪流': '威力前+1 魔攻，删全 1 PP 回其他 1 PP。miss 无效。',
        '聚能电斩': '降自身 1 物防并解除对手麻醉。miss 仍降物防。',
    }

    def _sync_speed_mod(self, game, side, pet):
        front = game.battle.teams[side].front
        if pet.awake and pet.talent_id == 4:
            front.modify('xunjie_spd', '提升速度', '全部', 30, 9999)
        else:
            front.modifiers.pop('xunjie_spd', None)

    def on_enter_always(self, game, side, old, turn):
        self._sync_speed_mod(game, side, game.info(side)[0])

    def on_round_prepare(self, game, side, pet, mem):
        self._sync_speed_mod(game, side, pet)

    def on_check_certain(self, cast, certain):
        if remaining_sustain(cast.l, 'yaoguang_sure', cast.turn) > 0:
            return True
        return certain

    def on_attack_scale(self, cast):
        if remaining_sustain(cast.l, 'yaoguang_sure', cast.turn) > 0:
            cast.scale = cast.scale * 150 // 100

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if n > 0 and remaining_sustain(loc, 'yaoguang', game.turn) > 0:
            n = n * 70 // 100
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.get('local', {})
        if remaining_sustain(loc, 'yaoguang_neg', game.turn) > 0 and loc.get('yaoguang_neg_trig') != game.turn:
            ac = getattr(game, '_active_cast', None)
            if ac is not None and ac.s.power > 0 and ac.s.element != '电' and result.get('power_output', 0) > 0:
                loc['yaoguang_neg_trig'] = game.turn
                game.change_pp(1 - side, -1)
                cur_slot = game.selected[side]
                game.change_pp(side, 1, exclude=cur_slot)

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side != target_side and mem.get('local', {}).get('xingmang_half_turn') == game.turn:
            return 0, 50, False
        return 0, 0, False

    def on_heal_after(self, game, owner_side, target_side, pet, mem, gain, source):
        if owner_side != target_side and source != '跟随回血' and mem.get('local', {}).get('xingmang_half_turn') == game.turn:
            if gain > 0:
                game.heal(owner_side, gain, source='跟随回血')

    def on_cast_reaction(self, cast, hit):
        if not cast.follow and cast.r.get('xingmang_evade_turn') == cast.turn and cast.out.get('check', {}).get('evaded'):
            foe_pos = positive(cast.u)
            stolen = 0
            if is_negative_immune(cast.u, cast.l, cast.turn):
                for k in list(foe_pos):
                    row = cast.u.change(k, -1, force=True)
                    if row['old'] != row['new']:
                        cast.v.change(k, 1)
                        stolen += 1
            else:
                for k, v in list(foe_pos.items()):
                    row = cast.u.change(k, -v, force=False)
                    moved = row['old'] - row['new']
                    if moved > 0:
                        cast.v.change(k, moved)
                        stolen += moved
            cast.r['xingmang_stolen'] = stolen

    def status_badges(self, game, side, slot, mem):
        if game.battle.teams[side].shared.get('thunderstorm_boost_perm') or remaining_sustain(mem.get('local', {}), 'yaoguang_thunder', game.turn) > 0:
            return ['雷暴增强']
        return []

    def skill_2551(self, c):
        had_conf = bool(set(c.u.ticks) & {'迷惑', '混乱'})
        had_pos = bool(positive(c.u))
        had_neg = any(v < 0 for v in c.u.stages.values())
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 6)
        c.sustain('yaoguang', 6)
        if had_conf:
            c.sustain('yaoguang_sure', 6)
        if had_pos:
            c.restore(2, slots=[c.k])
        if had_neg:
            c.sustain('yaoguang_neg', 6)
        ok = c.field('雷暴', 6, True)
        elec_allies = sum(1 for idx, pet in enumerate(c.g.spec[c.i]) if idx != c.a.active and '电' in pet.types)
        if not ok or elec_allies >= 3:
            c.a.shared['thunderstorm_boost_perm'] = True
        else:
            c.sustain('yaoguang_thunder', 6)

    def skill_2552(self, c):
        amt = min(200, int(fx.ability(c.u, c.p, '魔攻')) * 15 // 100)
        if amt > 0:
            c.strike(amt)
        if not c.follow:
            c.l['xingmang_stolen'] = 0
            if c.first:
                c.l['xingmang_half_turn'] = c.turn
            c.sustain('later', 1)
            c.l['xingmang_evade_turn'] = c.turn
        else:
            stolen = c.l.get('xingmang_stolen', 0)
            if stolen > 0:
                del_n = min(2, stolen)
                c.delete(del_n)
                cur_slot = c.g.selected[c.i]
                if cur_slot is not None:
                    c.restore(2 * del_n, slots=[cur_slot])

    def skill_2553(self, c):
        cond1 = bool(set(c.v.types) & {'水', '翼'})
        cond2 = bool(set(c.v.types) & {'电', '龙', '草', '神草'})
        if cond1:
            c.power = max(c.power, 130)
        if cond2:
            r2 = c.v.change('魔防', -2, force=False)
            if r2['old'] == r2['new']:
                c.delete(2)
                for _ in range(2):
                    c.strike(65)
                    c.splash(65)
        elif not cond1:
            r1 = c.v.change('魔防', -1, force=False)
            if r1['old'] == r1['new']:
                c.delete(1)
                c.strike(65)
                c.splash(65)
        if not (c.g.immune(c.j, '恐惧') and c.g.immune(c.j, '麻醉')):
            c.out['force_crit'] = True
            c.delete(2)
            c.restore(1, exclude=c.k)
