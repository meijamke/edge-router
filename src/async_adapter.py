"""Async-RBench 接入（T-18）：免训练路由器作为 PAIR 的 drop-in 替换，产出同格式 device_log。

每个 step 用 Router.route_step 决策 → 映射到 device_log 的 node（本机/卸载/云）。
产出结构与 PAIR 的 device_log 一致（role/turn/node/seconds），可喂给 metrics 算 device ratio/wall。
注意：seconds 为占位（真机时替换为实测端到端时延，标 blocked），决策本身是免训练、真实逻辑。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List

from .bench_loader import DeviceLogRow
from .orchestrator import Router
from .plane.management import DeviceInfo


@dataclass
class Step:
    role: str
    turn: int
    need: List[float]
    context: str
    confidence: float
    difficulty: float


def run_bench(router: Router, self_device: DeviceInfo, candidates: List[DeviceInfo],
              steps: List[Step], seconds: float = 1.0) -> List[DeviceLogRow]:
    """对每个 step 走 route_step，产出 PAIR 同格式 device_log（node=决策目标）。"""
    rows = []
    for s in steps:
        d = router.route_step(s.need, self_device, s.context, candidates,
                              s.confidence, s.difficulty)
        rows.append(DeviceLogRow(role=s.role, turn=s.turn, node=d.target, seconds=seconds))
    return rows
