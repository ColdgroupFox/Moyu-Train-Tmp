"""Fetch official pet avatars and talent icons for all registered pets into D2/ui/assets/."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import ssl
import urllib.request

from arena import PETS, TALENTS

ROOT = Path(__file__).resolve().parent / 'ui' / 'assets'


def download(url: str, dest: Path) -> bool:
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={'User-Agent': 'RocoLab/1.0'})
    with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
        data = resp.read()
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError(f'Not a PNG: {url}')
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return True


def _fetch_one(kind: str, ident: int, name: str, url: str, dest: Path):
    if dest.exists() and dest.stat().st_size > 100:
        return kind, ident, name, 'skip', dest.stat().st_size
    try:
        download(url, dest)
        return kind, ident, name, 'ok', dest.stat().st_size
    except Exception as exc:
        return kind, ident, name, f'fail:{exc}', 0


def main() -> int:
    tasks = []
    seen_pets = set()
    seen_talents = set()
    for name, pet in PETS.items():
        if pet.pid and pet.pid not in seen_pets:
            seen_pets.add(pet.pid)
            tasks.append((
                'pet', pet.pid, name,
                f'https://res.17roco.qq.com/res/combat/icons/{pet.pid:03d}-.png',
                ROOT / 'pets' / f'{pet.pid}.png',
            ))
        tids = [tid for _, tid in TALENTS.get(name, [])] or ([pet.talent_id] if pet.talent_id else [])
        for tid in tids:
            if tid and 0 < tid < 9000 and tid not in seen_talents:
                seen_talents.add(tid)
                tasks.append((
                    'talent', tid, name,
                    f'https://res.17roco.qq.com/res/talent/{tid}_big.png',
                    ROOT / 'talents' / f'{tid}.png',
                ))

    ok = skip = fail = 0
    with ThreadPoolExecutor(max_workers=12) as pool:
        futs = [pool.submit(_fetch_one, *t) for t in tasks]
        for fut in as_completed(futs):
            kind, ident, name, status, size = fut.result()
            if status == 'ok':
                ok += 1
            elif status == 'skip':
                skip += 1
            else:
                fail += 1
                print(f'{kind:<6} {ident:>4} ({name}): {status}')
    print(f'Done: ok={ok}, skip={skip}, fail={fail}, total={len(tasks)}')
    return 0 if fail == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
