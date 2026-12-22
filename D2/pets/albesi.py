"""阿尔贝西插件（血脉：狡黠）。"""
from phases import restart_follow
from segments import segment
from pets.base import PetPlugin, cleanse, positive


class AlbesiPlugin(PetPlugin):
    name = '阿尔贝西'
    default_skills = (3240, 3241, 3243, 3244)
    skill_pool = (3240, 3241, 3242, 3243, 3244, 1452, 1420, 500, 2542, 1442)
    self_target_skills = frozenset({3240, 3241, 500})
    protected_skills = frozenset({3240})
    independent_skills = {3242: ('效果',)}
    crest = (
        '#c278f5',
        '#4c346b',
        'M24 4 38 14 40 30 24 44 8 30 10 14ZM24 12 16 24 24 36 32 24Z',
    )
    skill_tips = {
        '虚实': '终止奇正；净化回 50% 血及其他技 1 PP，7 回合免控召血月、固伤 -80、首次致命锁 1 血；增强内讧、恶魔先手+1/石-1。',
        '奇正': '终止虚实；净化回 50% 血，7 回合免控免负召陨石、致命反击 100% 末次威伤；增强石化之眼、石系+40威+1先手/恶魔-40威-1先手。',
        '不辨自清': '虚实/奇正下锁敌强化 3 回合（虚实强置正双防/奇正强置正双攻）；敌用变化技增强本技每次额外发动 1 回合（后手回虚实驱逐自身或驱逐对手）。',
        '设伏': '召血月追回合差固伤，先手敌用威力禁回血；虚实+40威重置非正魔攻转魔攻并蓄盾；奇正降敌下招先手-1并吸血 30%。必中。',
        '谋攻': '恐惧对手，未受伤召陨石；+1 魔攻，敌用威力追 30% 固伤；1 回合内阵亡令敌下招先手-2；奇正下必中且视敌正双防为等量负双防（最低-3）。',
    }

    @staticmethod
    def _gain_jiaoxia(game, side, mem, delta=1):
        mem['jiaoxia'] = min(3, mem.get('jiaoxia', 0) + delta)
        if game.battle.teams[side].front.hp > 0:
            game.heal(side, mem['jiaoxia'], source='真实回血')

    def on_enter(self, game, side, old, turn):
        _, mem = game.info(side)
        if 'jiaoxia' not in mem:
            mem['jiaoxia'] = 3

    def on_duration_expire(self, game, side, pet, mem, key, slot, emit):
        if key == 'bubian_lock_timer':
            target = mem['local'].pop('bubian_lock_target', None)
            if target is not None:
                fs, fslot = target
                ft = game.battle.teams[fs]
                if ft.active == fslot:
                    fl = game.memory[fs][fslot].get('local', {})
                    if fl.pop('bubian_locked', False) and not any(fl.get(k) for k in ('cynthia_locked', 'bore_locked', 'nanyan_locked', 'pijia_locked')):
                        ft.front.locked = False

    def priority_bonus(self, game, side, pet, mem, skill):
        if skill.category == '变化':
            return 0
        loc = mem.get('local', {})
        if loc.get('xushi', -1) >= game.turn:
            if skill.element == '石':
                return -1
            if skill.element == '恶魔':
                return 1
        elif loc.get('qizheng', -1) >= game.turn:
            if skill.element == '恶魔':
                return -1
            if skill.element == '石':
                return 1
        return 0

    def foe_priority_adjust(self, game, owner_side, foe_side, skill, prio):
        row = game.info(foe_side)[1].get('local', {}).get('albesi_foe_prio_down')
        if row and row[0] == game.turn:
            return prio - row[1]
        return prio

    def on_attack_power(self, cast, hit_power):
        if cast.l.get('qizheng', -1) >= cast.turn:
            if cast.s.element == '恶魔':
                return max(10, hit_power - 40)
            if cast.s.element == '石':
                return hit_power + 40
        return hit_power

    def on_attack_params(self, cast):
        params = {}
        if cast.key == 1452 and cast.l.get('xushi', -1) >= cast.turn:
            foe_team = cast.b.teams[1 - cast.i]
            max_foe_pos = max((max(positive(foe_team.members[idx]).values(), default=0) for idx in foe_team.bench()), default=0)
            if max_foe_pos > 0:
                params['atk_stage_override'] = min(6, cast.u.stages.get('魔攻', 0) + max_foe_pos)
        if cast.key == 3244 and cast.l.get('qizheng', -1) >= cast.turn:
            max_def = max(cast.v.stages.get('防御', 0), cast.v.stages.get('魔防', 0))
            if max_def > 0:
                params['def_stage_override'] = max(-3, -max_def)
        return params

    def on_check_certain(self, cast, certain):
        if cast.key == 3244 and cast.l.get('qizheng', -1) >= cast.turn:
            return True
        return certain

    def on_defend_scale(self, cast):
        if cast.q.awake and cast.i != cast.j and str(cast.out.get('relation', '')).startswith('1/'):
            self._gain_jiaoxia(cast.g, cast.j, cast.n, 1)
        if cast.q.awake and cast.g.first == cast.j and not cast.first and cast.out.get('relation') == '1':
            cast.scale = cast.scale * 50 // 100

    def on_segment_pre(self, game, side, defender, mem, main, fixed, cap, near, shares):
        if mem['local'].get('xushi', -1) >= game.turn and fixed > 0:
            fixed = max(1, fixed - 80)
        return main, fixed, cap

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if defender.awake and n > 100 and getattr(game, '_segment_effective', False) and mem.get('jiaoxia', 0) > 0:
            mem['jiaoxia'] -= 1
            cap = 100 if cap is None else min(cap, 100)
        return n, cap

    def on_segment_rescue(self, game, side, defender, mem, saved):
        loc = mem['local']
        if loc.get('xushi', -1) >= game.turn and not loc.get('xushi_rescued'):
            loc['xushi_rescued'] = True
            game.battle.teams[side].front.hp = 1
            return True
        return False

    def on_segment_post(self, game, side, defender, mem, result):
        loc = mem['local']
        if result.get('power_output', 0) > 0:
            loc['last_power_taken'] = [game.turn, result['power_output']]
        if result.get('knocked_out'):
            foe_side = 1 - side
            if loc.get('qizheng', -1) >= game.turn:
                rec = loc.get('last_power_taken')
                if rec and rec[0] == game.turn and rec[1] > 0 and game.battle.teams[foe_side].front.hp > 0:
                    segment(game, foe_side, rec[1], source=side, skill_element='石', enemy_skill=False)
                    game.recover(True, foe_side)
            if loc.get('mougong_death_until', -1) >= game.turn:
                game.info(foe_side)[1]['local']['albesi_foe_prio_down'] = [game.turn + 1, 2]

    def on_cast_before_script(self, cast, hit):
        if cast.key == 1420 and not cast.follow and cast.l.get('qizheng', -1) >= cast.turn:
            cast.field('陨石', 3, True)
            if cast.last is not None:
                cast.delete(2, [cast.last])
        if cast.key == 3242 and not cast.follow and (hit or cast.first):
            opp = 1 - cast.i
            opp_pet = cast.g.info(opp)[0]
            foe_sel = cast.g.selected[opp]
            if foe_sel is not None and opp_pet.skills[foe_sel].category == '变化':
                cast.l['bubian_enhanced'] = True
            if cast.l.get('bubian_enhanced'):
                restart_follow(cast.l, cast.k, 1)

    def skill_3240(self, c):
        c.l.pop('qizheng', None)
        c.l.get('durations', {}).pop('qizheng', None)
        c.l.pop('negative', None)
        c.l.get('durations', {}).pop('negative', None)
        c.u.immune_down = False
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.restore(1, exclude=c.k)
        c.extend_sustain('immune', 7)
        c.field('血月', 7, True)
        c.sustain('xushi', 7)

    def skill_3241(self, c):
        c.l.pop('xushi', None)
        c.l.get('durations', {}).pop('xushi', None)
        cleanse(c.u)
        c.heal(c.u.maximum * 50 // 100)
        c.extend_sustain('immune', 7)
        c.sustain('negative', 7)
        c.u.immune_down = True
        c.field('陨石', 7, True)
        c.sustain('qizheng', 7)

    def skill_3242(self, c):
        if not c.follow:
            if not c.out['check']['hit']:
                return
            in_xs = c.l.get('xushi', -1) >= c.turn
            in_qz = c.l.get('qizheng', -1) >= c.turn
            if c.i != c.j and (in_xs or in_qz):
                for k in (('防御', '魔防') if in_xs else ('攻击', '魔攻')):
                    if c.v.stages.get(k, 0) > 0:
                        c.v.change(k, mode='reset', force=True)
                c.v.locked = True
                c.r['bubian_locked'] = True
                c.sustain('bubian_lock_timer', 3)
                c.l['bubian_lock_target'] = [c.j, c.d.active]
        else:
            c.power += 30
            opp = 1 - c.i
            opp_pet = c.g.info(opp)[0]
            foe_sel = None
            if c.out['check']['hit'] and not c.first:
                foe_sel = c.g.selected[opp]
            if foe_sel is not None:
                if opp_pet.skills[foe_sel].category != '变化':
                    slots_3240 = [idx for idx, s in enumerate(c.p.skills) if s.sid == 3240]
                    if slots_3240:
                        c.restore(1, slots=slots_3240, allow_protected=True)
                    c.b.expel(c.i, c.i)
                elif not c.l.get('bubian_expelled'):
                    c.l['bubian_expelled'] = True
                    c.b.expel(c.i, opp)

    def skill_3243(self, c):
        old_w = c.g.fields.weather.rounds if c.g.fields.weather.active else 0
        if c.field('血月', 3, True):
            new_w = c.g.fields.weather.rounds
            diff = abs(new_w - old_w)
            if diff > 0:
                c.strike(min(150, 40 * diff))
        foe_sel = c.g.selected[c.j]
        if c.i != c.j and c.first and foe_sel is not None and c.q.skills[foe_sel].category != '变化':
            c.r['blocked'] = max(c.r.get('blocked', -1), c.turn)
        if c.l.get('xushi', -1) >= c.turn:
            c.power += 40
            dropped = 0
            for k in list(c.u.stages):
                if not (k == '魔攻' and c.u.stages[k] > 0):
                    row = c.u.change(k, mode='reset', force=True)
                    dropped += abs(row['old'] - row['new'])
            c.u.change('魔攻', 1 + dropped)
            c.l['_shefu_shield'] = True
        elif c.l.get('qizheng', -1) >= c.turn:
            foe_loc = c.g.info(1 - c.i)[1]['local']
            prev_row = foe_loc.get('albesi_foe_prio_down')
            prev_val = prev_row[1] if prev_row and prev_row[0] == c.turn + 1 else 0
            foe_loc['albesi_foe_prio_down'] = [c.turn + 1, max(prev_val, 1)]
            c.l['_shefu_heal'] = True

    def skill_3244(self, c):
        c.status('恐惧')
        if c.g.hurt[c.i] == 0:
            c.field('陨石', 3, True)
        c.u.change('魔攻', 1)
        c.sustain('mougong_death_until', 1)
        foe_sel = c.g.selected[c.j]
        if foe_sel is not None and c.q.skills[foe_sel].category != '变化':
            c.l['_mougong_after'] = True

    def on_cast_after(self, c):
        if c.p.awake and c.i != c.j and str(c.out.get('relation', '')).startswith('1/') and c.output > 0:
            self._gain_jiaoxia(c.g, c.i, c.m, 1)
        if c.key == 1452 and c.i != c.j and c.l.get('xushi', -1) >= c.turn and c.v.hp > 0:
            foe_team = c.b.teams[1 - c.i]
            pos_n = sum(len(positive(foe_team.members[idx])) for idx in foe_team.bench())
            if pos_n > 0:
                c.strike(min(150, 30 * pos_n))
        if c.key == 3243 and c.output > 0 and c.u.hp > 0:
            if c.l.pop('_shefu_shield', False) and c.u.shield < 200:
                c.u.shield = min(200, c.u.shield + c.output * 30 // 100)
            if c.l.pop('_shefu_heal', False):
                c.heal(c.output * 30 // 100)
        if c.key == 3244 and c.l.pop('_mougong_after', False) and c.output > 0 and c.v.hp > 0:
            c.strike(min(150, c.output * 30 // 100))

    def status_badges(self, game, side, slot, mem):
        out = []
        if mem.get('jiaoxia'):
            out.append('狡黠 ' + str(mem['jiaoxia']))
        loc = mem.get('local', {})
        if loc.get('xushi', -1) >= game.turn:
            out.append('虚实')
        elif loc.get('qizheng', -1) >= game.turn:
            out.append('奇正')
        return out
