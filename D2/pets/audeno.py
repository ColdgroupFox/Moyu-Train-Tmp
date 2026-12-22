"""钧霆奥德诺插件（血脉：神霄苍雷）。"""
import affinity
import status_core
from extensions214 import cast_ground
from phases import remaining_sustain, restart_follow, sustain
from pets.base import PetPlugin, cleanse


class AudenoPlugin(PetPlugin):
    name = '钧霆奥德诺'
    default_skills = (3383, 3384, 3385, 3387)
    skill_pool = (3383, 3384, 3385, 3386, 3387, 1464)
    self_target_skills = frozenset({3383})
    protected_skills = frozenset({3383, 3387})
    crest = (
        '#ffe066',
        '#2856a8',
        'M26 4 12 24h10l-4 20 18-24H26Z',
    )
    skill_tips = {
        '震引明光': '净化回 50%，5 回合免控召雷暴、威力 +30、固伤 -40；未耗尽回队友高于 50% 血部分，耗尽回其他技 4 PP、物攻置 1 级且延至 9 回合进力天使，防控随换下暂停。',
        '电戟破空': '恐惧删全技 PP，威力前按明光回血净化倒置负面；波及敌最高血队友 30%（雷暴 50%）；按明光追固伤与回 PP；力天使视敌物防 -1。必中。',
        '踆乌晰耀': '删本回合 PP 回电戟 PP，降敌物防（雷暴失败置物攻 1）；力天使必中赋明光，任一方强化变动威力后追 25% 损血固伤。',
        '列缺摧峦': '敌有明光额外发动 1 回合（共至少 2 回合）；首回合自净赋明光与雷暴追固伤，后续属性随主动技（电系 50% 吸血），末回合赋明光。',
        '星河逐电': '4 回合免控类、召雷暴 6 回合；赋明光获等量瑜华并回血；下招转明光、>=2 4 回合负面减半、=3 回其他技 2 PP 并追固伤回血。必中免删。',
    }

    @staticmethod
    def _slot_3383(pet):
        return next((idx for idx, s in enumerate(getattr(pet, 'skills', ())) if s.sid == 3383), None)

    def _is_power_angel(self, game, side, slot, pet):
        idx = self._slot_3383(pet)
        return idx is not None and game.pp[side][slot][idx] == 0

    @staticmethod
    def _is_god(subj):
        return any(t in affinity.GODS for t in subj.types)

    @staticmethod
    def _add_mingguang(game, foe_side, delta):
        if game.battle.teams[foe_side].front.hp > 0:
            fl = game.info(foe_side)[1]['local']
            fl['mingguang'] = min(3, fl.get('mingguang', 0) + delta)

    def on_enter_always(self, game, side, old, turn):
        pet, mem = game.info(side)
        loc = mem['local']
        loc['attacked_foe_slots'] = []
        idx = self._slot_3383(pet)
        if idx is not None:
            imm_left = mem.pop('zhenyin_immune_left', 0)
            zy_left = mem.pop('zhenyin_left', 0)
            if imm_left > 0:
                sustain(loc, 'immune', imm_left, idx, turn)
            if zy_left > 0:
                sustain(loc, 'zhenyin', zy_left, idx, turn)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        loc = mem.get('local', {})
        idx = self._slot_3383(pet)
        if idx is not None:
            imm = loc.get('durations', {}).get('immune')
            if imm is not None and imm[0] == idx:
                mem['zhenyin_immune_left'] = remaining_sustain(loc, 'immune', game.turn)
            zy = loc.get('durations', {}).get('zhenyin')
            if zy is not None and zy[0] == idx:
                mem['zhenyin_left'] = remaining_sustain(loc, 'zhenyin', game.turn)
        game.info(1 - side)[1].get('local', {}).pop('mingguang', None)

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem['local']
        loc['turn_stages_snap'] = [dict(t.front.stages) for t in game.battle.teams]
        rng = loc.get('xinghe_neg_half_range')
        if rng and rng[0] <= game.turn <= rng[1]:
            game.battle.teams[side].front.modify('xinghe_neg_half', '强化减效负向', '全部', 50, 1)

    def is_immune(self, game, side, pet, mem, status):
        return bool(mem.get('local', {}).get('vs_god_immune'))

    def is_skill_immune(self, game, side, pet, mem, status):
        return mem.get('local', {}).get('xinghe_ctrl_immune', -1) >= game.turn and status in status_core.CONTROL

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side == target_side and pet.awake:
            mg = game.info(1 - owner_side)[1].get('local', {}).get('mingguang', 0)
            if mg > 0:
                return 5 * mg, 0, False
        return 0, 0, False

    def on_heal_mods(self, game, owner_side, target_side, pet, mem):
        if owner_side == target_side and pet.awake:
            p = game.battle.teams[owner_side].front
            if p.hp * 2 <= p.maximum:
                mem['local']['_shenxiao_cap50'] = True
                return 0, 50
            mem['local']['_shenxiao_cap50'] = False
        return 0, 100

    def on_heal_ceiling_overflow(self, game, side, pet, mem, overflow_amount, source):
        if pet.awake and overflow_amount > 0 and mem.get('local', {}).pop('_shenxiao_cap50', False):
            p = game.battle.teams[side].front
            if p.shield < 200:
                p.shield = min(200, p.shield + overflow_amount)

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        attacked = owner_mem.get('local', {}).get('attacked_foe_slots')
        if attacked and exiting_slot in attacked:
            attacked.remove(exiting_slot)

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if mem['local'].get('zhenyin', -1) >= game.turn and fixed > 0:
            fixed = max(0, fixed - 40)
        return main, fixed, cap

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if defender.awake:
            p = game.battle.teams[side].front
            if p.hp * 2 <= p.maximum:
                new_cap = max(60, p.maximum * 10 // 100)
                cap = new_cap if cap is None else min(cap, new_cap)
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem['local']
        if defender.awake and not loc.get('shenxiao_half_used') and result.get('hp_loss', 0) > 0 and result.get('hp', 0) > 0:
            p = game.battle.teams[side].front
            if result['hp_before'] * 2 >= p.maximum and result['hp'] * 2 < p.maximum:
                loc['shenxiao_half_used'] = True
                loc['invincible'] = game.turn

    def on_attack_params(self, cast):
        params = {}
        if cast.key == 3384 and self._is_power_angel(cast.g, cast.i, cast.a.active, cast.p):
            params['def_stage_override'] = -1
        if cast.key == 3386 and cast.follow:
            own_sel = cast.g.selected[cast.i]
            if own_sel is not None:
                params['skill_element'] = cast.p.skills[own_sel].element
        return params

    def on_attack_scale(self, cast):
        if not cast.p.awake:
            return
        if self._is_god(cast.v):
            cast.scale = cast.scale * 115 // 100
        if cast.m.get('slain_god'):
            cast.scale = cast.scale * 120 // 100

    def on_fixed_scale(self, game, source, target, pet, mem, amount):
        if not pet.awake or source == target:
            return amount
        if self._is_god(game.battle.teams[target].front):
            amount = amount * 115 // 100
        if mem.get('slain_god'):
            amount = amount * 120 // 100
        return amount

    def on_check_certain(self, cast, certain):
        if cast.key == 3385 and self._is_power_angel(cast.g, cast.i, cast.a.active, cast.p):
            return True
        return certain

    def on_strike_post(self, cast, result, power):
        if cast.p.awake and cast.i != cast.j and result.get('knocked_out') and self._is_god(cast.v):
            cast.m['slain_god'] = True

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.l.get('xinghe_convert_set') is not None and cast.l.get('xinghe_convert_set') != cast.turn:
            cast.l.pop('xinghe_convert_set', None)
            cast.l['_yuhua_to_convert'] = cast.l.pop('yuhua', 0)
        cast.l['_cast_foe_mg'] = cast.g.info(1 - cast.i)[1].get('local', {}).get('mingguang', 0)
        if not cast.follow and cast.s.category != '变化' and cast.l.get('zhenyin', -1) >= cast.turn:
            cast.power += 30
        if cast.p.awake and not cast.follow and cast.s.category != '变化' and hit and cast.u.shield > 0:
            spend = min(40, cast.u.shield)
            cast.u.shield -= spend
            cast.power += 40
        if cast.p.awake and hit and cast.s.category != '变化' and self._is_power_angel(cast.g, cast.i, cast.a.active, cast.p) and cast.i != cast.j:
            attacked = cast.l.setdefault('attacked_foe_slots', [])
            if cast.d.active in attacked:
                cast_ground(cast.g, cast.i, '雷暴', 3, cast.first)
            else:
                attacked.append(cast.d.active)

    def skill_3383(self, c):
        before_hp = c.u.hp
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        if c.own[c.k] > 0:
            c.extend_sustain('immune', 5)
            c.sustain('zhenyin', 5)
            c.field('雷暴', 5, True)
            excess = max(0, min(300, before_hp - c.u.maximum // 2))
            if excess > 0:
                for idx in c.a.bench():
                    c.a.members[idx].heal(excess)
        else:
            c.restore(4, exclude=c.k)
            old_a = c.u.stages.get('攻击', 0)
            c.u.stages['攻击'] = 1
            if 1 < old_a:
                c.u.defence['dropped_levels'] = c.u.defence.get('dropped_levels', 0) + (old_a - 1)
            c.extend_sustain('immune', 9)
            c.sustain('zhenyin', 9)
            c.field('雷暴', 9, True)

    def skill_3384(self, c):
        mg = c.l.get('_cast_foe_mg', 0)
        c.status('恐惧')
        c.delete(1 + mg // 2)
        c.heal(40 + 20 * mg)
        if c.u.defence.get('no_cleanse_dot'):
            for st in [k for k in c.u.ticks if k not in status_core.DOT]:
                c.u.ticks.pop(st, None)
            if '睡眠' not in c.u.ticks:
                c.u.deep_sleep = False
        else:
            if '睡眠' in c.u.ticks:
                c.u.deep_sleep = False
            c.u.ticks.clear()
        for k, v in list(c.u.stages.items()):
            if v < 0:
                c.u.change(k, mode='invert')
        c.l['_dianji_mg'] = mg

    def skill_3385(self, c):
        if c.i != c.j and c.g.selected[c.j] is not None:
            c.delete(3, [c.g.selected[c.j]])
        slots_3384 = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3384]
        if slots_3384:
            c.restore(1, slots=slots_3384)
        ch = c.v.change('防御', -1)
        if ch['new'] == ch['old'] and c.g.common_field() == '雷暴':
            old_a = c.u.stages.get('攻击', 0)
            c.u.stages['攻击'] = 1
            if 1 < old_a:
                c.u.defence['dropped_levels'] = c.u.defence.get('dropped_levels', 0) + (old_a - 1)
        if self._is_power_angel(c.g, c.i, c.a.active, c.p):
            self._add_mingguang(c.g, 1 - c.i, 1)
        c.l['_junwu_after'] = True

    def skill_3386(self, c):
        if not c.follow:
            extra = 2 if c.g.info(1 - c.i)[1].get('local', {}).get('mingguang', 0) > 0 else 1
            restart_follow(c.l, c.k, extra)
            if c.u.ticks or any(v < 0 for v in c.u.stages.values()):
                cleanse(c.u)
                self._add_mingguang(c.g, 1 - c.i, 1)
            c.l['_lieque_first_after'] = True
        else:
            own_sel = c.g.selected[c.i]
            if own_sel is not None and c.p.skills[own_sel].element == '电':
                c.l['_lieque_drain'] = True
            if c.k not in c.l.get('follow', ()):
                self._add_mingguang(c.g, 1 - c.i, 1)

    def skill_3387(self, c):
        c.sustain('xinghe_ctrl_immune', 4)
        c.field('雷暴', 6, True)
        self._add_mingguang(c.g, 1 - c.i, 1)
        mg = c.g.info(1 - c.i)[1].get('local', {}).get('mingguang', 0)
        c.heal(50 + 80 * mg)
        if mg > 0:
            c.l['yuhua'] = mg
            c.l['xinghe_convert_set'] = c.turn
        if mg >= 2:
            c.l['xinghe_neg_half_range'] = [c.turn + 1, c.turn + 4]
        if mg >= 3:
            c.restore(2, exclude=c.k)
            amt = min(150, 50 + c.u.maximum * 20 // 100)
            c.strike(amt)
            c.heal(amt)

    def on_cast_after(self, c):
        if c.key == 3384:
            mg = c.l.pop('_dianji_mg', 0)
            if c.output > 0:
                bench = c.d.bench()
                if bench and c.i != c.j:
                    target = max(bench, key=lambda idx: (c.d.members[idx].hp, -idx))
                    pct = 50 if c.g.common_field() == '雷暴' else 30
                    c.splash(min(200, c.output * pct // 100), targets=[target])
                if mg >= 1:
                    c.strike(c.output * 30 // 100)
            if mg >= 3:
                for idx, (v, s) in enumerate(zip(c.own, c.p.skills)):
                    if v < s.pp and s.sid not in (3383, 3387):
                        c.restore(2, slots=[idx])
                        break
        if c.key == 3385 and c.l.pop('_junwu_after', False):
            snap = c.l.get('turn_stages_snap')
            if snap and (snap[0] != dict(c.b.teams[0].front.stages) or snap[1] != dict(c.b.teams[1].front.stages)):
                if c.v.hp > 0:
                    c.strike(min(120, (c.v.maximum - c.v.hp) * 25 // 100))
        if c.key == 3386:
            if c.l.pop('_lieque_first_after', False) and c.g.common_field() == '雷暴' and c.output > 0:
                c.strike(min(150, c.output * 30 // 100))
            if c.l.pop('_lieque_drain', False) and c.output > 0:
                c.heal(min(150, c.output * 50 // 100))
        if c.p.awake and not c.follow and c.s.category != '变化' and c.i != c.j and c.output > 0 and c.u.hp > 0 and c.out.get('check', {}).get('hit'):
            foe_side = 1 - c.i
            foe_loc = c.g.info(foe_side)[1].get('local', {})
            if foe_loc.get('mingguang', 0) >= 3 and c.b.teams[foe_side].front.hp > 0:
                foe_loc.pop('mingguang', None)
                amt = min(150, (c.b.teams[foe_side].front.maximum - c.b.teams[foe_side].front.hp) * 25 // 100)
                if amt > 0:
                    c.strike(amt)
                    c.u.give_shield(amt, stack=True)

    def on_post_follow_clear(self, c):
        if not c.follow:
            yh = c.l.pop('_yuhua_to_convert', 0)
            if yh > 0:
                self._add_mingguang(c.g, 1 - c.i, yh)

    def on_cast_passive(self, c):
        if c.s.targets_enemy and c.i != c.j and c.out.get('check', {}).get('hit') and self._is_god(c.v):
            c.l['vs_god_immune'] = True

    def status_badges(self, game, side, slot, mem):
        out = []
        if self._is_power_angel(game, side, slot, game.spec[side][slot]):
            out.append('力天使')
        yh = mem.get('local', {}).get('yuhua', 0)
        if yh:
            out.append('瑜华 ' + str(yh))
        if mem.get('slain_god'):
            out.append('屠神')
        return out

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        mg = game.memory[foe_side][foe_slot].get('local', {}).get('mingguang', 0)
        return ['明光 ' + str(mg)] if mg else []
