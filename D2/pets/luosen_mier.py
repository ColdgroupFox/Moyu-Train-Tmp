"""萝森米尔 (pet_id=3425) — 草/普通，单血脉：童话书页 (133)。"""
from extensions214 import adjust_board, clear_board
from pets.base import PetPlugin, positive, cleanse
from rules28 import ENV


class LuosenMierPlugin(PetPlugin):
    name = '萝森米尔'
    crest = ('草', '普通', '童话书页')
    default_skills = (3942, 3943, 3944, 3945)
    skill_pool = (3942, 3943, 3944, 3945, 3635)
    self_target_skills = frozenset({3942, 3943})

    skill_tips = {
        '笺暖': '终止祈祝，净化回 50% 血，召芬芳（6+环境回合）6 回合免控免负；花瓣未集满时威力伤+15%并波及 60，敌先手波及我方场下时对其场下波及 50。',
        '祈祝': '终止笺暖，净化回 50% 血并清场地（成功加 150 盾并回队友血），6 回合免控免负；花瓣集满时任意伤降 20%，用其他技按队友满血情况删敌 PP 或回队友 60 血。',
        '纸梦逍遥': '未禁锢则沉睡，波及并回队友血；非强制倒置敌正面（成功必闪否则追 2 段固伤）；有环境召芬芳；花瓣集满强降敌命中并无视抗暴；双方均有盾则清盾。必中。',
        '梦笔生花': '删全 1 回其他 1，物攻<1 置 1 并追固伤；芬芳下回合>10 禁锢 1 回合并置芬芳为 6 回合，否则额外删本回合 3 PP。miss 无效。',
    }

    def on_enter(self, game, side, old, turn):
        _, mem = game.info(side)
        mem.setdefault('local', {})['petals_collected'] = 0

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if defender.awake and loc.get('petals_collected', 0) < 20 and n > 0:
            loc['petals_collected'] = loc.get('petals_collected', 0) + 1
            n = max(0, n * 90 // 100)
        if loc.get('qizhu_active', -1) >= game.turn and n > 0:
            n = max(0, n * 80 // 100)
        return n, cap

    def on_attack_power(self, cast, hit_power):
        if cast.p.awake and not cast.follow:
            hit_power = hit_power * 150 // 100
        return hit_power

    def on_attack_scale(self, cast):
        if cast.l.get('jiannuan_active', -1) >= cast.turn:
            cast.scale = cast.scale * 115 // 100

    def on_attack_params(self, cast):
        if cast.p.awake and not cast.follow and cast.l.get('petals_collected', 0) in (5, 10, 15):
            cast.out['force_crit'] = True
        return {}

    def on_check_certain(self, cast, certain):
        if cast.p.awake and not cast.follow and cast.l.get('petal_later_sure') == cast.turn:
            return True
        return certain

    def on_splash_intercept(self, cast, n):
        opp = 1 - cast.i
        foe_loc = cast.g.info(opp)[1]['local']
        if cast.first and foe_loc.get('jiannuan_active', -1) >= cast.turn:
            cast.a.bench_damage(50, lethal=False)
        return False

    def on_cast_passive(self, c):
        if not c.p.awake:
            return
        pt = c.l.get('petals_collected', 0)
        if pt > 0 and c.u.hp > 0:
            c.g.heal(c.i, pt, source='真实回血')
        if not c.s.targets_enemy:
            for idx in c.near:
                c.a.members[idx].heal(120)

    def on_foe_active_cast(self, cast, hit, owner_side):
        pet, mem = cast.g.info(owner_side)
        if not pet.awake:
            return
        loc = mem['local']
        if not cast.s.targets_enemy:
            team = cast.g.battle.teams[owner_side]
            for idx in team.bench():
                if abs(idx - team.active) == 1:
                    team.members[idx].heal(120)
        else:
            if hit:
                loc['petal_later_sure'] = cast.turn
            else:
                slot = cast.g.battle.teams[owner_side].active
                pp_row = cast.g.pp[owner_side][slot]
                if any(v > 0 for v in pp_row):
                    min_idx = min(range(len(pp_row)), key=lambda idx: (pp_row[idx], idx))
                    cast.g.change_pp(owner_side, 1, slots=[min_idx])

    def on_skill(self, c, sid):
        opp = 1 - c.i
        pt = c.l.get('petals_collected', 0)
        if c.l.get('qizhu_active', -1) >= c.turn and sid != 3943:
            bench = c.a.bench()
            if bench:
                if all(c.a.members[idx].hp >= c.a.members[idx].maximum for idx in bench):
                    foe_slot = c.g.battle.teams[opp].active
                    foe_pp = c.g.pp[opp][foe_slot]
                    non_empty = [idx for idx, v in enumerate(foe_pp) if v > 0]
                    if non_empty:
                        tgt = min(non_empty, key=lambda idx: (foe_pp[idx], idx))
                        c.g.change_pp(opp, -2, slots=[tgt])
                elif all(c.a.members[idx].hp < c.a.members[idx].maximum for idx in bench):
                    for idx in bench:
                        c.a.members[idx].heal(60)
        if sid == 3942:
            c.l.pop('qizhu_active', None)
            c.l.get('durations', {}).pop('qizhu_active', None)
            cleanse(c.u)
            c.heal(c.u.maximum * 50 // 100)
            env_left = c.g.board.sides[c.i].left if c.g.common_field() in ENV else 0
            c.field('芬芳', 6 + env_left)
            c.extend_sustain('immune', 6)
            c.sustain('negative', 6)
            c.u.immune_down = True
            if not c.follow and pt < 20:
                c.sustain('jiannuan_active', 6)
        elif sid == 3943:
            c.l.pop('jiannuan_active', None)
            c.l.get('durations', {}).pop('jiannuan_active', None)
            cleanse(c.u)
            c.heal(c.u.maximum * 50 // 100)
            cf = c.g.common_field()
            old_left = c.g.board.sides[c.i].left if cf else 0
            if cf and clear_board(c.g, '同类非锁定'):
                c.u.shield = 150
                heal_amt = min(60, 10 * old_left)
                if heal_amt > 0:
                    for idx in c.a.bench():
                        c.a.members[idx].heal(heal_amt)
            c.extend_sustain('immune', 6)
            c.sustain('negative', 6)
            c.u.immune_down = True
            if not c.follow and pt >= 20:
                c.sustain('qizhu_active', 6)
        elif sid == 3944:
            if c.b.confined[c.j] <= 0:
                res = c.g.apply_status(c.j, '睡眠', deep=True, source=c.i)
                c.log('睡眠', result=res)
            sp = min(60, 6 * pt)
            if sp > 0:
                c.splash(sp)
                for idx in c.a.bench():
                    c.a.members[idx].heal(sp)
            pos_sum = sum(positive(c.v).values())
            if pos_sum > 0:
                dropped = 0
                for k in list(positive(c.v)):
                    row = c.v.change(k, mode='invert', force=False)
                    dropped += abs(row['old'] - row['new'])
                if dropped > 0:
                    c.sustain('dodge', 1)
                else:
                    seg = min(85, 40 + 15 * pos_sum)
                    for _ in range(2):
                        if c.v.hp > 0:
                            c.strike(seg)
            if c.g.common_field() in ENV:
                c.field('芬芳', 5 + c.g.board.sides[c.i].left)
            if pt >= 20:
                cur_hit = c.v.stages.get('命中', 0)
                if cur_hit > -2:
                    c.v.change('命中', -1, force=True)
                c.l['ignore_foe_anti_crit'] = True
            if c.u.shield > 0 and c.v.shield > 0:
                c.u.shield = 0
                c.v.shield = 0
        elif sid == 3945:
            c.delete(1)
            c.restore(1, exclude=c.k)
            if c.u.stages.get('攻击', 0) < 1:
                c.u.change('攻击', 1 - c.u.stages.get('攻击', 0), force=True)
            if c.v.hp > 0:
                c.strike(min(120, 60 + 5 * pt))
            if c.g.common_field() == '芬芳':
                cur_left = c.g.board.sides[c.i].left
                if cur_left > 10:
                    c.b.confined[1 - c.i] = max(c.b.confined[1 - c.i], 1)
                    adjust_board(c.g, '环境', 6 - cur_left)
                elif 1 <= cur_left <= 10 and c.g.selected[c.j] is not None:
                    c.delete(3, slots=[c.g.selected[c.j]])
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.l.get('jiannuan_active', -1) >= c.turn and c.s.category != '变化' and c.output > 0:
            c.splash(60)

    def status_badges(self, game, side, slot, mem):
        pt = mem.get('local', {}).get('petals_collected', 0)
        return [f'花瓣 {pt}/20'] if pt > 0 else []
