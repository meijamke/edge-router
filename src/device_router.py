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
                bar: float = 0.5,
                last_target: Optional[str] = None) -> Optional[str]:
    """端端选设备：返回最优 device_id，无达标返回 None（→上云/本机）。

    last_target 提供决策粘性：若上次目标仍在 candidates 中、仍「装得下」（每维能力
    ≥ need）且 Wilson 下界仍达标 → 直接保持上次目标（免重选/免重 prefill）；否则退回
    「能力粗筛 → Wilson 精判 → 距离排序」重选存活者。last_target=None 时与历史行为
    逐字等价（向后兼容）。
    """
    # 1. 能力粗筛：每维能力 >= 需求
    def fits(d: DeviceInfo) -> bool:
        return all(c >= n for c, n in zip(d.capability, need))

    # 决策粘性：上次目标仍在线、仍装得下、Wilson 仍达标 → 保持（免重选/免重 prefill）
    if last_target is not None:
        prev = next((d for d in candidates if d.device_id == last_target), None)
        if prev is not None and fits(prev) \
                and wilson_lb(prev.device_id, slice_id) >= bar:
            return last_target

    # 目标下线或跨阈值 → 重选：能力粗筛 → Wilson 精判 → 距离排序（与历史一致）
    survivors = [d for d in candidates if fits(d)]
    survivors = [d for d in survivors if wilson_lb(d.device_id, slice_id) >= bar]
    if not survivors:
        return None
    return min(survivors, key=lambda d: _dist(d.capability, need)).device_id
