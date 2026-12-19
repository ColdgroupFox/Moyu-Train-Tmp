"""一键提取天梯宠物全量规格（数据库参数 + Moyu 差异 + 官方论坛完整原帖 + 本地资源状态）。"""
from __future__ import annotations

import argparse
from contextlib import closing
import html as html_lib
import json
from pathlib import Path
import re
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[2]
D2_DIR = ROOT / 'D2'
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import ladder  # noqa: E402
import pets  # noqa: E402

DB_PATH = ROOT / 'output' / 'ladder.sqlite'
INPUT_DIR = ROOT / 'input'
ASSETS_DIR = D2_DIR / 'ui' / 'assets'


def _html_path(page: int) -> Path:
    full = INPUT_DIR / f'd26-{page}-full.html'
    return full if full.is_file() else INPUT_DIR / f'd26-{page}.html'


def _extract_post_body(chunk: str, pid: str) -> tuple[str, bool]:
    idx = chunk.find(f'id="postmessage_{pid}"')
    if idx < 0:
        return '', False
    end_candidates = []
    for pat in (f'id="comment_{pid}"', f'id="ratelog_{pid}"', 'class="ptg mbm', 'class="po hin"'):
        e = chunk.find(pat, idx)
        if e > idx:
            end_candidates.append(e)
    end = min(end_candidates) if end_candidates else len(chunk)
    body = chunk[idx:end]
    has_strike = any(t in body.lower() for t in ('<strike', '<del', 'line-through'))
    body = re.sub(r'<br\s*/?>', '\n', body)
    body = re.sub(r'</?(p|div|tr|li|blockquote|table)[^>]*>', '\n', body)
    body = re.sub(r'<td[^>]*>', ' | ', body)
    body = re.sub(r'<[^>]+>', '', body)
    body = html_lib.unescape(body)
    lines = [ln.strip() for ln in body.splitlines()]
    out: list[str] = []
    for ln in lines:
        if ln or (out and out[-1]):
            out.append(ln)
    return '\n'.join(out).strip(), has_strike


def _build_forum_index() -> tuple[dict, dict]:
    by_pid: dict[str, tuple[int, int | None, str]] = {}
    by_floor: dict[tuple[int, int], tuple[str, str]] = {}
    for page in range(1, 10):
        path = _html_path(page)
        if not path.is_file():
            continue
        raw = path.read_text(encoding='utf-8', errors='replace')
        for block in re.split(r'(?=<div id="post_\d+")', raw):
            mp = re.search(r'id="postmessage_(\d+)"', block)
            if not mp:
                continue
            pid = mp.group(1)
            mf = re.search(r'id="postnum\d+"[^>]*>.*?<em>(\d+)</em>', block, re.S)
            floor = int(mf.group(1)) if mf else None
            by_pid[pid] = (page, floor, block)
            if floor is not None:
                by_floor[(page, floor)] = (pid, block)
    return by_pid, by_floor


def _find_forum_post(pet_row: sqlite3.Row, by_pid: dict, by_floor: dict) -> dict:
    m_pid = re.search(r'pid=(\d+)', pet_row['nav_link'] or '')
    pid = m_pid.group(1) if m_pid else ''
    m_page = re.search(r'page=(\d+)', pet_row['source_page'] or '')
    page = int(m_page.group(1)) if m_page else None
    floor = pet_row['floor_seen']

    if pid and pid in by_pid:
        pg, fl, chunk = by_pid[pid]
        text, strike = _extract_post_body(chunk, pid)
        return dict(found=True, mode='pid', page=pg, floor=fl, pid=pid, has_strike=strike, text=text)
    if page is not None and floor is not None and (page, floor) in by_floor:
        found_pid, chunk = by_floor[(page, floor)]
        text, strike = _extract_post_body(chunk, found_pid)
        return dict(found=True, mode='floor', page=page, floor=floor, pid=found_pid, has_strike=strike, text=text)
    return dict(found=False, mode='missing', page=page, floor=floor, pid=pid, has_strike=False, text='')


def build_brief(pet_name: str) -> dict:
    with closing(sqlite3.connect(DB_PATH.resolve().as_uri() + '?mode=ro', uri=True)) as con:
        con.row_factory = sqlite3.Row
        p = con.execute('SELECT * FROM pets WHERE pet=?', (pet_name,)).fetchone()
        if p is None:
            raise SystemExit(f'未在数据库中找到宠物: {pet_name}')
        talents = [dict(r) for r in con.execute('SELECT * FROM talents WHERE pet=? ORDER BY talent_id', (pet_name,))]
        skills = [dict(r) for r in con.execute('SELECT * FROM skills WHERE pet_id=? ORDER BY line_seen, skill_id', (p['pet_id'],))]
        diffs = [dict(r) for r in con.execute('SELECT * FROM differences WHERE pet=? ORDER BY skill_id', (pet_name,))]
        reviews = [dict(r) for r in con.execute('SELECT * FROM review WHERE pet=?', (pet_name,))]
        shared_counts = {
            r['skill_id']: r['cnt']
            for r in con.execute('SELECT skill_id, COUNT(DISTINCT pet) AS cnt FROM skills GROUP BY skill_id')
        }

    by_pid, by_floor = _build_forum_index()
    forum_post = _find_forum_post(p, by_pid, by_floor)

    for s in skills:
        sid = s['skill_id']
        s['registered_shared'] = sid in pets.SKILL_REGISTRY
        s['shared_pet_count'] = shared_counts.get(sid, 1)

    types_cn = [ladder.TYPES[int(x)] for x in str(p['types']).split(',') if x.strip().isdigit()]
    pet_png = ASSETS_DIR / 'pets' / f"{p['pet_id']}.png"
    talent_pngs = {t['talent_id']: (ASSETS_DIR / 'talents' / f"{t['talent_id']}.png").is_file() for t in talents}

    return dict(
        pet=dict(p),
        types_cn=types_cn,
        ported=pet_name in pets.REGISTRY,
        talents=talents,
        skills=skills,
        differences=diffs,
        reviews=reviews,
        assets=dict(pet_png=pet_png.is_file(), talent_pngs=talent_pngs),
        forum_post=forum_post,
    )


def list_pets(*, magic: int | None = None, unported: bool = False) -> list[dict]:
    by_pid, by_floor = _build_forum_index()
    with closing(sqlite3.connect(DB_PATH.resolve().as_uri() + '?mode=ro', uri=True)) as con:
        con.row_factory = sqlite3.Row
        rows = con.execute('SELECT * FROM pets ORDER BY magic DESC, entry').fetchall()
        talent_counts = dict(con.execute('SELECT pet, COUNT(*) FROM talents GROUP BY pet').fetchall())

    out = []
    for r in rows:
        if magic is not None and r['magic'] != magic:
            continue
        ported = r['pet'] in pets.REGISTRY
        if unported and ported:
            continue
        post = _find_forum_post(r, by_pid, by_floor)
        types_cn = [ladder.TYPES[int(x)] for x in str(r['types']).split(',') if x.strip().isdigit()]
        out.append(dict(
            entry=r['entry'],
            pet=r['pet'],
            pet_id=r['pet_id'],
            magic=r['magic'],
            types=types_cn,
            talent_count=talent_counts.get(r['pet'], 0),
            skill_count=r['skill_count'],
            ported=ported,
            forum_found=post['found'],
            forum_mode=post['mode'],
        ))
    return out


def _print_brief(data: dict) -> None:
    p = data['pet']
    print(f"=== {p['pet']} (pet_id={p['pet_id']}, magic={p['magic']}, 属性={'/'.join(data['types_cn'])}, 已接入={'是' if data['ported'] else '否'}) ===")
    print(f"六维种族: HP={p['hp']} 攻={p['atk']} 防={p['def']} 魔攻={p['ma']} 魔防={p['md']} 速={p['spd']} | 编辑: {p['edited']}")

    tals = data['talents']
    if not tals:
        print("血脉: ⚠️ 无血脉记录 (0 条)")
    elif len(tals) == 1:
        print(f"血脉 (单): {tals[0]['bloodline']} ({tals[0]['talent_id']})")
    else:
        print("血脉 (多血脉，须支持切换): " + ', '.join(f"{t['bloodline']} ({t['talent_id']})" for t in tals))

    print(f"本地图标: 头像={'OK' if data['assets']['pet_png'] else '缺失'} | 血脉={data['assets']['talent_pngs']}")
    print("\n--- 候选技能 ---")
    for s in data['skills']:
        tags = []
        if s['registered_shared']:
            tags.append('已注册共用技')
        elif s['shared_pet_count'] > 1:
            tags.append(f"多宠共用候选×{s['shared_pet_count']}")
        if s['check_result'] and s['check_result'] != '已核对':
            tags.append(s['check_result'])
        tag_str = f" [{' | '.join(tags)}]" if tags else ''
        pwr = s['power'] if s['power'] is not None else '--'
        print(
            f"  {s['skill_id']} {s['skill']} | {s['kind']} | 威力={pwr} PP={s['pp_max']} 先手={s['priority']} "
            f"| atk={s['attack_type']} dmg={s['damage_type']} | {s['hit_hints'] or '常规'}{tag_str}"
        )

    if data['differences']:
        print("\n--- differences 差异表 ---")
        for d in data['differences']:
            print(f"  {d['skill_id']} {d['forum_skill']}.{d['field']}: 论坛={d['forum_value']} vs Moyu={d['mimi_value']} -> 采用={d['adopted']}")

    if data['reviews']:
        print("\n--- review 审阅备注 ---")
        for r in data['reviews']:
            print(' ', r)

    fp = data['forum_post']
    print(f"\n--- 官方论坛原帖全文 (mode={fp['mode']}, page={fp['page']}, floor={fp['floor']}, pid={fp['pid']}) ---")
    if not fp['found']:
        print("❌ 本地 HTML 快照未匹配到原帖，禁止凭空编造！请先核对 input/ 快照。")
    else:
        if fp['has_strike']:
            print("⚠️ 检测到原帖含删除线 (<strike>/<del>)，请人工打开原 HTML 核对作废条款。")
        print(fp['text'])


def main() -> int:
    parser = argparse.ArgumentParser(description='提取天梯宠物全量规格与官方论坛原帖全文')
    parser.add_argument('pet', nargs='?', help='宠物名称')
    parser.add_argument('--list', action='store_true', help='列出宠物清单')
    parser.add_argument('--magic', type=int, help='按魔力值筛选')
    parser.add_argument('--unported', action='store_true', help='仅显示未接入宠物')
    parser.add_argument('--json', action='store_true', help='输出 JSON 格式')
    args = parser.parse_args()

    if args.list:
        rows = list_pets(magic=args.magic, unported=args.unported)
        if args.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
        else:
            print(f"共 {len(rows)} 只宠物：")
            for r in rows:
                st = '已接入' if r['ported'] else '未接入'
                fm = '原帖OK' if r['forum_found'] else '❌无原帖'
                print(f"  [{r['magic']}费] {r['pet']} (id={r['pet_id']}, {'/'.join(r['types'])}, 血脉={r['talent_count']}, 技能={r['skill_count']}) | {st} | {fm}")
        return 0

    if not args.pet:
        parser.print_help()
        return 1

    data = build_brief(args.pet)
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        _print_brief(data)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
