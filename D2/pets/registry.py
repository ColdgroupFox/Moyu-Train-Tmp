"""宠物插件注册表与 O(1) 聚合查询接口。"""
from pets.skills import (
    _SKILL_OWN_RESTORE,
    _SKILL_PROTECTED,
    _SKILL_SELF_TARGETS,
    all_registered_skill_tips,
)

REGISTRY = {}
DEFAULT_ROSTER = []
_SELF_TARGETS = set()
_PROTECTED = set()
_OWN_RESTORE = set()
_CONFUSION_IMMUNE = set()
_IGNORE_BIND = set()
_AUTOMATIC = set()


def _rebuild_indexes():
    _SELF_TARGETS.clear()
    _PROTECTED.clear()
    _OWN_RESTORE.clear()
    _CONFUSION_IMMUNE.clear()
    _IGNORE_BIND.clear()
    _AUTOMATIC.clear()
    for p in REGISTRY.values():
        _SELF_TARGETS.update(p.self_target_skills)
        _PROTECTED.update(p.protected_skills)
        _OWN_RESTORE.update(p.own_restore_exception_skills)
        _CONFUSION_IMMUNE.update(p.confusion_immune_skills)
        _IGNORE_BIND.update(p.ignore_bind_skills)
        _AUTOMATIC.update(p.automatic_skills)


def register(plugin, *, default=False):
    REGISTRY[plugin.name] = plugin
    if default and plugin.name not in DEFAULT_ROSTER:
        DEFAULT_ROSTER.append(plugin.name)
    _rebuild_indexes()
    return plugin


def unregister(name):
    REGISTRY.pop(name, None)
    if name in DEFAULT_ROSTER:
        DEFAULT_ROSTER.remove(name)
    _rebuild_indexes()


def get_plugin(name):
    return REGISTRY.get(name)


def registered_sets():
    return {name: tuple(p.default_skills) for name, p in REGISTRY.items()}


def is_self_target_skill(sid):
    return sid in _SELF_TARGETS or sid in _SKILL_SELF_TARGETS


def is_protected_skill(sid):
    return sid in _PROTECTED or sid in _SKILL_PROTECTED


def is_own_restore_exception(sid):
    return sid in _OWN_RESTORE or sid in _SKILL_OWN_RESTORE


def is_confusion_immune_skill(sid):
    return sid in _CONFUSION_IMMUNE


def is_ignore_bind_skill(sid):
    return sid in _IGNORE_BIND


def is_automatic_skill(sid):
    return sid in _AUTOMATIC


def get_entry_shield(pet):
    plugin = get_plugin(getattr(pet, 'name', ''))
    return plugin.entry_shield(pet) if plugin else 0


def all_skill_tips():
    tips = all_registered_skill_tips()
    for p in REGISTRY.values():
        tips.update(p.skill_tips)
    return tips


def all_crests():
    return {name: list(p.crest) for name, p in REGISTRY.items() if p.crest}
