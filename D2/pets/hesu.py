"""赫苏插件（三血脉：6 激流 / 61 水无常形 / 62 春风化雨）。"""
from phases import restart_follow
import status_core
from segments import segment
from pets.base import PetPlugin, cleanse


class HesuPlugin(PetPlugin):
    name = '赫苏'
    default_talent = 61
    default_skills = (3176, 3177, 3178, 3179)
    skill_pool = (3176, 3177, 3178, 3179, 1147, 2058, 1855)
    self_target_skills = frozenset({3176, 1855})
    innate_immunities = frozenset({'睡眠', '麻醉', '诅咒'})
    crest = (
        '#5cd6ff',
        '#1b6ca8',
        'M24 4C16 16 10 23 10 31a14 14 0 0 0 28 0C38 23 32 16 24 4Z',
    )
    skill_tips = {
        '赫然圣德': '净化异常回 50%，6 回合免控免负面召阴雨、降任意伤（5%+10%*威力技数）；受克制或暴击威伤前先回 50 血并降敌回血直至防控结束。',
        '震泽霜月': '至少连发 2 回合；每回合自净（成功删敌全技 1 PP 回己全技 1 PP）免控 1 回合追 20% 自身当前精力固伤（上限 120）、队友回 10% 血；首回合冰冻闪后手召阴雨，后手累计 +1 惮赫先手（上限+2）并追加 1 回合。必中。',
        '青虹生风': '召前已阴雨必中；威力前召阴雨 3 回合（失败倒置敌正负面）；+1 魔攻删本回合 PP，威力后追 20% 损血固伤回 15% 血。',
        '惮赫千里': '删敌全技 1 PP（低血+1）回其他技 1 PP；先手必暴、后手额外回 10% 血；威力后追 25% 损血固伤并按双方阵亡数回血。必中。',
    }

    @staticmethod
    def _power_skill_count(pet):
        return sum(1 for s in getattr(pet, 'skills', ()) if s.category != '变化')

    def on_defend_params(self, cast):
        if cast.i != cast.j and cast.q.awake and cast.q.talent_id == 61 and not cast.follow:
            el = cast.r.get('shuiwu_el')
            if el:
                return {'def_types': (el,)}
        return {}

    def on_attack_power(self, cast, hit_power):
        if cast.p.awake and cast.p.talent_id == 61:
            return hit_power + cast.l.get('shuiwu_power', 0)
        return hit_power

    def on_attack_scale(self, cast):
        if not cast.p.awake:
            return
        if cast.p.talent_id == 6 and cast.s.element == '水':
            cast.scale = cast.scale * 125 // 100
        elif cast.p.talent_id == 62 and not cast.follow and cast.s.category != '变化':
            cast.scale = 0

    def on_heal_scale(self, cast, n):
        if cast.p.awake and cast.p.talent_id == 62 and not cast.follow and cast.s.category != '变化':
            return n * 3
        return n

    def on_heal_overflow(self, game, side, pet, mem, overflow_amount, source):
        if pet.awake and pet.talent_id == 62 and overflow_amount > 0 and mem.get('local', {}).get('_chunfeng_active'):
            foe_side = 1 - side
            if game.battle.teams[foe_side].front.hp > 0:
                segment(game, foe_side, min(500, overflow_amount), source=side, skill_element='水', enemy_skill=True)
                game.recover(True, foe_side)

    def on_heal_rate(self, game, owner_side, target_side, pet, mem):
        if target_side == 1 - owner_side:
            loc = mem.get('local', {})
            if loc.get('heran', -1) >= game.turn and loc.get('heran_foe_down', 0) > 0:
                return 0, loc['heran_foe_down'], False
        return 0, 0, False

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if mem['local'].get('heran', -1) >= game.turn and n > 0:
            red = 5 + 10 * self._power_skill_count(defender)
            n = max(1, n * (100 - red) // 100)
        return n, cap

    def on_segment_pre_hit(self, game, side, defender, mem, pre_events):
        loc = mem['local']
        if loc.get('heran', -1) >= game.turn and getattr(game, '_segment_power', False) and getattr(game, '_segment_enemy', False):
            if getattr(game, '_segment_effective', False) or getattr(game, '_segment_critical', False):
                game.heal(side, 50)
                loc['heran_foe_down'] = 5 + 10 * self._power_skill_count(defender)

    def on_segment_post(self, game, side, defender, mem, result):
        if defender.awake and defender.talent_id == 61 and getattr(game, '_segment_enemy', False) and not getattr(game, '_segment_follow', False) and getattr(game, '_segment_effective', False) and result.get('power_output', 0) > 0:
            loc = mem['local']
            loc['shuiwu_power'] = min(75, loc.get('shuiwu_power', 0) + 25)

    def on_cast_reaction(self, cast, hit):
        if cast.i != cast.j and cast.q.awake and cast.q.talent_id == 61 and not cast.follow and cast.out.get('check', {}).get('evaded'):
            cast.r['shuiwu_power'] = min(75, cast.r.get('shuiwu_power', 0) + 25)

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.sid == 3179:
            return mem.get('local', {}).get('zhenze_danhe_prio', 0)
        return 0

    def on_check_certain(self, cast, certain):
        if cast.key == 3178 and cast.g.fields.weather.active == '阴雨':
            return True
        return certain

    def on_cast_before_script(self, cast, hit):
        if cast.p.awake and cast.p.talent_id == 62 and not cast.follow and cast.s.category != '变化':
            cast.l['_chunfeng_active'] = True

    def on_post_follow_clear(self, c):
        c.l.pop('_chunfeng_active', None)

    def skill_3176(self, c):
        if c.l.get('heran', -1) < c.turn:
            c.l.pop('heran_foe_down', None)
        if c.u.defence.get('no_cleanse_dot'):
            for st in [k for k in c.u.ticks if k not in status_core.DOT]:
                c.u.ticks.pop(st, None)
            if '睡眠' not in c.u.ticks:
                c.u.deep_sleep = False
        else:
            if '睡眠' in c.u.ticks:
                c.u.deep_sleep = False
            c.u.ticks.clear()
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 6)
        c.sustain('negative', 6)
        c.u.immune_down = True
        c.field('阴雨', 6, True)
        c.sustain('heran', 6)

    def skill_3177(self, c):
        if not c.follow:
            c.status('冰冻')
            c.l['later'] = max(c.turn, c.l.get('later', 0))
            c.field('阴雨', 3, True)
            c.l['zhenze_danhe_prio'] = min(2, c.l.get('zhenze_danhe_prio', 0) + 1)
            c.l['zhenze_step'] = 1
            restart_follow(c.l, c.k, 1)
        else:
            step = c.l.get('zhenze_step', 1) + 1
            c.l['zhenze_step'] = step
            if step == 2 and not c.first:
                c.l['zhenze_danhe_prio'] = min(2, c.l.get('zhenze_danhe_prio', 0) + 1)
                c.l.setdefault('follow', []).append(c.k)
        c.extend_sustain('immune', 1)
        had_bad = bool(c.u.ticks) or any(v < 0 for v in c.u.stages.values())
        if had_bad:
            cleanse(c.u)
            if c.i != c.j:
                c.delete(1)
            c.restore(1)
        if c.i != c.j:
            c.strike(min(120, c.u.hp * 20 // 100))
        amt = c.u.hp * 10 // 100
        if amt > 0:
            for idx in c.a.bench():
                c.a.members[idx].heal(amt)

    def skill_3178(self, c):
        if not c.field('阴雨', 3, True) and c.i != c.j:
            for k in list(c.v.stages):
                c.v.change(k, mode='invert', force=True)
        if c.u.stages.get('魔攻', 0) < 3:
            c.u.change('魔攻', 1)
        pos_sum = sum(v for v in c.v.stages.values() if v > 0)
        if c.i != c.j and c.g.selected[c.j] is not None:
            c.delete(min(5, 2 + (pos_sum + 1) // 2), [c.g.selected[c.j]])
        c.l['_qinghong_after'] = True

    def skill_3179(self, c):
        c.l.pop('zhenze_danhe_prio', None)
        del_pp = 1 + int(c.u.hp < c.b.teams[1 - c.i].front.hp)
        c.delete(del_pp)
        c.restore(1, exclude=c.k)
        if c.first:
            c.out['force_crit'] = True
        else:
            c.heal(c.u.maximum * 10 // 100)
        c.l['_danhe_after'] = True

    def on_cast_after(self, c):
        if c.key == 3178 and c.l.pop('_qinghong_after', False) and c.u.hp > 0:
            if c.i != c.j and c.v.hp > 0:
                c.strike(min(110, (c.v.maximum - c.v.hp) * 20 // 100))
            c.heal(c.u.maximum * 15 // 100)
        if c.key == 3179 and c.l.pop('_danhe_after', False) and c.u.hp > 0:
            if c.i != c.j and c.v.hp > 0:
                c.strike(min(200, (c.v.maximum - c.v.hp) * 25 // 100))
            dead_all = sum(1 for t in c.b.teams for m in t.members if m.hp <= 0)
            c.heal(80 + 8 * dead_all)

    def on_cast_passive(self, c):
        if c.p.talent_id == 61:
            c.l['shuiwu_el'] = c.s.element

    def status_badges(self, game, side, slot, mem):
        out = []
        if game.spec[side][slot].awake and game.spec[side][slot].talent_id == 61:
            el = mem.get('local', {}).get('shuiwu_el')
            if el:
                out.append('水无常形 ' + el)
        return out
