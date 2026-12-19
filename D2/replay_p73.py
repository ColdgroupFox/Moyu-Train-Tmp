"""P7.3 研究附件单步对照。每个结算独立从前一条可见状态开始。"""
import argparse
import csv
import hashlib
import json
from collections import Counter
from itertools import product
from pathlib import Path

import field_core
import mechanics
import pp_core
import stage_core
from audit import Subject
from base_panel import NATURE, BONDS, STATS
from replay_p72 import exported_attachments

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / 'fixtures/p73/four.zip'
DIGEST = '91a20e7d0e5dde3a18d5401beb3794a579a0688c7d2c1117fa1b298f16508abd'
FIELDS = 'bagMaxHp panelAttack panelDefense panelMagic panelMagicDefense panelSpeed'.split()
SIDES = ('clientOwn', 'clientRival')


def catalog():
    def rows(name):
        with (ROOT.parent / 'output' / name).open(encoding='utf-8-sig') as f:
            yield from csv.DictReader(f)
    pets = {int(p['pet_id']): p for p in rows('pets.csv') if p['pet_id']}
    # 本批日志涉及、天梯表未收录的槽位。取自本地摸鱼 spirit_skills.json。
    skills = {437: ('黑洞', 8, 10), 1042: ('极光十字', 8, 5), 1097: ('光之守护', 15, 5),
              1252: ('干扰', 11, 5), 1433: ('虚诱掩杀', 12, 6), 1554: ('倾城', 9, 12),
              1657: ('惜玉', 11, 15), 1698: ('金秋路霸', 8, 8)}
    for s in rows('skills.csv'):
        if s['skill_id'] and s['priority'] and s['pp_max']:
            skills[int(s['skill_id'])] = s['skill'], int(s['priority']), int(s['pp_max'])
    return pets, skills


def panel_options(p, base):
    # 协议数组的最后一项才是精力。枚举整套合法配置，不能给每项单独选性格。
    stats = [int(base[k]) for k in 'hp atk def ma md spd'.split()]
    def reorder(k):
        a = p[k]
        return a[-1:] + a[:-1]
    iv, ev = reorder('talents'), reorder('efforts')
    candidates = []
    for up, down in sorted(set(map(tuple, NATURE.values()))):
        options = []
        for i, key in enumerate(FIELDS):
            factor = 100 + 10 * ((i == up) - (i == down))
            opts = []
            for bond in ([0] if i == 5 else range(0, 31, 10)):
                bag = mechanics.stat(stats[i], iv[i], ev[i], 100, hp=i == 0, bond=bond, nature=factor)
                gear = p[key] - bag
                if gear in (0, (120, 90, 90, 90, 90, 0)[i]):
                    opts.append((bond, gear))
            if not opts:
                break
            options.append(opts)
        if len(options) != 6:
            continue
        for combo in product(*options):
            bonds, gear = zip(*combo)
            if gear[1] + gear[3] > 90 or gear[2] + gear[4] > 90:
                continue
            for relation in BONDS.values():
                chosen = [v - 10 * (i in relation) for i, v in enumerate(bonds)]
                if min(chosen) >= 0 and max(chosen) <= 20 and sum(chosen) <= 50:
                    candidates.append((gear, bonds, up, down))
                    break
    return candidates


def identity(p):
    return p['index'], p['id']


def active(p):
    mechanics.hp_change(p['hp'], p['maxHp'], 0)
    if len(p['stages']) != 8:
        raise ValueError('强化数组长度错误')
    for stage in p['stages']:
        mechanics.integer(stage, -6, 6)
    for slot in p['skills']:
        if slot['pp'] is not None:
            mechanics.integer(slot['pp'])
    return dict(slot=identity(p), hp=p['hp'], maximum=p['maxHp'],
                pp={str(x['id']): x['pp'] for x in p['skills']}, stages=p['stages'])


def first(actions, skills, field):
    if len(actions) != 2 or {a['mine'] for a in actions} != {True, False}:
        return None, '多动作或单侧行动'
    pri = [skills.get(a['skillId'], ('', None, None))[1] for a in actions]
    if None in pri or not all(1 <= x <= 15 for x in pri):
        return None, '缺先手值'
    if pri[0] == pri[1]:
        return None, '同先手缺对方速度'
    name = field['name'] or ''
    if '迷雾' in name or (field['visible'] and not name):
        return None, '场地修正未知'
    winner, reason = mechanics.order(*(mechanics.Action(n, 0) for n in pri),
                                     environment='梦境' if '梦境' in name and field['visible'] else '')
    return actions[winner]['mine'], reason


def probes(sides, actions, field, skills):
    """论坛 27、204 楼的条件假设。只按行动与前态选择，不用结算值反推触发。"""
    out = []
    def record(what, predicted, observed):
        out.append([what, predicted, observed, '吻合' if predicted == observed else '未吻合'])
    for a in actions:
        me, them = SIDES if a['mine'] else SIDES[::-1]
        pre, post = (sides[me][x] for x in ('before', 'after'))
        before, after = (sides[them][x] for x in ('before', 'after'))
        if (a['offenseIndex'], a['actorSpecies']) != pre['slot']:
            continue
        if a['skillId'] == 1639 and before['slot'] == after['slot']:
            for sid, value in before['pp'].items():
                name, _, cap = skills.get(int(sid), (sid, None, None))
                if not cap or value is None or value > cap or sid not in after['pp']:
                    continue
                remaining = value
                recovery = False
                for b in actions:
                    if b is a:
                        remaining = pp_core.adjust(remaining, cap, -2,
                                                   protected=int(sid) in pp_core.IMMUNE_IDS)['after']
                    elif b['mine'] != a['mine']:
                        if str(b['skillId']) == sid:
                            if remaining == 0:
                                break
                            remaining = pp_core.payment(remaining, cap)['remaining']
                        elif b['skillId'] == 2715 and b['block'] > a['block']:
                            recovery = True
                            remaining = pp_core.adjust(remaining, cap, 1)['after']
                else:
                    label = '魔与道若群删2' + ('且王牌突刺后手回其他槽1' if recovery else '')
                    record(label + '·' + name, remaining, after['pp'][sid])
        if a['skillId'] == 3497 and pre['slot'] == post['slot']:
            record('浮影撷秀若召阴雨且无覆盖', ['阴雨天气', 6], [field['name'], field['weatherLeft']])
        if a['skillId'] == 3496 and pre['slot'] == post['slot']:
            p = Subject(pre['maximum'], pre['hp'], stages={'速度': pre['stages'][4]})
            speed = stage_core.decide(p, '速度', 1)['new']
            p.stages['速度'] = speed
            if speed >= 2:
                speed = stage_core.decide(p, '速度', mode='reset')['new']
            record('平波鹤唳若首段未受伤且无锁强·速度槽4', speed, post['stages'][4])
            record('平波鹤唳若首段召阴雨且无覆盖', ['阴雨天气', 3], [field['name'], field['weatherLeft']])
    return out


def compare(d, skills):
    events = d['events']
    if not d['roundsEnabled'] or d['dropped'] or d['omitted'] or events[0]['phase'] != 'start':
        raise ValueError('需要完整逐回合记录')
    previous = events[0]
    rows = []
    for e in events[1:]:
        if e['phase'] in ('ready', 'switch', 'team'):
            if all(e.get(k) for k in SIDES):
                previous = e
            continue
        if e['phase'] != 'result' or e['resultRound'] != len(rows) + 1:
            raise ValueError('回合缺失或乱序')
        actions = [a for a in e['rawActions'] if a['skillType'] == 1]
        old, now = previous['clientField'], e['clientField']
        expected, reason = first(actions, skills, old)
        observed = actions[0]['mine'] if actions else None
        checks = []
        def check(key, pred, actual, detail='', **context):
            status = '待核' if pred is None or actual is None else '一致' if pred == actual else '差异'
            checks.append(dict(key=key, baseline=pred, observed=actual, status=status, detail=detail, **context))
        check('顺序', expected, observed, reason)
        if old['visible']:
            left = field_core.duration(old['weatherLeft'], 0, ending=True)
            check('场地', [old['weatherId'], left] if left else [],
                  [now['weatherId'], now['weatherLeft']] if now['visible'] else [], '仅自然倒计时')
        else:
            check('场地', None, now['weatherLeft'], '前态无可见场地')
        sides = {}
        for mine, k in zip((True, False), SIDES):
            pre, post = active(previous[k]), active(e[k])
            sides[k] = dict(before=pre, after=post)
            who = '我' if mine else '敌'
            if pre['slot'] != post['slot']:
                for kind in ('精力', '强化', 'PP'):
                    check(kind, None, None, who + '换位或变身', side=k)
                continue
            hp = mechanics.hp_change(pre['hp'], pre['maximum'], 0).after
            check('精力', hp if pre['maximum'] == post['maximum'] else None, post['hp'], who, side=k)
            check('强化', pre['stages'], post['stages'], who, side=k)
            for sid, current in pre['pp'].items():
                casts = [a for a in actions if a['mine'] == mine and a['skillId'] == int(sid)
                         and (a['offenseIndex'], a['actorSpecies']) == pre['slot']]
                name, _, maximum = skills.get(int(sid), (sid, None, None))
                cost = None
                if len(casts) == 1 and maximum and current is not None and 0 < current <= maximum:
                    cost = pp_core.payment(current, maximum)['remaining']
                check('PP' if casts else '旁槽', cost if casts else current, post['pp'].get(sid),
                      who + name, side=k, skill=int(sid))
        rows.append(dict(round=e['resultRound'], source=previous['phase'], field=[old, now],
                         probes=probes(sides, actions, now, skills),
                         actions=e['rawActions'], sides=sides, checks=checks))
        previous = e
    if len(rows) != d['resultCount']:
        raise ValueError('结算数不符')
    return rows


def analyze(path=SAMPLE):
    if path == SAMPLE and hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError('固定样本摘要不符')
    pets, skills = catalog()
    matches = []
    for digest, d in exported_attachments(path).items():
        rounds = compare(d, skills)
        panels = []
        panel = d['events'][0].get('panel') or {}
        for p in panel.get('pets', []):
            base = pets.get(p['id'])
            valid = panel.get('fresh') and p['matched'] and base and all(p.get(k) is not None for k in FIELDS)
            opts = panel_options(p, base) if valid else []
            observed = sorted({e['clientOwn']['maxHp'] for e in d['events']
                               if e.get('clientOwn') and identity(e['clientOwn']) == identity(p)})
            panels.append(dict(name=base['pet'] if base else str(p['id']), snapshot=p,
                               gear=sorted(set(x[0] for x in opts)), candidates=opts,
                               hp50=p['bagMaxHp'] + 50 if valid else None, observed=observed))
        matches.append(dict(digest=digest, panels=panels, rounds=rounds))
    return matches


def summary(matches):
    return {k: dict(Counter(c['status'] for m in matches for r in m['rounds']
                            for c in r['checks'] if c['key'] == k))
            for k in ['精力', 'PP', '旁槽', '顺序', '强化', '场地']}


def reports(matches, folder):
    pets, skills = catalog()
    def pet(s):
        return pets.get(s, {}).get('pet', str(s))

    def show(x):
        if type(x) is bool:
            return '我方' if x else '对方'
        if isinstance(x, (list, tuple)):
            return '/'.join(map(str, x)) or '无'
        return '未知' if x is None else str(x)

    def action(a):
        t, sid = a['skillType'], a['skillId']
        label = skills.get(sid, (str(sid),))[0] if t in (1, 5) else str(sid)
        return f"{show(a['mine'])}{pet(a['actorSpecies'])}·{label}(类型{t})"

    panels, rounds, checks, probes_out = [], [], [], []
    for j, m in enumerate(matches, 1):
        for p in m['panels']:
            x = p['snapshot']
            panels.append([j, p['name'], *[x[k] for k in FIELDS], p['hp50'], show(p['observed']),
                           ' 或 '.join(map(show, p['gear'])) or '待核'])
        for row in m['rounds']:
            prefix = [j, row['round']]
            cells = []
            for c in row['checks']:
                checks.append(prefix + [c['key'], c['detail'], show(c['baseline']), show(c['observed']), c['status']])
            for label, pred, value, verdict in row['probes']:
                probes_out.append(prefix + [label, show(pred), show(value), verdict])
            for kind in ('顺序', '精力', 'PP', '旁槽', '强化', '场地'):
                parts = []
                for c in row['checks']:
                    if c['key'] == kind:
                        parts.append(f"{c['detail']} {show(c['baseline'])}→{show(c['observed'])} {c['status']}")
                cells.append('；'.join(parts) or '无')
            rounds.append(prefix + [row['source'], ' → '.join(map(action, row['actions'])), *cells])
    for name, header, data in [
        ('面板', ['局','宠物', *STATS,'预计精力上限','观测上限','已计入装备候选（六维顺序）'], panels),
        ('逐回合', ['局','回合','前态','动作','顺序（基线→观测）','精力','施放槽PP','其他槽PP','强化','场地'], rounds),
        ('逐项', ['局','回合','机制','说明','基础预测','微端记录','对照'], checks),
        ('条件复算', ['局','回合','假设','预测','微端记录','对照'], probes_out)]:
        with (folder / (name + '.csv')).open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerows(data)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip', nargs='?', type=Path, default=SAMPLE)
    parser.add_argument('-o', type=Path, required=True)
    args = parser.parse_args()
    matches = analyze(args.zip)
    args.o.mkdir(parents=True, exist_ok=False)
    reports(matches, args.o)
    (args.o / 'details.json').write_text(json.dumps(matches, ensure_ascii=False, indent=2), encoding='utf8')
    totals = summary(matches)
    (args.o / 'summary.json').write_text(json.dumps(totals, ensure_ascii=False, indent=2), encoding='utf8')
    print(totals)
