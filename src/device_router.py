"""端端层决策（T-06）：在用户个人设备小集群内选一台设备执行本步。

三步（单调、可解释、免训练）：
    1. 能力粗筛：设备 8 维能力「每维 ≥ 需求」才算装得下（粗筛）。
    2. Wilson 下界精判：该切片本机实测成功率下界达标（做得对）。
    3. 距离排序：能力向量离需求最近者最优（最匹配）。
无达标设备返回 None，由调用方升级上云或退回本机。
"""
from __future__ import annotations

from typing import Callable, List, Optional

from .plane.management import DeviceInfo


def _dist(a: List[float], b: List[float]) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


WilsonFn = Callable[[str, int], float]   # (device_id, slice_id) -> wilson 下界


def pick_device(need: List[float], candidates: List[DeviceInfo],
                wilson_lb: WilsonFn, slice_id: int,
                bar: float = 0.5) -> Optional[str]:
    """端端选设备：返回最优 device_id，无达标返回 None（→上云/本机）。"""
    # 1. 能力粗筛：每维能力 >= 需求
    def fits(d: DeviceInfo) -> bool:
        return all(c >= n for c, n in zip(d.capability, need))

    survivors = [d for d in candidates if fits(d)]
    # 2. Wilson 精判：该切片成功率下界达标
    survivors = [d for d in survivors if wilson_lb(d.device_id, slice_id) >= bar]
    # 3. 距离排序：离需求最近者最优
    if not survivors:
        return None
    return min(survivors, key=lambda d: _dist(d.capability, need)).device_id
