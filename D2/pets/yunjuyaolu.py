"""云举瑶鹿插件（血脉：灵珏御光）。"""
from phases import restart_follow
from segments import segment
from pets.base import PetPlugin, cleanse


class YunjuyaoluPlugin(PetPlugin):
    name = '云举瑶鹿'
    default_skills = (2855, 2856, 2857, 2858)
    skill_pool = (2855, 2856, 2857, 2858, 2505)
    self_target_skills = frozenset({2855, 2505})
    independent_skills = {2855: ('效果',), 2858: ('效果',)}
    crest = (
        '#ffdf85',
        '#469e7a',
        'M24 4c-4 6-10 8-14 14l4 4c2-4 6-6 10-8 4 2 8 4 10 8l4-4c-4-6-10-8-14-14Zm0 16-8 10 8 14 8-14Z',
    )
    skill_tips = {
        '日月齐光': '净化回 50%，不低于 75% 自损固伤否则多回 100 血；6 回合免控免负召曙光，先手降敌回血 30%。miss 仍生效。',
        '远举云中': '连发 2 回合；首回合任意天气召疾风，自净免控 2 回合强置双攻防、回 30% 损血与上回合 PP、闪后手删同类 2 PP、打固伤（先手自损）；次回合追固伤。必中。',
        '华采若英': '非强制消敌正双攻，删全技 PP（敌连用同类 +1）；>=75% 血强置魔攻 <=1 对双方打固伤，<75% 血置 0 魔攻增伤 40% 回队友血；波及 20%；通灵限 3 次清场。必中。',
        '极横四海': '敌不免疫睡/冰/恐则删敌同类技 4 PP 回全技 1 PP 免控 3 回合，否则删上回合 3 PP 回其他 1 PP；>=75% 对双方造成固伤，魔攻为 0 时升至 1 级、高于 1 级时降至 1 级，<75% 按已损比增伤。miss 仍生效。',
        '风铃光羽': '净化回 40%，5 回合免控免负召疾风；主动威力被抵抗追等额固伤，受克制后 +1 速度。',
    }

    @staticmethod
    def _cap(pet):
        return min(650, pet.maximum)

    def _add_lingqi(self, pet, mem, delta):
        mem['lingqi'] = min(self._cap(pet), max(0, mem.get('lingqi', 0) + delta))

    def on_round_prepare(self, game, side, pet, mem):
        mem['local']['turn_hurt_cnt'] = 0

    def is_immune(self, game, side, pet, mem, status):
        return pet.awake and bool(mem.get('tongling'))

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if not defender.awake or n <= 0:
            return n, cap
        loc = mem['local']
        cnt = loc.get('turn_hurt_cnt', 0)
        red_pct = max(20, 70 - 20 * cnt) if mem.get('tongling') else min(50, 20 * cnt)
        reduced = n * red_pct // 100
        n = max(0, n - reduced)
        loc['turn_hurt_cnt'] = cnt + 1
        if reduced > 0:
            self._add_lingqi(game.battle.teams[side].front, mem, reduced)
        loc['_lingqi_shield_after'] = True
        p = game.battle.teams[side].front
        after_sh = max(0, n - p.shield)
        est_loss = after_sh if cap is None else min(after_sh, cap)
        if not mem.get('tongling') and est_loss >= p.hp:
            lq = mem.get('lingqi', 0)
            spend = min(lq, n)
            if spend > 0:
                mem['lingqi'] = lq - spend
                n = max(0, n - spend)
            mem['tongling'] = True
            loc['_tongling_just_triggered'] = True
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem['local']
        p = game.battle.teams[side].front
        if defender.awake and loc.pop('_lingqi_shield_after', False) and p.hp > 0:
            sh = mem.get('lingqi', 0) // 100
            if sh > 0:
                p.give_shield(sh, stack=False)
        if defender.awake and loc.pop('_tongling_just_triggered', False) and p.hp > 0:
            target = p.maximum * 70 // 100
            if p.hp < target:
                game.heal(side, target - p.hp)
            else:
                game.heal(side, 50)
        if loc.get('fengling', -1) >= game.turn and getattr(game, '_segment_effective', False) and result.get('power_output', 0) > 0 and p.hp > 0:
            p.change('速度', 1)

    def on_attack_scale(self, cast):
        if cast.out.get('_huacai_low'):
            cast.scale = cast.scale * 140 // 100
        pct = cast.out.get('_jiheng_low_pct', 0)
        if pct > 0:
            cast.scale = cast.scale * (100 + pct) // 100

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.l.get('riyue', -1) >= cast.turn and cast.first:
            cast.b.teams[1 - cast.i].front.modify(f'{cast.i}/{cast.a.active}/2855', '减疗', '全部', 30, 1)
        if not cast.follow and cast.p.awake:
            if cast.m.get('lingqi', 0) < 300:
                self._add_lingqi(cast.u, cast.m, 30)
            if cast.s.category != '变化':
                lq = cast.m.get('lingqi', 0)
                if lq > 0:
                    cast.power += min(150, lq * 25 // 100)

    def _high_low_branch(self, c, low_mode):
        thresh = c.u.maximum * 75 // 100
        if c.u.hp * 100 >= c.u.maximum * 75:
            magic = c.u.stages.get('魔攻', 0)
            if magic > 1:
                c.u.change('魔攻', 1 - magic, force=True, bypass_lock=True)
            amt = min(120, 50 + (c.u.hp - thresh) * 45 // 100)
            if c.i != c.j and c.v.hp > 0:
                c.strike(amt)
            if c.u.hp > 1:
                res = segment(c.g, c.i, min(c.u.hp - 1, amt), source=c.i, skill_element=c.s.element, enemy_skill=False)
                if res.get('output'):
                    c.g.recover(False, c.i)
            # 极横四海“保留一级”在零级也生效。负级与华采若英不外推。
            if low_mode == 'jiheng' and magic == 0 and c.u.hp > 0:
                c.u.change('魔攻', 1)
        else:
            if c.u.stages.get('魔攻', 0) != 0:
                c.u.change('魔攻', mode='reset', force=True, bypass_lock=True)
            if low_mode == 'huacai':
                c.out['_huacai_low'] = True
                heal_amt = 50 + (thresh - c.u.hp) * 15 // 100
                for idx in c.a.bench():
                    c.a.members[idx].heal(heal_amt)
            else:
                c.out['_jiheng_low_pct'] = (c.u.maximum - c.u.hp) * 70 // c.u.maximum

    def skill_2855(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        thresh = c.u.maximum * 75 // 100
        if c.u.hp * 100 >= c.u.maximum * 75 and c.u.hp > 1:
            amt = min(c.u.hp - 1, 10 + (c.u.maximum - c.u.hp) * 20 // 100)
            if amt > 0:
                res = segment(c.g, c.i, amt, source=c.i, skill_element='光', enemy_skill=False)
                if res.get('output'):
                    c.g.recover(False, c.i)
        else:
            c.heal(100)
        c.extend_sustain('immune', 6)
        c.sustain('negative', 6)
        c.u.immune_down = True
        c.field('曙光', 6, True)
        c.sustain('riyue', 6)
        if c.first:
            c.b.teams[1 - c.i].front.modify(f'{c.i}/{c.a.active}/2855', '减疗', '全部', 30, 1)

    def skill_2856(self, c):
        if not c.follow:
            restart_follow(c.l, c.k, 1)
            if c.g.fields.weather.active:
                c.field('疾风', 5, True)
            cleanse(c.u)
            c.extend_sustain('immune', 2)
            for k in list(c.u.stages):
                c.u.change(k, mode='reset', force=True)
            c.heal((c.u.maximum - c.u.hp) * 30 // 100)
            prev_slot = c.l.get('previous_cast')
            if prev_slot is not None and c.p.skills[prev_slot].sid not in (2856, 2858):
                c.restore(1, slots=[prev_slot])
            c.l['later'] = max(c.turn, c.l.get('later', 0))
            prev_is_pw = prev_slot is not None and c.p.skills[prev_slot].category != '变化'
            if c.i != c.j:
                del_slots = [idx for idx, s in enumerate(c.q.skills) if (s.category != '变化') == prev_is_pw]
                if del_slots:
                    c.delete(2, del_slots)
            foe_front = c.b.teams[1 - c.i].front
            raw_amt = 80 + (foe_front.maximum - foe_front.hp) * 10 // 100
            if c.i != c.j and c.v.hp > 0:
                c.strike(min(120, raw_amt))
            if c.first and c.u.hp > 1:
                res = segment(c.g, c.i, min(c.u.hp - 1, raw_amt), source=c.i, skill_element='翼', enemy_skill=False)
                if res.get('output'):
                    c.g.recover(False, c.i)
        else:
            if c.i != c.j and c.v.hp > 0:
                c.strike(min(120, (c.v.maximum - c.v.hp) * 20 // 100))

    def skill_2857(self, c):
        if c.i != c.j:
            for k in ('攻击', '魔攻'):
                if c.v.stages.get(k, 0) > 0:
                    c.v.change(k, mode='reset', force=False)
            foe_sel = c.g.selected[c.j]
            foe_prev = c.r.get('previous_cast')
            same_type = foe_sel is not None and foe_prev is not None and (c.q.skills[foe_sel].category == '变化') == (c.q.skills[foe_prev].category == '变化')
            c.delete(1 + int(same_type))
        # 2857 游戏内描述限定环境，天气不消耗三次清场额度。
        if c.m.get('tongling') and c.m.get('huacai_clear_cnt', 0) < 3 and c.g.fields.environment.active:
            from extensions214 import clear_board
            if clear_board(c.g, '非双指定或双锁'):
                c.m['huacai_clear_cnt'] = c.m.get('huacai_clear_cnt', 0) + 1
        self._high_low_branch(c, 'huacai')
        c.l['_huacai_after'] = True

    def skill_2858(self, c):
        opp = 1 - c.i
        can_ctrl = any(not c.g.immune(opp, st) for st in ('睡眠', '冰冻', '恐惧'))
        if can_ctrl:
            if c.i != c.j:
                foe_sel = c.g.selected[c.j]
                if foe_sel is not None:
                    is_var = c.q.skills[foe_sel].category == '变化'
                    del_slots = [idx for idx, s in enumerate(c.q.skills) if (s.category == '变化') == is_var]
                    if del_slots:
                        c.delete(4, del_slots)
            c.restore(1)
            c.extend_sustain('immune', 3)
        else:
            if c.i != c.j:
                foe_prev = c.r.get('previous_cast')
                if foe_prev is not None:
                    c.delete(3, [foe_prev])
            c.restore(1, exclude=c.k)
        self._high_low_branch(c, 'jiheng')

    def skill_2505(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 40 // 100)
        c.extend_sustain('immune', 5)
        c.sustain('negative', 5)
        c.u.immune_down = True
        c.field('疾风', 5, True)
        c.sustain('fengling', 5)

    def on_cast_after(self, c):
        if not c.follow and c.s.category != '变化' and c.output > 0:
            if c.p.awake and c.u.hp > 0:
                lq = c.m.get('lingqi', 0)
                if lq > 0:
                    c.heal(min(180, c.output * lq // 1000))
            if c.i != c.j and c.l.get('fengling', -1) >= c.turn and str(c.out.get('relation', '')).startswith('1/') and c.v.hp > 0:
                c.strike(c.output)
        if c.key == 2857 and c.l.pop('_huacai_after', False) and c.output > 0 and c.i != c.j:
            c.splash(min(100, c.output * 20 // 100))

    def on_cast_passive(self, c):
        if not c.follow and c.u.hp > 0:
            if c.m.get('tongling') and c.key in (2855, 2856, 2857, 2858):
                c.m['tongling_transformed'] = True
            seen = c.l.setdefault('yaolu_seen_sids', [])
            if c.key not in seen:
                seen.append(c.key)
            need = 4 if c.m.get('tongling') else 3
            if len(seen) >= need:
                if any(v > 0 for v in c.own):
                    seen.clear()
                    slots_2858 = [idx for idx, s in enumerate(c.p.skills) if s.sid == 2858]
                    if slots_2858:
                        c.restore(1, slots=slots_2858)

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('lingqi'):
            out.append('灵气 ' + str(mem['lingqi']))
        if mem.get('tongling_transformed'):
            out.append('神鹿')
        elif mem.get('tongling'):
            out.append('通灵')
        return out
