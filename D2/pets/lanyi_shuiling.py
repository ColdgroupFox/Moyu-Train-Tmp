"""蓝漪水灵（2631）宠物插件与水灵通用基类。"""
from rules28 import project
from pets.base import PetPlugin, cleanse, reset


class _ShuilingBase(PetPlugin):
    talent_override = (0, '')
    innate_immunities = frozenset({'睡眠', '麻醉', '迷惑', '束缚', '寄生'})
    store_sid = 2096
    charge_sids = (2097, 2098, 2099)

    def _store_slot(self, pet):
        for idx, s in enumerate(pet.skills):
            if s.sid == self.store_sid:
                return idx
        return None

    def _store_layers(self, c):
        slot = self._store_slot(c.p)
        return c.own[slot] if slot is not None else 0

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if mem.get('local', {}).get('shuiling_cap', -1) >= game.turn:
            front = game.battle.teams[side].front
            cval = front.maximum * 30 // 100
            cap = cval if cap is None else min(cap, cval)
        return main, fixed, cap

    def on_cast_after(self, cast):
        if cast.u.hp > 0:
            if cast.l.pop('shuiling_sleep_after', False):
                cast.u.change('魔攻', 1)
                cast.u.change('速度', 1)
                slot = self._store_slot(cast.p)
                if slot is not None:
                    cast.g.change_pp(cast.i, 4, slots=[slot], allow_protected=True)
                cast.extend_sustain('immune', 3)
            if not cast.follow and cast.key in self.charge_sids:
                slot = self._store_slot(cast.p)
                if slot is not None:
                    cast.g.change_pp(cast.i, 1, slots=[slot], allow_protected=True)

    def status_badges(self, game, side, slot, mem):
        pet = game.spec[side][slot]
        st_slot = self._store_slot(pet)
        if st_slot is not None:
            return [f'储能 {game.pp[side][slot][st_slot]}']
        return []

    def _do_store(self, c):
        slot = self._store_slot(c.p)
        if slot is not None:
            before_pp = c.l.get('last_pay_before', c.own[slot] + 1)
            layers = max(0, min(4, before_pp - int(bool(c.l.get('last_pay_extra')))))
        else:
            layers = 0
        cleanse(c.u)
        c.field('星云', 6, True)
        c.extend_sustain('immune', 4)
        c.sustain('shuiling_cap', 4)
        c.u.change('魔攻', layers // 2)
        c.heal(c.u.maximum * (20 + 10 * layers) // 100)
        if layers >= 3:
            c.restore(1, exclude=c.k)
        if slot is not None and c.own[slot] > 0:
            c.g.change_pp(c.i, -c.own[slot], slots=[slot], allow_protected=True)

    def _do_heal_splash(self, c):
        layers = self._store_layers(c)
        if c.i != c.j:
            c.splash(c.u.maximum * max(0, 20 - 4 * layers) // 100)
        c.heal(c.u.maximum * 25 // 100)
        base = c.u.maximum * max(0, 40 - 5 * layers) // 100
        if c.g.hurt[c.i] == 0:
            base = base * 150 // 100
        if base > 0:
            for idx, m in enumerate(c.a.members):
                if idx != c.a.active and m.hp > 0:
                    m.heal(base)
        if layers == 0:
            c.restore(1, exclude=c.k)
            slot = self._store_slot(c.p)
            if slot is not None:
                c.g.change_pp(c.i, 1, slots=[slot], allow_protected=True)

    def _do_sleep_expel(self, c):
        if c.i == c.j:
            return
        layers = self._store_layers(c)
        c.delete(1 + layers // 2)
        was_sleep = '睡眠' in c.v.ticks
        res = c.status('睡眠')
        if res == '免疫':
            reset(c.v, force=False)
            c.strike(c.v.maximum * (10 + 5 * layers) // 100)
        elif not was_sleep and res in ('已记录', '已刷新'):
            c.u.change('魔攻', 1)
            c.u.change('速度', 1)
        if was_sleep:
            c.b.expel(c.i, c.j)

    def _do_rain_hit(self, c):
        layers = self._store_layers(c)
        c.power += 25 * layers + 50 * max(0, c.u.stages.get('速度', 0))
        c.field('阴雨', 6, True)
        foe_front = c.b.teams[1 - c.i].front
        if layers == 0 and (set(foe_front.types) & {'电', '草', '龙'}):
            old_board = c.g.board
            cleared = False
            for idx in (0, 1):
                f = c.g.board.sides[idx]
                if f.kind in ('天气', '环境') and f.name not in ('阴雨', '星云'):
                    c.g.board = c.g.board.clear('无条件', idx)
                    c.g.expired = c.g.expired.clear('无条件', idx)
                    cleared = True
            if cleared:
                c.g.fields = project(c.g.board)
                from extensions214 import notify_board_change
                notify_board_change(c.g, old_board, 'clear')
        if c.i != c.j and '睡眠' in c.v.ticks:
            c.l['shuiling_sleep_after'] = True


class LanyiShuilingPlugin(_ShuilingBase):
    name = '蓝漪水灵'
    store_sid = 2096
    charge_sids = (2097, 2098, 2099)
    default_skills = (2096, 2097, 2098, 2099)
    skill_pool = (2096, 2097, 2098, 2099)
    self_target_skills = frozenset({2096})
    protected_skills = frozenset({2096})
    own_restore_exception_skills = frozenset({2096})
    crest = ('#56ccf2', '#2f80ed', 'M24 6c-7 10-12 17-12 24a12 12 0 0 0 24 0c0-7-5-14-12-24z')
    skill_tips = {
        '雪浪琼觞': '净化召星云 6 回合，4 回合免控且每次受伤<=30%；依储能层数+魔攻、回血、>=3 层回其他 1 PP 并清空储能。',
        '涸泽引泉': '依储能对敌场下波及、回己 25% 血与队友精力（未受伤+50%）；0 层额外回其他技与 1 层储能。必中。',
        '沉璧翠微': '依储能删敌全技 PP；催眠（免疫非强重置并追固伤，成功+1 魔攻速度）；已睡眠则驱逐对手。必中。',
        '水镜青云': '依储能与正面速度增威，召阴雨 6 回合；敌已睡眠则+1 魔攻速度、回满储能并免控 3 回合。必中。',
    }

    def skill_2096(self, c):
        self._do_store(c)

    def skill_2097(self, c):
        self._do_heal_splash(c)

    def skill_2098(self, c):
        self._do_sleep_expel(c)

    def skill_2099(self, c):
        self._do_rain_hit(c)
