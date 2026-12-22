"""霆霓 (pet_id=3144) — 电/普通，双血脉：幸运眷顾 (53) / 合成药剂 (64)。"""
from pets.base import PetPlugin, cleanse
from timing import pressure_cast


class TingniPlugin(PetPlugin):
    name = '霆霓'
    crest = ('电', '普通', '药剂')
    default_skills = (3195, 3196, 3197, 3198)
    skill_pool = default_skills + (3203, 3204, 3199, 1342, 86)
    default_talent = 64
    self_target_skills = frozenset({3195, 3196})
    protected_skills = frozenset({3199})

    skill_tips = {
        '幸运药剂': '净化回 200 血，5 回合免控并使自身专属技能与幸运眷顾血脉的概率效果触发率翻倍。',
        '回复药剂': '净化回 60% 血（溢出半额转盾）并为队友回 100 血，免控免负召雷暴 6 回合；首回合概率回全技 2 PP / 回满本技 / 自损 999。',
        '伤害药剂': '召雷暴 3 回合，倒置负面+1 魔攻，删最近 2 PP；威力后追 30% 固伤并概率再追 30% 固伤 / 自损 50%。必中。',
        '异常药剂': '恐惧对手并令其增耗 1 PP 直至换下；概率降敌或己 90% 回血 / 5 固伤删全 5 PP。必中。',
        '致盲药剂': '召阴雨 3 回合，非强制-1 魔防并闪避后手；概率回血 3 回合必闪 / 给敌回血 3 回合全技能失手。miss 无效。',
        '强化药剂': '召暴晒 3 回合，下次技能自身正面与敌负面强化翻倍，未受伤威力翻倍；概率我方或敌方场下存活全体+1 双攻。miss 无效。',
        '神秘药剂': '合成药剂觉醒后按已持有的全部 A~E 标记依次追加效果并清空标记，并概率自损。必中且 PP 免疫删除。',
    }

    _EXCL_MAP = {3195: '普通', 3196: '萌', 3197: '电', 3198: '毒', 3203: '水', 3204: '火'}
    _MARK_MAP = {3196: 'A', 3197: 'B', 3198: 'C', 3203: 'D', 3204: 'E'}
    _PASSIVE_HEAL = {3196: 1, 3197: 2, 3198: 3, 3203: 4, 3204: 5}

    @staticmethod
    def _roll(rng, local, turn, pct):
        eff = min(100, pct * 2) if local.get('lucky_potion_until', -1) >= turn else pct
        return rng.randrange(100) < eff

    def on_segment_after_merge(self, game, side, defender, mem, n, cap):
        if defender.awake and defender.talent_id == 53 and n > 0:
            loc = mem.get('local', {})
            if self._roll(game.rng, loc, game.turn, 50):
                n = max(1, n * 50 // 100)
        return n, cap

    def on_attack_params(self, cast):
        if cast.p.awake and cast.p.talent_id == 64 and cast.key == 3199:
            el = cast.m.get('last_excl_elem')
            if el:
                return {'skill_element': el}
        return {}

    def on_cast_before_script(self, cast, hit):
        if not cast.follow and cast.l.pop('double_stage_next', False):
            cast.l['_double_stage_snap'] = (dict(cast.u.stages), dict(cast.v.stages))

    def on_cast_after(self, c):
        snap = c.l.pop('_double_stage_snap', None)
        if snap and c.u.hp > 0:
            old_u, old_v = snap
            for k, now_v in list(c.u.stages.items()):
                prev_v = old_u.get(k, 0)
                if now_v > prev_v and now_v > 0:
                    c.u.change(k, now_v - max(0, prev_v))
            if c.v.hp > 0:
                for k, now_v in list(c.v.stages.items()):
                    prev_v = old_v.get(k, 0)
                    if now_v < prev_v and now_v < 0:
                        c.v.change(k, now_v - min(0, prev_v))
        if c.key == 3197 and c.output > 0 and c.v.hp > 0:
            c.strike(c.output * 30 // 100)
            if self._roll(c.g.rng, c.l, c.turn, 20) and c.v.hp > 0:
                c.strike(c.output * 30 // 100)
            if self._roll(c.g.rng, c.l, c.turn, 20) and c.u.hp > 0:
                from segments import segment
                segment(c.g, c.i, c.output * 50 // 100, source=c.i)
        elif c.key == 3199 and c.output > 0 and c.u.hp > 0:
            if self._roll(c.g.rng, c.l, c.turn, 10):
                from segments import segment
                segment(c.g, c.i, c.output, source=c.i)

    def on_cast_passive(self, c):
        if c.follow or not c.p.awake or c.p.talent_id != 64:
            return
        if c.key != 3199:
            cnt = c.m.get('synth_count', 0) + 1
            if cnt >= 2:
                cnt = 0
                for idx, s in enumerate(c.p.skills):
                    if s.sid == 3199:
                        c.g.change_pp(c.i, 1, slots=[idx], allow_protected=True)
            c.m['synth_count'] = cnt
            c.m['last_excl_elem'] = c.s.element
        if c.key in self._EXCL_MAP:
            c.m['last_excl_sid'] = c.key
        mark = self._MARK_MAP.get(c.key)
        if mark:
            marks = c.m.setdefault('potion_marks', [])
            if mark not in marks:
                marks.append(mark)
        h = self._PASSIVE_HEAL.get(c.key, 0)
        if h and c.u.hp > 0:
            c.g.heal(c.i, h, source='真实回血')

    def on_skill(self, c, sid):
        if sid == 3195:
            cleanse(c.u)
            c.heal(200)
            c.extend_sustain('immune', 5)
            c.sustain('lucky_potion_until', 5)
        elif sid == 3196:
            cleanse(c.u)
            c.heal(c.u.maximum * 60 // 100)
            ov = getattr(c.g, 'last_heal_overflow', 0)
            if ov > 0:
                c.u.shield = min(c.u.maximum, c.u.shield + ov // 2)
            for idx in c.a.bench():
                c.a.members[idx].heal(100)
            c.extend_sustain('immune', 6)
            c.sustain('negative', 6)
            c.u.immune_down = True
            c.field('雷暴', 6)
            if not c.follow:
                if self._roll(c.g.rng, c.l, c.turn, 35):
                    c.restore(2)
                if self._roll(c.g.rng, c.l, c.turn, 20):
                    c.restore(c.s.pp, slots=[c.k])
                if self._roll(c.g.rng, c.l, c.turn, 10):
                    from segments import segment
                    segment(c.g, c.i, 999, source=c.i)
        elif sid == 3197:
            c.field('雷暴', 3)
            for k, v in list(c.u.stages.items()):
                if v < 0:
                    c.u.change(k, -2 * v, force=True)
            c.u.change('魔攻', 1)
            if c.last is not None:
                c.delete(2, slots=[c.last])
        elif sid == 3198:
            c.status('恐惧')
            peers = [c.g.info(x)[1]['local'] for x in (0, 1)]
            pressure_cast(c.l, c.k, [c.j, c.d.active], c.turn, 999, 3, '', False, peers=peers)
            c.l['pressure_tasks'][str(c.k)]['clear_on_caster_exit'] = True
            if self._roll(c.g.rng, c.l, c.turn, 15):
                c.v.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 90, 2)
            if self._roll(c.g.rng, c.l, c.turn, 15):
                c.u.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 90, 2)
            if self._roll(c.g.rng, c.l, c.turn, 15) and c.v.hp > 0:
                c.strike(5)
                c.delete(5)
            if self._roll(c.g.rng, c.l, c.turn, 15) and c.u.hp > 0:
                from segments import segment
                segment(c.g, c.i, 5, source=c.i)
                c.g.change_pp(c.i, -5)
        elif sid == 3203:
            c.field('阴雨', 3)
            c.v.change('魔防', -1, force=False)
            c.l['later'] = max(c.turn, c.l.get('later', -1))
            if self._roll(c.g.rng, c.l, c.turn, 20):
                c.heal(50)
                c.sustain('dodge', 3)
            if self._roll(c.g.rng, c.l, c.turn, 20):
                c.g.heal(c.j, 50)
                c.l['all_miss_until'] = c.turn + 2
        elif sid == 3204:
            c.field('暴晒', 3)
            c.l['double_stage_next'] = True
            if c.g.hurt[c.i] == 0:
                c.power *= 2
            if self._roll(c.g.rng, c.l, c.turn, 20):
                for idx in c.a.bench():
                    m = c.a.members[idx]
                    m.change('攻击', 1)
                    m.change('魔攻', 1)
            if self._roll(c.g.rng, c.l, c.turn, 20):
                for idx in c.d.bench():
                    m = c.d.members[idx]
                    m.change('攻击', 1)
                    m.change('魔攻', 1)
        elif sid == 3199:
            if c.p.awake and c.p.talent_id == 64:
                marks = list(c.m.get('potion_marks', ()))
                if 'A' in marks:
                    c.heal(200)
                    for idx in c.a.bench():
                        c.a.members[idx].heal(200)
                    cands = [idx for idx in range(len(c.own)) if idx != c.k]
                    if cands:
                        min_idx = min(cands, key=lambda idx: (c.own[idx], idx))
                        c.restore(2, slots=[min_idx])
                if 'B' in marks:
                    c.u.change('魔攻', 1)
                    c.out['force_crit'] = True
                if 'C' in marks:
                    c.status('恐惧')
                    c.v.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 35, 4)
                if 'D' in marks:
                    c.v.change('魔防', -1, force=False)
                    c.sustain('dodge', 1)
                if 'E' in marks:
                    for idx in c.a.bench():
                        m = c.a.members[idx]
                        m.change('攻击', 1)
                        m.change('魔攻', 1)
                c.m['potion_marks'] = []
            if self._roll(c.g.rng, c.l, c.turn, 5):
                from segments import segment
                segment(c.g, c.i, 999, source=c.i)
            if self._roll(c.g.rng, c.l, c.turn, 5) and c.u.hp > 0:
                from segments import segment
                segment(c.g, c.i, 5, source=c.i)
                c.g.change_pp(c.i, -5)
        else:
            super().on_skill(c, sid)
