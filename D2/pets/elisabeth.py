"""艾莉丝贝斯插件（血脉：时光回溯）。"""
import status_core
from effects import Board, Ground
from extensions214 import adjust_board, clear_board, notify_board_change
from phases import restart_follow
from rules28 import ground, project
from segments import segment
from pets.base import PetPlugin, cleanse, reset, reset_all


class ElisabethPlugin(PetPlugin):
    name = '艾莉丝贝斯'
    default_skills = (3673, 3674, 3675, 3677)
    skill_pool = (3673, 3674, 3675, 3676, 3677)
    self_target_skills = frozenset({3673, 3674})
    crest = (
        '#ffe59e',
        '#6e87ff',
        'M24 4 38 14 34 24 38 34 24 44 10 34 14 24 10 14ZM24 14 18 24 24 34 30 24Z',
    )
    skill_tips = {
        '振晷缓时': '净化回血，6 回合免控与召曙光；期间用变化技回队友 15% 当前精力、用威力技当回合固伤 -45%；携带时回溯 +3 协律删回 PP、受威力伤降 15%*回溯、阵亡令敌永久易伤 +25%。',
        '千露绘影': '自指不触发回溯。禁敌后手回血并挂下招变化技删 PP，召曙光并获护盾；持协律删敌 PP 回血追固伤并增威，3 协律耗 2 层波及并赋下招追 60% 固伤。必中。',
        '羲轮悬斡': '回血并降敌魔防（失败或仍 >=0 则延长场地 2 回合），删本回合技 PP；按场地回合 <=1 / >=2 / >=6 追加多删追固伤 / +90 威 / +1 协律并缩短敌召唤天气回合。必中。',
        '物换星移': '命中迷惑并按剩余回溯额外发动；每回合对敌全体被回溯宠打 50 固伤并等量回血；非首回合技能类型一致则缩场回振晷 PP；末回合必中清场锁定并敌有被回溯则 +1 魔攻。',
        '刻法调熵': '按敌被回溯宠最大精力总和增威，威力前净化异常与负面（成功 +1 协律）；有场地致盲敌本回合技 3 回合，否则召曙光追固伤；回其他技 PP，按双方强化删敌 PP；回溯 >0 必中，==0 先手 +1。',
    }

    @staticmethod
    def _has_3673(pet):
        return any(s.sid == 3673 for s in getattr(pet, 'skills', ()))

    def on_enter(self, game, side, old, turn):
        pet, m = game.info(side)
        if not (pet.awake and self._has_3673(pet)):
            return
        if 'rewind_left' not in m:
            m['rewind_left'] = 3
        if old is not None:
            if turn > game.turn:
                foe_team = game.battle.teams[1 - side]
                m['local']['non_lead_enter'] = game.turn
                m['local']['rewind_snap'] = {
                    'board': [[f.kind, f.name, f.left] for f in game.board.sides],
                    'foe_slot': foe_team.active,
                    'foe_hp': foe_team.front.hp,
                }
                m['local']['rewind_recorded'] = True
                m['local']['rewound_this_stay'] = False
            else:
                m['local']['non_lead_enter'] = turn
                m['local']['rewind_recorded'] = False
                m['local']['rewound_this_stay'] = False

    def on_round_end_team(self, game, side, old):
        pet, m = game.info(side)
        if pet.name != self.name:
            return
        if not (pet.awake and self._has_3673(pet)):
            return
        loc = m.get('local', {})
        if loc.get('non_lead_enter') == game.turn and not loc.get('rewind_recorded'):
            foe_team = game.battle.teams[1 - side]
            loc['rewind_snap'] = {
                'board': [[f.kind, f.name, f.left] for f in game.board.sides],
                'foe_slot': foe_team.active,
                'foe_hp': foe_team.front.hp,
            }
            loc['rewind_recorded'] = True

    def is_immune(self, game, side, pet, mem, status):
        left = mem.get('rewind_left', 3 if self._has_3673(pet) else 0)
        return self._has_3673(pet) and left > 0 and status in status_core.CONTROL

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem['local']
        if loc.get('zhengui', -1) >= game.turn and fixed > 0:
            sel = game.selected[side]
            is_power = loc.get('zhengui_fixed_down') == game.turn or (
                sel is not None and defender.skills[sel].category != '变化'
            )
            if is_power:
                fixed = fixed * 55 // 100
        return main, fixed, cap

    def on_defend_scale(self, cast):
        if self._has_3673(cast.q):
            left = cast.n.get('rewind_left', 0)
            if left > 0:
                cast.scale = cast.scale * max(0, 100 - 15 * left) // 100

    def on_check_certain(self, cast, certain):
        if cast.key == 3676:
            if (not cast.follow and cast.m.get('rewind_left', 0) == 0) or (
                cast.follow and cast.l.get('follow', ()).count(cast.k) <= 1
            ):
                return True
        if cast.key == 3677 and cast.m.get('rewind_left', 0) >= 1:
            return True
        return certain

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid == 3677 and mem.get('rewind_left', 0) == 0:
            return 1
        return 0

    def on_ko(self, game, side, slot, pet, mem, emit):
        if self._has_3673(pet):
            foe_side = 1 - side
            if game.battle.teams[foe_side].front.hp > 0:
                fm = game.info(foe_side)[1]
                fm['zhengui_vuln_pct'] = fm.get('zhengui_vuln_pct', 0) + 25

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.s.category != '变化':
            if cast.l.get('zhengui', -1) >= cast.turn:
                cast.l['zhengui_fixed_down'] = cast.turn
            up = cast.l.pop('qianlu_power_up', 0)
            if up > 0:
                cast.power += up
        if not cast.follow and cast.p.awake and self._has_3673(cast.p):
            loc = cast.l
            enter_t = loc.get('non_lead_enter')
            if enter_t is not None and cast.turn - enter_t >= 5 and not loc.get('rewound_this_stay') and cast.m.get('rewind_left', 0) > 0:
                snap = loc.get('rewind_snap')
                foe_team = cast.b.teams[1 - cast.i]
                if snap and snap['foe_slot'] == foe_team.active and cast.s.targets_enemy:
                    loc['rewound_this_stay'] = True
                    cast.m['rewind_left'] -= 1
                    old_board = cast.g.board
                    cast.g.board = Board(tuple(Ground(k, n, l) for k, n, l in snap['board']))
                    cast.g.expired = Board()
                    cast.g.fields = project(cast.g.board)
                    notify_board_change(cast.g, old_board, 'rewind')
                    foe_front = foe_team.front
                    foe_loc = cast.g.info(1 - cast.i)[1]['local']
                    target_hp = max(0, min(foe_front.maximum, snap['foe_hp']))
                    foe_blocked = (
                        foe_loc.get('blocked', -1) >= cast.turn
                        or cast.g.battle.healing[1 - cast.i].blocked
                        or bool(foe_loc.get('both_no_heal'))
                        or bool(cast.l.get('both_no_heal'))
                    )
                    if target_hp > foe_front.hp and not foe_blocked:
                        foe_front.hp = target_hp
                    elif target_hp < foe_front.hp:
                        foe_front.hp = target_hp
                    foe_mem = cast.g.info(1 - cast.i)[1]
                    if not foe_mem.get('time_rewound'):
                        reset(foe_front, True)
                        foe_mem['time_rewound'] = True
                        foe_front.modify('time_rewound_half', '强化减效正向', '全部', 50, 9999)
                    else:
                        foe_front.change('攻击', 2)
                        foe_front.change('魔攻', 2)
                        for k in list(foe_front.stages):
                            if foe_front.stages[k] > 0:
                                foe_front.change(k, mode='invert', force=True)
                    if foe_mem.get('xilun_shorten'):
                        foe_front.modify('xilun_shorten', '召唤缩短', '全部', 5, 9999)
                    cast.m['xielv'] = 3
                    cast.g.change_pp(1 - cast.i, -1)
                    cast.restore(1, exclude=cast.k)

    def skill_3673(self, c):
        cleanse(c.u)
        c.heal(260 + 80 * c.m.get('rewind_left', 0))
        c.extend_sustain('immune', 6)
        c.field('曙光', 6, True)
        c.sustain('zhengui', 6)

    def skill_3674(self, c):
        foe_side = 1 - c.i
        foe_mem = c.g.info(foe_side)[1]
        if c.first:
            foe_mem['local']['blocked'] = max(foe_mem['local'].get('blocked', -1), c.turn)
        foe_mem['local']['qianlu_status_del'] = True
        c.field('曙光', 6, True)
        xl = c.m.get('xielv', 0)
        if c.u.shield < 200:
            c.u.shield = min(200, c.u.shield + 60 + 30 * xl)
        if xl >= 1:
            c.g.change_pp(foe_side, -1)
            gain = c.heal(60 * xl)
            if gain > 0:
                dmg = min(200, gain * 3 // 2)
                res = segment(c.g, foe_side, dmg, source=c.i, skill_element='光', enemy_skill=True)
                if res.get('output'):
                    c.g.recover(True, foe_side)
                c.log('固伤', raw=dmg, **res)
            c.l['qianlu_power_up'] = 40 + 20 * c.m.get('rewind_left', 0)
        if xl == 3:
            c.m['xielv'] = 1
            if c.j == foe_side:
                c.splash(120)
            else:
                foe_team = c.b.teams[foe_side]
                c.log('波及', **foe_team.bench_damage(120, reduction=foe_team.front.defence.get('splash_reduction', 0)))
            c.g.change_pp(foe_side, -1)
            c.restore(1, exclude=c.k)
            c.l['qianlu_after_fixed'] = True

    def skill_3675(self, c):
        xl = c.m.get('xielv', 0)
        c.heal(60 + 30 * xl)
        drop = 1 + int(bool(c.n.get('time_rewound')))
        ch = c.v.change('魔防', -drop)
        if ch['new'] == ch['old'] or c.v.stages.get('魔防', 0) >= 0:
            adjust_board(c.g, '全部', 2)
        rounds = max(
            c.g.fields.weather.rounds if c.g.fields.weather.active else 0,
            c.g.fields.environment.rounds if c.g.fields.environment.active else 0,
        )
        del_pp = 3
        if rounds <= 1:
            del_pp += 2
            c.restore(1, slots=[0])
            c.strike(min(150, c.v.maximum * 20 // 100))
        if rounds >= 2:
            c.power += 90
        if rounds >= 6:
            c.m['xielv'] = min(3, c.m.get('xielv', 0) + 1)
            red = 5 if c.n.get('time_rewound') else 3
            c.n['xilun_shorten'] = True
            c.v.modify('xilun_shorten', '召唤缩短', '全部', red, 9999)
        if c.g.selected[c.j] is not None:
            c.delete(del_pp, [c.g.selected[c.j]])

    def skill_3676(self, c):
        if not c.follow:
            c.status('迷惑')
            left = c.m.get('rewind_left', 0)
            if left > 0:
                restart_follow(c.l, c.k, left)
        else:
            foe_side = 1 - c.i
            foe_pet = c.g.info(foe_side)[0]
            own_sel = c.g.selected[c.i]
            foe_sel = c.g.selected[foe_side]
            if own_sel is not None and foe_sel is not None and (c.p.skills[own_sel].category == '变化') == (foe_pet.skills[foe_sel].category == '变化'):
                adjust_board(c.g, '全部', -3)
                slots_3673 = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3673]
                if slots_3673:
                    c.restore(1, slots=slots_3673)
        c.l['_wuhuan_after'] = True

    def skill_3677(self, c):
        foe_side = 1 - c.i
        foe_team = c.b.teams[foe_side]
        rewound_max = sum(foe_team.members[idx].maximum for idx, fm in enumerate(c.g.memory[foe_side]) if fm.get('time_rewound'))
        c.power += min(185, rewound_max * 10 // 100)
        before_t = len(c.u.ticks)
        before_neg = sum(-v for v in c.u.stages.values() if v < 0)
        cleanse(c.u)
        if len(c.u.ticks) < before_t or sum(-v for v in c.u.stages.values() if v < 0) < before_neg:
            c.m['xielv'] = min(3, c.m.get('xielv', 0) + 1)
        if c.m.get('rewind_left', 0) == 3 and c.u.stages.get('魔攻', 0) < 1:
            c.u.change('魔攻', 1 - c.u.stages.get('魔攻', 0))
        if c.g.common_field():
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                bt = c.n.setdefault('blind_turns', {})
                prev_slot = c.n.get('kefa_blind_slot')
                if prev_slot is not None and prev_slot != str(foe_sel):
                    bt.pop(prev_slot, None)
                bt[str(foe_sel)] = c.turn + (2 if c.first else 3)
                c.n['kefa_blind_slot'] = str(foe_sel)
        else:
            c.field('曙光', 3, True)
            c.strike(min(150, c.q.resist * 25 // 100))
        c.restore(1, exclude=c.k)
        del_pp = int(any(v != 0 for v in c.u.stages.values())) + int(any(v != 0 for v in foe_team.front.stages.values()))
        if del_pp > 0:
            c.delete(del_pp)
        if c.m.get('rewind_left', 0) == 0:
            c.restore(1)

    def on_cast_after(self, c):
        if not c.follow and c.l.get('zhengui', -1) >= c.turn:
            if c.s.category == '变化':
                heal_amt = c.u.hp * 15 // 100
                if heal_amt > 0:
                    for idx in c.a.bench():
                        c.a.members[idx].heal(heal_amt)
            else:
                c.l['zhengui_fixed_down'] = c.turn
        if not c.follow and c.s.category != '变化' and c.l.pop('qianlu_after_fixed', False):
            if c.output > 0 and c.u.hp > 0:
                c.strike(min(200, c.output * 60 // 100))
        if c.key == 3676 and c.l.pop('_wuhuan_after', False):
            foe_side = 1 - c.i
            foe_team = c.b.teams[foe_side]
            rewound_slots = [idx for idx, fm in enumerate(c.g.memory[foe_side]) if fm.get('time_rewound')]
            rewound_cnt = len(rewound_slots)
            if rewound_cnt > 0 and c.u.hp > 0:
                for idx in rewound_slots:
                    member = foe_team.members[idx]
                    if member.hp <= 0:
                        continue
                    if idx == foe_team.active:
                        res = segment(c.g, foe_side, 50, source=c.i, skill_element=c.s.element, enemy_skill=True)
                        if res.get('output'):
                            c.g.recover(True, foe_side)
                        c.log('固伤', raw=50, **res)
                    else:
                        dmg = 50 * 125 // 100
                        zvp = c.g.memory[foe_side][idx].get('zhengui_vuln_pct', 0)
                        if zvp:
                            dmg = dmg * (100 + zvp) // 100
                        member.lose(min(max(0, member.hp - 1), dmg))
                c.heal(50 * rewound_cnt)
            if c.k not in c.l.get('follow', ()):
                clear_board(c.g, '无条件')
                c.field('锁定', 6)
                if rewound_cnt > 0 and c.u.hp > 0:
                    c.u.change('魔攻', 1)

    def on_cast_miss(self, cast):
        if not cast.follow and cast.s.category != '变化':
            cast.l.pop('qianlu_after_fixed', None)

    def on_cast_passive(self, c):
        if not self._has_3673(c.p):
            return
        loc = c.l
        enter_t = loc.get('non_lead_enter')
        foe_side = 1 - c.i
        foe_team = c.b.teams[foe_side]
        foe_mem = c.g.info(foe_side)[1]
        if enter_t is not None and c.turn - enter_t == 4 and not foe_mem.get('time_rewound') and c.u.hp > 0 and foe_team.front.hp > 0:
            snap = loc.get('rewind_snap')
            if snap and snap['foe_slot'] == foe_team.active:
                lv = max(1, c.m.get('rewind_left', 0))
                old_e = c.u.stages.get('闪避', 0)
                c.u.stages['闪避'] = -lv
                if -lv < old_e:
                    c.u.defence['dropped_levels'] = c.u.defence.get('dropped_levels', 0) + (old_e - (-lv))
        xl = c.m.get('xielv', 0)
        if xl > 0:
            c.g.heal(c.i, xl, source='真实回血')

    def on_foe_active_cast(self, cast, hit, owner_side):
        owner_pet, _ = cast.g.info(owner_side)
        if owner_pet.awake and self._has_3673(owner_pet) and cast.m.get('time_rewound') and cast.u.hp > 0 and cast.g.battle.teams[owner_side].front.hp > 0:
            old_e = cast.u.stages.get('闪避', 0)
            cast.u.stages['闪避'] = -1
            if -1 < old_e:
                cast.u.defence['dropped_levels'] = cast.u.defence.get('dropped_levels', 0) + (old_e - (-1))

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('xielv'):
            out.append('协律 ' + str(mem['xielv']))
        if mem.get('rewind_left'):
            out.append('回溯 ' + str(mem['rewind_left']))
        loc = mem.get('local', {})
        enter_t = loc.get('non_lead_enter')
        snap = loc.get('rewind_snap')
        if (
            game.battle.teams[side].active == slot
            and enter_t is not None
            and not loc.get('rewound_this_stay')
            and mem.get('rewind_left', 0) > 0
            and snap
            and snap.get('foe_slot') == game.battle.teams[1 - side].active
        ):
            out.append(f"待回溯 {min(5, max(0, game.turn - enter_t))}/5")
        return out

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        return ['被回溯'] if game.memory[foe_side][foe_slot].get('time_rewound') else []
