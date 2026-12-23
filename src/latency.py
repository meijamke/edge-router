"""时延 EMA 自校准（FO-2）：per（设备 × 切片）的指数滑动平均时延估计。

方案 §8 写「时延：EMA」、§2 写「本地统计自校准：Wilson 下界、置信度阈值、时延」；
本模块补上对应的免训练估计器。它维护**绝对 wall 秒数**在（device_id × slice_id）
粒度上的 EMA，作为自校准**观测**（与 `gain_offset.py:24-38` 的相对时延口径互补），
**不进入 `pick_device` / `route_step` 决策路径**——排序仍 = 能力距离
（`device_router.py:74-75`），未记录时 EMA=0 不影响任何决策（退化安全）。

EMA 语义（α 可配置）：
    - 首样本取初值：``ema = x[0]``；
    - 之后逐样本平滑：``ema = α·x[n] + (1−α)·ema``；
    - 未记录（冷启动）的（设备, 切片）返回 0.0。

约束：实例内状态、免训练、O(1) 查表、近零成本、不引入新依赖。
"""
from __future__ import annotations

from typing import Dict, Tuple


class LatencyEMA:
    """实例内、按（device_id × slice_id）分桶的时延 EMA 估计器。"""

    def __init__(self, alpha: float = 0.3):
        if not 0.0 < alpha <= 1.0:
            raise ValueError(f"alpha 需满足 0 < alpha <= 1，得到 {alpha}")
        self.alpha = alpha
        self._ema: Dict[Tuple[str, int], float] = {}

    def record(self, device_id: str, slice_id: int, seconds: float) -> None:
        """记录一次（设备, 切片）实测 wall 秒数；首样本取初值，否则按 α 平滑。"""
        key = (device_id, slice_id)
        if key in self._ema:
            self._ema[key] = self.alpha * seconds + (1.0 - self.alpha) * self._ema[key]
        else:
            self._ema[key] = seconds

    def ema(self, device_id: str, slice_id: int) -> float:
        """返回（设备, 切片）当前 EMA；未记录返回 0.0（冷启动退化）。"""
        return self._ema.get((device_id, slice_id), 0.0)