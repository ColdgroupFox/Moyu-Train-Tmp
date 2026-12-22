"""塞勒姆插件（4 魔力值·冰系·双血脉：咏叹调 / 宣叙调）。"""
from fractions import Fraction
import rules215 as fx
from extensions214 import adjust_board
from phases import restart_follow
from pets.base import PetPlugin, cleanse, reset


class SalemPlugin(PetPlugin):
    name = '塞勒姆'
    default_talent = 118
    default_skills = (3810, 3811, 3813, 3814)
    # 录像开场配招确认，复用 common_skills 的效果。
    skill_pool = (3810, 3811, 3812, 3813, 3814, 614, 1581)
    supplemental_skills = frozenset({614, 1581})
    self_target_skills = frozenset({3810})
    innate_immunities = frozenset({'睡眠', '恐惧', '麻醉', '束缚', '诅咒'})
    crest = (
        '#8cecff',
        '#1d4b8f',
        'M24 4L29 16L42 16L31 24L35 37L24 29L13 37L17 24L6 16L19 16ZM24 14A8 8 0 1 0 24 30A8 8 0 1 0 24 14Z',
    )
    skill_tips = {
        '瑶阶惊鸿': '净化回血 60% 并免疫异常 6 回合，段减 80、非主动降威 50、受克制/造抵抗时下招威力召唤星云 4 回合。携带被动：威力伤 +35%、受威伤减免、3 歌不被抵抗、回血 +5%*旋律。',
        '璇花点韶': '必中。回血 30% 并造成固伤；0 歌解魅惑唱 1 歌回全技 2 PP，已有歌增固伤，唱过歌（含本次）+1 旋律；记录敌技能并按类型回血/固伤，5 回合免控且记录技先手减半、攻魅惑先手固伤 +25%/后手回 PP。',
        '流云天籁': '必中。有强化则重置并后段 35% 固伤回血；被抵抗下招追加 30% 固伤；回首格 1 PP，先手回空 PP 召冰雹（失败环境 -3），后手删敌最近 3 PP 并下招同场降魔防。',
        '萦空咏叹': '主动必中、额外回合非必中。删敌本回合 3 PP，星云闪后手；重置敌正面（有歌强制）；20% 魔防固伤；下招威力先手 +1；攻魅惑回瑶阶 1 PP 并额外 2 回合。',
        '宣叙凝华': '必中。冰冻并删全技 PP；回血 60+40*歌 与其他技 1 PP；先手打变化技 15*先手固伤；攻魅惑多删 1 PP、3 回合减疗 25%、血 >=50% 前段 15% 固伤。',
    }

    def _has_yaojie(self, pet):
        return any(s.sid == 3810 for s in pet.skills)

    def _add_melody(self, mem, n=1):
        mem['melody'] = min(6, mem.get('melody', 0) + n)

    def _sing_song(self, mem, n=1, *, converted=False, subject=None):
        before = mem.get('songs', 0)
        mem['songs'] = min(3, before + n)
        if converted and mem['songs'] > before and subject is not None:
            cur = subject.stages.get('速度', 0)
            if cur != 1:
                subject.change('速度', 1 - cur, force=True)

    def _is_charmed(self, mem, foe_slot):
        return foe_slot in mem.get('charmed_targets', [])

    def on_enter(self, game, side, old, turn):
        loc = game.info(side)[1]['local']
        loc['foe_stay_slot'] = game.battle.teams[1 - side].active
        loc['foe_stay_turns'] = 0

    def on_foe_enter(self, game, owner_side, foe_side, entering_slot, owner_pet, owner_mem):
        owner_mem['local'].update(foe_stay_slot=entering_slot, foe_stay_turns=0)

    def on_round_prepare(self, game, side, pet, mem):
        # 连续三个自然回合，第三回合主动技能已经能读取魅惑。
        foe = game.battle.teams[1 - side]
        if not pet.awake or not game.battle.teams[side].front.hp or not foe.front.hp:
            return
        loc = mem['local']
        if loc.get('foe_stay_slot') != foe.active:
            loc.update(foe_stay_slot=foe.active, foe_stay_turns=0)
        loc['foe_stay_turns'] = loc.get('foe_stay_turns', 0) + 1
        if loc['foe_stay_turns'] >= 3 and not self._is_charmed(mem, foe.active):
            mem.setdefault('charmed_targets', []).append(foe.active)

    def on_board_change(self, game, side, pet, mem, old_board, new_board, reason):
        # BloodRules.cs 794–901：自然到期与直接锁场都不算提前清除。
        if not pet.awake or reason == 'expire':
            return
        old_g = old_board.sides[side]
        new_g = new_board.sides[side]
        if pet.talent == '咏叹调':
            if reason == 'cast' and old_g.kind == '天气' and new_g.kind in ('天气', '环境') and new_g.name != old_g.name:
                self._add_melody(mem, 1)
            elif old_g.kind == '天气' and new_g.kind == '无':
                self._sing_song(mem, 1, converted=False)
        elif pet.talent == '宣叙调':
            if old_g.kind == '环境' and new_g.kind == '无':
                self._sing_song(mem, 1, converted=False)

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.category != '变化' and mem.get('local', {}).get('yingkong_next_prio'):
            return 1
        return 0

    def foe_priority_adjust(self, game, owner_side, foe_side, skill, prio):
        loc = game.info(owner_side)[1].get('local', {})
        if loc.get('xuanhua', -1) >= game.turn and skill.sid == loc.get('xuanhua_recorded_sid'):
            return (prio + 1) // 2
        return prio

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if owner_side == target_side and self._has_yaojie(pet):
            return 5 * mem.get('melody', 0), 0, False
        return 0, 0, False

    def on_heal_mods(self, game, owner_side, target_side, pet, mem):
        if (
            pet.awake
            and pet.talent == '咏叹调'
            and target_side == 1 - owner_side
            and self._is_charmed(mem, game.battle.teams[target_side].active)
        ):
            return 0, 85
        return 0, 100

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if main > 0 and self._has_yaojie(defender):
            p = game.battle.teams[side].front
            neg_cnt = sum(1 for v in p.stages.values() if v < 0)
            red = min(50, 20 + 10 * neg_cnt)
            main = main * (100 - red) // 100
        return main, fixed, cap

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if n > 0 and mem['local'].get('yaojie', -1) >= game.turn:
            n = max(1, n - 80)
        return n, cap

    def on_defend_power(self, cast, hit_power):
        if cast.follow and cast.r.get('yaojie', -1) >= cast.turn and hit_power > 10:
            return max(10, hit_power - 50)
        return hit_power

    def on_fixed_scale(self, game, source, target, pet, mem, amount):
        if (
            mem['local'].get('xuanhua', -1) >= game.turn
            and game.first == source
            and source != target
            and self._is_charmed(mem, game.battle.teams[target].active)
        ):
            return amount * 125 // 100
        return amount

    def on_attack_params(self, cast):
        params = {}
        if (
            cast.p.awake
            and cast.p.talent == '咏叹调'
            and cast.g.common_field() == '星云'
        ):
            params['allow_god_effective'] = True
        if self._has_yaojie(cast.p) and cast.m.get('songs', 0) >= 3:
            params['cancel_resist'] = True
        return params

    def on_defend_params(self, cast):
        if cast.q.awake and cast.q.talent == '宣叙调' and cast.i != cast.j and self._is_charmed(cast.n, cast.a.active):
            return {'deny_effective': True}
        return {}

    def on_attack_scale(self, cast):
        if self._has_yaojie(cast.p):
            cast.scale = cast.scale * 135 // 100
        if cast.p.awake and cast.p.talent == '咏叹调' and cast.out.get('effective'):
            cast.scale = cast.scale * 75 // 100
        if cast.p.awake and cast.p.talent == '宣叙调' and cast.g.fields.environment.active:
            cast.scale = cast.scale * 125 // 100

    def on_defend_scale(self, cast):
        if (
            cast.q.awake
            and cast.q.talent == '咏叹调'
            and cast.out.get('effective')
            and not (cast.p.awake and cast.p.talent == '咏叹调' and cast.plugin is self)
        ):
            cast.scale = cast.scale * 75 // 100

    def on_check_certain(self, cast, certain):
        if cast.key == 3813 and not cast.follow:
            return True
        return certain

    def _convert_ready(self, cast):
        need = 3 if cast.p.talent == '咏叹调' else 5
        if cast.m.get('songs', 0) < 3 and cast.m.get('melody', 0) >= need:
            cast.m['melody'] -= need
            self._sing_song(cast.m, converted=True, subject=cast.u)
            return True
        return False

    def on_cast_before_script(self, cast, hit):
        cast.l.pop('liuyun_reset_bonus', None)
        cast.l.pop('liuyun_md_down', None)
        cast.l.pop('liuyun_resist_armed', None)
        cast.l.pop('yaojie_nebula_armed', None)
        if cast.follow:
            return
        if cast.s.category != '变化':
            cast.l.pop('yingkong_next_prio', None)
            if cast.l.pop('liuyun_resist_next', False):
                cast.l['liuyun_resist_armed'] = True
            if cast.l.pop('yaojie_next_nebula', False) and hit:
                cast.l['yaojie_nebula_armed'] = True
        if cast.p.awake:
            # 出招前已满的旋律参与本招。出招期间新获得的旋律保留原有招后结算。
            # 璇花点韶先检查零歌解魅惑，再做常规转换。
            petals = hit and cast.s.sid == 3811
            cast.song_converted = False if petals else self._convert_ready(cast)
            if cast.p.talent == '咏叹调' and cast.s.category == '变化':
                cast.field('星云', 6, True)
            if cast.p.talent == '宣叙调' and not cast.g.fields.weather.active:
                # 空场变化额外段参与本招回复，普通段在脚本结束后、转歌前到账。
                if cast.s.category == '变化' and not cast.g.fields.environment.active:
                    self._add_melody(cast.m, 1)
                cast.salem_pending_melody = True
            if cast.power > 0:
                songs = cast.m.get('songs', 0)
                if songs > 0:
                    cast.power += cast.power * (1 + songs) // 2

    def skill_3810(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 60 // 100)
        c.extend_sustain('immune', 6)
        c.sustain('yaojie', 6)

    def skill_3811(self, c):
        c.heal(c.u.maximum * 30 // 100)
        dmg = 80
        songs = c.m.get('songs', 0)
        if songs == 0:
            if c.i != c.j and self._is_charmed(c.m, c.d.active):
                c.m['charmed_targets'].remove(c.d.active)
                c.l['foe_stay_turns'] = 0
                self._sing_song(c.m, 1, converted=False)
                c.restore(2)
        else:
            dmg += 40 * songs
        if c.m.get("songs", 0):
            self._add_melody(c.m, 1)
        c.extend_sustain('immune', 5)
        c.sustain('xuanhua', 5)
        c.strike(dmg)
        foe_sel = c.g.selected[c.j]
        if foe_sel is not None:
            foe_s = c.q.skills[foe_sel]
            c.l['xuanhua_recorded_sid'] = foe_s.sid
            if foe_s.category == '变化':
                c.heal(120)
            else:
                c.strike(min(200, foe_s.power * 12 // 10))

    def skill_3812(self, c):
        if any(v != 0 for v in c.u.stages.values()):
            for k in list(c.u.stages):
                c.u.change(k, mode='reset', force=True)
            c.l['liuyun_reset_bonus'] = True
        prev_field = c.l.pop('liuyun_pending_field', None)
        if prev_field is not None and c.g.common_field() == prev_field:
            c.l['liuyun_md_down'] = True
        c.restore(1, slots=[0])
        if c.first:
            empty = [idx for idx, v in enumerate(c.own) if v == 0]
            if empty:
                c.restore(1, slots=empty)
            # 两次召唤均在威力前，先结算上次保留的星云，再处理本招冰雹。
            # 咏叹调按每次实际替换计数，即使最终又回到原天气。
            self.on_before_power_hit(c)
            hail = c.field('冰雹', 4, True)
            if not hail:
                adjust_board(c.g, '环境', -3, c.i if c.routed else None)
        else:
            if c.last is not None:
                c.delete(3, [c.last])
            c.l['liuyun_pending_field'] = c.g.common_field()

    def skill_3813(self, c):
        if c.follow:
            c.power += 40
            return
        foe_sel = c.g.selected[c.j]
        if foe_sel is not None:
            c.delete(3, [foe_sel])
        if c.g.common_field() == '星云':
            c.l['later'] = max(c.turn, c.l.get('later', -1))
        reset(c.v, force=c.m.get('songs', 0) > 0)
        c.l['yingkong_next_prio'] = 1
        if c.i != c.j and self._is_charmed(c.m, c.d.active):
            yaojie_slots = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3810]
            if yaojie_slots:
                c.restore(1, slots=yaojie_slots)
            restart_follow(c.l, c.k, 2)

    def skill_3814(self, c):
        c.status('冰冻')
        # 先群删，再回其他槽；魅惑追加是独立的第二次删除。
        c.delete(1)
        songs = c.m.get('songs', 0)
        c.heal(60 + 40 * songs)
        c.restore(1, exclude=c.k)
        if c.first:
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None and c.q.skills[foe_sel].category == '变化':
                c.strike(min(200, 15 * c.q.skills[foe_sel].priority))
        if c.i != c.j and self._is_charmed(c.m, c.d.active):
            c.delete(1)
            c.v.modify(f'{c.i}/{c.a.active}/3814', '减疗', '全部', 25, 3)
            if c.v.hp * 2 >= c.v.maximum:
                c.strike(min(120, c.v.hp * 15 // 100))

    def on_strike_post(self, cast, result, power):
        if not power and getattr(cast, 'liuyun_measuring', False):
            cast.liuyun_fixed = result['output']

    def on_exit(self, game, side, exiting_slot, pet, mem):
        foe = game.battle.teams[1 - side]
        source = f'chunbai_{side}_{exiting_slot}'
        for lock in foe.stage_locks.values():
            if lock['source'] == source:
                lock['left'] = None
                lock['until_exit_slot'] = foe.active

    def on_cast_after(self, c):
        if c.key == 3813 and not c.follow and c.v.hp:
            c.strike(min(120, c.q.resist * 20 // 100))
        if c.l.pop('liuyun_reset_bonus', False) and c.output > 0:
            amt = min(150, c.output * 35 // 100)
            if c.v.hp:
                # 流云天籁的“等量”取本次追加固伤结算值，再独立走增减疗。
                # 不计后续抵抗追伤，首段直接击败时沿用原口径。
                c.liuyun_measuring = True
                c.liuyun_fixed = 0
                c.strike(amt)
                c.liuyun_measuring = False
                amt = c.liuyun_fixed
            if amt:
                c.heal(amt)
        if c.l.pop('liuyun_resist_armed', False) and c.output > 0 and c.v.hp:
            c.strike(min(120, c.output * 30 // 100))
        if c.l.pop('liuyun_md_down', False) and c.v.hp:
            c.v.change('魔防', -1, force=False)
        if c.out.get('base_power', 0) > 0 and Fraction(c.out.get('relation', '1')) < 1:
            if c.key == 3812:
                c.l['liuyun_resist_next'] = True
            if c.l.get('yaojie', -1) >= c.turn:
                c.l['yaojie_next_nebula'] = True
        if not c.follow and not c.first and c.s.targets_enemy and c.l.get('xuanhua', -1) >= c.turn and c.i != c.j and self._is_charmed(c.m, c.d.active):
            c.restore(1, slots=[c.k])

    def on_before_power_hit(self, cast):
        if cast.l.pop('yaojie_nebula_armed', False):
            cast.field('星云', 4, True)

    def on_cast_miss(self, cast):
        cast.l.pop('liuyun_resist_armed', None)
        cast.l.pop('yaojie_nebula_armed', None)
        if cast.follow:
            return

    def on_cast_passive(self, c):
        if c.u.hp > 0:
            if getattr(c, 'salem_pending_melody', False):
                # BloodRules flag11：威力技星云4、流云冰雹4不发非天气奖励。
                field = next((e for e in reversed(c.out['events'])
                              if e['event'] == '场地' and e.get('rounds')), {})
                if not (c.s.category != '变化' and field.get('rounds') == 4 and
                        (field.get('name') == '星云' or (c.key == 3812 and field.get('name') == '冰雹'))):
                    self._add_melody(c.m, 1)
            if not getattr(c, 'song_converted', False):
                self._convert_ready(c)
            songs = c.m.get('songs', 0)
            if songs > 0:
                c.g.heal(c.i, songs, source='真实回血')

    def on_cast_reaction(self, cast, hit):
        if hit and cast.i != cast.j and cast.r.get('yaojie', -1) >= cast.turn and cast.out.get('base_power', 0) > 0 and cast.out.get('effective'):
            cast.r['yaojie_next_nebula'] = True

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('melody'):
            out.append(f"旋律 {mem['melody']}")
        if mem.get('songs'):
            out.append(f"歌曲 {mem['songs']}")
        return out

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        if self._is_charmed(owner_mem, foe_slot):
            return ['魅惑']
        return []
