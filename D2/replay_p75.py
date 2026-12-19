"""P7.5 按本地请求、回执和逐块结算核查 PP。"""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import pp_core
import replay_p72 as raw
import replay_p73 as source
from replay_p74 import continuation


def paired(folder, archive):
    exports = raw.exported_attachments(archive)
    files = defaultdict(list)
    for f in folder.rglob('*.jsonl'):
        side = f.with_suffix('.evidence.json')
        if side.exists() and side.stat().st_size <= 4194304:
            files[hashlib.sha256(side.read_bytes()).hexdigest().upper()].append(f)
    for j, sample in enumerate(source.analyze(archive), 1):
        key = sample['digest']
        if len(files[key]) != 1:
            raise ValueError(f'第{j}局原录像候选数 {len(files[key])}，需要唯一配对')
        matches, errors = raw.normalize(files[key][0])
        if errors or len(matches) != 1:
            raise ValueError('原录像解析异常或含多场')
        match = matches[0]
        if any(i['reason'] != 'unknown_side' for i in match['issues']):
            raise ValueError('原录像不完整')
        if any(b['actor']['side'] is None for t in raw.settlements(match)
               for b in t['blocks'] if b['kind'] == 'action'):
            raise ValueError('无法识别动作方')
        raw.attach(match, exports[key])
        yield j, sample, match


def choice(events, pre):
    req = [e for e in events if e['kind'] == 'request' and e['skillType'] == 1]
    ack = [e for e in events if e['kind'] == 'ack' and e['requestType'] == 1]
    if not req and not ack:
        return None
    if len(ack) != 1 or len({(e['slot'], e['skillId']) for e in req}) != 1:
        return None
    a, q = ack[0], req[0]
    sid = q['skillId']
    if (a['code'] or q['line'] >= a['line'] or a['slot'] != q['slot']
            or q['slot'] != pre['slot'][0]):
        return None
    keys = list(pre['pp'])
    if not 1 <= a['skillSlot'] <= len(keys) or keys[a['skillSlot']-1] != str(sid):
        return None
    return sid, a, req


def classify(b, selected, chain, row, actions):
    kind, sid = b['skillType'], b['skillId']
    if kind != 1:
        return {2:'换宠', 4:'退出候选', 5:'隐式记录待核'}.get(kind, '未知')
    own = b['actor']['side'] == 'self'
    side = source.SIDES[0 if own else 1]
    slot = row['sides'][side]['before']['slot']
    if slot[0] != b['actor']['slot']:
        return '换位待核'
    if own and selected and selected[0] == sid:
        return '主动确认' if len(matches(actions, selected)) == 1 else '同技能多块待核'
    if chain.get((side, slot, sid), 0) > 1:
        return '续段候选' if own and selected else '连续同技待核'
    if own and selected:
        return '追加候选'
    return '对方选择未知' if not own else '己方选择未知'


def matches(actions, selected):
    return [b for b in actions if b['skillType'] == 1 and b['actor']['side'] == 'self'
            and b['actor']['slot'] == selected[1]['slot'] and b['skillId'] == selected[0]]


def fee(before, left):
    if not before:
        return '不可核算'
    normal = pp_core.payment(before, before)['remaining']
    double = pp_core.payment(before, before, [(1, True)])['remaining']
    if normal == double == left:
        return '剩1无法区分'
    return '普通' if left == normal else '双损候选' if left == double else '其他'


def delta(old, new):
    if old is None:
        return '未知'
    return '增加' if new > old else '减少' if new < old else '不变'


def analyze(folder, archive=source.SAMPLE):
    tables = {k:[] for k in ('请求','动作','影响','PP快照','PP核对','PP顺序','额外动作费用')}
    counts = Counter()
    for j, sample, match in paired(folder, archive):
        pending, chain = [], {}
        rows = iter(sample['rounds'])
        for event in match['events']:
            if event['kind'] != 'settlement':
                pending.append(event)
                continue
            row = next(rows)
            if row['round'] != event['round']:
                raise ValueError('回合错位')
            chain = continuation(row, chain)
            actions = [b for b in event['blocks'] if b['kind'] == 'action']
            base = dict(局=j, 回合=row['round'])
            counts['回合'] += 1
            own = row['sides']['clientOwn']
            pre = own['before']
            predicted = dict(pre['pp'])
            selected = choice(pending, pre)
            counts['技能请求'] += sum(e['kind']=='request' and e['skillType']==1 for e in pending)
            counts['技能回执'] += sum(e['kind']=='ack' and e['requestType']==1 for e in pending)
            pending = []
            if selected:
                sid, a, req = selected
                was = predicted[str(sid)]
                predicted[str(sid)] = a['ppLeft']
                n = len(matches(actions, selected))
                tables['请求'].append(dict(**base, 技能=sid, 请求行='/'.join(str(e['line']) for e in req),
                    回执行=a['line'], 结算行=event['line'], 前值=was, 回执余量=a['ppLeft'],
                    费用=fee(was,a['ppLeft']), 同技块=n))
            last_update = -1
            extra = []
            for b in actions:
                label = classify(b, selected, chain, row, actions)
                info = dict(**base, 块=b['block'], 发动方=b['actor']['side'], 队位=b['actor']['slot'],
                            类型=b['skillType'], 技能=b['skillId'])
                tables['动作'].append(dict(**info, 分类=label, 暴击=b['critical'], 未中=b['miss'], 影响数=len(b['impacts'])))
                if label in ('续段候选','追加候选'):
                    extra.append((info, label, predicted.get(str(b['skillId']))))
                for idx, i in enumerate(b['impacts']):
                    item = dict(**info, 序号=idx, 受方=i['side'] or '未知', 受位=i['slot'])
                    tables['影响'].append(dict(**item, hits=i['hits'], 精力变化=i['hpDelta'],
                                               精力余量=i['hpLeft'], 有效标志=i['hpObserved']))
                    if i['pp'] is None:
                        continue
                    tables['PP快照'].append(dict(**item, 四槽='/'.join(map(str,i['pp']))))
                    if i['side'] != 'self' or i['slot'] != pre['slot'][0] or len(predicted)!=4:
                        continue
                    last_update = b['block']
                    for k, v in zip(predicted, i['pp'], strict=True):
                        tables['PP顺序'].append(dict(**item, 受技=int(k), 上次值=predicted[k],
                                                 当前值=v, 方向=delta(predicted[k],v)))
                        predicted[k] = v
            after = own['after']
            for info, label, value in extra:
                k = str(info['技能'])
                end = after['pp'].get(k) if after['slot'] == pre['slot'] else None
                if end is None or value is None:
                    status = '换位或缺值'
                elif last_update >= info['块']:
                    status = '同块或后续有快照'
                elif value == 0:
                    status = '零点动作'
                else:
                    paid = pp_core.payment(value, value)['remaining']
                    status = '未见净扣' if value == end else '净扣一' if paid == end else '其他'
                tables['额外动作费用'].append(dict(**info, 分类=label, 块前=value, 末值=end, 判别=status))
            if after['slot'] == pre['slot']:
                for k, v in predicted.items():
                    end = after['pp'].get(k)
                    if end is None or v is None:
                        continue
                    src = '块快照' if last_update >= 0 else '回执' if selected and k==str(selected[0]) else '沿用'
                    start = pre['pp'][k]
                    if start is None:
                        continue
                    times = sum(b['skillType']==1 and b['actor']['side']=='self'
                                and b['actor']['slot']==pre['slot'][0] and b['skillId']==int(k)
                                for b in actions)
                    by_action = max(0, start-times)
                    by_choice = max(0, start-int(bool(selected and selected[0]==int(k))))
                    tables['PP核对'].append(dict(**base, 技能=int(k), 依据=src, 重建=v, 末值=end,
                                               一致=v==end, 按动作扣=by_action, 按选择扣=by_choice))
        if pending:
            counts['末尾事件'] += len(pending)
    for name, col in [('动作','分类'),('请求','费用'),('请求','同技块'),('PP核对','一致'),
                      ('PP顺序','方向'),('额外动作费用','判别')]:
        counts[col] = dict(Counter(r[col] for r in tables[name]))
    for name in ('按动作扣','按选择扣'):
        counts[name] = sum(r[name]==r['末值'] for r in tables['PP核对'])
    return tables, dict(counts)


def write(tables, counts, out):
    out.mkdir(parents=True, exist_ok=False)
    for name, rows in tables.items():
        if rows:
            with (out/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
                writer = csv.DictWriter(f,fieldnames=rows[0])
                writer.writeheader()
                writer.writerows(rows)
    (out/'summary.json').write_text(json.dumps(counts, ensure_ascii=False, indent=2), encoding='utf8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('--zip',type=Path,default=source.SAMPLE)
    parser.add_argument('-o',type=Path,required=True)
    args = parser.parse_args()
    write(*analyze(args.folder,args.zip),args.o)
