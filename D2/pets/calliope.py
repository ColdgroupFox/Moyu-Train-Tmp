"""卡利俄珀插件（血脉：清醒梦）。"""
from dataclasses import replace
import damage_core
import rules215 as fx
from extensions214 import adjust_board
from phases import restart_follow
from segments import segment
from pets.base import PetPlugin, cleanse, reset, try_induce


class CalliopePlugin(PetPlugin):
    name = '卡利俄珀'
    default_skills = (3349, 3353, 3350, 3351)
    skill_pool = (3349, 3353, 3350, 3351, 3352, 2667, 405, 1858)
    self_target_skills = frozenset({3349, 1858})
    non_inducible_skills = frozenset({3350})
    innate_immunities = frozenset({'睡眠', '冰冻'})
    crest = (
        '#ffb8de',
        '#783c94',
        'M24 4 30 16 44 18 33 28 36 42 24 35 12 42 15 28 4 18 18 16Z',
    )
    skill_tips = {
        '怀珠韫玉': '净化回 60% 血与威力技 2 PP，免控免负面召乐园；主动技后回 100 血（攻击命中追 50% 固伤），降非抵抗威伤 35%，降暴伤 25%。',
        '流景逐君': '回首格 1 PP，追加等额固伤（上限 200）。乐园/梦境按余期群删，否则必中、魔攻 +1，召乐园 5 回合，非首格各回 1 PP，下次本招先手 +1。',
        '致论精微': '重置敌正面并诱导，乐园下删本回合 2 PP；被诱导空 PP 则禁回 PP；下招威力后追受击总伤 60% 固伤并等量回血。有强化必中。',
        '刻笔鸣弦': '连发 3 回合；首回合必中迷惑（成功必暴）、自净并净后手异常（回靠前技 2 PP 并额外 1 回合增威）；每回合降敌回血 40，相邻同编号删全技 1 PP。',
        '南雁思归': '记录敌技并延长/召乐园或梦境；束缚成功强降 2 魔防并锁强 4 回合；净化回 10% 血 4 回合免控，敌用技附混乱、换下后虚弱敌 20%、敌再用记录技追无属性固伤。必中。',
    }

    def ignores_dream_order(self, game, side, pet, mem):
        return bool(pet.awake)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        foe_loc = game.info(1 - side)[1].get('local', {})
        foe_loc.pop('no_restore_slots', None)
        foe_loc.pop('zhilun_no_restore_slot', None)
        loc = mem.get('local', {})
        if loc.get('nanyan_active', -1) >= game.turn:
            target = loc.get('nanyan_target')
            if target is None or target == [1 - side, game.battle.teams[1 - side].active]:
                foe_loc['nanyan_confuse_until'] = 9999
        else:
            foe_loc.pop('nanyan_weak_owner', None)
            foe_loc.pop('nanyan_confuse_until', None)
            foe_loc.pop('nanyan_rec_sid', None)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'nanyan_active':
            foe_loc = game.info(1 - side)[1].get('local', {})
            foe_loc.pop('nanyan_weak_owner', None)
            foe_loc.pop('nanyan_confuse_until', None)
            foe_loc.pop('nanyan_rec_sid', None)
        if key == 'nanyan_lock_timer':
            target = mem['local'].pop('nanyan_lock_target', None)
            if target is not None:
                fs, fslot = target
                ft = game.battle.teams[fs]
                if ft.active == fslot:
                    fl = game.memory[fs][fslot].get('local', {})
                    if fl.pop('nanyan_locked', False) and not any(fl.get(k) for k in ('cynthia_locked', 'bore_locked', 'pijia_locked', 'bubian_locked')):
                        ft.front.locked = False

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid == 3353 and mem.get('local', {}).get('liujing_next_prio'):
            return 1
        return 0

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem.get('local', {})
        loc.pop('_zhilun_turn', None)
        loc.pop('_zhilun_last_seq', None)
        loc.pop('_zhilun_last_dmg', None)

    def on_segment_post(self, game, side, defender, mem, result):
        loss = result.get('hp_loss', 0)
        if loss <= 0:
            return
        ac = getattr(game, '_active_cast', None)
        foe = 1 - side
        if ac is None or ac.i != foe:
            return
        foe_sel = game.selected[foe]
        if foe_sel is None or game.info(foe)[0].skills[foe_sel].category == '变化':
            return
        seq = getattr(game, '_active_cast_seq', None)
        loc = mem['local']
        if loc.get('_zhilun_turn') != game.turn or loc.get('_zhilun_last_seq') != seq:
            loc['_zhilun_turn'] = game.turn
            loc['_zhilun_last_seq'] = seq
            loc['_zhilun_last_dmg'] = loss
        else:
            loc['_zhilun_last_dmg'] = loc.get('_zhilun_last_dmg', 0) + loss

    def on_cast_reaction(self, cast, hit):
        if cast.i == cast.j or not cast.follow:
            return
        foe_sel = cast.g.selected[cast.i]
        if foe_sel is None or cast.p.skills[foe_sel].category == '变化':
            return
        seq = getattr(cast.g, '_active_cast_seq', None)
        if cast.r.get('_zhilun_turn') == cast.turn and cast.r.get('_zhilun_last_seq') != seq:
            cast.r['_zhilun_last_seq'] = seq
            cast.r['_zhilun_last_dmg'] = 0

    def on_attack_params(self, cast):
        params = {}
        if cast.l.get('nanyan_ma_plus1', -1) >= cast.turn:
            cur_ma = cast.u.stages.get('魔攻', 0)
            if cur_ma < 6:
                params['atk_stage_override'] = cur_ma + 1
        return params

    def on_check_certain(self, cast, certain):
        if cast.p.awake and not cast.follow and cast.s.category != '变化' and cast.g.common_field() == '梦境':
            return True
        if cast.key == 3353 and cast.g.common_field() not in ('乐园', '梦境'):
            return True
        if cast.key == 3350 and any(cast.u.stages.values()):
            return True
        if cast.key == 3351 and not cast.follow:
            return True
        return certain

    def is_skill_immune(self, game, side, pet, mem, status):
        loc = mem.get('local', {})
        return loc.get('kebi_immune_turn') == game.turn and getattr(game, 'first', None) == side and getattr(game, '_status_source', None) == 1 - side

    def on_immune_block(self, game, side, pet, mem, status):
        loc = mem['local']
        if loc.get('kebi_immune_turn') == game.turn and getattr(game, 'first', None) == side and getattr(game, '_status_source', None) == 1 - side:
            # 仅在需要刻笔净化时触发。已被其他防控挡下的异常没有被净化。
            window = loc.pop('kebi_immune_turn')
            try:
                if game.immune(side, status):
                    return
            finally:
                loc['kebi_immune_turn'] = window
            cnt = loc.get('kebi_purify_count', 0) + 1
            loc['kebi_purify_count'] = cnt
            slot = loc.get('kebi_slot')
            if cnt <= 4:
                game.change_pp(side, 2, slots=[cnt - 1], own=True)
            if slot is not None and not loc.get('kebi_extra_added'):
                loc['kebi_extra_added'] = True
                loc.setdefault('follow', []).append(slot)
            loc['kebi_bonus'] = min(100, 50 * cnt)

    def on_defend_scale(self, cast):
        if cast.r.get('huaizhu', -1) >= cast.turn and not str(cast.out.get('relation', '')).startswith('1/'):
            cast.scale = cast.scale * 65 // 100

    def defend_crit_mult(self, cast):
        return 75 if cast.r.get('huaizhu', -1) >= cast.turn else 100

    def on_team_defend_scale(self, game, side, slot, mem, atk_pet, def_pet, skill):
        foe_loc = game.info(1 - side)[1].get('local', {})
        owner = foe_loc.get('nanyan_weak_owner')
        if owner is not None and owner[0] == side and owner[1] == slot and tuple(owner) != (side, game.battle.teams[side].active):
            return 80
        return 100

    def on_before_power_hit(self, cast):
        if cast.key == 3351 and cast.l.get('kebi_crit'):
            cast.out['force_crit'] = True

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.s.category != '变化':
            if cast.p.awake and cast.g.common_field() == '梦境':
                cast.power += 40
            if cast.key == 3353:
                cast.l.pop('liujing_next_prio', None)

    def skill_3349(self, c):
        if c.u.ticks or any(v < 0 for v in c.u.stages.values()):
            c.sustain('nanyan_ma_plus1', 4)
        cleanse(c.u)
        c.heal(c.u.maximum * 60 // 100)
        slots = [idx for idx, s in enumerate(c.p.skills) if s.category != '变化']
        if slots:
            c.restore(2, slots=slots)
        c.extend_sustain('immune', 6)
        c.field('乐园', 6)
        c.sustain('huaizhu', 6)

    def skill_3353(self, c):
        cf = c.g.common_field()
        c.restore(1, slots=[0])
        if cf in ('乐园', '梦境'):
            rounds = c.g.fields.environment.rounds
            del_pp = min(3, (rounds + 3) // 4)
            if del_pp > 0:
                c.delete(del_pp)
        else:
            c.u.change('魔攻', 1)
            c.l['_liujing_summon'] = True
        c.l['_liujing_after'] = True

    def skill_3350(self, c):
        if c.i != c.j:
            reset(c.v, False)
            old_nr = c.r.pop('zhilun_no_restore_slot', None)
            if old_nr is not None and old_nr in c.r.get('no_restore_slots', []):
                c.r['no_restore_slots'].remove(old_nr)
            foe_sel = c.g.selected[c.j]
            if c.g.common_field() == '乐园' and foe_sel is not None:
                c.delete(2, [foe_sel])
            try_induce(c, 1)
            if foe_sel is not None and c.enemy[foe_sel] == 0:
                    c.r.setdefault('no_restore_slots', [])
                    if foe_sel not in c.r['no_restore_slots']:
                        c.r['no_restore_slots'].append(foe_sel)
                    c.r['zhilun_no_restore_slot'] = foe_sel
        if not c.first and c.l.get('_zhilun_turn') == c.turn and c.l.get('_zhilun_last_dmg', 0) > 0:
            c.l['zhilun_next_60'] = min(180, c.l['_zhilun_last_dmg'] * 60 // 100)

    def skill_3351(self, c):
        if not c.follow:
            c.l['kebi_crit'] = False
            c.l['kebi_bonus'] = 0
            c.l['kebi_slot'] = c.k
            c.l['kebi_purify_triggered'] = False
            res = c.g.apply_status(c.j, '迷惑', source=c.i)
            c.log('迷惑', result=res)
            if res in ('已记录', '已刷新'):
                c.l['kebi_crit'] = True
            before_t = len(c.u.ticks)
            before_neg = sum(1 for v in c.u.stages.values() if v < 0)
            extra = 2
            purified = 0
            if before_t > 0 or before_neg > 0:
                cleanse(c.u)
                purified = max(0, before_t - len(c.u.ticks)) + max(0, before_neg - sum(1 for v in c.u.stages.values() if v < 0))
            c.l['kebi_purify_count'] = purified
            c.l['kebi_extra_added'] = purified > 0
            if purified > 0:
                for idx in range(min(4, purified)):
                    c.restore(2, slots=[idx])
                extra += 1
                c.l['kebi_bonus'] = min(100, 50 * purified)
            c.l['kebi_immune_turn'] = c.turn
            restart_follow(c.l, c.k, extra)
        else:
            c.power += c.l.get('kebi_bonus', 0)
        if c.i != c.j:
            if c.first:
                c.v.modify(f'{c.i}/{c.a.active}/3351', '定额减疗', '全部', 40, 1)
            foe_pet = c.g.info(1 - c.i)[0]
            if any(c.g.spec[c.i][idx].pid == foe_pet.pid for idx in c.near):
                c.delete(1)

    def skill_3352(self, c):
        foe_side = 1 - c.i
        foe_pet = c.g.info(foe_side)[0]
        foe_sel = c.g.selected[foe_side]
        if c.i != c.j and foe_sel is not None:
            c.r['nanyan_rec_sid'] = foe_pet.skills[foe_sel].sid
        cf = c.g.common_field()
        if cf in ('乐园', '梦境'):
            adjust_board(c.g, cf, 3)
        else:
            c.field('乐园', 5)
        if c.i != c.j:
            res = c.g.apply_status(c.j, '束缚', source=c.i)
            c.log('束缚', result=res)
            if res in ('已记录', '已刷新'):
                c.v.change('魔防', -2, force=True)
                c.v.locked = True
                c.r['nanyan_locked'] = True
                c.sustain('nanyan_lock_timer', 4)
                c.l['nanyan_lock_target'] = [c.j, c.d.active]
        if c.u.ticks or any(v < 0 for v in c.u.stages.values()):
            c.sustain('nanyan_ma_plus1', 4)
        cleanse(c.u)
        c.heal(c.u.maximum * 10 // 100)
        c.extend_sustain('immune', 4)
        c.sustain('nanyan_active', 4)
        if c.i != c.j:
            c.l['nanyan_target'] = [c.j, c.d.active]
            c.r['nanyan_confuse_until'] = c.l.get('nanyan_active', c.turn + 4)
            c.r['nanyan_weak_owner'] = [c.i, c.a.active]
            if c.g.common_field() not in ('乐园', '梦境'):
                from timing import pressure_cast
                peers = [c.g.info(x)[1]['local'] for x in (0, 1)]
                pressure_cast(c.l, c.k, [c.j, c.d.active], c.turn, 4, 3, '', False, peers=peers)
                c.l['pressure_tasks'][str(c.k)]['clear_on_caster_exit'] = True

    def on_cast_after(self, c):
        if c.key == 3353 and c.l.pop('_liujing_after', False):
            if c.i != c.j and c.output > 0 and c.v.hp > 0:
                c.strike(min(200, c.output))
            if c.l.pop('_liujing_summon', False) and c.u.hp > 0:
                c.field('乐园', 5)
                c.restore(1, exclude=0)
                c.l['liujing_next_prio'] = True
        if not c.follow and c.key not in (3349, 394) and c.u.hp > 0 and c.l.get('huaizhu', -1) >= c.turn:
            gain = c.heal(100)
            if gain > 0 and c.s.targets_enemy and c.i != c.j and c.out.get('check', {}).get('hit') and c.v.hp > 0:
                c.strike(gain * 50 // 100)
        if not c.follow and c.s.category != '变化' and c.l.get('zhilun_next_60', 0) > 0:
            amt = c.l.pop('zhilun_next_60', 0)
            if c.u.hp > 0:
                if c.i != c.j and c.v.hp > 0:
                    c.strike(amt)
                c.heal(amt)

    def on_cast_miss(self, cast):
        if not cast.follow and cast.key not in (3349, 394) and cast.l.get('huaizhu', -1) >= cast.turn and cast.u.hp > 0:
            cast.heal(100)
        if not cast.follow and cast.s.category != '变化':
            cast.l.pop('zhilun_next_60', None)

    def on_cast_passive(self, c):
        if c.s.category == '变化':
            env = c.g.fields.environment
            if env.active != '梦境' or env.rounds < 5:
                c.field('梦境', 5)

    def on_foe_active_cast(self, cast, hit, owner_side):
        rec_sid = cast.l.get('nanyan_rec_sid')
        if rec_sid is not None and cast.s.sid == rec_sid:
            owner_t = cast.b.teams[owner_side]
            _, owner_mem = cast.g.info(owner_side)
            if owner_t.front.hp > 0 and owner_mem.get('local', {}).get('nanyan_active', -1) >= cast.turn:
                owner_pet = cast.g.info(owner_side)[0]
                off = fx.ability(owner_t.front, owner_pet, '魔攻')
                dfn = fx.ability(cast.u, cast.p, '魔防')
                tmp_s = replace(cast.s, element='', magic=True, fixed_formula=False)
                roll = cast.g.rng.randint(80, 100)
                trace = damage_core.formula(tmp_s, owner_pet.level, 120, (off, dfn), 1, roll, False, 100)
                segment(cast.g, cast.i, trace['result'], source=owner_side, skill_element='', enemy_skill=True)
                cast.g.recover(True, cast.i)

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('local', {}).get('huaizhu', -1) >= game.turn:
            out.append('怀珠')
        if game.spec[side][slot].awake:
            out.append('清醒梦')
        return out

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        if game.memory[foe_side][foe_slot].get('local', {}).get('nanyan_rec_sid') is not None:
            return ['南雁记录']
        return []
