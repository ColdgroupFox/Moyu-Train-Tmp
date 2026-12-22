"""橙阳庆灵（3349）宠物插件。"""
from phases import remaining_sustain
from pets.base import PetPlugin, positive, reset


class ChengyangQinglingPlugin(PetPlugin):
    name = '橙阳庆灵'
    default_skills = (3772, 3773, 3774, 1650)
    skill_pool = (3772, 3773, 3774, 1650, 1731, 2006, 1516, 1394)
    protected_skills = frozenset({3774})
    self_target_skills = frozenset({3772})
    repeat_skills = {1516: 1}
    own_restore_exception_skills = frozenset({3774})
    crest = ('#ef5b36', '#d96b38', 'M24 8l6 10 10 4-10 4-6 10-6-10-10-4 10-4z')
    skill_tips = {
        '舞动时刻': '净化回血，免疫异常并召化境 6 回合；每回合有盾折半回场下并按溢出队友数加庆典值，无盾 +1 双防；最后物攻置于庆典值级。',
        '合穗金浪': '删敌本回合 2 PP，回场下 50% 威伤（上限 200）；庆典 3 点清除并锁定无天气环境 6 回合；有盾回最少 PP 变化技 1 点，无盾必中增威 30% 已损精力并获 100% 已损精力护盾。',
        '丰稔庆典': '获 1 点庆典值并强重置敌正面；>=2 点下只队友免控 1 回合且回合末换 6 号位；=3 点删全技 1 PP 回他技 1 PP 并赋单属性队友庆典状态。PP 免删不可回。',
        '残焰幻影': '吸取场下队友各 150 精力获等额护盾（2 回合后清除）；2 回合内对手主动威力伤害后烧伤，被免则删敌全技 1 PP 并回己全技 1 PP。',
        '最炫风': '雄性先打护盾值固伤并清盾（miss 仍生效），雌性全队存活雌性+1魔攻（命中生效）；场上双方同性且敌方场下无异性则必暴。',
        '云铃彻': '诅咒对手，成功则重置敌正面、删最近 5 PP 并吸 25% 最大精力；失败 3 回合威力 +30%。miss 仍生效。',
        '落日弓': '连续 2 回合；首回合 +1 物攻（miss 仍生效），次回合必暴并吸 30% 威力伤害。',
        '远见明察': '按敌正面等级造成固伤（上限 525）后非强制重置；重置失败回自身最大精力 25%*失败项数。必中。',
    }

    def on_attack_power(self, cast, hit_power):
        if cast.p.awake and cast.s.element == '武':
            return hit_power * 125 // 100
        return hit_power

    def on_check_certain(self, cast, certain):
        if cast.key == 3773 and cast.u.shield <= 0:
            return True
        return certain

    def _wudong_tick(self, game, side, pet, mem):
        front = game.battle.teams[side].front
        if front.shield > 0:
            pos_def = max(0, front.stages.get('防御', 0)) + max(0, front.stages.get('魔防', 0))
            drop = front.shield // 2 + 30 * pos_def
            front.shield = max(0, front.shield - drop)
            heal_amt = front.hp * 20 // 100
            overflow_cnt = 0
            for idx in game.battle.teams[side].bench():
                mate = game.battle.teams[side].members[idx]
                before = mate.hp
                if before + heal_amt > mate.maximum:
                    overflow_cnt += 1
                mate.heal(heal_amt)
            if overflow_cnt > 0:
                mem['local']['qingdian'] = min(3, mem['local'].get('qingdian', 0) + (overflow_cnt + 1) // 2)
        else:
            front.change('防御', 1)
            front.change('魔防', 1)
        qd = mem['local'].get('qingdian', 0)
        cur_atk = front.stages.get('攻击', 0)
        if cur_atk != qd:
            front.change('攻击', qd - cur_atk, force=True)

    def on_duration_tick(self, game, side, pet, mem, key, left_after, slot, emit):
        if key == 'wudong':
            self._wudong_tick(game, side, pet, mem)

    def on_round_end_team(self, game, side, old):
        if game.info(side)[1].get('local', {}).pop('fengren_switch_6', False):
            team = game.battle.teams[side]
            if len(team.members) > 5 and team.active != 5 and team.members[5].hp > 0:
                game.battle.expel(side, side, 5)

    def skill_3772(self, c):
        c.protect(6, 50)
        c.sustain('wudong', 6)
        c.field('化境', 6, False)
        self._wudong_tick(c.g, c.i, c.p, c.m)

    def skill_3773(self, c):
        foe_sel = c.g.selected[c.j]
        if foe_sel is not None:
            c.delete(2, [foe_sel])
        c.l['hesui_after'] = True
        if c.l.get('qingdian', 0) >= 3:
            from extensions214 import clear_board
            clear_board(c.g, '无条件')
            c.field('锁定', 6)
        if c.u.shield > 0:
            status_slots = [idx for idx, s in enumerate(c.p.skills) if s.category == '变化']
            if status_slots:
                min_idx = min(status_slots, key=lambda idx: (c.own[idx], idx))
                c.restore(1, slots=[min_idx])
        else:
            lost = c.u.maximum - c.u.hp
            c.power += lost * 30 // 100
            if lost > 0:
                c.u.shield += lost

    def skill_3774(self, c):
        qd = min(3, c.l.get('qingdian', 0) + 1)
        c.l['qingdian'] = qd
        reset(c.v, True)
        if qd >= 2:
            c.a.shared['next_entry_immune_1t'] = True
            c.l['fengren_switch_6'] = True
        if qd >= 3:
            c.delete(1)
            c.restore(1, exclude=c.k)
            c.a.shared['next_entry_qingdian'] = True

    def skill_1516(self, c):
        if not c.follow:
            c.u.change('攻击', 1)
        else:
            c.force_crit = True
            c.l['luori_after'] = True

    def on_cast_miss(self, cast):
        if cast.key == 1516 and not cast.follow:
            cast.u.change('攻击', 1)

    def skill_1394(self, c):
        pos_lv = sum(positive(c.v).values())
        dmg = min(525, 60 * pos_lv + c.g.rng.randint(40, 75))
        c.strike(dmg)
        pos_items = len(positive(c.v))
        if pos_items > 0:
            reset(c.v, False)
            failed = len(positive(c.v))
            if failed > 0:
                c.heal(c.u.maximum * 25 * failed // 100)

    def on_cast_after(self, cast):
        if cast.l.pop('hesui_after', False) and cast.output > 0:
            amt = min(200, cast.output * 50 // 100)
            if amt > 0:
                for idx in cast.a.bench():
                    cast.a.members[idx].heal(amt)
        if cast.l.pop('luori_after', False) and cast.output > 0:
            cast.heal(cast.output * 30 // 100)

    def status_badges(self, game, side, slot, mem):
        badges = []
        loc = mem.get('local', {})
        qd = loc.get('qingdian', 0)
        if qd:
            badges.append(f'庆典值 {qd}')
        if remaining_sustain(loc, 'wudong', game.turn) > 0:
            badges.append('免疫异常')
        return badges
