"""端到端编排（T-10）：把 管理面/切片/端端/端云/降本 串成一次 step 决策。

决策循环（请求入口设备 = 当次协调者，无持久 master、无 gossip）：
    1. 本机 Wilson 下界达标 且 难度低 → local（本机）
    2. 否则 群内有达标设备 → offload（能力粗筛+Wilson精判+排序，走降本三档交接）
    3. 都没有 → 端云层：置信度 < θ(slice) → cloud；否则本机兜底
        （K=候选池大小只用于第 2 步 pick_device，不参与置信度 max；端云层是单机判断）
fan-out 共识（ABC）由调用方按需触发；本编排只做单步决策。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Optional, Protocol, Tuple

from .cache_registry import CacheRegistry, prefix_hash
from .device_router import pick_device
from .handoff import plan_handoff
from .plane.management import DeviceInfo
from .virtual_group import diff, membership_key


class _Slicer(Protocol):
    def assign(self, text: str) -> int: ...


class _Stats(Protocol):
    def wilson_lb(self, device_id: str, slice_id: int) -> float: ...


class _CloudGate(Protocol):
    def decide(self, confidence: float, slice_id: int) -> str: ...


@dataclass
class RoutingDecision:
    action: str       # local / offload / cloud
    target: str       # 本机设备名 / 目标设备名 / "cloud"
    handoff: str      # cache / kv_transfer / text_recompute（offload 时有效）
    slice_id: int


class Router:
    def __init__(self, slicer: _Slicer, stats: _Stats, cloud_gate: _CloudGate,
                 bar: float = 0.5, difficulty_threshold: float = 0.5,
                 cache_registry: Optional[CacheRegistry] = None):
        self._slicer = slicer
        self._stats = stats
        self._cloud_gate = cloud_gate
        self._bar = bar
        self._diff_th = difficulty_threshold
        # 请求级前缀缓存注册表（可选）：未注入时 cache_hit=None，整体退化为现状。
        self._cache_registry = cache_registry
        # 决策粘性状态：上次 offload 目标 + 上次候选成员指纹（供 W1-1 diff 检测上下线）
        self._last_target: Optional[str] = None
        self._last_key: Optional[Tuple[str, ...]] = None

    def _cache_hit(self) -> Optional[Callable[[str, int], bool]]:
        """未注入 CacheRegistry 时返回 None（cache_hit=None，整体退化为现状）。"""
        return None if self._cache_registry is None else self._cache_registry.cache_hit

    def route_step(self, need: List[float], self_device: DeviceInfo, context: str,
                   candidates: List[DeviceInfo], confidence: float,
                   difficulty: float) -> RoutingDecision:
        slice_id = self._slicer.assign(context)

        # 1. 本机：Wilson 达标 且 难度低 → local
        if self._stats.wilson_lb(self_device.device_id, slice_id) >= self._bar \
                and difficulty < self._diff_th:
            return RoutingDecision("local", self_device.device_id, "cache", slice_id)

        # 2. 端端卸载：群内有达标设备（含决策粘性）
        #    先按 W1-1 diff 检测上次目标是否下线，下线则重置粘性触发重选；
        #    能力/Wilson 跨阈值由 pick_device 的 last_target 判断，不 flush 全局状态。
        curr_key = membership_key(candidates)
        if self._last_target is not None and self._last_key is not None:
            _, removed = diff(self._last_key, curr_key)
            if self._last_target in removed:
                self._last_target = None   # 目标下线 → 零停机重选
        self._last_key = curr_key

        cache_hit = self._cache_hit()
        ph = prefix_hash(context)
        best = pick_device(need, candidates, self._stats.wilson_lb, slice_id,
                           self._bar, last_target=self._last_target,
                           cache_hit=cache_hit, prefix_hash=ph)
        if best:
            self._last_target = best
            dst = next(d for d in candidates if d.device_id == best)
            hit = cache_hit(best, ph) if cache_hit is not None else False
            plan = plan_handoff(self_device.model_family, dst.model_family, hit)
            return RoutingDecision("offload", best, plan.mode, slice_id)

        # 3. 端云：置信度 < θ(slice) → cloud；否则本机兜底
        #    K=候选池大小只用于上一步 pick_device，不参与置信度 max；
        #    故端云层是「单机置信度判断」，decide 不收 K（见 cloud_gate 模块注释）。
        if self._cloud_gate.decide(confidence, slice_id) == "cloud":
            return RoutingDecision("cloud", "cloud", "text_recompute", slice_id)
        return RoutingDecision("local", self_device.device_id, "cache", slice_id)
