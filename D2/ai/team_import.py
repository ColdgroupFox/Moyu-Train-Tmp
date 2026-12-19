"""摸鱼录像阵容一键导入与 16 费实战面板构造。"""
from io import BytesIO
import json
import zipfile

import arena
from base_panel import NATURE
import mechanics
import pets as pet_reg
import replay_p83 as q
from ai.team_preset import MIRROR_16_SPECS

_PID_TO_NAME = {p.pid: name for name, p in arena.PETS.items()}
_PANEL_KEYS = ('bagMaxHp', 'panelAttack', 'panelDefense', 'panelMagic', 'panelMagicDefense', 'panelSpeed')


def _reorder_moyu(arr) -> list[int]:
    if not arr or len(arr) < 6:
        return [0] * 6
    a = [int(x) for x in arr[:6]]
    return [a[5], a[0], a[1], a[2], a[3], a[4]]


def solve_panel_to_build(
    name: str,
    panel: dict,
    *,
    skill_ids: list[int] | None = None,
    talent_id: int | None = None,
    awake: bool = True,
) -> dict:
    """将摸鱼背包 panel 反推为可通过 arena.compile_pet 的完整 build 字典。"""
    b = arena.build(name)
    b['awake'] = bool(awake)
    if talent_id is not None:
        b['talent_id'] = int(talent_id)

    iv = _reorder_moyu(panel.get('talents'))
    ev = _reorder_moyu(panel.get('efforts'))
    ev_sum = sum(ev)
    if ev_sum > 510:
        scale = 510 / ev_sum
        ev = [int(x * scale) for x in ev]
    b['iv'] = [max(0, min(31, x)) for x in iv]
    b['ev'] = [max(0, min(252, x)) for x in ev]
    b['guardian'] = [50, 50, 50, 50, 50, 0]

    # 匹配最接近的性格（25 种性格中选残差最小者）
    target_bag = [int(panel.get(k, 0) or 0) for k in _PANEL_KEYS]
    if any(target_bag):
        best_nature = b['nature']
        best_err = 10**9
        for nat_name, (up, down) in NATURE.items():
            factors = [100 + 10 * ((k == up) - (k == down)) for k in range(6)]
            calc = [
                mechanics.stat(b['base'][k], b['iv'][k], b['ev'][k], 100, hp=(k == 0), bond=0, nature=factors[k])
                for k in range(6)
            ]
            err = sum(abs(calc[k] - target_bag[k]) for k in range(6) if target_bag[k] > 0)
            if err < best_err:
                best_err = err
                best_nature = nat_name
        b['nature'] = best_nature

        # 若仍有残差（如亲密度/装备），通过 blood 补齐入战面板（保持零越界）
        up, down = NATURE[b['nature']]
        factors = [100 + 10 * ((k == up) - (k == down)) for k in range(6)]
        calc = [
            mechanics.stat(b['base'][k], b['iv'][k], b['ev'][k], 100, hp=(k == 0), bond=0, nature=factors[k])
            for k in range(6)
        ]
        b['blood'] = [
            max(0, min(999, target_bag[k] - calc[k])) if target_bag[k] > 0 else 0
            for k in range(6)
        ]

    if skill_ids:
        pl = pet_reg.get_plugin(name)
        allowed = pl.allowed_skills() if pl is not None else {s.sid for s in arena.PETS[name].skills}
        valid = [int(s) for s in skill_ids if int(s) in allowed]
        for s in arena.PETS[name].skills:
            if len(valid) >= 4:
                break
            if s.sid not in valid:
                valid.append(s.sid)
        if len(valid) == 4:
            b['skill_ids'] = valid
    return b


def build_mirror_16_arena_builds() -> list[dict]:
    """构造与 16 费训练预设面板（650~733 HP）完全对齐的 Arena build 列表。"""
    builds = []
    for spec in MIRROR_16_SPECS:
        st = spec['stats']
        panel_like = {
            'talents': [31, 31, 31, 31, 31, 31],
            'efforts': [0, 0, 0, 0, 0, 0],
            'bagMaxHp': max(1, st['hp'] - 50),
            'panelAttack': max(1, st['attack'] - 50),
            'panelDefense': max(1, st['defense'] - 50),
            'panelMagic': max(1, st['magic'] - 50),
            'panelMagicDefense': max(1, st['resist'] - 50),
            'panelSpeed': st['speed'],
        }
        builds.append(
            solve_panel_to_build(
                spec['name'],
                panel_like,
                skill_ids=list(spec['skills']),
                talent_id=spec['talent_id'],
                awake=spec['awake'],
            )
        )
    return builds


def _extract_from_doc(doc: dict, raw_bytes: bytes) -> tuple[list[dict], list[str]]:
    m = q.p.inspect(doc, raw_bytes)
    best_panel = None
    observed_skills: dict[int, list[int]] = {}
    for _, v, panel, _ in q.contexts(doc, m):
        if panel and (best_panel is None or len(panel) > len(best_panel)):
            best_panel = panel
        if v:
            o = v.get('clientOwn') or {}
            oid = o.get('id')
            if oid and oid not in observed_skills and o.get('skills'):
                observed_skills[oid] = [int(s['id']) for s in o['skills'] if 'id' in s]
    if not best_panel:
        return [], []

    builds = []
    skipped = []
    for (slot_idx, pid), pv in sorted(best_panel.items()):
        name = _PID_TO_NAME.get(int(pid))
        if not name:
            skipped.append(f'未知宠物ID:{pid}')
            continue
        builds.append(solve_panel_to_build(name, pv, skill_ids=observed_skills.get(int(pid))))
    return builds[:6], skipped


def import_moyu_replay_bytes(raw_bytes: bytes, filename: str = '') -> tuple[list[dict], dict]:
    """从摸鱼录像 .zip / .evidence.json / .jsonl 解析我方 6 宠阵容。"""
    fname = (filename or '').lower()
    if fname.endswith('.zip') or raw_bytes[:2] == b'PK':
        with zipfile.ZipFile(BytesIO(raw_bytes), 'r') as zf:
            ev_names = sorted(n for n in zf.namelist() if n.endswith('.evidence.json'))
            for en in reversed(ev_names):
                jl_name = en[:-len('.evidence.json')] + '.jsonl'
                if jl_name not in zf.namelist():
                    continue
                doc = json.loads(zf.read(en).decode('utf-8'))
                raw_jl = zf.read(jl_name)
                builds, skipped = _extract_from_doc(doc, raw_jl)
                if builds:
                    summary = {
                        'source': en,
                        'pets': [b['name'] for b in builds],
                        'skipped': skipped,
                    }
                    return builds, summary
        raise ValueError('压缩包中未找到包含完整背包面板的摸鱼录像')

    if fname.endswith('.json') or raw_bytes.lstrip().startswith(b'{'):
        doc = json.loads(raw_bytes.decode('utf-8'))
        builds, skipped = _extract_from_doc(doc, b'')
        if not builds:
            raise ValueError('该 JSON 中未包含摸鱼背包面板信息，请直接上传录像 .zip')
        return builds, {'source': filename, 'pets': [b['name'] for b in builds], 'skipped': skipped}

    raise ValueError('仅支持摸鱼录像 .zip 或 .evidence.json 文件')
