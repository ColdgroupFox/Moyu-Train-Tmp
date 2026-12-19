"""对照 P7.3 的每个检查项。预测使用前态和动作，归类时才读观测。"""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import hp_core
import pp_core
import replay_p73 as source
import stage_core
from audit import Subject
from field_core import duration

# 本地 output/evidence.csv，值中保留论坛楼层。均为有条件的分支，不覆盖战斗引擎。
DRAIN = {1639: (2, '魔与道·27楼'), 1758: (2, '千叶缭乱·34楼'),
         3496: (1, '平波鹤唳首段·204楼')}
HEAL = {1756: (50, None, '森罗幻界·34楼'), 3497: (50, None, '浮影撷秀·204楼'),
        2036: (20, None, '荒川大葬·55楼'), 2646: (60, 600, '黯月凝风·112楼'),
        3910: (50, None, '魔能初现·259楼'), 3983: (50, None, '时尚搭配·281楼')}
BOOST = {445: (2, 2, '阴谋·176楼'), 2035: (0, 1, '紫岩壁垒·55楼'),
         2344: (2, 1, '丹能初现·80楼')}
NAMES = '攻击 防御 魔攻 魔防 速度 命中 闪避 暴击'.split()


def field_step(previous, actions):
    """从上一轮重建值推进，不向客户端结算字段取值。"""
    code, left = previous
    left = duration(left, 0, ending=True)
    state = (code, left) if left else (0, 0)
    steps = []
    for a in actions:
        new = a['weather']
        if not new:
            continue
        ticks = a['skillBgFlag']
        if new == 100 or ticks == 0:
            label, state = '清场' if new == 100 else '零时长', (0, 0)
        else:
            label = '重设同场' if state[0] == new else '覆盖' if state[0] else '新设'
            state = new, ticks
        steps.append(f"块{a['block']} 技能{a['skillId']} {label} {new}/{ticks}")
    return state, steps


def belongs(a, pre):
    return (a['offenseIndex'], a['actorSpecies']) == pre['slot']


def pp_prediction(pre, mine, sid, actions, skills):
    value = pre['pp'].get(str(sid))
    cap = skills.get(sid, (None, None, None))[2]
    if not cap or value is None or not 0 <= value <= cap:
        return None, []
    effects = []
    for a in actions:
        k = a['skillId']
        if a['mine'] != mine:
            if k not in DRAIN or (k == 3496 and a['weather'] != 2):
                continue
            amount, label = DRAIN[k]
            value = pp_core.adjust(value, cap, -amount, protected=sid in pp_core.IMMUNE_IDS)['after']
            effects.append(f'{label} 删{amount}')
        elif belongs(a, pre):
            if k == sid:
                if not value:
                    return None, []
                value = pp_core.payment(value, cap)['remaining']
            elif k == 2715 and any(b['mine'] != mine and b['block'] < a['block'] for b in actions):
                value = pp_core.adjust(value, cap, 1)['after']
                effects.append('王牌突刺后手·120楼 旁槽回1')
    return value, effects


def panel_prediction(kind, pre, own):
    if kind == '精力':
        hp = pre['hp']
        notes = []
        for a in own:
            if a['skillId'] in HEAL:
                rate, cap, label = HEAL[a['skillId']]
                amount = pre['maximum'] * rate // 100
                hp = hp_core.recovery(hp, pre['maximum'], min(amount, cap or amount))['after']
                notes.append(f'{label} 回复{rate}%')
        return hp, notes
    levels = pre['stages'].copy()
    notes = []
    p = Subject(pre['maximum'], pre['hp'], stages=dict(zip(NAMES[:-1], levels)), critical=levels[-1])
    for a in own:
        k = a['skillId']
        if k in BOOST:
            pos, n, label = BOOST[k]
            key = NAMES[pos]
            levels[pos] = p.stages[key] = stage_core.decide(p, key, n)['new']
            notes.append(f'{label} {key}+{n}')
        if k == 3496 and a['weather'] == 2:
            p.stages['速度'] = stage_core.decide(p, '速度', 1)['new']
            if p.stages['速度'] >= 2:
                p.stages['速度'] = stage_core.decide(p, '速度', mode='reset')['new']
            levels[4] = p.stages['速度']
            if levels[0] < 2:
                levels[0] = p.stages['攻击'] = stage_core.decide(p, '攻击', 1)['new']
            notes.append('平波鹤唳·204楼 若首段未受伤且可强化')
    return levels, notes


def explain(c, row, skills, field, steps):
    kind, base, actual = c['key'], c['baseline'], c['observed']
    actions = [a for a in row['actions'] if a['skillType'] == 1]
    if kind == '场地':
        now = row['field'][1]
        visible = (now['weatherId'], now['weatherLeft']) if now['visible'] else (0, 0)
        return ('动作重建相符' if field == visible else '重建冲突',
                list(field), ' → '.join(steps) or '自然倒计时或无场地', list(visible))
    if kind == '顺序':
        if base is None:
            return '证据不足', None, c['detail'], actual
        adjusted = dict(skills)
        notes = []
        for a in actions:
            pre = row['sides'][source.SIDES[0 if a['mine'] else 1]]['before']
            if belongs(a, pre) and '3497' in pre['pp'] and pre['stages'][4] > 0:
                sid = a['skillId']
                name, pri, cap = skills[sid]
                adjusted[sid] = name, pri + 1, cap
                notes.append('浮影撷秀·204楼 正速度强化先手+1')
        if notes:
            pred, reason = source.first(actions, adjusted, row['field'][0])
            if pred is None:
                return '修正后待核', None, '；'.join(notes + [reason]), actual
            return verdict(base, pred, actual, notes)
        return verdict(base, base, actual, [c['detail']])
    side = c['side']
    mine = side == 'clientOwn'
    snap = row['sides'][side]
    pre, post = snap['before'], snap['after']
    if pre['slot'] != post['slot']:
        return '换位隔离', None, f"{pre['slot']} → {post['slot']}", None
    if base is None or actual is None:
        return '证据不足', None, '缺可用前态、普通费用或结算值', actual
    own = [a for a in actions if a['mine'] == mine and belongs(a, pre)]
    if kind in ('PP', '旁槽'):
        pred, notes = pp_prediction(pre, mine, c['skill'], actions, skills)
    else:
        pred, notes = panel_prediction(kind, pre, own)
    if pred is None:
        return '证据不足', None, '扣费顺序或PP上限不明', actual
    if not notes:
        pred = base
        notes = ['无附加规则']
    result, pred, note, actual = verdict(base, pred, actual, notes)
    if kind == '强化':
        changes = [f'{name}{x}→{y}' for name, x, y in zip(NAMES, base, actual) if x != y]
        if changes:
            note += '；观测 ' + '、'.join(changes)
    elif base != actual:
        note += f'；较基础值{actual-base:+d}'
        if kind == '精力' and actual == 0:
            note += '，归零无法推算溢出伤害'
    return result, pred, note, actual


def verdict(base, pred, actual, notes):
    if pred == base:
        tag = '基础一致' if base == actual else '未解释'
    elif pred == actual:
        tag = '条件吻合'
    else:
        tag = '新增冲突' if base == actual else '条件未吻合'
    return tag, pred, '；'.join(notes), actual


def pp_pattern(items, skills):
    """仅按同一方各槽的基线残差描述形态，绝不作为预测输入。"""
    known = [i for i in items if i['基础值'] is not None and i['观测值'] is not None]
    changed = [i for i in known if i['基础值'] != i['观测值']]
    if not changed:
        return ''
    if len(known) != len(items) or len(known) < 2:
        return '可比槽不足'
    if len(changed) == 1:
        return '仅一槽可见变化'
    deltas = [i['观测值'] - i['基础值'] for i in changed]
    delta = max(deltas, key=abs)
    if any(d * delta < 0 for d in deltas):
        return '不同槽增减并存'
    for i in known:
        cap = skills.get(i['技能ID'], (None, None, None))[2]
        if not cap or not 0 <= i['基础值'] <= cap:
            return '上限未知'
        if pp_core.adjust(i['基础值'], cap, delta)['after'] != i['观测值']:
            return '同向非统一变化'
    return f'全槽统一{delta:+d}可拟合'


def continuation(row, chain):
    """只用相邻回合动作构造续段候选，不由结算 PP 决定是否续段。"""
    current = {}
    for a in row['actions']:
        if a['skillType'] != 1 or a['skillId'] not in (614, 2041):
            continue
        side = source.SIDES[0 if a['mine'] else 1]
        pre = row['sides'][side]['before']
        if not belongs(a, pre):
            continue
        key = (side, pre['slot'], a['skillId'])
        limit = 6 if a['skillId'] == 614 else 5
        current[key] = chain.get(key, 0) % limit + 1
    return current


def analyze(path=source.SAMPLE):
    _, skills = source.catalog()
    result = []
    for j, match in enumerate(source.analyze(path), 1):
        field = (0, 0)
        chain = {}
        for row in match['rounds']:
            chain = continuation(row, chain)
            field, steps = field_step(field, row['actions'])
            labels = []
            for a in row['actions']:
                t, sid = a['skillType'], a['skillId']
                name = skills.get(sid, (sid,))[0] if t in (1, 5) else sid
                labels.append(f"{'我' if a['mine'] else '敌'}{name}[{t}]")
            groups = {k: [] for k in source.SIDES}
            for c in row['checks']:
                status, pred, note, actual = explain(c, row, skills, field, steps)
                result.append(dict(局=j, 回合=row['round'], 机制=c['key'], 对象=c['detail'],
                                   原判定=c['status'], 基础值=c['baseline'], 复算值=pred, 观测值=actual,
                                   归类=status, 依据=note, 动作=' → '.join(labels), 摘要=match['digest'],
                                   技能ID=c.get('skill'), 同侧PP形态='', 假设段次=None, 免扣预测=None, 免扣对照=''))
                if c['key'] == 'PP' and c.get('skill') in (614, 2041):
                    pre = row['sides'][c['side']]['before']
                    step = chain.get((c['side'], pre['slot'], c['skill']))
                    result[-1]['假设段次'] = step
                    initial = pre['pp'][str(c['skill'])]
                    if step and step > 1 and initial is not None and actual is not None:
                        result[-1]['免扣预测'] = initial
                        result[-1]['免扣对照'] = '吻合' if initial == actual else '未吻合'
                if c['key'] in ('PP', '旁槽'):
                    groups[c['side']].append(result[-1])
            for group in groups.values():
                pattern = pp_pattern(group, skills)
                for item in group:
                    item['同侧PP形态'] = pattern
    return result


def report(items, out):
    out.mkdir(parents=True, exist_ok=False)
    stats = {}
    for kind in dict.fromkeys(i['机制'] for i in items):
        group = [i for i in items if i['机制'] == kind]
        stats[kind] = {key: dict(Counter(i['归类'] for i in group if i['原判定'] == key))
                       for key in ('一致', '差异', '待核')}
    for name, rows in [('全部归因', items),
                       ('续段候选', [i for i in items if i['假设段次']]),
                       ('新增冲突', [i for i in items if i['归类'] == '新增冲突']),
                       ('条件吻合', [i for i in items if i['归类'] == '条件吻合']),
                       ('差异复核', [i for i in items if i['原判定'] == '差异' or i['归类'] in ('新增冲突','重建冲突')]),
                       ('场地链', [i for i in items if i['机制'] == '场地'])]:
        with (out / (name + '.csv')).open('w', newline='', encoding='utf-8-sig') as f:
            writer = csv.DictWriter(f, fieldnames=items[0])
            writer.writeheader()
            for row in rows:
                # 转义可由外部日志影响的表格字符串。
                writer.writerow({k: "'" + v if isinstance(v, str) and v.lstrip().startswith(('=', '+', '-', '@'))
                                 else v for k, v in row.items()})
    (out / '统计.json').write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding='utf8')
    return stats


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip', type=Path, nargs='?', default=source.SAMPLE)
    parser.add_argument('-o', required=True, type=Path)
    args = parser.parse_args()
    print(report(analyze(args.zip), args.o))
