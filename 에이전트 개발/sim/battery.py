"""시연용 배터리 모델 (SPEC 6.3).

실제 Go1 배터리 사양이 아니라 시연용 가정값이다. 화면에도 그렇게 표시한다.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BatteryParams:
    """배터리 설정.

    Attributes:
        capacity_wh: 용량 (Wh, 가정값).
        base_w: 기본 소비 전력 (W). 컴퓨터, 센서 등.
        speedup: 시연 배속. 소모와 충전에 함께 곱한다.
        charge_pct_per_s: 충전 속도 (%/초, 시연 시각 기준. 배속을 곱하지 않는다).
        warn_pct: 경고 기준 (%).
        auto_return_pct: 자동 귀환 기준 (%).
        power_ema_s: 남은 시간 추정에 쓰는 평균 전력의 시간 상수 (초).
    """

    capacity_wh: float = 100.0
    base_w: float = 60.0
    speedup: float = 5.0
    charge_pct_per_s: float = 1.0
    warn_pct: float = 20.0
    auto_return_pct: float = 10.0
    power_ema_s: float = 10.0


class Battery:
    """배터리 잔량을 시간에 따라 갱신한다."""

    def __init__(self, params: BatteryParams | None = None, percent: float = 100.0) -> None:
        """배터리를 만든다.

        Args:
            params: 설정. None이면 기본값.
            percent: 처음 잔량 (%).

        Raises:
            ValueError: 잔량이 0~100 밖일 때.
        """
        if not 0.0 <= percent <= 100.0:
            raise ValueError(f"잔량은 0~100이어야 한다: {percent}")
        self.p = params or BatteryParams()
        self.percent = float(percent)
        self.power_w = self.p.base_w
        self._avg_power_w = self.p.base_w

    @property
    def low(self) -> bool:
        """경고 기준 미만이면 True."""
        return self.percent < self.p.warn_pct

    @property
    def needs_return(self) -> bool:
        """자동 귀환 기준 미만이면 True."""
        return self.percent < self.p.auto_return_pct

    @property
    def empty(self) -> bool:
        """잔량이 0이면 True."""
        return self.percent <= 0.0

    def update(self, mech_power_w: float, dt: float, charging: bool = False) -> float:
        """``dt`` 초 동안 잔량을 갱신한다.

        Args:
            mech_power_w: 관절 기계 출력 Σ|τ·q̇| (W).
            dt: 경과 시간 (초).
            charging: 충전소에서 충전 중이면 True. 충전 중에는 소모하지 않는다.

        Returns:
            갱신된 잔량 (%).

        Raises:
            ValueError: 출력이나 시간이 음수일 때.
        """
        if mech_power_w < 0 or dt < 0:
            raise ValueError("출력과 시간은 음수일 수 없다")
        p = self.p
        if charging:
            self.power_w = 0.0
            self.percent = min(100.0, self.percent + p.charge_pct_per_s * dt)
            return self.percent
        self.power_w = p.base_w + mech_power_w
        alpha = min(1.0, dt / p.power_ema_s)
        self._avg_power_w += alpha * (self.power_w - self._avg_power_w)
        used_wh = self.power_w * dt * p.speedup / 3600.0
        self.percent = max(0.0, self.percent - 100.0 * used_wh / p.capacity_wh)
        return self.percent

    def time_left_s(self) -> float:
        """최근 평균 전력으로 계속 쓸 때 남은 시간 (시연 시각, 초)."""
        pct_per_s = 100.0 * self._avg_power_w * self.p.speedup / 3600.0 / self.p.capacity_wh
        return self.percent / pct_per_s if pct_per_s > 0 else float("inf")
