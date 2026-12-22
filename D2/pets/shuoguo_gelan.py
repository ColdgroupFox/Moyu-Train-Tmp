"""硕果格兰（3171）宠物插件。"""
from math import ceil
from pets.base import PetPlugin, cleanse, positive, reset


class ShuoguoGelanPlugin(PetPlugin):
    name = '硕果格兰'
    default_skills = (3263, 3264, 3265, 3266)
    skill_pool = (3263, 3264, 3265, 3266, 2906)
    crest = ('#38b55d', '#1b6f36', 'M24 6c8 6 12 12 12 20 0 8-6 14-12 14s-12-6-12-14c0-8 4-14 12-20z')
    skill_tips = {
        '春水淙淙': '净化回 400 血，免疫异常 6 回合，受威伤减 50+最近固伤（上限 150），阵亡强置敌双攻 -2；上回合用冰技追固伤否则自伤 20%。必中。',
        '夏木阴阴': '威力后回队友 30% 威伤；召芬芳 5 回合（失败随机置换天气）；寄生并令 5 回合内敌换宠也被寄生；上回合用水技追固伤否则自伤 20%。miss 无效。',
        '秋月朗朗': '删全技 1 PP 回 180 血，重置除魔攻外正面强化魔攻；敌用本系技追固伤否则删非本系技 1 PP；上回合用草技追固伤否则自伤 20%。必中。',
        '冬雪霏霏': '净化并冰冻（净化成功回本技 1 PP）；删最近 3 PP 回他技 1 PP；血 >=50% 波及 30% 否则获 50% 盾；上回合用光技追固伤否则自伤 20%。',
        '乱花迷眼': '+1 魔攻（上限 3）召芬芳 5 回合（失败且魔攻 <=1 额外 +1 物攻）；敌无异常负面回他技 1 PP，否则随机转换敌异常与负面。miss 无效。',
    }

    def is_immune(self, game, side, pet, mem, status):
        if not pet.awake:
            return False
        elem_cnt = len({s.element for s in pet.skills})
        order = ('恐惧', '冰冻', '睡眠', '迷惑')
        return status in order[:elem_cnt]

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if loc.get('chunshui', -1) >= game.turn and getattr(game, '_segment_power', False) and n > 0:
            red = min(150, 50 + loc.get('last_fixed_taken', 0))
            n = max(1, n - red)
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        if result.get('fixed_loss', 0) > 0:
            mem['local']['last_fixed_taken'] = result['fixed_loss']

    def on_exit(self, game, side, exiting_slot, pet, mem):
        if mem.get('local', {}).get('xiamu_parasite', -1) >= game.turn:
            opp_team = game.battle.teams[1 - side]
            if opp_team.next_status == '寄生':
                opp_team.next_status = ''

    def on_ko(self, game, side, slot, pet, mem, emit):
        if mem['local'].get('chunshui', -1) >= game.turn:
            foe_front = game.battle.teams[1 - side].front
            if foe_front.hp > 0:
                for k in ('攻击', '魔攻'):
                    cur = foe_front.stages.get(k, 0)
                    if cur != -2:
                        foe_front.change(k, -2 - cur, force=True, bypass_lock=True)
        if mem['local'].get('xiamu_parasite', -1) >= game.turn:
            opp_team = game.battle.teams[1 - side]
            if opp_team.next_status == '寄生':
                opp_team.next_status = ''

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'xiamu_parasite':
            opp_team = game.battle.teams[1 - side]
            if opp_team.next_status == '寄生':
                opp_team.next_status = ''

    def _season_link(self, c, req_elem, atk_elem):
        prev_idx = c.l.get('previous_cast')
        if c.i != c.j and prev_idx is not None and c.p.skills[prev_idx].element == req_elem:
            from affinity import calculate
            aff = calculate(atk_elem, c.v.types)
            dmg = max(1, int(80 * c.p.magic // max(1, c.q.resist) * 84 // 100 * aff.multiplier))
            if c.v.hp > 0:
                c.strike(dmg)
        elif prev_idx is None or c.p.skills[prev_idx].element != req_elem:
            c.l['season_self_hurt'] = True

    def skill_3263(self, c):
        cleanse(c.u)
        c.heal(400)
        c.extend_sustain('immune', 6)
        c.sustain('chunshui', 6)
        self._season_link(c, '冰', '冰')

    def skill_3264(self, c):
        c.l['xiamu_heal'] = True
        if not c.field('芬芳', 5, False):
            w = c.g.fields.weather
            if w.active:
                c.field(c.g.rng.choice(('阴雨', '曙光', '冰雹')), w.rounds, True)
        if c.i != c.j:
            c.status('寄生')
            c.d.next_status = '寄生'
            c.sustain('xiamu_parasite', 5)
        self._season_link(c, '水', '水')

    def skill_3265(self, c):
        if c.i != c.j:
            c.delete(1)
        c.heal(180)
        rst = 0
        for k, v in list(positive(c.u).items()):
            if k != '魔攻':
                row = c.u.change(k, mode='reset', force=True)
                rst += abs(row['old'] - row['new'])
        gain = ceil(rst * 0.5) + 1
        cur_ma = c.u.stages.get('魔攻', 0)
        if cur_ma < 3:
            c.u.change('魔攻', min(3 - cur_ma, gain))
        if c.i != c.j:
            foe_main = c.q.types[0] if c.q.types else ''
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None and c.q.skills[foe_sel].element == foe_main:
                cnt = sum(1 for sk in c.q.skills if sk.element == foe_main)
                c.strike(25 * cnt)
            else:
                other_slots = [idx for idx, sk in enumerate(c.q.skills) if sk.element != foe_main]
                if other_slots:
                    c.delete(1, other_slots)
        self._season_link(c, '草', '草')

    def skill_3266(self, c):
        bt = len(c.u.ticks)
        bn = sum(1 for v in c.u.stages.values() if v < 0)
        cleanse(c.u)
        if len(c.u.ticks) < bt or sum(1 for v in c.u.stages.values() if v < 0) < bn:
            c.restore(1, slots=[c.k])
        if c.i != c.j:
            c.status('冰冻')
            if c.last is not None:
                c.delete(3, [c.last])
        c.restore(1, exclude=c.k)
        c.l['dongxue_after'] = True
        self._season_link(c, '光', '光')

    def skill_2906(self, c):
        if c.u.stages.get('魔攻', 0) < 3:
            c.u.change('魔攻', 1)
        if not c.field('芬芳', 5, False) and c.u.stages.get('魔攻', 0) <= 1:
            c.u.change('攻击', 1)
        if c.i != c.j:
            if not c.v.ticks and not any(v < 0 for v in c.v.stages.values()):
                c.restore(1, exclude=c.k)
            else:
                candidates = [('status', st) for st in c.v.ticks] + [
                    ('neg', k) for k, v in c.v.stages.items() if v < 0
                ]
                if candidates:
                    kind, key = c.g.rng.choice(candidates)
                    if kind == 'status':
                        if key == '睡眠':
                            c.v.deep_sleep = False
                        c.v.ticks.pop(key, None)
                        from status_core import KNOWN
                        choices = [k for k in KNOWN if k != key and k not in c.v.ticks]
                        if choices:
                            c.g.apply_status(c.j, c.g.rng.choice(choices), source=c.i)
                    else:
                        lv = c.v.stages[key]
                        c.v.change(key, mode='reset', force=True)
                        all_stats = ('攻击', '防御', '魔攻', '魔防', '速度', '命中', '闪避')
                        new_k = c.g.rng.choice([k for k in all_stats if k != key])
                        c.v.change(new_k, lv, force=True)

    def on_cast_after(self, cast):
        if cast.l.pop('xiamu_heal', False) and cast.output > 0:
            amt = cast.output * 30 // 100
            for idx in cast.a.bench():
                cast.a.members[idx].heal(amt)
        if cast.l.pop('dongxue_after', False) and cast.output > 0:
            if cast.u.hp * 2 >= cast.u.maximum:
                if cast.i != cast.j:
                    cast.splash(cast.output * 30 // 100)
            else:
                cast.u.shield = min(200, cast.output * 50 // 100)
        if cast.l.pop('season_self_hurt', False) and cast.output > 0 and cast.u.hp > 0:
            from segments import segment
            res = segment(cast.g, cast.i, min(150, cast.output * 20 // 100), source=cast.i, enemy_skill=False)
            if res.get('output'):
                cast.g.recover(False, cast.i)

    def status_badges(self, game, side, slot, mem):
        badges = []
        if mem.get('local', {}).get('chunshui', -1) >= game.turn:
            badges.append('免疫异常')
        return badges
