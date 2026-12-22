"""渚雷 (pet_id=3139) — 水/恶魔，双血脉：勇猛 (2) / 聚水成涛 (63)。"""
from dataclasses import replace
from pets.base import PetPlugin, cleanse, reset
import damage_core
import rules215 as fx


class ZhuleiPlugin(PetPlugin):
    name = '渚雷'
    crest = ('水', '恶魔', '水涛')
    default_skills = (3180, 3183, 3181, 3182)
    skill_pool = default_skills
    default_talent = 63
    self_target_skills = frozenset({3180})
    protected_skills = frozenset({3183})
    repeat_skills = {3181: 1}

    skill_tips = {
        '净水有生': '净化回 60% 血，召阴雨 6 回合；6 回合免控且首次受任意伤害后，后续每次受伤不超过 120 点。',
        '灯引日换': '净化并 4 回合免控；按使用后 PP 与净化项数造多段固伤（最多 3 段，50~100）并按实际段数回血，按使用后 PP 区间回复其他技能 PP，最后将本技 PP 置 1（其余全空置 0）。必中且 PP 免疫删除。',
        '逆流': '连发 2 回合：首回合威力后追水属性物理公式固伤（按灯引日换已损 PP 增威）并吸敌最高血场下 20% 血；末回合按本技 PP（≤2 回 2，3~6 回 1）回灯引日换 PP、删敌全技 2 PP 且血月下必暴。miss 无效。',
        '涟煞水刃': '按灯引日换 PP 增威（上限 60），每次上场非首次使用回 70 血，冰冻删最近 3 PP 并波及；先手+1 物攻并降敌后手任意伤，后手强制重置敌正面强化。必中。',
    }

    @staticmethod
    def _dengyin_pp(c):
        for idx, s in enumerate(c.p.skills):
            if s.sid == 3183:
                return c.own[idx]
        return 0

    @staticmethod
    def _dengyin_lost_pp(c):
        for idx, s in enumerate(c.p.skills):
            if s.sid == 3183:
                return max(0, s.pp - c.own[idx])
        return 0

    def on_attack_params(self, cast):
        if cast.p.awake and cast.p.talent_id == 2 and not cast.s.magic:
            return {'atk_flat': 30}
        return {}

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if loc.get('jingshui_active', -1) >= game.turn:
            if loc.get('jingshui_hit_once'):
                cap = 120 if cap is None else min(cap, 120)
        lr = loc.get('liansha_red')
        if lr and lr[1] == game.turn and getattr(game, '_segment_enemy', False) and getattr(game, 'first', None) == side:
            n = max(0, n - lr[0])
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.get('local', {})
        if loc.get('jingshui_active', -1) >= game.turn and result.get('output', 0) > 0:
            loc['jingshui_hit_once'] = True
        if defender.awake and defender.talent_id == 63 and 0 < result.get('output', 0) <= 40:
            for idx, s in enumerate(defender.skills):
                if s.sid == 3183:
                    game.change_pp(side, 1, slots=[idx], allow_protected=True)

    def on_check_certain(self, cast, certain):
        if cast.key == 3181 and cast.follow:
            return True
        return certain

    def on_cast_miss(self, c):
        if c.key == 3181 and not c.follow:
            c.l['follow'] = [x for x in c.l.get('follow', []) if x != c.k]

    def on_strike_post(self, c, result, power):
        if not c.p.awake or c.p.talent_id != 63 or c.l.get('_zhulei_first_dmg_turn') == c.turn:
            return
        if result.get('output', 0) <= 0:
            return
        c.l['_zhulei_first_dmg_turn'] = c.turn
        if power:
            c.l['shuitao'] = min(5, c.l.get('shuitao', 0) + 1)
            if c.g.common_field() != '阴雨':
                c.field('血月', 3)
        else:
            st = c.l.pop('shuitao', 0)
            c.u.shield += 50 + 25 * st

    def on_skill(self, c, sid):
        if sid == 3180:
            cleanse(c.u)
            c.heal(c.u.maximum * 60 // 100)
            c.field('阴雨', 6, True)
            c.extend_sustain('immune', 6)
            c.sustain('jingshui_active', 6)
            c.l['jingshui_hit_once'] = False
        elif sid == 3183:
            post_pp = c.own[c.k]
            bad_cnt = len(c.u.ticks) + sum(1 for v in c.u.stages.values() if v < 0)
            cleanse(c.u)
            c.extend_sustain('immune', 4)
            segs = min(3, 1 + post_pp + bad_cnt)
            dmg = max(50, min(100, (c.u.maximum - c.u.hp) * 30 // 100))
            dealt = 0
            for _ in range(segs):
                if c.v.hp > 0:
                    c.strike(dmg)
                    dealt += 1
            if dealt > 0:
                c.heal(50 * dealt)
            others = [idx for idx in range(len(c.p.skills)) if idx != c.k]
            if post_pp >= 5:
                c.restore(2, slots=others)
            elif post_pp >= 3:
                chosen = sorted(others, key=lambda idx: (c.p.skills[idx].priority, idx))[:2]
                c.restore(2, slots=chosen)
            elif post_pp >= 1:
                if others:
                    chosen = [min(others, key=lambda idx: (c.p.skills[idx].priority, idx))]
                    c.restore(2, slots=chosen)
            other_empty = all(c.own[idx] <= 0 for idx in range(len(c.own)) if idx != c.k)
            target_pp = 0 if other_empty else 1
            cur_pp = c.own[c.k]
            if cur_pp != target_pp:
                c.g.change_pp(c.i, target_pp - cur_pp, slots=[c.k], allow_protected=True)
        elif sid == 3181:
            if c.follow:
                own_pp = c.own[c.k]
                add_pp = 2 if own_pp <= 2 else (1 if own_pp <= 6 else 0)
                if add_pp:
                    for idx, s in enumerate(c.p.skills):
                        if s.sid == 3183:
                            c.g.change_pp(c.i, add_pp, slots=[idx], allow_protected=True)
                c.delete(2)
                if c.g.common_field() == '血月':
                    c.out['force_crit'] = True
        elif sid == 3182:
            c.power += min(60, 20 * self._dengyin_pp(c))
            if c.l.get('liansha_used_this_entry'):
                c.heal(70)
            else:
                c.l['liansha_used_this_entry'] = True
            c.status('冰冻')
            if c.last is not None:
                c.delete(3, slots=[c.last])
            c.splash(15 * len(c.d.bench()))
            if c.first:
                if c.u.stages.get('攻击', 0) < 2:
                    c.u.change('攻击', 1)
                c.l['liansha_red'] = [min(200, c.v.maximum * 10 // 100), c.turn]
            else:
                reset(c.v, force=True)

    def on_cast_after(self, c):
        if c.key == 3181 and not c.follow and c.v.hp > 0:
            pwr = 20 + 10 * self._dengyin_lost_pp(c)
            water_sk = replace(c.s, element='水', magic=False)
            mult = fx.skill_affinity(c.u, c.v, water_sk, c.g.common_field()).multiplier
            stats = damage_core.inputs(water_sk, c.p, c.q, c.u, c.v, use_magic=False)
            raw = damage_core.formula(water_sk, c.p.level, pwr, stats, mult, 100)['result']
            c.strike(raw, skill_element='水')
            bench_foe = c.d.bench()
            if bench_foe:
                tgt = max(bench_foe, key=lambda idx: (c.d.members[idx].hp, -idx))
                mate = c.d.members[tgt]
                lost = mate.lose(min(max(0, mate.hp - 1), mate.maximum * 20 // 100))
                bench_own = c.a.bench()
                if bench_own and lost > 0:
                    own_tgt = min(bench_own, key=lambda idx: (c.a.members[idx].hp, idx))
                    c.a.members[own_tgt].heal(lost)

    def status_badges(self, game, side, slot, mem):
        st = mem.get('local', {}).get('shuitao', 0)
        return [f'水涛 {st}'] if st > 0 else []
