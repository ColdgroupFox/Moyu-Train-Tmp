"""跨宠物共用的通用/经典技能注册。"""
from phases import restart_follow
from timing import pressure_cast
from pets.base import positive, cleanse, cleanse_status, reset, reset_all, is_negative_immune
from pets.skills import register_skill


@register_skill(
    1452,
    name='内讧',
    tip='敌方全体每项正面强化增加 50 威力，最多增加 400。',
)
def skill_1452(c):
    c.power += min(400, 50 * sum(len(positive(p)) for p in c.d.members if p.hp > 0))


@register_skill(
    1357,
    name='恩怨',
    tip='先手按敌方当前精力、后手按己方已损精力追加固伤。',
)
def skill_1357(c):
    c.strike(
        min(200, c.v.hp * 35 // 100)
        if c.first
        else 50 + 13 * (c.u.maximum - c.u.hp) // 10
    )


@register_skill(
    1540,
    name='苍龙追月',
    tip='威力伤害前强化 1 级物攻和速度。',
)
def skill_1540(c):
    c.u.change('攻击', 1)
    c.u.change('速度', 1)


def _after_1768(c):
    amt = c.output * 30 // 100
    if amt > 0 and c.v.hp:
        c.strike(amt)
    if c.g.common_field() == '沃土':
        pct = getattr(c.plugin, 'taishan_heal_pct', 20)
        if pct:
            c.heal(c.u.maximum * pct // 100)
    elif amt > 0 and c.i != c.j:
        c.splash(amt)


@register_skill(
    1768,
    name='泰山压顶',
    tip='对手有正面强化则增威（上限 300），否则删全技 2 PP；威力后追加 30% 固伤，沃土回 20% 最大精力否则等额波及。',
    after_handler=_after_1768,
)
def skill_1768(c):
    own_pos = sum(v for v in c.u.stages.values() if v > 0)
    if own_pos > 0:
        c.power += min(300, 50 * own_pos)
    if c.i != c.j and not positive(c.v):
        c.delete(2)


def _after_2965(c):
    if c.l.pop('wuzhen_after_drain', False) and c.v.hp > 0:
        amt = min(120, (c.v.maximum - c.v.hp) * 20 // 100)
        if amt > 0:
            c.strike(amt)
            c.heal(amt)


@register_skill(
    2965,
    name='武震寰宇',
    tip='全队每携带 1 个武技增威 10（上限 50），自身 >=2 个武技回其他技 1 PP；上招先手高于本技则额外发动（非必中），否则删全技 PP 并威力后 20% 已损固伤回等额血。',
    after_handler=_after_2965,
    check_certain=lambda cast, certain: True if not cast.follow else False,
)
def skill_2965(c):
    team_martial = sum(1 for pet in c.g.spec[c.i] for s in pet.skills if s.element == '武')
    c.power += min(50, 10 * team_martial)
    if c.follow:
        return
    own_martial = sum(1 for s in c.p.skills if s.element == '武')
    if own_martial >= 2:
        c.restore(1, exclude=c.k)
    prev = c.l.get('previous_cast')
    cur_prio = c.l.get('selected_priority')
    if cur_prio is None:
        cur_prio = c.g.final_priority(c.i, c.s)
    prev_prio = c.l.get('previous_cast_priority')
    if prev_prio is None and prev is not None:
        prev_prio = c.p.skills[prev].priority
    if prev_prio is not None:
        if prev_prio > cur_prio:
            diff = prev_prio - cur_prio
            extra = min(2, (diff + 1) // 2)
            if extra > 0:
                restart_follow(c.l, c.k, extra)
        else:
            diff = min(2, cur_prio - prev_prio)
            if diff > 0:
                c.delete(diff)
            c.l['wuzhen_after_drain'] = True


@register_skill(
    1442,
    name='互相伤害',
    tip='先净化自身，再给对手造成（150%自身已损精力+50*(自身异常项数+负面项数)+10，上限500）点固伤。必中。',
)
def skill_1442(c):
    st_cnt = len(c.u.ticks)
    neg_cnt = sum(1 for v in c.u.stages.values() if v < 0)
    dmg = min(500, (c.u.maximum - c.u.hp) * 150 // 100 + 50 * (st_cnt + neg_cnt) + 10)
    cleanse(c.u)
    c.strike(dmg)


@register_skill(
    1735,
    name='自然之力',
    self_target=True,
    tip='按使用前PP奇偶（偶数+1双攻、奇数+1双防）为我方全体存活强化；为场下当前精力最低存活队友回复30%最大精力与全技能1PP；有阵亡队友时额外强化自身魔攻。',
)
def skill_1735(c):
    before_pp = c.l.get('last_pay_before', c.own[c.k] + 1)
    if before_pp % 2 == 0:
        for mate in c.a.members:
            if mate.hp > 0:
                mate.change('攻击', 1)
                mate.change('魔攻', 1)
    else:
        for mate in c.a.members:
            if mate.hp > 0:
                mate.change('防御', 1)
                mate.change('魔防', 1)
    bench = c.a.bench()
    if bench:
        target = min(bench, key=lambda idx: (c.a.members[idx].hp, idx))
        mate = c.a.members[target]
        mate.heal(mate.maximum * 30 // 100)
        c.g.change_pp(c.i, 1, member=target)
    dead_cnt = sum(1 for idx, m in enumerate(c.a.members) if idx != c.a.active and m.hp <= 0)
    if dead_cnt > 0:
        gain = (10 + 4 * dead_cnt) // 10
        c.u.change('魔攻', gain)


@register_skill(
    1632,
    name='玉殒',
    tip='先手命中后若受到后手致命伤害，对对手造成无视减免的 9999 点固伤；连续使用成功率每次降低 25%。后手或 miss 无任何效果。',
)
def skill_1632(c):
    if not c.first:
        return
    streak = (c.l.get('yuyun_streak', 0) + 1) if c.l.get('previous_cast') == c.k else 1
    c.l['yuyun_streak'] = streak
    rate = max(0, 100 - 25 * (streak - 1))
    if rate == 100 or c.g.rng.randrange(100) < rate:
        c.l['yuyun_armed'] = c.turn
        c.log('玉殒就绪', rate=rate)
    else:
        c.log('玉殒失败', rate=rate)


@register_skill(
    1586,
    name='龙鳞战甲',
    self_target=True,
    tip='净化自身并回复 50% 最大精力，4 回合免疫异常与负面；2 回合内每次受到威力伤害后反击 100% 所受威力伤害的固伤。',
)
def skill_1586(c):
    cleanse(c.u)
    c.heal(c.u.maximum * 50 // 100)
    c.extend_sustain('immune', 4)
    c.sustain('negative', 4)
    c.u.immune_down = True
    c.sustain('dragon_scale_armor', 2)


def _after_3804(c):
    rel = str(c.out.get('relation', ''))
    if rel.startswith('1/'):
        c.l['xuexian_next_nebula'] = True
    elif rel:
        c.l['xuexian_fixed_up_turn'] = c.turn
    ice_cnt = sum('冰' in q.types for q in c.g.spec[c.i])
    if ice_cnt > 0:
        c.strike(30 * ice_cnt)
    if c.l.pop('_xuexian_same', False):
        c.u.change('魔攻', 2)


@register_skill(
    3804,
    name='雪霰铃歌',
    tip='冰冻并删对手本回合技能 PP，威力后按己方冰系宠数追固伤；对手连用同技多删 PP 且 +2 魔攻。被抵抗则下招威力前召星云，否则当回合固伤 +25%。',
    after_handler=_after_3804,
)
def skill_3804(c):
    c.status('冰冻')
    foe_sel = c.g.selected[c.j]
    same_skill = foe_sel is not None and foe_sel == c.r.get('previous_selected')
    if foe_sel is not None:
        c.delete(4 if same_skill else 2, [foe_sel])
    c.l['_xuexian_same'] = same_skill


@register_skill(
    2280,
    name='卦辞',
    independent=('效果',),
    tip='删对手最近使用技能 2 PP，下回合技能先手 +2；威力前复制对手负面，并按其正面种类获得各 1 级负面。miss 仍生效。',
)
def skill_2280(c):
    if c.last is not None:
        c.delete(2, [c.last])
    c.l['guaci_prio_turn'] = c.turn + 1
    for k, val in list(c.v.stages.items()):
        if val < 0:
            c.u.change(k, val)
        elif val > 0:
            c.u.change(k, -1)


@register_skill(
    2541,
    name='雷怒',
    tip='麻醉对手（被免则 3 回合额外耗 1 PP）；雷暴按敌损血增威，否则威力前按自身正面强化追固伤（上限 180）。对电/草/龙系必中且 +20 威力。',
    check_certain=lambda cast, certain: True if bool({'电', '草', '龙'} & set(cast.v.types)) else certain,
)
def skill_2541(c):
    res = c.g.apply_status(c.j, '麻醉', source=c.i)
    c.log('麻醉', result=res)
    if res == '免疫':
        peers = [c.g.info(x)[1]['local'] for x in (0, 1)]
        pressure_cast(c.l, c.k, [c.j, c.d.active], c.turn, 3, 3, '', False, peers=peers)
    if c.g.common_field() == '雷暴':
        new_p = 105 * (c.v.maximum + (c.v.maximum - c.v.hp)) // c.v.maximum
        c.power += max(0, new_p - 70)
    else:
        c.strike(min(180, 60 + 20 * sum(positive(c.u).values())))
    if {'电', '草', '龙'} & set(c.v.types):
        c.power += 20


@register_skill(
    3131,
    name='烛天龙焰',
    tip='烧伤对手（成功禁疗 1 回合，被免删全技 1 PP）；若对手连用同技再删全技 1 PP 并追 30% 己已损精力固伤。必中。',
)
def skill_3131(c):
    res = c.g.apply_status(c.j, '烧伤', source=c.i)
    c.log('烧伤', result=res)
    if res in ('已记录', '已刷新'):
        c.r['blocked'] = max(c.r.get('blocked', -1), c.turn + (0 if c.first else 1))
    elif res == '免疫':
        c.delete(1)
    foe_sel = c.g.selected[c.j]
    if foe_sel is not None and foe_sel == c.r.get('previous_selected'):
        c.delete(1)
        c.strike((c.u.maximum - c.u.hp) * 30 // 100)


@register_skill(
    3143,
    name='觅迹寻踪',
    tip='至多连续发动 3 回合。首回合恐惧并记录对手位置（被免则为空 PP 技回 1 PP）；每回合按基础优势攻与对手狩猎印记打固伤吸血，对手换位则立即停止并赋 1 层狩猎印记、删敌全技 1 PP、回全技 1 PP。',
)
def skill_3143(c):
    import rules215 as fx
    if not c.follow:
        res = c.g.apply_status(c.j, '恐惧', source=c.i)
        c.log('恐惧', result=res)
        if res == '免疫':
            empty_slots = [idx for idx, v in enumerate(c.own) if v == 0]
            if empty_slots:
                c.restore(1, slots=empty_slots)
        c.l['miji_slot'] = c.d.active
        restart_follow(c.l, c.k, 2)
    dmg = max(fx.stat(c.u, c.p, '攻击'), fx.stat(c.u, c.p, '魔攻')) * (15 + c.r.get('hunt_mark', 0)) // 100
    if dmg > 0:
        c.strike(dmg)
        c.heal(dmg)
    if c.follow and c.i != c.j and c.d.active != c.l.get('miji_slot'):
        c.l['follow'] = [s for s in c.l.get('follow', []) if s != c.k]
        if c.v.hp > 0:
            c.r['hunt_mark'] = min(8, c.r.get('hunt_mark', 0) + 1)
        c.delete(1)
        c.restore(1)


def _after_1464(c):
    if c.v.hp > 0:
        amt = (c.v.maximum - c.v.hp) * 30 // 100
        if amt > 0:
            c.strike(amt)


@register_skill(
    1464,
    name='黄金冲击',
    independent=('效果',),
    after_handler=_after_1464,
    tip='威力伤害前降低对手1级物防，威力伤害后追加30%对手已损精力固伤；miss 仍造成固伤，其余效果无效。',
)
def skill_1464(c):
    if c.out['check']['hit']:
        c.v.change('防御', -1)


@register_skill(
    614,
    name='冰天雪地',
    target='全场',
    independent=('效果',),
    tip='命中后持续发动 6 回合，每回合对非冰系造成对手最大精力 16%~25% 固伤；对冰系必 miss，首回合命中后续对非冰系必中。',
    check_certain=lambda cast, certain: True if (cast.follow and '冰' not in cast.v.types) else certain,
)
def skill_614(c):
    if not c.out['check']['hit']:
        if not c.follow:
            c.l.pop('bingtian_hits', None)
            return
        turns = c.l.get('bingtian_hits', 0) + 1
        if turns < 6:
            c.l['bingtian_hits'] = turns
            restart_follow(c.l, c.k, 1)
        else:
            c.l.pop('bingtian_hits', None)
        return
    turns = (c.l.get('bingtian_hits', 0) + 1) if c.follow else 1
    if turns < 6:
        c.l['bingtian_hits'] = turns
        restart_follow(c.l, c.k, 1)
    else:
        c.l.pop('bingtian_hits', None)
    pct = c.g.rng.randint(16, 25)
    if c.i != c.j:
        c.strike(c.v.maximum * pct // 100)


@register_skill(
    405,
    name='催眠',
    tip='催眠对手。',
)
def skill_405(c):
    if c.i != c.j:
        c.status('睡眠')


@register_skill(
    1858,
    name='智慧领悟',
    self_target=True,
    tip='净化自身，回复 30% 最大精力并强化 1 级魔攻，免疫异常与负面 4 回合；翼系额外 +1 魔攻并强置速度 -2。',
)
def skill_1858(c):
    cleanse(c.u)
    c.heal(c.u.maximum * 30 // 100)
    c.u.change('魔攻', 1)
    c.extend_sustain('immune', 4)
    c.sustain('negative', 4)
    c.u.immune_down = True
    if '翼' in c.u.types:
        c.u.change('魔攻', 1)
        spd = c.u.stages.get('速度', 0)
        if spd != -2:
            c.u.change('速度', -2 - spd, force=True, bypass_lock=True)


@register_skill(
    445,
    name='阴谋',
    self_target=True,
    tip='强化自身 2 级魔攻。必中。',
)
def skill_445(c):
    c.u.change('魔攻', 2)


@register_skill(
    3210,
    name='亡灵赐福',
    tip='按双方阵亡总数增威；恐惧对手，低血斩杀 999 固伤回 200 血并永久增强先手至 11 且删最近 4 PP，否则置空/低 PP 队友为 0 血并回全技 2 PP。必中。',
)
def skill_3210(c):
    was_enhanced = bool(c.m.get('wangling_enhanced'))
    dead_all = sum(1 for t in c.b.teams for m in t.members if m.hp <= 0)
    c.power += 25 * dead_all
    c.status('恐惧')
    if c.i != c.j and c.v.hp <= min(300, 100 + 50 * dead_all):
        c.strike(999)
        c.heal(200)
        c.m['wangling_enhanced'] = True
    else:
        killed_ally = False
        for idx in c.a.bench():
            pp_row = c.g.pp[c.i][idx]
            max_sum = sum(s.pp for s in c.g.spec[c.i][idx].skills)
            empty_cnt = sum(1 for v in pp_row if v == 0)
            if empty_cnt >= 2 or (max_sum > 0 and sum(pp_row) * 10 <= max_sum * 3):
                c.a.members[idx].hp = 0
                killed_ally = True
                if idx in c.near:
                    c.g.memory[c.i][idx]['youhun'] = True
                break
        if killed_ally:
            c.restore(2)
    if was_enhanced and c.last is not None:
        c.delete(4, [c.last])


def _after_2667(c):
    if c.output > 0 and c.v.hp > 0:
        for k, v in list(c.v.stages.items()):
            if v > 0:
                c.v.change(k, mode='reset', force=True)
            elif v < 0:
                c.v.change(k, mode='reset', force=False)


@register_skill(
    2667,
    name='谐音诗歌',
    tip='清除并锁定无天气环境 2 回合；按敌正负面项数比较追固伤回血/增威/清空最多 PP 技能，威力后强制重置敌正面强化、非强制重置敌负面强化。',
    after_handler=_after_2667,
)
def skill_2667(c):
    from extensions214 import clear_board
    clear_board(c.g, '无条件')
    c.field('锁定', 2)
    pos_n = sum(1 for v in c.v.stages.values() if v > 0)
    neg_n = sum(1 for v in c.v.stages.values() if v < 0)
    if pos_n > neg_n:
        max_pos = max(positive(c.v).values(), default=0)
        if max_pos > 0:
            c.strike(40 * max_pos)
            c.heal(40 * max_pos)
    elif neg_n > pos_n:
        c.power += 20 * neg_n
    elif pos_n > 0:
        max_idx = max(range(len(c.enemy)), key=lambda idx: (c.enemy[idx], -idx))
        if c.enemy[max_idx] > 0:
            c.delete(c.enemy[max_idx], [max_idx])


def _after_1978(c):
    if c.out['check']['hit'] and c.output > 0:
        c.strike(c.output * 30 // 100)
        c.restore(1, exclude=c.k)


@register_skill(
    1978,
    name='冥主独裁',
    independent=('效果',),
    tip='先手+1 魔攻，后手倒置自身负面（miss 仍生效）；场下有毒/幽灵/恶魔队友时先手额外+1 魔攻+20 威，后手必中且威力翻倍；造成伤害后追 30% 固伤回其他技 1 PP。',
    after_handler=_after_1978,
    check_certain=lambda cast, certain: True if (cast.g.first != cast.i and any({'毒', '幽灵', '恶魔'} & set(cast.g.spec[cast.i][idx].types) for idx in cast.a.bench())) else certain,
)
def skill_1978(c):
    has_ally = any({'毒', '幽灵', '恶魔'} & set(c.g.spec[c.i][idx].types) for idx in c.a.bench())
    if c.first:
        if c.out['check']['hit']:
            c.u.change('魔攻', 1)
            if has_ally:
                c.u.change('魔攻', 1)
                c.power += 20
    else:
        for k, v in list(c.u.stages.items()):
            if v < 0:
                c.u.change(k, mode='invert')
        if has_ally and c.out['check']['hit']:
            c.scale *= 2


def _after_3232(c):
    if c.g.fields.environment.active == '沃土':
        rounds = c.g.fields.environment.rounds
        if rounds >= 20:
            from extensions214 import adjust_board
            adjust_board(c.g, '环境', -(rounds - 10))
            c.b.confined[1 - c.i] = max(c.b.confined[1 - c.i], 1)
            return
    if c.last is not None:
        c.delete(2, [c.last])
    c.u.change('防御', -1)
    c.u.change('魔防', -1)


@register_skill(
    3232,
    name='泥泞牢笼',
    tip='删敌最近 1 PP，沃土下增威追固伤；威力后沃土 >=20 回合缩至 10 并禁锢 1 回合，否则再删 2 PP 降自身双防。',
    after_handler=_after_3232,
)
def skill_3232(c):
    if c.last is not None:
        c.delete(1, [c.last])
    if c.g.fields.environment.active == '沃土':
        r = c.g.fields.environment.rounds
        c.power += min(180, 15 * r)
        c.strike(10 * r)


@register_skill(
    500,
    name='恶魔之盾',
    self_target=True,
    tip='强化自身 3 级双防；5 回合后非强制降低自身 3 级双防。',
)
def skill_500(c):
    c.u.change('防御', 3)
    c.u.change('魔防', 3)
    c.sustain('demon_shield_drop', 5)


def _after_1420(c):
    if c.l.pop('_shihua_after_75', False) and c.v.hp > 0:
        c.strike(75)


@register_skill(
    1420,
    name='石化之眼',
    tip='对手精力低于 175+50*自身正面魔攻等级时取消威力打 999 固伤并 +2 魔攻，否则麻醉对手（被免威力后追 75 固伤）。必中。',
    after_handler=_after_1420,
)
def skill_1420(c):
    thresh = 175 + 50 * max(0, c.u.stages.get('魔攻', 0))
    if c.i != c.j and c.v.hp < thresh:
        c.power = 0
        c.strike(999)
        c.u.change('魔攻', 2)
    else:
        res = c.g.apply_status(c.j, '麻醉', source=c.i)
        c.log('麻醉', result=res)
        if res == '免疫':
            c.l['_shihua_after_75'] = True


def _after_2542(c):
    if c.i != c.j and not c.first and c.output > 0:
        c.splash(c.output * 20 // 100)


@register_skill(
    2542,
    name='岩雷崩',
    tip='删敌全技 10%（后手 20%）最大 PP，回自身最少 PP 技能 2 PP；先手+20 威（对武/土/机械+50）回血，后手波及 20%。',
    after_handler=_after_2542,
)
def skill_2542(c):
    from math import ceil
    pct = 10 if c.first else 20
    if c.i != c.j:
        for idx, s in enumerate(c.q.skills):
            c.delete(ceil(s.pp * pct / 100), [idx])
    other_slots = [idx for idx in range(len(c.own)) if idx != c.k]
    if other_slots:
        min_slot = min(other_slots, key=lambda idx: (c.own[idx], idx))
        c.restore(2, slots=[min_slot])
    if c.first:
        c.power += 20 + (50 if {'武', '土', '机械'} & set(c.v.types) else 0)
        c.heal(50 + (c.u.maximum - c.u.hp) * 50 // 100)


@register_skill(
    1147,
    name='净化',
    tip='删除对手全技能 2 PP 并按实际 PP 删除量回复自身精力。',
)
def skill_1147(c):
    changes = c.g.change_pp(c.j, -2)
    deleted = sum(max(0, r['before'] - r['after']) for r in changes.values())
    c.heal(c.u.maximum * (30 + 15 * deleted) // 1000)


@register_skill(
    2058,
    name='林木青翠',
    independent=('效果',),
    tip='芬芳环境下沉睡对手（被免降 1 级双防），否则追 10% 敌最大精力固伤并等量回血。miss 仍生效。',
)
def skill_2058(c):
    if c.g.common_field() == '芬芳':
        res = c.g.apply_status(c.j, '睡眠', deep=True, source=c.i)
        c.log('睡眠', result=res)
        if res == '免疫':
            c.v.change('防御', -1)
            c.v.change('魔防', -1)
    else:
        if c.i != c.j:
            amt = min(800, c.v.maximum * 10 // 100)
            if amt > 0:
                c.strike(amt)
                c.heal(amt)


@register_skill(
    1855,
    name='水光幻镜',
    self_target=True,
    tip='净化回 30% 血 +2 闪避，4 回合免控免负面；首回合获 100%（任意天气 120%）最大精力护盾，4 回合后清除。',
)
def skill_1855(c):
    cleanse(c.u)
    c.heal(c.u.maximum * 30 // 100)
    c.u.change('闪避', 2)
    c.extend_sustain('immune', 4)
    c.sustain('negative', 4)
    c.u.immune_down = True


    amt = c.u.maximum * (120 if c.g.common_field() else 100) // 100
    c.u.shield = amt
    c.sustain('shuiguang_shield', 4)


@register_skill(
    2209,
    name='吉光片羽',
    independent=('效果',),
    tip='倒置负面 +1 速（上限 2），回其他技 1 PP；按双方速度差调整威力，非疾风或有护盾时额外增威并删敌全技 1 PP。miss 仍触发回 PP 与加速。',
)
def skill_2209(c):
    import rules215 as fx
    c.restore(1, exclude=c.k)
    if c.out['check']['hit']:
        for k, v in list(c.u.stages.items()):
            if v < 0:
                c.u.change(k, mode='invert')
    if c.u.stages.get('速度', 0) < 2:
        c.u.change('速度', 1)
    if not c.out['check']['hit']:
        return
    diff = int(fx.speed(c.u, c.p) - fx.speed(c.v, c.q))
    if c.g.fields.weather.active != '疾风' or c.u.shield > 0:
        new_p = min(270, max(1, 135 + diff * 35 // 100))
        c.delete(1)
    else:
        new_p = min(240, max(1, 120 + diff * 25 // 100))
    c.power = new_p


@register_skill(
    1284,
    name='借尸还魂',
    self_target=True,
    tip='自身受 9999 固伤，为场下损失血量最多的存活队友（同值靠左优先）回 50% 最大精力并赋予自身当前魔攻强化等级。',
)
def skill_1284(c):
    from segments import segment
    ma = c.u.stages.get('魔攻', 0)
    segment(c.g, c.i, 9999, source=c.i, skill_element='幽灵', enemy_skill=False)
    c.g.recover(False, c.i)
    damaged = [idx for idx in c.a.bench() if c.a.members[idx].hp < c.a.members[idx].maximum]
    if damaged:
        tgt = max(damaged, key=lambda idx: (c.a.members[idx].maximum - c.a.members[idx].hp, -idx))
        mate = c.a.members[tgt]
        mate.heal(mate.maximum * 50 // 100)
        if ma > 0 and mate.stages.get('魔攻', 0) != ma:
            mate.change('魔攻', ma - mate.stages.get('魔攻', 0), force=True)


def _after_962(c):
    if c.u.hp > 0:
        c.u.change('魔攻', 2)


@register_skill(
    962,
    name='聚能光照',
    independent=('效果',),
    tip='威力伤害后强化自身 2 级魔攻。miss 仍生效。',
    after_handler=_after_962,
)
def skill_962(c):
    pass


@register_skill(
    2483,
    name='层岚风切',
    independent=('效果',),
    tip='净负魔攻并+1（超4非强制降至4）；为场下存活队友层岚风切回1PP；叠层岚标记（2层+15威，3层删全技1回其他1并回队友最高先手技1PP）。miss仍生效。',
)
def skill_2483(c):
    if c.u.stages.get('魔攻', 0) < 0:
        c.u.change('魔攻', mode='reset', force=True)
    cur = c.u.stages.get('魔攻', 0)
    if cur < 4:
        c.u.change('魔攻', 1, cap_stage=4)
    if c.u.stages.get('魔攻', 0) > 4:
        c.u.change('魔攻', 4 - c.u.stages['魔攻'], force=False)
    for idx in c.a.bench():
        pet = c.g.spec[c.i][idx]
        slots = [i for i, s in enumerate(pet.skills) if s.sid == 2483]
        if slots:
            c.g.change_pp(c.i, 1, slots=slots, member=idx)
    foe_mem = c.g.info(1 - c.i)[1]
    lv = min(3, foe_mem.get('cenglan', 0) + 1)
    foe_mem['cenglan'] = lv
    if lv >= 2:
        c.power += 15
    if lv == 3:
        if c.i != c.j:
            c.delete(1)
        c.restore(1, exclude=c.k)
        for idx in c.a.bench():
            pet = c.g.spec[c.i][idx]
            if any(s.sid == 2483 for s in pet.skills):
                best = max(range(len(pet.skills)), key=lambda i: (pet.skills[i].priority, -i))
                c.g.change_pp(c.i, 1, slots=[best], member=idx)


def _after_1759(c):
    mode = c.l.pop('_tayun_mode', None)
    if c.output > 0:
        if mode == 'strike' and c.i != c.j and c.v.hp > 0:
            c.strike(c.output)
        elif mode == 'heal' and c.u.hp > 0:
            c.heal(c.output)


@register_skill(
    1759,
    name='踏云逐月',
    tip='我方阵亡队友多于敌方时每多 1 只+25 威；威力前非强制重置敌正面，重置失败追加等额固伤，否则回复等额精力。必中。',
    after_handler=_after_1759,
)
def skill_1759(c):
    from pets.base import reset
    own_dead = sum(1 for m in c.a.members if m.hp <= 0)
    foe_dead = sum(1 for m in c.b.teams[1 - c.i].members if m.hp <= 0)
    if own_dead > foe_dead:
        c.power += 25 * (own_dead - foe_dead)
    if c.i != c.j:
        had_pos = bool(positive(c.v))
        dropped = reset(c.v, force=False)
        c.l['_tayun_mode'] = 'strike' if (had_pos and dropped == 0) else 'heal'
    else:
        c.l['_tayun_mode'] = 'heal'


@register_skill(
    1636,
    name='南柯一梦',
    self_target=True,
    tip='召唤梦境环境 6 回合并非强制降自身 2 级速度；2 回合后若场上为梦境环境，回复 50% 精力、其他技能 2 PP 并+2 魔防。',
)
def skill_1636(c):
    c.field('梦境', 6)
    c.u.change('速度', -2, force=False)
    c.sustain('nanke_dream', 2)


@register_skill(
    1438,
    name='虚弱无力',
    tip='删除对手全技能 25% 最大 PP（向下取整），并虚弱对手 40% 威力伤害 3 回合（提前换下延续至对手换下）。miss 无效。',
)
def skill_1438(c):
    if c.i != c.j:
        for idx, sk in enumerate(c.q.skills):
            del_pp = sk.pp * 25 // 100
            if del_pp > 0:
                c.delete(del_pp, [idx])
    if c.v.hp > 0 and c.j != c.i:
        c.r['power_weak'] = {
            'pct': 40,
            'until': c.turn + (2 if c.first else 3),
            'source': [c.i, c.a.active],
            'perm': False,
        }
        c.sustain('power_weak_timer', 3)
        c.l['power_weak_target'] = [c.j, c.d.active]
        c.l['power_weak_persist_on_exit'] = True



@register_skill(
    1313,
    name='火眼金睛',
    tip='烧伤对手，被免疫时若物防可降则打 100 固伤并-2 物防，否则打 200 固伤并删对手全技 2 PP。必中。',
)
def skill_1313(c):
    res = c.g.apply_status(c.j, '烧伤', source=c.i)
    c.log('烧伤', result=res)
    if res == '免疫' and c.v.hp > 0:
        can_drop = (
            not c.v.immune_down
            and not c.v.has_buff('免疫负面', '双免')
            and not c.v.locked
            and '防御' not in c.v.locks
            and '防御' not in c.v.holy_locks
            and c.v.stages.get('防御', 0) > -6
        )
        if can_drop:
            c.strike(100)
            c.v.change('防御', -2, force=False)
        else:
            c.strike(200)
            c.delete(2)


@register_skill(
    1753,
    name='幻光千影',
    independent=('效果',),
    tip='威力前非强制重置对手正面强化，我方场下存活光系队友数>=3 时必暴。miss 仍重置强化。',
)
def skill_1753(c):
    from pets.base import reset
    if c.v.hp > 0:
        reset(c.v, force=False)
    light_cnt = sum(1 for idx in c.a.bench() if '光' in c.g.spec[c.i][idx].types)
    if light_cnt >= 3:
        c.out['force_crit'] = True


@register_skill(
    2006,
    name='云铃彻',
    independent=('效果',),
    tip='诅咒对手，成功则非强制重置正面、删最近技 5 PP、追 25% 敌最大精力固伤等额回血；失败则 3 回合威伤+30%。miss 仍生效。',
)
def skill_2006(c):
    from pets.base import reset
    if c.i == c.j:
        return
    res = c.g.apply_status(c.j, '诅咒', source=c.i)
    c.log('诅咒', result=res)
    if res in ('已记录', '已刷新'):
        if c.v.hp > 0:
            reset(c.v, force=False)
        if c.last is not None:
            c.delete(5, [c.last])
        if c.v.hp > 0:
            amt = c.v.maximum * 25 // 100
            c.strike(amt)
            if c.u.hp > 0:
                c.heal(amt)
    else:
        c.sustain('yunling_up_until', 3)


@register_skill(
    2809,
    name='力透纸背',
    tip='恐惧（被免疫回其他 1 PP 并删敌上回合技 2 PP，变空再回最少技 2 PP）；受伤追 50% 伤固伤与回血，未受伤+1 攻波及。必中。',
)
def skill_2809(c):
    res = c.g.apply_status(c.j, '恐惧', source=c.i)
    c.log('恐惧', result=res)
    if res == '免疫':
        c.restore(1, exclude=c.k)
        prev_slot = c.r.get('previous_cast')
        if prev_slot is not None:
            c.delete(2, [prev_slot])
            if c.enemy[prev_slot] == 0:
                min_slot = min(range(len(c.own)), key=lambda i: (c.own[i], i))
                c.restore(2, slots=[min_slot])
    lh = getattr(c.g, 'last_hurt', [0, 0])[c.i]
    if not c.first and lh > 0:
        if c.v.hp > 0:
            c.strike(min(150, max(100, lh // 2)))
        c.heal(lh // 2)
    else:
        if c.u.stages.get('攻击', 0) < 3:
            c.u.change('攻击', 1)
        bench_cnt = len(c.d.bench())
        if bench_cnt > 0:
            c.splash(20 * bench_cnt)


@register_skill(
    1324,
    name='斗转星移',
    self_target=True,
    inducible=False,
    tip='反弹对手后手技能，+1 魔攻并免疫异常 1 回合。',
)
def skill_1324(c):
    c.l['bounce'] = c.turn
    c.u.change('魔攻', 1)
    c.extend_sustain('immune', 1)


@register_skill(
    1537,
    name='神火计',
    tip='威力前烧伤对手并降低对手 1 级魔防（非强制）。miss 无效。',
)
def skill_1537(c):
    c.status('烧伤')
    if c.v.hp > 0:
        c.v.change('魔防', -1, force=False)


def _after_2365(c):
    if c.output > 0 and c.u.hp > 0:
        c.heal(c.output * 50 // 100)
    if c.u.hp > 0 and c.own:
        cands = [idx for idx in range(len(c.own)) if idx != c.k]
        if cands:
            min_idx = min(cands, key=lambda idx: (c.own[idx], idx))
            c.restore(1, slots=[min_idx])


@register_skill(
    2365,
    name='掠魂',
    tip='必定暴击且威力前强制重置自身正负面强化；受过伤按己方已损 15% 增威（上限 75）并回本技能 1 PP，未受伤按敌已损 15% 增威（上限 75）并赋迷失标记；威力后回 50% 伤害血与其余最少 PP 技能 1 PP。必中。',
    after_handler=_after_2365,
)
def skill_2365(c):
    c.out['force_crit'] = True
    reset_all(c.u, force=True, bypass_lock=True)
    if c.g.hurt[c.i] > 0:
        c.power += min(75, (c.u.maximum - c.u.hp) * 15 // 100)
        c.restore(1, slots=[c.k])
    else:
        foe_u = c.b.teams[1 - c.i].front
        c.power += min(75, (foe_u.maximum - foe_u.hp) * 15 // 100)
        if c.i != c.j:
            c.r['lost_mark'] = True


def _miss_1786(c):
    c.field('迷雾', 5, True)
    c.u.change('魔攻', 1)


@register_skill(
    1786,
    name='颠覆信仰',
    tip='威力前召迷雾 5 回合（迷雾天气下威力增幅 35%），+1 魔攻并追加敌已损 30% 固伤；miss 仍召天气与+1 魔攻，对幽灵系必定 miss（优先于条件必中）。',
    miss_handler=_miss_1786,
    force_miss_check=lambda cast: '幽灵' in cast.v.types,
)
def skill_1786(c):
    c.field('迷雾', 5, True)
    if c.g.common_field() == '迷雾':
        c.power = c.power * 135 // 100
    c.u.change('魔攻', 1)
    if c.i != c.j and c.v.hp > 0:
        c.strike((c.v.maximum - c.v.hp) * 30 // 100)


@register_skill(
    399,
    name='知己知彼',
    tip='命中后连续 2 回合发动，次回合必中且威力翻倍但无法主动行动（受控推迟至解除时发动）。',
    repeats=1,
    automatic=True,
    combo=3,
    base_accuracy=95,
)
def skill_399(c):
    if c.follow:
        c.power *= 2


@register_skill(
    1451,
    name='反间',
    tip='为对手回复（25% 自身基础魔攻+25~50）点精力，对其场下造成（30% 对手当前精力+25*自身正魔攻等级）点波及伤害。miss 无效。',
)
def skill_1451(c):
    if c.i == c.j:
        return
    amt = c.p.magic * 25 // 100 + c.g.rng.randint(25, 50)
    c.g.heal(c.j, amt)
    if c.v.hp > 0:
        c.splash(c.v.hp * 30 // 100 + 25 * max(0, c.u.stages.get('魔攻', 0)))


@register_skill(
    2502,
    name='天星闪耀',
    tip='赋予对手与自身正面强化等值负面（免疫负面则降其 35% 回血 3 回合）；无异常迷惑（免疫删最近 2 PP 并追 20*已损 PP 固伤），已有异常按异常项数增威并回血。必中。',
)
def skill_2502(c):
    if c.i != c.j:
        if is_negative_immune(c.v, c.r, c.turn):
            c.v.modify(f'{c.i}/{c.a.active}/{c.s.sid}', '减疗', '全部', 35, 3)
        else:
            for k, v in positive(c.u).items():
                c.v.change(k, -v, force=False)
        if not c.v.ticks:
            res = c.g.apply_status(c.j, '迷惑', source=c.i)
            c.log('迷惑', result=res)
            if res == '免疫':
                if c.last is not None:
                    c.delete(2, slots=[c.last])
                c.strike(min(160, 20 * max(0, c.s.pp - c.own[c.k])))
            return
    foe_u = c.b.teams[1 - c.i].front
    if foe_u.ticks:
        cnt = len(foe_u.ticks)
        c.power += 20 * cnt
        c.heal(100 * cnt)


@register_skill(
    394,
    name='冥想',
    tip='命中后强化自身 1 级魔攻与魔防。',
)
def skill_394(c):
    # 引擎统一约定 target='自身' 必中（见 test_fix_batch19.py::Accuracy::test_dodge_window）。
    c.u.change('魔攻', 1)
    c.u.change('魔防', 1)


@register_skill(
    1466,
    name='驱邪咒缚',
    tip='删除对手全技能 1 PP；对主属性为幽灵/恶魔系必定暴击并额外删除全技能 2 PP。必中。',
)
def skill_1466(c):
    c.delete(1)
    if c.v.types and c.v.types[0] in ('幽灵', '恶魔'):
        c.out['force_crit'] = True
        c.delete(2)


@register_skill(
    1809,
    name='魂歌',
    tip='随机冰冻或睡眠对手，被免疫则强化 1 级魔攻并闪避对手后手技能。必中。',
)
def skill_1809(c):
    st = c.g.rng.choice(('冰冻', '睡眠'))
    res = c.g.apply_status(c.j, st, source=c.i)
    c.log(st, result=res)
    if res == '免疫':
        c.u.change('魔攻', 1)
        c.l['later'] = max(c.turn, c.l.get('later', -1))


def _after_2499(c):
    if c.v.hp > 0:
        c.strike(max(80, 200 + 30 * max(0, c.u.stages.get('魔攻', 0)) - c.output))
    if c.u.shield <= 0 and c.output > 0 and c.v.hp > 0:
        c.splash(c.output * 30 // 100)


@register_skill(
    1342,
    name='超人射线',
    tip='威力前非强制重置对手正面强化，删除对手全技能 2 PP。miss 无效。',
)
def skill_1342(c):
    if c.i != c.j:
        reset(c.v, force=False)
        c.delete(2)


@register_skill(
    86,
    name='死亡之音',
    tip='使用后的第 4 回合对场上双方造成各自当前精力 100% 的固伤。必中。',
)
def skill_86(c):
    c.sustain('perish_song', 4)


@register_skill(
    2499,
    name='星星拳',
    tip='迷惑对手（被免疫删全技 1 PP），2 回合免控，后手删敌本回合技能 2 PP；威力后追（200+30*正魔攻-威伤，至少 80）固伤，无护盾额外 30% 威伤波及。必中。',
    after_handler=_after_2499,
)
def skill_2499(c):
    res = c.g.apply_status(c.j, '迷惑', source=c.i)
    c.log('迷惑', result=res)
    if res == '免疫':
        c.delete(1)
    c.extend_sustain('immune', 2)
    if not c.first and c.g.selected[c.j] is not None:
        c.delete(2, slots=[c.g.selected[c.j]])


@register_skill(
    1710,
    name='春暖花开',
    self_target=True,
    tip='净化自身，免疫异常与负面并召芬芳环境 6 回合；首回合为我方全体存活回复（50+80*场下草系队友数）点精力。',
)
def skill_1710(c):
    cleanse(c.u)
    c.extend_sustain('immune', 6)
    c.sustain('negative', 6)
    c.u.immune_down = True
    c.field('芬芳', 6)
    if not c.follow:
        grass_bench = sum(1 for idx in c.a.bench() if '草' in c.g.spec[c.i][idx].types)
        amt = 50 + 80 * grass_bench
        c.heal(amt)
        for idx in c.a.bench():
            c.a.members[idx].heal(amt)


def _after_1742(c):
    if c.out.get('check', {}).get('hit', True) and c.u.hp > 0:
        c.heal(min(170, 50 + 20 * sum(positive(c.v).values())))


@register_skill(
    1742,
    name='大雪纷飞',
    tip='冰冻对手（免疫删全技 1 PP），星云下必定暴击，威力后回复（50+20*敌正面等级总数，上限 170）点精力。miss 无效。',
    after_handler=_after_1742,
)
def skill_1742(c):
    res = c.g.apply_status(c.j, '冰冻', source=c.i)
    c.log('冰冻', result=res)
    if res == '免疫':
        c.delete(1)
    if c.g.common_field() == '星云':
        c.out['force_crit'] = True


@register_skill(
    1326,
    name='泄洪',
    tip='按对手正面等级总数*35 增威，威力前非强制重置对手正面（失败再增威 125）。miss 无效。',
)
def skill_1326(c):
    pos = sum(positive(c.v).values())
    c.power += 35 * pos
    if pos > 0:
        reset(c.v, force=False)
        if any(v > 0 for v in c.v.stages.values()):
            c.power += 125


@register_skill(
    1401,
    name='绝境祷言',
    independent=('效果',),
    tip='按自身当前精力占比删敌全技 1/2/3 PP、增威 0/50/100 并为我方全体存活回复 0/20%/40% 最大精力。miss 仍生效。',
)
def skill_1401(c):
    if c.u.hp * 2 >= c.u.maximum:
        c.delete(1)
    elif c.u.hp * 4 > c.u.maximum:
        c.delete(2)
        c.power += 50
        amt = c.u.maximum * 20 // 100
        c.heal(amt)
        for idx in c.a.bench():
            c.a.members[idx].heal(amt)
    else:
        c.delete(3)
        c.power += 100
        amt = c.u.maximum * 40 // 100
        c.heal(amt)
        for idx in c.a.bench():
            c.a.members[idx].heal(amt)


@register_skill(
    1194,
    name='护体石肤',
    self_target=True,
    tip='强化自身 1 级物防；先手时反伤本回合后手、后手时反伤次回合先手首次主动物理伤害的 65%。',
)
def skill_1194(c):
    c.u.change('防御', 1)
    c.l['stone_skin_turn'] = c.turn if c.first else c.turn + 1


def _after_344(c):
    if c.out.get('check', {}).get('hit', True) and c.u.hp > 0:
        c.u.change('魔攻', -2, force=False)


@register_skill(
    344,
    name='叶之风暴',
    base_accuracy=90,
    tip='威力伤害后降低自身 2 级魔攻（非强制）。miss 无效。',
    after_handler=_after_344,
)
def skill_344(c):
    pass


@register_skill(
    1992,
    name='猎血诅咒',
    tip='诅咒对方并赋 1 层猎血标记，按层数吸取敌最大精力 10%*层数 固伤并按比例删敌全 PP；3 层回全技 1 PP 并清标记。必中。',
)
def skill_1992(c):
    from math import ceil
    c.status('诅咒')
    lv = c.r.get('blood_hunt', 0) + 1
    c.r['blood_hunt'] = lv
    dmg = c.v.maximum * 10 * lv // 100
    if dmg > 0 and c.v.hp > 0:
        c.strike(dmg)
        c.heal(dmg)
    for idx, s in enumerate(c.q.skills):
        c.delete(ceil(s.pp * 10 * lv / 100), slots=[idx])
    if lv >= 3:
        c.restore(1)
        c.r['blood_hunt'] = 0


@register_skill(
    1994,
    name='战栗威压',
    tip='恐惧对手（免疫+1 魔攻），对敌场下造成 15% 自身计算强化魔攻值的波及伤害。miss 无效。',
)
def skill_1994(c):
    import rules215 as fx
    res = c.g.apply_status(c.j, '恐惧', source=c.i)
    c.log('恐惧', result=res)
    if res == '免疫':
        c.u.change('魔攻', 1)
    c.splash(int(fx.ability(c.u, c.p, '魔攻')) * 15 // 100)


@register_skill(
    1132,
    name='堕落治疗',
    self_target=True,
    tip='净化自身异常与负面并转移给对手；先手时使后手伤害变为等额回血，且后手施加的异常与负面立即净化并转移给对手。',
)
def skill_1132(c):
    opp = 1 - c.i
    own_ticks = list(c.u.ticks)
    own_negs = [(k, v) for k, v in c.u.stages.items() if v < 0]
    cleanse(c.u)
    for k, v in own_negs:
        c.u.change(k, -v, force=True)
    if c.g.battle.teams[opp].front.hp > 0:
        foe_front = c.g.battle.teams[opp].front
        for st in own_ticks:
            c.g.apply_status(opp, st, source=c.i)
        for k, v in own_negs:
            foe_front.change(k, v, force=False)
    if c.first:
        c.l['convert_later'] = c.turn
        c.l['corrupt_heal_turn'] = c.turn


@register_skill(
    1409,
    name='神罚',
    tip='删除对手神系技能 3 PP；对神系宠物必中且必定暴击并虚弱其 25% 威力伤害 3 回合（提前换下延续至对手换下）。',
    check_certain=lambda cast, cur: True if any(t.startswith('神') for t in cast.b.teams[1 - cast.i].front.types) else cur,
)
def skill_1409(c):
    if c.i == c.j:
        return
    god_slots = [idx for idx, s in enumerate(c.q.skills) if s.element.startswith('神')]
    if god_slots:
        c.delete(3, slots=god_slots)
    if any(t.startswith('神') for t in c.v.types):
        c.out['force_crit'] = True
        c.r['power_weak'] = {'pct': 25, 'until': c.turn + 3, 'source': [c.i, c.a.active], 'perm': False}
        c.sustain('power_weak_timer', 3)
        c.l['power_weak_target'] = [c.j, c.d.active]
        c.l['power_weak_persist_on_exit'] = True


@register_skill(
    1991,
    name='沉默消寂',
    tip='非强制重置对手正负面强化，重置成功或对手无强化则获 200 点护盾（刷新不叠加），重置失败则免疫威力伤害 1 回合。',
)
def skill_1991(c):
    had_any = any(v != 0 for v in c.v.stages.values())
    dropped = reset_all(c.v, force=False)
    if not had_any or dropped > 0:
        c.u.shield = 200
    else:
        c.sustain('no_power', 1)


@register_skill(
    2037,
    name='混天沌地',
    self_target=True,
    tip='回复 50% 已损精力，5 回合免疫异常并召唤沃土环境 6 回合；辉月土王使用时按自身物攻强化绝对值回其他技能（除地动山摇）PP，召唤成功 5 回合威伤+30%，失败回本技 1 PP。',
)
def skill_2037(c):
    c.heal((c.u.maximum - c.u.hp) * 50 // 100)
    c.extend_sustain('immune', 5)
    ok = c.field('沃土', 6)
    if c.p.name == '辉月土王':
        atk_abs = abs(c.u.stages.get('攻击', 0))
        if atk_abs > 0:
            c.restore(min(3, atk_abs), exclude=c.k, exclude_ids=(2038,))
        if ok:
            c.sustain('huntian_dmg_up', 5)
        elif c.own[c.k] > 0:
            c.restore(1, slots=[c.k])
    elif c.p.name == '耀阳土王':
        c.sustain('negative', 5)
        c.u.immune_down = True
        if c.u.ticks or any(v < 0 for v in c.u.stages.values()):
            cleanse(c.u)
            c.restore(1, exclude_ids=(2039,))
            for idx, pet in enumerate(c.g.spec[c.i]):
                if idx != c.a.active and pet.name == '辉月土王':
                    c.g.change_pp(c.i, 1, member=idx)
        if not ok:
            import pp_core
            valid = [
                idx for idx, s in enumerate(c.p.skills)
                if idx != c.k and not pp_core.protected_slot(s.sid, idx, c.u.defence)
            ]
            if valid:
                tgt = min(valid, key=lambda idx: (c.own[idx], idx))
                c.restore(2, slots=[tgt])


@register_skill(
    2038,
    name='地动山摇',
    independent=('效果',),
    tip='恐惧对手；辉月土王使用时回复星月吟 2 PP，恐惧被免疫则连续 3 回合回复 10% 最大精力与其他技能 1 PP。miss 仍生效。',
)
def skill_2038(c):
    res = c.g.apply_status(c.j, '恐惧', source=c.i) if c.i != c.j else '免疫'
    c.log('恐惧', result=res)
    if c.p.name == '辉月土王':
        xy_slot = next((idx for idx, s in enumerate(c.p.skills) if s.sid == 2034), None)
        if xy_slot is not None:
            c.restore(2, slots=[xy_slot])
        if c.i != c.j and res == '免疫':
            c.heal(c.u.maximum * 10 // 100)
            c.restore(1, exclude=c.k)
            c.l['didong_regen_left'] = 2
            c.l['didong_regen_slot'] = c.k
    elif c.p.name == '耀阳土王':
        c.sustain('didong_splash', 5)
        if res == '免疫' and any(pp > 0 for pp in c.own):
            c.restore(1, slots=[c.k])


@register_skill(
    1369,
    name='怪我咯',
    self_target=True,
    tip='为我方场下一名阵亡宠物（靠左优先）回复自身当前精力 2 倍的精力，随后自身受到 9999 点固伤。',
)
def skill_1369(c):
    from segments import segment
    cur_hp = c.u.hp
    dead = [idx for idx, m in enumerate(c.a.members) if idx != c.a.active and m.hp <= 0]
    if dead and cur_hp > 0:
        mate = c.a.members[dead[0]]
        mate.hp = min(mate.maximum, cur_hp * 2)
        c.log('复活', slot=dead[0], hp=mate.hp)
    segment(c.g, c.i, 9999, source=c.i, skill_element='普通', enemy_skill=False)
    c.g.recover(False, c.i)


@register_skill(
    1410,
    name='吸风饮露',
    independent=('效果',),
    tip='删除对手最近使用技能 5 PP，回复自身（50+35% 自身已损精力）点精力。miss 仍生效。',
)
def skill_1410(c):
    if c.i != c.j and c.last is not None:
        c.delete(5, slots=[c.last])
    c.heal(50 + (c.u.maximum - c.u.hp) * 35 // 100)


def _after_90001(c):
    if c.l.pop('_fapai_drain', False) and c.output > 0 and c.u.hp > 0:
        c.heal(c.output)


@register_skill(
    90001,
    name='发牌',
    tip='命中后各 25% 概率触发：冰冻对手 / 诅咒对手 / 降低对手 1 级魔防再造成伤害 / 将威力伤害全部用于回复自身。',
    after_handler=_after_90001,
)
def skill_90001(c):
    if c.i == c.j:
        return
    roll = c.g.rng.randrange(4)
    if roll == 0:
        c.status('冰冻')
    elif roll == 1:
        c.status('诅咒')
    elif roll == 2:
        c.v.change('魔防', -1, force=False)
    else:
        c.l['_fapai_drain'] = True


@register_skill(
    90002,
    name='守护之力',
    self_target=True,
    tip='4 回合内免疫异常状态（不能净化已有异常状态）。',
)
def skill_90002(c):
    c.extend_sustain('immune', 4)


@register_skill(
    90003,
    name='神圣庇护',
    self_target=True,
    tip='净化自身异常状态，回复 50% 最大精力，随机强化物攻/物防/魔攻/魔防/速度中的 2 项各 2 级，免疫异常与负面 4 回合。',
)
def skill_90003(c):
    cleanse_status(c.u)
    c.heal(c.u.maximum * 50 // 100)
    for stat in c.g.rng.sample(('攻击', '防御', '魔攻', '魔防', '速度'), 2):
        c.u.change(stat, 2)
    c.extend_sustain('immune', 4)
    c.sustain('negative', 4)
    c.u.immune_down = True


def _certain_3635(cast, certain):
    is_last = cast.follow and cast.k not in cast.l.get('follow', ())
    if is_last and cast.l.get('haofeng_misses', 0) >= 2:
        return True
    return certain


def _miss_3635(c):
    if not c.follow:
        c.l['haofeng_misses'] = 1
    else:
        c.l['haofeng_misses'] = c.l.get('haofeng_misses', 0) + 1
    c.heal(c.u.maximum * 40 // 100)


def _after_3635(c):
    is_last = c.follow and c.k not in c.l.get('follow', ())
    if is_last and c.out['check']['hit']:
        amt = min(150, c.p.attack * 20 // 100 + 15 * abs(c.u.stages.get('攻击', 0)))
        if amt > 0:
            if c.v.hp > 0:
                c.strike(amt)
            c.splash(amt)


@register_skill(
    3635,
    name='蒿风断流',
    repeats=2,
    check_certain=_certain_3635,
    miss_handler=_miss_3635,
    after_handler=_after_3635,
    tip='连发 3 回合：miss 回复 40% 最大精力；前 2 回合均 miss 则末回合必中且威力后对敌全体追加固伤。',
)
def skill_3635(c):
    if not c.follow:
        c.l['haofeng_misses'] = 0


@register_skill(
    3323,
    name='浮光映月',
    tip='造成固伤，有空 PP 技时+1 魔攻并回其他 1 PP；冰冻并重置敌正面（有浮映则强制且追加 40 固伤回 40 血，否则赋浮映）。miss 无效。',
)
def skill_3323(c):
    pos_sum = sum(positive(c.u).values()) + sum(positive(c.v).values())
    dmg = min(240, 120 + 20 * pos_sum)
    if dmg > 0 and c.v.hp > 0:
        c.strike(dmg)
    if any(pp <= 0 for pp in c.own) and c.u.stages.get('魔攻', 0) < 3:
        c.u.change('魔攻', 1)
    c.restore(1, exclude=c.k)
    c.status('冰冻')
    if c.r.get('fuying_mark'):
        reset(c.v, force=True)
        if c.v.hp > 0:
            c.strike(40)
            c.heal(40)
    else:
        reset(c.v, force=False)
        c.r['fuying_mark'] = True


@register_skill(
    2399,
    name='恶灵呼啸',
    pierce=True,
    tip='对手未完整免疫睡/冰/恐则禁锢 2 回合，否则非强制重置敌正面；受伤删全 20% 并+30 威，否则删全 10% 并回最少 PP 技 2 PP。必中且无视反弹。',
)
def skill_2399(c):
    from math import ceil
    opp = 1 - c.i
    if c.i != c.j:
        if all(c.g.immune(opp, st) for st in ('睡眠', '冰冻', '恐惧')):
            reset(c.v, force=False)
        else:
            c.b.confined[c.j] = max(c.b.confined[c.j], 2)
    if c.g.hurt[c.i] > 0:
        if c.i != c.j:
            for idx, s in enumerate(c.q.skills):
                c.delete(ceil(s.pp * 0.2), slots=[idx])
        c.power += 30
    else:
        if c.i != c.j:
            for idx, s in enumerate(c.q.skills):
                c.delete(ceil(s.pp * 0.1), slots=[idx])
        others = [idx for idx in range(len(c.own)) if idx != c.k]
        if others:
            min_idx = min(others, key=lambda idx: (c.own[idx], idx))
            c.restore(2, slots=[min_idx])


@register_skill(
    1426,
    name='瞬间萌化',
    tip='虚弱场上双方 75% 威力伤害 3 回合（提前换下对敌方延续至换下）。对 boss 必 miss。',
)
def skill_1426(c):
    c.l['power_weak'] = {'pct': 75, 'until': c.turn + 3, 'source': [c.i, c.a.active], 'perm': False}
    if c.j != c.i:
        c.r['power_weak'] = {'pct': 75, 'until': c.turn + (2 if c.first else 3), 'source': [c.i, c.a.active], 'perm': False}
        c.sustain('power_weak_timer', 3)
        c.l['power_weak_target'] = [c.j, c.d.active]
        c.l['power_weak_persist_on_exit'] = True


@register_skill(
    1310,
    name='迷之微笑',
    tip='先净化自身异常与负面强化，再对敌方造成（10+150%自身已损精力+50*(自身异常项数+负面项数)，上限500）点固伤。必中。',
)
def skill_1310(c):
    st_cnt = len(c.u.ticks)
    neg_cnt = sum(1 for v in c.u.stages.values() if v < 0)
    dmg = min(500, (c.u.maximum - c.u.hp) * 150 // 100 + 50 * (st_cnt + neg_cnt) + 10)
    cleanse(c.u)
    c.strike(dmg)


def _after_1921(c):
    if c.v.hp <= 0:
        return
    if c.q.defense >= c.q.resist:
        if c.output > 0:
            amt = c.output * 20 // 100
            if amt > 0:
                c.strike(amt)
                if c.v.hp > 0:
                    c.strike(amt)
    else:
        c.strike(max(1, c.p.magic - c.q.defense))


@register_skill(
    1921,
    name='唤雨断章',
    after_handler=_after_1921,
    tip='威力前召阴雨 6 回合（失败威伤+50%）；威力后依对手基础双防高低追 2 段 20% 威伤固伤或 1 段魔攻物防差固伤。必中。',
)
def skill_1921(c):
    if not c.field('阴雨', 6, True):
        c.scale = c.scale * 150 // 100


@register_skill(
    1650,
    name='残焰幻影',
    self_target=True,
    tip='吸取场下队友各 150 精力（留 1 血）获等额护盾（刷新不叠加，2 回合后清除）；2 回合内对手主动威力伤害后烧伤，被免则删敌全技 1 PP 并回己全技 1 PP。',
)
def skill_1650(c):
    total = 0
    for idx in c.a.bench():
        mate = c.a.members[idx]
        take = min(150, max(0, mate.hp - 1))
        if take > 0:
            actual = mate.lose(take)
            total += actual
    c.u.shield = total
    c.sustain('canyan_shield_clear', 2)
    c.sustain('canyan_burn', 2)


def _gender_of(mem, pet=None):
    if 'gender' in mem:
        return mem['gender']
    if pet is not None and pet.name == '赫斯提亚':
        return '雌'
    return '雄'


def _miss_1731(c):
    if _gender_of(c.m, c.p) == '雄':
        if c.i != c.j and c.u.shield > 0:
            c.strike(c.u.shield)
            c.u.shield = 0


@register_skill(
    1731,
    name='最炫风',
    miss_handler=_miss_1731,
    tip='雄性先打护盾值固伤并清盾（miss 仍生效）；雌性全队存活雌性+1魔攻（命中生效）；场上双方同性且敌方场下无异性则必暴。',
)
def skill_1731(c):
    if _gender_of(c.m, c.p) == '雄':
        _miss_1731(c)
    else:
        for idx, mate in enumerate(c.a.members):
            if mate.hp > 0 and _gender_of(c.g.memory[c.i][idx], c.g.spec[c.i][idx]) == '雌':
                mate.change('魔攻', 1)
    foe_side = 1 - c.i
    foe_spec, foe_mem = c.g.info(foe_side)
    foe_team = c.b.teams[foe_side]
    own_g = _gender_of(c.m, c.p)
    foe_g = _gender_of(foe_mem, foe_spec)
    if own_g == foe_g:
        has_diff = any(
            foe_team.members[idx].hp > 0 and _gender_of(c.g.memory[foe_side][idx], c.g.spec[foe_side][idx]) != foe_g
            for idx in foe_team.bench()
        )
        if not has_diff:
            c.out['force_crit'] = True


@register_skill(
    1213,
    name='洞察打击',
    tip='删除对手最近使用技能 5 PP。必中。',
    check_certain=lambda c, certain: True,
)
def skill_1213(c):
    if c.last is not None:
        c.delete(5, [c.last])


@register_skill(
    1386,
    name='飞燕凌波',
    self_target=True,
    tip='回复我方全体存活宠物 25% 最大精力；按使用后剩余 PP 为全队存活强化：2/+1双攻、1/+1速度、0/+2闪避。',
)
def skill_1386(c):
    heal_amt = c.u.maximum * 25 // 100
    for mate in c.a.members:
        if mate.hp > 0:
            mate.heal(heal_amt)
    post_pp = c.own[c.k]
    if post_pp == 2:
        for mate in c.a.members:
            if mate.hp > 0:
                mate.change('攻击', 1)
                mate.change('魔攻', 1)
    elif post_pp == 1:
        for mate in c.a.members:
            if mate.hp > 0:
                mate.change('速度', 1)
    elif post_pp == 0:
        for mate in c.a.members:
            if mate.hp > 0:
                mate.change('闪避', 2)


@register_skill(
    1440,
    name='船锚风暴',
    repeats=2,
    tip='连续 3 回合发动，每回合造成（20% 计算强化的物攻值 + 10~25 随机）点固伤。必中。',
)
def skill_1440(c):
    atk_st = c.u.stages.get('攻击', 0)
    eff_atk = c.p.attack * (2 + atk_st) // 2 if atk_st >= 0 else c.p.attack * 2 // (2 - atk_st)
    c.strike(eff_atk * 20 // 100 + c.g.rng.randint(10, 25))


@register_skill(
    3185,
    name='朽化',
    repeats=2,
    tip='连续 3 回合；首回合沉睡对手，末回合召芬芳 3 回合；每回合非强制降敌随机 1 项强化 1 级；魔攻高于物攻时按魔攻魔防结算。miss 无效。',
)
def skill_3185(c):
    if not c.follow:
        c.g.apply_status(c.j, '睡眠', deep=True, source=c.i)
    elif c.k not in c.l.get('follow', ()):
        c.field('芬芳', 3, False)
    all_keys = [k for k in ('攻击', '防御', '魔攻', '魔防', '速度', '命中', '闪避') if c.v.stages.get(k, 0) > -6]
    if all_keys:
        c.v.change(c.g.rng.choice(all_keys), -1, force=False)


def _after_3186(c):
    items = set()
    for p in (c.u, c.v):
        items.update(p.ticks.keys())
        items.update(k for k, v in p.stages.items() if v < 0)
        cleanse(p)
    if items:
        c.delete(min(3, (len(items) + 1) // 2))


@register_skill(
    3186,
    name='涤瑕',
    after_handler=_after_3186,
    tip='按敌负面等级增威（上限 80）；芬芳回他技 1 PP；敌免疫负面则 +1 物攻；威力后净化双方并按净化项数删敌全技 PP（上限 3）。必中。',
    )
def skill_3186(c):
    neg_lv = sum(-v for v in c.v.stages.values() if v < 0)
    c.power += min(80, 15 * neg_lv)
    if c.g.common_field() == '芬芳':
        c.restore(1, exclude=c.k)
    if is_negative_immune(c.v, c.r, c.turn):
        if c.u.stages.get('攻击', 0) < 3:
            c.u.change('攻击', 1)


def _after_1708(c):
    from segments import segment
    loss = max(1, c.u.maximum * 5 // 100)
    if c.u.hp > 0:
        segment(c.g, c.i, loss, source=c.i, enemy_skill=False)


@register_skill(
    1708,
    name='凛冬之怒',
    tip='威力前非强制降敌 1 级防御与魔防、删敌全技 1 PP 并有 50% 概率冰冻对手；自身受到 5% 最大精力固伤。必中。',
    after_handler=_after_1708,
)
def skill_1708(c):
    c.v.change('防御', -1, force=False)
    c.v.change('魔防', -1, force=False)
    c.delete(1)
    if c.g.rng.randint(1, 100) <= 50:
        c.status('冰冻')


@register_skill(
    1153,
    name='幻想编织',
    tip='催眠对手，被免疫则回复自身 20% 最大精力。miss 无效。',
)
def skill_1153(c):
    if c.status('睡眠') == '免疫':
        c.heal(c.u.maximum * 20 // 100)


@register_skill(
    2165,
    name='千鸟穿空',
    tip='删除对手全技能（双方不同正面强化项数，上限 2）PP；芬芳下+50 威并回其他技 1 PP，非芬芳天气/环境下删 PP 翻倍。miss 无效。',
)
def skill_2165(c):
    diff = len(set(positive(c.u)) ^ set(positive(c.v)))
    del_n = min(2, diff)
    f = c.g.common_field()
    if f == '芬芳':
        c.power += 50
        c.restore(1, exclude=c.k)
    elif f:
        del_n *= 2
    if del_n > 0:
        c.delete(del_n)


def _after_1725(c):
    if c.output > 0 and c.g.common_field() == '陨石':
        c.splash(c.output * 30 // 100)


@register_skill(
    1725,
    name='爆裂碎击',
    tip='威力前非强制降敌 1 级物防，令敌混乱并虚弱对手 50% 威力伤害 3 回合；陨石下波及 30% 威力伤害。miss 无效。',
    after_handler=_after_1725,
)
def skill_1725(c):
    c.v.change('防御', -1, force=False)
    c.status('混乱')
    c.r['power_weak'] = {'pct': 50, 'until': c.turn + 2, 'owner': (c.i, c.a.active), 'source': [c.i, c.a.active]}


@register_skill(
    1525,
    name='破魔圣光箭',
    tip='若对手当前精力小于 200 点则取消威力伤害、造成 999 点固伤。必中。',
    check_certain=lambda c, certain: True,
)
def skill_1525(c):
    if c.i != c.j and c.v.hp < 200:
        c.power = 0
        c.strike(999)


@register_skill(
    1539,
    name='秘法洪流',
    tip='威力伤害前强化自身 1 级魔攻，删除对手全技能 1 PP 并回复自身其他技能 1 PP。miss 无效。',
)
def skill_1539(c):
    c.u.change('魔攻', 1)
    c.delete(1)
    c.restore(1, exclude=c.k)


def _miss_507(c):
    c.u.change('防御', -1)


@register_skill(
    507,
    name='聚能电斩',
    tip='降低自身 1 级物防并解除对手的麻醉异常。miss 仍降低物防。',
    miss_handler=_miss_507,
)
def skill_507(c):
    c.u.change('防御', -1)
    c.v.ticks.pop('麻醉', None)


@register_skill(
    1455,
    name='寒冰裁决',
    tip='虚弱对手 25% 威力伤害 3 回合（提前换下则效果延续至对手换下）。必中。',
)
def skill_1455(c):
    if c.i != c.j:
        c.r['power_weak'] = {
            'pct': 25,
            'until': c.turn + 2,
            'owner': (c.i, c.a.active),
            'source': [c.i, c.a.active],
        }


def _miss_1480(c):
    cleanse(c.u)


def _after_1480(c):
    if c.u.hp > 0:
        cleanse(c.u)


@register_skill(
    1480,
    name='笨鸟先飞',
    tip='提升（50*自身异常项数与负面项数）点威力，造成伤害后净化自身。miss 仍能净化自身。',
    after_handler=_after_1480,
    miss_handler=_miss_1480,
)
def skill_1480(c):
    bad = len(c.u.ticks) + sum(1 for v in c.u.stages.values() if v < 0)
    c.power += 50 * bad


@register_skill(
    1481,
    name='浴火重生',
    self_target=True,
    tip='召唤暴晒天气 6 回合并回复自身 40% 最大精力，出手前未受到伤害则额外回复 60% 最大精力与全技能 3 PP。',
)
def skill_1481(c):
    c.field('暴晒', 6, True)
    c.heal(c.u.maximum * 40 // 100)
    if c.g.hurt[c.i] == 0:
        c.heal(c.u.maximum * 60 // 100)
        c.restore(3)


@register_skill(
    1732,
    name='白羽虎啸',
    self_target=True,
    tip='净化自身，+2 物攻，6 回合免控免负召瘴气；金铠破阵回合内额外非强制降敌 1 级物防。',
)
def skill_1732(c):
    from phases import remaining_sustain
    cleanse(c.u)
    c.u.change('攻击', 2)
    c.extend_sustain('immune', 6)
    c.sustain('negative', 6)
    c.u.immune_down = True
    c.field('瘴气', 6, True)
    if remaining_sustain(c.l, 'jinkai', c.turn) > 0:
        c.d.front.change('防御', -1, force=False)


@register_skill(
    1733,
    name='战伐杀戮',
    tip='威力前令敌中剧毒，免疫则删全技 2 PP 并波及（15% 基础物攻+25*正面物攻）；金铠破阵回合内额外非强制重置敌正面强化。必中。',
)
def skill_1733(c):
    from phases import remaining_sustain
    if c.status('剧毒') == '免疫':
        c.delete(2)
        c.splash(c.p.attack * 15 // 100 + 25 * max(0, c.u.stages.get('攻击', 0)))
    if remaining_sustain(c.l, 'jinkai', c.turn) > 0:
        reset(c.v, force=False)


@register_skill(
    1734,
    name='金铠破阵',
    self_target=True,
    tip='吸取场下当前精力最多队友至剩 1 血回己并获 1.5 倍护盾；2 回合内对手主动使用威力技能命中时烧伤对手（免疫则回自身其他技能 1 PP，每回合最多 1 次）。',
)
def skill_1734(c):
    bench = [idx for idx in c.a.bench() if c.a.members[idx].hp > 1]
    if bench:
        tgt_idx = max(bench, key=lambda idx: (c.a.members[idx].hp, -idx))
        mate = c.a.members[tgt_idx]
        actual = mate.lose(max(0, mate.hp - 1))
        if actual > 0:
            c.heal(actual)
            c.u.shield = actual * 3 // 2
    c.sustain('jinkai_burn', 2)
    c.sustain('jinkai', 2)


@register_skill(
    1285,
    name='不灭之炎',
    self_target=True,
    tip='强化自身 1 级物攻，后续受到的 5 次威力伤害降低 50%，免疫异常 5 回合。',
)
def skill_1285(c):
    c.u.change('攻击', 1)
    c.extend_sustain('immune', 5)
    c.l['bumie_cnt'] = 5


@register_skill(
    1448,
    name='狂乱',
    repeats=2,
    tip='连续 3 回合发动，每回合造成（20% 物攻+10~25 随机数）点固伤。必中。',
)
def skill_1448(c):
    import rules215 as fx
    atk = int(fx.ability(c.u, c.p, '攻击'))
    c.strike(atk * 20 // 100 + c.g.rng.randint(10, 25))


@register_skill(
    1447,
    name='暴动',
    tip='提升（40*我方当前精力小于 50% 的队友数）点威力。miss 无效。',
)
def skill_1447(c):
    cnt = sum(1 for idx, m in enumerate(c.a.members) if idx != c.a.active and 0 < m.hp and m.hp * 2 < m.maximum)
    c.power += 40 * cnt


@register_skill(
    1581,
    name='纯白',
    tip='强制重置（可穿透锁强）场上双方强化等级并锁定全场强化 5 回合（提前换下敌方锁强持续至对手换下）。必中。',
)
def skill_1581(c):
    reset_all(c.u, force=True, rule='穿透锁强')
    reset_all(c.v, force=True, rule='穿透锁强')
    src = f'chunbai_{c.i}_{c.a.active}'
    for st in ('攻击', '防御', '魔攻', '魔防', '速度', '命中', '闪避'):
        c.a.lock_stage(st, duration=5, source=src)
        c.d.lock_stage(st, duration=5, source=src)


@register_skill(
    1492,
    name='幽冥刻印',
    tip='恐惧对手，被免疫则删除对手全技能 1 PP。miss 无效。',
)
def skill_1492(c):
    if c.status('恐惧') == '免疫':
        c.delete(1)


@register_skill(
    1355,
    name='鹰眼术',
    tip='删除对手最近使用技能 10 PP。必中。',
)
def skill_1355(c):
    if c.last is not None:
        c.delete(10, [c.last])


@register_skill(
    1429,
    name='天魔解体',
    tip='造成（60% 基础物攻+70*正面物攻+55~80 随机数）点固伤并波及 35%，随后自身受到当前精力固伤。必中。',
)
def skill_1429(c):
    from segments import segment
    dmg = c.p.attack * 60 // 100 + 70 * max(0, c.u.stages.get('攻击', 0)) + c.g.rng.randint(55, 80)
    if dmg > 0:
        c.strike(dmg)
        c.splash(dmg * 35 // 100)
    if c.u.hp > 0:
        segment(c.g, c.i, c.u.hp, source=c.i, enemy_skill=False)


@register_skill(
    963,
    name='光影斩杀',
    repeats=1,
    independent=('效果',),
    tip='连续 2 回合发动，首回合+1 物攻并令自身 1 回合内受威力伤-30%。miss 仍触发强化与减伤。',
)
def skill_963(c):
    if not c.follow:
        c.u.change('攻击', 1)
        c.protect(1, 30)


@register_skill(
    1400,
    name='忏悔',
    tip='造成（50*敌正面强化等级总和，上限 500）点固伤并重置正面强化；虚弱对手 1/3 威力伤 3 回合（重置失败提升至 2/3，提前换下延续）。必中。',
)
def skill_1400(c):
    pos_sum = sum(positive(c.v).values())
    c.strike(min(500, 50 * pos_sum))
    had_pos = pos_sum > 0
    reset(c.v, force=False)
    pct = 67 if (had_pos and any(v > 0 for v in c.v.stages.values())) else 33
    c.r['power_weak'] = {
        'pct': pct,
        'until': c.turn + (2 if c.first else 3),
        'owner': (c.i, c.a.active),
        'source': [c.i, c.a.active],
        'perm': False,
    }
    c.sustain('power_weak_timer', 3)
    c.l['power_weak_target'] = [c.j, c.d.active]


SUPPLEMENTAL_META = {
    90001: {'skill_id': 90001, 'skill': '发牌', 'pp_max': 10, 'priority': 9, 'power': 100, 'damage_type': 2, 'attack_type': 2, 'kind': '幽灵系魔法', 'hit_hints': '非必中'},
    90002: {'skill_id': 90002, 'skill': '守护之力', 'pp_max': 25, 'priority': 12, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '普通系变化', 'hit_hints': '常规'},
    90003: {'skill_id': 90003, 'skill': '神圣庇护', 'pp_max': 3, 'priority': 12, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '普通系变化', 'hit_hints': '常规'},
    90010: {'skill_id': 90010, 'skill': '龙威', 'pp_max': 3, 'priority': 10, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '龙系变化', 'hit_hints': '非必中'},
    90011: {'skill_id': 90011, 'skill': '混乱龙息', 'pp_max': 3, 'priority': 10, 'power': 125, 'damage_type': 1, 'attack_type': 1, 'kind': '龙系物理', 'hit_hints': '非必中'},
    90012: {'skill_id': 90012, 'skill': '真龙乱舞', 'pp_max': 10, 'priority': 8, 'power': 100, 'damage_type': 1, 'attack_type': 1, 'kind': '龙系物理', 'hit_hints': '非必中'},
    90013: {'skill_id': 90013, 'skill': '真龙血脉', 'pp_max': 4, 'priority': 10, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '龙系变化', 'hit_hints': '常规'},
    90014: {'skill_id': 90014, 'skill': '圣龙恐吓', 'pp_max': 5, 'priority': 8, 'power': None, 'damage_type': 2, 'attack_type': 2, 'kind': '龙系魔法', 'hit_hints': '非必中'},
    90015: {'skill_id': 90015, 'skill': '龙之舞', 'pp_max': 20, 'priority': 8, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '龙系变化', 'hit_hints': '常规'},
    90016: {'skill_id': 90016, 'skill': '口吐冰莲', 'pp_max': 5, 'priority': 8, 'power': None, 'damage_type': 2, 'attack_type': 2, 'kind': '龙系魔法', 'hit_hints': '非必中'},
    90020: {'skill_id': 90020, 'skill': '变戏法', 'pp_max': 10, 'priority': 8, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '萌系变化', 'hit_hints': '非必中'},
    90021: {'skill_id': 90021, 'skill': '黑洞', 'pp_max': 10, 'priority': 8, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '恶魔系变化', 'hit_hints': '非必中'},
    90022: {'skill_id': 90022, 'skill': '总结经验', 'pp_max': 5, 'priority': 10, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '萌系变化', 'hit_hints': '非必中'},
    90023: {'skill_id': 90023, 'skill': '意念力', 'pp_max': 25, 'priority': 8, 'power': 50, 'damage_type': 2, 'attack_type': 2, 'kind': '萌系魔法', 'hit_hints': '非必中'},
    90024: {'skill_id': 90024, 'skill': '灵蔓缠绕', 'pp_max': 10, 'priority': 8, 'power': 120, 'damage_type': 2, 'attack_type': 2, 'kind': '草系魔法', 'hit_hints': '非必中'},
    90025: {'skill_id': 90025, 'skill': '圣藤之灭', 'pp_max': 5, 'priority': 9, 'power': 120, 'damage_type': 2, 'attack_type': 2, 'kind': '草系魔法', 'hit_hints': '非必中'},
    90026: {'skill_id': 90026, 'skill': '圣藤控制', 'pp_max': 5, 'priority': 11, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '草系变化', 'hit_hints': '非必中'},
    90027: {'skill_id': 90027, 'skill': '灵蔓盾击', 'pp_max': 1, 'priority': 8, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '草系变化', 'hit_hints': '非必中'},
    90028: {'skill_id': 90028, 'skill': '草之守护', 'pp_max': 3, 'priority': 12, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '草系变化', 'hit_hints': '非必中'},
    90029: {'skill_id': 90029, 'skill': '蔓藤舞动', 'pp_max': 8, 'priority': 10, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '草系变化', 'hit_hints': '非必中'},
    90030: {'skill_id': 90030, 'skill': '净化之种', 'pp_max': 5, 'priority': 9, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '草系变化', 'hit_hints': '必中'},
    90031: {'skill_id': 90031, 'skill': '甘露普降', 'pp_max': 5, 'priority': 9, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '水系变化', 'hit_hints': '必中'},
    90032: {'skill_id': 90032, 'skill': '源头活水', 'pp_max': 3, 'priority': 10, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '水系变化', 'hit_hints': '常规'},
    90033: {'skill_id': 90033, 'skill': '绿色幻境', 'pp_max': 5, 'priority': 8, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '草系变化', 'hit_hints': '必中'},
    90034: {'skill_id': 90034, 'skill': '魔叶瞬斩', 'pp_max': 10, 'priority': 8, 'power': 90, 'damage_type': 2, 'attack_type': 2, 'kind': '草系魔法', 'hit_hints': '非必中'},
    90035: {'skill_id': 90035, 'skill': '鼓舞', 'pp_max': 5, 'priority': 9, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '水系变化', 'hit_hints': '常规'},
    90036: {'skill_id': 90036, 'skill': '健步', 'pp_max': 5, 'priority': 8, 'power': None, 'damage_type': 2, 'attack_type': 2, 'kind': '武系魔法', 'hit_hints': '非必中'},
    90037: {'skill_id': 90037, 'skill': '干扰', 'pp_max': 5, 'priority': 11, 'power': 100, 'damage_type': 2, 'attack_type': 2, 'kind': '萌系魔法', 'hit_hints': '非必中'},
    90038: {'skill_id': 90038, 'skill': '神奇把戏', 'pp_max': 10, 'priority': 9, 'power': 90, 'damage_type': 2, 'attack_type': 2, 'kind': '萌系魔法', 'hit_hints': '非必中'},
    90039: {'skill_id': 90039, 'skill': '倾城', 'pp_max': 12, 'priority': 9, 'power': 125, 'damage_type': 2, 'attack_type': 1, 'kind': '萌系魔法', 'hit_hints': '非必中'},
    90040: {'skill_id': 90040, 'skill': '虚诱掩杀', 'pp_max': 6, 'priority': 12, 'power': 80, 'damage_type': 1, 'attack_type': 2, 'kind': '武系物理', 'hit_hints': '必中'},
    90041: {'skill_id': 90041, 'skill': '惜玉', 'pp_max': 15, 'priority': 11, 'power': None, 'damage_type': 3, 'attack_type': 2, 'kind': '武系变化', 'hit_hints': '非必中'},
    90042: {'skill_id': 90042, 'skill': '金秋路霸', 'pp_max': 8, 'priority': 8, 'power': None, 'damage_type': 3, 'attack_type': 2, 'kind': '武系变化', 'hit_hints': '非必中'},
    90043: {'skill_id': 90043, 'skill': '藤蔓缠绕', 'pp_max': 40, 'priority': 8, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '草系变化', 'hit_hints': '非必中'},
    90044: {'skill_id': 90044, 'skill': '寄生种子', 'pp_max': 10, 'priority': 8, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '草系变化', 'hit_hints': '非必中'},
    90045: {'skill_id': 90045, 'skill': '愤怒斩', 'pp_max': 15, 'priority': 8, 'power': 90, 'damage_type': 1, 'attack_type': 1, 'kind': '草系物理', 'hit_hints': '非必中'},
    90046: {'skill_id': 90046, 'skill': '强健体魄', 'pp_max': 20, 'priority': 8, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '武系变化', 'hit_hints': '常规'},
    90047: {'skill_id': 90047, 'skill': '诅咒之爪', 'pp_max': 25, 'priority': 9, 'power': 100, 'damage_type': 1, 'attack_type': 1, 'kind': '武系物理', 'hit_hints': '非必中'},
    90050: {'skill_id': 90050, 'skill': '冰霜映魄', 'pp_max': 6, 'priority': 15, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '冰系变化', 'hit_hints': '常规'},
    90051: {'skill_id': 90051, 'skill': '碎琼乱玉', 'pp_max': 10, 'priority': 8, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '冰系变化', 'hit_hints': '必中'},
    90052: {'skill_id': 90052, 'skill': '裂镜封川', 'pp_max': 10, 'priority': 11, 'power': 80, 'damage_type': 2, 'attack_type': 1, 'kind': '冰系魔法', 'hit_hints': '必中'},
    90053: {'skill_id': 90053, 'skill': '断岳凝天', 'pp_max': 12, 'priority': 10, 'power': 90, 'damage_type': 2, 'attack_type': 2, 'kind': '冰系魔法', 'hit_hints': '必中'},
    90054: {'skill_id': 90054, 'skill': '衔溟缀凇', 'pp_max': 12, 'priority': 9, 'power': 110, 'damage_type': 2, 'attack_type': 1, 'kind': '冰系魔法', 'hit_hints': '非必中'},
    90055: {'skill_id': 90055, 'skill': '暴风雪', 'pp_max': 5, 'priority': 8, 'power': 120, 'damage_type': 2, 'attack_type': 2, 'kind': '冰系魔法', 'hit_hints': '非必中'},
    90056: {'skill_id': 90056, 'skill': '暗冰光线', 'pp_max': 15, 'priority': 8, 'power': 80, 'damage_type': 2, 'attack_type': 2, 'kind': '冰系魔法', 'hit_hints': '非必中'},
    90057: {'skill_id': 90057, 'skill': '嗜血寒冰', 'pp_max': 5, 'priority': 8, 'power': None, 'damage_type': 3, 'attack_type': 1, 'kind': '冰系变化', 'hit_hints': '非必中'},
    90058: {'skill_id': 90058, 'skill': '灭天冰霜', 'pp_max': 5, 'priority': 8, 'power': None, 'damage_type': 2, 'attack_type': 2, 'kind': '冰系魔法', 'hit_hints': '非必中'},
    90059: {'skill_id': 90059, 'skill': '冰晶结界', 'pp_max': 10, 'priority': 9, 'power': 40, 'damage_type': 2, 'attack_type': 2, 'kind': '冰系魔法', 'hit_hints': '非必中'},
    90060: {'skill_id': 90060, 'skill': '霜寒刺骨', 'pp_max': 5, 'priority': 8, 'power': 110, 'damage_type': 2, 'attack_type': 2, 'kind': '冰系魔法', 'hit_hints': '非必中'},
}


def _certain_1585(cast, certain):
    thresh = min(600, 150 + 50 * sum(positive(cast.v).values()))
    if cast.v.hp < thresh:
        return True
    return certain


@register_skill(
    1585,
    name='御龙斩击',
    check_certain=_certain_1585,
    tip='敌现血低于阈值必中且取消威力造 999 固伤回 30% 血，否则威力前追 100 固伤。',
)
def skill_1585(c):
    thresh = min(600, 150 + 50 * sum(positive(c.v).values()))
    if c.i != c.j and c.v.hp < thresh:
        c.power = 0
        c.strike(999)
        c.heal(c.u.maximum * 30 // 100)
    elif c.i != c.j and c.v.hp > 0:
        c.strike(100)


@register_skill(
    1394,
    name='远见明察',
    tip='依敌正面强化总级数造固伤（上限 525）；非强制清除敌正面强化，失败则回血。必中。',
)
def skill_1394(c):
    if c.i == c.j:
        return
    pos_lv = sum(positive(c.v).values())
    dmg = min(525, 60 * pos_lv + c.g.rng.randint(40, 75))
    c.strike(dmg)
    pos_items = len(positive(c.v))
    if pos_items > 0:
        reset(c.v, False)
        failed = len(positive(c.v))
        if failed > 0:
            c.heal(c.u.maximum * 25 * failed // 100)


def _after_1516(cast):
    if cast.l.pop('luori_after', False) and cast.output > 0 and cast.u.hp > 0:
        cast.heal(cast.output * 30 // 100)


@register_skill(
    1516,
    name='落日弓',
    repeats=1,
    independent=('效果',),
    after_handler=_after_1516,
    tip='连续 2 回合发动；首回合+1 物攻（miss 仍生效），次回合必暴并吸取 30% 威力伤害。',
)
def skill_1516(c):
    if not c.follow:
        c.u.change('攻击', 1)
    else:
        c.out['force_crit'] = True
        c.l['luori_after'] = True


def _miss_90010(c):
    c.u.change('攻击', 2)


@register_skill(
    90010,
    name='龙威',
    miss_handler=_miss_90010,
    tip='命中后恐惧对手并降 1 级物防，未命中或恐惧失败则自身物攻 +2。',
)
def skill_90010(c):
    if c.i != c.j:
        res = c.status('恐惧')
        c.v.change('防御', -1, force=False)
        if res not in ('已记录', '已刷新'):
            c.u.change('攻击', 2)


@register_skill(
    90011,
    name='混乱龙息',
    tip='提升对手 1 级物攻并反弹其后手技能，未命中无效。',
)
def skill_90011(c):
    if c.i != c.j:
        c.v.change('攻击', 1)
        if c.first:
            c.l['bounce'] = c.turn


@register_skill(
    90012,
    name='真龙乱舞',
    repeats=2,
    tip='连续 3 回合对对手造成威力伤害。',
)
def skill_90012(c):
    pass


@register_skill(
    90013,
    name='真龙血脉',
    self_target=True,
    tip='净化自身异常状态，回复自身 35% 最大精力。',
)
def skill_90013(c):
    cleanse_status(c.u)
    c.heal(c.u.maximum * 35 // 100)


@register_skill(
    90014,
    name='圣龙恐吓',
    repeats=1,
    automatic=True,
    combo=3,
    tip='首回合命中后下回合无法主动行动并自动必中发动：若对手本回合使用技能则清空其该技能 PP 并造成其当前精力 30% 固伤，若对手换宠或未使用技能则回复自身当前精力等额生命；首回合未命中无任何效果。',
)
def skill_90014(c):
    if not c.follow:
        c.l['cannot_act_turn'] = c.turn + 1
        return
    if c.i == c.j:
        return
    opp = 1 - c.i
    _, opp_mem = c.g.info(opp)
    foe_sel = c.g.selected[opp]
    foe_no_act = (
        foe_sel is None
        or c.g.before[opp] != c.b.teams[opp].active
        or (not c.first and opp_mem['local'].get('cast') is None)
    )
    if foe_no_act:
        c.heal(c.u.hp)
    else:
        c.delete(999, [foe_sel])
        if c.v.hp > 0:
            c.strike(c.v.hp * 30 // 100)


@register_skill(
    90015,
    name='龙之舞',
    self_target=True,
    tip='强化自身 1 级物攻与 1 级速度。',
)
def skill_90015(c):
    c.u.change('攻击', 1)
    c.u.change('速度', 1)


@register_skill(
    90016,
    name='口吐冰莲',
    tip='命中后 30% 概率令对手冰冻，并造成（20+己方等级）点固伤。',
)
def skill_90016(c):
    if c.i != c.j:
        if c.g.rng.randint(1, 100) <= 30:
            c.status('冰冻')
        if c.v.hp > 0:
            c.strike(20 + c.p.level)


@register_skill(
    90020,
    name='变戏法',
    tip='命中后互换双方当前精力值。',
)
def skill_90020(c):
    uhp = min(c.u.maximum, max(1, c.v.hp))
    vhp = min(c.v.maximum, max(1, c.u.hp))
    c.u.hp = uhp
    c.v.hp = vhp


@register_skill(
    90021,
    name='黑洞',
    tip='令对手进入睡眠状态。',
)
def skill_90021(c):
    c.status('睡眠')


@register_skill(
    90022,
    name='总结经验',
    tip='回复自身 100 点精力，复制对手双攻正面强化后重置对手该强化。',
)
def skill_90022(c):
    c.heal(100)
    for st in ('攻击', '魔攻'):
        val = c.v.stages.get(st, 0)
        if val > 0:
            c.u.change(st, val)
            c.v.change(st, mode='reset', force=False)


@register_skill(
    90023,
    name='意念力',
    tip='10% 概率混乱对手。',
)
def skill_90023(c):
    if c.g.rng.randint(1, 100) <= 10:
        c.status('混乱')


@register_skill(
    90024,
    name='灵蔓缠绕',
    tip='命中后造成威力伤害并 50% 概率令对手麻醉。',
)
def skill_90024(c):
    if c.i != c.j and c.g.rng.randint(1, 100) <= 50:
        c.status('麻醉')


def _after_90025(cast):
    if cast.l.pop('_shengten_drain', False) and cast.output > 0 and cast.u.hp > 0:
        cast.heal(cast.output)


@register_skill(
    90025,
    name='圣藤之灭',
    after_handler=_after_90025,
    tip='若对方处于睡眠状态，则命中后回复等于伤害量的精力值。miss 无效。',
)
def skill_90025(c):
    if c.i != c.j and '睡眠' in c.v.ticks:
        c.l['_shengten_drain'] = True


@register_skill(
    90026,
    name='圣藤控制',
    tip='命中后使对方进入睡眠，并降低对方 2 级魔防。miss 无效。',
)
def skill_90026(c):
    if c.i != c.j:
        c.status('睡眠')
        c.v.change('魔防', -2, force=False)


@register_skill(
    90027,
    name='灵蔓盾击',
    tip='对敌方造成 5+0.2*(3-灵蔓护盾pp)*敌最大精力 固伤（未携带灵蔓护盾时恒为 5）。',
)
def skill_90027(c):
    if c.i != c.j:
        shield_slot = next((idx for idx, s in enumerate(c.p.skills) if s.name == '灵蔓护盾'), None)
        if shield_slot is not None:
            shield_pp = c.own[shield_slot]
            dmg = 5 + max(0, 3 - shield_pp) * c.v.maximum * 20 // 100
        else:
            dmg = 5
        c.strike(dmg)


@register_skill(
    90028,
    name='草之守护',
    repeats=2,
    independent=('效果',),
    pierce=True,
    tip='无视护盾与混乱；连续 3 回合发动，首回合免威力伤 1 回合并强置敌正负面、己正面、锁定敌强化 3 回合；后 2 回合随机+1 物攻/魔攻/速度。',
)
def skill_90028(c):
    if not c.follow:
        c.sustain('no_power', 1)
        if c.i != c.j:
            reset_all(c.v, force=True, bypass_lock=True)
        own_reset = reset(c.u, force=True, bypass_lock=True)
        if own_reset > 0:
            foe_team = c.b.teams[1 - c.i]
            for st in ('攻击', '防御', '魔攻', '魔防', '速度', '命中', '闪避'):
                foe_team.lock_stage(st, duration=3, source='caozhishouhu')
    else:
        alive_grass = sum(1 for idx in c.a.bench() if '草' in c.g.spec[c.i][idx].types)
        k = min(2, alive_grass)
        if k > 0:
            for st in c.g.rng.sample(('攻击', '魔攻', '速度'), k):
                c.u.change(st, 1)


@register_skill(
    90029,
    name='蔓藤舞动',
    independent=('效果',),
    tip='束缚对手（免疫+1 魔攻，成功清空最近技 PP 并回己全技 2 PP）；重置敌正面强化，成功则复制，失败则依草系队友与敌正面总级数追固伤。',
)
def skill_90029(c):
    if c.i == c.j:
        return
    res = c.status('束缚')
    if res == '免疫':
        c.u.change('魔攻', 1)
    elif res in ('已记录', '已刷新'):
        if c.last is not None:
            c.delete(99, [c.last])
        c.restore(2)
    before_pos = positive(c.v)
    reset(c.v, False)
    after_pos = positive(c.v)
    if before_pos and not after_pos:
        for st, val in before_pos.items():
            c.u.change(st, val)
    elif before_pos and after_pos:
        bench_grass = sum(1 for idx in c.a.bench() if '草' in c.g.spec[c.i][idx].types)
        dmg = 100 + (50 + 20 * bench_grass) * sum(after_pos.values())
        c.strike(dmg)


@register_skill(
    90030,
    name='净化之种',
    tip='寄生对方，清除对方双攻与双防正面强化。必中。',
)
def skill_90030(c):
    c.status('寄生')
    for st in ('攻击', '魔攻', '防御', '魔防'):
        if c.v.stages.get(st, 0) > 0:
            c.v.change(st, mode='reset', force=False)


@register_skill(
    90031,
    name='甘露普降',
    self_target=True,
    tip='为我方全体存活宠物回复（16%*计算强化的自身魔攻+5~15）精力，水系与神水系回复量+50%。必中。',
)
def skill_90031(c):
    from mechanics import boosted
    ma = int(boosted(c.p.magic, c.u.stages.get('魔攻', 0)))
    base = ma * 16 // 100 + c.g.rng.randint(5, 15)
    for idx, m in enumerate(c.a.members):
        if m.hp <= 0:
            continue
        amt = base * 150 // 100 if (set(c.g.spec[c.i][idx].types) & {'水', '神水'}) else base
        if idx == c.a.active:
            c.heal(amt)
        else:
            m.heal(amt)


@register_skill(
    90032,
    name='源头活水',
    self_target=True,
    tip='回复 100% 最大生命值，但不免疫异常。',
)
def skill_90032(c):
    c.heal(c.u.maximum)


@register_skill(
    90033,
    name='绿色幻境',
    self_target=True,
    repeats=4,
    tip='连续 5 回合内每回合回复自身 15% 最大生命值。必中。',
)
def skill_90033(c):
    c.heal(c.u.maximum * 15 // 100)


@register_skill(
    90034,
    name='魔叶瞬斩',
    independent=('效果',),
    tip='使用后提升自身 1 级魔抗（miss 仍触发）。',
)
def skill_90034(c):
    c.u.change('魔防', 1)


@register_skill(
    90035,
    name='鼓舞',
    self_target=True,
    tip='回复自身与全体存活队友 20% 最大生命值，并随机获得魔攻/闪避/防御中 1~3 项 1 级强化。',
)
def skill_90035(c):
    c.heal(c.u.maximum * 20 // 100)
    for idx in c.a.bench():
        m = c.a.members[idx]
        if m.hp > 0:
            m.heal(m.maximum * 20 // 100)
    k = c.g.rng.randint(1, 3)
    for st in c.g.rng.sample(('魔攻', '闪避', '防御'), k):
        c.u.change(st, 1)


@register_skill(
    90036,
    name='健步',
    tip='造成对方当前血量 50% 的固伤（1 血无效），并提升自身 2 级速度。',
)
def skill_90036(c):
    if c.i != c.j and c.v.hp > 1:
        c.strike(c.v.hp // 2)
    c.u.change('速度', 2)


@register_skill(
    90037,
    name='干扰',
    tip='命中后清除对方双攻正面强化（非强制），并虚弱对方威力伤害 50% 持续 2 回合。',
)
def skill_90037(c):
    if c.i != c.j:
        for st in ('攻击', '魔攻'):
            if c.v.stages.get(st, 0) > 0:
                c.v.change(st, mode='reset', force=False)
        c.r['power_weak'] = {'pct': 50, 'until': c.turn + 1, 'owner': (c.i, c.a.active)}


@register_skill(
    90038,
    name='神奇把戏',
    tip='随机触发：追 15%/35% 敌最大精力固伤、中毒、降 1 魔防或自损最大精力。',
)
def skill_90038(c):
    roll = c.g.rng.randint(1, 5)
    if roll == 1:
        if c.i != c.j:
            c.strike(c.v.maximum * 15 // 100)
    elif roll == 2:
        if c.i != c.j:
            c.strike(c.v.maximum * 35 // 100)
    elif roll == 3:
        if c.i != c.j:
            c.status('中毒')
    elif roll == 4:
        if c.i != c.j:
            c.v.change('魔防', -1, force=False)
    else:
        c.g.hurt[c.i] += c.u.lose(c.u.maximum)


@register_skill(
    90039,
    name='倾城',
    tip='命中后迷惑对方并回复自身 20% 最大精力。miss 无效。',
)
def skill_90039(c):
    if c.i != c.j:
        c.status('迷惑')
    c.heal(c.u.maximum * 20 // 100)


@register_skill(
    90040,
    name='虚诱掩杀',
    tip='必定暴击，提升自身 2 级闪避强化。必中。',
)
def skill_90040(c):
    c.out['force_crit'] = True
    c.u.change('闪避', 2)


@register_skill(
    90041,
    name='惜玉',
    independent=('效果',),
    tip='敌为雌性命中回其 10% 血+1 物防并驱逐；敌为雄性则+2 物攻（miss 仍+2 物攻）。',
)
def skill_90041(c):
    foe_side = 1 - c.i
    foe_slot = c.b.teams[foe_side].active
    gender = _gender_of(c.g.memory[foe_side][foe_slot], c.g.spec[foe_side][foe_slot])
    if gender == '雌':
        if c.i != c.j and c.out.get('check', {}).get('hit', True):
            c.v.heal(c.v.maximum * 10 // 100)
            c.v.change('防御', 1)
            c.b.expel(c.i, c.j)
        else:
            c.u.change('攻击', 2)
    else:
        c.u.change('攻击', 2)


@register_skill(
    90042,
    name='金秋路霸',
    independent=('效果',),
    tip='删敌全 1 回己全 1；尝试清除敌正面成功则偷取，失败则删回量+1；命中双倍反弹本回合所受先手伤。',
)
def skill_90042(c):
    if c.i != c.j:
        had_pos = positive(c.v)
        reset(c.v, False)
        after_pos = positive(c.v)
        if had_pos and not after_pos:
            for st, val in had_pos.items():
                c.u.change(st, val)
            c.delete(1)
            c.restore(1)
        else:
            c.delete(2)
            c.restore(2)
        last_dmg = getattr(c.g, 'last_hurt', [0, 0])[c.i]
        if not c.first and c.out.get('check', {}).get('hit', True) and last_dmg > 0:
            c.strike(last_dmg * 2)
    else:
        c.restore(2)


@register_skill(
    90043,
    name='藤蔓缠绕',
    tip='降低对手速度等级 2 级（非强制）。',
)
def skill_90043(c):
    c.v.change('速度', -2, force=False)


@register_skill(
    90044,
    name='寄生种子',
    tip='命中后给予对方寄生异常，miss 无任何效果。',
)
def skill_90044(c):
    c.status('寄生')


@register_skill(
    90045,
    name='愤怒斩',
    tip='命中后造成威力伤害并提升自身暴击 2 级。',
)
def skill_90045(c):
    c.u.change('暴击', 2)


@register_skill(
    90046,
    name='强健体魄',
    self_target=True,
    tip='强化自身 1 级物攻和物防。',
)
def skill_90046(c):
    c.u.change('攻击', 1)
    c.u.change('防御', 1)


@register_skill(
    90047,
    name='诅咒之爪',
    tip='诅咒对方，免疫或已有诅咒则降低 1 级物防再造成伤害。',
)
def skill_90047(c):
    res = c.status('诅咒')
    if res in ('免疫', '已有'):
        c.v.change('防御', -1, force=False)


@register_skill(
    90055,
    name='暴风雪',
    tip='造成魔法伤害同时，10% 概率冰冻对方。',
)
def skill_90055(c):
    if c.g.rng.randint(1, 100) <= 10:
        c.status('冰冻')


def _after_90056(cast):
    if cast.l.pop('_anbing_hit', False) and cast.v.hp > 0:
        if cast.g.rng.randint(1, 100) <= 50:
            cast.v.change('魔防', -1, force=False)


@register_skill(
    90056,
    name='暗冰光线',
    after_handler=_after_90056,
    tip='命中后 50% 概率降低对手 1 级魔防（先伤害，后降低）。',
)
def skill_90056(c):
    c.l['_anbing_hit'] = True


@register_skill(
    90057,
    name='嗜血寒冰',
    independent=('效果',),
    tip='先对自身造成 10% 当前精力固伤（必中）；若命中，按出手后精力比例概率冰冻对方。',
)
def skill_90057(c):
    from segments import segment
    self_dmg = c.u.hp * 10 // 100
    if self_dmg > 0:
        res = segment(c.g, c.i, self_dmg, source=c.i, skill_element='冰', enemy_skill=False)
        if res.get('output'):
            c.g.recover(False, c.i)
    if c.out.get('check', {}).get('hit', True) and c.u.hp > 0:
        k = c.g.rng.uniform(5.0, 6.5)
        if c.g.rng.random() < k * (c.u.hp // 9) / max(1, c.u.maximum):
            c.status('冰冻')


@register_skill(
    90058,
    name='灭天冰霜',
    tip='命中时若对方处于冰冻状态，造成（20%*敌最大精力*敌魔抗负面等级数）点固伤。',
)
def skill_90058(c):
    if '冰冻' in c.v.ticks:
        md_neg = max(0, -c.v.stages.get('魔防', 0))
        if md_neg > 0:
            c.strike(c.v.maximum * 20 * md_neg // 100)


@register_skill(
    90059,
    name='冰晶结界',
    tip='30% 概率冰冻对方，miss 无任何效果。',
)
def skill_90059(c):
    if c.g.rng.randint(1, 100) <= 30:
        c.status('冰冻')


def _after_90060(cast):
    if cast.l.pop('_shuanghan_drain', False) and cast.output > 0:
        cast.heal(cast.output * 50 // 100)


@register_skill(
    90060,
    name='霜寒刺骨',
    after_handler=_after_90060,
    tip='清除对方正面强化（不穿透），并将伤害的 50% 用于回复自身。miss 无效。',
)
def skill_90060(c):
    reset(c.v, False)
    c.l['_shuanghan_drain'] = True


@register_skill(
    218,
    name='回天',
    target='自身',
    tip='回复自身 50% 最大精力。',
)
def skill_218(c):
    c.heal(c.u.maximum // 2)
