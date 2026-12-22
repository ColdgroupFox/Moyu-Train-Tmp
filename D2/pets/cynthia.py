"""弥迹辛西娅插件（4 魔力值·神草系·双血脉：生息 / 采撷）。"""
from effects import Board, Ground
from extensions214 import notify_board_change
from rules28 import project
from timing import replace_third
from pets.base import PetPlugin, cleanse


class CynthiaPlugin(PetPlugin):
    converted_crit_flag = True
    converted_real_stats = True
    miasma_self_boost = True
    name = '弥迹辛西娅'
    default_talent = 99
    default_skills = (3489, 3490, 3492, 3493)
    skill_pool = (3489, 3490, 3491, 3492, 3493)
    self_target_skills = frozenset({3489})
    repeat_skills = {3491: 2}
    innate_immunities = frozenset({'睡眠', '恐惧'})
    crest = (
        '#7ef5ad',
        '#146b3e',
        'M24 3C28 12 36 14 43 20C35 23 32 30 34 40C27 34 21 34 14 40C16 30 13 23 5 20C12 14 20 12 24 3ZM24 15A7 7 0 1 0 24 29A7 7 0 1 0 24 15Z',
    )
    skill_tips = {
        '瑰姿沐兰': '净化回血 50%，免疫异常并召唤芬芳 6 回合；回合内双防视提升 20%，非神草固伤减 60~100；低血主动威力前召芬芳 5 回合并回星临苏物 1 PP。',
        '星临苏物': '必中，视为攻击性技能。采撷敌阵亡队友已滋养花蕾并重置其强化加魔攻删敌 2 PP；未滋养补滋养 1 次，已采撷打固伤回含英游仙 PP；回血并 5 回合免控、每回合回队友血、含英先手 +1、非芬芳魔攻置 1/2 级。',
        '翠芽扶疏': '必中，连续 3 回合。每回合按自身正面魔攻降威；首回合先手闪后手、后手召芬芳 3 回合；后续回合基础先手低 1 点必先（高于梦境）；末回合召芬芳 6 回合、魔攻置 1 级，滋养或清天气/锁定无场地。',
        '含英游仙': '寄生对手，持有采撷花蕾必中并增威。删本回合主动技 3 PP，净化成功再加 1。已采撷时固伤与回复均为 80 加已损精力 10%，上限 120，并回空 PP 瑰姿 2 PP。敌血 ≥70% 回皓彩 PP、≥50% 下招无视正面魔防（miss 仍生效）。',
        '皓彩泽芳': '必中。沉睡（免疫则恐惧）；删全技 1 PP（无环境或环境 >=5 回合删 2 PP）并回其他技 1 PP；未采撷已滋养增威；敌血 <50% 威力后追加 20% 已损固伤（上限 150）。',
    }

    def _is_offensive(self, cast):
        return cast.s.category != '变化' or cast.key == 3490

    def _bud(self, mem, slot):
        return mem.get('foe_buds', {}).get(str(slot))

    def _unplucked_count(self, mem, team):
        return sum(1 for k, mate in enumerate(team.members) if mate.hp
                   and (bud := self._bud(mem, k)) and bud['nourished'] and not bud['plucked'])

    def _cleanup_foe_switched(self, game, side, mem):
        loc = mem.get('local', {})
        foe_active = game.battle.teams[1 - side].active
        if loc.get('reduce_heal_target') is not None and loc['reduce_heal_target'] != foe_active:
            loc.pop('reduce_heal_target', None)
        cp = loc.get('caixie_pressure')
        if cp and cp.get('target') != [1 - side, foe_active]:
            loc.pop('caixie_pressure', None)

    def on_enter(self, game, side, old, turn):
        pet, mem = game.info(side)
        if pet.awake and not mem.get('buds_inited'):
            mem['buds_inited'] = True
            mem['foe_buds'] = {
                str(k): {'nourished': 0, 'plucked': False}
                for k in range(len(game.spec[1 - side]))
            }
            mem['plucked_count'] = 0

    def on_round_prepare(self, game, side, pet, mem):
        mem['local']['hit_count_turn'] = 0
        self._cleanup_foe_switched(game, side, mem)

    def on_round_end_team(self, game, side, old):
        team = game.battle.teams[side]
        if not team.front.hp:
            return
        pet, mem = game.info(side)
        if pet.name != self.name:
            return
        self._cleanup_foe_switched(game, side, mem)
        loc = mem.get('local', {})
        if loc.get('xinglin', -1) >= game.turn:
            amt = min(100, 60 + 10 * mem.get('plucked_count', 0))
            for k in team.bench():
                team.members[k].heal(amt)

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid == 3492 and mem.get('local', {}).get('xinglin', -1) >= game.turn:
            return 1
        return 0

    def order_force(self, game, side, own_base_prio, foe_base_prio, own_skill, foe_skill):
        pet, mem = game.info(side)
        cuiya_idx = next((idx for idx, s in enumerate(pet.skills) if s.sid == 3491), None)
        if (
            cuiya_idx is not None
            and cuiya_idx in mem.get('local', {}).get('follow', ())
            and own_base_prio is not None
            and foe_base_prio is not None
            and foe_base_prio - own_base_prio == 1
        ):
            return 2
        return 0

    def on_exit(self, game, side, exiting_slot, pet, mem):
        team = game.battle.teams[1 - side]
        loc = game.info(1 - side)[1]['local']
        if loc.pop('cynthia_locked', False) and not any(
            loc.get(k) for k in ('bore_locked', 'nanyan_locked', 'pijia_locked', 'bubian_locked')
        ):
            team.front.locked = False
        # 三档双损仍可被同档新效果顶替，随受术者退场清除。
        cp = mem['local'].get('caixie_pressure')
        if cp and cp.get('active') and cp['target'] == [1 - side, team.active]:
            loc.setdefault('pressure', []).append((3, ''))

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        loc = owner_mem.get('local', {})
        if loc.get('reduce_heal_target') == exiting_slot:
            loc.pop('reduce_heal_target', None)
        cp = loc.get('caixie_pressure')
        if cp and cp.get('target') == [foe_side, exiting_slot]:
            loc.pop('caixie_pressure', None)

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if not pet.awake:
            return 0, 0, False
        if target_side == owner_side:
            return 5 * mem.get('plucked_count', 0), 0, False
        return 0, 0, False

    def on_team_heal_rate(self, game, owner_side, owner_slot, target_side, pet, mem):
        if target_side == owner_side:
            return 0, 0, False
        bud = self._bud(mem, game.battle.teams[target_side].active)
        if bud and not bud['plucked'] and bud['nourished'] > 0:
            return 5 * bud['nourished'], 0, False
        return 0, 0, False

    def on_heal_mods(self, game, owner_side, target_side, pet, mem):
        if (
            pet.awake
            and target_side == 1 - owner_side
            and mem.get('local', {}).get('reduce_heal_target') == game.battle.teams[target_side].active
        ):
            return -50, 100
        return 0, 100

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem['local']
        el = getattr(game, '_segment_element', '')
        enemy = getattr(game, '_segment_enemy', False)
        if fixed > 0 and loc.get('guizi', -1) >= game.turn and el != '神草' and (bool(el) or enemy):
            red = min(100, 60 + 10 * loc.get('hit_count_turn', 0))
            fixed = max(0, fixed - red)
        if defender.awake and main > 0 and game.common_field() != '芬芳':
            p = game.battle.teams[side].front
            limit = p.maximum * (30 + 5 * mem.get('plucked_count', 0)) // 100
            if fixed == 0:
                cap = limit if cap is None else min(cap, limit)
            else:
                main = min(main, limit)
        return main, fixed, cap

    def on_segment_post(self, game, side, defender, mem, result):
        if result.get('output', 0) > 0:
            mem['local']['hit_count_turn'] = mem['local'].get('hit_count_turn', 0) + 1

    def on_defend_params(self, cast):
        if cast.r.get('guizi', -1) >= cast.turn:
            return {'def_pct': 120}
        return {}

    def on_attack_params(self, cast):
        params = {}
        if cast.l.get('hanying_ignore_armed') and cast.s.magic:
            params['ignore_positive'] = True
        if (
            cast.p.awake
            and cast.p.talent == '生息'
            and cast.s.magic
            and cast.m.get('plucked_count', 0) > 0
            and cast.g.common_field() == '芬芳'
        ):
            params['atk_stage_override'] = min(6, cast.u.combat_stage('魔攻') + 1)
        return params

    def is_power_to_fixed(self, cast):
        if cast.plugin is self and cast.p.awake and cast.p.talent == '采撷' and cast.m.get('plucked_count', 0) > 0:
            return True
        if cast.foe_plugin is self and cast.q.awake and cast.q.talent == '采撷' and cast.n.get('plucked_count', 0) > 0:
            return True
        return False

    def on_check_certain(self, cast, certain):
        if cast.key == 3492 and cast.m.get('plucked_count', 0) > 0:
            return True
        return certain

    def on_cast_before_script(self, cast, hit):
        bud = self._bud(cast.m, cast.d.active)
        cast.l['foe_was_plucked'] = bool(cast.i != cast.j and bud and bud['plucked'])
        if not cast.follow and cast.s.category != '变化':
            if cast.l.get('guizi', -1) >= cast.turn:
                pct = min(70, 60 + 5 * cast.m.get('plucked_count', 0))
                if cast.u.hp * 100 <= cast.u.maximum * pct:
                    cast.field('芬芳', 5)
                    xinglin_slots = [idx for idx, s in enumerate(cast.p.skills) if s.sid == 3490]
                    if xinglin_slots:
                        cast.restore(1, slots=xinglin_slots)
            if cast.p.awake and cast.p.talent == '生息' and cast.power > 0 and cast.l.get('foe_was_plucked'):
                pos_items = sum(1 for v in cast.v.stages.values() if v > 0)
                cast.power += min(60, 10 + 15 * pos_items)

    def on_before_power_hit(self, cast):
        if cast.l.get('xinglin', -1) >= cast.turn and cast.g.common_field() != '芬芳':
            target_lv = 2 if cast.m.get('plucked_count', 0) >= 4 else 1
            cur = cast.u.stages.get('魔攻', 0)
            if cur < target_lv:
                cast.u.change('魔攻', target_lv - cur)
        if cast.l.pop('hanying_ignore_def', False):
            cast.l['hanying_ignore_armed'] = True

    def skill_3489(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 6)
        c.field('芬芳', 6)
        c.sustain('guizi', 6)

    def skill_3490(self, c):
        if c.i != c.j:
            # 未觉醒也能由星临本身建立前排滋养标记，不触发血脉的全队滋养。
            c.m.setdefault('foe_buds', {}).setdefault(str(c.d.active), {'nourished': 0, 'plucked': False})
            dead_plucked = []
            for k, mate in enumerate(c.d.members):
                if not mate.hp:
                    bud = self._bud(c.m, k)
                    if bud and not bud['plucked'] and bud['nourished'] >= 1:
                        dead_plucked.append((k, mate, bud))
            if dead_plucked:
                reset_items = 0
                for _, mate, bud in dead_plucked:
                    bud['plucked'] = True
                    c.m['plucked_count'] = c.m.get('plucked_count', 0) + 1
                    reset_items += sum(1 for v in mate.stages.values() if v != 0)
                    mate.stages.clear()
                c.u.change('魔攻', max(1, (reset_items + 1) // 2))
                c.delete(2)
        if c.i != c.j:
            bud = self._bud(c.m, c.d.active)
            if bud and not bud['plucked'] and bud['nourished'] == 0:
                bud['nourished'] = 1
            elif bud and bud['plucked']:
                c.strike(min(150, 50 + 25 * c.m.get('plucked_count', 0)))
                hanying_slots = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3492]
                if hanying_slots:
                    c.restore(1, slots=hanying_slots)
        c.heal(min(c.u.maximum * 35 // 100, 150 + 25 * self._unplucked_count(c.m, c.b.teams[1-c.i])))
        c.extend_sustain('immune', 5)
        c.sustain('xinglin', 5)

    def skill_3491(self, c):
        c.power = max(1, c.power - min(20, 10 * max(0, c.u.stages.get('魔攻', 0))))
        if not c.follow:
            if c.first:
                c.l['later'] = max(c.turn, c.l.get('later', -1))
            else:
                c.field('芬芳', 3)
            return
        if c.k not in c.l.get('follow', ()):
            c.field('芬芳', 6)
            cur = c.u.stages.get('魔攻', 0)
            if cur < 1:
                c.u.change('魔攻', 1 - cur)
            if c.i != c.j:
                bud = self._bud(c.m, c.d.active)
                if bud and not bud['plucked']:
                    bud['nourished'] = min(3, bud['nourished'] + 1)
                elif bud and bud['plucked']:
                    old_board = c.g.board
                    new_sides = tuple(
                        Ground() if g.kind in ('天气', '锁定') else g
                        for g in old_board.sides
                    )
                    if new_sides != old_board.sides:
                        c.g.board = Board(new_sides)
                        for side_idx in (0, 1):
                            if old_board.sides[side_idx].kind in ('天气', '锁定'):
                                c.g.expired = c.g.expired.clear('无条件', side_idx)
                        c.g.fields = project(c.g.board)
                        notify_board_change(c.g, old_board, 'clear')

    def skill_3492(self, c):
        c.status('寄生')
        plucked = c.m.get('plucked_count', 0)
        if plucked > 0:
            c.power += 15 * plucked
        before = len(c.u.ticks) + sum(n < 0 for n in c.u.stages.values())
        cleanse(c.u)
        cleansed = len(c.u.ticks) + sum(n < 0 for n in c.u.stages.values()) < before
        # 对方已选定主动技能但尚未行动时也删该槽。换宠或取消指令时没有目标。
        foe_sel = c.g.selected[c.j]
        if c.i != c.j and foe_sel is not None and foe_sel in (c.r.get('selected'), c.r.get('cast')):
            c.delete(3 + int(cleansed), slots=[foe_sel])
        if c.l.get('foe_was_plucked'):
            amount = min(120, 80 + (c.u.maximum - c.u.hp) // 10)
            c.strike(amount)
            c.heal(amount)
            guizi_slots = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3489 and c.own[idx] == 0]
            if guizi_slots:
                c.restore(2, slots=guizi_slots)

    def _apply_hanying_hp_bonus(self, c):
        if c.v.hp * 100 >= c.v.maximum * 70:
            haocai_slots = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3493]
            if haocai_slots:
                c.restore(1, slots=haocai_slots)
        if c.v.hp * 100 >= c.v.maximum * 50:
            c.l['hanying_ignore_def'] = True

    def skill_3493(self, c):
        res = c.g.apply_status(c.j, '睡眠', True, source=c.i)
        c.log('沉睡', result=res)
        if res == '免疫':
            c.status('恐惧')
        c.restore(1, exclude=c.k)
        env = c.g.fields.environment
        del_pp = 2 if (not env.active or env.rounds >= 5) else 1
        c.delete(del_pp)
        if c.i != c.j:
            bud = self._bud(c.m, c.d.active)
            if bud and not bud['plucked'] and bud['nourished'] >= 1:
                c.power += max(20, 50 - 10 * max(0, c.u.stages.get('魔攻', 0)))

    def on_cast_miss(self, cast):
        cast.l.pop('hanying_ignore_armed', None)
        if cast.key == 3492:
            self._apply_hanying_hp_bonus(cast)

    def on_cast_after(self, c):
        c.l.pop('hanying_ignore_armed', None)
        if c.key == 3492:
            self._apply_hanying_hp_bonus(c)
        elif c.key == 3493 and c.v.hp > 0 and c.v.hp * 2 < c.v.maximum:
            c.strike(min(150, (c.v.maximum - c.v.hp) * 20 // 100))

    def on_cast_passive(self, c):
        if not self._is_offensive(c):
            return
        foe_team = c.b.teams[1 - c.i]
        for k in foe_team.bench():
            bud = self._bud(c.m, k)
            if bud and not bud['plucked'] and bud['nourished'] < 3:
                bud['nourished'] += 1
                foe_team.members[k].heal(20)
        if c.s.category != '变化' and c.i != c.j and c.l.get('foe_was_plucked'):
            c.l['reduce_heal_target'] = c.d.active
            if c.p.talent == '生息':
                c.v.locked = True
                c.r['cynthia_locked'] = True
            elif c.p.talent == '采撷':
                peers = [c.g.info(jj)[1]['local'] for jj in (0, 1)]
                replace_third(peers, [c.j, c.d.active], local=c.l)
                c.l['caixie_pressure'] = {'target': [c.j, c.d.active], 'active': True}
        if c.s.category != '变化' and c.i != c.j:
            bud = self._bud(c.m, c.d.active)
            if bud and not bud['plucked'] and bud['nourished'] >= 3:
                bud['plucked'] = True
                c.m['plucked_count'] = c.m.get('plucked_count', 0) + 1
                c.restore(1)

    def status_badges(self, game, side, slot, mem):
        if mem.get('plucked_count'):
            return [f"采撷 {mem['plucked_count']}"]
        return []

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        out = []
        bud = self._bud(owner_mem, foe_slot)
        if bud and not bud['plucked']:
            out.append(f"花蕾 {bud['nourished']}")
        if owner_mem.get('local', {}).get('reduce_heal_target') == foe_slot:
            out.append('降疗')
        return out
