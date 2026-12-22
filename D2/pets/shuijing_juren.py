"""超强水晶巨人（3300）宠物插件。"""
from phases import restart_follow
from pets.base import PetPlugin, positive, reset


class ShuijingJurenPlugin(PetPlugin):
    name = '超强水晶巨人'
    default_skills = (3650, 3651, 3652, 1768)
    skill_pool = (3650, 3651, 3652, 1768, 1647, 2349, 1795, 1431, 1305)
    self_target_skills = frozenset({3650, 1431, 1305})
    repeat_skills = {1305: 2}
    crest = ('#9c8b70', '#eab324', 'M24 6l12 10-4 20H16L12 16z')
    skill_tips = {
        '电荷跃迁': '净化回血，免疫异常 6 回合；基态召陨石、激发态召雷暴且免负面；依电/机械队友降敌威或每回合叠盾。携带被动控基/激发态。',
        '极矩耦合': '低于 1 级物攻置 1，非陨石召陨石并缩短环境 3 回合叠盾；基态额外 2 回合打 50% 盾固伤删 PP 回 PP；激发态赋敌电子（双损且受电/机械伤 +25%）。必中。',
        '荷旋互生': '麻醉删全技 1 PP 回电荷跃迁 1 PP；未受击强重置敌正面双攻并复制敌双防；依敌技能召雷暴追固伤或耗电子降敌先手。',
        '泰山压顶': '对手有正面强化则增威（上限 300），否则删全技 2 PP；威力后追加 30% 固伤，沃土回 20% 最大精力否则等额波及。',
        '钢铁战嚎': '提升 60*正面双防等级威力，威力前非强制重置敌正面（失败按敌正面波及，上限 240）。必中。',
        '雷暴一击': '雷暴必中。敌有异常负面时低血斩杀 9999（斩杀线上限 250）否则删最近 2 PP；无异常负面追 100+盾固伤。',
        '静默打击': '先手 +1 物攻命中；未受击回 30% 血；受击依自身/敌精力区间回血与追固伤。必中。',
        '磁场增幅': '我方全体存活暴击 +2 级，全队回复 20% 自身当前精力。',
        '电磁风暴': '连续 3 回合，首回合召雷暴 3 回合；每回合依敌主属性造成 25/75/100 固伤（水/翼删全技 1 PP）。',
    }

    def _has_3650(self, pet):
        return any(s.sid == 3650 for s in pet.skills)

    def _has_em_ally(self, game, side):
        return any(
            idx != game.battle.teams[side].active and ('电' in q.types or '机械' in q.types)
            for idx, q in enumerate(game.spec[side])
        )

    def _sync_spd(self, game, side, pet, mem):
        front = game.battle.teams[side].front
        if pet.awake and mem.get('dianzi'):
            front.modify('cineng_spd', '提升速度', '全部', 150, 9999)
        else:
            front.modifiers.pop('cineng_spd', None)

    def on_enter_always(self, game, side, old, turn):
        pet, mem = game.info(side)
        if self._has_3650(pet) and self._has_em_ally(game, side):
            mem['dianzi'] = 1
        self._sync_spd(game, side, pet, mem)

    def on_enter(self, game, side, old, turn):
        pet, mem = game.info(side)
        if not mem.get('dianzi') and pet.awake:
            front = game.battle.teams[side].front
            front.shield += 300
        self._sync_spd(game, side, pet, mem)

    def on_round_prepare(self, game, side, pet, mem):
        if self._has_3650(pet) and not mem.get('dianzi'):
            if game.fields.weather.active == '雷暴' or game.fields.environment.active == '铁壁':
                mem['dianzi'] = 1
        self._sync_spd(game, side, pet, mem)
        if mem['local'].get('dianhe_shield', -1) >= game.turn:
            front = game.battle.teams[side].front
            add = min(max(0, 400 - front.shield), 150)
            if add > 0:
                front.shield += add

    def is_immune(self, game, side, pet, mem, status):
        return pet.awake and game.battle.teams[side].front.shield > 0

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if pet.awake and mem.get('dianzi') and target_side == owner_side:
            return 10, 0, False
        return 0, 0, False

    def on_attack_scale(self, cast):
        if cast.p.awake and cast.m.get('dianzi') and cast.s.element in ('电', '机械') and cast.s.power > 0:
            pass

    def on_cast_before_script(self, cast, hit):
        if not hit:
            return
        if not cast.follow and cast.p.awake and cast.m.get('dianzi') and cast.s.element in ('电', '机械') and cast.s.power > 0:
            cast.power += 50

    def on_defend_power(self, cast, hit_power):
        if cast.r.get('dianhe_power_down', -1) >= cast.turn:
            em_cnt = sum(('电' in q.types) + ('机械' in q.types) for q in cast.g.spec[cast.j])
            red = min(60, 30 + 10 * em_cnt)
            hit_power = max(1, hit_power - red)
        return hit_power

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if defender.awake and mem.get('dianzi') and getattr(game, '_segment_power', False):
            if getattr(game, '_segment_element', '') == '土':
                cap = 120 if cap is None else min(cap, 120)
        return n, cap

    def on_cast_passive(self, cast):
        if cast.p.awake and cast.u.hp > 0 and cast.m.get('dianzi'):
            if cast.s.element in ('电', '机械') and cast.s.targets_enemy and cast.key != 1305:
                cnt = cast.m.get('jifa_atk_cnt', 0) + 1
                if cnt >= 2:
                    cast.m['dianzi'] = 0
                    cast.m['jifa_atk_cnt'] = 0
                    self._sync_spd(cast.g, cast.i, cast.p, cast.m)
                    cast.u.change('防御', 1)
                    cast.u.change('魔防', 1)
                    if cast.i != cast.j:
                        cast.delete(1)
                    cast.restore(1)
                else:
                    cast.m['jifa_atk_cnt'] = cnt

    def on_check_certain(self, cast, certain):
        if cast.key == 2349 and cast.g.fields.weather.active == '雷暴':
            return True
        return certain

    def skill_3650(self, c):
        c.protect(6, 50)
        c.sustain('dianhe', 6)
        if c.m.get('dianzi'):
            c.sustain('negative', 6)
            c.u.immune_down = True
            c.field('雷暴', 6, True)
        else:
            c.field('陨石', 6, True)
        if self._has_em_ally(c.g, c.i):
            c.sustain('dianhe_power_down', 6)
        else:
            c.sustain('dianhe_shield', 6)
            add = min(max(0, 400 - c.u.shield), 150)
            if add > 0:
                c.u.shield += add

    def skill_3651(self, c):
        if c.follow:
            c.power = 0
            if c.i != c.j and c.v.hp > 0:
                c.strike(min(100, c.u.shield * 50 // 100))
            if c.i != c.j and positive(c.v):
                foe_sel = c.g.selected[c.j]
                if foe_sel is not None:
                    c.delete(2, [foe_sel])
                c.restore(1, slots=[c.k])
            return
        if c.u.stages.get('攻击', 0) < 1:
            c.u.change('攻击', 1 - c.u.stages.get('攻击', 0), force=True, bypass_lock=True)
        w = c.g.fields.weather
        if w.active and w.active != '陨石':
            c.field('陨石', min(5, w.rounds + 2), True)
        if c.g.fields.environment.active:
            from extensions214 import adjust_board
            adjust_board(c.g, '环境', -3)
        meteor_left = c.g.fields.weather.rounds if c.g.fields.weather.active == '陨石' else 0
        if meteor_left > 0:
            add = min(max(0, 400 - c.u.shield), 30 * meteor_left)
            if add > 0:
                c.u.shield += add
        if not c.m.get('dianzi'):
            restart_follow(c.l, c.k, 2)
        elif c.i != c.j:
            if not c.r.get('foe_dianzi'):
                from timing import replace_third
                replace_third([c.g.info(x)[1]['local'] for x in (0, 1)], [c.j, c.d.active])
                c.r['foe_dianzi'] = {'until': c.turn + 3, 'perm': False, 'pressure_active': True}
                c.sustain('foe_dianzi_timer', 3)
                if not c.m.get('jiju_first_dz'):
                    c.m['jiju_first_dz'] = True
                    c.u.change('防御', 1)
                    c.u.change('魔防', 1)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        game.battle.teams[side].members[exiting_slot].modifiers.pop('cineng_spd', None)
        foe_loc = game.info(1 - side)[1].get('local', {})
        dz = foe_loc.get('foe_dianzi')
        if dz and dz.get('until', -1) >= game.turn:
            dz['perm'] = True

    def skill_3652(self, c):
        if c.i != c.j:
            c.status('麻醉')
            c.delete(1)
        for idx, sk in enumerate(c.p.skills):
            if sk.sid == 3650:
                c.restore(1, slots=[idx])
                break
        if c.g.hurt[c.i] == 0:
            if c.i != c.j:
                for k in ('攻击', '魔攻'):
                    if c.v.stages.get(k, 0) > 0:
                        c.v.change(k, mode='reset', force=True, bypass_lock=True)
            foe_front = c.b.teams[1 - c.i].front
            changed = False
            for st in ('防御', '魔防'):
                target_lv = foe_front.stages.get(st, 0)
                cur_lv = c.u.stages.get(st, 0)
                if cur_lv != target_lv:
                    c.u.change(st, target_lv - cur_lv, force=True, bypass_lock=True)
                    changed = True
            if changed and c.i != c.j:
                c.delete(1)
        opp = 1 - c.i
        foe_sel = c.g.selected[opp]
        foe_pet = c.g.info(opp)[0]
        if foe_sel is not None:
            foe_sk = foe_pet.skills[foe_sel]
            if foe_sk.power > 0:
                c.field('雷暴', 3, True)
                if c.i != c.j and c.v.hp > 0:
                    c.strike((c.u.maximum - c.u.hp) * 35 // 100)
            elif c.i != c.j:
                if c.r.pop('foe_dianzi', None):
                    c.r['hexuan_prio_turn'] = c.turn + 1

    def skill_1647(self, c):
        pos_def = max(0, c.u.stages.get('防御', 0)) + max(0, c.u.stages.get('魔防', 0))
        c.power += 60 * pos_def
        if c.i != c.j:
            pos_lv = sum(positive(c.v).values())
            rst = reset(c.v, False)
            if pos_lv > 0 and rst == 0:
                c.splash(min(240, 60 * pos_lv))

    def skill_2349(self, c):
        if c.i == c.j:
            return
        cnt = len(c.v.ticks) + sum(1 for v in c.v.stages.values() if v < 0)
        if cnt > 0:
            if c.v.hp < min(250, 50 * cnt):
                c.power = 0
                c.strike(9999)
            else:
                if c.last is not None:
                    c.delete(2, [c.last])
        else:
            c.strike(100 + c.u.shield)

    def skill_1795(self, c):
        if c.first:
            c.u.change('攻击', 1)
            c.u.change('命中', 1)
        if c.g.hurt[c.i] == 0:
            c.heal(c.u.maximum * 30 // 100)
        else:
            own_pct = c.u.hp * 100 // max(1, c.u.maximum)
            if own_pct <= 20:
                c.heal(c.u.maximum * 50 // 100)
            elif own_pct <= 50:
                c.heal(c.u.maximum * 30 // 100)
            elif own_pct <= 80:
                c.heal(c.u.maximum * 15 // 100)
            if c.i != c.j and c.v.hp > 0:
                foe_pct = c.v.hp * 100 // max(1, c.v.maximum)
                if foe_pct <= 20:
                    c.strike(40)
                elif foe_pct <= 50:
                    c.strike(80)
                elif foe_pct <= 80:
                    c.strike(120)

    def skill_1431(self, c):
        heal_amt = c.u.hp * 20 // 100
        for mate in c.a.members:
            if mate.hp > 0:
                mate.critical = min(2, mate.critical + 2)
                mate.heal(heal_amt)

    def skill_1305(self, c):
        if not c.follow:
            c.field('雷暴', 3, True)
        foe_front = c.b.teams[1 - c.i].front
        foe_main = foe_front.types[0] if foe_front.types else ''
        from segments import segment
        if foe_main in ('电', '土'):
            res = segment(c.g, 1 - c.i, 25, source=c.i, enemy_skill=False)
        elif foe_main in ('水', '翼'):
            res = segment(c.g, 1 - c.i, 100, source=c.i, enemy_skill=False)
            c.g.change_pp(1 - c.i, -1)
        else:
            res = segment(c.g, 1 - c.i, 75, source=c.i, enemy_skill=False)
        if res.get('output'):
            c.g.recover(True, 1 - c.i)

    def status_badges(self, game, side, slot, mem):
        badges = ['激发态' if mem.get('dianzi') else '基态']
        if mem.get('local', {}).get('dianhe', -1) >= game.turn:
            badges.append('免疫异常')
        return badges

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        dz = game.info(foe_side)[1].get('local', {}).get('foe_dianzi')
        if dz and (dz.get('perm') or dz.get('until', -1) >= game.turn):
            return ['电子']
        return []
