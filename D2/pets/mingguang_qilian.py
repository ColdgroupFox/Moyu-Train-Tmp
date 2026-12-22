"""冥光绮涟 (pet_id=3390) — 水，无血脉。"""
from phases import restart_follow
from pets.base import PetPlugin, cleanse, reset, reset_all


class MingguangQilianPlugin(PetPlugin):
    name = '冥光绮涟'
    crest = ('水', '冥光', '冥光绮涟')
    talent_override = ('无血脉', 0)
    default_skills = (3863, 3864, 3865, 1912)
    skill_pool = (3863, 3864, 3865, 1912, 3324, 264)
    self_target_skills = frozenset({3863})
    repeat_skills = {1912: 2}

    skill_tips = {
        '重溟掠影': '净化回 50% 血，6 回合免控召阴雨：受任伤赋敌毒素并中毒（12 层禁回血），敌无法净化掉血异常且掉血异常伤+25%，自身降伤 30%~50%。',
        '飞缨破浪': '+1 魔攻删本回合 PP 回其他 1 PP，免疫后手异常赋 2 层毒素；任意天气增威，任意环境清场额外发动 1 回合固伤并强消敌正面。必中。',
        '毒素渗透': '按毒素回血/降魔防/低血 999 固伤；诅咒；敌有掉血异常威伤+50%回其他 1；未受伤使下只登场中毒；敌退场+1 速额外发动赋 4 层毒素。miss 无效。',
        '暗流鱼阵': '连发 3 回合：首回合致盲敌最近技能 3 次；每回合随机降强化并打固伤、删最近 1~2 PP。必中。',
        '瀚海重涛': '删本回合 3 PP；阴雨必中延 2 回合增威，其他场地减 2 回合回上回合 PP。',
        '毒菱陷阱': '使敌下只登场中毒（再使用改剧毒）。miss 无效。',
    }

    _DOTS = frozenset({'中毒', '剧毒', '寄生', '烧伤', '诅咒'})

    @staticmethod
    def _set_foe_dot_flags(game, owner_side, active):
        opp = 1 - owner_side
        for m in game.battle.teams[opp].members:
            if active:
                m.defence['no_cleanse_dot'] = True
                m.defence['dot_vuln_pct'] = 25
            else:
                m.defence.pop('no_cleanse_dot', None)
                m.defence.pop('dot_vuln_pct', None)

    def on_exit(self, game, side, exiting_slot, pet, mem):
        self._set_foe_dot_flags(game, side, False)

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'chongming_active':
            self._set_foe_dot_flags(game, side, False)

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        loc = mem.get('local', {})
        if loc.get('chongming_active', -1) >= game.turn and (main > 0 or fixed > 0):
            foe_front = game.battle.teams[1 - side].front
            has_dot = bool(self._DOTS & set(foe_front.ticks))
            red = 50 if has_dot else 30
            if main > 0:
                main = max(0, main * (100 - red) // 100)
            if fixed > 0:
                fixed = max(0, fixed * (100 - red) // 100)
        return main, fixed, cap

    def _grant_toxin(self, game, side, mem, amount, respect_turn_cap=True):
        if amount <= 0:
            return 0
        opp = 1 - side
        if game.battle.teams[opp].front.hp <= 0:
            return 0
        loc = mem.setdefault('local', {})
        add = amount
        if respect_turn_cap:
            cnt = loc.get('toxin_turn_cnt', 0) if loc.get('toxin_turn') == game.turn else 0
            add = min(add, max(0, 3 - cnt))
            if add <= 0:
                return 0
            loc['toxin_turn'] = game.turn
            loc['toxin_turn_cnt'] = cnt + add
        floc = game.info(opp)[1].setdefault('local', {})
        tox = min(12, floc.get('toxin', 0) + add)
        floc['toxin'] = tox
        if tox >= 12:
            floc['blocked'] = game.turn + 999
        return add

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem.get('local', {})
        if loc.get('chongming_active', -1) >= game.turn and result.get('output', 0) > 0:
            opp = 1 - side
            if game.battle.teams[opp].front.hp > 0:
                added = self._grant_toxin(game, side, mem, 1, respect_turn_cap=True)
                if added > 0:
                    game.apply_status(opp, '中毒', source=side)

    def on_immune_block(self, game, side, pet, mem, status):
        if mem.get('local', {}).get('feiying_imm_turn') == game.turn:
            self._grant_toxin(game, side, mem, 2, respect_turn_cap=True)

    def on_attack_params(self, cast):
        if cast.r.get('toxin_md_down', -1) >= cast.turn and cast.s.magic:
            return {'def_pct': 85}
        return {}

    def on_attack_scale(self, cast):
        if cast.key == 3865 and (self._DOTS & set(cast.v.ticks)):
            cast.scale = cast.scale * 150 // 100

    def on_check_certain(self, cast, certain):
        if cast.key == 3324 and cast.g.common_field() == '阴雨':
            return True
        return certain

    def on_skill(self, c, sid):
        if sid == 3863:
            cleanse(c.u)
            c.heal(c.u.maximum * 50 // 100)
            c.extend_sustain('immune', 6)
            c.field('阴雨', 6, True)
            c.sustain('chongming_active', 6)
            self._set_foe_dot_flags(c.g, c.i, True)
        elif sid == 3864:
            if c.follow:
                c.power = 0
                if c.v.hp > 0:
                    c.strike(min(120, (c.v.maximum - c.v.hp) * 25 // 100))
                reset(c.v, force=True)
                return
            c.u.change('魔攻', 1)
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                c.delete(min(6, c.q.skills[foe_sel].pp * 30 // 100), slots=[foe_sel])
            c.restore(1, exclude=c.k)
            c.extend_sustain('immune', 1)
            c.l['feiying_imm_turn'] = c.turn
            from rules28 import WEATHER, ENV
            cf = c.g.common_field()
            if cf in WEATHER:
                c.power += min(60, (c.v.maximum - c.v.hp) * 10 // 100)
            elif cf in ENV:
                from extensions214 import clear_board
                clear_board(c.g, '同类非锁定')
                restart_follow(c.l, c.k, 1)
        elif sid == 3865:
            if c.follow:
                self._grant_toxin(c.g, c.i, c.m, 4, respect_turn_cap=False)
                return
            tox = c.r.get('toxin', 0)
            c.power += 10 * tox
            if tox >= 1:
                if c.v.hp > 0:
                    c.strike(10 * tox)
                c.heal(10 * tox)
            if tox >= 6:
                c.r['toxin_md_down'] = c.turn + 2
            if tox >= 12 and c.v.hp * 5 <= c.v.maximum and c.v.hp > 0:
                c.strike(999)
            c.status('诅咒')
            if self._DOTS & set(c.v.ticks):
                c.restore(1, exclude=c.k)
            if c.g.hurt[c.i] == 0:
                c.d.next_status = '中毒'
            if c.g.switching[c.j]:
                c.u.change('速度', 1)
                restart_follow(c.l, c.k, 1)
        elif sid == 1912:
            if not c.follow and c.last is not None:
                c.n.setdefault('blind', {})[str(c.last)] = 3
            stats = ('攻击', '防御', '魔攻', '魔防', '速度', '命中', '闪避')
            if c.g.rng.randrange(2) == 0:
                for st in c.g.rng.sample(stats, 2):
                    c.v.change(st, -1, force=False)
            else:
                c.v.change(c.g.rng.choice(stats), -2, force=False)
            if c.v.hp > 0:
                c.strike(20 * (6 - c.v.stages.get('魔防', 0)))
            if c.last is not None:
                del_n = 2 if c.q.skills[c.last].category != '变化' else 1
                c.delete(del_n, slots=[c.last])
        elif sid == 3324:
            foe_sel = c.g.selected[c.j]
            if foe_sel is not None:
                c.delete(3, slots=[foe_sel])
            cf = c.g.common_field()
            if cf == '阴雨':
                from extensions214 import adjust_board
                adjust_board(c.g, '天气', 2)
                c.power += min(60, 10 * c.g.board.sides[c.i].left)
            elif cf and cf != '锁定':
                from extensions214 import adjust_board
                kind = '天气' if c.g.fields.weather.active else '环境'
                adjust_board(c.g, kind, -2)
                rem = c.g.board.sides[c.i].left
                prev = c.l.get('previous_cast')
                if prev is not None and rem > 0:
                    c.restore(min(2, rem), slots=[prev])
        elif sid == 264:
            c.d.next_status = '剧毒' if c.d.next_status == '中毒' else '中毒'
        else:
            super().on_skill(c, sid)

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        tox = game.memory[foe_side][foe_slot].get('local', {}).get('toxin', 0)
        return [f'毒素 {tox}'] if tox > 0 else []
