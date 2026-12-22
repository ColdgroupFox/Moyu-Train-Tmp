"""配置化宠池、只读数据库目录缓存、16 费合法校验与三种采样模式。"""
from contextlib import closing
from dataclasses import dataclass, replace
import json
from pathlib import Path
import random
import sqlite3

import arena
import base_panel
import ladder
import pets

DEFAULT_META_PATH = Path(__file__).with_name('meta_teams.json')
_STD_PANEL_CACHE: dict[tuple[str, bool], dict] = {}


def build_standard_ladder_panel(name: str, *, awake: bool = True) -> dict:
    """复用 arena.build + base_panel.calculate_panel 生成统一天梯满配面板（带缓存）。"""
    key = (name, bool(awake))
    cached = _STD_PANEL_CACHE.get(key)
    if cached is not None:
        return {
            'stats': dict(cached['stats']),
            'hit': cached['hit'],
            'dodge': cached['dodge'],
            'gear_crit': cached['gear_crit'],
            'gear_anti_crit': cached['gear_anti_crit'],
            'intimacy': cached['intimacy'],
            'guardian': list(cached['guardian']),
            'ev': list(cached['ev']),
        }

    b = arena.build(name)
    base = b['base']
    is_phys = base[1] >= base[3]
    if base[1] > base[3] + 10:
        b['nature'] = '固执'
    elif base[3] > base[1] + 10:
        b['nature'] = '保守'
    else:
        b['nature'] = '认真'
    b['bond'] = '形影' if is_phys else '灵犀'
    b['intimacy'] = 100
    ev = [252, 0, 0, 0, 0, 0]
    ev[1 if is_phys else 3] = 252
    ev[2 if base[2] <= base[4] else 4] = 6
    b['ev'] = ev
    b['iv'] = [31] * 6
    bonus = [20, 0, 0, 0, 0]
    bonus[1 if is_phys else 3] = 20
    bonus[2 if base[2] <= base[4] else 4] = 10
    b['bonus'] = bonus
    b['guardian'] = [50, 50, 50, 50, 50, 0]
    armor = '炽焰盔甲' if base[2] >= base[4] else '疾风斗篷'
    weapon = '日冕逢辉' if is_phys else '月影流光'
    b['gear'] = [
        {'id': 0, 'enabled': True, 'name': '永恒时光', 'sub': '抗暴'},
        {'id': 0, 'enabled': True, 'name': armor, 'sub': '抗暴'},
        {'id': 0, 'enabled': True, 'name': weapon, 'sub': '命中'},
    ]
    b['awake'] = bool(awake)

    rep = base_panel.calculate_panel(b)
    panel = {
        'stats': dict(zip(base_panel.ATTRS, rep['values'])),
        'hit': int(rep['hit']),
        'dodge': int(rep['dodge']),
        'gear_crit': int(rep['gear_crit']),
        'gear_anti_crit': int(rep['gear_anti_crit']),
        'intimacy': int(b['intimacy']),
        'guardian': list(b['guardian']),
        'ev': list(b['ev']),
    }
    _STD_PANEL_CACHE[key] = panel
    return {
        'stats': dict(panel['stats']),
        'hit': panel['hit'],
        'dodge': panel['dodge'],
        'gear_crit': panel['gear_crit'],
        'gear_anti_crit': panel['gear_anti_crit'],
        'intimacy': panel['intimacy'],
        'guardian': list(panel['guardian']),
        'ev': list(panel['ev']),
    }


@dataclass(frozen=True)
class PetEntry:
    name: str
    pid: int
    db_cost: int
    effective_cost: int
    types: tuple[str, ...]
    default_skills: tuple[int, ...]
    skill_pool: tuple[int, ...]
    talents: tuple[tuple[int, str], ...]
    default_talent_id: int
    base_fighter: object


class PetCatalog:
    """只读缓存全部 REGISTRY 宠物元数据与编译结果，避免训练循环重复查 SQLite。"""

    def __init__(self, db_path: Path = ladder.DB):
        self.db_path = Path(db_path)
        self.entries: dict[str, PetEntry] = {}
        self.by_cost: dict[int, list[str]] = {}
        self._compile_cache: dict[tuple[str, tuple[int, ...], int | None], object] = {}
        self._load_all()

    def _load_all(self) -> None:
        uri = self.db_path.resolve().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True)) as con:
            con.row_factory = sqlite3.Row
            for name in sorted(pets.REGISTRY.keys()):
                plugin = pets.REGISTRY[name]
                base = ladder.load(name, con=con)
                db_cost = int(base.cost or 0)
                eff_cost = db_cost if db_cost > 0 else 1
                rows = con.execute(
                    'SELECT talent_id, bloodline FROM talents WHERE pet=? ORDER BY talent_id',
                    (name,),
                ).fetchall()
                talents = tuple((int(r['talent_id']), str(r['bloodline'])) for r in rows)
                if not talents and base.talent_id:
                    talents = ((int(base.talent_id), str(base.talent)),)
                pool = tuple(sorted({int(s) for s in (getattr(plugin, 'skill_pool', ()) or ())}))
                defaults = tuple(int(s.sid) for s in base.skills)
                if not pool:
                    pool = defaults
                entry = PetEntry(
                    name=name,
                    pid=int(base.pid or 0),
                    db_cost=db_cost,
                    effective_cost=eff_cost,
                    types=tuple(base.types),
                    default_skills=defaults,
                    skill_pool=pool,
                    talents=talents,
                    default_talent_id=int(base.talent_id or 0),
                    base_fighter=base,
                )
                self.entries[name] = entry
                self.by_cost.setdefault(eff_cost, []).append(name)
                self._compile_cache[(name, defaults, None)] = base
                self._compile_cache[(name, defaults, entry.default_talent_id)] = base

    def all_names(self) -> list[str]:
        return list(self.entries.keys())

    def get(self, name: str) -> PetEntry:
        if name not in self.entries:
            raise ValueError(f'未知或未注册宠物: {name}')
        return self.entries[name]

    def effective_cost(self, name: str) -> int:
        return self.get(name).effective_cost

    def get_fighter(self, name: str, skills=None, talent_id=None):
        entry = self.get(name)
        sk_tuple = tuple(int(s) for s in skills) if skills is not None else entry.default_skills
        tid = None if talent_id is None else int(talent_id)
        if tid == 0:
            tid = None
        key = (name, sk_tuple, tid)
        cached = self._compile_cache.get(key)
        if cached is not None:
            return cached
        kw = {'skills': sk_tuple}
        if tid is not None:
            kw['talent_id'] = tid
        fighter = ladder.load(name, db=self.db_path, **kw)
        self._compile_cache[key] = fighter
        return fighter


_DEFAULT_CATALOG: PetCatalog | None = None


def get_catalog() -> PetCatalog:
    global _DEFAULT_CATALOG
    if _DEFAULT_CATALOG is None:
        _DEFAULT_CATALOG = PetCatalog()
    return _DEFAULT_CATALOG


def validate_team_spec(
    members: list[dict],
    *,
    catalog: PetCatalog | None = None,
    max_cost: int = 16,
    team_size: int = 6,
    allow_duplicates: bool = False,
    exact_cost: bool = False,
) -> int:
    """校验阵容规格是否合法，返回总费用。失败时抛出 ValueError。"""
    cat = catalog or get_catalog()
    if not isinstance(members, (list, tuple)) or len(members) != team_size:
        raise ValueError(f'阵容人数必须为 {team_size}，实际为 {len(members) if members is not None else 0}')
    seen = set()
    total_cost = 0
    for idx, m in enumerate(members):
        if not isinstance(m, dict) or 'name' not in m:
            raise ValueError(f'第 {idx} 号位格式错误: {m!r}')
        name = m['name']
        entry = cat.get(name)
        if not allow_duplicates and name in seen:
            raise ValueError(f'阵容包含重复宠物: {name}')
        seen.add(name)
        plugin = pets.get_plugin(name)
        skills = m.get('skills')
        if skills is not None:
            sk_list = [int(s) for s in skills]
            if not (1 <= len(sk_list) <= 4):
                raise ValueError(f'{name} 技能数量必须在 1~4 之间: {sk_list}')
            allowed = plugin.allowed_skills()
            if not set(sk_list) <= allowed:
                bad = sorted(set(sk_list) - allowed)
                raise ValueError(f'{name} 包含非法技能 {bad}')
        tid = m.get('talent_id')
        if tid not in (None, 0):
            valid_tids = {t[0] for t in entry.talents}
            if plugin.talent_override is not None:
                for ov in plugin.talent_override:
                    if isinstance(ov, int) or (isinstance(ov, str) and ov.isdigit()):
                        valid_tids.add(int(ov))
            if int(tid) not in valid_tids:
                raise ValueError(f'{name} 血脉 {tid} 非法，可选: {sorted(valid_tids)}')
        total_cost += entry.effective_cost
    if exact_cost and total_cost != max_cost:
        raise ValueError(f'阵容总费用必须精确为 {max_cost}，实际为 {total_cost}')
    if total_cost > max_cost:
        raise ValueError(f'阵容总费用超出上限 {max_cost}，实际为 {total_cost}')
    return total_cost


def _sample_cost_combo(
    pool_names: list[str],
    catalog: PetCatalog,
    rng: random.Random,
    *,
    team_size: int = 6,
    target_cost: int = 16,
    exact_cost: bool = True,
) -> list[str]:
    """按费用分桶随机化回溯采样 team_size 只不重复宠物。"""
    buckets: dict[int, list[str]] = {}
    for nm in pool_names:
        c = catalog.effective_cost(nm)
        buckets.setdefault(c, []).append(nm)
    costs = sorted(buckets.keys(), reverse=True)
    if not costs:
        raise ValueError('宠池为空')
    min_c, max_c = costs[-1], costs[0]

    # 先快速随机化寻找费用分配方案，再从对应费用桶无放回抽宠
    for _ in range(120):
        rem_slots = team_size
        rem_cost = target_cost
        chosen_costs = []
        ok = True
        avail_cnt = {c: len(buckets[c]) for c in costs}
        for _step in range(team_size):
            rem_after = rem_slots - 1
            feas = []
            for c in costs:
                if avail_cnt[c] <= 0:
                    continue
                if c > rem_cost:
                    continue
                lo = rem_after * min_c
                hi = rem_after * max_c
                if exact_cost:
                    if lo <= rem_cost - c <= hi:
                        feas.append(c)
                else:
                    if lo <= rem_cost - c:
                        feas.append(c)
            if not feas:
                ok = False
                break
            c = rng.choice(feas)
            chosen_costs.append(c)
            avail_cnt[c] -= 1
            rem_cost -= c
            rem_slots -= 1
        if ok and (not exact_cost or rem_cost == 0):
            picked: list[str] = []
            used_by_c: dict[int, set[str]] = {}
            for c in chosen_costs:
                cand = [nm for nm in buckets[c] if nm not in used_by_c.get(c, ())]
                nm = rng.choice(cand)
                picked.append(nm)
                used_by_c.setdefault(c, set()).add(nm)
            rng.shuffle(picked)
            return picked

    # 兜底：随机抽取满足 <= target_cost 的阵容
    names = pool_names[:]
    for _ in range(200):
        rng.shuffle(names)
        pick = names[:team_size]
        if sum(catalog.effective_cost(n) for n in pick) <= target_cost:
            return pick
    raise ValueError(f'无法在给定宠池中采样到 {team_size} 只总费 <= {target_cost} 的阵容')


class TeamPool:
    """支持 meta_teams / meta_pool / full_pool 三种模式的通用 16 费阵容采样器。"""

    VALID_MODES = ('meta_teams', 'meta_pool', 'full_pool')

    def __init__(self, meta_path: Path | str = DEFAULT_META_PATH, catalog: PetCatalog | None = None):
        self.meta_path = Path(meta_path)
        self.catalog = catalog or get_catalog()
        data = json.loads(self.meta_path.read_text(encoding='utf-8'))
        self.max_cost = int(data.get('max_cost', 16))
        self.team_size = int(data.get('team_size', 6))
        self.meta_pool_pets: list[str] = list(data.get('meta_pool_pets', []))
        self.templates: list[dict] = list(data.get('teams', []))
        self._template_by_id: dict[str, dict] = {}

        if not self.meta_pool_pets:
            raise ValueError('meta_teams.json 缺少 meta_pool_pets')
        for nm in self.meta_pool_pets:
            self.catalog.get(nm)

        for tmpl in self.templates:
            tid = tmpl['id']
            validate_team_spec(
                tmpl['members'],
                catalog=self.catalog,
                max_cost=self.max_cost,
                team_size=self.team_size,
                exact_cost=False,
            )
            self._template_by_id[tid] = tmpl

        self._weights = [float(t.get('weight', 1.0)) for t in self.templates]
        self._all_names = self.catalog.all_names()

    def _spec_from_names(
        self,
        names: list[str],
        rng: random.Random,
        randomize_skills: bool = False,
    ) -> list[dict]:
        specs = []
        for nm in names:
            entry = self.catalog.get(nm)
            if randomize_skills and len(entry.skill_pool) >= 4:
                sk = rng.sample(list(entry.skill_pool), 4)
            else:
                sk = list(entry.default_skills)
            if randomize_skills and entry.talents:
                tid = rng.choice(entry.talents)[0]
            else:
                tid = entry.default_talent_id or None
            specs.append({'name': nm, 'talent_id': tid, 'skills': sk})
        return specs

    def compile_team(
        self,
        members: list[dict],
        rng: random.Random | None = None,
        *,
        jitter_pct: float = 0.0,
        shuffle_lead: bool = False,
        validate: bool = False,
    ):
        """将阵容规格编译为可用于 LadderGame / ManualGame 的 Fighter 列表。"""
        if validate:
            validate_team_spec(
                members,
                catalog=self.catalog,
                max_cost=self.max_cost,
                team_size=self.team_size,
                exact_cost=False,
            )
        if rng is None and (jitter_pct > 0.0 or shuffle_lead):
            rng = random.Random()
        fighters = []
        for m in members:
            base = self.catalog.get_fighter(m['name'], m.get('skills'), m.get('talent_id'))
            overrides = {}
            if 'awake' in m:
                overrides['awake'] = bool(m['awake'])
            if not isinstance(m.get('stats'), dict):
                std = build_standard_ladder_panel(m['name'], awake=bool(m.get('awake', True)))
                overrides.update(std['stats'])
                for int_field in ('hit', 'dodge', 'gear_crit', 'gear_anti_crit', 'intimacy'):
                    overrides[int_field] = int(std[int_field])
                for tup_field in ('guardian', 'ev'):
                    overrides[tup_field] = tuple(int(x) for x in std[tup_field])
            else:
                overrides.update(m['stats'])
            for int_field in ('hit', 'dodge', 'gear_crit', 'gear_anti_crit', 'intimacy'):
                if int_field in m and m[int_field] is not None:
                    overrides[int_field] = int(m[int_field])
            for tup_field in ('guardian', 'ev'):
                if tup_field in m and m[tup_field] is not None:
                    overrides[tup_field] = tuple(int(x) for x in m[tup_field])
            if jitter_pct > 0.0:
                for k in ('hp', 'attack', 'defense', 'magic', 'resist', 'speed'):
                    v = overrides.get(k, getattr(base, k))
                    scale = 1.0 + rng.uniform(-jitter_pct, jitter_pct)
                    overrides[k] = max(1, int(round(v * scale)))
            fighters.append(replace(base, **overrides) if overrides else base)
        if shuffle_lead and len(fighters) > 1:
            lead_idx = rng.randrange(len(fighters))
            if lead_idx != 0:
                fighters[0], fighters[lead_idx] = fighters[lead_idx], fighters[0]
        return fighters

    def _mutate_template(
        self,
        members: list[dict],
        rng: random.Random,
        max_swaps: int = 2,
    ) -> list[dict]:
        """从强队模板替换 1~2 只同费用或总费平衡的 meta_pool 宠。"""
        out = [dict(m) for m in members]
        used = {m['name'] for m in out}
        n_swaps = rng.randint(1, min(max_swaps, len(out)))
        idxs = rng.sample(range(len(out)), n_swaps)
        for idx in idxs:
            old_name = out[idx]['name']
            old_cost = self.catalog.effective_cost(old_name)
            cands = [
                nm for nm in self.meta_pool_pets
                if nm not in used and self.catalog.effective_cost(nm) == old_cost
            ]
            if not cands:
                continue
            new_nm = rng.choice(cands)
            entry = self.catalog.get(new_nm)
            used.discard(old_name)
            used.add(new_nm)
            out[idx] = {
                'name': new_nm,
                'talent_id': entry.default_talent_id or None,
                'skills': list(entry.default_skills),
            }
        return out

    def sample_team(
        self,
        mode: str = 'meta_teams',
        rng: random.Random | None = None,
        *,
        jitter_pct: float = 0.0,
        shuffle_lead: bool = False,
        mutate_prob: float = 0.5,
        randomize_skills: bool = False,
        exact_cost: bool = True,
        template_id: str | None = None,
    ):
        """按指定模式采样一队合法 16 费阵容，返回 (fighters, meta_dict)。"""
        if rng is None:
            rng = random.Random()
        if mode not in self.VALID_MODES:
            raise ValueError(f'不支持的采样模式: {mode}，可选: {self.VALID_MODES}')

        if mode == 'meta_teams':
            if template_id is not None:
                tmpl = self._template_by_id[template_id]
            else:
                tmpl = rng.choices(self.templates, weights=self._weights, k=1)[0]
            members = [dict(m) for m in tmpl['members']]
            meta = {'mode': mode, 'template_id': tmpl['id'], 'template_name': tmpl.get('name', tmpl['id'])}
        elif mode == 'meta_pool':
            if self.templates and rng.random() < mutate_prob:
                tmpl = rng.choices(self.templates, weights=self._weights, k=1)[0]
                members = self._mutate_template(tmpl['members'], rng, max_swaps=2)
                meta = {'mode': mode, 'template_id': tmpl['id'] + '+mut'}
            else:
                names = _sample_cost_combo(
                    self.meta_pool_pets,
                    self.catalog,
                    rng,
                    team_size=self.team_size,
                    target_cost=self.max_cost,
                    exact_cost=exact_cost,
                )
                members = self._spec_from_names(names, rng, randomize_skills=randomize_skills)
                meta = {'mode': mode, 'template_id': 'meta_pool_sample'}
        else:  # full_pool
            names = _sample_cost_combo(
                self._all_names,
                self.catalog,
                rng,
                team_size=self.team_size,
                target_cost=self.max_cost,
                exact_cost=exact_cost,
            )
            members = self._spec_from_names(names, rng, randomize_skills=randomize_skills)
            meta = {'mode': mode, 'template_id': 'full_pool_sample'}

        fighters = self.compile_team(members, rng=rng, jitter_pct=jitter_pct, shuffle_lead=shuffle_lead)
        meta['names'] = [f.name for f in fighters]
        meta['cost'] = sum(self.catalog.effective_cost(f.name) for f in fighters)
        return fighters, meta

    def sample_matchup(
        self,
        mode: str = 'meta_teams',
        rng: random.Random | None = None,
        *,
        mirror: bool = False,
        jitter_pct: float = 0.0,
        shuffle_lead: bool = False,
        mutate_prob: float = 0.5,
        randomize_skills: bool = False,
        exact_cost: bool = True,
        template_id: str | None = None,
    ):
        """采样一对对战阵容，返回 (team0_fighters, team1_fighters, matchup_meta)。"""
        if rng is None:
            rng = random.Random()
        t0, m0 = self.sample_team(
            mode,
            rng=rng,
            jitter_pct=jitter_pct,
            shuffle_lead=shuffle_lead,
            mutate_prob=mutate_prob,
            randomize_skills=randomize_skills,
            exact_cost=exact_cost,
            template_id=template_id,
        )
        if mirror:
            t1 = list(t0)
            if shuffle_lead and len(t1) > 1:
                lead_idx = rng.randrange(len(t1))
                if lead_idx != 0:
                    t1[0], t1[lead_idx] = t1[lead_idx], t1[0]
            m1 = dict(m0, names=[f.name for f in t1])
        else:
            t1, m1 = self.sample_team(
                mode,
                rng=rng,
                jitter_pct=jitter_pct,
                shuffle_lead=shuffle_lead,
                mutate_prob=mutate_prob,
                randomize_skills=randomize_skills,
                exact_cost=exact_cost,
                template_id=template_id,
            )
        return t0, t1, {'team0': m0, 'team1': m1, 'mirror': mirror}
