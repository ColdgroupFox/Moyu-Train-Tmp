"""伊冥（2628）宠物插件。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse


class YimingPlugin(PetPlugin):
    name = '伊冥'
    talent_override = (0, '')
    default_skills = (2321, 2322, 2323, 1442)
    skill_pool = (2321, 2322, 2323, 1442, 1991)
    self_target_skills = frozenset({2321})
    repeat_skills = {2322: 2}
    independent_skills = {2322: ('效果',)}
    crest = ('#5e35b1', '#1a237e', 'M24 6l12 12-12 22L12 18z')
    skill_tips = {
        '黑暗权能': '净化，6 回合免控免负且全队免概率暴击（提前换下延续至战斗结束）；首回合吸敌场下精力回己并降敌回血 35% 6 回合。',
        '冥刃汲魂': '连续 3 回合：首回合召暗黑城 6 回合（成功 1 回合必闪）；每回合对敌全体造成 60+15*异常负面项+10*负面等级（上限 120）固伤。miss 仍生效。',
        '暗蝠风暴': '有天气或血<50% 必中（两者兼具则必中且必暴）；恐惧（免疫回其他 1 PP）删上回合 3 PP；未受伤回 50% 血及其他 1 PP，受伤回 35%/45%/55% 已损并波及 10%/12%/15%。miss 无效。',
        '互相伤害': '依已损与异常负面造成固伤后净化自身。必中。',
        '沉默消寂': '非强制重置敌正负面（成功或无强化获 200 盾，失败 1 回合免威力伤）。',
    }

    def on_exit(self, game, side, exiting_slot, pet, mem):
        nc = game.team_no_crit[side]
        if nc and not nc.get('perm') and nc.get('source') == exiting_slot and nc.get('until', -1) >= game.turn:
            nc['perm'] = True

    def on_check_certain(self, cast, certain):
        if cast.key == 2323 and (cast.g.common_field() or cast.u.hp * 2 < cast.u.maximum):
            return True
        return certain

    def skill_2321(self, c):
        cleanse(c.u)
        c.extend_sustain('immune', 6)
        c.sustain('negative', 6)
        c.u.immune_down = True
        cur_nc = c.g.team_no_crit[c.i]
        if not (cur_nc and cur_nc.get('perm')):
            c.g.team_no_crit[c.i] = {'until': c.turn + 5, 'source': c.a.active, 'perm': False}
        total = 0
        for idx in c.d.bench():
            mate = c.d.members[idx]
            if mate.hp > 1:
                pct = 15 if '恶魔' in c.g.spec[c.j][idx].types else 10
                want = mate.maximum * pct // 100
                take = min(want, mate.hp - 1)
                if take > 0:
                    total += mate.lose(take)
        if total > 0:
            c.heal(total)
        c.v.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 35, 6)

    def skill_2322(self, c):
        if not c.follow:
            if c.field('暗黑城', 6, True):
                c.sustain('dodge', 1)
        bad_items = sum(
            len(m.ticks) + sum(1 for v in m.stages.values() if v < 0)
            for m in c.d.members if m.hp > 0
        )
        neg_levels = sum(
            -v for m in c.d.members if m.hp > 0 for v in m.stages.values() if v < 0
        )
        dmg = min(120, 60 + 15 * bad_items + 10 * neg_levels)
        if dmg > 0:
            c.strike(dmg)
            c.splash(dmg)

    def skill_2323(self, c):
        if c.g.common_field() and c.u.hp * 2 < c.u.maximum:
            c.out['force_crit'] = True
        if c.status('恐惧') == '免疫':
            c.restore(1, exclude=c.k)
        prev = c.r.get('previous_cast')
        if prev is not None:
            c.delete(3, [prev])
        if c.g.hurt[c.i] == 0:
            c.heal(c.u.maximum * 50 // 100)
            c.restore(1, exclude=c.k)
        else:
            has_w = bool(c.g.common_field())
            low_hp = c.u.hp * 2 < c.u.maximum
            if has_w and low_hp:
                hp_pct, sp_pct = 55, 15
            elif has_w or low_hp:
                hp_pct, sp_pct = 45, 12
            else:
                hp_pct, sp_pct = 35, 10
            c.heal((c.u.maximum - c.u.hp) * hp_pct // 100)
            for idx in c.d.bench():
                mate = c.d.members[idx]
                if mate.hp > 0:
                    mate.lose(mate.maximum * sp_pct // 100)
