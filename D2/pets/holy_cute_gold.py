"""圣萌王者·金冕插件（无血脉）。"""
from math import ceil
import rules215 as fx
from affinity import calculate as calc_affinity
from audit import STATS
from phases import restart_follow
from replay import active_control
from pets.base import PetPlugin, cleanse, cleanse_status, positive


class HolyCuteGoldPlugin(PetPlugin):
    name = '圣萌王者·金冕'
    talent_override = ('无血脉', 0)
    default_skills = (3896, 3900, 3898, 3899)
    skill_pool = (3896, 3900, 3898, 3897, 3899)
    self_target_skills = frozenset({3896})
    innate_immunities = frozenset({'恐惧', '诅咒'})
    crest = (
        '#ffe07d',
        '#c26d15',
        'M10 34h28v4H10Zm2-4 4-16 8 8 8-8 4 16Z',
    )
    skill_tips = {
        '维C能量': '净化回 60%，6 回合免控召乐园降伤 30%~40%；受克制萌系威力技攻-15 威并强制-1 物攻；首回合物防>=魔防倒置负面+1 魔攻，否则复制敌正强+1 双防免负 1 回合。',
        '提神橙香': '净化免控 3 回合（净异常 3 回合限伤 150，净负面删敌 1~3 PP）；打已损固伤，<=200 血+1 命中闪避，<=100 血回至 50% 回全 2 PP；物防>=魔防正强+1，否则强倒置正强。必中。',
        '橙皮陷阱': '非强制消敌正强删本招 3 PP，回空 PP 维 C，强-1 魔攻打固伤（消强失败按双防倒置负面或复制正强）；下下回合对手仍在场+2 魔攻打 30% 固伤强消减疗 4 回合。miss 无效。',
        '橙能法杖': '无视负魔攻按负面增威；威力前召乐园 4 回合，双方有同类正强时强倒置并锁敌强化 1 回合（换下失效）、删最近技 PP。miss 无效。',
        '橙光爆发': '连发 2 回合；首回合恐惧强-2 速、回维 C PP（空则+1 并删敌 4 PP）；末回合按正强增威、后强消正强回其他 1（击败强-1 魔攻），不能行动回合发动额外倒置负面+1 魔攻。必中。',
    }

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if n > 0 and loc.get('vc_energy', -1) >= game.turn:
            front = game.battle.teams[side].front
            neg_cnt = sum(1 for v in front.stages.values() if v < 0)
            dr = min(40, 30 + 5 * neg_cnt)
            n = n * (100 - dr) // 100
        if n > 0 and loc.get('tishen_cap', -1) >= game.turn:
            cap = 150 if cap is None else min(cap, 150)
        return n, cap

    def on_defend_power(self, cast, hit_power):
        if cast.r.get('vc_energy', -1) >= cast.turn and cast.i != cast.j:
            if calc_affinity(cast.s.element, ('萌',)).multiplier > 1:
                if not cast.out.get('_vc_atk_dropped') and cast.v.hp > 0:
                    cast.out['_vc_atk_dropped'] = True
                    cast.v.change('攻击', -1, force=True)
                hit_power = max(1, hit_power - 15)
        return hit_power

    def on_cast_reaction(self, cast, hit):
        if cast.r.get('vc_energy', -1) >= cast.turn and cast.i != cast.j and cast.s.category != '变化':
            if calc_affinity(cast.s.element, ('萌',)).multiplier > 1:
                if not cast.out.get('_vc_atk_dropped') and cast.v.hp > 0:
                    cast.out['_vc_atk_dropped'] = True
                    cast.v.change('攻击', -1, force=True)

    def on_attack_params(self, cast):
        if cast.key == 3897:
            return {'atk_ignore_negative': True}
        return {}

    def on_exit(self, game, side, exiting_slot, pet, mem):
        foe_team = game.battle.teams[1 - side]
        for k in list(foe_team.stage_locks):
            if foe_team.stage_locks[k].get('source') == 'chengneng':
                foe_team.lock_stage(k, remove=True)

    def on_round_prepare(self, game, side, pet, mem):
        loc = mem.get('local', {})
        if loc.get('chengpi_explode_turn') == game.turn:
            loc.pop('chengpi_explode_turn', None)
            tgt = loc.pop('chengpi_target', None)
            if tgt is not None:
                fs, fslot = tgt
                ft = game.battle.teams[fs]
                if ft.active == fslot and ft.front.hp > 0:
                    front = game.battle.teams[side].front
                    if front.hp > 0:
                        front.change('魔攻', 2)
                    from segments import segment
                    dmg = min(300, ft.front.maximum * 30 // 100)
                    segment(game, fs, dmg, source=side, skill_element='萌', enemy_skill=True)
                    game.recover(True, fs)
                    if ft.front.hp > 0:
                        for k in list(positive(ft.front)):
                            ft.front.change(k, mode='reset', force=True, bypass_lock=True)
                        ft.front.modify(f'{side}/{game.battle.teams[side].active}/chengpi', '减疗', '全部', 30, 5)

    def on_cast_after(self, c):
        if c.key == 3899 and c.l.pop('_chengguang_end', False):
            if c.u.hp > 0:
                for k in list(positive(c.u)):
                    c.u.change(k, mode='reset', force=True, bypass_lock=True)
                c.restore(1, exclude=c.k)
                if c.i != c.j and c.v.hp <= 0:
                    c.u.change('魔攻', -1, force=True)

    def skill_3896(self, c):
        if not c.follow:
            if fx.stat(c.u, c.p, '防御') >= fx.stat(c.u, c.p, '魔防'):
                for k, v in list(c.u.stages.items()):
                    if v < 0:
                        c.u.change(k, mode='invert', force=True)
                c.u.change('魔攻', 1)
            else:
                foe_front = c.b.teams[1 - c.i].front
                for k, v in positive(foe_front).items():
                    c.u.change(k, 1)
                c.u.change('防御', 1)
                c.u.change('魔防', 1)
                c.extend_sustain('negative', 1)
                c.u.immune_down = True
        cleanse(c.u)
        c.heal(c.u.maximum * 60 // 100)
        c.extend_sustain('immune', 6)
        c.field('乐园', 6)
        c.sustain('vc_energy', 6)

    def skill_3900(self, c):
        cleared_st = cleanse_status(c.u)
        neg_before = sum(1 for v in c.u.stages.values() if v < 0)
        c.u.cleanse_down(force=True)
        neg_after = sum(1 for v in c.u.stages.values() if v < 0)
        neg_cnt = max(0, neg_before - neg_after)
        c.extend_sustain('immune', 3)
        if cleared_st > 0:
            c.sustain('tishen_cap', 3)
        if c.i != c.j and neg_cnt > 0:
            c.delete(min(3, 1 + ceil(0.5 * neg_cnt)))
        dmg = min(350, 50 + (c.u.maximum - c.u.hp) * 50 // 100)
        if c.i != c.j and c.v.hp > 0:
            c.strike(dmg)
        if c.u.hp <= 200:
            c.u.change('命中', 1)
            c.u.change('闪避', 1)
        if c.u.hp <= 100:
            target_hp = c.u.maximum * 50 // 100
            if c.u.hp < target_hp:
                c.heal(target_hp - c.u.hp)
            c.restore(2)
        if c.p.defense >= c.p.resist:
            for k in list(positive(c.u)):
                c.u.change(k, 1)
        else:
            for k in list(positive(c.u)):
                c.u.change(k, mode='invert', force=True, bypass_lock=True)

    def skill_3898(self, c):
        had_pos = False
        dropped = 0
        if c.i != c.j:
            had_pos = bool(positive(c.v))
            for k in list(positive(c.v)):
                row = c.v.change(k, mode='reset', force=False)
                dropped += abs(row['old'] - row['new'])
            if c.g.selected[c.j] is not None:
                c.delete(3, [c.g.selected[c.j]])
        for idx, s in enumerate(c.p.skills):
            if s.sid == 3896 and c.own[idx] == 0:
                c.restore(1, slots=[idx])
        c.u.change('魔攻', -1, force=True)
        neg_ma = max(0, -c.u.stages.get('魔攻', 0))
        base_ma = c.p.magic
        if c.i != c.j and c.v.hp > 0:
            c.strike(min(200, base_ma * 15 // 100 + 40 * neg_ma))
        if c.i != c.j and had_pos and dropped == 0:
            if fx.stat(c.u, c.p, '防御') >= fx.stat(c.u, c.p, '魔防'):
                for k, v in list(c.u.stages.items()):
                    if v < 0:
                        c.u.change(k, mode='invert', force=True)
            else:
                for k in positive(c.v):
                    c.u.change(k, 1)
        if c.i != c.j and c.v.hp > 0:
            c.l['chengpi_target'] = [c.j, c.d.active]
            c.l['chengpi_explode_turn'] = c.turn + 2

    def skill_3897(self, c):
        neg_sum = sum(-v for v in c.u.stages.values() if v < 0)
        c.power += min(240, 40 * neg_sum)
        c.field('乐园', 4)
        if c.i != c.j:
            same_keys = [k for k in positive(c.u) if c.v.stages.get(k, 0) > 0]
            if same_keys:
                for k in same_keys:
                    c.u.change(k, mode='invert', force=True, bypass_lock=True)
                    c.v.change(k, mode='invert', force=True, bypass_lock=True)
                for k in STATS:
                    c.d.lock_stage(k, duration=1, source='chengneng')
                if c.last is not None:
                    c.delete(min(5, 1 + 2 * len(same_keys)), [c.last])

    def skill_3899(self, c):
        if not c.follow:
            restart_follow(c.l, c.k, 1)
            if c.i != c.j:
                c.status('恐惧')
            c.u.change('速度', -2, force=True)
            for idx, s in enumerate(c.p.skills):
                if s.sid == 3896:
                    was_empty = c.own[idx] == 0
                    c.restore(2 if was_empty else 1, slots=[idx])
                    if was_empty and c.i != c.j and c.g.selected[c.j] is not None:
                        c.delete(4, [c.g.selected[c.j]])
        else:
            if active_control(c.u) or c.b.confined[c.i] or c.l.get('selected') is None:
                for k, v in list(c.u.stages.items()):
                    if v < 0:
                        c.u.change(k, mode='invert', force=True, bypass_lock=True)
                c.u.change('魔攻', 1)
            pos_sum = sum(positive(c.u).values())
            c.power += min(210, 35 * pos_sum)
            c.l['_chengguang_end'] = True

    def status_badges(self, game, side, slot, mem):
        out = []
        loc = mem.get('local', {})
        if loc.get('vc_energy', -1) >= game.turn:
            out.append('维C能量')
        if loc.get('tishen_cap', -1) >= game.turn:
            out.append('提神限伤')
        if loc.get('chengpi_target'):
            out.append('橙皮陷阱')
        return out
