"""独立技能注册表与 O(1) 技能元数据索引。"""
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class SkillSpec:
    sid: int
    handler: Callable
    name: str = ''
    self_target: bool = False
    independent: tuple = ()
    repeats: int = 0
    hits: int = 1
    protected: bool = False
    own_restore_exception: bool = False
    tip: str = ''
    after_handler: Callable | None = None
    check_certain: Callable | None = None
    target: str = ''
    inducible: bool = True
    automatic: bool = False
    combo: int = 0
    base_accuracy: int = 100
    miss_handler: Callable | None = None
    force_miss_check: Callable | None = None
    pierce: bool = False


SKILL_REGISTRY: dict[int, SkillSpec] = {}
_SKILL_SELF_TARGETS: set[int] = set()
_SKILL_PROTECTED: set[int] = set()
_SKILL_OWN_RESTORE: set[int] = set()


def _rebuild_skill_indexes():
    _SKILL_SELF_TARGETS.clear()
    _SKILL_PROTECTED.clear()
    _SKILL_OWN_RESTORE.clear()
    for sid, spec in SKILL_REGISTRY.items():
        if spec.self_target:
            _SKILL_SELF_TARGETS.add(sid)
        if spec.protected:
            _SKILL_PROTECTED.add(sid)
        if spec.own_restore_exception:
            _SKILL_OWN_RESTORE.add(sid)


def register_skill(
    sid: int,
    *,
    name: str = '',
    self_target: bool = False,
    independent: tuple = (),
    repeats: int = 0,
    hits: int = 1,
    protected: bool = False,
    own_restore_exception: bool = False,
    tip: str = '',
    after_handler: Callable | None = None,
    check_certain: Callable | None = None,
    target: str = '',
    inducible: bool = True,
    automatic: bool = False,
    combo: int = 0,
    base_accuracy: int = 100,
    miss_handler: Callable | None = None,
    force_miss_check: Callable | None = None,
    pierce: bool = False,
):
    def decorator(fn: Callable):
        SKILL_REGISTRY[sid] = SkillSpec(
            sid=sid,
            handler=fn,
            name=name,
            self_target=self_target,
            independent=tuple(independent),
            repeats=repeats,
            hits=hits,
            protected=protected,
            own_restore_exception=own_restore_exception,
            tip=tip,
            after_handler=after_handler,
            check_certain=check_certain,
            target=target,
            inducible=inducible,
            automatic=automatic,
            combo=combo,
            base_accuracy=base_accuracy,
            miss_handler=miss_handler,
            force_miss_check=force_miss_check,
            pierce=pierce,
        )
        _rebuild_skill_indexes()
        return fn

    return decorator


def unregister_skill(sid: int):
    if SKILL_REGISTRY.pop(sid, None) is not None:
        _rebuild_skill_indexes()


def get_skill(sid: int):
    return SKILL_REGISTRY.get(sid)


def run_registered_skill(cast, sid: int) -> bool:
    spec = SKILL_REGISTRY.get(sid)
    if spec is None:
        return False
    spec.handler(cast)
    return True


def run_registered_skill_after(cast, sid: int) -> bool:
    spec = SKILL_REGISTRY.get(sid)
    if spec is None or spec.after_handler is None:
        return False
    spec.after_handler(cast)
    return True


def check_registered_skill_certain(cast, sid: int, certain: bool) -> bool:
    spec = SKILL_REGISTRY.get(sid)
    if spec is None or spec.check_certain is None:
        return certain
    return spec.check_certain(cast, certain)


def run_registered_skill_miss(cast, sid: int) -> bool:
    spec = SKILL_REGISTRY.get(sid)
    if spec is None or spec.miss_handler is None:
        return False
    spec.miss_handler(cast)
    return True


def check_registered_skill_force_miss(cast, sid: int) -> bool:
    spec = SKILL_REGISTRY.get(sid)
    if spec is None or spec.force_miss_check is None:
        return False
    return bool(spec.force_miss_check(cast))


def all_registered_skill_tips() -> dict[str, str]:
    return {spec.name: spec.tip for spec in SKILL_REGISTRY.values() if spec.name and spec.tip}
