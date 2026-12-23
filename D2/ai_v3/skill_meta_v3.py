"""离线技能结构化语义特征表（从 roco/all.json + ladder.sqlite 提取并缓存，训练零开销）。"""
from contextlib import closing
from functools import lru_cache
import json
from pathlib import Path
import sqlite3
import sys

D2_DIR = Path(__file__).resolve().parent.parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

import ladder
import pets

ALL_JSON_PATH = D2_DIR.parent / 'mini_collect' / 'results' / 'roco' / 'all.json'
CACHE_PATH = Path(__file__).with_name('skill_meta_cache.json')

# 18 维高置信度技能语义特征顺序:
# [0..4]:  is_phys, is_mag, is_status, base_power_norm, base_prio_norm
# [5..7]:  has_fixed_dmg, is_multihit, has_lifesteal
# [8..10]: has_immune_status, has_immune_neg, has_shield_or_cap
# [11..15]: has_boost, has_clear_boost, has_del_pp, has_inflict_status, has_anti_heal
# [16..17]: has_heal, has_restore_pp_or_field
SKILL_SEMANTIC_DIM = 18

_KW_FIXED = ('固伤', '固定伤害', '固定值伤害', '真实伤害', '损失精力')
_KW_MULTI = ('连续', '多段', '连击', '段威力', '2次威力', '3次威力', '两次威力', '三次威力', '多次威力')
_KW_LIFESTEAL = ('吸血', '汲取', '吸取精力', '伤害转化为精力', '恢复造成伤害')
_KW_IMM_STATUS = ('免疫异常', '免控', '免疫所有异常', '防控')
_KW_IMM_NEG = ('免疫负面', '免负', '锁定自身强化', '强化不会降低', '锁强')
_KW_SHIELD = ('护盾', '限伤', '减伤', '伤害上限', '最多受到', '减少受到的', '免疫伤害', '抵挡伤害')
_KW_BOOST = ('物攻+', '攻击+', '魔攻+', '防御+', '物防+', '魔防+', '速度+', '提升自身', '强化自身', '自身强化')
_KW_CLEAR = ('清除对手强化', '清除敌方强化', '清除强化', '重置强化', '重置对手', '净化对手正面', '消除正面强化', '清除对手正面', '倒置强化', '偷取强化')
_KW_DEL_PP = ('删pp', '删除pp', '删除对手', '扣除pp', '减少pp', '全技能pp-', 'pp-', '双损')
_KW_STATUS = ('睡眠', '恐惧', '冰冻', '混乱', '麻醉', '迷惑', '束缚', '烧伤', '中毒', '剧毒', '寄生', '诅咒')
_KW_ANTI_HEAL = ('禁疗', '无法回复精力', '禁止回复', '减疗', '降低精力回复', '治疗反转')
_KW_HEAL = ('回复精力', '回复自身', '回血', '恢复精力', '治愈', '再生', '甘露', '全队回复', '自身精力回复')
_KW_PP_OR_FIELD = ('回复pp', '恢复pp', '其他技能', '全技能pp+', '天气', '环境', '场地', '血月', '沃土', '阴雨', '迷雾', '极光', '龙阵', '乐园', '暴晒', '瘴气')


def _safe_int(val, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _has_any(text: str, kws: tuple[str, ...]) -> float:
    return 1.0 if any(kw in text for kw in kws) else 0.0


def _extract_flags_from_text(text: str) -> list[float]:
    t = text.lower().replace(' ', '')
    return [
        _has_any(t, _KW_FIXED),
        _has_any(t, _KW_MULTI),
        _has_any(t, _KW_LIFESTEAL),
        _has_any(t, _KW_IMM_STATUS),
        _has_any(t, _KW_IMM_NEG),
        _has_any(t, _KW_SHIELD),
        _has_any(t, _KW_BOOST),
        _has_any(t, _KW_CLEAR),
        _has_any(t, _KW_DEL_PP),
        _has_any(t, _KW_STATUS),
        _has_any(t, _KW_ANTI_HEAL),
        _has_any(t, _KW_HEAL),
        _has_any(t, _KW_PP_OR_FIELD),
    ]


def build_skill_meta_cache(
    all_json_path: Path = ALL_JSON_PATH,
    cache_path: Path = CACHE_PATH,
    *, version='legacy',
) -> dict[str, list[float]]:
    """离线构建技能 ID -> 18 维语义向量并缓存至 JSON。"""
    text_by_name: dict[str, str] = {}
    if all_json_path.exists():
        raw_list = json.loads(all_json_path.read_text(encoding='utf-8'))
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
                    if nm not in text_by_name or len(body) > len(text_by_name[nm]):
                        text_by_name[nm] = body

    # 补充插件内置 skill_tips（覆盖极少数 all.json 缺失条目）
    for plugin in pets.REGISTRY.values():
        tips = getattr(plugin, 'skill_tips', None) or {}
        for nm, tip in tips.items():
            if tip and nm not in text_by_name:
                text_by_name[nm] = str(tip)

    if version not in ('legacy', 'b95'):
        raise ValueError(version)
    if version != 'legacy' and cache_path.resolve() == CACHE_PATH.resolve():
        raise ValueError('新语义需要独立缓存文件')
    result: dict[str, list[float]] = {}
    uri = ladder.DB.resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as con:
        con.row_factory = sqlite3.Row
        rows = con.execute(
            'SELECT skill_id, skill, damage_type, power, priority FROM skills WHERE skill_id IS NOT NULL'
        ).fetchall()
        for r in rows:
            sid = int(r['skill_id'])
            key = str(sid)
            if key in result:
                continue
            sname = str(r['skill'] or '').strip()
            cat = str(r['damage_type'] or '')
            power = int(r['power'] or 0)
            prio = int(r['priority'] if r['priority'] is not None else 8)
            is_phys = 1.0 if ('物' in cat) else 0.0
            is_mag = 1.0 if ('魔' in cat) else 0.0
            is_status = 1.0 if ('变' in cat or power <= 0) else 0.0
            p_norm = min(2.0, max(0, power) / 150.0)
            pr_norm = max(-1.0, min(1.0, max(-7, min(15, prio)) / 15.0))
            flags = _extract_flags_from_text(text_by_name.get(sname, ''))
            result[key] = [is_phys, is_mag, is_status, round(p_norm, 4), round(pr_norm, 4)] + flags

    # 补充 extra_skill_meta 与 replay_p13_metadata 中的自定义/内部技能 ID
    _, p13_moves = ladder._replay_catalog()
    for plugin in pets.REGISTRY.values():
        for sid, meta in (getattr(plugin, 'extra_skill_meta', None) or {}).items():
            key = str(int(sid))
            if key in result or not isinstance(meta, dict):
                continue
            sname = str(meta.get('skill') or '').strip()
            cat = str(meta.get('category') or '')
            power = int(meta.get('power') or 0)
            prio = int(meta.get('priority') if meta.get('priority') is not None else 8)
            is_phys = 1.0 if cat == '物理' else 0.0
            is_mag = 1.0 if cat == '魔法' else 0.0
            is_status = 1.0 if (cat == '变化' or power <= 0) else 0.0
            p_norm = min(2.0, max(0, power) / 150.0)
            pr_norm = max(-1.0, min(1.0, max(-7, min(15, prio)) / 15.0))
            flags = _extract_flags_from_text(text_by_name.get(sname, ''))
            result[key] = [is_phys, is_mag, is_status, round(p_norm, 4), round(pr_norm, 4)] + flags

    for key, mv in (p13_moves or {}).items():
        if key in result or not isinstance(mv, dict):
            continue
        sname = str(mv.get('name') or '').strip()
        cat = str(mv.get('category') or '')
        power = _safe_int(mv.get('power'), 0)
        prio = _safe_int(mv.get('priority'), 8)
        is_phys = 1.0 if cat == '物理' else 0.0
        is_mag = 1.0 if cat == '魔法' else 0.0
        is_status = 1.0 if (cat == '变化' or power <= 0) else 0.0
        p_norm = min(2.0, max(0, power) / 150.0)
        pr_norm = max(-1.0, min(1.0, max(-7, min(15, prio)) / 15.0))
        flags = _extract_flags_from_text(text_by_name.get(sname, ''))
        result[key] = [is_phys, is_mag, is_status, round(p_norm, 4), round(pr_norm, 4)] + flags

    if version == 'b95':
        categories = _category_by_id()
        result = {k: list(_typed_vector(tuple(vec), categories.get(int(k), '')))
                  for k, vec in result.items()}
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    return result


_SKILL_SEM_CACHE: dict[int, list[float]] | None = None


def _ensure_loaded() -> dict[int, list[float]]:
    global _SKILL_SEM_CACHE
    if _SKILL_SEM_CACHE is not None:
        return _SKILL_SEM_CACHE
    if CACHE_PATH.exists():
        raw = json.loads(CACHE_PATH.read_text(encoding='utf-8'))
    else:
        raw = build_skill_meta_cache()
    _SKILL_SEM_CACHE = {int(k): [float(x) for x in v] for k, v in raw.items() if len(v) == SKILL_SEMANTIC_DIM}
    return _SKILL_SEM_CACHE


# v95 derives a separate immutable view. Never regenerate the shipped legacy cache in place.
@lru_cache(maxsize=4096)
def _typed_vector(original: tuple, category: str) -> tuple:
    codes = {'物理': 0, '魔法': 1, '变化': 2, '1': 0, '2': 1, '3': 2}
    idx = codes.get(category)
    if idx is None:
        return original
    return tuple(float(i == idx) for i in range(3)) + original[3:]


@lru_cache(maxsize=1)
def _category_by_id():
    # Match ladder's DB -> plugin -> replay fallback. Actors use the compiled skill.
    with closing(sqlite3.connect(ladder.DB.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        categories = {int(i): str(c) for i, c in db.execute(
            'SELECT skill_id, damage_type FROM skills WHERE skill_id IS NOT NULL')}
    for plugin in pets.REGISTRY.values():
        for sid, meta in (getattr(plugin, 'extra_skill_meta', None) or {}).items():
            if isinstance(meta, dict) and (meta.get('damage_type') or meta.get('category')):
                categories.setdefault(int(sid), str(meta.get('damage_type') or meta['category']))
    for key, mv in (ladder._replay_catalog()[1] or {}).items():
        if isinstance(mv, dict) and (mv.get('damageType') or mv.get('category')):
            categories.setdefault(int(key), str(mv.get('damageType') or mv['category']))
    return categories


def get_skill_semantic(sid: int, skill_obj=None, *, version='legacy') -> list[float]:
    """O(1) 返回指定技能的 18 维语义向量。"""
    if version not in ('legacy', 'b95'):
        raise ValueError(version)
    cache = _ensure_loaded()
    vec = cache.get(int(sid))
    if vec is not None:
        if version == 'b95':
            category = getattr(skill_obj, 'category', None) or _category_by_id().get(int(sid), '')
            return list(_typed_vector(tuple(vec), str(category)))
        return list(vec)
    if skill_obj is not None:
        cat = getattr(skill_obj, 'category', '') or ''
        power = int(getattr(skill_obj, 'power', 0) or 0)
        prio = int(getattr(skill_obj, 'priority', 8))
        return [
            1.0 if cat == '物理' else 0.0,
            1.0 if cat == '魔法' else 0.0,
            1.0 if (cat == '变化' or power <= 0) else 0.0,
            min(2.0, max(0, power) / 150.0),
            max(-1.0, min(1.0, max(-7, min(15, prio)) / 15.0)),
        ] + [0.0] * (SKILL_SEMANTIC_DIM - 5)
    return [0.0] * SKILL_SEMANTIC_DIM


def is_guard_skill(sid: int) -> bool:
    v = _ensure_loaded().get(int(sid))
    return bool(v and (v[8] > 0.5 or v[9] > 0.5 or v[10] > 0.5))


def is_clear_boost_skill(sid: int) -> bool:
    v = _ensure_loaded().get(int(sid))
    return bool(v and v[12] > 0.5)


def is_offense_skill(sid: int, skill_obj=None) -> bool:
    v = _ensure_loaded().get(int(sid))
    if v is not None:
        return v[3] > 0.0 or v[5] > 0.5
    return bool(skill_obj is not None and int(getattr(skill_obj, 'power', 0) or 0) > 0)


if __name__ == '__main__':
    data = build_skill_meta_cache()
    print(f'Cached {len(data)} skills to {CACHE_PATH} ({CACHE_PATH.stat().st_size:,} bytes)')
