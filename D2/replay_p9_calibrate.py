"""P9 全图鉴引擎实战录像对拍校准：先手顺序全量对拍 + 宠物插件引擎伤害区间对拍。"""
import argparse
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import ladder
import pets as pet_reg
import replay_p83 as q
import replay_p85 as p85
from extensions214 import cast_ground
from phases import sustain

_STAGE_NAMES = ('攻击', '防御', '魔攻', '魔防', '速度', '命中', '闪避')
_REPLAY_SKILL_ALIAS = {
    1878: 90028,  # 圣灵草王 · 草之守护
    1879: 90029,  # 圣灵草王 · 蔓藤舞动
}
_GUARD_SUSTAIN_KEY = {
    3810: 'yaojie',
    3699: 'pianruo',
    3807: 'jishou_dr',
    3267: 'shanzhi',
    2104: 'no_power',
    3694: 'dichen',
    3489: 'guizi',
    3490: 'xinglin',
    1877: 'negative',
    2646: 'anyue_swap',
    2647: 'changyu_fixed_red',
    2710: 'jichou_active',
    2330: 'fuguang',
    1838: 'panyan',
    1839: 'lieshi',
    3968: 'goutu',
    2855: 'riyue',
    2796: 'youming',
    3497: 'fuying',
    3910: 'park',
    3634: 'tengwu',
    3069: 'zhangmanwu',
    3070: 'mengsheng',
    3438: 'nahuo',
    3942: 'jiannuan_active',
    3943: 'qizhu_active',
    3746: 'paint',
    3907: 'tanchi_active',
    3276: 'guzhua_active',
}


def _first_active_actions(event):
    """提取本回合双方首次主动出招（skillType == 1）。"""
    first = {}
    order = []
    for b in event.get('blocks', []):
        if b.get('kind') == 'action' and b.get('skillType') == 1:
            side = b.get('actor', {}).get('side')
            if side in ('self', 'rival') and side not in first:
                first[side] = b.get('skillId')
                order.append(side)
    return first, order


def audit_turn_order(docs, raw, pets, skills):
    """对拍全部回合的先手顺序。"""
    rows = []
    diffs = []
    for j, (k, d) in enumerate(docs.items(), 1):
        m = q.p.inspect(d, raw[k])
        observed = {e['round']: e for e in q.p.raw.settlements(m)}
        for n, view, panel, reqs in q.contexts(d, m):
            ev = observed.get(n)
            if not view or not ev:
                continue
            first, order = _first_active_actions(ev)
            if len(order) < 2:
                continue
            actual_first = order[0]
            own = view['clientOwn']
            riv = view['clientRival']
            s_own = skills.get((own['id'], first['self']))
            s_riv = skills.get((riv['id'], first['rival']))
            if not s_own or not s_riv:
                continue
            p_own = int(s_own['priority'])
            p_riv = int(s_riv['priority'])
            f = view['clientField']
            fname = (f['name'] or '').removesuffix('天气').removesuffix('环境') if f['visible'] else ''
            if fname == '迷雾':
                if s_own['kind'].startswith('幽灵'):
                    p_own += 1
                if s_riv['kind'].startswith('幽灵'):
                    p_riv += 1

            own_types = q.types(pets[own['id']]) if own['id'] in pets else ()
            riv_types = q.types(pets[riv['id']]) if riv['id'] in pets else ()

            if p_own != p_riv:
                if fname == '梦境':
                    cat = '梦境反转可比'
                    pred = 'rival' if p_own > p_riv else 'self'
                else:
                    cat = '严格先手可比'
                    pred = 'self' if p_own > p_riv else 'rival'
            elif fname == '疾风' and (('翼' in own_types) != ('翼' in riv_types)):
                cat = '疾风翼系可比'
                pred = 'self' if '翼' in own_types else 'rival'
            else:
                cat = '同速/非严格'
                pred = ''

            match = (pred == actual_first) if pred else True
            row = {
                '局': j,
                '回合': n,
                '分类': cat,
                '场地': fname or '无',
                '己方技能': s_own['skill'],
                '己方先手': p_own,
                '敌方技能': s_riv['skill'],
                '敌方先手': p_riv,
                '预测先手': pred or '-',
                '实际先手': actual_first,
                '一致': '是' if match else '否',
            }
            rows.append(row)
            if pred and not match:
                diffs.append(row)
    return rows, diffs


def _load_fighter(pid, pets_cat, chosen_sid=None, talent_id=None):
    name = pets_cat[pid]['pet']
    if name not in pet_reg.REGISTRY:
        return None
    pl = pet_reg.get_plugin(name)
    skills = list(pl.default_skills)
    if chosen_sid is not None:
        mapped = _REPLAY_SKILL_ALIAS.get(chosen_sid, chosen_sid)
        if mapped in pl.allowed_skills() and mapped not in skills:
            skills[0] = mapped
        elif mapped in skills:
            pass
        else:
            return None
    return ladder.load(name, skills=tuple(skills), talent_id=talent_id)


def _apply_view_to_team(g, side, view_side, guard_turns_default=6):
    front = g.battle.teams[side].front
    front.maximum = max(1, int(view_side['maxHp']))
    front.hp = min(front.maximum, max(0, int(view_side['hp'])))
    stages = view_side.get('stages') or [0] * 8
    front.stages.clear()
    for idx, st_name in enumerate(_STAGE_NAMES):
        val = int(stages[idx])
        if val:
            front.stages[st_name] = max(-6, min(6, val))
    if len(stages) >= 8 and stages[7]:
        front.critical = max(0, min(2, int(stages[7])))

    loc = g.memory[side][0].setdefault('local', {})
    pet = g.info(side)[0]
    for gd in view_side.get('guards', []):
        gsid = gd.get('skillId')
        key = _GUARD_SUSTAIN_KEY.get(gsid)
        if key:
            turns = int(gd.get('turns') or guard_turns_default)
            sustain(loc, key, max(1, turns), 0, g.turn)
            if gsid == 2646:
                loc['anyue_mode'] = 'mag_to_phys' if pet.defense >= pet.resist else 'phys_to_mag'


class _HitConditionedCast(ladder.Cast):
    """仅供已命中单击的区间试算。保留必闪、免疫、致盲和零概率。"""
    def check(self):
        with patch.object(self.g.rng, 'randrange', return_value=0):
            return super().check()


def _simulate_engine_span(view, panel, x, pets_cat, *, foe_talent_id=None, atk_delta=0, def_delta=0, foe_anyue_mode=None, tracked=None, defense_bounds=None):
    """用真实 LadderGame + PetPlugin 引擎计算该击的 [下限, 上限]。"""
    own_v = view['clientOwn']
    riv_v = view['clientRival']
    if tracked is None:
        own_f = _load_fighter(own_v['id'], pets_cat, chosen_sid=x['技能'])
        riv_f = _load_fighter(riv_v['id'], pets_cat, talent_id=foe_talent_id)
    else:
        own_f, riv_f = (tracked.spec[i][t.active] for i,t in enumerate(tracked.battle.teams))
    if own_f is None or riv_f is None:
        return None

    # 还原己方场下存活队友（供圣灵草王等依赖队友属性/存活数的插件使用）
    own_team = [own_f]
    if panel and tracked is None:
        for (slot, pid), _ in sorted(panel.items()):
            if pid != own_v['id'] and pid in pets_cat:
                mate = _load_fighter(pid, pets_cat)
                if mate is not None and len(own_team) < 6:
                    own_team.append(mate)

    skill_sid = _REPLAY_SKILL_ALIAS.get(x['技能'], x['技能'])
    chosen_skill = next((s for s in own_f.skills if s.sid == skill_sid), None)
    if chosen_skill is None:
        return None

    magic = (x['类别'] == '魔法')
    atk_key = 'panelMagic' if magic else 'panelAttack'
    pet_panel = panel.get((x['己格'], own_v['id'])) if panel else None
    gear_opts = {v[0][3 if magic else 1] for v in q.p.source.panel_options(pet_panel, pets_cat[own_v['id']])} if pet_panel else set()
    min_gear = min(gear_opts) if gear_opts else 0
    base_def_phys = int(pets_cat[riv_v['id']]['def'])
    base_def_mag = int(pets_cat[riv_v['id']]['md'])
    from mechanics import stat as calc_stat
    phys_lo = calc_stat(base_def_phys, 0, 0, 100, nature=90, bond=0, gear=0, guardian=50)
    phys_hi = calc_stat(base_def_phys, 31, 252, 100, nature=110, bond=30, gear=90, guardian=50)
    mag_lo = calc_stat(base_def_mag, 0, 0, 100, nature=90, bond=0, gear=0, guardian=50)
    mag_hi = calc_stat(base_def_mag, 31, 252, 100, nature=110, bond=30, gear=90, guardian=50)
    if defense_bounds is not None:
        if tracked is None:
            raise ValueError('固定装备区间需要已还原阵容')
        (phys_lo,phys_hi),(mag_lo,mag_hi)=defense_bounds

    is_crit = (x['分支'] == '暴击')
    field_name = x['场地']
    outputs = []
    for roll_val in (80, 100):
        cur_own = own_f
        if defense_bounds is None and pet_panel and pet_panel.get(atk_key):
            atk_val = pet_panel[atk_key] + 50 + (0 if roll_val == 80 else max(0, 90 - min_gear))
            cur_own = ladder.replace(cur_own, magic=atk_val) if magic else ladder.replace(cur_own, attack=atk_val)
        cur_riv = ladder.replace(
            riv_f,
            defense=phys_hi if roll_val == 80 else phys_lo,
            resist=mag_hi if roll_val == 80 else mag_lo,
        )
        if tracked is None:
            cur_team = [cur_own] + own_team[1:]
            g = ladder.LadderGame([cur_team, [cur_riv]], seed=42)
            _apply_view_to_team(g, 0, own_v)
            _apply_view_to_team(g, 1, riv_v)
        else:
            from copy import deepcopy
            g = deepcopy(tracked)
            g.turn += 1
            g.hurt = [0,0]
            g.hurt_power = [0,0]
            g.hurt_fixed = [0,0]
            g.last_hurt = [0,0]
            g.switching = [False,False]
            g.before = [team.active for team in g.battle.teams]
            slot = next(i for i,s in enumerate(own_f.skills) if s.sid == skill_sid)
            g.selected = [slot,None]
            g.prepare_history(['m'+str(slot),'wait'])
            for i in (0,1):
                pet,mem = g.info(i)
                pet_reg.get_plugin(pet.name).on_round_prepare(g,i,pet,mem)
            g.spec = tuple(tuple(front if k == g.battle.teams[i].active else pet
                                 for k,pet in enumerate(g.spec[i]))
                           for i,front in enumerate((cur_own,cur_riv)))
            chosen_skill = next(s for s in g.info(0)[0].skills if s.sid == skill_sid)
        if foe_anyue_mode is not None:
            g.memory[1][0].setdefault('local', {})['anyue_mode'] = foe_anyue_mode
        if field_name and tracked is None:
            cast_ground(g, 0, field_name, 6, True)
        g.first = 0 if x.get('首个主动块', True) else 1
        # 注入扣血前已知强化变化（仅在全分支试算口径下非零）
        if atk_delta:
            st_k = '魔攻' if x['类别'] == '魔法' else '攻击'
            cur = g.battle.teams[0].front.stages.get(st_k, 0)
            g.battle.teams[0].front.stages[st_k] = max(-6, min(6, cur + atk_delta))
        if def_delta:
            st_k = '魔防' if x['类别'] == '魔法' else '防御'
            cur = g.battle.teams[1].front.stages.get(st_k, 0)
            g.battle.teams[1].front.stages[st_k] = max(-6, min(6, cur + def_delta))

        hp_before = g.battle.teams[1].front.hp
        cls = ladder.Cast if tracked is None else _HitConditionedCast
        cast = cls(g, g.battle, 0, chosen_skill, False, 1)
        with ExitStack() as stack:
            stack.enter_context(patch('ladder.critical', return_value=(100 if is_crit else 0, is_crit)))
            if tracked is None:
                stack.enter_context(patch.object(g.rng, 'randint', return_value=roll_val))
            else:
                original = g.rng.randint
                def draw(a,b):
                    return roll_val if (a,b)==(80,100) else original(a,b)
                stack.enter_context(patch.object(g.rng, 'randint', side_effect=draw))
            cast.run()
        hp_after = g.battle.teams[1].front.hp
        pw_events = [e for e in cast.out.get('events', []) if e.get('event') == '威力']
        if pw_events:
            loss = sum(
                max(0, e.get('hp_before', 0) - 1) if e.get('rescued') else e.get('hp_loss', 0)
                for e in pw_events
            )
        else:
            loss = max(0, hp_before - hp_after)
        outputs.append(loss)

    return min(outputs), max(outputs)


def _judge(val, lo, hi):
    if lo <= val <= hi:
        return '区间内'
    return '偏低' if val < lo else '偏高'


def run(path: Path):
    raw = {}
    docs = q.p.raw.exported_attachments(path, raw)
    pets_cat = q.p.source.catalog()[0]
    skills_cat = q.catalog()

    order_rows, order_diffs = audit_turn_order(docs, raw, pets_cat, skills_cat)

    # 先跑 P8.5 得到全部 36 次严格可比击
    p85_tables, p85_summary = p85.run(path)
    p85_details = p85_tables['强化时点试算']

    # 建立 (局, 回合) -> view/panel 索引
    ctx_map = {}
    for j, (k, d) in enumerate(docs.items(), 1):
        m = q.p.inspect(d, raw[k])
        for n, view, panel, _ in q.contexts(d, m):
            ctx_map[(j, n)] = (view, panel)

    # 重建预测字段（复用 P8.5 逐击评分）
    scored_map = {(r['局'], r['回合']): r for r in p85_tables['逐击评分']}

    calibrate_rows = []
    residuals = []
    for det in p85_details:
        key = (det['局'], det['回合'])
        view, panel = ctx_map[key]
        sc = scored_map[key]
        actual = det['实际扣血']

        strict_span = _simulate_engine_span(view, panel, sc, pets_cat)
        if strict_span is None:
            p9_lo, p9_hi, p9_res = sc['下限'], sc['上限'], '未覆盖回退P8.5'
        else:
            p9_lo, p9_hi = strict_span
            p9_res = _judge(actual, p9_lo, p9_hi)

        # 全分支口径：包含已知扣血前强化变化 & 枚举对手双血脉（如塞勒姆）
        riv_id = view['clientRival']['id']
        riv_name = pets_cat[riv_id]['pet']
        talents = ladder._load_with_con if False else None
        cand_spans = []
        import sqlite3
        with sqlite3.connect(ladder.DB.resolve().as_uri() + '?mode=ro', uri=True) as con:
            tids = [r[0] for r in con.execute('SELECT talent_id FROM talents WHERE pet=?', (riv_name,))] or [None]
        has_anyue = any(gd.get('skillId') == 2646 for gd in view['clientRival'].get('guards', []))
        anyue_modes = ('mag_to_phys', 'phys_to_mag') if has_anyue else (None,)
        for tid in tids:
            for am in anyue_modes:
                sp = _simulate_engine_span(
                    view, panel, sc, pets_cat,
                    foe_talent_id=tid,
                    atk_delta=det['攻阶变化'],
                    def_delta=det['防阶变化'],
                    foe_anyue_mode=am,
                )
                if sp is not None:
                    cand_spans.append(sp)
        if cand_spans:
            full_lo = min(s[0] for s in cand_spans)
            full_hi = max(s[1] for s in cand_spans)
            full_res = _judge(actual, full_lo, full_hi)
        else:
            full_lo, full_hi, full_res = p9_lo, p9_hi, p9_res

        row = {
            '局': det['局'],
            '回合': det['回合'],
            '技能': det['技能'],
            '对手': det['对手'],
            '场地': det['场地'] or '无',
            '分支': det['分支'],
            '实际扣血': actual,
            'P85区间': f"{det['下限']}~{det['上限']}",
            'P85结果': det['结果'],
            'P9严格区间': f"{p9_lo}~{p9_hi}",
            'P9严格结果': p9_res,
            'P9全分支区间': f"{full_lo}~{full_hi}",
            'P9全分支结果': full_res,
            '前态防控': det['前态防控技能'],
            '扣血前变化': det['扣血前变化'],
        }
        calibrate_rows.append(row)
        if p9_res != '区间内':
            residuals.append(row)

    order_strict = [r for r in order_rows if r['分类'] != '同速/非严格']
    order_ok = sum(1 for r in order_strict if r['一致'] == '是')
    summary = {
        '局数': len(docs),
        '总回合': p85_summary['回合'],
        '先手总对拍回合': len(order_rows),
        '先手严格可比回合': len(order_strict),
        '先手严格一致': order_ok,
        '先手严格准确率': round(order_ok / max(1, len(order_strict)), 4),
        '先手差异数': len(order_diffs),
        '伤害严格可比击数': len(calibrate_rows),
        'P85严格前态结果': dict(Counter(r['P85结果'] for r in calibrate_rows)),
        'P9严格前态结果': dict(Counter(r['P9严格结果'] for r in calibrate_rows)),
        'P9全分支结果': dict(Counter(r['P9全分支结果'] for r in calibrate_rows)),
    }
    tables = {
        '先手顺序对拍': order_rows,
        '先手差异': order_diffs,
        '伤害引擎对拍': calibrate_rows,
        'P9残差复核': residuals,
    }
    return tables, summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('-o', type=Path, required=True)
    args = parser.parse_args()
    q.p.write(*run(args.archive), args.o)
