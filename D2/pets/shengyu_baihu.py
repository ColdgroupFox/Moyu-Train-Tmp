"""圣域白狐（2431）宠物插件。"""
from phases import remaining_sustain
from pets.base import PetPlugin, cleanse, positive


class ShengyuBaihuPlugin(PetPlugin):
    name = '圣域白狐'
    talent_override = (0, '')
    default_skills = (1827, 1828, 1826, 1438)
    skill_pool = (1827, 1828, 1826, 1438)
    self_target_skills = frozenset({1827, 1828})
    repeat_skills = {1826: 2}
    hide_number_skills = frozenset({1826})
    crest = ('#f8bbd0', '#ad1457', 'M24 6l10 10-4 20H18l-4-20z')
    skill_tips = {
        '圣灵滋养': '净化+1 双防回满血，4 回合免控免负；为场下全体存活队友回 20% 自身最大精力，并为场下血最低存活队友回全技 2 PP。',
        '白狐御守': '5 回合免控、每回合获 150 盾且场下受特定波及伤害减半。',
        '三尾横扫': '连续 3 回合：首回合非强倒置敌正面令中剧毒（失败回白狐御守 2 PP）；次回合敌免剧毒必暴；末回合+40 威追 30% 魔攻固伤回圣灵滋养 1 PP。miss 无效。',
        '虚弱无力': '删敌全技 25% PP 并虚弱 40% 威伤 3 回合。miss 无效。',
    }
    _SPLASH_HALF_SKILLS = frozenset({
        '整蛊', '天界辉光', '天地同寿', '克敌制衡', '决胜千里', '寂灭封印',
        '万象降魔', '魔与道', '深红鸩毒', '反间', '青龙偃月', '天魔解体',
    })

    def on_round_prepare(self, game, side, pet, mem):
        if remaining_sustain(mem.get('local', {}), 'baihu_shield', game.turn) > 0:
            game.battle.teams[side].front.shield = 150

    def on_splash_intercept(self, cast, n):
        if remaining_sustain(cast.r, 'baihu_shield', cast.turn) > 0 and cast.s.name in self._SPLASH_HALF_SKILLS:
            half = n // 2
            if half > 0:
                for idx in cast.d.bench():
                    mate = cast.d.members[idx]
                    if mate.hp > 0:
                        mate.lose(half)
            return True
        return False

    def skill_1827(self, c):
        cleanse(c.u)
        c.u.change('防御', 1)
        c.u.change('魔防', 1)
        c.heal(c.u.maximum)
        c.extend_sustain('immune', 4)
        c.sustain('negative', 4)
        c.u.immune_down = True
        bench_alive = [(idx, m) for idx, m in enumerate(c.a.members) if idx != c.a.active and m.hp > 0]
        if bench_alive:
            heal_amt = c.u.maximum * 20 // 100
            for _, mate in bench_alive:
                mate.heal(heal_amt)
            tgt_idx, _ = min(bench_alive, key=lambda item: (item[1].hp, item[0]))
            c.g.change_pp(c.i, 2, member=tgt_idx)

    def skill_1828(self, c):
        c.extend_sustain('immune', 5)
        c.sustain('baihu_shield', 5)
        c.u.shield = 150

    def skill_1826(self, c):
        if not c.follow:
            c.l['sanwei_step'] = 1
        else:
            c.l['sanwei_step'] = c.l.get('sanwei_step', 1) + 1
        step = c.l['sanwei_step']
        if step == 1:
            had_pos = bool(positive(c.v))
            inv = 0
            for k in list(positive(c.v)):
                row = c.v.change(k, mode='invert', force=False)
                if row['old'] != row['new']:
                    inv += 1
            c.status('剧毒')
            if not had_pos or inv == 0:
                for idx, s in enumerate(c.p.skills):
                    if s.sid == 1828:
                        c.restore(2, slots=[idx])
        elif step == 2:
            if c.g.immune(c.j, '剧毒'):
                c.out['force_crit'] = True
        else:
            c.power += 40
            c.strike(c.p.magic * 30 // 100)
            for idx, s in enumerate(c.p.skills):
                if s.sid == 1827:
                    c.restore(1, slots=[idx])
