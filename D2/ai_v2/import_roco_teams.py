"""只读解析 mini_collect/results/roco_teams/all.json 并合并进 D2/ai_v2/meta_teams.json。"""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

D2_DIR = Path(__file__).resolve().parent.parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import arena
import base_panel
import ladder
import pets
from ai_v2.team_pool import DEFAULT_META_PATH, build_standard_ladder_panel, get_catalog, validate_team_spec

DEFAULT_ROCO_TEAMS_PATH = D2_DIR.parent / 'mini_collect' / 'results' / 'roco_teams' / 'all.json'
_EV_KEYS = ('精力', '物攻', '物防', '魔攻', '魔防', '速度')
_BONUS_KEYS = ('精力', '物攻', '物防', '魔攻', '魔防')


def _build_skill_indexes(cat):
    """汇总 DB + extra_skill_meta + replay_p13_metadata + 默认技能的名称到 ID 索引。"""
    by_pet: dict[str, dict[str, int]] = {}
    global_map: dict[str, set[int]] = {}
    uri = ladder.DB.resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as con:
        con.row_factory = sqlite3.Row
        for r in con.execute('SELECT pet, skill, skill_id FROM skills WHERE skill IS NOT NULL AND skill_id IS NOT NULL'):
            sid = int(r['skill_id'])
            by_pet.setdefault(r['pet'], {})[r['skill']] = sid
            global_map.setdefault(r['skill'], set()).add(sid)

        _, p13_moves = ladder._replay_catalog()
        for nm, pl in pets.REGISTRY.items():
            pmap = by_pet.setdefault(nm, {})
            for sid, meta in (getattr(pl, 'extra_skill_meta', None) or {}).items():
                if isinstance(meta, dict) and meta.get('skill'):
                    pmap[meta['skill']] = int(sid)
                    global_map.setdefault(meta['skill'], set()).add(int(sid))
            sp = cat.get(nm).base_fighter
            for sk in sp.skills:
                pmap[sk.name] = int(sk.sid)
                global_map.setdefault(sk.name, set()).add(int(sk.sid))
            for sid in pl.allowed_skills():
                if str(sid) in p13_moves:
                    sname = p13_moves[str(sid)].get('name')
                    if sname:
                        pmap.setdefault(sname, int(sid))
                        global_map.setdefault(sname, set()).add(int(sid))
                else:
                    row = con.execute('SELECT skill FROM skills WHERE skill_id=? LIMIT 1', (sid,)).fetchone()
                    if row and row['skill']:
                        pmap.setdefault(row['skill'], int(sid))
                        global_map.setdefault(row['skill'], set()).add(int(sid))
    return by_pet, global_map


def _build_panel_fields(name: str, raw_m: dict) -> dict:
    """复用 base_panel.calculate_panel() 还原性格、努力值、天赋、亲密、守护兽与装备面板。"""
    b = arena.build(name)
    nature = raw_m.get('性格')
    if isinstance(nature, str) and nature in base_panel.NATURE:
        b['nature'] = nature
    bond = raw_m.get('亲密关系')
    if isinstance(bond, str) and bond in base_panel.BONDS:
        b['bond'] = bond
    b['intimacy'] = 100

    ev_d = raw_m.get('努力值')
    if isinstance(ev_d, dict):
        b['ev'] = [max(0, min(255, int(ev_d.get(k) or 0))) for k in _EV_KEYS]
        if sum(b['ev']) > 510:
            scale = 510 / sum(b['ev'])
            b['ev'] = [int(x * scale) for x in b['ev']]

    iv_d = raw_m.get('天赋')
    if isinstance(iv_d, dict):
        b['iv'] = [max(0, min(31, int(iv_d.get(k) if iv_d.get(k) is not None else 31))) for k in _EV_KEYS]
    else:
        b['iv'] = [31] * 6

    bo_d = raw_m.get('亲密加点')
    if isinstance(bo_d, dict):
        vals = [int(bo_d.get(k) or 0) for k in _BONUS_KEYS]
        if all(v in (0, 10, 20) for v in vals) and sum(vals) <= 50:
            b['bonus'] = vals

    b['guardian'] = [50, 50, 50, 50, 50, 0]

    subs = raw_m.get('装备副属性') or []
    subs = [s if s in ('命中', '闪避', '暴击', '抗暴') else '抗暴' for s in subs[:3]]
    while len(subs) < 3:
        subs.append('抗暴')
    armor_name = '炽焰盔甲' if b['ev'][2] >= b['ev'][4] else '疾风斗篷'
    weapon_name = '日冕逢辉' if (b['ev'][1] + b['base'][1]) >= (b['ev'][3] + b['base'][3]) else '月影流光'
    b['gear'] = [
        {'id': 0, 'enabled': True, 'name': '永恒时光', 'sub': subs[0]},
        {'id': 0, 'enabled': True, 'name': armor_name, 'sub': subs[1]},
        {'id': 0, 'enabled': True, 'name': weapon_name, 'sub': subs[2]},
    ]
    b['awake'] = raw_m.get('血脉') != '不携带血脉'

    rep = base_panel.calculate_panel(b)
    return {
        'stats': dict(zip(base_panel.ATTRS, rep['values'])),
        'hit': int(rep['hit']),
        'dodge': int(rep['dodge']),
        'gear_crit': int(rep['gear_crit']),
        'gear_anti_crit': int(rep['gear_anti_crit']),
        'intimacy': int(b['intimacy']),
        'guardian': list(b['guardian']),
        'ev': list(b['ev']),
    }


def parse_roco_teams(roco_path: Path = DEFAULT_ROCO_TEAMS_PATH, *, max_cost: int = 16, team_size: int = 6):
    """解析全部 40 套天梯阵容并返回 (合法入库列表, 缺口报告字典)。"""
    cat = get_catalog()
    by_pet, global_map = _build_skill_indexes(cat)
    raw_teams = json.loads(roco_path.read_text(encoding='utf-8'))

    valid_teams: list[dict] = []
    team_gaps: list[dict] = []
    missing_pets: Counter = Counter()
    missing_skills: Counter = Counter()
    missing_talents: Counter = Counter()
    pet_freq: Counter = Counter()

    for raw in raw_teams:
        tid = int(raw.get('编号', 0))
        members_raw = raw.get('成员') or []
        parsed_members: list[dict] = []
        errs: list[str] = []

        for m in members_raw:
            pnm = m.get('宠物')
            if pnm not in pets.REGISTRY:
                missing_pets[pnm] += 1
                errs.append(f'未注册宠:{pnm}')
                continue
            pet_freq[pnm] += 1
            pl = pets.get_plugin(pnm)
            allowed = pl.allowed_skills()
            pmap = by_pet.get(pnm, {})
            sids: list[int] = []
            for snm in (m.get('技能') or []):
                sid = pmap.get(snm)
                if sid is None or sid not in allowed:
                    cands = global_map.get(snm, set()) & allowed
                    sid = sorted(cands)[0] if cands else None
                if sid is None:
                    missing_skills[f'{pnm}.{snm}'] += 1
                    errs.append(f'缺技:{pnm}.{snm}')
                else:
                    sids.append(int(sid))

            bl_name = m.get('血脉')
            entry = cat.get(pnm)
            awake = True
            talent_id = None
            if bl_name == '不携带血脉':
                awake = False
                talent_id = None
            elif bl_name:
                found = [x[0] for x in entry.talents if x[1] == bl_name]
                if not found and pl.talent_override and bl_name in pl.talent_override:
                    for ov in pl.talent_override:
                        if isinstance(ov, int):
                            found = [ov]
                if found:
                    talent_id = int(found[0])
                else:
                    missing_talents[f'{pnm}.{bl_name}'] += 1
                    errs.append(f'缺血脉:{pnm}.{bl_name}')

            if len(sids) == len(m.get('技能') or []):
                panel_fields = _build_panel_fields(pnm, m)
                member_spec = {
                    'name': pnm,
                    'talent_id': talent_id,
                    'awake': awake,
                    'skills': sids,
                    **panel_fields,
                }
                parsed_members.append(member_spec)

        if not errs:
            try:
                cost = validate_team_spec(
                    parsed_members,
                    catalog=cat,
                    max_cost=max_cost,
                    team_size=team_size,
                    exact_cost=False,
                )
                for pm in parsed_members:
                    cat.get_fighter(pm['name'], pm['skills'], pm['talent_id'])
                likes = int(raw.get('列表点赞数') or 0)
                weight = round(1.0 + min(0.5, likes * 0.05), 2)
                team_entry = {
                    'id': f'roco_team_{tid:02d}',
                    'name': f"天梯攻略#{tid:02d}({'/'.join(raw.get('宠物名单', [])[:2])})",
                    'source': f"roco_teams:{tid}",
                    'weight': weight,
                    'cost': cost,
                    'members': parsed_members,
                }
                valid_teams.append(team_entry)
            except Exception as exc:
                errs.append(f'校验失败:{exc}')

        if errs:
            team_gaps.append({
                'id': tid,
                'pets': raw.get('宠物名单', []),
                'errors': errs,
            })

    gap_report = {
        'total': len(raw_teams),
        'valid': len(valid_teams),
        'skipped': len(team_gaps),
        'missing_pets': dict(missing_pets.most_common()),
        'missing_skills': dict(missing_skills.most_common()),
        'missing_talents': dict(missing_talents.most_common()),
        'team_gaps': team_gaps,
        'pet_freq': dict(pet_freq.most_common()),
    }
    return valid_teams, gap_report


def merge_into_meta_teams(
    meta_path: Path = DEFAULT_META_PATH,
    roco_path: Path = DEFAULT_ROCO_TEAMS_PATH,
    *,
    dry_run: bool = False,
    pool_limit: int = 40,
) -> tuple[dict, dict]:
    """幂等合并合法天梯队进 meta_teams.json（保留原有非 roco_teams 基准队）。"""
    existing = json.loads(meta_path.read_text(encoding='utf-8'))
    max_cost = int(existing.get('max_cost', 16))
    team_size = int(existing.get('team_size', 6))
    base_teams = []
    for t in existing.get('teams', []):
        if str(t.get('source', '')).startswith('roco_teams:'):
            continue
        t_copy = dict(t)
        filled_members = []
        for m in t.get('members', []):
            mc = dict(m)
            if not isinstance(mc.get('stats'), dict):
                mc.update(build_standard_ladder_panel(mc['name'], awake=bool(mc.get('awake', True))))
            filled_members.append(mc)
        t_copy['members'] = filled_members
        base_teams.append(t_copy)
    old_pool = list(existing.get('meta_pool_pets', []))

    valid_teams, report = parse_roco_teams(roco_path, max_cost=max_cost, team_size=team_size)

    # 按 40 套真实阵容出场频次排序更新 meta_pool_pets，补入原有基准主力宠直至覆盖 1~5 费
    freq = Counter(report['pet_freq'])
    new_pool = [nm for nm, _ in freq.most_common() if nm in pets.REGISTRY]
    for nm in old_pool:
        if nm in pets.REGISTRY and nm not in new_pool:
            new_pool.append(nm)
    new_pool = new_pool[:pool_limit]

    merged = {
        'schema_version': int(existing.get('schema_version', 1)),
        'max_cost': max_cost,
        'team_size': team_size,
        'meta_pool_pets': new_pool,
        'teams': base_teams + valid_teams,
    }
    if not dry_run:
        meta_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return merged, report


def main():
    p = argparse.ArgumentParser(description='从 roco_teams/all.json 只读导入合法 16 费天梯阵容到 meta_teams.json')
    p.add_argument('--source', type=str, default=str(DEFAULT_ROCO_TEAMS_PATH))
    p.add_argument('--target', type=str, default=str(DEFAULT_META_PATH))
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--pool-limit', type=int, default=40)
    args = p.parse_args()

    merged, rep = merge_into_meta_teams(
        Path(args.target),
        Path(args.source),
        dry_run=args.dry_run,
        pool_limit=args.pool_limit,
    )
    mode_tag = '[DRY-RUN]' if args.dry_run else '[UPDATED]'
    print(f"{mode_tag} 覆盖率: {rep['valid']}/{rep['total']} 套通过校验 (跳过 {rep['skipped']} 套)")
    print(f"meta_teams.json 总队伍数: {len(merged['teams'])} | meta_pool_pets: {len(merged['meta_pool_pets'])} 只")
    print(f"缺失宠物 ({len(rep['missing_pets'])}): {rep['missing_pets']}")
    print(f"缺失技能 ({len(rep['missing_skills'])}): {rep['missing_skills']}")
    print(f"缺失血脉 ({len(rep['missing_talents'])}): {rep['missing_talents']}")
    for g in rep['team_gaps']:
        print(f"  跳过 #{g['id']:02d}: {g['errors']}")


if __name__ == '__main__':
    main()
