"""光之雪莉插件（无血脉）。"""
from audit import STATS
from extensions214 import clear_board
from pets.base import PetPlugin, cleanse


class LightShellyPlugin(PetPlugin):
    name = '光之雪莉'
    talent_override = ('无血脉', 0)
    default_skills = (1748, 1749, 1750, 1751)
    skill_pool = (1748, 1749, 1750, 1751, 1097, 1042, 1525)
    self_target_skills = frozenset({1748, 1749, 1750, 1097})
    supplemental_skills = frozenset({1097, 1042, 1525})
    # 开场实际配招和本地 spirit_skills.json。
    extra_skill_meta = {
        1525: dict(skill='破魔圣光箭',pp_max=20,priority=9,power=120,damage_type=1,
                   attack_type=2,kind='光系物理',hit_hints='必中'),
        1097: dict(skill='光之守护',pp_max=5,priority=15,power=0,damage_type=3,
                   attack_type=1,kind='光系变化',hit_hints='自身'),
        1042: dict(skill='极光十字',pp_max=5,priority=8,power=120,damage_type=2,
                   attack_type=1,kind='光系魔法',hit_hints='常规'),
    }
    innate_immunities = frozenset({'恐惧', '诅咒'})
    crest = (
        '#fff099',
        '#cc8814',
        'M24 5 29 17 42 18 32 26 35 39 24 32 13 39 16 26 6 18 19 17Z',
    )
    skill_tips = {
        '光之守护': '5 回合内免疫异常。',
        '极光十字': '造成光系魔法伤害，命中时尝试迷惑对手。',
        '希望之光': '净化，5 回合免控免负；首回合按亲密度回复自身及存活队友精力。',
        '柔如彩虹': '有天气环境则清场删敌全技 2 PP，否则回其他技 1 PP；4 回合内每次受任意伤不超过 150 点。',
        '圣光祝福': '5 回合内全队威力伤害按亲密度提升（换下延续至战斗结束）；若精力≤25%（向下取整）强置双方全队未锁强化（含暴击，不穿锁）并永久锁强。',
        '永恒思念': '若亲密度为 100 则追加 50% 威力伤害的固伤。miss 无效。',
    }

    @staticmethod
    def _intimacy(mem):
        return mem.get('intimacy', 100)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'shengguang_atk_timer':
            sg = mem.get('shengguang_atk')
            if sg and not sg.get('perm'):
                mem.pop('shengguang_atk', None)
                from team_auras import update
                update(game, side, game.battle.teams[side].active, 'atk', '光之雪莉:圣光祝福', expired=True)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        sg = mem.get('shengguang_atk')
        if sg and not sg.get('perm') and mem.get('local', {}).get('shengguang_atk_timer', -1) >= game.turn:
            sg['perm'] = True
        for team in game.battle.teams:
            for item in team.stage_locks.values():
                if item.get('source') == 'shengguang' and item.get('left') is not None:
                    item['left'] = None

    def on_team_attack_scale(self, game, side, slot, mem, atk_pet, def_pet, skill):
        sg = mem.get('shengguang_atk')
        if sg and (sg.get('perm') or mem.get('local', {}).get('shengguang_atk_timer', -1) >= game.turn):
            return 100 + sg['pct']
        return 100

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if mem.get('local', {}).get('rouru_cap', -1) >= game.turn:
            cap = 150 if cap is None else min(cap, 150)
        return n, cap

    def skill_1097(self, c):
        c.extend_sustain('immune', 5)

    def skill_1042(self, c):
        if c.i != c.j:
            c.status('迷惑')

    def skill_1748(self, c):
        cleanse(c.u)
        c.extend_sustain('immune', 5)
        c.extend_sustain('negative', 5)
        c.u.immune_down = True
        if not c.follow:
            im = self._intimacy(c.m)
            c.heal(c.u.maximum * (300 + 5 * im) // 1000)
            for idx in c.a.bench():
                mate = c.a.members[idx]
                mate.heal(mate.maximum * (100 + im) // 1000)

    def skill_1749(self, c):
        if clear_board(c.g, '同类非锁定'):
            if c.i != c.j:
                c.delete(2)
        else:
            c.restore(1, exclude=c.k)
        c.sustain('rouru_cap', 4)

    def skill_1750(self, c):
        im = self._intimacy(c.m)
        pct = im * 2 // 10
        if pct > 0:
            from team_auras import grant
            permanent = c.m.get('shengguang_atk', {}).get('perm', False)
            c.m['shengguang_atk'] = {'pct': pct, 'perm': permanent}
            c.sustain('shengguang_atk_timer', 5)
            grant(c, 'atk', '光之雪莉:圣光祝福')
        if c.u.hp <= c.u.maximum * 25 // 100:
            opp_loc = c.g.info(1 - c.i)[1]['local']
            bounced = (not c.first and opp_loc.get('bounce', -1) >= c.turn)
            targets = [c.a] if bounced else list(c.b.teams)
            for team in targets:
                for m in team.members:
                    if m.hp > 0:
                        for k in list(m.stages):
                            if not (m.locked or k in m.locks or k in m.holy_locks):
                                m.change(k, mode='reset', force=True, bypass_lock=False, rule='圣光祝福')
                        m.critical = 0
                for k in STATS:
                    team.lock_stage(k, holy=True, duration=None, source='shengguang')

    def on_cast_after(self, c):
        if c.key == 1751 and self._intimacy(c.m) == 100 and c.i != c.j and c.output > 0 and c.v.hp > 0:
            c.strike(c.output * 50 // 100)

    def status_badges(self, game, side, slot, mem):
        out = []
        loc = mem.get('local', {})
        if loc.get('rouru_cap', -1) >= game.turn:
            out.append('柔如限伤')
        sg = game.memory[side][slot].get('shengguang_atk')
        if sg and (sg.get('perm') or loc.get('shengguang_atk_timer', -1) >= game.turn):
            out.append('圣光祝福')
        return out
