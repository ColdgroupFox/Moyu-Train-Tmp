"""O(1) 轻量对手隐藏面板区间反推器（绝不读取敌方真实五维）。"""
from dataclasses import dataclass
import math

import arena
from mechanics import stat_steps

# 5 维隐藏能力顺序: [atk, def, matk, mdef, spd]
HIDDEN_STAT_NAMES = ('atk', 'def', 'matk', 'mdef', 'spd')
PANEL_INFER_PER_STAT_DIM = 5  # [lo/800, mid/800, hi/800, confidence, min(obs_count,5)/5]
PANEL_INFER_PER_SLOT_DIM = len(HIDDEN_STAT_NAMES) * PANEL_INFER_PER_STAT_DIM  # 25


@dataclass
class _StatInterval:
    init_lo: float
    init_hi: float
    lo: float
    hi: float
    obs_count: int = 0

    def confidence(self) -> float:
        init_w = max(1.0, self.init_hi - self.init_lo)
        cur_w = max(0.0, self.hi - self.lo)
        return max(0.0, min(1.0, 1.0 - cur_w / init_w))

    def to_features(self) -> list[float]:
        mid = 0.5 * (self.lo + self.hi)
        return [
            self.lo / 800.0,
            mid / 800.0,
            self.hi / 800.0,
            self.confidence(),
            min(5, self.obs_count) / 5.0,
        ]


def _legal_stat_bounds(base_val: int, guardian_val: int, gear_max: int = 90) -> tuple[float, float]:
    """用合法 100 级范围（IV 0..31, EV 0..255, 性格 90..110, 亲密加值 0..30）计算保守先验区间。"""
    lo_bag = stat_steps(base_val, 0, 0, 100, hp=False, bond=0, nature=90)['bag']
    hi_bag = stat_steps(base_val, 31, 255, 100, hp=False, bond=30, nature=110)['bag']
    g_val = max(0, min(50, int(guardian_val or 0)))
    return float(max(1, lo_bag + g_val)), float(hi_bag + g_val + gear_max)


def stage_multiplier(stage: int) -> float:
    s = max(-6, min(6, int(stage)))
    if s >= 0:
        return (2.0 + s) / 2.0
    return 2.0 / (2.0 - s)


class PanelInferV3:
    """为敌方 6 个槽位维护 O(1) 可更新的五维隐藏能力区间 [lo, hi]。

    安全契约：
    - reset() 仅读取宠物名（查种族值）与公开守护兽（不读取真实五维或装备隐藏值）；
    - update_from_damage() / update_from_speed_order() 仅在可靠条件下收缩区间，
      若观测区间与当前先验无交集则安全跳过（绝不崩溃或把未知置 0）。
    """

    def __init__(self, team_size: int = 6):
        self.team_size = team_size
        self.slots: list[list[_StatInterval] | None] = [None] * team_size

    def reset(self, opp_public_specs: list[tuple[str, tuple[int, ...] | list[int]] | None]) -> None:
        """opp_public_specs: 每槽位 (pet_name, public_guardian_tuple) 或 None。"""
        self.slots = [None] * self.team_size
        for idx in range(min(self.team_size, len(opp_public_specs))):
            spec = opp_public_specs[idx]
            if spec is None:
                continue
            name, guardian = spec
            base_vals = arena.BASE.get(name)
            if not base_vals:
                self.slots[idx] = [
                    _StatInterval(100.0, 700.0, 100.0, 700.0, 0)
                    for _ in range(5)
                ]
                continue
            g = tuple(guardian) if guardian else (0, 0, 0, 0, 0, 0)
            intervals = []
            # base_vals[1..5] 对应 atk, def, matk, mdef, spd；速度无装备/守护兽加值
            for k, stat_idx in enumerate((1, 2, 3, 4, 5)):
                gear_max = 0 if k == 4 else 90
                g_val = 0 if k == 4 else (g[stat_idx] if stat_idx < len(g) else 0)
                lo, hi = _legal_stat_bounds(int(base_vals[stat_idx]), int(g_val), gear_max=gear_max)
                intervals.append(_StatInterval(lo, hi, lo, hi, 0))
            self.slots[idx] = intervals

    def _narrow(self, slot: int, stat_k: int, obs_lo: float, obs_hi: float) -> bool:
        if not (0 <= slot < self.team_size):
            return False
        arr = self.slots[slot]
        if arr is None or not (0 <= stat_k < 5):
            return False
        iv = arr[stat_k]
        new_lo = max(iv.lo, obs_lo)
        new_hi = min(iv.hi, obs_hi)
        if new_lo > new_hi + 1e-6:
            # 与当前区间冲突时安全跳过，不破坏先验
            return False
        iv.lo = new_lo
        iv.hi = max(new_lo, new_hi)
        iv.obs_count += 1
        return True

    def update_from_damage(
        self,
        slot: int,
        *,
        is_opp_defending: bool,
        is_magic: bool,
        damage: int,
        power: int,
        known_stat: float,
        mult: float = 1.0,
        stage_mult: float = 1.0,
        crit: bool = False,
        reliable: bool = True,
    ) -> bool:
        """O(1) 解析反演无护盾/无锁血/无限伤普通单段威力伤害:

        B = floor(42 * P * A / (50 * D) + 2)
        Y = floor(B * M * crit_mul * r / 100),  r in [80, 100]
        """
        if not reliable or damage <= 0 or power <= 0 or known_stat <= 0 or mult <= 0 or stage_mult <= 0:
            return False
        crit_mul = 2.0 if crit else 1.0
        eff_m = mult * crit_mul
        if eff_m <= 0:
            return False

        # Y = floor(B * eff_m * r / 100)  =>  B * eff_m * r / 100 in [Y, Y+1)
        # r=100 对应 B 下界，r=80 对应 B 上界
        b_lo = max(2.0, math.floor(damage / (eff_m * 1.0)))
        b_hi = max(b_lo, math.ceil((damage + 1.0) / (eff_m * 0.80)))

        # B = floor(42 * P * A / (50 * D) + 2)  =>  K = 42 * P / 50
        k = 0.84 * float(power)
        if is_opp_defending:
            # 已知进攻方有效 A = known_stat，反推敌方面板防御 D_panel = D_eff / stage_mult
            stat_k = 3 if is_magic else 1
            denom_lo = max(0.5, (b_hi - 1.0))
            denom_hi = max(0.5, (b_lo - 2.0))
            d_eff_lo = (k * float(known_stat)) / denom_lo
            d_eff_hi = (k * float(known_stat)) / denom_hi if denom_hi > 0.5 else 1600.0
            # 加 ±2 整数取整安全余量
            obs_lo = max(1.0, math.floor(d_eff_lo / stage_mult) - 2.0)
            obs_hi = math.ceil(d_eff_hi / stage_mult) + 2.0
            return self._narrow(slot, stat_k, obs_lo, obs_hi)
        else:
            # 已知己方有效 D = known_stat，反推敌方残缺面板进攻 A_panel = A_eff / stage_mult
            stat_k = 2 if is_magic else 0
            a_eff_lo = max(0.0, (b_lo - 2.0) * float(known_stat) / k)
            a_eff_hi = max(a_eff_lo, (b_hi - 1.0) * float(known_stat) / k)
            obs_lo = max(1.0, math.floor(a_eff_lo / stage_mult) - 2.0)
            obs_hi = math.ceil(a_eff_hi / stage_mult) + 2.0
            return self._narrow(slot, stat_k, obs_lo, obs_hi)

    def update_from_speed_order(
        self,
        slot: int,
        *,
        opp_moved_first: bool,
        own_eff_spd: float,
        opp_spd_stage_mult: float = 1.0,
        reliable: bool = True,
    ) -> bool:
        """同先手档且无强制顺序干扰时，O(1) 收窄敌方速度下界或上界。"""
        if not reliable or own_eff_spd <= 0 or opp_spd_stage_mult <= 0:
            return False
        threshold = float(own_eff_spd) / float(opp_spd_stage_mult)
        if opp_moved_first:
            return self._narrow(slot, 4, math.floor(threshold) - 1.0, 9999.0)
        return self._narrow(slot, 4, 1.0, math.ceil(threshold) + 1.0)

    def get_interval(self, slot: int, stat_name: str) -> tuple[float, float, float, int]:
        """返回 (lo, hi, confidence, obs_count)。"""
        k = HIDDEN_STAT_NAMES.index(stat_name)
        arr = self.slots[slot]
        if arr is None:
            return (0.0, 0.0, 0.0, 0)
        iv = arr[k]
        return (iv.lo, iv.hi, iv.confidence(), iv.obs_count)

    def export_slot_feats(self, slot: int) -> list[float]:
        arr = self.slots[slot]
        if arr is None:
            return [0.0] * PANEL_INFER_PER_SLOT_DIM
        out: list[float] = []
        for iv in arr:
            out.extend(iv.to_features())
        return out

    def export_all(self) -> list[list[float]]:
        return [self.export_slot_feats(i) for i in range(self.team_size)]
