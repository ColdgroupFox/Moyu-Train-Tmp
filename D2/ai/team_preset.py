"""第一阶段固定 16 费镜像阵容预设（4+4+1+3+3+1 = 16 费）。"""
from dataclasses import replace
import random

import ladder

MIRROR_16_SPECS = (
    {
        'name': '塞勒姆',
        'cost': 4,
        'talent_id': 118,  # 咏叹调
        'awake': True,
        'skills': (3814, 3812, 3813, 3810),  # 宣叙凝华, 流云天籁, 萦空咏叹, 瑶阶惊鸿
        'stats': dict(hp=650, attack=225, defense=310, magic=468, resist=398, speed=263),
    },
    {
        'name': '美狄亚',
        'cost': 4,
        'talent_id': None,
        'awake': True,
        'skills': (2649, 2648, 2647, 2646),  # 鸩羽长锋, 远信遗音, 怅语别吟, 黯月凝风
        'stats': dict(hp=676, attack=194, defense=337, magic=301, resist=391, speed=392),
    },
    {
        'name': '雾影灵仙',
        'cost': 1,
        'talent_id': 6,  # 激流
        'awake': True,
        'skills': (3634, 3631, 1743, 3633),  # 腾雾游空, 霞明川静, 水月倒影, 浪涌虹流
        'stats': dict(hp=721, attack=214, defense=350, magic=325, resist=336, speed=327),
    },
    {
        'name': '厄影潘多拉',
        'cost': 3,
        'talent_id': 127,  # 厄影改造
        'awake': True,
        'skills': (3914, 3912, 3913, 3910),  # 魇梦哀歌, 缚影漩涡, 欢愉藏锋, 魔能初现
        'stats': dict(hp=653, attack=121, defense=322, magic=480, resist=347, speed=348),
    },
    {
        'name': '艾莉丝贝斯',
        'cost': 3,
        'talent_id': 107,  # 时光回溯
        'awake': True,
        'skills': (3673, 3674, 3675, 3677),  # 振晷缓时, 千露绘影, 羲轮悬斡, 刻法调熵
        'stats': dict(hp=665, attack=220, defense=330, magic=460, resist=375, speed=320),
    },
    {
        'name': '赤翼牦牛',
        'cost': 1,
        'talent_id': 94,  # 反刍
        'awake': True,
        'skills': (3441, 3439, 3440, 3438),  # 烜角穿魂, 焰影逐日, 焚云炽翼, 纳火斩勘
        'stats': dict(hp=733, attack=430, defense=279, magic=160, resist=243, speed=325),
    },
)

MIRROR_PET_NAMES = tuple(spec['name'] for spec in MIRROR_16_SPECS)


def build_mirror_team(rng=None, jitter_pct: float = 0.0, shuffle_lead: bool = False):
    """构造 16 费镜像 6 宠队伍，支持可选小幅面板抖动与随机首发。"""
    if rng is None and (jitter_pct > 0.0 or shuffle_lead):
        rng = random.Random()
    team = []
    for spec in MIRROR_16_SPECS:
        kw = {'skills': spec['skills']}
        if spec['talent_id'] is not None:
            kw['talent_id'] = spec['talent_id']
        base = ladder.load(spec['name'], **kw)
        stats = dict(spec['stats'])
        if jitter_pct > 0.0:
            for k, v in stats.items():
                scale = 1.0 + rng.uniform(-jitter_pct, jitter_pct)
                stats[k] = max(1, int(round(v * scale)))
        team.append(replace(base, awake=spec['awake'], **stats))
    if shuffle_lead and len(team) > 1:
        lead_idx = rng.randrange(len(team))
        if lead_idx != 0:
            team[0], team[lead_idx] = team[lead_idx], team[0]
    return team
