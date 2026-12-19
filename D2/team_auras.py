"""按方、方向、来源队格和技能维护占用，倍率仍由各宠物插件计算。"""

def update(game, side, slot, channel, label, *, expired=False):
    sources = game.aura_sources[side][channel]
    key = (slot, label)
    if expired and key not in sources:
        return
    if key in sources:
        sources.remove(key)
    if not expired:
        sources.append(key)
    game.team_auras[side][channel] = sources[-1][1] if sources else None


def grant(c, channel, label):
    update(c.g, c.i, c.a.active, channel, label)
