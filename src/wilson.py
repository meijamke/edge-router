"""Wilson 下界自校准模块（T-04）：设备本地实测「成功率下界」当质量闸门。

来源：ai-model-routing（Wilson 下界当质量闸门而非均值）。
原理：样本少时下界自动压低（保守，冷启动不过度自信）；样本多了才收敛到真实成功率。
"""
from __future__ import annotations

import math


def wilson_lb(successes: int, trials: int, z: float = 1.96) -> float:
    """Wilson 置信区间下界（默认 95% z=1.96）。trials=0 返回 0（最保守）。"""
    if trials == 0:
        return 0.0
    p = successes / trials
    denom = 1 + z * z / trials
    center = p + z * z / (2 * trials)
    margin = z * math.sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials))
    return max(0.0, (center - margin) / denom)


class SliceStats:
    """每切片统计容器：累计成功/尝试，按需算 Wilson 下界。"""

    def __init__(self):
        self._success = {}
        self._trials = {}

    def record(self, slice_id: int, correct: bool) -> None:
        self._success[slice_id] = self._success.get(slice_id, 0) + (1 if correct else 0)
        self._trials[slice_id] = self._trials.get(slice_id, 0) + 1

    def wilson_lb(self, slice_id: int, z: float = 1.96) -> float:
        return wilson_lb(self._success.get(slice_id, 0),
                         self._trials.get(slice_id, 0), z)
