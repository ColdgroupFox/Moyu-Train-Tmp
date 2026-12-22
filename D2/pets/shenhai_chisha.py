"""蜃海齿鲨（3166）宠物插件。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, positive, reset, reset_all


class ShenhaiChishaPlugin(PetPlugin):
    name = '蜃海齿鲨'
    default_talent = 57
    default_skills = (3248, 3249, 3250, 1550)
    skill_pool = (3248, 3249, 3250, 1386, 1440, 3143, 1550, 1357)
    protected_skills = frozenset({3250})
    self_target_skills = frozenset({1550})
    crest = ('#2b95eb', '#1357a8', 'M10 24l14-14 14 14-14 14z')
    skill_tips = {
        '猎影秘术': '按敌已损增威（上限 110）；净化回 30% 血，我方全体猎手暴击 +2；免疫异常负面 4 回合，受威伤 -50，暴击赋敌 1 层狩猎印记。必中。',
        '蜃海秘技': '印记 >=3 必中。增威，删本回合 3 PP，重置敌正面（>=3 强倒置），吸 20% 敌当前血（上限 200）；赋敌 1 印记，>=6 必暴追 30% 固伤；回剩余印记精力。',
        '蜃影': '回猎影秘术 2 PP，+1 物攻速度，免疫异常 1 回合，召阴雨 6 回合赋敌 2 印记；威力后敌 >50% 血再赋 1 印记并回合末驱逐自身，否则耗半数印记回 100 血他技 1 PP；最后回剩余印记精力。必中且 PP 免删不可回。',
        '飞燕凌波': '回复我方全体存活宠物 25% 最大精力；按使用后剩余 PP 为全队存活强化（2/+1双攻、1/+1速度、0/+2闪避）。',
        '船锚风暴': '连续 3 回合发动，每回合造成（20% 计算强化的物攻值 + 10~25 随机）点固伤。必中。',
        '觅迹寻踪': '至多连续发动 3 回合。首回合恐惧并记录对手位置；每回合吸固伤，若位置改变则停止发动并赋 1 层狩猎印记、删全技 1 PP 回全技 1 PP。',
        '铁索横江': '净化自身，+2 物防 +1 魔防，免疫异常负面 4 回合，期间每次受威力伤反击 80 固伤。',
        '恩怨': '先手按敌方当前精力、后手按己方已损精力追加固伤。',
    }

    def on_enter(self, game, side, old, turn):
        pet, mem = game.info(side)
        if not pet.awake or pet.talent_id != 57:
            return
        front = game.battle.teams[side].front
        rst_lv = reset_all(front, True)
        atk_stat = '攻击' if pet.attack >= pet.magic else '魔攻'
        front.change(atk_stat, 1, force=True)
        front.change('速度', 1, force=True)
        mem['local']['lieshou_until'] = turn + 2
        if old is not None:
            hunters = sum(
                1 for idx, q in enumerate(game.spec[side])
                if game.battle.teams[side].members[idx].hp > 0 and q.awake and q.talent_id == 57
            )
            add = min(hunters, 1 + rst_lv)
            if add > 0:
                foe_loc = game.info(1 - side)[1]['local']
                foe_loc['hunt_mark'] = min(8, foe_loc.get('hunt_mark', 0) + add)

    def on_cast_passive(self, cast):
        if cast.p.awake and cast.p.talent_id == 9 and cast.output > 0 and cast.u.hp * 100 < cast.u.maximum * 45:
            cast.heal(cast.u.maximum * 20 // 100)

    def on_attack_scale(self, cast):
        if cast.p.awake and cast.p.talent_id == 57 and cast.l.get('lieshou_until', -1) >= cast.turn:
            cast.scale = cast.scale * 120 // 100

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if remaining_sustain(mem.get('local', {}), 'lieying', game.turn) > 0 and getattr(game, '_segment_power', False) and n > 0:
            n = max(1, n - 50)
        return n, cap

    def on_power_hit_reflect(self, cast, n, result):
        if (
            not cast.routed
            and remaining_sustain(cast.r, 'tiesuo', cast.turn) > 0
            and result.get('power_output', 0) > 0
            and cast.u.hp > 0
        ):
            from segments import segment
            segment(cast.g, cast.i, 80, source=cast.j, enemy_skill=False)

    def on_check_certain(self, cast, certain):
        if cast.key == 3249 and cast.r.get('hunt_mark', 0) >= 3:
            return True
        return certain

    def skill_3248(self, c):
        c.power += min(110, (c.v.maximum - c.v.hp) * 25 // 100)
        cleanse(c.u)
        c.heal(c.u.maximum * 30 // 100)
        for idx, mate in enumerate(c.a.members):
            if mate.hp > 0 and c.g.spec[c.i][idx].awake and c.g.spec[c.i][idx].talent_id == 57:
                mate.critical = min(2, mate.critical + 2)
        c.extend_sustain('immune', 4)
        c.sustain('negative', 4)
        c.u.immune_down = True
        c.sustain('lieying', 4)
        c.l['lieying_crit_mark'] = True

    def skill_3249(self, c):
        c.power += 10 * len(positive(c.u))
        foe_sel = c.g.selected[c.j]
        if foe_sel is not None:
            c.delete(3, [foe_sel])
        old_mark = c.r.get('hunt_mark', 0)
        if old_mark >= 3:
            for k in list(positive(c.v)):
                c.v.change(k, mode='invert', force=True)
        else:
            reset(c.v, False)
        amt = min(200, c.v.hp * 20 // 100)
        if amt > 0:
            c.strike(amt)
            c.heal(amt)
        c.r['hunt_mark'] = min(8, old_mark + 1)
        if old_mark >= 6:
            c.force_crit = True
            c.l['shenhai_6_after'] = True
        if c.r.get('hunt_mark', 0) > 0:
            c.heal(c.r['hunt_mark'])

    def skill_3250(self, c):
        for idx, s in enumerate(c.p.skills):
            if s.sid == 3248:
                c.restore(2, slots=[idx])
                break
        c.u.change('攻击', 1)
        c.u.change('速度', 1)
        c.extend_sustain('immune', 1)
        c.field('阴雨', 6, True)
        c.r['hunt_mark'] = min(8, c.r.get('hunt_mark', 0) + 2)
        c.l['shenying_after'] = True

    def skill_1550(self, c):
        cleanse(c.u)
        c.u.change('防御', 2)
        c.u.change('魔防', 1)
        c.extend_sustain('immune', 4)
        c.sustain('negative', 4)
        c.u.immune_down = True
        c.sustain('tiesuo', 4)

    def on_cast_after(self, cast):
        if cast.l.pop('lieying_crit_mark', False) and cast.out.get('critical') and remaining_sustain(cast.l, 'lieying', cast.turn) > 0:
            cast.r['hunt_mark'] = min(8, cast.r.get('hunt_mark', 0) + 1)
        if cast.l.pop('shenhai_6_after', False) and cast.output > 0 and cast.v.hp > 0:
            cast.strike(cast.output * 30 // 100)
        if cast.l.pop('shenying_after', False):
            if cast.v.hp * 2 > cast.v.maximum:
                cast.r['hunt_mark'] = min(8, cast.r.get('hunt_mark', 0) + 1)
                cast.l['shenying_expel'] = True
            else:
                hm = cast.r.get('hunt_mark', 0)
                cast.r['hunt_mark'] = hm - hm // 2
                cast.heal(100)
                cast.restore(1, exclude=cast.k)
            if cast.r.get('hunt_mark', 0) > 0:
                cast.heal(cast.r['hunt_mark'])

    def on_round_end_team(self, game, side, old):
        if game.info(side)[1].get('local', {}).pop('shenying_expel', False):
            game.battle.expel(side, side)

    def status_badges(self, game, side, slot, mem):
        badges = []
        if remaining_sustain(mem.get('local', {}), 'lieying', game.turn) > 0 or remaining_sustain(mem.get('local', {}), 'tiesuo', game.turn) > 0:
            badges.append('免疫异常')
        return badges

    def foe_status_badges(self, game, owner_side, owner_slot, owner_mem, foe_side, foe_slot):
        hm = game.info(foe_side)[1].get('local', {}).get('hunt_mark', 0)
        return [f'狩猎印记 {hm}'] if hm else []
