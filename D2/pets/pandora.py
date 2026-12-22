"""厄影潘多拉插件。"""
from audit import STATS
from mechanics import boosted
from phases import restart_follow
import rules215 as fx
from pets.base import PetPlugin, positive, cleanse


class PandoraPlugin(PetPlugin):
    name = '厄影潘多拉'
    default_skills = (3910, 3912, 3914, 1452)
    skill_pool = (3910, 3911, 3912, 3913, 3914, 1452, 1632)
    self_target_skills = frozenset({3910, 1632})
    repeat_skills = {3911: 2, 3913: 1}
    crest = (
        '#9f7bea',
        '#403182',
        'M8 15 17 19 22 6 28 19 42 10 39 30 31 39 23 34 16 39 9 30Z M13 24 22 26 19 31Z M28 26 37 23 31 31Z',
    )
    skill_tips = {
        '魔能初现': '净化并回复一半最大精力，召唤乐园，获得异常免疫、固伤与虫/神系威力减免。被动：受暴击减半且自身不概率暴击、持魔能免负面、相邻免控、厄影替死。',
        '湮沦暗涌': '连续 3 回合。首回合耗相邻 40 血给敌回血并降疗 2 回合，低血额外删敌 2 PP 回自身 2 PP；后续固伤吸血，末回合降相邻闪避、回厄影血并加 1 魔能。',
        '缚影漩涡': '迷惑并删除最近技能 PP。对手有正面强化时提升威力并尝试重置强化。',
        '欢愉藏锋': '至少 2 回合。首回合诅咒并按相邻已损增威；相邻 >1 血则追固伤耗血波及，否则回血并额外 1 回合；有阵亡厄影加魔攻、魔能与下次增威。',
        '魇梦哀歌': '敌方全技能减 PP，恢复自身其他技能 PP。相邻队友的负面强化会改变后续效果。',
        '内讧': '敌方全体每项正面强化增加 50 威力，最多增加 400。',
    }

    @staticmethod
    def _has_moneng(pet):
        return any(s.sid == 3910 for s in pet.skills)

    def _sync_mana_immune(self, game, side, pet, mem):
        if not self._has_moneng(pet):
            return
        front = game.battle.teams[side].front
        if mem.get('mana', 0) > 0:
            front.immune_down = True
        elif mem.get('local', {}).get('negative', -1) < game.turn:
            front.immune_down = False

    def on_enter_always(self, game, side, old, turn):
        pet, mem = game.info(side)
        self._sync_mana_immune(game, side, pet, mem)

    def on_ally_enter(self, game, side, ally_slot, active_slot, old, turn):
        a = game.battle.teams[side]
        if (
            game.spec[side][ally_slot].awake
            and abs(ally_slot - active_slot) == 1
            and a.members[ally_slot].hp
            and any(v < 0 for v in a.front.stages.values())
        ):
            a.front.cleanse_down(force=True)
            game.charge(game.memory[side][ally_slot])

    def on_round_prepare(self, game, side, pet, mem):
        self._sync_mana_immune(game, side, pet, mem)

    def on_round_end_team(self, game, side, old):
        t = game.battle.teams[side]
        if not t.members[old].hp and game.memory[side][old].get('shadow'):
            for k, q in enumerate(game.spec[side]):
                if q.awake and q.name == self.name and t.members[k].hp:
                    game.charge(game.memory[side][k])
                    t.members[k].change('魔攻', 1)

    def priority_bonus(self, game, side, pet, mem, skill):
        return 1 if pet.awake and skill.category != '变化' and mem.get('mana') else 0

    def is_skill_immune(self, game, side, pet, mem, status):
        if not self._has_moneng(pet):
            return False
        t = game.battle.teams[side]
        return any(abs(x - t.active) == 1 for x in t.bench())

    def no_random_crit(self, cast):
        return self._has_moneng(cast.p)

    def defend_crit_mult(self, cast):
        return 50 if self._has_moneng(cast.q) else 100

    def on_defend_scale(self, cast):
        if cast.r.get('park', -1) >= cast.turn and cast.i != cast.j:
            el = cast.s.element
            pos = len(positive(cast.u))
            red = 0
            if el == '虫':
                red = min(80, 50 + 10 * pos)
            elif el in ('神火', '神草', '神水'):
                red = min(60, 25 + 5 * pos)
            if red > 0:
                cast.scale = cast.scale * (100 - red) // 100
                cast.r['park_followup_red'] = [cast.turn, cast.i, red]

    def on_cast_reaction(self, cast, hit):
        cast.r.pop('park_followup_red', None)

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        from segments import share_damage
        team = game.battle.teams[side]
        local = mem['local']
        if defender.awake and main and near:
            plan = share_damage(team, main, 35, 50, near, '各自')
            shares.append(dict(plan, category='威力', source=self.name))
            for share in plan['shares']:
                k = share['slot']
                mate = team.members[k]
                lost = share['loss']
                if lost and mate.hp * 2 <= mate.maximum:
                    game.memory[side][k]['shadow'] = True
                    mate.change('速度', -1)
            main = plan['after']
        if fixed and local.get('park', -1) >= game.turn:
            pr = local.get('park_followup_red')
            if pr and pr[0] == game.turn and getattr(game, '_segment_enemy', False):
                fixed = fixed * (100 - pr[2]) // 100
            fixed = max(1, fixed - min(120, 60 + sum(team.members[k].hp for k in near) // 10))
        return main, fixed, cap

    def on_segment_rescue(self, game, side, defender, mem, saved):
        if not self._has_moneng(defender) or mem.get('saved'):
            return False
        team = game.battle.teams[side]
        p = team.front
        local = mem['local']
        for k in team.bench():
            if game.memory[side][k].get('shadow'):
                mem['saved'] = True
                team.members[k].true_loss(team.members[k].hp)
                p.hp = p.maximum
                if defender.awake:
                    game.charge(mem)
                    p.change('魔攻', 1)
                    self._sync_mana_immune(game, side, defender, mem)
                local['invincible'] = game.turn
                saved.append(k)
                return True
        return False

    def on_splash_intercept(self, cast, n):
        if cast.q.awake and cast.n.get('started'):
            cast.log('波及转治疗', amount=[cast.d.members[x].heal(n) for x in cast.d.bench()])
            return True
        return False

    def on_cast_before_script(self, cast, hit):
        # 259 楼首次回血在本招消耗之前。否则低血队友会错误进入永久厄影。
        if not cast.follow and cast.p.awake and not cast.m.get('started'):
            cast.m['started'] = True
            for x in cast.near:
                mate = cast.a.members[x]
                mate.heal(mate.maximum)
        if not cast.follow and cast.power and cast.l.get('huanyu_next_power'):
            cast.power += cast.l.pop('huanyu_next_power')
        if not cast.follow and cast.p.awake and cast.power:
            # 魇梦先按已有负面结算群删和强化，再扣相邻血量。
            if cast.key != 3914:
                cast.power += cast.consume(40)
            if cast.m.get('mana', 0):
                cast.m['mana'] -= 1
                cast.scale = cast.scale * 150 // 100
                self._sync_mana_immune(cast.g, cast.i, cast.p, cast.m)

    def skill_3910(self, c):
        c.protect(6, 50)
        c.sustain('park', 6)
        c.field('乐园', 6)

    def skill_3911(self, c):
        if not c.follow:
            consumed = c.consume(40)
            low = c.v.hp * 2 <= c.v.maximum
            give = consumed if low else consumed // 2
            # 用本次增减疗后的回复数值计算续段，满血溢出不截断。零消耗不能复用上一笔。
            c.l['yanlun_foe_heal'] = 0
            if give > 0:
                c.g.heal(c.j, give)
                c.l['yanlun_foe_heal'] = c.g.last_heal_effective
            source = f'{c.i}/{c.a.active}/3911'
            c.v.modify(source, '定额减疗', '全部', 60, 2)
            c.v.modify(source + '/floor', '定额减疗下限', '全部', 1, 2)
            if low:
                c.delete(2)
                c.restore(2, exclude=c.k)
            return
        dmg = min(200, 40 + c.l.get('yanlun_foe_heal', 0) * 3 // 2)
        c.strike(dmg)
        c.heal(dmg)
        if c.k not in c.l.get('follow', ()):
            for x in c.near:
                mate = c.a.members[x]
                if c.p.awake:
                    mate.change('闪避', -1)
                if c.g.memory[c.i][x].get('shadow'):
                    mate.heal((mate.maximum - mate.hp) // 2)
            c.g.charge(c.m)
            self._sync_mana_immune(c.g, c.i, c.p, c.m)

    def skill_3912(self, c):
        if c.u.stages.get('魔攻', 0) < 2:
            c.u.change('魔攻', 1)
            moneng = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3910]
            if moneng:
                c.restore(1, slots=moneng)
        c.status('迷惑')
        if c.last is not None:
            c.delete(3, [c.last])
        if positive(c.v):
            c.power += 15 * len(positive(c.v))
            c.field('乐园', 4)
            c.out['strip'] = True

    def skill_3913(self, c):
        if not c.follow:
            c.status('诅咒')
            lost_sum = sum(c.a.members[x].maximum - c.a.members[x].hp for x in c.near)
            c.power += min(110, lost_sum * 10 // 100)
            if any(c.a.members[x].hp > 1 for x in c.near):
                c.l['huanyu_mode'] = 'drain'
            else:
                c.l['huanyu_mode'] = 'heal'
                restart_follow(c.l, c.k, 2)
            if any(not c.a.members[x].hp and c.g.memory[c.i][x].get('shadow') for x in range(len(c.a.members))):
                c.u.change('魔攻', 1)
                c.g.charge(c.m)
                self._sync_mana_immune(c.g, c.i, c.p, c.m)
                c.l['huanyu_next_power'] = 40
        else:
            # 259 楼「当回合所用技能」取实际主动发动槽，续段不改写 cast。
            active = c.l.get('cast')
            if active is not None:
                c.restore(1, slots=[active])

    def skill_3914(self, c):
        c.delete(1)
        c.restore(1, exclude=c.k)
        if c.p.awake:
            transferred = False
            for k, n in list(c.u.stages.items()):
                if n < 0 and c.near:
                    for x in c.near:
                        c.a.members[x].change(k, n, force=True)
                    c.u.change(k, mode='reset', force=True)
                    transferred = True
            if transferred:
                c.restore(1, slots=[c.k])
            shadows = [x for x in c.a.bench() if c.g.memory[c.i][x].get('shadow')]
            if shadows and c.u.stages.get('魔攻', 0) < 2:
                c.u.change('魔攻', 1)
                for x in shadows:
                    c.a.members[x].change('魔攻', -1)
        neg = sum(n < 0 for x in c.near for n in c.a.members[x].stages.values())
        if neg:
            c.field('乐园', 4)
            keys = [k for k in STATS if k != '魔防' and k not in positive(c.v)]
            for k in c.g.rng.sample(keys, min(len(keys), 1 + neg)):
                c.v.change(k, 1)
        elif c.p.awake:
            for x in c.near:
                c.a.members[x].change('闪避', -1)
        if len(positive(c.v)) >= 3:
            c.delete(1)
            c.strike(min(200, int(boosted(fx.stat(c.u, c.p, '魔攻'), c.u.combat_stage('魔攻')) / 10)))
            for x in c.near:
                c.a.members[x].cleanse_down(force=True)

        if c.p.awake:
            c.power += c.consume(40)

    def skill_1452(self, c):
        c.power += min(400, 50 * sum(len(positive(p)) for p in c.d.members if p.hp > 0))

    def on_cast_after(self, c):
        if c.key == 3912 and c.out.get('strip'):
            c.consume(40)
            keys = list(positive(c.v))
            for k in c.g.rng.sample(keys, min(2, len(keys))):
                c.v.change(k, mode='reset', force=True)
            if positive(c.v):
                n = 50 + 30 * len(positive(c.v))
                c.strike(n)
                c.heal(n)
            else:
                if c.last is not None:
                    c.delete(1, [c.last])
                c.restore(1, slots=[0])
        elif c.key == 3913 and not c.follow:
            mode = c.l.pop('huanyu_mode', None)
            amt = min(150, c.output * 30 // 100) if c.output > 0 else 0
            if mode == 'drain':
                if amt > 0 and c.v.hp > 0:
                    c.strike(amt)
                # 波及取这次相邻消耗的合计，血脉在威力前的消耗不计入。
                consumed = c.consume(40)
                if consumed:
                    c.splash(consumed)
            elif mode == 'heal' and amt > 0:
                c.heal(amt)

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('mana'):
            out.append('魔能 ' + str(mem['mana']))
        if mem.get('shadow'):
            out.append('厄影')
        return out
