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
CacheHitFn = Callable[[str, int], bool]  # (device_id, prefix_hash) -> 是否命中前缀缓存


def pick_device(need: List[float], candidates: List[DeviceInfo],
                wilson_lb: WilsonFn, slice_id: int,
                bar: float = 0.5,
                last_target: Optional[str] = None,
                cache_hit: Optional[CacheHitFn] = None,
                prefix_hash: int = 0) -> Optional[str]:
    """端端选设备：返回最优 device_id，无达标返回 None（→上云/本机）。

    last_target 提供决策粘性：若上次目标仍在 candidates 中、仍「装得下」（每维能力
    ≥ need）且 Wilson 下界仍达标 → 直接保持上次目标（免重选/免重 prefill）；否则退回
    「能力粗筛 → Wilson 精判 → 距离排序」重选存活者。last_target=None 时与历史行为
    逐字等价（向后兼容）。

    cache_hit/prefix_hash 提供前缀命中优先：在 Wilson 精判之后、距离排序之前，若提供了
    cache_hit 且幸存者中有 cache_hit(did, prefix_hash) 命中者 → 命中者按距离排序优先；
    无命中或未传 cache_hit → 退化为现状距离排序（向后兼容）。cache_hit O(1) 查表近零成本。

    优先级口径（显式）：**粘性（last_target）先于前缀命中（cache_hit）**。两个信号都
    「省 prefill」，但省的量不同，按「谁省 prefill 更多」量化取序：
      · 粘住目标 A：A 连续处理各步，其缓存已含「共享前缀 + 已累积步骤 token」，本步只
        补「当前步新增 token」→ 省下 ≈ 共享前缀 + 已累积步骤 token。
      · 切到命中目标 B：B 只命中「共享前缀」，步骤专属/累积 token 仍需重新 prefill →
        省下 ≈ 共享前缀。
    「已累积步骤 token ≥ 0」恒成立 → 粘性省下 ≥ 命中省下，故默认粘性优先。若真机实测
    「共享前缀远长于步骤增量、切缓存更省」，把 cache_hit 判断提到 last_target 之前即可
    （两者仍是可选入参、缺省退化，向后兼容不变）。
    """
    # 1. 能力粗筛：每维能力 >= 需求
    def fits(d: DeviceInfo) -> bool:
        return all(c >= n for c, n in zip(d.capability, need))

    # 第一优先：粘性（last_target）先于前缀命中（cache_hit），量化判据见 docstring
    # （粘性省「共享前缀 + 已累积步骤 token」≥ 命中省「共享前缀」；若实测切缓存更省，
    #   把下方 cache_hit 段上移到此判断之前即可，两者仍可选入参、缺省退化）。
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
    # 第二优先：前缀命中者优先（仅粘性未命中/未传时生效）。命中者内仍按距离排序；
    # 无命中或未传 cache_hit → 退化为距离排序。
    if cache_hit is not None:
        hits = [d for d in survivors if cache_hit(d.device_id, prefix_hash)]
        if hits:
            return min(hits, key=lambda d: _dist(d.capability, need)).device_id
    return min(survivors, key=lambda d: _dist(d.capability, need)).device_id
