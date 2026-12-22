"""戮影龙皇插件（4 魔力值·龙/武系·血脉：戮影猎手）。"""
from timing import pressure_cast
from pets.base import PetPlugin, cleanse, cleanse_status, reset


class ShadowDragonPlugin(PetPlugin):
    name = '戮影龙皇'
    default_skills = (2969, 2970, 2971, 2965)
    skill_pool = (2969, 2970, 2971, 2965)
    self_target_skills = frozenset({2969})
    crest = (
        '#f27c5c',
        '#69192a',
        'M8 10L20 16L24 5L28 16L40 10L34 24L42 35L28 31L24 43L20 31L6 35L14 24ZM20 21L24 26L28 21Z',
    )
    skill_tips = {
        '化险为夷': '净化并回血 60%+20*变化技数，召龙阵或化境。6 回合双免、减伤 25%，存活者回减免额的 70%，场下龙系回 100%。',
        '杀戮律动': '必中。净化异常，免控 3 回合。新目标回 30% 并标记戮影，旧目标回 20%。束缚并闪后手，闪避失败群删 1 且回其他技能 1 PP。非龙技额外耗费 4 回合，任一方离场失效。敌精力较低时追加波及。',
        '迅影狩猎': '必中。恐惧并召化境 3 回合（免疫回高先手技 1 PP）；删全技 2 PP；上回合威力技则重置敌正面并禁后手回血，变化技则打固伤并致盲敌全部变化技 2 次。',
    }

    def on_attack_params(self, cast):
        if (
            cast.p.awake
            and cast.s.category != '变化'
            and cast.i != cast.j
            and cast.d.active in cast.m.get('tear_targets', [])
            and cast.u.combat_stage('攻击') < 1
        ):
            cast.out['tear_atk_boosted'] = True
            return {'atk_stage_override': 1}
        return {}

    def on_check_certain(self, cast, certain):
        if cast.key == 2970:
            return True
        if cast.p.awake and not cast.follow and cast.s.category != '变化' and cast.v.hp * 2 <= cast.v.maximum:
            return True
        return certain

    def on_attack_scale(self, cast):
        if cast.p.awake and cast.s.category != '变化' and cast.v.maximum > 0:
            bonus = min(40, 80 * (cast.v.maximum - cast.v.hp) // cast.v.maximum)
            if bonus > 0:
                cast.scale = cast.scale * (100 + bonus) // 100

    def on_strike_post(self, cast, result, power):
        if (
            power
            and cast.p.awake
            and cast.i != cast.j
            and cast.d.active in cast.m.get('tear_targets', [])
            and cast.u.hp > 0
            and not cast.out.get('tear_heal_done')
            and cast.out.get('tear_atk_boosted')
        ):
            cast.out['tear_heal_done'] = True
            cast.heal(25)

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem['local']
        if n > 0 and loc.get('huaxian', -1) >= game.turn:
            after = n * 75 // 100
            loc['huaxian_reduced'] = n - after
            n = after
        return n, cap

    def on_segment_post(self, game, side, defender, mem, result):
        reduced = mem['local'].pop('huaxian_reduced', 0)
        if reduced <= 0:
            return
        team = game.battle.teams[side]
        for idx, mate in enumerate(team.members):
            if not mate.hp:
                continue
            amt = reduced if idx != team.active and '龙' in mate.types else reduced * 70 // 100
            if amt > 0:
                if idx == team.active:
                    game.heal(side, amt)
                else:
                    mate.heal(amt)

    def on_foe_exit(self, game, owner_side, foe_side, exiting_slot, owner_pet, owner_mem):
        tasks = owner_mem['local'].get('pressure_tasks', {})
        for idx, skill in enumerate(owner_pet.skills):
            if skill.sid == 2970:
                tasks.pop(str(idx), None)

    def on_cast_reaction(self, cast, hit):
        if (hit and not cast.out.get('check', {}).get('display_miss')
                and not cast.first and not cast.follow and cast.i != cast.j
                and cast.r.get('shalu_counter_turn') == cast.turn):
            cast.g.change_pp(cast.i, -1)
            cast.g.change_pp(cast.j, 1, exclude_ids=(2970,))

    def skill_2969(self, c):
        cleanse(c.u)
        c.heal(c.u.maximum * 60 // 100)
        status_cnt = sum(1 for s in c.p.skills if s.category == '变化')
        if status_cnt > 0:
            c.heal(20 * status_cnt)
        dragon_cnt = sum(1 for s in c.p.skills if s.element == '龙')
        martial_cnt = sum(1 for s in c.p.skills if s.element == '武')
        c.field('龙阵' if dragon_cnt > martial_cnt else '化境', 6)
        c.extend_sustain('immune', 6)
        c.extend_sustain('negative', 6)
        c.u.immune_down = True
        c.sustain('huaxian', 6)

    def skill_2970(self, c):
        cleanse_status(c.u)
        c.extend_sustain('immune', 3)
        c.status('束缚')
        c.l['later'] = max(c.turn, c.l.get('later', -1))
        c.l['report_later_miss_turn'] = c.turn
        c.l['shalu_counter_turn'] = c.turn
        peers = [c.g.info(jj)[1]['local'] for jj in (0, 1)]
        pressure_cast(c.l, c.k, [c.j, c.d.active], c.turn, 4, 3, '龙', False, peers=peers)
        c.l['pressure_tasks'][str(c.k)]['clear_on_caster_exit'] = True
        # 戮影永久保留，本次在场见过的目标随自身离场清空。
        seen = c.l.setdefault('shalu_seen', [])
        is_new = c.i != c.j and c.d.active not in seen
        if is_new:
            seen.append(c.d.active)
            tears = c.m.setdefault('tear_targets', [])
            if c.d.active not in tears:
                tears.append(c.d.active)
        c.heal(c.u.maximum * (30 if is_new else 20) // 100)
        if c.v.hp < c.u.hp:
            dmg = min(150, 45 + (c.v.maximum - c.v.hp) * 25 // 100)
            c.strike(dmg)
            c.splash(dmg)
        else:
            dmg = min(150, 75 + (c.v.maximum - c.v.hp) * 30 // 100)
            c.strike(dmg)

    def skill_2971(self, c):
        res = c.g.apply_status(c.j, '恐惧', source=c.i)
        c.log('恐惧', result=res)
        if res == '免疫':
            high_slots = [idx for idx, s in enumerate(c.p.skills) if idx != c.k and s.priority >= c.s.priority]
            if high_slots:
                c.restore(1, slots=high_slots)
        c.field('化境', 3)
        c.delete(2)
        prev = c.l.get('previous_cast')
        if prev is not None and c.p.skills[prev].category != '变化':
            reset(c.v, False)
            if c.first:
                c.r['blocked'] = max(c.r.get('blocked', -1), c.turn)
        elif prev is not None and c.p.skills[prev].category == '变化':
            status_cnt = sum(1 for s in c.p.skills if s.category == '变化')
            if status_cnt > 0:
                c.strike(50 * status_cnt)
            blind = c.n.setdefault('blind', {})
            blind_self = c.n.setdefault('blind_self_slots', {})
            for idx, s in enumerate(c.q.skills):
                if s.category == '变化':
                    blind[str(idx)] = 2
                    blind_self[str(idx)] = 2

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        if foe_slot in owner_mem.get('tear_targets', []):
            return ['戮影']
        return []
