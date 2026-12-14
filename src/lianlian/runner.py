"""真机联调运行器（T-11）：用 Router 决策 + 真实 send_timed 产出 device_log。

每个 step：route_step → 决策 target → send_timed(target) 拿真实时延 → 记 device_log。
cloud 目标不调用真机（占位 seconds=0），其余真实。置信度/难度由调用方提供（真机用代理）。
"""
from __future__ import annotations

import sys
from typing import Callable, List, Tuple

from ..bench_loader import DeviceLogRow
from ..orchestrator import Router
from ..plane.management import DeviceInfo


Step = Tuple[str, int, str, List[float], float, float]   # (role, turn, prompt, need, confidence, difficulty)


def run_lianlian(router: Router, self_device: DeviceInfo, candidates: List[DeviceInfo],
                 steps: List[Step],
                 send_fn: Callable[[str, str], Tuple[str, float]]) -> List[DeviceLogRow]:
    rows: List[DeviceLogRow] = []
    for role, turn, prompt, need, confidence, difficulty in steps:
        d = router.route_step(need, self_device, prompt, candidates, confidence, difficulty)
        node = d.target
        if node == "cloud":
            rows.append(DeviceLogRow(role, turn, node, 0.0))
        else:
            answer, seconds = send_fn(node, prompt)
            if not answer.strip():
                # 生成失败/空答案：告警，避免静默记成一次有效时延
                print(f"[!] {role}/{turn} 空答案 (node={node})，疑似生成失败", file=sys.stderr)
            rows.append(DeviceLogRow(role, turn, node, seconds))
    return rows