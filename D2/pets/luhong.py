"""潞虹（3130）宠物插件（血脉：6 激流）。"""
from extensions214 import clear_board
from phases import remaining_sustain
from segments import segment
from pets.base import PetPlugin, cleanse


class LuhongPlugin(PetPlugin):
    name = '潞虹'
    default_skills = (3162, 3163, 3164, 1451)
    skill_pool = (3162, 3163, 3164, 1451, 405, 1310, 1357)
    self_target_skills = frozenset({3162})
    crest = ('#4da6ff', '#1b4f9c', 'M24 6c-8 10-12 17-12 23a12 12 0 0 0 24 0c0-6-4-13-12-23z')
    skill_tips = {
        '云起雪飞': '净化回 200+10% 敌存活已损总和（上限 500），清并锁无天气 2 回合；6 回合免控免负、降威力伤 40+80% 最近受固伤、主动用变化技+1 魔攻（上限 3 级，梦境再回 30% 已损）。',
        '乌夜啼': '提升 5% 敌存活已损总和威力（上限 140）；威力后自身受 20% 基础魔攻固伤（留 1 血）并为敌当前精力最低存活队友（靠左优先）回等量血。必中。',
        '幽兰': '删全技 1 PP；双方各受 20% 基础魔攻固伤（仅自身留 1 血）并为我方精力最低存活队友回等量血；召梦境 2 回合，失败再删全 1 并回其他 1 PP。必中。',
        '反间': '为对手回血后对其场下造成波及伤害。miss 无效。',
        '催眠': '催眠对手。miss 无效。',
        '迷之微笑': '依已损与异常负面造成固伤并净化自身。必中。',
        '恩怨': '先手按敌现血、后手按己已损追加固伤。miss 无效。',
    }

    def on_attack_scale(self, cast):
        if cast.p.awake and cast.p.talent_id == 6 and cast.s.element == '水':
            cast.scale = cast.scale * 125 // 100

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem.get('local', {})
        if remaining_sustain(loc, 'yunqi', game.turn) > 0 and main > 0:
            red = 40 + loc.get('last_fixed_taken', 0) * 80 // 100
            main = max(0, main - red)
        return main, fixed, cap

    def on_segment_post(self, game, side, defender, mem, result):
        if result.get('fixed_output', 0) > 0:
            mem.setdefault('local', {})['last_fixed_taken'] = result['fixed_output']

    def on_cast_after(self, cast):
        if not cast.follow and cast.s.category == '变化' and remaining_sustain(cast.l, 'yunqi', cast.turn) > 0:
            if cast.l.get('yunqi_set_turn') != cast.turn:
                if cast.u.stages.get('魔攻', 0) < 3:
                    cast.u.change('魔攻', 1)
                if cast.g.common_field() == '梦境':
                    cast.heal((cast.u.maximum - cast.u.hp) * 30 // 100)
        if cast.l.pop('wuyeti_after', False):
            amt = cast.p.magic * 20 // 100
            if amt > 0:
                loss = min(amt, max(0, cast.u.hp - 1))
                if loss > 0:
                    segment(cast.g, cast.i, loss, source=cast.i, enemy_skill=False)
                bench_alive = [(idx, cast.d.members[idx]) for idx in cast.d.bench()]
                if bench_alive:
                    _, tgt = min(bench_alive, key=lambda item: (item[1].hp, item[0]))
                    tgt.heal(amt)

    def skill_3162(self, c):
        cleanse(c.u)
        foe_lost = sum(m.maximum - m.hp for m in c.d.members if m.hp > 0)
        c.heal(min(500, 200 + foe_lost * 10 // 100))
        clear_board(c.g, '无条件')
        c.field('锁定', 2)
        c.extend_sustain('immune', 6)
        c.sustain('negative', 6)
        c.u.immune_down = True
        c.sustain('yunqi', 6)
        c.l['yunqi_set_turn'] = c.turn

    def skill_3163(self, c):
        foe_lost = sum(m.maximum - m.hp for m in c.d.members if m.hp > 0)
        c.power += min(140, foe_lost * 5 // 100)
        c.l['wuyeti_after'] = True

    def skill_3164(self, c):
        c.delete(1)
        amt = c.p.magic * 20 // 100
        if amt > 0:
            own_loss = min(amt, max(0, c.u.hp - 1))
            if own_loss > 0:
                segment(c.g, c.i, own_loss, source=c.i, enemy_skill=False)
            c.strike(amt)
            bench_alive = [
                (idx, m) for idx, m in enumerate(c.a.members)
                if idx != c.a.active and m.hp > 0
            ]
            if bench_alive:
                _, tgt = min(bench_alive, key=lambda item: (item[1].hp, item[0]))
                tgt.heal(amt)
        if not c.field('梦境', 2, True):
            c.delete(1)
            c.restore(1, exclude=c.k)
