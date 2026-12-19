"""凯路斯 (pet_id=2661) — 翼/光，无血脉。"""
from pets.base import PetPlugin, cleanse, reset
from timing import pressure_cast


class KailusiPlugin(PetPlugin):
    name = '凯路斯'
    crest = ('翼', '光', '凯路斯')
    talent_override = ('无血脉', 0)
    default_skills = (2206, 2208, 2207, 2209)
    self_target_skills = frozenset({2206})
    repeat_skills = {2207: 2}

    skill_tips = {
        '扶摇苍穹': '净化回 300 血，5 回合免控免负面，1 回合内按敌方场下电/冰/石系宠数减伤；首回合非疾风或有护盾额外回 100 血、加减伤并令敌 5 回合额外耗 1 PP。',
        '青天绝云': '恐惧对手，任意天气/环境 2 回合免控且闪避后手；高于 50% 血非强制消正面并 2 回合限伤 180，否则取消限伤、获护盾并打 40% 已损固伤。必中。',
        '浮光跃金': '连发 3 回合：首回合强制重置自身物攻，非疾风失败追固伤；每回合按敌损血与双方正面项数增威并召疾风，删全技 1 PP，有护盾回血否则波及。必中。',
    }

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        loc = mem.get('local', {})
        if loc.get('fuyao_red', -1) >= game.turn:
            n = max(0, n - loc.get('fuyao_red_amt', 0))
        if loc.get('qingtian_cap', -1) >= game.turn:
            cap = 180 if cap is None else min(cap, 180)
        return n, cap

    def on_skill(self, c, sid):
        opp = 1 - c.i
        if sid == 2206:
            cleanse(c.u)
            c.heal(300)
            c.extend_sustain('immune', 5)
            c.sustain('negative', 5)
            c.u.immune_down = True
            foe_team = c.g.battle.teams[opp]
            eis_cnt = sum(
                1 for idx in range(len(foe_team.members))
                if idx != foe_team.active and ({'电', '冰', '石'} & set(c.g.spec[opp][idx].types))
            )
            red = 100 + 40 * eis_cnt
            if not c.follow:
                hits = int(c.g.common_field() != '疾风') + int(c.u.shield > 0)
                if hits > 0:
                    c.heal(100 * hits)
                    red += 40 * hits
                    peers = [c.g.info(x)[1]['local'] for x in (0, 1)]
                    pressure_cast(c.l, c.k, [opp, foe_team.active], c.turn, 5, 3, '', False, peers=peers)
            c.l['fuyao_red_amt'] = red
            c.sustain('fuyao_red', 1)
        elif sid == 2208:
            c.status('恐惧')
            cf = c.g.common_field()
            if cf and cf != '锁定':
                c.extend_sustain('immune', 2)
                c.l['later'] = max(c.turn, c.l.get('later', -1))
            if c.u.hp * 2 > c.u.maximum:
                reset(c.v, force=False)
                c.sustain('qingtian_cap', 2)
            else:
                c.l.pop('qingtian_cap', None)
                c.l.get('durations', {}).pop('qingtian_cap', None)
                lost = c.u.maximum - c.u.hp
                c.u.shield = 100 + lost * 50 // 100
                if lost > 0 and c.v.hp > 0:
                    c.strike(lost * 40 // 100)
        elif sid == 2207:
            if not c.follow:
                atk = c.u.stages.get('攻击', 0)
                if atk != 0:
                    c.u.change('攻击', -atk, force=True)
            ok = c.field('疾风', 3, True)
            pos_items = sum(1 for v in c.u.stages.values() if v > 0) + sum(1 for v in c.v.stages.values() if v > 0)
            foe_lost = c.v.maximum - c.v.hp
            if ok:
                c.power += foe_lost * 25 // 100 + 35 * pos_items
            else:
                c.power += foe_lost * 20 // 100 + 25 * pos_items
                if not c.follow and c.v.hp > 0:
                    c.strike(c.q.defense * 30 // 100)
            c.delete(1)
        else:
            super().on_skill(c, sid)

    def on_cast_after(self, c):
        if c.key == 2207 and c.output > 0:
            if c.u.shield > 0:
                c.heal(c.output * 50 // 100)
            else:
                c.splash(c.output * 20 // 100)

    def status_badges(self, game, side, slot, mem):
        badges = []
        if mem.get('local', {}).get('qingtian_cap', -1) >= game.turn:
            badges.append('青天限伤')
        return badges
