"""Batch 99a: 通用公开机制读取层（b99）。

严格原则：
1. 仅读取公开信息过滤后的只读代理视图，绝不泄露敌方隐藏五维、EV、亲密度、私有计数、未公开选招或 RNG；
2. 复用 development96.milestones() 与 routes97.ledger() 统一资源与阈值语义；
   严禁调用 adjustment()、project()、unit_weight() 或任何未来推演结果；
3. 主/次资源槽按静态定义固定，绝不随运行期层数动态互换；
4. Mask 统一语义：(applicable, known) 仅允许 (0, 0)、(1, 0)（值强制 0.0）、(1, 1)；
   物理上禁止写出 (0, 1)。
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import hashlib
import inspect
import json
from pathlib import Path
import re
from typing import Any

from ai_v3 import development96 as dev96
from ai_v3 import routes97 as r97
from ai_v3.skill_meta_v3 import ALL_JSON_PATH, get_skill_semantic
import pets

UNIT_MECH_DIM = 24
TARGET_REL_DIM = 8
ACTION_COND_DIM = 16

B99_FLOAT_KEYS = (
    'unit_mechanisms',
    'target_relations',
    'action_conditions',
)
B99_BOOL_KEYS = (
    'unit_mechanisms_known',
    'unit_mechanisms_applicable',
    'target_relations_known',
    'target_relations_applicable',
    'action_conditions_known',
    'action_conditions_applicable',
)
B99_OBS_KEYS = B99_FLOAT_KEYS + B99_BOOL_KEYS

# 固定资源/标记语义词表（21 项，0 恒为 none）
RESOURCE_VOCAB: tuple[str, ...] = (
    'none',
    'melody',
    'songs',
    'mana',
    'gangqi',
    'buds',
    'resonance',
    'baiduo',
    'douqi',
    'rewind',
    'hunt_mark',
    'charm',
    'gangqi_target',
    'bud_target',
    'shadow',
    'energy_stack',
    'ammo_stack',
    'stance_state',
    'heal_bank',
    'aura_stack',
    'mark_generic',
)
RESOURCE_VOCAB_SIZE = len(RESOURCE_VOCAB)
RESOURCE_TO_ID: dict[str, int] = {name: idx for idx, name in enumerate(RESOURCE_VOCAB)}

# 通用资源键注册表（按语义类别固定顺序，不含任何宠物名）
# (res_type, mem_key, capacity, threshold, clear_on_exit, public_on_opp, one_shot)
_RESOURCE_SPEC_DEFS: tuple[tuple[str, str, float, float, bool, bool, bool], ...] = (
    ('melody', 'melody', 6.0, 3.0, False, True, False),
    ('songs', 'songs', 3.0, 3.0, False, True, False),
    ('mana', 'mana', 4.0, 1.0, False, True, False),
    ('gangqi', 'gangqi', 6.0, 1.0, False, True, False),
    ('buds', 'plucked_count', 6.0, 1.0, False, True, False),
    ('resonance', 'resonance', 4.0, 2.0, False, True, False),
    ('baiduo', 'baiduo', 5.0, 2.0, False, True, False),
    ('douqi', 'douqi', 100.0, 20.0, False, True, False),
    ('rewind', 'rewind_left', 3.0, 1.0, False, True, True),
    ('energy_stack', 'energy', 8.0, 1.0, False, True, False),
    ('energy_stack', 'zhanyi', 8.0, 1.0, False, True, False),
    ('energy_stack', 'nuqi', 8.0, 1.0, False, True, False),
    ('energy_stack', 'lingli', 8.0, 1.0, False, True, False),
    ('energy_stack', 'lingqi', 8.0, 1.0, False, True, False),
    ('energy_stack', 'jianyi', 8.0, 1.0, False, True, False),
    ('energy_stack', 'gongli', 8.0, 1.0, False, True, False),
    ('energy_stack', 'xuzhiqi', 8.0, 1.0, False, True, False),
    ('energy_stack', 'shuangqi', 8.0, 1.0, False, True, False),
    ('energy_stack', 'wangyue', 8.0, 1.0, False, True, False),
    ('energy_stack', 'refract', 8.0, 1.0, False, True, False),
    ('energy_stack', 'feitian', 8.0, 1.0, False, True, False),
    ('energy_stack', 'dianzi', 8.0, 1.0, False, True, False),
    ('ammo_stack', 'missiles', 6.0, 1.0, False, True, False),
    ('ammo_stack', 'axe_missiles', 6.0, 1.0, False, True, False),
    ('ammo_stack', 'blur_photos', 6.0, 1.0, False, True, False),
    ('energy_stack', 'satiety', 6.0, 1.0, False, True, False),
    ('energy_stack', 'yinci_layers', 6.0, 1.0, False, True, False),
    ('energy_stack', 'gaia_stacks', 6.0, 1.0, False, True, False),
    ('energy_stack', 'flame_mark', 6.0, 1.0, False, True, False),
    ('energy_stack', 'fuying_mark', 6.0, 1.0, False, True, False),
    ('energy_stack', 'hate_mark', 6.0, 1.0, False, True, False),
    ('energy_stack', 'nuhuo', 6.0, 1.0, False, True, False),
    ('energy_stack', 'shajin', 6.0, 1.0, False, True, False),
    ('energy_stack', 'yanying', 6.0, 1.0, False, True, False),
    ('energy_stack', 'jiaoxia', 6.0, 1.0, False, True, False),
    ('energy_stack', 'huangyan', 6.0, 1.0, False, True, False),
    ('energy_stack', 'youling', 6.0, 1.0, False, True, False),
    ('energy_stack', 'lotus_dew', 6.0, 1.0, False, True, False),
    ('energy_stack', 'lotus_relic', 6.0, 1.0, False, True, False),
    ('energy_stack', 'miaosuan', 6.0, 1.0, False, True, False),
    ('energy_stack', 'zhongling', 6.0, 1.0, False, True, False),
    ('energy_stack', 'zhenshou', 6.0, 1.0, False, True, False),
    ('energy_stack', 'tongling', 6.0, 1.0, False, True, False),
    ('stance_state', 'chenxing_state', 2.0, 1.0, False, True, False),
    ('stance_state', 'duoluo_state', 2.0, 1.0, False, True, False),
    ('stance_state', 'xielv', 4.0, 1.0, False, True, False),
    ('stance_state', 'dawn_awake', 1.0, 1.0, False, True, True),
    ('stance_state', 'dingdong_berserk', 1.0, 1.0, False, True, False),
    ('aura_stack', 'fire_feather', 6.0, 1.0, False, True, False),
    ('aura_stack', 'reclaim_count', 6.0, 1.0, False, True, False),
    ('heal_bank', 'heal_bank', 500.0, 100.0, False, True, False),
)

_KEY_TO_RES_SPEC: dict[str, tuple[str, str, float, float, bool, bool, bool]] = {
    row[1]: row for row in _RESOURCE_SPEC_DEFS
}

# 公开可见的敌方 memory / local 白名单（绝不透传私有计数、未公开选招或隐藏状态）
_PUBLIC_OPP_MEM_KEYS: frozenset[str] = frozenset(
    k for k in _KEY_TO_RES_SPEC
) | frozenset({
    'gangqi_targets', 'foe_buds', 'charmed_targets', 'shadow',
    'attack_counts', 'gangqi_immune', 'started',
})
_PUBLIC_OPP_LOCAL_KEYS: frozenset[str] = frozenset({
    'immune', 'negative', 'extra_pp', 'reverse', 'follow',
    'aodou_entry_uses', 'entry_protect_uses', 'entry_immune',
    'hunt_mark', 'first_cast_done', 'yaojie', 'xuanhua',
    'zhiyao_buff', 'changyu_fixed_red', 'zhengui', 'nahuo', 'tengwu',
})

_NEXT_HIT_BUFF_KEYS: tuple[str, ...] = (
    'huanyu_next_power', 'next_power_up', 'next_hit_bonus',
    'next_fixed', 'next_prio', 'next_crit', 'qianlu_power_up',
    'star_cloud_next', 'hail_next', 'resist_bonus',
)

_ENTRY_PROTECT_KEYS: tuple[str, ...] = ('aodou_entry_uses', 'entry_protect_uses')
_LOCK_STAGE_KEYS: tuple[str, ...] = ('lock_stage', 'stage_lock', 'lock_turns')

_FIELD_NAMES_WEATHER: frozenset[str] = frozenset({
    '暴晒', '阴雨', '冰雹', '雷暴', '疾风', '迷雾', '星云', '陨石', '圣光', '血月', '曙光',
})
_FIELD_NAMES_ENV: frozenset[str] = frozenset({
    '瘴气', '沃土', '龙阵', '化境', '迷宫', '铁壁', '芬芳', '暗黑城', '风林火山', '乐园', '星辰', '电磁',
})
_ALL_FIELD_NAMES: tuple[str, ...] = tuple(sorted(_FIELD_NAMES_WEATHER | _FIELD_NAMES_ENV))


def _compute_vocab_hash() -> str:
    payload = json.dumps({
        'vocab': list(RESOURCE_VOCAB),
        'specs': [list(r) for r in _RESOURCE_SPEC_DEFS],
    }, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()[:16]


def _compute_schema_hash() -> str:
    payload = json.dumps({
        'version': 'b99',
        'keys': list(B99_OBS_KEYS),
        'shapes': {
            'unit_mechanisms': [12, UNIT_MECH_DIM],
            'target_relations': [2, 6, TARGET_REL_DIM],
            'action_conditions': [4, ACTION_COND_DIM],
        },
        'vocab_hash': _compute_vocab_hash(),
    }, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()[:16]


MECHANISM_VOCAB_HASH: str = _compute_vocab_hash()
B99_SCHEMA_HASH: str = _compute_schema_hash()


@dataclass(frozen=True)
class _ResSpec:
    res_type: str
    res_id: int
    mem_key: str
    cap: float
    threshold: float
    clear_on_exit: bool
    public_on_opp: bool
    one_shot: bool


@dataclass(frozen=True)
class _PetMechSchema:
    primary: _ResSpec | None
    secondary: _ResSpec | None
    target_mark_type: str
    target_mark_id: int
    target_mark_cap: float
    target_mark_threshold: float
    target_keep_on_exit: bool
    has_next_hit_hook: bool
    has_entry_protect: bool
    has_status_badges: bool
    has_foe_badges: bool
    coverage_class: str  # 'supported' | 'public_event_derived' | 'not_applicable' | 'missing_def'
    unmapped_keys: tuple[str, ...] = ()


@dataclass(frozen=True)
class _SkillCondSchema:
    res_gen: bool
    res_spend: bool
    res_convert: bool
    summons_weather: bool
    summons_env: bool
    summon_fields: tuple[str, ...]
    prefers_empty_field: bool
    auto_follow: bool
    first_dep: bool
    target_stay_dep: bool
    uses_next_hit: bool
    extra_pp_self: bool
    restore_pp: bool
    del_pp: bool


def _make_res_spec(raw: tuple[str, str, float, float, bool, bool, bool]) -> _ResSpec:
    rtype, mkey, cap, thr, clr, pub, one = raw
    return _ResSpec(rtype, RESOURCE_TO_ID[rtype], mkey, cap, thr, clr, pub, one)


_KEY_RE = re.compile(r"(?:mem|m|loc|local|owner_mem|cast\.m|c\.m)\s*(?:\.get\(|\[\s*)['\"]([a-zA-Z0-9_]+)['\"]")
_SKIP_INTERNAL_KEYS: frozenset[str] = frozenset({
    'local', 'odd', 'entries', 'ally_types', 'selected', 'selected_priority',
    'cast_priority', 'previous_cast_priority', 'foe_stay_turns', 'follow',
    'immune', 'negative', 'reverse', 'extra_pp', 'first_cast_done',
    'rewind_snap', 'rewind_recorded', 'rewound_this_stay', 'non_lead_enter',
    'park_followup_red', 'aodou_entry_uses', 'entry_protect_uses',
    'entry_immune', 'gangqi_init', 'gangqi_immune', 'gangqi_targets',
    'foe_buds', 'charmed_targets', 'attack_counts', 'youling_inited',
})


@lru_cache(maxsize=1)
def _load_all_json_texts() -> dict[str, str]:
    out: dict[str, str] = {}
    if not ALL_JSON_PATH.exists():
        return out
    try:
        raw_list = json.loads(ALL_JSON_PATH.read_text(encoding='utf-8'))
    except Exception:
        return out
    for pet_rec in raw_list:
        for item in pet_rec.get('条目') or []:
            if item.get('类型') == '技能' and item.get('名称'):
                nm = str(item['名称']).strip()
                parts = [str(item.get('正文') or '')]
                for sup in item.get('补充说明') or []:
                    if isinstance(sup, dict):
                        parts.append(str(sup.get('正文') or sup.get('text') or ''))
                    else:
                        parts.append(str(sup))
                body = '\n'.join(parts)
                if nm not in out or len(body) > len(out[nm]):
                    out[nm] = body
    return out


_PET_SCHEMA_CACHE: dict[str, _PetMechSchema] = {}
_SKILL_COND_CACHE: dict[tuple[int, str, int, str], _SkillCondSchema] = {}


def _pet_mech_schema(pet_name: str) -> _PetMechSchema:
    cached = _PET_SCHEMA_CACHE.get(pet_name)
    if cached is not None:
        return cached
    pl = pets.get_plugin(pet_name)
    if pl is None:
        sc = _PetMechSchema(None, None, 'none', 0, 1.0, 1.0, False, False, False, False, False, 'not_applicable')
        _PET_SCHEMA_CACHE[pet_name] = sc
        return sc

    src = ''
    try:
        src = inspect.getsource(type(pl))
    except (OSError, TypeError):
        src = ''

    found_keys = set(_KEY_RE.findall(src))
    matched_specs: list[tuple[str, str, float, float, bool, bool, bool]] = []
    seen_keys: set[str] = set()
    for row in _RESOURCE_SPEC_DEFS:
        if row[1] in found_keys and row[1] not in seen_keys:
            matched_specs.append(row)
            seen_keys.add(row[1])

    primary = _make_res_spec(matched_specs[0]) if len(matched_specs) >= 1 else None
    secondary = _make_res_spec(matched_specs[1]) if len(matched_specs) >= 2 else None

    # 目标标记静态判定（按通用结构特征）
    if 'gangqi_targets' in found_keys:
        tmark, tcap, tthr, tkeep = 'gangqi_target', 6.0, 1.0, True
    elif 'foe_buds' in found_keys:
        tmark, tcap, tthr, tkeep = 'bud_target', 3.0, 3.0, True
    elif 'charmed_targets' in found_keys:
        tmark, tcap, tthr, tkeep = 'charm', 1.0, 1.0, True
    elif 'hunt_mark' in found_keys:
        tmark, tcap, tthr, tkeep = 'hunt_mark', 8.0, 1.0, True
    elif 'foe_status_badges' in src and 'def foe_status_badges' in src:
        tmark, tcap, tthr, tkeep = 'mark_generic', 6.0, 1.0, True
    else:
        tmark, tcap, tthr, tkeep = 'none', 1.0, 1.0, False

    has_next_hit = any(k in src for k in _NEXT_HIT_BUFF_KEYS)
    has_entry = any(k in src for k in _ENTRY_PROTECT_KEYS) or ('entry_immune' in src)
    has_sb = 'def status_badges' in src
    has_fsb = 'def foe_status_badges' in src

    unmapped = tuple(sorted(
        k for k in found_keys
        if k not in _KEY_TO_RES_SPEC
        and k not in _SKIP_INTERNAL_KEYS
        and k not in _NEXT_HIT_BUFF_KEYS
        and k not in _PUBLIC_OPP_LOCAL_KEYS
        and not k.endswith('_turn')
        and not k.endswith('_done')
        and not k.endswith('_used')
        and not k.endswith('_init')
        and not k.endswith('_left')
        and not k.startswith('last_')
        and not k.startswith('prev_')
        and not k.startswith('tmp_')
        and not k.startswith('_')
        and len(k) >= 4
    ))

    if primary is not None or tmark != 'none':
        cov = 'supported'
    elif has_sb or has_fsb or has_entry or 'priority_bonus' in src:
        cov = 'public_event_derived' if not unmapped else 'missing_def'
    elif unmapped:
        cov = 'missing_def'
    else:
        cov = 'not_applicable'

    sc = _PetMechSchema(
        primary=primary,
        secondary=secondary,
        target_mark_type=tmark,
        target_mark_id=RESOURCE_TO_ID[tmark],
        target_mark_cap=tcap,
        target_mark_threshold=tthr,
        target_keep_on_exit=tkeep,
        has_next_hit_hook=has_next_hit,
        has_entry_protect=has_entry,
        has_status_badges=has_sb,
        has_foe_badges=has_fsb,
        coverage_class=cov,
        unmapped_keys=unmapped[:6],
    )
    _PET_SCHEMA_CACHE[pet_name] = sc
    return sc


def _skill_cond_schema(sid: int, skill_name: str, power: int, category: str) -> _SkillCondSchema:
    ck = (sid, skill_name, power, category)
    cached = _SKILL_COND_CACHE.get(ck)
    if cached is not None:
        return cached
    sem = get_skill_semantic(sid, version='b95')
    texts = _load_all_json_texts()
    txt = texts.get(skill_name, '')
    t_compact = txt.replace(' ', '')

    summon_fields = tuple(fn for fn in _ALL_FIELD_NAMES if fn in t_compact)
    sum_w = any(fn in _FIELD_NAMES_WEATHER for fn in summon_fields)
    sum_e = any(fn in _FIELD_NAMES_ENV for fn in summon_fields)
    prefers_empty = ('无天气' in t_compact or '无环境' in t_compact or '空场' in t_compact)

    res_gen = any(kw in t_compact for kw in ('获得', '增加', '回复', '累计', '滋养', '打入', '记录', '+1', '+2'))
    res_spend = any(kw in t_compact for kw in ('消耗', '扣除', '清除自身', '引爆', '释放', '兑现'))
    res_convert = any(kw in t_compact for kw in ('转化', '转换为', '变为', '替代', '成歌', '采撷', '回溯'))
    auto_follow = any(kw in t_compact for kw in ('连续', '额外回合', '再次发动', '后续回合', '多回合'))
    first_dep = any(kw in t_compact for kw in ('先手', '先行动', '比对手先', '后手', '后行动'))
    target_stay_dep = any(kw in t_compact for kw in ('未换', '留场', '换下', '驱逐', '目标在场'))
    uses_next_hit = any(kw in t_compact for kw in ('下次', '下一招', '下回合威力', '下一击'))
    extra_pp_self = any(kw in t_compact for kw in ('额外消耗', '双倍消耗', '多消耗'))
    restore_pp = (sem[17] > 0.5 and ('pp' in t_compact.lower())) or ('回复' in t_compact and 'pp' in t_compact.lower())
    del_pp = sem[13] > 0.5 or ('删pp' in t_compact.lower() or '删除' in t_compact and 'pp' in t_compact.lower())

    sc = _SkillCondSchema(
        res_gen=res_gen,
        res_spend=res_spend,
        res_convert=res_convert,
        summons_weather=sum_w,
        summons_env=sum_e,
        summon_fields=summon_fields,
        prefers_empty_field=prefers_empty,
        auto_follow=auto_follow,
        first_dep=first_dep,
        target_stay_dep=target_stay_dep,
        uses_next_hit=uses_next_hit,
        extra_pp_self=extra_pp_self,
        restore_pp=restore_pp,
        del_pp=del_pp,
    )
    _SKILL_COND_CACHE[ck] = sc
    return sc


_EMPTY_DICT: dict[str, Any] = {}


def _filter_public_memory(mem_list: list[dict], *, is_own: bool) -> list[dict]:
    if is_own:
        return mem_list
    out: list[dict] = []
    pub_mk = _PUBLIC_OPP_MEM_KEYS
    pub_lk = _PUBLIC_OPP_LOCAL_KEYS
    for m in mem_list:
        pub_m: dict[str, Any] = {}
        for k, v in m.items():
            if k in pub_mk:
                pub_m[k] = v
        raw_loc = m.get('local')
        if raw_loc:
            pub_loc: dict[str, Any] = {}
            for k, v in raw_loc.items():
                if k in pub_lk:
                    pub_loc[k] = v
            pub_m['local'] = pub_loc
        else:
            pub_m['local'] = _EMPTY_DICT
        out.append(pub_m)
    return out


class _PublicGameProxy:
    """只读公开代理视图：过滤敌方未公开 memory/local，供 milestones() / ledger() 安全复用。"""
    __slots__ = ('battle', 'spec', 'memory', 'pp', 'turn', 'fields', 'board')

    def __init__(self, game, side: int):
        opp = 1 - side
        self.battle = game.battle
        self.spec = game.spec
        mem0 = _filter_public_memory(game.memory[0], is_own=(side == 0))
        mem1 = _filter_public_memory(game.memory[1], is_own=(side == 1))
        self.memory = (mem0, mem1)
        self.pp = game.pp
        self.turn = game.turn
        self.fields = game.fields
        self.board = getattr(game, 'board', None)
        _ = opp


@dataclass
class PublicMechanismView:
    proxy: _PublicGameProxy
    side: int
    tracker: Any
    own_milestones: list[dict]
    opp_milestones: list[dict]
    own_ledgers: list[r97.Ledger]
    opp_ledgers: list[r97.Ledger]
    weather_active: str
    env_active: str
    common_field: str


def build_public_mechanism_view(game, side: int, tracker=None) -> PublicMechanismView:
    """构建公开过滤只读视图，并复用 development96.milestones() 与 routes97.ledger()。"""
    opp = 1 - side
    # 仅计算己方前排→敌方 6 槽与敌方前排→己方 6 槽，避免冗余构建 _PublicGameProxy.memory 列表
    proxy = _PublicGameProxy(game, side)
    own_ms = dev96.milestones(proxy, side)
    opp_ms = dev96.milestones(proxy, opp)
    own_act = proxy.battle.teams[side].active
    opp_act = proxy.battle.teams[opp].active
    own_ledgers = [
        r97.ledger(proxy, side, own_act, t_slot)
        for t_slot in range(len(proxy.battle.teams[opp].members))
    ]
    opp_ledgers = [
        r97.ledger(proxy, opp, opp_act, t_slot)
        for t_slot in range(len(proxy.battle.teams[side].members))
    ]
    w_act = getattr(proxy.fields.weather, 'active', '') or ''
    e_act = getattr(proxy.fields.environment, 'active', '') or ''
    if hasattr(game, 'common_field'):
        c_field = game.common_field() or ''
    else:
        c_field = e_act or w_act
    return PublicMechanismView(
        proxy=proxy,
        side=side,
        tracker=tracker,
        own_milestones=own_ms,
        opp_milestones=opp_ms,
        own_ledgers=own_ledgers,
        opp_ledgers=opp_ledgers,
        weather_active=w_act,
        env_active=e_act,
        common_field=c_field,
    )


def _write_cell(
    vals: list[float],
    knowns: list[bool],
    apps: list[bool],
    idx: int,
    val: float,
    applicable: bool,
    known: bool,
) -> None:
    """严格写入 (applicable, known) 掩码：禁止 (0, 1)；(1, 0) 强制写 0.0。"""
    if not applicable:
        vals[idx] = 0.0
        knowns[idx] = False
        apps[idx] = False
    elif not known:
        vals[idx] = 0.0
        knowns[idx] = False
        apps[idx] = True
    else:
        vals[idx] = float(val)
        knowns[idx] = True
        apps[idx] = True


def _encode_res_block(
    vals: list[float],
    knowns: list[bool],
    apps: list[bool],
    offset: int,
    spec: _ResSpec | None,
    mem: dict,
    ms_row: dict,
    *,
    is_own: bool,
    alive: bool,
) -> None:
    if spec is None or not alive:
        return
    if not is_own and not spec.public_on_opp:
        apps[offset:offset + 6] = (True, True, True, True, True, True)
        return

    mk = spec.mem_key
    raw_val = ms_row.get(mk)
    if raw_val is None:
        raw_val = mem.get(mk, 0)
    cur = float(raw_val) if raw_val else 0.0
    if cur < 0.0:
        cur = 0.0
    cap = spec.cap
    # 复用 milestones() 中的真实阈值（如咏叹调 3 vs 宣叙调 5）
    if mk == 'melody' and 'to_song' in ms_row:
        to_next = ms_row['to_song']
        if to_next is None:
            thr = dist = ready = 0.0
        else:
            dist = float(to_next)
            thr = (cur + dist) if dist > 0.0 else spec.threshold
            if thr < 1.0:
                thr = 1.0
            ready = 1.0 if dist <= 0.0 else 0.0
    else:
        thr = spec.threshold
        dist = thr - cur if cur < thr else 0.0
        ready = cur // thr

    vals[offset] = spec.res_id / 20.0
    v1 = cur / cap
    vals[offset + 1] = v1 if v1 < 1.0 else 1.0
    v2 = cap / 100.0
    vals[offset + 2] = v2 if v2 < 1.0 else 1.0
    v3 = thr / cap
    vals[offset + 3] = v3 if v3 < 1.0 else 1.0
    v4 = dist / cap
    vals[offset + 4] = v4 if v4 < 1.0 else 1.0
    v5 = ready / 6.0
    vals[offset + 5] = v5 if v5 < 1.0 else 1.0
    knowns[offset:offset + 6] = (True, True, True, True, True, True)
    apps[offset:offset + 6] = (True, True, True, True, True, True)


def encode_unit_mechanisms(
    view: PublicMechanismView,
) -> tuple[list[list[float]], list[list[bool]], list[list[bool]]]:
    """编码 12×24 单位公开机制特征与 (known, applicable) 掩码。"""
    p = view.proxy
    side = view.side
    opp = 1 - side
    turn = p.turn
    tracker = view.tracker

    out_v: list[list[float]] = []
    out_k: list[list[bool]] = []
    out_a: list[list[bool]] = []

    for t_side in (side, opp):
        is_own = (t_side == side)
        team = p.battle.teams[t_side]
        ms_list = view.own_milestones if is_own else view.opp_milestones
        turns_on = tracker.turns_on_field[t_side] if (tracker is not None and hasattr(tracker, 'turns_on_field')) else 0

        for slot in range(6):
            vals = [0.0] * UNIT_MECH_DIM
            knowns = [False] * UNIT_MECH_DIM
            apps = [False] * UNIT_MECH_DIM
            if slot >= len(team.members):
                out_v.append(vals); out_k.append(knowns); out_a.append(apps)
                continue
            subj = team.members[slot]
            pet = p.spec[t_side][slot]
            mem = p.memory[t_side][slot]
            loc = mem.get('local', {})
            alive = subj.hp > 0
            is_active = (team.active == slot)
            schema = _pet_mech_schema(pet.name)
            ms_row = ms_list[slot] if slot < len(ms_list) else {}

            # 0..5 主资源，6..11 次资源（槽位静态固定）
            _encode_res_block(vals, knowns, apps, 0, schema.primary, mem, ms_row, is_own=is_own, alive=alive)
            _encode_res_block(vals, knowns, apps, 6, schema.secondary, mem, ms_row, is_own=is_own, alive=alive)

            # 12: 入场保护余次
            entry_uses = 0
            if is_active and alive and pet.awake:
                for ek in _ENTRY_PROTECT_KEYS:
                    ev = loc.get(ek)
                    if ev and ev > entry_uses:
                        entry_uses = int(ev)
                if not entry_uses and (loc.get('entry_immune', -1) >= turn or mem.get('gangqi_immune', -1) >= turn):
                    entry_uses = 1
            if schema.has_entry_protect or entry_uses:
                vals[12] = 1.0 if entry_uses >= 4 else entry_uses * 0.25
                knowns[12] = True
                apps[12] = True

            if alive:
                # 13: 连续站场计数（来自 tracker 公开追踪）
                if is_active and turns_on:
                    vals[13] = 1.0 if turns_on >= 10 else turns_on * 0.1
                knowns[13] = True
                apps[13] = True

                # 14: 免控余期
                if is_active:
                    imm_rem = loc.get('immune', -1) - turn + 1
                    if imm_rem > 0:
                        vals[14] = 1.0 if imm_rem >= 6 else imm_rem / 6.0
                knowns[14] = True
                apps[14] = True

                # 15: 免负余期
                if is_active:
                    neg_rem = loc.get('negative', -1) - turn + 1
                    if neg_rem <= 0 and subj.immune_down:
                        neg_rem = 1
                    if neg_rem > 0:
                        vals[15] = 1.0 if neg_rem >= 6 else neg_rem / 6.0
                knowns[15] = True
                apps[15] = True

                # 16: 锁强余期
                if is_active and subj.locked:
                    vals[16] = 1.0 / 6.0
                knowns[16] = True
                apps[16] = True

                # 17: 自动续段余次 / 18: 可发动末段 / 21: 额外 PP
                if is_active:
                    follow = loc.get('follow')
                    f_len = len(follow) if follow else 0
                    if f_len:
                        vals[17] = 1.0 if f_len >= 4 else f_len * 0.25
                        vals[18] = 1.0 if f_len == 1 else 0.0
                        knowns[18] = True
                        apps[18] = True
                    knowns[17] = True
                    apps[17] = True
                    if loc.get('extra_pp', -1) >= turn:
                        vals[21] = 1.0
                    knowns[21] = True
                    apps[21] = True

                    # 20: 下一击增益就绪（敌方无公开事件标志时标 applicable=True, known=False, val=0.0）
                    if schema.has_next_hit_hook:
                        apps[20] = True
                        if is_own:
                            knowns[20] = True
                            if any(loc.get(k) for k in _NEXT_HIT_BUFF_KEYS):
                                vals[20] = 1.0

                # 22: 当前有效技能格数（PP > 0）
                pps = p.pp[t_side][slot]
                n_skills = len(pet.skills)
                if n_skills > 4:
                    n_skills = 4
                usable = 0
                for k in range(n_skills):
                    if pps[k] > 0:
                        usable += 1
                vals[22] = usable * 0.25
                knowns[22] = True
                apps[22] = True

            # 19: 主资源换下是否清空（静态属性）
            if schema.primary is not None:
                vals[19] = 1.0 if schema.primary.clear_on_exit else 0.0
                knowns[19] = True
                apps[19] = True

            # 23: 一次性资源已耗
            if alive:
                os_spec = schema.primary if (schema.primary is not None and schema.primary.one_shot) else (
                    schema.secondary if (schema.secondary is not None and schema.secondary.one_shot) else None
                )
                if os_spec is not None:
                    apps[23] = True
                    if is_own or os_spec.public_on_opp:
                        knowns[23] = True
                        cur_v = mem.get(os_spec.mem_key, os_spec.cap)
                        vals[23] = 1.0 if (not cur_v or cur_v <= 0) else 0.0

            out_v.append(vals)
            out_k.append(knowns)
            out_a.append(apps)

    return out_v, out_k, out_a


def encode_target_relations(
    view: PublicMechanismView,
) -> tuple[list[list[list[float]]], list[list[list[bool]]], list[list[list[bool]]]]:
    """编码 2×6×8 双向目标关系张量：
    dir 0 = 己方前排 → 敌方 6 槽；dir 1 = 敌方前排 → 己方 6 槽。
    """
    p = view.proxy
    side = view.side
    opp = 1 - side
    tracker = view.tracker

    out_v: list[list[list[float]]] = []
    out_k: list[list[list[bool]]] = []
    out_a: list[list[list[bool]]] = []

    for d_idx, (att_side, def_side) in enumerate(((side, opp), (opp, side))):
        att_team = p.battle.teams[att_side]
        def_team = p.battle.teams[def_side]
        att_slot = att_team.active
        att_pet = p.spec[att_side][att_slot]
        att_mem = p.memory[att_side][att_slot]
        att_schema = _pet_mech_schema(att_pet.name)
        ledgers = view.own_ledgers if d_idx == 0 else view.opp_ledgers
        same_t = tracker.same_target_turns[att_side] if (tracker is not None and hasattr(tracker, 'same_target_turns')) else 0
        pair_tot = tracker.pair_matchup_total[att_side] if (tracker is not None and hasattr(tracker, 'pair_matchup_total')) else {}

        dir_v: list[list[float]] = []
        dir_k: list[list[bool]] = []
        dir_a: list[list[bool]] = []
        for t_slot in range(6):
            vals = [0.0] * TARGET_REL_DIM
            knowns = [False] * TARGET_REL_DIM
            apps = [False] * TARGET_REL_DIM
            if t_slot >= len(def_team.members):
                dir_v.append(vals); dir_k.append(knowns); dir_a.append(apps)
                continue
            def_alive = def_team.members[t_slot].hp > 0
            is_facing = (t_slot == def_team.active) and def_alive and (att_team.front.hp > 0)
            led = ledgers[t_slot] if t_slot < len(ledgers) else None

            # 0: 同目标连续对位计数
            if def_alive:
                if is_facing and same_t:
                    vals[0] = 1.0 if same_t >= 6 else same_t / 6.0
                knowns[0] = True
                apps[0] = True

                # 标记细节
                mark_type = att_schema.target_mark_type
                if mark_type != 'none':
                    t_key = str(t_slot)
                    cap = att_schema.target_mark_cap
                    thr = att_schema.target_mark_threshold
                    if mark_type == 'gangqi_target':
                        layers = float(led.injected if led is not None else att_mem.get('gangqi_targets', {}).get(t_key, 0))
                        consumed = 0.0
                        dist = thr - layers if layers < thr else 0.0
                    elif mark_type == 'bud_target':
                        bud = att_mem.get('foe_buds', {}).get(t_key, _EMPTY_DICT)
                        layers = float(bud.get('nourished', 0) or 0)
                        plk = bud.get('plucked')
                        consumed = 1.0 if plk else 0.0
                        dist = 0.0 if plk else (thr - layers if layers < thr else 0.0)
                    elif mark_type == 'charm':
                        charmed = t_slot in (att_mem.get('charmed_targets') or ())
                        layers = 1.0 if charmed else 0.0
                        consumed = 0.0
                        dist = 0.0 if charmed else (3.0 - (same_t if is_facing else 0))
                        if dist < 0.0:
                            dist = 0.0
                    else:
                        layers = float(att_mem.get('local', _EMPTY_DICT).get('hunt_mark', 0) or 0) if is_facing else 0.0
                        consumed = 0.0
                        dist = thr - layers if layers < thr else 0.0
                    denom = 3.0 if cap < 3.0 else cap
                    v1 = dist / denom
                    vals[1] = v1 if v1 < 1.0 else 1.0
                    vals[2] = att_schema.target_mark_id / 20.0
                    v3 = layers / cap
                    vals[3] = v3 if v3 < 1.0 else 1.0
                    vals[4] = 1.0 if layers >= thr else 0.0
                    vals[5] = consumed
                    vals[6] = 1.0 if att_schema.target_keep_on_exit else 0.0
                    knowns[1:7] = (True, True, True, True, True, True)
                    apps[1:7] = (True, True, True, True, True, True)

                # 7: 历史累计对位/攻击次数（优先复用 ledger().half，否则用公开 pair_matchup_total）
                hist_cnt = led.half if (led is not None and led.half > 0) else pair_tot.get((att_slot, t_slot), 0)
                if hist_cnt:
                    vals[7] = 1.0 if hist_cnt >= 8 else hist_cnt * 0.125
                knowns[7] = True
                apps[7] = True

            dir_v.append(vals)
            dir_k.append(knowns)
            dir_a.append(apps)
        out_v.append(dir_v)
        out_k.append(dir_k)
        out_a.append(dir_a)

    return out_v, out_k, out_a


def encode_action_conditions(
    view: PublicMechanismView,
) -> tuple[list[list[float]], list[list[bool]], list[list[bool]]]:
    """编码己方 4 技能槽 × 16 维当前公开条件特征与 (known, applicable) 掩码。"""
    p = view.proxy
    side = view.side
    turn = p.turn
    team = p.battle.teams[side]
    act_slot = team.active
    pet = p.spec[side][act_slot]
    mem = p.memory[side][act_slot]
    loc = mem.get('local', {})
    pps = p.pp[side][act_slot]
    schema = _pet_mech_schema(pet.name)
    ms_row = view.own_milestones[act_slot] if act_slot < len(view.own_milestones) else {}

    extra_pp_on = loc.get('extra_pp', -1) >= turn
    nh_ready = any(bool(loc.get(k)) for k in _NEXT_HIT_BUFF_KEYS)
    follow = loc.get('follow', ())
    has_follow = bool(follow)
    has_empty_slot = any(k < len(pps) and pps[k] <= 0 for k in range(min(4, len(pet.skills))))

    # 当前主资源比例（用于判断溢出）
    prim_ratio = 0.0
    prim_has = schema.primary is not None
    if prim_has:
        prim_cur = float(ms_row.get(schema.primary.mem_key, mem.get(schema.primary.mem_key, 0)) or 0.0)
        prim_ratio = min(1.0, prim_cur / max(1.0, schema.primary.cap))

    out_v: list[list[float]] = []
    out_k: list[list[bool]] = []
    out_a: list[list[bool]] = []

    for sk_idx in range(4):
        vals = [0.0] * ACTION_COND_DIM
        knowns = [False] * ACTION_COND_DIM
        apps = [False] * ACTION_COND_DIM
        if sk_idx >= len(pet.skills):
            out_v.append(vals); out_k.append(knowns); out_a.append(apps)
            continue
        sk = pet.skills[sk_idx]
        cur_pp = pps[sk_idx] if sk_idx < len(pps) else 0
        cond = _skill_cond_schema(int(sk.sid), str(sk.name), int(getattr(sk, 'power', 0) or 0), str(getattr(sk, 'category', '') or ''))

        # 0..3: 资源生成 / 消费 / 转换 / 溢出
        if prim_has:
            if cond.res_gen:
                vals[0] = 1.0
                if prim_ratio >= 1.0:
                    vals[3] = 1.0
            if cond.res_spend and prim_ratio > 0.0:
                vals[1] = 1.0
            if cond.res_convert:
                vals[2] = 1.0
            knowns[0:4] = (True, True, True, True)
            apps[0:4] = (True, True, True, True)

        # 4..7: 场地建立 / 同类替换 / 跨类受阻 / 保空
        if cond.summons_weather or cond.summons_env:
            if not view.common_field:
                vals[4] = 1.0
                if cond.prefers_empty_field:
                    vals[7] = 1.0
            if (cond.summons_weather and view.weather_active) or (cond.summons_env and view.env_active):
                vals[5] = 1.0
            if (cond.summons_weather and view.env_active) or (cond.summons_env and view.weather_active):
                vals[6] = 1.0
            knowns[4:8] = (True, True, True, True)
            apps[4:8] = (True, True, True, True)
        elif cond.prefers_empty_field:
            if not view.common_field:
                vals[7] = 1.0
            knowns[7] = True
            apps[7] = True

        # 8..11: 主动续段 / 先行动依赖 / 目标留场依赖 / 消费下一击增益
        if cond.auto_follow or has_follow:
            vals[8] = 1.0
            knowns[8] = True
            apps[8] = True
        # 依赖对手未公开出招先手或换宠的选择：必须标 known=False, val=0.0
        if cond.first_dep:
            apps[9] = True
        if cond.target_stay_dep:
            apps[10] = True
        if schema.has_next_hit_hook or cond.uses_next_hit:
            if nh_ready and sk.power > 0:
                vals[11] = 1.0
            knowns[11] = True
            apps[11] = True

        # 12..15: 用后 PP 见底 / 额外扣费 / 回复关键槽 / 压制敌方 PP
        extra_flag = extra_pp_on or cond.extra_pp_self
        cost_pp = 2 if extra_flag else 1
        if cur_pp > 0 and cur_pp - cost_pp <= 0:
            vals[12] = 1.0
        if extra_flag:
            vals[13] = 1.0
        knowns[12] = True; apps[12] = True
        knowns[13] = True; apps[13] = True
        if cond.restore_pp:
            if has_empty_slot:
                vals[14] = 1.0
            knowns[14] = True; apps[14] = True
        if cond.del_pp:
            vals[15] = 1.0
            knowns[15] = True; apps[15] = True

        out_v.append(vals)
        out_k.append(knowns)
        out_a.append(apps)

    return out_v, out_k, out_a


def extract_b99_mechanisms(game, side: int, tracker=None) -> dict[str, Any]:
    """一次构建公开机制视图并导出全部 9 个 b99 字段。"""
    view = build_public_mechanism_view(game, side, tracker)
    u_v, u_k, u_a = encode_unit_mechanisms(view)
    r_v, r_k, r_a = encode_target_relations(view)
    a_v, a_k, a_a = encode_action_conditions(view)
    return {
        'unit_mechanisms': u_v,
        'unit_mechanisms_known': u_k,
        'unit_mechanisms_applicable': u_a,
        'target_relations': r_v,
        'target_relations_known': r_k,
        'target_relations_applicable': r_a,
        'action_conditions': a_v,
        'action_conditions_known': a_k,
        'action_conditions_applicable': a_a,
    }


def audit_178_pet_coverage() -> dict[str, Any]:
    """对全部已注册宠物执行 4 类规则覆盖分类统计。"""
    buckets: dict[str, list[str]] = {
        'supported': [],
        'public_event_derived': [],
        'not_applicable': [],
        'missing_def': [],
    }
    unmapped_samples: dict[str, list[str]] = {}
    for nm in sorted(pets.REGISTRY.keys()):
        sc = _pet_mech_schema(nm)
        buckets[sc.coverage_class].append(nm)
        if sc.coverage_class == 'missing_def' and sc.unmapped_keys:
            unmapped_samples[nm] = list(sc.unmapped_keys)
    total = sum(len(v) for v in buckets.values())
    return {
        'total': total,
        'counts': {k: len(v) for k, v in buckets.items()},
        'buckets': buckets,
        'unmapped_samples': unmapped_samples,
        'vocab_size': RESOURCE_VOCAB_SIZE,
        'vocab_hash': MECHANISM_VOCAB_HASH,
        'schema_hash': B99_SCHEMA_HASH,
    }
